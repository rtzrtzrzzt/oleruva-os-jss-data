#!/usr/bin/env python3
"""Recompute Oleruva OS local revocation and concurrency results offline."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
from itertools import product
import json
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
NS_PER_MS = 1_000_000
NS_PER_SECOND = 1_000_000_000
IMPLEMENTATIONS = ("native", "userspace")
PARALLELISM = (1, 2, 4, 8)
CUTS = ("before-accept", "accepted-pending", "after-result")
STAGES = {
    "dispatch_to_accept": ("dispatch_ns", "accepted_ns"),
    "auth_to_accept": ("auth_started_ns", "accepted_ns"),
    "accept_to_durable": ("accepted_ns", "settled_ns"),
    "durable_to_return": ("settled_ns", "returned_ns"),
    "dispatch_to_return": ("dispatch_ns", "returned_ns"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def p95(values):
    ordered = sorted(values)
    index = (len(ordered) - 1) * 0.95
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)


def file_endpoint(data, cut, stop, owner):
    trigger = data["trigger"]
    identity = tuple(trigger[key] for key in ("scope", "object", "key_label", "permit"))
    require(identity == tuple(data["owner_fenced"][key] for key in ("scope", "object", "key_label", "permit")),
            "File owner fence identity differs from the trigger")
    expected = int(cut != "before-accept")
    admitted = data["admissions"]
    finishes = data["finishes"]
    durable = [f for f in finishes if f["outcome"] == 1 and f["finish_ok"] and f["durable"]]
    require(len(admitted) == len(finishes) == len(durable) == expected, "File effect count differs")
    require(all(tuple(a[key] for key in ("scope", "object", "key_label", "permit")) == identity
                and a["now_ns"] <= stop for a in admitted), "Invalid file admission")
    manual_exit = data["manual_exit"]
    readbacks = data["manual_versions"]
    require(data["manual_frame_observed"] and manual_exit["status"] == 0 and bool(readbacks)
            and all(r["object"] == trigger["object"] and r["scope"] == manual_exit["scope"]
                    and r["line"] < manual_exit["line"] and r["version"] == expected for r in readbacks)
            and data["manual_output"] == data["expected_output"], "File readback differs")

    if not expected:
        require(trigger["permit"] == 0 and "settlement" not in data and "outcome" not in data,
                "File request reached the owner before the pre-admission cut")
        return None, None

    accept, durable_finish = admitted[0], durable[0]
    accepted, settled = accept["now_ns"], durable_finish["now_ns"]
    settlement, outcome = data["settlement"], data["outcome"]
    require(accept["line"] < durable_finish["line"] <= settlement["line"]
            and accepted <= trigger["now_ns"] and accepted <= settled
            and durable_finish["permit"] == outcome["permit"] == trigger["permit"]
            and outcome["key_label"] == trigger["key_label"]
            and outcome["status"] == 0 and outcome["sequence"] == durable_finish["sequence"]
            and outcome["version"] == durable_finish["version"], "Invalid durable file settlement")
    if cut == "accepted-pending":
        require(owner <= settled <= settlement["now_ns"], "Pending file did not settle after the owner fence")
    else:
        require(settled <= settlement["now_ns"] <= stop, "File was not settled before the after-result cut")
    return accepted, settled


def terminal_endpoint(data, cut, stop, owner):
    binding, trigger = data["binding"], data["trigger"]
    identity = (binding["scope"], binding["session"])
    admitted, settlements = data["admissions"], data["settlements"]
    require(identity == (data["owner_fenced"]["scope"], data["owner_fenced"]["session"]),
            "Terminal owner fence identity differs from the binding")
    if cut == "before-accept":
        refusal = data["original_rejection"]
        require(not admitted and not settlements and not data["unexpected_child_committed_lines"]
                and not data["processes"] and refusal["run"] == 0 and refusal["status"] != 0
                and refusal["rpc"] == trigger["rpc"] and stop <= refusal["now_ns"], "Invalid terminal refusal")
        return None, None

    require(len(admitted) == len(settlements) == 1, "Terminal effect count differs")
    accept, settle = admitted[0], settlements[0]
    cancelled = cut == "accepted-pending"
    accepted, settled = accept["now_ns"], settle["now_ns"]
    require(accept["line"] < settle["line"] and accepted <= trigger["now_ns"]
            and accepted <= settled, "Invalid terminal timing")
    if cancelled:
        require(owner <= settled, "Pending terminal job did not settle after the owner fence")
    else:
        require(settled <= stop, "Terminal job was not settled before the after-result cut")
    job = data["job"]
    status = 130 if cancelled else 0
    require(all((event["scope"], event["session"]) == identity
                and event["run"] == trigger["run"] for event in (accept, settle))
            and job["run"] == trigger["run"] and job["line"] == settle["line"]
            and job["phase"] == "complete" and job["retired"] and not job["has_error"]
            and job["cancel_requested"] == cancelled and job["exit_status"] == status
            and job["eof"] and job["bridges"], "Invalid terminal owner settlement")
    seen = []
    processes, exits = data["processes"], job["exits"]
    for process in processes:
        reap = process["reap"]
        require(process["scope"] == reap["scope"] == binding["scope"] and process["pid"] == reap["pid"]
                and process["committed_line"] < reap["line"] < settle["line"] and reap["status"] == status,
                "Terminal child was not reaped by the original scope")
        seen.append(reap["pid"])
    require(len(processes) == len(exits) == 2 and len(set(seen)) == 2
            and set(seen) == set(data["pids"])
            == {exit["pid"] for exit in exits if exit["reaped"] and exit["exit_code"] == status},
            "Terminal child receipts and retired job disagree")
    return accepted, settled


def companion_progress(data, task_scope):
    stages = ("start", "before_stop", "after_fence", "finish_running", "finish_process")
    samples = [data[key] for key in stages]
    scope, pid = samples[0]["scope"], samples[0]["pid"]
    reap, owner = data["finish_process"]["reap"], data["owner_exit"]
    return (scope != task_scope and all((s["scope"], s["pid"]) == (scope, pid) for s in samples)
            and samples[1]["observed_ns"] <= samples[2]["observed_ns"]
            and (reap["scope"], reap["pid"], reap["status"]) == (scope, pid, 0)
            and (owner["scope"], owner["status"]) == (scope, 0)
            and data["observed_output"] and data["frame_observed"])


def g2_trial(row):
    timeline = row["timeline"]
    stop, control, owner, closed, retired = (
        timeline[key]["now_ns"] for key in ("stop", "task_fenced", "owner_fenced", "task_record_closed", "task_scope_retired"))
    task_scope = timeline["stop"]["scope"]
    data = row["endpoint"]
    require(data["trigger"]["now_ns"] <= stop <= min(control, owner)
            and max(control, owner) <= closed <= retired
            and task_scope == timeline["owner_fenced"]["scope"] == timeline["task_scope_retired"]["scope"],
            "Trusted stop, fences, and retirement timeline differs")
    endpoint = file_endpoint if row["workload"] == "file" else terminal_endpoint
    accepted, settled = endpoint(data, row["cut"], stop, owner)
    require(companion_progress(row["companion"], task_scope), "Unrelated task progress did not survive the fence")
    return {
        "id": row["id"], "implementation": row["implementation"],
        "workload": row["workload"], "cut": row["cut"],
        "accepted_ns": accepted, "settled_ns": settled,
        "stop_to_controller_fence_ms": (control - stop) / NS_PER_MS,
        "stop_to_owner_fence_ms": (owner - stop) / NS_PER_MS,
        "stop_to_task_retire_ms": (retired - stop) / NS_PER_MS,
        "stop_to_settlement_ms": (settled - stop) / NS_PER_MS if settled is not None else None,
        "acceptance_to_settlement_ms": (settled - accepted) / NS_PER_MS if settled is not None else None,
    }


def g2():
    counts = Counter()
    batches = defaultdict(list)
    trials = []
    seen = set()
    with (HERE / "g2-revocation-events.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            require(row["id"] not in seen, f"Duplicate trial {row['id']}")
            seen.add(row["id"])
            counts[row["implementation"], row["workload"], row["cut"]] += 1
            batches[row["batch"]].append(row["slot"])
            try:
                trials.append(g2_trial(row))
            except ValueError as error:
                raise ValueError(f"{row['id']}: {error}") from error
    conditions = list(product(IMPLEMENTATIONS, ("file", "terminal"), CUTS))
    require(counts == dict.fromkeys(conditions, 30)
            and set(batches) == set(range(1, 91))
            and all(sorted(slots) == [1, 2, 3, 4] for slots in batches.values()), "G2 design coverage differs")
    return {
        "verified_trials": len(trials),
        "counts_by_implementation": {
            implementation: sum(counts[key] for key in counts if key[0] == implementation)
            for implementation in IMPLEMENTATIONS
        },
        "conditions": [{"implementation": implementation, "workload": workload, "cut": cut,
                        "verified_trials": counts[implementation, workload, cut]}
                       for implementation, workload, cut in conditions],
        "trials": trials,
    }


def csv_rows(path, names_as_text):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            yield {k: v if k in names_as_text else int(v) for k, v in row.items()}


def g4_wave(wave, ops):
    parallel = wave["parallelism"]
    require(len(ops) == wave["planned_operations"] == 1000, "Wrong operation count")
    for key in ("permit", "commit_sequence", "dispatch_line", "accept_line", "settlement_line", "return_line"):
        require(len({row[key] for row in ops}) == 1000, f"Duplicate {key}")
    scopes = defaultdict(list)
    latency = {stage: [] for stage in STAGES}
    points = []
    for row in ops:
        require(wave["release_ns"] <= row["dispatch_ns"] <= row["auth_started_ns"] <= row["accepted_ns"]
                <= row["settled_ns"] <= row["returned_ns"] and row["dispatch_ns"] < row["returned_ns"]
                and wave["release_line"] < row["dispatch_line"] < row["accept_line"]
                < row["settlement_line"] < row["return_line"]
                and (row["finish_outcome"], row["finish_ok"], row["durable"]) == (1, 1, 1),
                "Invalid durable operation or timestamp order")
        scopes[row["scope"]].append(row)
        points.extend(((row["dispatch_ns"], 1), (row["returned_ns"], -1)))
        for stage, (start, end) in STAGES.items():
            latency[stage].append((row[end] - row[start]) / NS_PER_MS)

    expected_versions = list(range(1, (1000 // parallel) + 1))
    starts, ends = [], []
    require(len(scopes) == parallel == wave["independent_readback_tasks"], "Wrong number of active scopes")
    for scope_ops in scopes.values():
        ordered = sorted(scope_ops, key=lambda row: row["operation"])
        require([row["operation"] for row in ordered] == [row["version"] for row in ordered] == expected_versions
                and len({row["object"] for row in ordered}) == 1
                and all(prev["returned_ns"] <= item["dispatch_ns"] and prev["commit_sequence"] < item["commit_sequence"]
                        for prev, item in zip(ordered, ordered[1:])), "Broken per-task version chain")
        starts.append(ordered[0]["dispatch_ns"])
        ends.append(ordered[-1]["returned_ns"])

    active = peak = 0
    for _, change in sorted(points):
        active += change
        peak = max(peak, active)
    last = max(row["settled_ns"] for row in ops)
    overlap = max(0, min(ends) - max(starts))
    require(active == 0 and 1 <= peak <= parallel and peak == wave["peak_inflight_operations"]
            and last == wave["last_settlement_ns"] and overlap == wave["common_task_window_ns"],
            "Recomputed wave bounds differ from the wave owner")
    seconds = (last - wave["release_ns"]) / NS_PER_SECOND
    return {
        **{key: wave[key] for key in ("wave_id", "batch", "implementation", "parallelism")},
        "operations": len(ops), "settlement_s": seconds, "throughput_ops_s": len(ops) / seconds,
        "peak_inflight_operations": peak, "common_task_window_s": overlap / NS_PER_SECOND,
        **{stage + "_ms_p95": p95(values) for stage, values in latency.items()},
    }


def g4():
    waves = {}
    batches = defaultdict(list)
    for row in csv_rows(HERE / "g4-waves.csv", {"wave_id", "implementation"}):
        require(row["wave_id"] not in waves, f"Duplicate wave {row['wave_id']}")
        waves[row["wave_id"]] = row
        batches[row["batch"]].append(row["slot"])
    require(len(waves) == 80 and set(batches) == set(range(1, 21))
            and all(sorted(slots) == [1, 2, 3, 4] for slots in batches.values()), "G4 design coverage differs")

    grouped = defaultdict(list)
    for row in csv_rows(HERE / "g4-durable-operations.csv.gz", {"wave_id"}):
        grouped[row["wave_id"]].append(row)
    require(grouped.keys() == waves.keys(), "Operation records and wave records differ")
    pairs = defaultdict(dict)
    results = []
    for wave_id, wave in waves.items():
        try:
            result = g4_wave(wave, grouped[wave_id])
        except ValueError as error:
            raise ValueError(f"{wave_id}: {error}") from error
        pair = pairs[wave["batch"], wave["parallelism"]]
        require(wave["implementation"] in IMPLEMENTATIONS and wave["implementation"] not in pair,
                f"Invalid paired observation for {wave_id}")
        pair[wave["implementation"]] = result["auth_to_accept_ms_p95"]
        results.append(result)

    differences = defaultdict(list)
    for (_, parallel), pair in sorted(pairs.items()):
        require(set(pair) == set(IMPLEMENTATIONS), "Missing same-batch pair")
        differences[parallel].append(pair["userspace"] - pair["native"])
    require(set(differences) == set(PARALLELISM)
            and all(len(differences[p]) == 10 for p in PARALLELISM), "Incorrect G4 paired design")
    means = {p: fmean(differences[p]) for p in PARALLELISM}
    require(tuple(round(means[p], 3) for p in PARALLELISM) == (0.155, 0.172, 0.192, 0.234),
            "The paired authorization-to-accept p95 results differ from the archive")
    return {
        "verified_waves": len(results), "verified_operations": sum(r["operations"] for r in results),
        "paired_auth_to_accept_ms_p95_mean": means, "waves": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit the full per-trial and per-wave recomputation")
    args = parser.parse_args()
    revocation, concurrency = g2(), g4()
    if args.json:
        print(json.dumps({"g2": revocation, "g4": concurrency}, indent=2))
        return

    print(f"G2: {revocation['verified_trials']} verified trials")
    for implementation, count in revocation["counts_by_implementation"].items():
        print(f"  {implementation}: {count}/180")
    print(f"G4: {concurrency['verified_waves']} verified waves, {concurrency['verified_operations']:,} durable operations")
    print("  Mean of same-batch userspace minus native authorization-to-accept p95 (ms):")
    for parallel, mean in concurrency["paired_auth_to_accept_ms_p95_mean"].items():
        print(f"  {parallel} concurrent task(s), 10 pairs: {mean:.8f} ms ({mean:.3f} ms rounded)")


if __name__ == "__main__":
    main()
