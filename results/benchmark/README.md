# Main comparison at 100,000 bookings

Member C ran the main comparison on 22 December 2026 on an Apple M2
laptop with 16 GiB of memory, macOS 26.4.1, MongoDB 8.0.12, Python 3.9.6
and PyMongo 4.18.3. The revised scope excludes 500,000 and 1,000,000
bookings. It supports comparisons within the 100k dataset only.

## Findings

Across the three workloads, WACI was faster than the permanent-index
baseline and naive indexing. AutoIndex had the lowest mean latency in
every workload. It used 10.55 MB of extra indexes. WACI used 4.64 MB for
read-heavy and mixed workloads and 3.81 MB for write-heavy. All nine WACI
passes stayed within the 5.64 MB budget. Only WACI used this budget.

**TABLE I**\
**MEAN LATENCY PER OPERATION AT 100K (MS ± SAMPLE SD OVER THREE PASSES)**

| Method | Read-heavy | Mixed | Write-heavy |
|---|---:|---:|---:|
| Permanent indexes only | 15.307 ± 0.167 | 8.486 ± 0.036 | 3.416 ± 0.003 |
| Naive | 4.425 ± 0.015 | 2.604 ± 0.022 | 1.137 ± 0.007 |
| Mindexer | 1.015 ± 0.009 | 0.695 ± 0.001 | 0.364 ± 0.005 |
| AutoIndex | 0.927 ± 0.001 | 0.652 ± 0.004 | 0.331 ± 0.008 |
| WACI | 2.998 ± 0.007 | 1.891 ± 0.012 | 0.810 ± 0.010 |

Q8 (recent bookings) accounted for about 67% of the read-heavy latency
gap between WACI and AutoIndex. It ran 169 times per pass and averaged
34.14 ms with WACI and 1.24 ms with AutoIndex. Multiplying this difference
by 169/4,000 gives 1.39 ms of the 2.07 ms overall difference. In the first
pass's example query plan, WACI examined all 100,000 bookings and AutoIndex
examined 265 using its `bookingDate` index. The example plan was collected
outside the timed workload.

## Reading the results

- [Raw passes](main/) contain individual operation times, index keys,
  index sizes, build durations, example query plans and run metadata.
- [CSV summary](main-100k.csv) gives each method's mean and sample standard
  deviation across three repeats for each workload.
- [JSON summary](main-100k.json) also includes per-query and per-write
  latency, counts and the workload fingerprint for each mix.

Latency averages give each operation equal weight. Speedup divides the
mean latency with only the two permanent indexes by the method's mean
latency. Extra storage excludes both permanent indexes and uses decimal MB.
The advisor times in the input files were measured separately. The
benchmark times exclude advice, setup, index builds and cleanup.

## Run log

The [runner](../../waci/README.md#final-main-experiments-at-100k) used
Member B’s harness with raw output and the original data generator. WACI
trained on seed 2103 with a 20% budget (5,639,744 bytes) and λ = 5.
All methods used seed 2102 for data and timed requests. Each job ran a
discarded warm-up, reloaded 100,000 bookings and rebuilt its indexes before
the timed 4,000 operations. Profiling stayed off.

The batch stopped during the third read-heavy pass for `no_index`. The
first 11 files passed verification. The interrupted job restarted from
warm-up in a fresh database. No incomplete pass contributed to the summary.
The method order was fixed across repeats, so changes in system load could
affect comparisons. Repeats measure timing variation for the same requests.
