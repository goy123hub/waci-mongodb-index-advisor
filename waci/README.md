# Step 1 — Measure the training workload

[Workload_Spec.md](../Workload_Spec.md) defines the workload. The files in
[results/training](../results/training) are local profiler checks on 100k
bookings. They do not measure latency, speed-up or index quality.

## Reproduce the isolated tests

Run from the repository root. Supply the path to a local MongoDB server executable.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r code/requirements.txt
.venv/bin/python -m unittest discover -v
.venv/bin/python -m waci.smoke /path/to/mongod read-heavy
.venv/bin/python -m waci.smoke /path/to/mongod mixed
.venv/bin/python -m waci.smoke /path/to/mongod write-heavy
```

Each command starts its own temporary loopback server, loads a fresh dataset
with the original generator, prints JSON and stops the server. The three mixes
use ports 27643, 27644 and 27645 respectively. The saved runs used Python 3.9.6,
PyMongo 4.18.3 and MongoDB 8.0.12 without authentication.

## Follow one run

1. In workload.py, schedule constructs exactly 4,000 operation IDs and shuffles
   them. For read-heavy, 95% × 4,000 gives 3,800 reads. Q7 has 28% of these,
   so we expect 1,064 Q7 calls. These shares come from the workload design.
2. prepare loads existing guest IDs and eligible write targets before profiling.
   The generator reconstructs the hotel and room catalog from seed 2102.
   Each cancellation or checkout uses the unique booking key once.
3. In collect.py, collect checks both fixed indexes and refuses extra indexes.
   It tags a separate application connection, enables profiling, runs the
   shuffled operations once and switches profiling off even on an exception.
   The tag isolates the run without clearing older entries.
4. In workload.py, query draws parameters from the training random generator.
   For example, Q7 searches for Family rooms for four guests in a Zipf-drawn
   city, sorts by ascending price and takes at most 20. Q8 follows the exact
   inclusive bounds in the spec, spanning three calendar dates.
5. read_shape keeps operators and sort directions. Two Q7 cities give one
   shape. The query comment labels the shape for reporting. The original
   filter order is retained for the later ESR ablation. Q6 uses its match.
6. summarize divides each observed shape count by all observed reads.
   W2 sets cancelled. W3 sets completed. Only open checkouts also set dateTo
   and totalPrice. open_checkouts is a subset of W3, never an extra write.
7. train.py compares all observed counts with the plan and rejects partial runs.

## Decisions to align with Member B

The training seed is 2103. Member B’s timed harness uses 2102. Training
shuffles exact quotas, while the timed harness draws operations randomly
using the specified probabilities. In training, W1 uses a new guest cohort with the generator's repeat rules,
future arrivals drawn uniformly through 31 December 2026 and bookingDate fixed
to 4 December. W3 charges at least one night for a same-day open checkout,
following the existing harness. If there are too few eligible bookings, training
stops before writing so the mix cannot silently change.

## Train on a separate benchmark server

Training changes bookings. Start with fresh seed-2102 data and reload again
before timing. Use an idle server with profiling off. The isolated test creates
a 32 MiB capped system.profile collection before first use. Have the database
owner provision enough space on the benchmark server too. An undersized log
can overwrite early entries. The advisor does not drop or resize existing logs.

Set ADVISOR_URI and APP_URI to the advisor and application connections on
the same server. Keep credentials out of the repository. For example, when the
planned timed seed is 2102, run

```sh
.venv/bin/python -m waci.train --size 100k --mix read-heavy --training-seed 2103 --timed-seed 2102
```

## Step 2 — Build ESR candidate indexes

Run the isolated 100k check from the repository root. It uses port 27646,
reads all three saved training reports and builds the proposed indexes only
in a temporary database. See the [saved check](../results/candidates/100k-2103.json).

```sh
.venv/bin/python -m unittest waci.test_candidates -v
.venv/bin/python -m waci.check_candidates /path/to/mongod
```

For an existing fresh dataset matching the report, the following command uses
ADVISOR_URI and only reads the collection. It prints proposals, not a final
index set. Include its Q4 scan in advisor time when benchmarking.

```sh
.venv/bin/python -m waci.candidates results/training/100k-read-heavy-2103.json
```

1. **measure_q4** counts bookings per city and how many pass each Q4 range
   separately. It scans the fresh collection once. In London, 3,512 of 27,413
   bookings had at least four stars and 21,634 cost under £150. We average
   each within-city fraction using the workload's Zipf city probabilities.
   The smaller fraction goes first. These are individual range estimates.
   Step 3 will measure the whole filter on a sample.
2. **esr_key** places equality fields first in their original order. It treats
   Q6's two allowed statuses as equality alternatives and uses only its match
   fields. It adds sort fields with their original directions, then remaining
   ranges. A field appears once even when it handles both sorting and a range,
   as in Q2 and Q8. For Q7, the first three keys identify the city, Family
   room and four guests. The last key orders those bookings by price.
3. **candidates** merges identical keys. If a shorter key exactly matches the
   start of a longer key, including direction, it assigns that query to one
   longer key. The longest wins, with alphabetical tie-breaking. This avoids
   counting one query twice but can discard a cheaper short index. None of
   the eight observed keys were duplicates or prefixes.

**Ablation limitation.** On the checked 100k data, keeping the filter fields
in written order and appending missing sort fields produces all eight ESR keys
unchanged. The no-ESR comparison cannot isolate an ordering effect here.
Keep the approved templates unchanged and report this limitation to the group.

## Step 3 — Estimate filter selectivity

Run from the repository root. The isolated check uses port 27647. It loads a
fresh 100k collection, checks all three mixes and prints JSON. At the end,
it runs a separate write-heavy profiler pass on that temporary server to
check the replayed filters against the actual commands.

```sh
.venv/bin/python -m unittest discover -v
.venv/bin/python -m waci.check_selectivity /path/to/mongod
```

For one workload on an existing server, use ADVISOR_URI and fresh seed-2102
data. Reload after Step 1 before sampling. The command reads hotelbench and
creates and removes its own temporary collection in hotelbench_sample.

```sh
.venv/bin/python -m waci.selectivity results/training/100k-read-heavy-2103.json results/candidates/100k-2103.json
```

### How the estimator works

1. **sample_rows** sorts by the permanent unique booking key. MongoDB assigns
   fresh _id values on reload, so we use the stable booking fields instead.
   Seed 2104 picks 10% of positions without replacement. This reads the full
   source once. **make_sample** copies those bookings with both fixed indexes.
2. **training_filters** uses the same operation generator as Step 1. It
   reproduces the training seed's random draws, including the draws needed for
   writes, without executing any writes. Replay requires the same fresh data,
   workload code and compatible Python random generator. Repeated filters keep
   their occurrence counts. The estimator checks the operation totals and
   candidate keys against the saved reports.
3. **summarize_filters** calls find(filter).explain() for each distinct filter
   per query and mix. It measures matching bookings using executionStats.nReturned.
   Q6 uses its match before grouping. Q7 counts all matches before sorting and
   limiting. The actual benchmark templates stay unchanged.
4. **estimate** divides the total matches across all occurrences by the number
   of reads of that shape times the sample size. It retains zero matches.
   For read-heavy Q7, 62,236 / (1,064 × 10,000) = 0.005849, about 0.585%.
   Multiplying by 100,000 gives roughly 585 matching bookings per search.
   A booking can be counted again when a filter repeats.

### Reading the saved estimates

[Local JSON reports](../results/selectivity) contain one row per query, linked
to its candidate. A candidate serving multiple queries would have one estimate
per query. Shape frequency is applied later in scoring.

- **estimated_docs_with_index** is the project's N × selectivity approximation.
  It predicts matching rows. Actual index work depends on the plan, range
  bounds, sorting and early stopping, particularly Q7's limit of 20.
- **estimated_docs_full_scan** is the N baseline assumption. The separate
  **mean_sample_docs_examined_fixed_indexes** records observed sample work
  for the filter alone. The permanent hotel-first index already helps Q2 and
  Q5. Treating both as full scans would overstate the potential savings.
- **zero_match_reads** flags sparse sample matches. In the read-heavy run,
  686 of 760 Q1 lookups had no sample hit even though the guest exists in the
  full data. Interpret the mean as a sample estimate, with uncertainty for
  rare filters. These figures do not measure latency or speed-up.

## Step 4 — Estimate extra index storage

For a fresh benchmark collection, set ADVISOR_URI and run from the repository root.

```sh
.venv/bin/python -m waci.storage results/candidates/100k-2103.json
```

1. Recreate the Step 3 sample with seed 2104 in a temporary collection in
   hotelbench_sample. The estimator reads the source collection without
   creating indexes on it. When sharing a sample, run selectivity first.
2. Build each candidate and retain the name MongoDB returns. Read the
   corresponding byte count from $collStats → storageStats.indexSizes.
   Only those names count. The two permanent indexes stay outside the budget.
3. Multiply each size by the ratio of full to sample document counts. Q7 used
   126,976 bytes for 10,000 bookings. Scaling by 100,000 / 10,000 gives
   1,269,760 bytes, or 1.26976 MB. One MB is 1,000,000 bytes as in the harness.
4. Keep bytes for budget arithmetic. data_bytes records the logical document
   size from storageStats.size, excluding indexes, as a possible budget base.
   This step does not set a budget. The temporary sample is removed on exit.

### Local validation

```sh
.venv/bin/python -m unittest discover -v
.venv/bin/python -m waci.check_storage /path/to/mongod
```

The isolated check uses port 27648 and fresh 100k data. It verifies the same
candidate keys and sample seed across all three mixes, then builds all eight
indexes on the disposable full collection. It compares their sum against
totalIndexSize minus the two permanent indexes.

Use the [sample estimates](../results/storage/100k-estimates-2103.json) for
scoring. The [full-build measurements](../results/storage/100k-validation-2103.json)
are for validation only. Error percentage is 100 × (estimate − actual) / actual.
Two local MongoDB 8.0.12 runs returned identical byte counts. All eight estimates
were high. Across the full set, the estimate was 11.22304 MB and the measured
size was 9.416704 MB, an overestimate of 19.18%. This can leave budget unused.
Do not assume the same error at other sizes or on another machine.

## Step 5 — Score and select indexes

From the repository root, reproduce the local 100k pilot with the saved Step 1,
3 and 4 reports. These commands do not connect to MongoDB or apply indexes.

```sh
.venv/bin/python -m unittest discover -v
.venv/bin/python -m waci.pilot
```

To score one mix, run

```sh
.venv/bin/python -m waci.score results/training/100k-read-heavy-2103.json results/selectivity/100k-read-heavy-2103.json results/storage/100k-estimates-2103.json --lambda 5
```

The [scoring folder](../results/scoring) contains the parameter sweep, detailed
rankings and three proposed index sets. Files ending in -indexes.json use the
harness input format. Files containing -fixed- record a sensitivity check only.
No timed benchmark, full-build size or latency enters this pilot.

### How the score works

1. For each query served by a candidate, multiply its fraction of reads by
   the estimated documents saved. Sum these contributions. The requested
   model uses N documents before indexing and N × selectivity after indexing.
2. Count each affected write once. W1 touches every candidate. A status
   index also incurs every W2 and W3. An index on dateTo or totalPrice
   without status incurs only the open checkouts in addition to inserts.
3. Subtract λ times the affected write count, then divide by estimated decimal
   MB. Keep full precision for sorting. A larger score means more estimated
   net benefit per MB.
4. Visit candidates in descending score order, breaking ties by smaller size
   then query IDs. Accept a positive score if its estimated bytes fit. Skip
   oversized candidates and keep checking smaller ones. Only extras count.
   This greedy rule does not guarantee a globally optimal combination.

For read-heavy Q7, benefit is 0.28 × (100,000 − 584.924812) ≈ 27,836.22.
Only the 120 inserts touch this key. Its score is therefore
(27,836.22 − 5 × 120) / 1.26976 ≈ 21,449.90. This is a ranking score,
not a latency prediction.

### Pilot choices and limitations

- **Budget** uses 20% of the logical document bytes, rounded down to whole
  bytes, at every size. On 100k it allows 5,639,744 bytes, roughly half of
  the estimated 11,223,040 bytes for all candidates. The code checks that
  the budget is smaller than the total each time. This constrains estimates.
  Check actual storage separately after building the chosen indexes.
- **Write weight** uses λ = 5 for the 4,000-operation workload. We tried
  0 through 8 in integer steps and 10 on the 100k training measurements.
  Five was the smallest tested value that reduced the write-heavy set while
  retaining the read-heavy and mixed sets from λ = 0. For write-heavy Q5,
  the benefit was about 15,000 and 3,200 writes touched the index. Its
  break-even λ was about 4.69. At λ = 8, Q4 also dropped from write-heavy.
  This is a heuristic choice. No timed performance optimum was established.
  Benefits use read fractions while penalties use absolute operation counts.
  Keep the run length fixed. With a fixed λ, larger datasets may favor more
  indexes because estimated read savings grow with N.
- **Baseline sensitivity** uses --baseline fixed_indexes to scale observed
  sample documents examined by N / sample size. This approximates the work
  of the two permanent indexes for the filter alone. At λ = 5, Q5 leaves
  the read-heavy and mixed sets. Q2 remains unselected. All three mixes then
  select Q7, Q4 and Q1. The full-scan assumption can overstate savings for
  hotel lookups, so the difference between mixes depends on this assumption.
  Neither calculation captures sort cost or Q7's early stop.

## Step 6 — Recommend, apply and time the indexes

The [advisor](advisor.py) runs Steps 1–6 in one command. Use an unused
output directory. For example, from the repository root run

```sh
.venv/bin/python -m waci.advisor /path/to/mongod --size 100k --mix read-heavy --output results/new-advisor/100k-read-heavy
```

Choose 100k, 500k or 1000k and read-heavy, mixed or write-heavy. To repeat
the local tests, run one command per mix, giving each a separate folder.
Run one benchmark at a time. The [local advisor reports](../results/advisor)
were generated on MongoDB 8.0.12. Their exported keys are the WACI inputs
for the final 100k main comparison. The advisor times were measured separately.

### What runs where

1. A private MongoDB process starts with authentication on loopback port
   27650. The setup account creates the project roles and a 32 MiB profiler
   log, then loads fresh data with seed 2102. Credentials are temporary.
2. The advisorAdmin account controls profiling and appUser executes the
   4,000-operation training workload with seed 2103. The profiler turns off
   before analysis. The setup account restores the original generated rows
   on the private server so training writes cannot affect Steps 2–5.
3. The advisor generates candidates, measures selectivity and storage on the
   same 10% sample and runs greedy selection. It removes the scratch sample.
4. The advisorAdmin account creates only the selected extra indexes, with
   unique names. It checks the permanent indexes and sums only the actual
   bytes of the new indexes. If a build fails or the actual total exceeds
   the budget, it removes the indexes successfully created by this invocation.
5. The report and the harness index set remain on disk. The private server
   and its data are discarded. Member B’s harness independently rebuilds the
   exported keys on fresh data for timing each workload.

To leave indexes on an existing fresh seed-2102 benchmark collection, set
ADVISOR_URI to its authenticated advisorAdmin connection and explicitly add
`--apply-existing`. Only the final builds target that server. Training and
sampling still use the private copy. The target must have profiling off,
the same document count and logical byte size, and only the two permanent
indexes. These checks cannot establish that every document matches. Use the
same generator, seed and date. No existing collection is dropped by this mode.

### Timing and output

- `report.json` includes all intermediate reports. Advisor seconds equal
  profiling time (including plan preparation and log analysis) plus Steps
  2–5 (including Q4 statistics, sample creation, trial builds and cleanup).
  Server startup, account setup, initial generation, the reload between steps,
  file export and the full builds are excluded. Reload time is recorded separately.
- Build seconds sum the individual create_index calls on the full collection.
  The byte check happens afterwards. An index’s numeric name suffix maps to
  its one-based position in the exported list.
- `100k-read-heavy-WACI.json` is an example harness input. Its advisor time
  belongs to one advisor run. Reusing the same file in three timed repeats
  does not give three independent advisor timings.

## Step 7 — Remove one WACI factor at a time

This offline check can run before Step 6. It reads the 100k reports from
Steps 1, 3 and 4. It does not apply indexes, time operations or change the
workload. The group approved the timed ablations described in Step 8.

```sh
.venv/bin/python -m unittest discover -q
.venv/bin/python -m waci.ablations
```

See the [comparison](../results/ablations/100k-summary-2103.json) and
[rankings and index sets](../results/ablations). Each variant has its own
method name. The summary compares sets of ordered keys, ignoring the order
in which the advisor recommends separate indexes.

To run just one variant, choose one switch below. Omit it for full WACI.

```sh
.venv/bin/python -m waci.score results/training/100k-read-heavy-2103.json results/selectivity/100k-read-heavy-2103.json results/storage/100k-estimates-2103.json --no-frequency
```

| Switch | Change | Example from the offline check |
|---|---|---|
| `--no-frequency` | Use 1 for each shape. Keep λ = 5. | Q7's weight goes from 0.28 to 1. Q8 replaces Q1 in the read-heavy set. |
| `--no-esr` | Keep filter order, then append missing sort keys with their directions. | Q2 uses dateFrom once. All eight 100k keys match ESR. |
| `--no-budget` | Remove the byte cap. Keep the score per MB and require a positive score. | All eight read-heavy candidates qualify. |
| `--no-write-penalty` | Set λ to zero. Keep the affected write counts for inspection. | Write-heavy Q5 returns because its 3,200 affected writes incur no penalty. |

For new data, pass `--no-esr` to `python -m waci.candidates` to skip ESR
and the Q4 range comparison. Use that proposal for selectivity and storage,
then score with `--no-esr`. The offline check can reuse the saved measurements
only when the regenerated keys, directions and query assignments match.
Preserve filter field order when saving the Step 1 JSON.

With weight 1, the eight weights sum to 8 instead of 1. That also changes
the scale of benefits relative to the unchanged write penalty. Report this
when interpreting the ablation. Identical keys under ESR and query order
mean this workload gives no index-order contrast. These comparisons describe
recommendations only. They provide no evidence of a latency difference.

## Step 8 — Benchmark pilot and experiment runner

The [updated local pilot](../results/pilot-q1q8) uses Member B’s harness at
commit 53419ec with the optional raw JSON mode. The runner reads WACI’s Step 6
export, the size-specific mindexer file and the shared baseline files. The
adapter keeps the original index-set name and uses the same method name
across sizes. Advisor times come from the corresponding index files. Member
B’s `advisor_time_s` values were measured separately, so do not treat them
as local timings. The [earlier pilot](../results/pilot) used the older
baseline files and had no WACI advisor time. Keep these runs separate.

### Reproduce the pilot

Run from the repository root. Use a new folder to preserve earlier runs.
The runner starts a temporary MongoDB on loopback port 27649 for each job.
It checks the server process ID before loading data. No existing benchmark
database is used. Give this command a server executable, not a connection URI.

```sh
.venv/bin/python -m waci.experiments /path/to/mongod --methods WACI no_index naive mindexer autoindex --output results/new-pilot
.venv/bin/python -m waci.check_pilot --output results/new-pilot
```

For each method the runner generates seed-2102 data, builds the method's
indexes, runs one discarded warm-up, then regenerates the dataset and rebuilds
the same indexes for one measured pass. The harness checks the profiler is off.
Setup, explain examples, index builds and write cleanup are outside the workload
timer. A warm-up on the previous collection does not guarantee a warm cache for
the new collection. Apply this same procedure across methods.

Each raw file contains the method, size, mix, repeat, timed seed, operation IDs
and corresponding latency values in milliseconds, elapsed seconds, throughput,
index keys, bytes, build times and software versions. The mean includes all
operations. Explain figures are single examples outside the timed pass.
The plan fingerprint covers ordered operation names and their parameter values.
Run the audit to compare fingerprints and check the raw timings against the
harness summaries. Each repeat uses the same timed seed to measure run-to-run
variation with identical requests.

**Pilot limitations.** Member B's timed plan draws from the agreed probabilities.
At 100k the read-heavy seed generated 3,794 reads and 206 writes (94.85% reads).
Training scheduled exactly 3,800 and 200. For W1 the timed harness uses test
guest IDs and existing rooms, while training uses the generator's guest and
room rules. Keep both distinctions in the method notes. Only the earlier pilot used the three
placeholder searches to design its baseline indexes. Neither one-repeat
local pilot provides final method evidence.

### Timed ablations on the local 100k dataset

The [local study](../results/local-ablations-100k) has its own controls,
separate from the final main runs. Reproduce it from the repository root
with an unused output folder and no other benchmarks running.

```sh
.venv/bin/python -m waci.timed_ablations /path/to/mongod --output results/local-repeat
.venv/bin/python -m waci.check_ablations --output results/local-repeat
```

There are 36 measured ablations (four variants × three mixes × three
repeats) and nine fresh full-WACI controls. The runner checks the 15 input
sets against the advisor, rotates method order across repeats and runs one
method at a time. Each pass uses the same warm-up, fresh reload and timed
workload procedure as the pilot. Existing complete files are checked before
resuming. Each mix uses timed seed 2102 for all methods and repeats. Thus the
repeats measure variation in execution time for a fixed workload.

Each raw JSON contains 4,000 operation timings in execution order. The
audit requires all 45 files. It checks index keys, the workload fingerprint
and operation order within each mix, software versions, repeat identifiers,
profiler status, throughput, counts, means and p95/p99 latencies. The summary
reports arithmetic means and sample standard deviations across the three
per-run measurements. Overall latency weights each operation equally. A
positive percentage change means higher latency than full WACI in that mix.
Storage is the measured size of extra indexes in decimal MB.

The timed workload uses preselected keys. It measures how those keys affect
database operations. The advisor itself is outside the timer. For identical
index sets, treat timing differences as repeat variation, not as evidence
that an advisor component improved execution. In particular, the original
field order already matches ESR for these 100k templates.

### Final main experiments at 100k

Member C’s laptop ran all three sizes. At 100k, five methods × three
workload mixes × three repeats give 45 measured passes. The pilots and
ablation controls are separate.

The batch uses the three WACI exports and four baseline files described
above. Each mix runs three times in the same method order (WACI, no_index,
naive, mindexer, autoindex). Requests are identical across all 15 passes
in each mix. Fixed order leaves possible effects from changes in machine
load over time. Repeats quantify timing variability for one seeded workload.

To check the plan, reproduce it in a new directory and audit the results, run

```sh
.venv/bin/python -m waci.batch main --size 100k
.venv/bin/python -m waci.batch main --size 100k --run /path/to/mongod --output results/new-benchmark
.venv/bin/python -m waci.check_main --folder results/new-benchmark
```

The default directory is [results/benchmark](../results/benchmark). Run
`.venv/bin/python -m waci.check_main` from the repository root to regenerate
its JSON and CSV summaries. The audit verifies the same conditions as for the
ablation study, including the expected index keys and the ordered workload
within each mix. Speedup is the mean latency of no_index divided by the
method's mean latency for that mix. All methods keep both permanent indexes.
The p95 summary averages three per-pass 95th percentiles. Each sample SD
uses the three per-pass values.

### Complete three-size study

From the repository root, run the following to resume a partial batch.
The runner generates missing advisor directories, checks all nine exports
and resumes only missing main jobs. Completed files are validated. Repeating
the command on the completed study uses the saved files. To reproduce the
measurements from scratch, use a separate working copy without the saved
advisor and main run directories.

```sh
.venv/bin/python -m waci.full_study /path/to/mongod
```

To audit all recommendations and raw runs without starting a database, use

```sh
.venv/bin/python -m waci.check_advisor
.venv/bin/python -m waci.check_main --size all
```

### Optional external inputs

Check the matrix without starting MongoDB.

```sh
.venv/bin/python -m waci.batch main
.venv/bin/python -m waci.batch ablations
```

The original matrix contains 135 main jobs. Reproducing the full matrix
requires Step 6 WACI recommendations for each size and mix. Never substitute
a 100k set for another size. The 36 approved ablations use only 100k.

The batch runner accepts a directory with one approved JSON file per size,
mix and method, e.g. `100k-read-heavy-WACI.json`. Each file contains
`name` and `indexes` in the harness format, with optional `advisor_seconds`
and `training_seed`. Main method names are WACI, no_index, naive, mindexer
and autoindex. Use the exact variant names from Step 7 for ablations.
Check the input directory first and use a new output directory for a new study.

```sh
.venv/bin/python -m waci.batch main --inputs approved
.venv/bin/python -m waci.batch main --inputs approved --run /path/to/mongod --output results/three-sizes
```

Use `ablations` in place of `main` for the approved ablation suite. Outputs are separated
by suite under results/benchmark. Restarting validates saved job identities
and index sets, skips complete files and checks the plan for each size and mix.
Keep the software versions and approved inputs fixed throughout a suite.

## Step 9 — Figures and tables

The [two-page PDF](../paper/waci/results/results.pdf) includes Figs. 2–5
and Tables I–VI. Fig. 1 is the design overview. The [asset directory](../paper/waci/results)
contains uncaptioned vector figures for insertion, captioned tables, 600 dpi
PNG copies and the editable Matplotlib and Typst sources. All individual
assets are 3.5 inches wide. Keep figure captions below and table titles above.

After auditing all three sizes, rebuild from the repository root with

```sh
.venv/bin/python -m pip install -r paper/waci/results/requirements.txt
.venv/bin/python -m paper.waci.results.build
```

Fig. 5 uses a logarithmic latency axis to show growth across all three
sizes. For example, the three WACI read-heavy means are 3.00, 19.87 and
34.73 ms. Horizontal whiskers show one sample SD. Fig. 4 and Table III
use the dedicated 100k controls. The other figures and tables use main runs.
The build rechecks the raw data against the summaries before rendering.
