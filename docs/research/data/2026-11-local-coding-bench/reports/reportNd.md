# claude1-runNd-tiiny-plan

32 rows of an expected 32 (16 turn(s) x 1 variant(s) x 2 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `lane-tiiny-plan-d` | 32 | 24 | 0.75 | 0.75, 0.75 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `lane-tiiny-plan-d` | `cost_usd` | 32 | 0.272 | 0.081 | 0.484 | 0.402 |
| `lane-tiiny-plan-d` | `turns` | 32 | 3.375 | 3.000 | 4.000 | 1.000 |
| `lane-tiiny-plan-d` | `wall_clock_s` | 32 | 903.348 | 144.717 | 3075.125 | 2930.408 |
| `lane-tiiny-plan-d` | `diff_files_touched` | 32 | 2.312 | 0.000 | 4.000 | 4.000 |
| `lane-tiiny-plan-d` | `diff_lines_changed` | 32 | 27.219 | 0.000 | 75.000 | 75.000 |
| `lane-tiiny-plan-d` | `file_overlap_precision` | 26 | 0.878 | 0.500 | 1.000 | 0.500 |
| `lane-tiiny-plan-d` | `file_overlap_recall` | 26 | 0.929 | 0.667 | 1.000 | 0.333 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`lane-tiiny-plan-d`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `lane-tiiny-plan-d` | flips |
| --- | --- | --- | --- |
| `0b6452afeef37ca37b4a39f26a663a64010a294f` | fail | 1/2 | — |
| `1c0f895991d545e879abecb405763f512077d8b8` | fail | 2/2 | — |
| `21692bb0f360d6fff85783fd526864db6ff97033` | fail | 2/2 | — |
| `2dc3bcad3c4b4ebbeac6eb93a6ad3219a4a74ae5` | fail | 2/2 | — |
| `364690e2bfd9947b0141185958f4e8ba2d93c0ba` | fail | 0/2 | — |
| `398bf829d78fc8994a94babb803f9bbb4042ab00` | fail | 0/2 | — |
| `4cdcc85a4bf6d9461a56cf414001805385775d82` | fail | 2/2 | — |
| `6d1c85c354c485cc39d682b090bcd63fde976ba0` | fail | — | — |
| `6ed72ff2fd832ba7c66864d40778a127ea4d3972` | fail | 2/2 | — |
| `77830816c2be0a90bb45885a7fe931c0fc6d2289` | fail | 2/2 | — |
| `8656f08d532b2dc9772656f4ea62133e311dd645` | fail | 2/2 | — |
| `8a39f44566e2ec17bd46d95b3bc3c15925da0624` | fail | 2/2 | — |
| `a0d7472a274a88d91cc7641333b7f7c1bbc2a9a2` | fail | 2/2 | — |
| `ae26333b3900f5f84ea99815b7e97349cfa436c1` | fail | 1/2 | — |
| `d312304b6032851a0f9ead94c7eea83bdc3bf56a` | fail | 2/2 | — |
| `d4effb414ffa0f17cbe98ec42c3a3c0da0c845d8` | fail | 2/2 | — |
| `e054984d412b3080009fea02aaccc4ae7519a0b1` | fail | 0/2 | — |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `lane-tiiny-plan-d` | 8.697 | 24 | 0.362 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
