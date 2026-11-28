# claude1-runQ-told-vs-opus-test

44 rows of an expected 44 (11 turn(s) x 2 variant(s) x 2 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `told` | 22 | 11 | 0.50 | 0.45, 0.55 |
| `opus-test-told` | 22 | 9 | 0.41 | 0.45, 0.36 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `told` | `cost_usd` | 22 | 0.000 | 0.000 | 0.000 | 0.000 |
| `told` | `turns` | 22 | 1.000 | 1.000 | 1.000 | 0.000 |
| `told` | `wall_clock_s` | 22 | 924.653 | 19.919 | 1804.917 | 1784.998 |
| `told` | `diff_files_touched` | 22 | 1.636 | 0.000 | 4.000 | 4.000 |
| `told` | `diff_lines_changed` | 22 | 15.727 | 0.000 | 82.000 | 82.000 |
| `told` | `file_overlap_precision` | 19 | 0.904 | 0.500 | 1.000 | 0.500 |
| `told` | `file_overlap_recall` | 19 | 0.711 | 0.333 | 1.000 | 0.667 |
| `opus-test-told` | `cost_usd` | 22 | 0.000 | 0.000 | 0.000 | 0.000 |
| `opus-test-told` | `turns` | 22 | 2.000 | 2.000 | 2.000 | 0.000 |
| `opus-test-told` | `wall_clock_s` | 22 | 633.083 | 95.147 | 1862.775 | 1767.628 |
| `opus-test-told` | `diff_files_touched` | 22 | 2.091 | 1.000 | 4.000 | 3.000 |
| `opus-test-told` | `diff_lines_changed` | 22 | 33.864 | 9.000 | 90.000 | 81.000 |
| `opus-test-told` | `file_overlap_precision` | 22 | 0.758 | 0.000 | 1.000 | 1.000 |
| `opus-test-told` | `file_overlap_recall` | 22 | 0.720 | 0.000 | 1.000 | 1.000 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`told`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `told` | `opus-test-told` | flips |
| --- | --- | --- | --- | --- |
| `014a041dd90d791d57ce0d8fdd04d1220c4c8db4` | fail | 1/2 | 1/2 | — |
| `14c31b09ec224e1a2c60ddf112e587a3de5eb752` | fail | 0/2 | 0/2 | — |
| `4d7e228dcc5dc467c055cd3894257eb09f48d828` | fail | 0/2 | 0/2 | — |
| `4e33b878197b3268349d53997bb7d6543cebc738` | fail | 2/2 | 1/2 | opus-test-told: pass→fail |
| `56a46a2f85e60c4689bc8221addfc0f6aefc6cb1` | fail | 1/2 | 2/2 | opus-test-told: fail→pass |
| `5e5ce0638244cdf1f8396ff03b3ba597b08e4b94` | fail | 2/2 | 0/2 | opus-test-told: pass→fail |
| `92d22cb97186c4ce50faa0bb1da6f06274e74baa` | fail | 1/2 | 0/2 | opus-test-told: pass→fail |
| `9a5bf5d1f411753a57ee56edc3e25a175861f46b` | fail | 0/2 | 2/2 | opus-test-told: fail→pass |
| `9b852484c651d67b16480dfaea1206f7fce36683` (trivial) | pass | — | — | — |
| `a865a3ae95c363b5dac27438cc127d4bd829c0a5` | fail | 2/2 | 1/2 | opus-test-told: pass→fail |
| `b220748b92ebd6dbc4c5041b1f6a3cf526df82bc` | fail | 1/2 | 0/2 | opus-test-told: pass→fail |
| `cadce0f78eb3c1a9494171725ffeb7cee00ac5f3` | fail | 1/2 | 2/2 | opus-test-told: fail→pass |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |
| `opus-test-told` | 3 | 5 |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `told` | 0.000 | 11 | 0.000 |
| `opus-test-told` | 0.000 | 9 | 0.000 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
