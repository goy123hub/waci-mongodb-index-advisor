# Local 100k timed ablations

On 22 December 2026, the local run measured 36 ablations and nine separate full WACI controls using the Q1–Q8 harness. The group reserves final measurements for Member A's laptop. Keep this directory separate from the final study.

Each cell gives the mean latency per operation in milliseconds and the sample standard deviation of three run means. Each run contains 4,000 timed operations after a discarded warm-up and a fresh data load. Timed seed 2102 fixes the workload within a mix. Training used 2103. Repeats measure timing variability on the same requests.

| Method | Read-heavy | Mixed | Write-heavy |
|---|---:|---:|---:|
| Full WACI | 2.975 ± 0.066 | 1.918 ± 0.040 | 0.800 ± 0.001 |
| No frequency weighting | 4.927 ± 0.070 | 2.741 ± 0.022 | 1.172 ± 0.015 |
| No ESR ordering | 3.015 ± 0.075 | 1.897 ± 0.029 | 0.803 ± 0.006 |
| No storage budget | 0.900 ± 0.003 | 1.896 ± 0.006 | 0.806 ± 0.012 |
| No write penalty | 3.046 ± 0.183 | 1.916 ± 0.044 | 0.794 ± 0.001 |

Removing frequency weighting gave each shape weight 1, which also changed the scale of benefits relative to the write penalty. In the read-heavy mix it replaced the Q1 index with the Q8 index. Q1 occurred 799 times and Q8 occurred 169 times per run. Mean Q1 latency rose from 0.224 to 16.868 ms while Q8 fell from 34.251 to 1.161 ms.

Removing the budget reduced read-heavy latency by 69.7% and increased extra storage from 4.645 to 9.417 MB. Removing the write penalty increased write-heavy storage from 3.813 to 4.645 MB with a 0.8% reduction in mean latency. Removing ESR produced identical index keys in every mix. Differences for identical configurations cannot establish an ordering benefit.

The run resumed after 43 complete files. The last read-heavy no-frequency and no-ESR passes in repeat 3 ran from a fresh warm-up. All 45 files passed the fingerprint, environment, index and timing checks. See [summary.json](summary.json), [raw files](raw/) and the [reproduction instructions](../../waci/README.md#timed-ablations-on-the-local-100k-dataset).
