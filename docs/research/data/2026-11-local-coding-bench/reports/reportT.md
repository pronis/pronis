# claude1-runT-reply-cap-repeats

68 rows of an expected 68 (17 turn(s) x 2 variant(s) x 2 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `coder-context` | 34 | 25 | 0.74 | 0.76, 0.71 |
| `coder-reply16k` | 34 | 25 | 0.74 | 0.71, 0.76 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `coder-context` | `cost_usd` | 34 | 0.000 | 0.000 | 0.000 | 0.000 |
| `coder-context` | `turns` | 34 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-context` | `wall_clock_s` | 34 | 526.811 | 23.026 | 1464.750 | 1441.725 |
| `coder-context` | `diff_files_touched` | 34 | 1.441 | 0.000 | 4.000 | 4.000 |
| `coder-context` | `diff_lines_changed` | 34 | 25.971 | 0.000 | 152.000 | 152.000 |
| `coder-context` | `file_overlap_precision` | 30 | 0.967 | 0.500 | 1.000 | 0.500 |
| `coder-context` | `file_overlap_recall` | 30 | 0.625 | 0.250 | 1.000 | 0.750 |
| `coder-reply16k` | `cost_usd` | 34 | 0.000 | 0.000 | 0.000 | 0.000 |
| `coder-reply16k` | `turns` | 34 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-reply16k` | `wall_clock_s` | 34 | 651.963 | 34.499 | 1803.926 | 1769.426 |
| `coder-reply16k` | `diff_files_touched` | 34 | 1.382 | 0.000 | 3.000 | 3.000 |
| `coder-reply16k` | `diff_lines_changed` | 34 | 21.088 | 0.000 | 85.000 | 85.000 |
| `coder-reply16k` | `file_overlap_precision` | 31 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-reply16k` | `file_overlap_recall` | 31 | 0.597 | 0.250 | 1.000 | 0.750 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`coder-context`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `coder-context` | `coder-reply16k` | flips |
| --- | --- | --- | --- | --- |
| `0b6452afeef37ca37b4a39f26a663a64010a294f` | fail | 2/2 | 0/2 | coder-reply16k: pass→fail |
| `1c0f895991d545e879abecb405763f512077d8b8` | fail | 2/2 | 2/2 | — |
| `21692bb0f360d6fff85783fd526864db6ff97033` | fail | 1/2 | 2/2 | coder-reply16k: fail→pass |
| `2dc3bcad3c4b4ebbeac6eb93a6ad3219a4a74ae5` | fail | 2/2 | 2/2 | — |
| `364690e2bfd9947b0141185958f4e8ba2d93c0ba` | fail | 0/2 | 0/2 | — |
| `398bf829d78fc8994a94babb803f9bbb4042ab00` | fail | 2/2 | 0/2 | coder-reply16k: pass→fail |
| `4cdcc85a4bf6d9461a56cf414001805385775d82` | fail | 1/2 | 2/2 | coder-reply16k: fail→pass |
| `6d1c85c354c485cc39d682b090bcd63fde976ba0` | fail | 0/2 | 1/2 | coder-reply16k: fail→pass |
| `6ed72ff2fd832ba7c66864d40778a127ea4d3972` | fail | 1/2 | 2/2 | coder-reply16k: fail→pass |
| `77830816c2be0a90bb45885a7fe931c0fc6d2289` | fail | 1/2 | 1/2 | — |
| `8656f08d532b2dc9772656f4ea62133e311dd645` | fail | 2/2 | 2/2 | — |
| `8a39f44566e2ec17bd46d95b3bc3c15925da0624` | fail | 2/2 | 2/2 | — |
| `a0d7472a274a88d91cc7641333b7f7c1bbc2a9a2` | fail | 2/2 | 1/2 | coder-reply16k: pass→fail |
| `ae26333b3900f5f84ea99815b7e97349cfa436c1` | fail | 2/2 | 2/2 | — |
| `d312304b6032851a0f9ead94c7eea83bdc3bf56a` | fail | 2/2 | 2/2 | — |
| `d4effb414ffa0f17cbe98ec42c3a3c0da0c845d8` | fail | 1/2 | 2/2 | coder-reply16k: fail→pass |
| `e054984d412b3080009fea02aaccc4ae7519a0b1` | fail | 2/2 | 2/2 | — |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |
| `coder-reply16k` | 5 | 3 |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `coder-context` | 0.000 | 25 | 0.000 |
| `coder-reply16k` | 0.000 | 25 | 0.000 |

## Verdict

**No winner named.** no self-comparison lane in this plan, so this run has no measurement of its own noise. Any difference below could be run-to-run variation. Add `self_comparison = true` to `[plan]` and rerun.
