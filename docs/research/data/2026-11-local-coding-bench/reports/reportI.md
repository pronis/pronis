# claude1-runI-spec

85 rows of an expected 85 (17 turn(s) x 5 variant(s) x 1 repeat(s)).

## Gate pass rate

| variant | runs | passed | pass rate | per-repeat |
| --- | --- | --- | --- | --- |
| `coder` | 17 | 12 | 0.71 | 0.71 |
| `little-coder` | 17 | 13 | 0.76 | 0.76 |
| `villani` | 17 | 11 | 0.65 | 0.65 |
| `qwen-code` | 17 | 9 | 0.53 | 0.53 |
| `coder-selfcheck` (self-comparison lane for `coder`) | 17 | 8 | 0.47 | 0.47 |

## Spread of every measure

Mean alone hides the variance this harness exists to measure, so low/high and the spread between them are reported beside it.

| variant | measure | n | mean | low | high | spread |
| --- | --- | --- | --- | --- | --- | --- |
| `coder` | `cost_usd` | 17 | 0.000 | 0.000 | 0.000 | 0.000 |
| `coder` | `turns` | 17 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder` | `wall_clock_s` | 17 | 829.273 | 352.129 | 1804.765 | 1452.636 |
| `coder` | `diff_files_touched` | 17 | 1.706 | 1.000 | 3.000 | 2.000 |
| `coder` | `diff_lines_changed` | 17 | 26.588 | 1.000 | 71.000 | 70.000 |
| `coder` | `file_overlap_precision` | 17 | 0.980 | 0.667 | 1.000 | 0.333 |
| `coder` | `file_overlap_recall` | 17 | 0.657 | 0.250 | 1.000 | 0.750 |
| `little-coder` | `cost_usd` | 17 | 0.000 | 0.000 | 0.000 | 0.000 |
| `little-coder` | `turns` | 17 | 1.000 | 1.000 | 1.000 | 0.000 |
| `little-coder` | `wall_clock_s` | 17 | 766.308 | 158.678 | 1922.741 | 1764.063 |
| `little-coder` | `diff_files_touched` | 17 | 1.471 | 1.000 | 3.000 | 2.000 |
| `little-coder` | `diff_lines_changed` | 17 | 21.588 | 1.000 | 90.000 | 89.000 |
| `little-coder` | `file_overlap_precision` | 17 | 0.971 | 0.500 | 1.000 | 0.500 |
| `little-coder` | `file_overlap_recall` | 17 | 0.554 | 0.333 | 1.000 | 0.667 |
| `villani` | `cost_usd` | 17 | 0.000 | 0.000 | 0.000 | 0.000 |
| `villani` | `turns` | 17 | 1.000 | 1.000 | 1.000 | 0.000 |
| `villani` | `wall_clock_s` | 17 | 1082.255 | 332.336 | 1922.932 | 1590.596 |
| `villani` | `diff_files_touched` | 17 | 1.235 | 0.000 | 3.000 | 3.000 |
| `villani` | `diff_lines_changed` | 17 | 22.529 | 0.000 | 75.000 | 75.000 |
| `villani` | `file_overlap_precision` | 14 | 0.976 | 0.667 | 1.000 | 0.333 |
| `villani` | `file_overlap_recall` | 14 | 0.589 | 0.250 | 1.000 | 0.750 |
| `qwen-code` | `cost_usd` | 17 | 0.000 | 0.000 | 0.000 | 0.000 |
| `qwen-code` | `turns` | 17 | 1.000 | 1.000 | 1.000 | 0.000 |
| `qwen-code` | `wall_clock_s` | 17 | 989.210 | 213.207 | 1804.955 | 1591.748 |
| `qwen-code` | `diff_files_touched` | 17 | 1.471 | 0.000 | 4.000 | 4.000 |
| `qwen-code` | `diff_lines_changed` | 17 | 19.000 | 0.000 | 70.000 | 70.000 |
| `qwen-code` | `file_overlap_precision` | 14 | 1.000 | 1.000 | 1.000 | 0.000 |
| `qwen-code` | `file_overlap_recall` | 14 | 0.714 | 0.333 | 1.000 | 0.667 |
| `coder-selfcheck` | `cost_usd` | 17 | 0.000 | 0.000 | 0.000 | 0.000 |
| `coder-selfcheck` | `turns` | 17 | 1.000 | 1.000 | 1.000 | 0.000 |
| `coder-selfcheck` | `wall_clock_s` | 17 | 910.075 | 264.705 | 1805.884 | 1541.179 |
| `coder-selfcheck` | `diff_files_touched` | 17 | 1.588 | 0.000 | 4.000 | 4.000 |
| `coder-selfcheck` | `diff_lines_changed` | 17 | 81.529 | 0.000 | 682.000 | 682.000 |
| `coder-selfcheck` | `file_overlap_precision` | 14 | 0.923 | 0.500 | 1.000 | 0.500 |
| `coder-selfcheck` | `file_overlap_recall` | 14 | 0.661 | 0.333 | 1.000 | 0.667 |

## Per task

Passes out of runs for each task. The last column compares each variant with its baseline (`coder`, the first variant, unless the variant names another): a task flips up when the variant's pass rate on it exceeds the baseline's by at least 0.5, down when it falls short by as much. Self-comparison lanes are shown but never counted. The first column is the untouched start state graded the same way: a task whose start already passes is trivial, cannot show a flip, and is left out of the flips and Unlocked counts.

| task | start | `coder` | `little-coder` | `villani` | `qwen-code` | `coder-selfcheck` | flips |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `0b6452afeef37ca37b4a39f26a663a64010a294f` | fail | 0/1 | 1/1 | 0/1 | 1/1 | 0/1 | little-coder: fail→pass; qwen-code: fail→pass |
| `1c0f895991d545e879abecb405763f512077d8b8` | fail | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | qwen-code: pass→fail |
| `21692bb0f360d6fff85783fd526864db6ff97033` | fail | 1/1 | 0/1 | 1/1 | 1/1 | 1/1 | little-coder: pass→fail |
| `2dc3bcad3c4b4ebbeac6eb93a6ad3219a4a74ae5` | fail | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `364690e2bfd9947b0141185958f4e8ba2d93c0ba` | fail | 0/1 | 0/1 | 0/1 | 1/1 | 0/1 | qwen-code: fail→pass |
| `398bf829d78fc8994a94babb803f9bbb4042ab00` | fail | 1/1 | 0/1 | 0/1 | 0/1 | 1/1 | little-coder: pass→fail; villani: pass→fail; qwen-code: pass→fail |
| `4cdcc85a4bf6d9461a56cf414001805385775d82` | fail | 0/1 | 1/1 | 0/1 | 0/1 | 0/1 | little-coder: fail→pass |
| `6d1c85c354c485cc39d682b090bcd63fde976ba0` | fail | 0/1 | 1/1 | 1/1 | 1/1 | 0/1 | little-coder: fail→pass; villani: fail→pass; qwen-code: fail→pass |
| `6ed72ff2fd832ba7c66864d40778a127ea4d3972` | fail | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 | qwen-code: pass→fail |
| `77830816c2be0a90bb45885a7fe931c0fc6d2289` | fail | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | — |
| `8656f08d532b2dc9772656f4ea62133e311dd645` | fail | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `8a39f44566e2ec17bd46d95b3bc3c15925da0624` | fail | 1/1 | 1/1 | 0/1 | 0/1 | 0/1 | villani: pass→fail; qwen-code: pass→fail |
| `a0d7472a274a88d91cc7641333b7f7c1bbc2a9a2` | fail | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 | — |
| `ae26333b3900f5f84ea99815b7e97349cfa436c1` | fail | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `d312304b6032851a0f9ead94c7eea83bdc3bf56a` | fail | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 | — |
| `d4effb414ffa0f17cbe98ec42c3a3c0da0c845d8` | fail | 1/1 | 1/1 | 1/1 | 0/1 | 1/1 | qwen-code: pass→fail |
| `e054984d412b3080009fea02aaccc4ae7519a0b1` | fail | 1/1 | 1/1 | 1/1 | 0/1 | 0/1 | qwen-code: pass→fail |

## Unlocked

| variant | flipped up | flipped down |
| --- | --- | --- |
| `little-coder` | 3 | 2 |
| `villani` | 1 | 2 |
| `qwen-code` | 3 | 6 |

## Cost per solved task

Summed `cost_usd` of every run of the variant, divided by its passed runs.

| variant | total cost | passed | cost per solved |
| --- | --- | --- | --- |
| `coder` | 0.000 | 12 | 0.000 |
| `little-coder` | 0.000 | 13 | 0.000 |
| `villani` | 0.000 | 11 | 0.000 |
| `qwen-code` | 0.000 | 9 | 0.000 |
| `coder-selfcheck` | 0.000 | 8 | 0.000 |

## Verdict

Noise floor, measured by running one configuration against itself (`coder` vs `coder-selfcheck`): **0.24** on gate pass rate. A difference at or below that is not a finding.

**no difference detectable at this sample size.** The best lane (`little-coder`, 0.76) leads `coder` (0.71) by 0.06, which is within the 0.24 noise floor of one configuration against itself. 1 repeat(s) cannot tell these apart; run more.

Per measure, the floor pools every run of the self-comparison pair, so it also carries the variation between different turns — deliberately conservative: it refuses more differences than a repeat-only floor would, never fewer.

- `cost_usd`: no difference detectable at this sample size — spread across lanes is 0.000, noise floor 0.000.
- `turns`: no difference detectable at this sample size — spread across lanes is 0.000, noise floor 0.000.
- `wall_clock_s`: no difference detectable at this sample size — spread across lanes is 315.947, noise floor 1541.179.
- `diff_files_touched`: no difference detectable at this sample size — spread across lanes is 0.471, noise floor 4.000.
- `diff_lines_changed`: no difference detectable at this sample size — spread across lanes is 7.588, noise floor 682.000.
- `file_overlap_precision`: no difference detectable at this sample size — spread across lanes is 0.029, noise floor 0.500.
- `file_overlap_recall`: no difference detectable at this sample size — spread across lanes is 0.160, noise floor 0.750.
