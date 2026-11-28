# claude1-runO-opus-test-told

11 rows of an expected 11 (11 turn(s) x 1 variant(s) x 1 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `opus-test-told` | 11 | 9 | 0.82 | 0.82 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `opus-test-told` | `cost_usd` | 11 | 0.000 | 0.000 | 0.000 | 0.000 |
| `opus-test-told` | `turns` | 11 | 2.000 | 2.000 | 2.000 | 0.000 |
| `opus-test-told` | `wall_clock_s` | 11 | 729.080 | 213.962 | 1842.670 | 1628.708 |
| `opus-test-told` | `diff_files_touched` | 11 | 2.273 | 1.000 | 3.000 | 2.000 |
| `opus-test-told` | `diff_lines_changed` | 11 | 34.273 | 13.000 | 82.000 | 69.000 |
| `opus-test-told` | `file_overlap_precision` | 11 | 0.818 | 0.500 | 1.000 | 0.500 |
| `opus-test-told` | `file_overlap_recall` | 11 | 0.818 | 0.333 | 1.000 | 0.667 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`opus-test-told`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `opus-test-told` | flips |
| --- | --- | --- | --- |
| `014a041dd90d791d57ce0d8fdd04d1220c4c8db4` | fail | 1/1 | — |
| `14c31b09ec224e1a2c60ddf112e587a3de5eb752` | fail | 1/1 | — |
| `4d7e228dcc5dc467c055cd3894257eb09f48d828` | fail | 0/1 | — |
| `4e33b878197b3268349d53997bb7d6543cebc738` | fail | 1/1 | — |
| `56a46a2f85e60c4689bc8221addfc0f6aefc6cb1` | fail | 1/1 | — |
| `5e5ce0638244cdf1f8396ff03b3ba597b08e4b94` | fail | 1/1 | — |
| `92d22cb97186c4ce50faa0bb1da6f06274e74baa` | fail | 1/1 | — |
| `9a5bf5d1f411753a57ee56edc3e25a175861f46b` | fail | 1/1 | — |
| `9b852484c651d67b16480dfaea1206f7fce36683` (trivial) | pass | — | — |
| `a865a3ae95c363b5dac27438cc127d4bd829c0a5` | fail | 1/1 | — |
| `b220748b92ebd6dbc4c5041b1f6a3cf526df82bc` | fail | 0/1 | — |
| `cadce0f78eb3c1a9494171725ffeb7cee00ac5f3` | fail | 1/1 | — |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `opus-test-told` | 0.000 | 9 | 0.000 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
