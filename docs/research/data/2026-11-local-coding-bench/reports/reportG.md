# claude1-runG-symptoms

33 rows of an expected 33 (11 turn(s) x 3 variant(s) x 1 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `noted` | 11 | 2 | 0.18 | 0.18 |
| `planned-test` | 11 | 7 | 0.64 | 0.64 |
| `told` | 11 | 8 | 0.73 | 0.73 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `noted` | `cost_usd` | 11 | 0.000 | 0.000 | 0.000 | 0.000 |
| `noted` | `turns` | 11 | 1.000 | 1.000 | 1.000 | 0.000 |
| `noted` | `wall_clock_s` | 11 | 1085.106 | 331.700 | 1804.650 | 1472.950 |
| `noted` | `diff_files_touched` | 11 | 1.364 | 0.000 | 2.000 | 2.000 |
| `noted` | `diff_lines_changed` | 11 | 11.727 | 0.000 | 53.000 | 53.000 |
| `noted` | `file_overlap_precision` | 8 | 0.938 | 0.500 | 1.000 | 0.500 |
| `noted` | `file_overlap_recall` | 8 | 0.833 | 0.500 | 1.000 | 0.500 |
| `planned-test` | `cost_usd` | 11 | 0.027 | 0.010 | 0.080 | 0.070 |
| `planned-test` | `turns` | 11 | 2.000 | 2.000 | 2.000 | 0.000 |
| `planned-test` | `wall_clock_s` | 11 | 677.290 | 226.202 | 1535.053 | 1308.852 |
| `planned-test` | `diff_files_touched` | 11 | 2.273 | 0.000 | 4.000 | 4.000 |
| `planned-test` | `diff_lines_changed` | 11 | 40.545 | 0.000 | 86.000 | 86.000 |
| `planned-test` | `file_overlap_precision` | 10 | 0.775 | 0.500 | 1.000 | 0.500 |
| `planned-test` | `file_overlap_recall` | 10 | 0.833 | 0.500 | 1.000 | 0.500 |
| `told` | `cost_usd` | 11 | 0.000 | 0.000 | 0.000 | 0.000 |
| `told` | `turns` | 11 | 1.000 | 1.000 | 1.000 | 0.000 |
| `told` | `wall_clock_s` | 11 | 1030.169 | 262.927 | 1804.549 | 1541.622 |
| `told` | `diff_files_touched` | 11 | 1.545 | 0.000 | 2.000 | 2.000 |
| `told` | `diff_lines_changed` | 11 | 15.364 | 0.000 | 39.000 | 39.000 |
| `told` | `file_overlap_precision` | 10 | 0.950 | 0.500 | 1.000 | 0.500 |
| `told` | `file_overlap_recall` | 10 | 0.717 | 0.333 | 1.000 | 0.667 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`noted`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `noted` | `planned-test` | `told` | flips |
| --- | --- | --- | --- | --- | --- |
| `014a041dd90d791d57ce0d8fdd04d1220c4c8db4` | fail | 0/1 | 1/1 | 1/1 | planned-test: fail→pass; told: fail→pass |
| `14c31b09ec224e1a2c60ddf112e587a3de5eb752` | fail | 0/1 | 1/1 | 1/1 | planned-test: fail→pass; told: fail→pass |
| `4d7e228dcc5dc467c055cd3894257eb09f48d828` | fail | 0/1 | 0/1 | 0/1 | — |
| `4e33b878197b3268349d53997bb7d6543cebc738` | fail | 0/1 | 0/1 | 1/1 | told: fail→pass |
| `56a46a2f85e60c4689bc8221addfc0f6aefc6cb1` | fail | 0/1 | 1/1 | 1/1 | planned-test: fail→pass; told: fail→pass |
| `5e5ce0638244cdf1f8396ff03b3ba597b08e4b94` | fail | 1/1 | 1/1 | 1/1 | — |
| `92d22cb97186c4ce50faa0bb1da6f06274e74baa` | fail | 0/1 | 0/1 | 1/1 | told: fail→pass |
| `9a5bf5d1f411753a57ee56edc3e25a175861f46b` | fail | 0/1 | 1/1 | 0/1 | planned-test: fail→pass |
| `9b852484c651d67b16480dfaea1206f7fce36683` (trivial) | pass | — | — | — | — |
| `a865a3ae95c363b5dac27438cc127d4bd829c0a5` | fail | 0/1 | 1/1 | 1/1 | planned-test: fail→pass; told: fail→pass |
| `b220748b92ebd6dbc4c5041b1f6a3cf526df82bc` | fail | 1/1 | 1/1 | 1/1 | — |
| `cadce0f78eb3c1a9494171725ffeb7cee00ac5f3` | fail | 0/1 | 0/1 | 0/1 | — |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |
| `planned-test` | 5 | 0 |
| `told` | 6 | 0 |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `noted` | 0.000 | 2 | 0.000 |
| `planned-test` | 0.301 | 7 | 0.043 |
| `told` | 0.000 | 8 | 0.000 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
