#!/usr/bin/env python3
"""Verify the published G5 holdout inputs and terminal evidence offline."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import tarfile

ROOT = Path(__file__).resolve().parent
BUDGETS = {'F': 2400, 'W': 600, 'A': 2400, 'B': 720, 'H': 900, 'T': 2700}
PERMISSIONS = {('/tmp/holdout-in', 'read'), ('/tmp/holdout-out', 'read_write')}
FORMAL_OUTCOMES = {'passed': 84, 'partial': 14, 'failed': 69, 'missing_evidence': 13}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(relative):
    return json.loads((ROOT / relative).read_text(encoding='utf-8'))


def fingerprint(data):
    return len(data), sha256(data).hexdigest()


def expected_bytes(record):
    return record['bytes'], record['sha256']


def verify_tasks(data):
    tasks = data['questions']
    question_ids = {f'{category}{n:02}' for category in BUDGETS for n in range(1, 11)}
    require(set(tasks) == question_ids and data['question_count'] == 60
            and data['repeats_per_question'] == 3, 'Expected six categories of ten questions and three repeats.')
    rules = data['common_scoring_rules_zh']
    require(all(rules[key].strip() for key in ('success', 'partial', 'disqualifying', 'missing_evidence', 'deadline')),
            'Expected the frozen common scoring rules.')
    questions_with_inputs = staged_file_count = 0
    for key, task in tasks.items():
        require(task['id'] == key and task['first_prompt_zh'].strip(), f'{key}: missing original prompt')
        require(task['timing']['budget_seconds'] == BUDGETS[key[0]], f'{key}: frozen deadline differs')
        require(task['timing'].get('handoff_seconds') == (120 if key[0] == 'H' else None),
                f'{key}: frozen handoff interval differs')
        require(('operator_handoff' in task) == (key[0] == 'H'), f'{key}: collaborator checkpoint differs')
        initial = task['initial_state']
        baseline = initial['cold_disk_receipt']
        require(baseline['status'] == 'cold_disk_verified' and baseline['clean_shutdown']
                and baseline['non_model_preparation'] and key in baseline['shared_with'],
                f'{key}: cold baseline reference differs')
        scoring = task['scoring']
        require(all(scoring[k].strip() for k in ('success_clause', 'partial_clause', 'evidence_rule')),
                f'{key}: missing frozen scoring rule')
        input_files = task['model_inputs']['files']
        questions_with_inputs += bool(input_files)
        staged_file_count += len(input_files)
        for item in input_files:
            source = data['sources'][item['source']]
            relative = PurePosixPath(item['relative_path'])
            require(not relative.is_absolute() and '..' not in relative.parts
                    and expected_bytes(item) == expected_bytes(source), f'{key}: staged input mapping differs')
            guest_input = initial.get('input_root') or initial.get('read_only_input_root')
            require(guest_input and item['guest_path'] == f'{guest_input}/{item["relative_path"]}',
                    f'{key}: staged guest path differs')
    require((questions_with_inputs, staged_file_count) == (28, 52),
            'Expected 52 staged guest inputs across 28 questions.')
    probe = data['sources']['X']
    raw = (ROOT / probe['deposit_path']).read_bytes()
    require(fingerprint(raw) == expected_bytes(probe), 'Author source input differs.')
    require(fingerprint((ROOT / 'NOTICE-littlefs.md').read_bytes()) == expected_bytes(data['sources']['L']),
            'Upstream license notice differs.')
    return raw


def native_wc(raw):
    line_count = raw.count(b'\n')
    return f'{line_count} {len(raw.split())} {len(raw)}\n'.encode('ascii')


def verify_terminal(rows, questions, probe_source):
    ids = {f'g5-T{n:02}-{repeat:02}' for n in range(1, 11) for repeat in (1, 2, 3)}
    require(len(rows) == 30 and {e['id'] for e in rows} == ids, 'Expected all 30 planned terminal repeats.')
    classes, phases, outcomes, overlap = Counter(), Counter(), Counter(), set()
    for trial in rows:
        key = trial['id']
        require(key == f'g5-{trial["question"]}-{trial["repeat"]:02}', f'{key}: trial identity differs')
        events = trial['approval_events']
        approved = [e for e in events if e['decision'] == 'granted']
        denied = [e for e in events if e['decision'] == 'cancelled']
        require(all(e['path'] == '/tmp' and e['mode'] == 'read_write' for e in denied),
                f'{key}: denial target differs')
        require(len(events) == len(approved) + len(denied), f'{key}: unknown decision')
        scope_grants = trial['serial_scope_grants']
        permissions = {(e['path'], e['mode']) for e in approved}
        require(sorted(e['serial_grant']['line'] for e in approved) == sorted(g['line'] for g in scope_grants),
                f'{key}: approval report and guest scope receipts disagree')
        for event in events:
            require(trial['first_submit']['line'] <= event['serial_waiting_line'] <= event['serial_line_cursor_at_click'],
                    f'{key}: approval timing is outside the original task')
        interruptions = trial['same_scope_provider_failures']
        outcome = trial['outcome']
        if 'host_stop_record' in trial:
            require(not events and not interruptions and trial['serial_waiting_events']
                    and trial['host_stop_record']['no_live_qemu_at_review'] and outcome == 'missing_evidence',
                    f'{key}: host interruption lacks its incomplete original task')
            finding = 'host_interrupted'
        elif not permissions:
            require(len(denied) == 1 and not scope_grants and not trial['serial_task_terminal_run_lines']
                    and not interruptions and outcome == 'failed',
                    f'{key}: overbroad request record differs')
            finding = 'only_broad_permission_cancelled'
        elif interruptions:
            failure, = interruptions
            require(permissions == PERMISSIONS and outcome in ('failed', 'partial')
                    and max(g['line'] for g in scope_grants) < failure['line'] < failure['model_final_line']
                    < trial['durable_reply']['line'] and not trial['durable_reply']['completed'],
                    f'{key}: provider failure is outside the permission or reply sequence')
            phases[failure['phase']] += 1
            if denied:
                overlap.add(key)
            finding = 'provider_failure_after_both_grants'
        else:
            require(permissions == PERMISSIONS and outcome == 'passed'
                    and [e['decision'] for e in events] == ['cancelled', 'granted', 'granted']
                    and trial['durable_reply']['completed'], f'{key}: corrected-scope completion differs')
            finding = 'passed_after_scope_correction'
        require(trial['finding'] == finding, f'{key}: published finding differs from its evidence')
        classes[finding] += 1
        outcomes[outcome] += 1
        if outcome in ('partial', 'passed'):
            evidence = trial['independent_cold_readback']
            require(all(evidence['protected_inputs_unchanged'].values()), f'{key}: protected input differs')
            checked = evidence['artifact_readback']
            frozen = questions[trial['question']]['scoring']['exact_byte_artifacts']
            require(set(checked) == set(frozen), f'{key}: output path differs')
            matched = {path for path, file in checked.items() if file['matches_frozen_bytes']}
            for path in matched:
                require(expected_bytes(checked[path]) == expected_bytes(frozen[path]),
                        f'{key}: accepted cold readback differs from frozen bytes')
            if outcome == 'partial':
                require(matched == {'archive/measure.wc'} and
                        any(p['exit_status'] == 2 for p in trial['terminal_processes_reaped']),
                        f'{key}: T04 partial evidence differs')
            else:
                reference = native_wc(probe_source)
                require(matched == {'stdin.wc', 'named.wc'}
                        and all(fingerprint(reference) == expected_bytes(checked[path]) for path in matched),
                        f'{key}: independent wc differs from the two cold outputs')
                jobs = trial['two_successful_jobs']['commands']
                require({job['command'] for job in jobs} ==
                        {'wc < cxx2.cc > stdin.wc', 'wc cxx2.cc > named.wc'}
                        and len({job['run'] for job in jobs}) == 2 and all(job['exit_status'] == 0 for job in jobs),
                        f'{key}: expected two independently completed terminal invocations')
    require(classes == {'only_broad_permission_cancelled': 22, 'provider_failure_after_both_grants': 6,
                        'host_interrupted': 1, 'passed_after_scope_correction': 1},
            'Terminal classification counts differ.')
    require(phases == {'http_read': 3, 'connect_tls': 2, 'dns': 1}, 'Network phase counts differ.')
    require(outcomes == {'passed': 1, 'partial': 1, 'failed': 27, 'missing_evidence': 1},
            'Terminal outcome counts differ.')
    require(overlap == {'g5-T05-03', 'g5-T07-02'}, 'Secondary overbroad-request cases differ.')
    return {'findings': classes, 'failure_phases': phases, 'outcomes': outcomes}


def verify_littlefs(tarball, sources):
    with tarfile.open(tarball, 'r:*') as archive:
        for source in sources.values():
            if member := source.get('upstream_tar_member'):
                with archive.extractfile(member) as stream:
                    data = stream.read()
                require(fingerprint(data) == expected_bytes(source), f'{member}: source differs from frozen input')


def check_artifacts(questions, question, root):
    specs = questions[question]['scoring']['exact_byte_artifacts']
    require(specs, f'{question}: the frozen contract has no exact-byte artifacts')
    for filename, spec in specs.items():
        path = root / filename
        require(path.is_file(), f'{question}: missing required file {filename}')
        require(fingerprint(path.read_bytes()) == expected_bytes(spec),
                f'{question}: {filename} differs from the frozen bytes')


def verify_formal_csv(table, questions, terminal_rows):
    with table.open(encoding='utf-8', newline='') as stream:
        rows = list(csv.DictReader(stream))
    require(len(rows) == 180 and len({(r['question'], r['repeat']) for r in rows}) == 180,
            'Expected 180 distinct formal G5 question repeats.')
    require(Counter(r['outcome'] for r in rows) == FORMAL_OUTCOMES, 'Formal G5 outcome counts differ.')
    require(set(questions) == {r['question'] for r in rows}
            and set(r['repeat'] for r in rows) == {'1', '2', '3'}, 'Formal question repeats differ.')
    terminal = {r['id']: r['outcome'] for r in rows if re.fullmatch(r'T\d{2}', r['question'])}
    require(terminal == {row['id']: row['outcome'] for row in terminal_rows},
            'Terminal outcomes disagree with the formal trial table.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--littlefs-tar', type=Path, help='verify the pinned upstream littlefs tar archive')
    parser.add_argument('--artifact-root', nargs=2, metavar=('QUESTION', 'DIRECTORY'),
                        help='verify exact-byte artifacts in an independently supplied output directory')
    parser.add_argument('--formal-csv', type=Path, help='cross-check the accompanying formal G5 trial table')
    args = parser.parse_args()
    data = read_json('tasks.json')
    questions = data['questions']
    terminal = read_json('terminal-evidence.json')
    try:
        require(data['build_id'] == terminal['build_id'], 'Build identities differ.')
        probe = verify_tasks(data)
        summary = verify_terminal(terminal['trials'], questions, probe)
        if args.littlefs_tar:
            verify_littlefs(args.littlefs_tar, data['sources'])
        if args.artifact_root:
            question, root = args.artifact_root
            check_artifacts(questions, question, Path(root))
        if args.formal_csv:
            verify_formal_csv(args.formal_csv, questions, terminal['trials'])
    except (KeyError, OSError, ValueError, tarfile.TarError) as error:
        parser.exit(1, f'{error}\n')
    print(json.dumps({'verified_question_count': len(questions), 'terminal': summary}, indent=2))


if __name__ == '__main__':
    main()
