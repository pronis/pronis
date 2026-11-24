# claude1-runN2-rejected

14 rows of an expected 14 (7 turn(s) x 2 variant(s) x 1 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `lane-opus-plan` | 7 | 2 | 0.29 | 0.29 |
| `lane-tiiny-plan` | 7 | 3 | 0.43 | 0.43 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `lane-opus-plan` | `cost_usd` | 7 | 0.208 | 0.104 | 0.301 | 0.197 |
| `lane-opus-plan` | `turns` | 7 | 3.286 | 3.000 | 4.000 | 1.000 |
| `lane-opus-plan` | `wall_clock_s` | 7 | 1821.941 | 724.074 | 2810.276 | 2086.202 |
| `lane-opus-plan` | `diff_files_touched` | 7 | 0.857 | 0.000 | 3.000 | 3.000 |
| `lane-opus-plan` | `diff_lines_changed` | 7 | 13.286 | 0.000 | 49.000 | 49.000 |
| `lane-opus-plan` | `file_overlap_precision` | 2 | 0.833 | 0.667 | 1.000 | 0.333 |
| `lane-opus-plan` | `file_overlap_recall` | 2 | 1.000 | 1.000 | 1.000 | 0.000 |
| `lane-tiiny-plan` | `cost_usd` | 7 | 0.231 | 0.168 | 0.316 | 0.148 |
| `lane-tiiny-plan` | `turns` | 7 | 3.429 | 3.000 | 4.000 | 1.000 |
| `lane-tiiny-plan` | `wall_clock_s` | 7 | 1170.542 | 374.729 | 2520.868 | 2146.139 |
| `lane-tiiny-plan` | `diff_files_touched` | 7 | 1.429 | 0.000 | 4.000 | 4.000 |
| `lane-tiiny-plan` | `diff_lines_changed` | 7 | 24.571 | 0.000 | 80.000 | 80.000 |
| `lane-tiiny-plan` | `file_overlap_precision` | 4 | 0.917 | 0.667 | 1.000 | 0.333 |
| `lane-tiiny-plan` | `file_overlap_recall` | 4 | 0.875 | 0.500 | 1.000 | 0.500 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`lane-opus-plan`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `lane-opus-plan` | `lane-tiiny-plan` | flips |
| --- | --- | --- | --- | --- |
| `0b6452afeef37ca37b4a39f26a663a64010a294f` | fail | 0/1 | 1/1 | lane-tiiny-plan: fail→pass |
| `1c0f895991d545e879abecb405763f512077d8b8` | fail | 1/1 | 0/1 | lane-tiiny-plan: pass→fail |
| `21692bb0f360d6fff85783fd526864db6ff97033` | fail | 0/1 | 0/1 | — |
| `8a39f44566e2ec17bd46d95b3bc3c15925da0624` | fail | 0/1 | 0/1 | — |
| `a0d7472a274a88d91cc7641333b7f7c1bbc2a9a2` | fail | 0/1 | 1/1 | lane-tiiny-plan: fail→pass |
| `ae26333b3900f5f84ea99815b7e97349cfa436c1` | fail | 1/1 | 1/1 | — |
| `e054984d412b3080009fea02aaccc4ae7519a0b1` | fail | 0/1 | 0/1 | — |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |
| `lane-tiiny-plan` | 2 | 1 |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `lane-opus-plan` | 1.457 | 2 | 0.728 |
| `lane-tiiny-plan` | 1.620 | 3 | 0.540 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
