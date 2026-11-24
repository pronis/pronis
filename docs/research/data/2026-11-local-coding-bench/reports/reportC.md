# claude1-runC-symptoms

10 rows of an expected 10 (5 turn(s) x 2 variant(s) x 1 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `coder` | 5 | 1 | 0.20 | 0.20 |
| `coder-think` | 5 | 0 | 0.00 | 0.00 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `coder` | `cost_usd` | 5 | 0.000 | 0.000 | 0.000 | 0.000 |
| `coder` | `turns` | 5 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder` | `wall_clock_s` | 5 | 1226.844 | 664.599 | 1806.349 | 1141.750 |
| `coder` | `diff_files_touched` | 5 | 1.000 | 0.000 | 2.000 | 2.000 |
| `coder` | `diff_lines_changed` | 5 | 10.400 | 0.000 | 21.000 | 21.000 |
| `coder` | `file_overlap_precision` | 3 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder` | `file_overlap_recall` | 3 | 0.722 | 0.500 | 1.000 | 0.500 |
| `coder-think` | `cost_usd` | 5 | 0.000 | 0.000 | 0.000 | 0.000 |
| `coder-think` | `turns` | 5 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-think` | `wall_clock_s` | 5 | 1733.860 | 1442.976 | 1811.247 | 368.271 |
| `coder-think` | `diff_files_touched` | 5 | 1.400 | 0.000 | 2.000 | 2.000 |
| `coder-think` | `diff_lines_changed` | 5 | 16.400 | 0.000 | 29.000 | 29.000 |
| `coder-think` | `file_overlap_precision` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-think` | `file_overlap_recall` | 4 | 0.792 | 0.500 | 1.000 | 0.500 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`coder`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `coder` | `coder-think` | flips |
| --- | --- | --- | --- | --- |
| `014a041dd90d791d57ce0d8fdd04d1220c4c8db4` | fail | — | — | — |
| `14c31b09ec224e1a2c60ddf112e587a3de5eb752` | fail | 1/1 | 0/1 | coder-think: pass→fail |
| `4d7e228dcc5dc467c055cd3894257eb09f48d828` | fail | — | — | — |
| `4e33b878197b3268349d53997bb7d6543cebc738` | fail | 0/1 | 0/1 | — |
| `56a46a2f85e60c4689bc8221addfc0f6aefc6cb1` | fail | — | — | — |
| `5e5ce0638244cdf1f8396ff03b3ba597b08e4b94` | fail | — | — | — |
| `92d22cb97186c4ce50faa0bb1da6f06274e74baa` | fail | 0/1 | 0/1 | — |
| `9a5bf5d1f411753a57ee56edc3e25a175861f46b` | fail | 0/1 | 0/1 | — |
| `9b852484c651d67b16480dfaea1206f7fce36683` (trivial) | pass | — | — | — |
| `a865a3ae95c363b5dac27438cc127d4bd829c0a5` | fail | — | — | — |
| `b220748b92ebd6dbc4c5041b1f6a3cf526df82bc` | fail | — | — | — |
| `cadce0f78eb3c1a9494171725ffeb7cee00ac5f3` | fail | 0/1 | 0/1 | — |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |
| `coder-think` | 0 | 1 |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `coder` | 0.000 | 1 | 0.000 |
| `coder-think` | 0.000 | 0 | — |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
