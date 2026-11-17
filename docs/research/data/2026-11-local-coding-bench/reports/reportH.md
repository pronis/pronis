# claude1-runD-spec

12 rows of an expected 12 (4 turn(s) x 3 variant(s) x 1 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `coder` | 4 | 4 | 1.00 | 1.00 |
| `little-coder` | 4 | 3 | 0.75 | 0.75 |
| `villani` | 4 | 3 | 0.75 | 0.75 |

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
| `little-coder` | `cost_usd` | 4 | 0.000 | 0.000 | 0.000 | 0.000 |
| `little-coder` | `turns` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `little-coder` | `wall_clock_s` | 4 | 567.889 | 335.365 | 898.691 | 563.327 |
| `little-coder` | `diff_files_touched` | 4 | 1.250 | 1.000 | 2.000 | 1.000 |
| `little-coder` | `diff_lines_changed` | 4 | 20.250 | 6.000 | 58.000 | 52.000 |
| `little-coder` | `file_overlap_precision` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `little-coder` | `file_overlap_recall` | 4 | 0.562 | 0.250 | 1.000 | 0.750 |
| `villani` | `cost_usd` | 4 | 0.000 | 0.000 | 0.000 | 0.000 |
| `villani` | `turns` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `villani` | `wall_clock_s` | 4 | 867.732 | 331.606 | 1732.208 | 1400.601 |
| `villani` | `diff_files_touched` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `villani` | `diff_lines_changed` | 4 | 13.250 | 6.000 | 29.000 | 23.000 |
| `villani` | `file_overlap_precision` | 4 | 1.000 | 1.000 | 1.000 | 0.000 |
| `villani` | `file_overlap_recall` | 4 | 0.438 | 0.250 | 0.500 | 0.250 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`coder`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `coder` | `little-coder` | `villani` | flips |
| --- | --- | --- | --- | --- | --- |
| `6d1c85c354c485cc39d682b090bcd63fde976ba0` | fail | 1/1 | 0/1 | 0/1 | little-coder: pass→fail; villani: pass→fail |
| `6ed72ff2fd832ba7c66864d40778a127ea4d3972` | fail | 1/1 | 1/1 | 1/1 | — |
| `8656f08d532b2dc9772656f4ea62133e311dd645` | fail | 1/1 | 1/1 | 1/1 | — |
| `e054984d412b3080009fea02aaccc4ae7519a0b1` | fail | 1/1 | 1/1 | 1/1 | — |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |
| `little-coder` | 0 | 1 |
| `villani` | 0 | 1 |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `coder` | 0.000 | 4 | 0.000 |
| `little-coder` | 0.000 | 3 | 0.000 |
| `villani` | 0.000 | 3 | 0.000 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
