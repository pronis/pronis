# claude1-runL60-testfirst

11 rows of an expected 11 (11 turn(s) x 1 variant(s) x 1 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `told-60` | 11 | 3 | 0.27 | 0.27 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `told-60` | `cost_usd` | 11 | 0.000 | 0.000 | 0.000 | 0.000 |
| `told-60` | `turns` | 11 | 1.000 | 1.000 | 1.000 | 0.000 |
| `told-60` | `wall_clock_s` | 11 | 1298.173 | 50.805 | 3604.023 | 3553.218 |
| `told-60` | `diff_files_touched` | 11 | 1.727 | 0.000 | 3.000 | 3.000 |
| `told-60` | `diff_lines_changed` | 11 | 44.000 | 0.000 | 78.000 | 78.000 |
| `told-60` | `file_overlap_precision` | 9 | 0.796 | 0.500 | 1.000 | 0.500 |
| `told-60` | `file_overlap_recall` | 9 | 0.759 | 0.333 | 1.000 | 0.667 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`told-60`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `told-60` | flips |
| --- | --- | --- | --- |
| `014a041dd90d791d57ce0d8fdd04d1220c4c8db4` | fail | 0/1 | — |
| `14c31b09ec224e1a2c60ddf112e587a3de5eb752` | fail | 0/1 | — |
| `4d7e228dcc5dc467c055cd3894257eb09f48d828` | fail | 0/1 | — |
| `4e33b878197b3268349d53997bb7d6543cebc738` | fail | 0/1 | — |
| `56a46a2f85e60c4689bc8221addfc0f6aefc6cb1` | fail | 1/1 | — |
| `5e5ce0638244cdf1f8396ff03b3ba597b08e4b94` | fail | 0/1 | — |
| `92d22cb97186c4ce50faa0bb1da6f06274e74baa` | fail | 0/1 | — |
| `9a5bf5d1f411753a57ee56edc3e25a175861f46b` | fail | 0/1 | — |
| `9b852484c651d67b16480dfaea1206f7fce36683` (trivial) | pass | — | — |
| `a865a3ae95c363b5dac27438cc127d4bd829c0a5` | fail | 1/1 | — |
| `b220748b92ebd6dbc4c5041b1f6a3cf526df82bc` | fail | 1/1 | — |
| `cadce0f78eb3c1a9494171725ffeb7cee00ac5f3` | fail | 0/1 | — |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `told-60` | 0.000 | 3 | 0.000 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
