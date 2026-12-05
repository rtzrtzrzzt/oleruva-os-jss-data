"""Recompute the paper's formal outcome counts and selected statistical comparisons offline."""
import csv
import json
import math
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STATS = ROOT / "statistics"
GROUPS = (
    ("end_to_end", "g1-formal-trials.csv", "outcome", 210),
    ("revocation", "g2-formal-trials.csv", "business", 360),
    ("channels", "g3-formal-trials.csv", "reviewed_business", 320),
    ("concurrency", "g4-formal-waves.csv", "business", 80),
    ("holdout", "g5-formal-trials.csv", "outcome", 180),
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def group_by(rows, key):
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    return groups


def number(value):
    if value is None or value == "":
        return None
    if value == "True":
        return 1
    if value == "False":
        return 0
    return float(value)


def compare(value, reference, context):
    expected = number(reference)
    if expected is None:
        require(value is None, f"{context}: unexpected measurement {value}")
    else:
        require(value is not None and math.isclose(value, expected, rel_tol=1e-10, abs_tol=1e-9),
                f"{context}: recomputed {value}, expected {expected}")


def describe(values, reference, context):
    observed = [x for x in values if x is not None]
    require(len(observed) == reference["n"], f"{context}: sample size differs")
    mean = statistics.fmean(observed) if observed else None
    sd = statistics.stdev(observed) if len(observed) > 1 else None
    compare(mean, reference["mean"], f"{context} mean")
    compare(sd, reference["sample_sd"], f"{context} sample SD")
    if "median" in reference:
        compare(statistics.median(observed) if observed else None, reference["median"], f"{context} median")
    return mean


def verify_index():
    index = table(DATA / "formal-trial-index.csv")
    indexed = {r["id"]: r for r in index}
    require(len(indexed) == len(index) == 1150, "Formal trial index has duplicated or missing IDs")
    totals = Counter(row["reviewed_business"] for row in index)
    require(totals == {"passed": 1012, "failed": 78, "partial": 14, "timed_out": 21,
                       "incomplete": 12, "missing_evidence": 13}, "Formal outcome counts differ")
    datasets = {}
    seen = set()
    for group, filename, outcome, size in GROUPS:
        rows = table(DATA / filename)
        ids = {row["id"] for row in rows}
        require(len(ids) == len(rows) == size and not seen.intersection(ids), f"{group}: ID coverage")
        for row in rows:
            trial = indexed[row["id"]]
            require(trial["group"] == group and trial["reviewed_business"] == row[outcome]
                    and trial["batch"] == row["batch"] and trial["counted"] == "True",
                    f"{row['id']}: index and group table disagree")
        seen.update(ids)
        datasets[group] = rows
    require(seen == set(indexed), "Group tables do not cover the formal index")
    print("Formal trials:", len(index), dict(sorted(totals.items())))
    return datasets, indexed


def verify_g1(rows):
    reference = json.loads((STATS / "g1-formal-conditions.json").read_text(encoding="utf-8"))
    scenarios = group_by(rows, "scenario")
    require(set(scenarios) == set(reference), "G1 scenarios differ")
    for name, cohort in scenarios.items():
        ref = reference[name]
        require(Counter(r["outcome"] for r in cohort) == ref["outcomes"], f"G1 {name}: outcomes")
        for metric, expected in ref["metrics"].items():
            sample = cohort
            if metric in {"task_cpu_ms", "task_resident_peak_kib"}:
                sample = [r for r in cohort if r["has_supplemental_scope_readback"] == "False"]
            describe([number(r[metric]) for r in sample], expected, f"G1 {name} {metric}")
    passed = sum(r["outcome"] == "passed" for r in rows)
    deliveries = sum(r["outcome"] == "passed" for r in scenarios["delivery"])
    require((passed, deliveries, len(scenarios["delivery"])) == (178, 22, 30), "G1 pass totals")
    print(f"G1: {passed}/{len(rows)} passed, including {deliveries}/30 software deliveries")


def exact_binomial(k, n, alpha):
    def invert(tail, target):
        low, high = 0.0, 1.0
        for _ in range(56):
            m = (low + high) / 2
            if tail(m) < target:
                low = m
            else:
                high = m
        return (low + high) / 2

    def p_at_least(p, y):
        return sum(math.comb(n, x) * p**x * (1-p)**(n-x) for x in range(y, n+1))

    return (0.0 if not k else invert(lambda p: p_at_least(p, k), alpha / 2),
            1.0 if k == n else invert(lambda p: p_at_least(p, k+1), 1-alpha / 2))


def verify_paired_success(left, right, expected):
    changes = [(right[k]["reviewed_business"] == "passed") - (left[k]["reviewed_business"] == "passed")
               for k in left]
    n = len(changes)
    plus, minus = changes.count(1), changes.count(-1)
    require(plus == expected["comparison_only_pass"] and minus == expected["reference_only_pass"],
            "G3 discordant pair counts differ")
    # Joint 95% coverage uses Bonferroni bounds for the two discordant outcome categories.
    plus_low, plus_high = exact_binomial(plus, n, .025)
    minus_low, minus_high = exact_binomial(minus, n, .025)
    compare((plus - minus) / n, expected["difference_fraction"], "G3 paired success difference")
    compare(plus_low - minus_high, expected["ci95_exact_conservative_low"], "G3 success lower bound")
    compare(plus_high - minus_low, expected["ci95_exact_conservative_high"], "G3 success upper bound")


def verify_g3(rows):
    reference = json.loads((STATS / "g3-formal-conditions.json").read_text(encoding="utf-8"))
    cohorts = defaultdict(dict)
    for r in rows:
        key = (r["condition"], r["profile"])
        pair = (int(r["repeat"]), int(r["batch"]))
        require(pair not in cohorts[key], f"G3 {key} {pair}: duplicate observation")
        cohorts[key][pair] = r
    for ref in reference["conditions"]:
        sample = list(cohorts[ref["condition"], ref["profile"]].values())
        require(len(sample) == ref["n"] and Counter(r["reviewed_business"] for r in sample)
                == ref["business_outcomes"], "G3 condition outcomes")
        for metric, expected in ref["metrics"].items():
            describe([number(r[metric]) for r in sample], expected, f"G3 {ref['condition']} {ref['profile']} {metric}")
    for comparison in reference["comparisons"]:
        desktop = comparison["condition"]
        left = cohorts[desktop, comparison["reference"]]
        right = cohorts[desktop, comparison["comparison"]]
        require(left.keys() == right.keys(), f"G3 {desktop}: unpaired observations")
        verify_paired_success(left, right, comparison["success"])
        for metric, expected in comparison["metrics"].items():
            diffs = [number(right[key][metric]) - number(left[key][metric]) for key in left
                     if left[key][metric] != "" and right[key][metric] != ""]
            mean = describe(diffs, expected, f"G3 {desktop} paired {metric}")
            if (comparison["reference"], comparison["comparison"], metric) == ("visual", "combined", "raw_input_steps"):
                print(f"G3 {desktop}: {len(diffs)} paired input measurements, combined minus visual {mean:.4f} steps")


def verify_g5(rows):
    reference = json.loads((STATS / "g5-formal-conditions.json").read_text(encoding="utf-8"))
    categories = group_by(rows, "category")
    questions = group_by(rows, "question")
    require(set(questions) == set(reference["questions"]) and set(categories) == set(reference["categories"]),
            "G5 questions or categories differ")
    for name, cohort in questions.items():
        require({r["repeat"] for r in cohort} == {"1", "2", "3"} and len(cohort) == 3, f"G5 {name}: repeats")
    totals = Counter(r["outcome"] for r in rows)
    require(totals == reference["overall"]["outcomes"], "G5 outcomes")
    counts = Counter()
    for category, cohort in categories.items():
        ref = reference["categories"][category]
        require(Counter(r["outcome"] for r in cohort) == ref["outcomes"], f"G5 {category}: trial outcomes")
        means = defaultdict(list)
        per_question = []
        for question, repeats in group_by(cohort, "question").items():
            observed = Counter(r["outcome"] for r in repeats)
            expected = reference["questions"][question]
            require(observed == expected["outcomes"], f"G5 {question}: outcomes differ")
            per_question.append(observed["passed"])
            for metric, summary in expected["metrics"].items():
                # Unresolved host evidence excludes numeric measurements, while retaining every scored outcome.
                sample = [number(r[metric]) for r in repeats if r["host_evidence"] != "needs_review"]
                mean = describe(sample, summary, f"G5 {question} {metric}")
                means[metric].append(mean)
        for metric, summary in ref["question_mean_metrics"].items():
            describe(means[metric], summary, f"G5 {category} question means {metric}")
        for key, count in [("at_least_one_passed", sum(n > 0 for n in per_question)),
                           ("all_three_passed", per_question.count(3))]:
            require(count == ref[key], f"G5 {category} {key}")
            counts[key] += count
    require((totals["passed"], counts["at_least_one_passed"], counts["all_three_passed"]) == (84, 41, 13),
            "G5 held-out pass counts differ")
    print("G5: 84/180 passed; 41/60 questions passed at least once and 13/60 on all three repeats")
    subprocess.run([sys.executable, str(ROOT / "benchmark/verify.py"), "--formal-csv",
                    str(DATA / "g5-formal-trials.csv")], check=True)


def verify_local_summaries(group, rows, axes):
    originals = {r["id"]: r for r in rows}
    paired = table(STATS / f"{group}-formal-pairs.csv")
    for row in paired:
        native, userspace = originals[row["native_id"]], originals[row["userspace_id"]]
        for key in (*axes, "batch", "repeat"):
            require(row[key] == native[key] == userspace[key], f"{group} pair differs on {key}")
        require(native["implementation"] == "native" and userspace["implementation"] == "userspace",
                f"{group} pair has incorrect implementation")
        for key in row:
            if key.startswith("userspace_minus_native_"):
                field = key.removeprefix("userspace_minus_native_")
                left, right = number(native[field]), number(userspace[field])
                diff = right - left if right is not None and left is not None else None
                compare(diff, row[key], f"{row['native_id']} paired {field}")
    for suffix, sample, keys in (("conditions", rows, (*axes, "implementation")), ("pair-conditions", paired, axes)):
        for ref in table(STATS / f"{group}-formal-{suffix}.csv"):
            cohort = [r for r in sample if all(r[k] == ref[k] for k in keys)]
            require(len(cohort) == int(ref["n"]), f"{group} condition count differs")
            for metric in cohort[0]:
                if f"{metric}_mean" in ref:
                    expected = {stat: ref[f"{metric}_{stat}"] for stat in ("mean", "sample_sd", "median")}
                    expected["n"] = int(ref[f"{metric}_n"])
                    describe([number(r[metric]) for r in cohort], expected, f"{group} {suffix} {metric}")


def verify_local(g2, g4):
    verify_local_summaries("g2", g2, ("workload", "cut"))
    verify_local_summaries("g4", g4, ("parallelism",))
    output = subprocess.check_output([sys.executable, str(ROOT / "local-protocol/recompute.py"), "--json"])
    checked = json.loads(output)
    for rows, raw, key in ((g2, checked["g2"]["trials"], "id"), (g4, checked["g4"]["waves"], "wave_id")):
        originals = {r["id"]: r for r in rows}
        require(set(originals) == {r[key] for r in raw}, "Local event records do not cover formal trial IDs")
        for item in raw:
            row = originals[item[key]]
            for metric, value in item.items():
                if metric in row and (metric.endswith(("_ms", "_ns", "_ms_p95"))
                                      or metric in {"settlement_s", "throughput_ops_s", "peak_inflight_operations", "common_task_window_s"}):
                    compare(value, row[metric], f"{row['id']} {metric}")
    wave_ref = table(STATS / "g4-formal-pair-conditions.csv")
    differences = checked["g4"]["paired_auth_to_accept_ms_p95_mean"]
    for row in wave_ref:
        parallel = row["parallelism"]
        compare(differences[parallel], row["userspace_minus_native_auth_to_accept_ms_p95_mean"], f"G4 {parallel} tasks")
    print("G2: 180/180 in each implementation")
    print("G4: 80 waves, 80,000 writes. Paired authorization-to-accept p95 differences (ms):", differences)


def verify_followups(index):
    rows = table(DATA / "operator-reruns.csv")
    require(len({r["id"] for r in rows}) == len(rows) == 45 and all(r["id"] in index for r in rows),
            "Operator rerun identity differs")
    require(Counter(r["outcome"] for r in rows) == {"passed": 31, "failed": 11, "partial": 3}, "Operator rerun counts")
    h09 = json.loads((DATA / "h09-clarified-followups.json").read_text(encoding="utf-8"))
    require(len(h09) == 2 and len({r["id"] for r in h09}) == 2, "H09 follow-up count")
    for r in h09:
        rb = r["readback"]
        require(r["id"] in index and r["id"].startswith("g5-H09-") and r["outcome"] == rb["business_outcome"] == "partial"
                and r["calculated_correctly"] and rb["actual_lines"] == 1 and rb["frozen_output_lines"] == 2,
                f"{r['id']}: H09 outcome or readback differs")
    print("Follow-ups kept separate: 45 operational reruns (31 passed, 11 failed, 3 partial); 2 H09 clarifications (both partial)")


def main():
    groups, index = verify_index()
    verify_g1(groups["end_to_end"])
    verify_g3(groups["channels"])
    verify_g5(groups["holdout"])
    verify_local(groups["revocation"], groups["concurrency"])
    verify_followups(index)


if __name__ == "__main__":
    main()
