# claude1-runV-tdd-docs-repeats

44 rows of an expected 44 (11 turn(s) x 2 variant(s) x 2 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `tdd-told` | 22 | 8 | 0.36 | 0.55, 0.18 |
| `told-docs` | 22 | 8 | 0.36 | 0.36, 0.36 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `tdd-told` | `cost_usd` | 22 | 0.000 | 0.000 | 0.000 | 0.000 |
| `tdd-told` | `turns` | 22 | 1.000 | 1.000 | 1.000 | 0.000 |
| `tdd-told` | `wall_clock_s` | 22 | 914.316 | 29.716 | 1804.832 | 1775.116 |
| `tdd-told` | `diff_files_touched` | 22 | 1.455 | 0.000 | 3.000 | 3.000 |
| `tdd-told` | `diff_lines_changed` | 22 | 28.591 | 0.000 | 103.000 | 103.000 |
| `tdd-told` | `file_overlap_precision` | 15 | 0.956 | 0.667 | 1.000 | 0.333 |
| `tdd-told` | `file_overlap_recall` | 15 | 0.933 | 0.667 | 1.000 | 0.333 |
| `told-docs` | `cost_usd` | 22 | 0.000 | 0.000 | 0.000 | 0.000 |
| `told-docs` | `turns` | 22 | 1.000 | 1.000 | 1.000 | 0.000 |
| `told-docs` | `wall_clock_s` | 22 | 723.125 | 19.313 | 1807.426 | 1788.113 |
| `told-docs` | `diff_files_touched` | 22 | 1.182 | 0.000 | 2.000 | 2.000 |
| `told-docs` | `diff_lines_changed` | 22 | 10.409 | 0.000 | 31.000 | 31.000 |
| `told-docs` | `file_overlap_precision` | 17 | 0.971 | 0.500 | 1.000 | 0.500 |
| `told-docs` | `file_overlap_recall` | 17 | 0.667 | 0.333 | 1.000 | 0.667 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`tdd-told`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `tdd-told` | `told-docs` | flips |
| --- | --- | --- | --- | --- |
| `014a041dd90d791d57ce0d8fdd04d1220c4c8db4` | fail | 1/2 | 1/2 | — |
| `14c31b09ec224e1a2c60ddf112e587a3de5eb752` | fail | 0/2 | 0/2 | — |
| `4d7e228dcc5dc467c055cd3894257eb09f48d828` | fail | 0/2 | 0/2 | — |
| `4e33b878197b3268349d53997bb7d6543cebc738` | fail | 1/2 | 1/2 | — |
| `56a46a2f85e60c4689bc8221addfc0f6aefc6cb1` | fail | 2/2 | 1/2 | told-docs: pass→fail |
| `5e5ce0638244cdf1f8396ff03b3ba597b08e4b94` | fail | 1/2 | 1/2 | — |
| `92d22cb97186c4ce50faa0bb1da6f06274e74baa` | fail | 1/2 | 0/2 | told-docs: pass→fail |
| `9a5bf5d1f411753a57ee56edc3e25a175861f46b` | fail | 0/2 | 0/2 | — |
| `9b852484c651d67b16480dfaea1206f7fce36683` (trivial) | pass | — | — | — |
| `a865a3ae95c363b5dac27438cc127d4bd829c0a5` | fail | 1/2 | 2/2 | told-docs: fail→pass |
| `b220748b92ebd6dbc4c5041b1f6a3cf526df82bc` | fail | 1/2 | 1/2 | — |
| `cadce0f78eb3c1a9494171725ffeb7cee00ac5f3` | fail | 0/2 | 1/2 | told-docs: fail→pass |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |
| `told-docs` | 2 | 2 |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `tdd-told` | 0.000 | 8 | 0.000 |
| `told-docs` | 0.000 | 8 | 0.000 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
