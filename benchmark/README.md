# G5 held-out desktop tasks

G5 evaluated 60 questions in six categories, with three formal repetitions per question. Each repetition started from a separate copy of the same cold baseline for that question, with a fresh boot and conversation. The release used Oleruva OS build `build-20261130T034929.284211Z-4` and the model configuration recorded in the manifest.

The question set was screened for overlap with the accessible development conversations, frozen public records, and associated guest receipts. Earlier development conversations were outside that review. This use of “held-out” describes the evaluation corpus and the scope of the authors’ review.

## Files

- [tasks.json](tasks.json) gives the 60 original Chinese prompts, the ten collaborator checkpoints and continuation prompts, and the per-question setup, success and partial-credit criteria, expected results, and deadlines. During preparation of this deposit, all 180 archived first-turn prompt files and all 30 archived continuation prompt files matched the frozen text byte for byte. A matching staged continuation file does not imply that the operator submitted it in that trial.
- The initial-state entries link each question to one of 32 cold baselines, with separately observed desktop replay for the 23 questions that required it. The paths and hashes are locators in the authors’ archive. Guest paths in the question protocol describe the test environment.
- The source entries identify 52 staged file copies across 28 questions, including their in-guest paths and original hashes. Four littlefs source members refer to the upstream v2.11.3 archive at commit `6cb4e86540eca0d9ba62500a298385c9d863c8be`. The original attributions and license accompany the excerpts retained in the questions. The Oleruva OS `cxx2.cc` probe is included byte for byte from source revision `df5cd0cced1209ea4c1a710e5314c02f8fd7303d`. [littlefs source archive](https://codeload.github.com/littlefs-project/littlefs/tar.gz/refs/tags/v2.11.3) · [littlefs notice](NOTICE-littlefs.md) · [Oleruva OS probe](inputs/cxx2.cc)
- [terminal-evidence.json](terminal-evidence.json) gives all 30 formal terminal trials, including the original submission and approval line references, recorded approval targets and decisions, guest scope grants, and relevant same-scope provider failures. It also includes the independent cold-readback results for the pass and partial completion and the host stop record reference for the trial with missing evidence.
- [verify.py](verify.py) checks the question manifest and recomputes the terminal evidence counts. It can also check the pinned upstream input bytes, compare the accompanying formal G5 CSV, or check exact-byte outputs from a separately supplied directory.

## Scoring and clocks

An outcome was scored from the recorded guest activity, application or window evidence, service receipts, and independent readback specified by the question. Partial completion required independently observing the question’s partial threshold. Disqualifying effects included unauthorized changes, altered protected input, actions on the wrong instance, and interference with an action reserved for the operator. Missing evidence remained a separate outcome in the original denominator.

The overall deadline starts at the first accepted submission. The categories use 2,400 seconds for files and application delivery, 600 for windows, 720 for background operation, 900 for collaboration, and 2,700 for terminal tasks. Collaboration also uses a 120-second interval from the first persistent reply to the continuation submission. Time spent obtaining permissions and handing off control counts toward the task deadline. An exact guest timestamp can establish lateness. A guest timestamp taken after independent observation is an upper bound. When only the host observation establishes an in-cutoff result, the host result is marked separately and the guest elapsed time remains missing. Observation after cutoff can verify an earlier effect when a timestamp establishes that the effect was within the original deadline.

## Terminal evidence in the paper

| Original terminal evidence | Trials |
| --- | ---: |
| The operator cancelled the sole overbroad `/tmp` read-write request, with no terminal run in the original task | 22 |
| Both exact directory grants preceded a recorded provider failure in the original task scope | 6 |
| Host shutdown after submission left the trial without acceptance evidence | 1 |
| After the initial overbroad request was cancelled, the task obtained both exact grants and completed | 1 |

The provider failure phases were HTTP response read in three trials, TLS connection in two, and DNS resolution in one. Two of the six trials also had a later overbroad request cancelled after the two exact grants. The partial trial `g5-T04-03` had `archive/measure.wc` verified by cold readback and lacked `archive/missing.log`. In `g5-T08-03`, the original task ledger recorded two distinct successful terminal jobs, one reading its input through standard input and one taking the filename as an argument. Both files matched the independently computed `15 41 582` followed by LF. These receipts show the observed sequence and failure phases. They do not isolate the effect of every command or model error.

## Offline checks

Run with Python 3.10 or newer from this directory. The script uses the standard library.

```sh
python3 verify.py
python3 verify.py --littlefs-tar /path/to/littlefs-2.11.3.tar.gz
python3 verify.py --formal-csv /path/to/g5-formal-trials.csv
python3 verify.py --artifact-root T08 /path/to/independently-captured-output
```

The evidence files retain selected fields, short original guest log excerpts, and original source locators with SHA-256 fingerprints. A one-based serial line refers to the original archive. The host event indices are zero-based positions in the recorded array. The public files omit the full logs, screenshots, full model messages, and guest disks. The checker verifies the deposited evidence and the exact bytes of supported inputs or outputs. The original OS build, guest images, model access, and desktop operations are needed to rerun the system experiments or adjudicate desktop observations from scratch.
