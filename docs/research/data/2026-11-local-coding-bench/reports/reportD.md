# claude1-runD-spec

16 rows of an expected 16 (4 turn(s) x 4 variant(s) x 1 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `coder` | 4 | 4 | 1.00 | 1.00 |
| `coder-think` | 4 | 4 | 1.00 | 1.00 |
| `pi` | 4 | 3 | 0.75 | 0.75 |
| `qwen-code` | 4 | 4 | 1.00 | 1.00 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `coder` | `cost_usd` | 4 | 0.000 | 0.000 | 0.000 | 0.000 |
| `coder` | `turns` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder` | `wall_clock_s` | 4 | 505.777 | 423.828 | 630.274 | 206.446 |
| `coder` | `diff_files_touched` | 4 | 1.250 | 1.000 | 2.000 | 1.000 |
| `coder` | `diff_lines_changed` | 4 | 18.750 | 9.000 | 24.000 | 15.000 |
| `coder` | `file_overlap_precision` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder` | `file_overlap_recall` | 4 | 0.500 | 0.500 | 0.500 | 0.000 |
| `coder-think` | `cost_usd` | 4 | 0.000 | 0.000 | 0.000 | 0.000 |
| `coder-think` | `turns` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-think` | `wall_clock_s` | 4 | 709.077 | 604.552 | 838.428 | 233.876 |
| `coder-think` | `diff_files_touched` | 4 | 1.250 | 1.000 | 2.000 | 1.000 |
| `coder-think` | `diff_lines_changed` | 4 | 12.750 | 7.000 | 21.000 | 14.000 |
| `coder-think` | `file_overlap_precision` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-think` | `file_overlap_recall` | 4 | 0.500 | 0.500 | 0.500 | 0.000 |
| `pi` | `cost_usd` | 4 | 0.000 | 0.000 | 0.000 | 0.000 |
| `pi` | `turns` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `pi` | `wall_clock_s` | 4 | 447.145 | 291.987 | 551.180 | 259.193 |
| `pi` | `diff_files_touched` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `pi` | `diff_lines_changed` | 4 | 11.500 | 7.000 | 15.000 | 8.000 |
| `pi` | `file_overlap_precision` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `pi` | `file_overlap_recall` | 4 | 0.438 | 0.250 | 0.500 | 0.250 |
| `qwen-code` | `cost_usd` | 4 | 0.000 | 0.000 | 0.000 | 0.000 |
| `qwen-code` | `turns` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `qwen-code` | `wall_clock_s` | 4 | 493.223 | 282.739 | 593.137 | 310.398 |
| `qwen-code` | `diff_files_touched` | 4 | 1.250 | 1.000 | 2.000 | 1.000 |
| `qwen-code` | `diff_lines_changed` | 4 | 19.750 | 6.000 | 43.000 | 37.000 |
| `qwen-code` | `file_overlap_precision` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `qwen-code` | `file_overlap_recall` | 4 | 0.562 | 0.250 | 1.000 | 0.750 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`coder`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `coder` | `coder-think` | `pi` | `qwen-code` | flips |
| --- | --- | --- | --- | --- | --- | --- |
| `6d1c85c354c485cc39d682b090bcd63fde976ba0` | fail | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `6ed72ff2fd832ba7c66864d40778a127ea4d3972` | fail | 1/1 | 1/1 | 0/1 | 1/1 | pi: pass→fail |
| `8656f08d532b2dc9772656f4ea62133e311dd645` | fail | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `e054984d412b3080009fea02aaccc4ae7519a0b1` | fail | 1/1 | 1/1 | 1/1 | 1/1 | — |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |
| `coder-think` | 0 | 0 |
| `pi` | 0 | 1 |
| `qwen-code` | 0 | 0 |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `coder` | 0.000 | 4 | 0.000 |
| `coder-think` | 0.000 | 4 | 0.000 |
| `pi` | 0.000 | 3 | 0.000 |
| `qwen-code` | 0.000 | 4 | 0.000 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
