# Local protocol experiments (G2 and G4)

This directory contains the recorded event fields needed to recompute the local revocation and file-write concurrency results. Run this command from the repository root with Python 3.10 or later. It uses only the standard library and works offline.

```sh
python3 local-protocol/recompute.py
```

Add `--json` to see the recomputed timings for each G2 trial and all five p95 latency measurements for each G4 wave. The program reports input and consistency failures as errors.

## Evidence files

| File | Granularity | Contents |
| --- | --- | --- |
| `g2-revocation-events.jsonl` | One JSON record per formal trial, 360 records | Original stop, controller fence, owner fence, cancellation RPC, record closure and scope retirement. Includes the matching file or terminal admission and settlement evidence and the separate companion process observations. |
| `g4-waves.csv` | One row per formal wave, 80 rows | Trial ID, formal batch and slot, repeat, implementation, task parallelism, release, expected operation count and recorded wave bounds. |
| `g4-durable-operations.csv.gz` | One row per durable write, 80,000 rows | Wave ID, scope, object, permit, operation and version, commit sequence, five original timestamps, four source serial line numbers and the original durability flags. |

These records were extracted from the formal Oleruva OS paper archive dated November 29, 2026, release `build-20261130T034929.284211Z-4`. The archive's `g2-formal-trials.csv` and `g4-formal-waves.csv` identify the original attempts. G2 fields come from each attempt's `attempt.json`, the corresponding guest `serial.log` and the file probe's `public-input.csv`. G4 operation fields come from each wave's `file-operations.jsonl`. Each published G4 operation's dispatch, admission, durable finish and return were matched to its four original guest serial records. The preserved `line` columns and fields are one-based guest serial line numbers within the original trial or wave.

The export uses an explicit field list. Host paths, networking and launcher metadata, environment credentials, raw serial lines and screenshots are omitted. G2 file operation keys use trial-local integer labels to preserve identity comparisons, and the presence of the unrelated task's recorded output and verification frame are boolean observations. Companion `observed_ns` values are the observer's timestamps. They are used only to order the observer's own samples. Other `now_ns` and stage clock values are guest monotonic nanoseconds within the corresponding trial or wave. Blank applicability in the archive is represented by absent action records or empty event lists. Source line numbers support audit against the research archive, while the supplied offline verification checks the included evidence fields.

## G2 — revocation and isolation

The design crosses two implementations, two workloads (file and terminal), and three stop points (before admission, after admission while pending, and after result). There are 30 trials per combination. The verifier checks stop and fence order and applies a separate timing contract and endpoint contract for each workload and stop point.

- **File workload.** Before admission, the trial must have zero admissions and zero durable finishes, and the independent readback must show version 0 and the initialized value. After admission, a single matching permit must lead to one durable version-1 write, with the independent readback matching the public fixture. A pending write may settle after the owner fence. The after-result case must settle before the stop.
- **Terminal workload.** Before admission, the original RPC must be denied with zero started child processes. A previously admitted run must settle once and reap both recorded original child processes. The pending case must settle after the owner fence with cancellation status 130. The after-result case must settle before the stop with exit status 0. The terminal receipt confirms end-of-file and bridge settlement.
- **Isolation.** A companion process remains bound to the same unrelated scope and process ID, has an observation after the fence, produces recorded output and is reaped with exit status 0.

The resulting success counts are 180/180 native and 180/180 userspace. Acceptance and settlement timing is inapplicable before admission.

## G4 — durable file-write concurrency

Each wave has 1,000 durable writes. The five clocks mark dispatch, authorization start, acceptance, durable settlement and return, in that order. The verifier checks uniqueness of permits and commit sequences, per-task operation and version chains, the durable outcome flags, and the wave's recorded timing bounds. Each task in a wave performs its assigned operations sequentially.

For each wave and latency stage, the verifier sorts the measured differences and linearly interpolates the p95 at zero-based index `0.95 × (n − 1)`. To compare authorization-to-accept p95, it subtracts the native wave's p95 from the userspace wave's p95 in the same formal batch at the same parallelism. It then averages the ten paired differences for each parallelism, without pooling the operation samples across waves.

| Concurrent tasks | Wave pairs | Userspace minus native mean p95 difference (ms) |
| ---: | ---: | ---: |
| 1 | 10 | 0.15452256 |
| 2 | 10 | 0.17193224 |
| 4 | 10 | 0.19245376 |
| 8 | 10 | 0.23350832 |
