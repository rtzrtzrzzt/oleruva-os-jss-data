# Oleruva OS experimental data

Version 1.0.0 accompanies the study **Oleruva OS：智能体与内核协同的任务中心型操作系统** by 王桐桐, 任天卓 and 刘辉翔. The files contain measurements from Oleruva OS ARM64 build `build-20261130T034929.284211Z-4`. All 1,150 formal trials have a stable ID and a recorded outcome. Separate files document 45 operational reruns and two follow-ups that clarified the H09 collaboration prompt.

## Cite the dataset

王桐桐, 任天卓, 刘辉翔 (2026). *Oleruva OS: Experimental data for a task-centric operating system with agent–kernel coordination* (version 1.0.0). Zenodo. [Version DOI](https://doi.org/10.5281/zenodo.24867234).

## Recompute the reported results

Unpack the full release, open a terminal in its top-level directory and run the following command with Python 3.10 or newer. It uses only the standard library and works offline.

```sh
python3 verify.py
```

| Group | Formal trials | Trial table | Other evidence and comparisons |
| --- | ---: | --- | --- |
| G1 — end-to-end tasks | 210 | [Nine desktop task scenarios](data/g1-formal-trials.csv) | [Per-turn timings](data/g1-formal-turns.csv) and [scenario statistics](statistics/g1-formal-conditions.json) |
| G2 — revocation | 360 | [File and terminal trials](data/g2-formal-trials.csv) | [Event-level checks](local-protocol/README.md) and [same-batch pairs](statistics/g2-formal-pairs.csv) |
| G3 — desktop interaction channels | 320 | [Condition, profile and repeat](data/g3-formal-trials.csv) | [Condition statistics and paired differences](statistics/g3-formal-conditions.json) |
| G4 — concurrent durable writes | 80 waves | [Wave measurements](data/g4-formal-waves.csv) | [80,000 operations with five timestamps](local-protocol/README.md), [task resource samples](data/g4-formal-task-resources.csv) and [paired comparisons](statistics/g4-formal-pair-conditions.csv) |
| G5 — held-out desktop tasks | 180 | [60 questions with three repetitions each](data/g5-formal-trials.csv) | [Frozen prompts, scoring rules and terminal evidence](benchmark/README.md), [per-turn timings](data/g5-formal-turns.csv) and [question-level results](statistics/g5-formal-conditions.json) |

The verifier reconciles the index with all five trial tables. It checks scenario and question outcome counts, sample sizes, means, medians and sample standard deviations for the measures it compares. It recomputes the same-batch channel comparisons and their paired success bounds, checks the G2 and G4 implementation pairs, and checks the G2 event sequences and G4 wave p95 values against the recorded measurements. The benchmark verifier also reconstructs the evidence categories for all 30 terminal trials.

## Reading the files

- The [formal trial index](data/formal-trial-index.csv) identifies the formal population. `group` is the study group, `batch` and `slot` locate the scheduled run within its group, and `condition` holds the frozen design fields in JSON. The group table and index join on `id`. Different groups can share a batch number. `original_business` records the original label and `reviewed_business` records the settled label used in the paper. `runner_status` describes the recording process. Raw host and guest clocks have separate origins and apply within the recorded trial.
- All 1,150 IDs contribute to the overall outcomes. There were 1,012 passes, 78 failures, 14 partial completions, 21 timeouts, 12 incomplete trials and 13 trials with missing evidence. Blank numeric cells represent missing or inapplicable measurements. Durations carry a unit suffix (`_s`, `_ms` or `_ns`). Memory is in KiB. A column containing `upper` records an upper bound on elapsed time.
- In G1, `has_supplemental_scope_readback` identifies a supplementary reading excluded from the original scope resource aggregates. Scenario IDs correspond to joint editing (`collab`), background counter (`counter`), equipment-lending application (`delivery`), terminal job control (`job`), window layout (`layout`), silent patrol, suggestion patrol, procurement summary (`purchase`) and revised file-sorting objective (`sort`). G1 had 178 passes, including 22 of 30 application deliveries.
- In G3, each pair shares its desktop condition, batch and repeat. A paired numerical metric uses repeats with measurements on both sides. Adding the semantic and business channels to the visual/input baseline decreased mean applied input steps by 1.80, 2.00, 2.00 and 1.79 across the foreground, covered, twin-window and human-takeover conditions. The respective paired sample sizes were 20, 20, 20 and 19.
- In G4, a wave has 1,000 durable operations. At 1, 2, 4 and 8 tasks, the mean userspace-minus-native differences in within-wave authorization-to-accept p95 were 0.155, 0.172, 0.192 and 0.234 ms across ten pairs per parallelism.
- G5 had 84 passes across 180 repetitions. Of 60 questions, 41 passed at least once and 13 passed all three times. Trial outcomes include runs whose host evidence needed review. Numeric G5 aggregates exclude those unresolved host measurements. For category resource and reply-time results, each question with an eligible measurement contributes its within-question mean.
- [Operational reruns](data/operator-reruns.csv) reuse original trial IDs so readers can look up the original outcome and the original and actual CPU-core assignments. They yielded 31 passes, 11 failures and three partial completions. [The two H09 follow-ups](data/h09-clarified-followups.json) include the clarified prompt, handoff duration and independently read output. Both achieved partial completion. They are counted separately from the 1,150 formal trials.

## Scope of the deposit

The deposited tables and structured event records support offline checks of the reported statistical results. The G5 benchmark includes the frozen original Chinese prompts, associated acceptance criteria and selected evidence from the guest. Full host logs, original screen captures, complete guest disks, the full OS build and access to the model service are held outside this deposit. A fresh end-to-end system run or an independent visual rescoring requires additional materials from the authors. Source locators in individual records refer to the researchers’ retained archive.

Public download is available. The authors reserve all rights in their original data and scripts. See the [rights statement](RIGHTS.md) and [third-party notice](benchmark/NOTICE-littlefs.md).
