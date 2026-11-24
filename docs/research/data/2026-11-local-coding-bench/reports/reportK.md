# claude1-runG-symptoms

44 rows of an expected 44 (11 turn(s) x 4 variant(s) x 1 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `told` | 11 | 8 | 0.73 | 0.73 |
| `told-docs` | 11 | 9 | 0.82 | 0.82 |
| `told-memory` | 11 | 4 | 0.36 | 0.36 |
| `told-both` | 11 | 6 | 0.55 | 0.55 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `told` | `cost_usd` | 11 | 0.000 | 0.000 | 0.000 | 0.000 |
| `told` | `turns` | 11 | 1.000 | 1.000 | 1.000 | 0.000 |
| `told` | `wall_clock_s` | 11 | 975.470 | 262.927 | 1804.549 | 1541.622 |
| `told` | `diff_files_touched` | 11 | 1.636 | 0.000 | 3.000 | 3.000 |
| `told` | `diff_lines_changed` | 11 | 18.909 | 0.000 | 48.000 | 48.000 |
| `told` | `file_overlap_precision` | 10 | 0.917 | 0.500 | 1.000 | 0.500 |
| `told` | `file_overlap_recall` | 10 | 0.717 | 0.333 | 1.000 | 0.667 |
| `told-docs` | `cost_usd` | 11 | 0.000 | 0.000 | 0.000 | 0.000 |
| `told-docs` | `turns` | 11 | 1.000 | 1.000 | 1.000 | 0.000 |
| `told-docs` | `wall_clock_s` | 11 | 1070.328 | 245.254 | 1805.493 | 1560.239 |
| `told-docs` | `diff_files_touched` | 11 | 1.364 | 0.000 | 2.000 | 2.000 |
| `told-docs` | `diff_lines_changed` | 11 | 13.818 | 0.000 | 40.000 | 40.000 |
| `told-docs` | `file_overlap_precision` | 9 | 0.944 | 0.500 | 1.000 | 0.500 |
| `told-docs` | `file_overlap_recall` | 9 | 0.704 | 0.500 | 1.000 | 0.500 |
| `told-memory` | `cost_usd` | 11 | 0.000 | 0.000 | 0.000 | 0.000 |
| `told-memory` | `turns` | 11 | 1.000 | 1.000 | 1.000 | 0.000 |
| `told-memory` | `wall_clock_s` | 11 | 1159.881 | 212.051 | 1805.159 | 1593.107 |
| `told-memory` | `diff_files_touched` | 11 | 1.273 | 0.000 | 3.000 | 3.000 |
| `told-memory` | `diff_lines_changed` | 11 | 12.636 | 0.000 | 45.000 | 45.000 |
| `told-memory` | `file_overlap_precision` | 9 | 1.000 | 1.000 | 1.000 | 0.000 |
| `told-memory` | `file_overlap_recall` | 9 | 0.704 | 0.333 | 1.000 | 0.667 |
| `told-both` | `cost_usd` | 11 | 0.000 | 0.000 | 0.000 | 0.000 |
| `told-both` | `turns` | 11 | 1.000 | 1.000 | 1.000 | 0.000 |
| `told-both` | `wall_clock_s` | 11 | 1107.070 | 425.443 | 1812.744 | 1387.301 |
| `told-both` | `diff_files_touched` | 11 | 1.273 | 0.000 | 2.000 | 2.000 |
| `told-both` | `diff_lines_changed` | 11 | 15.091 | 0.000 | 42.000 | 42.000 |
| `told-both` | `file_overlap_precision` | 8 | 0.938 | 0.500 | 1.000 | 0.500 |
| `told-both` | `file_overlap_recall` | 8 | 0.771 | 0.500 | 1.000 | 0.500 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`told`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `told` | `told-docs` | `told-memory` | `told-both` | flips |
| --- | --- | --- | --- | --- | --- | --- |
| `014a041dd90d791d57ce0d8fdd04d1220c4c8db4` | fail | 1/1 | 1/1 | 0/1 | 1/1 | told-memory: pass→fail |
| `14c31b09ec224e1a2c60ddf112e587a3de5eb752` | fail | 1/1 | 1/1 | 0/1 | 1/1 | told-memory: pass→fail |
| `4d7e228dcc5dc467c055cd3894257eb09f48d828` | fail | 0/1 | 0/1 | 0/1 | 0/1 | — |
| `4e33b878197b3268349d53997bb7d6543cebc738` | fail | 1/1 | 1/1 | 0/1 | 0/1 | told-memory: pass→fail; told-both: pass→fail |
| `56a46a2f85e60c4689bc8221addfc0f6aefc6cb1` | fail | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `5e5ce0638244cdf1f8396ff03b3ba597b08e4b94` | fail | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `92d22cb97186c4ce50faa0bb1da6f06274e74baa` | fail | 1/1 | 0/1 | 0/1 | 0/1 | told-docs: pass→fail; told-memory: pass→fail; told-both: pass→fail |
| `9a5bf5d1f411753a57ee56edc3e25a175861f46b` | fail | 0/1 | 1/1 | 1/1 | 0/1 | told-docs: fail→pass; told-memory: fail→pass |
| `9b852484c651d67b16480dfaea1206f7fce36683` (trivial) | pass | — | — | — | — | — |
| `a865a3ae95c363b5dac27438cc127d4bd829c0a5` | fail | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `b220748b92ebd6dbc4c5041b1f6a3cf526df82bc` | fail | 1/1 | 1/1 | 0/1 | 1/1 | told-memory: pass→fail |
| `cadce0f78eb3c1a9494171725ffeb7cee00ac5f3` | fail | 0/1 | 1/1 | 0/1 | 0/1 | told-docs: fail→pass |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |
| `told-docs` | 2 | 1 |
| `told-memory` | 1 | 5 |
| `told-both` | 0 | 2 |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `told` | 0.000 | 8 | 0.000 |
| `told-docs` | 0.000 | 9 | 0.000 |
| `told-memory` | 0.000 | 4 | 0.000 |
| `told-both` | 0.000 | 6 | 0.000 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
