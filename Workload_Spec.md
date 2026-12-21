# Workload Spec: Query Templates Q1–Q8 (Member A)

These are the shared read queries for B (benchmark harness) and C (WACI). **Do not change a query without telling the group.** Changing one halfway through would make earlier results unfair to compare.

- Collection: `hotelbench.bookings_100k` (also `bookings_500k`, `bookings_1000k`)
- Fixed "today": **2026-12-04** (same as the generator)
- In each run, the values in `<angle brackets>` are drawn at random with a fixed seed, so the same template is called with different values.
- ESR pattern: E = equality, S = sort, R = range.

| ID | Who | Plain English | ESR pattern | Type |
|---|---|---|---|---|
| Q1 | Guest | All my bookings, newest check-in first | E + S | find |
| Q2 | Staff | Confirmed arrivals at one hotel in the next 7 days, soonest first | E + E + R (same field as S) | find |
| Q3 | Manager | Cancelled bookings in one city in one month | E + E + R | find |
| Q4 | Manager | Bookings at 4★-or-better hotels in one city under £150 a night | E + R + R | find |
| Q5 | Staff | Guests checked in now at one hotel, by room number | E + E + S | find |
| Q6 | Manager | Revenue per city for 2026 (completed + checked-in) | E + R, then group | aggregate |
| Q7 | Guest | Cheapest 20 Family-room bookings for 4 guests in one city | E + E + E + S, limit 20 | find |
| Q8 | Staff | Bookings made in the 2 days up to a given day, newest first | R + S (same field) | find |

## Exact filters (MongoDB syntax)

**Q1**
```
find({ guestNo: <G> }).sort({ dateFrom: -1 })
```
`<G>`: a random guestNo that exists in the data.

**Q2**
```
find({ hotelNo: <H>, status: "confirmed",
       dateFrom: { $gt: ISODate("2026-12-04"), $lte: ISODate("2026-12-11") } })
  .sort({ dateFrom: 1 })
```
`<H>`: a hotel picked by city popularity (Zipf), then at random within the city.

**Q3**
```
find({ city: <C>, status: "cancelled",
       dateFrom: { $gte: <month start>, $lt: <next month start> } })
```
`<C>`: a city by Zipf. `<month>`: a random month from Jan 2024 to Dec 2026.

**Q4**
```
find({ city: <C>, stars: { $gte: 4 }, price: { $lt: 150 } })
```

**Q5**
```
find({ hotelNo: <H>, status: "checked-in" }).sort({ roomNo: 1 })
```

**Q6**
```
aggregate([
  { $match: { status: { $in: ["completed", "checked-in"] },
              dateFrom: { $gte: ISODate("2026-01-01"), $lt: ISODate("2027-01-01") } } },
  { $group: { _id: "$city", revenue: { $sum: "$totalPrice" } } }
])
```
`$sum` skips null `totalPrice` (open bookings) automatically.

**Q7**
```
find({ city: <C>, roomType: "F", numGuests: 4 }).sort({ price: 1 }).limit(20)
```

**Q8**
```
find({ bookingDate: { $gte: <D minus 2 days>, $lte: <D> } }).sort({ bookingDate: -1 })
```
`<D>`: a random day from 2024-01-03 to 2026-12-04.

## Test results on `bookings_100k` (seed 2102), with one fixed value each

| ID | Test value | Documents returned |
|---|---|---|
| Q2 | all hotels together | 568 confirmed arrivals in the next 7 days (about 1 per hotel) |
| Q3 | London, Nov 2026 | 58 |
| Q4 | Edinburgh | 473 |
| Q6 | 2026 | 20 groups; London £3,213,471, Edinburgh £1,605,475, Manchester £1,144,349 |
| Q7 | Manchester (before limit) | 456 → 20 returned |
| Q8 | D = 4 Dec 2026 | 157 |

## Write operations (for the mixed and write-heavy workloads)

| ID | Action | What changes | Which indexes are affected |
|---|---|---|---|
| W1 | **New booking** | Insert one new document: a future check-in, status `confirmed`, bookingDate = today, values drawn with the same rules as the generator | **Every** index on the collection |
| W2 | **Cancel a booking** | Find one `confirmed` booking by its unique key and set `status` to `cancelled` | Only indexes that contain `status` |
| W3 | **Check-out** | Find one `checked-in` booking and set `status` to `completed`. If `dateTo` is null, also set `dateTo` = today and work out `totalPrice` | Indexes that contain `status`, `dateTo` or `totalPrice` |

**Important for B:** writes change the data. So **reload a fresh dataset before every run** (the generator takes about 2 seconds at 100k). Otherwise run 2 starts with fewer `confirmed` bookings than run 1. The `checked-in` pool is small (about 520 at 100k), so W3 has to stop or skip once it runs out.

## Workload mixes

### Reads and writes

| Workload | Reads (Q1–Q8) | Writes (W1–W3) | Basis |
|---|---|---|---|
| Read-heavy | 95% | 5% | YCSB workload B (read-mostly) [17] |
| Mixed | 50% | 50% | YCSB workload A (update-heavy) [17] |
| Write-heavy | 20% | 80% | Our own choice, to show when extra indexes cost more than they save |

### How often each query runs (out of 100 reads)

| Q1 | Q2 | Q3 | Q4 | Q5 | Q6 | Q7 | Q8 | Total |
|---|---|---|---|---|---|---|---|---|
| 20 | 10 | 5 | 15 | 15 | 2 | 28 | 5 | 100 |

The shares are unequal on purpose: guest searches run often, manager reports rarely. WACI weights queries by frequency, so equal shares would make that ablation meaningless. These are design assumptions, not measured data.

### How often each write runs (out of 100 writes)

| W1 new booking | W2 cancel | W3 check-out | Total |
|---|---|---|---|
| 60 | 25 | 15 | 100 |

### Run length

Use at most **4,000 operations per run** at 100k. In the write-heavy workload, W3 is 12% of all operations, so 4,000 operations use about 480 of the 523 `checked-in` bookings. A longer run would use them all up. Use the same run length for every method.
