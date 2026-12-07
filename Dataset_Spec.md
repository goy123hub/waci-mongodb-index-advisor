# Dataset Spec: Synthetic Hotel Bookings (Member A)

Decisions so far, agreed step by step. Share this with B and C.

## 1. Booking document (15 fields + `_id`)

| Group | Field | Notes |
|---|---|---|
| Keys | `hotelNo`, `roomNo`, `guestNo` | from the Hotel schema [16] |
| Dates | `dateFrom`, `dateTo` | `dateTo` can be null (open booking), as in the SQL schema |
| From hotel | `hotelName`, `city`, `stars` | copied into each booking |
| From room | `roomType`, `price` | price per night |
| From guest | `guestName` | `guestAddress` **not** included (never searched, long text) |
| Booking info | `status`, `numGuests`, `totalPrice`, `bookingDate` | `totalPrice` = price × nights |

Unique index (matches the SQL primary key): (`hotelNo`, `guestNo`, `dateFrom`).

## 2. Cities and hotels

- **20 cities**, with Zipfian skew: a few big cities get most bookings.
- **500 hotels in total** (about 25 per city on average; popular cities get more).
- Each hotel has a star rating of **3, 4 or 5 ★** (see section 4):
  - Each hotel's rating is **drawn at random** with probabilities 3★ **84%**, 4★ **12%**, 5★ **4%**.
  - With 500 hotels this gives roughly 420 / 60 / 20. The exact counts come from the seeded run and are reported in the paper.
  - 5★ hotels land mostly in the most popular cities. In the top 5 cities the draw is 82.5% / 12% / 5.5%; in the other 15 cities it is 86.6% / 12% / 1.4%. Overall this gives about 84% / 12% / 4%.
  - Seed 2102 result: **432 × 3★, 51 × 4★, 17 × 5★**.

### City list (ranked by 2025 inbound visits, VisitBritain town data; source link to be added)

| Rank | City | Visits (000s) | Rank | City | Visits (000s) |
|---|---|---|---|---|---|
| 1 | London | 19,292 | 11 | York | 306 |
| 2 | Edinburgh | 2,377 | 12 | Bath | 300 |
| 3 | Manchester | 1,229 | 13 | Cardiff | 298 |
| 4 | Liverpool | 781 | 14 | Inverness | 289 |
| 5 | Glasgow | 693 | 15 | Leeds | 270 |
| 6 | Birmingham | 664 | 16 | Newcastle upon Tyne | 236 |
| 7 | Cambridge | 475 | 17 | Nottingham | 221 |
| 8 | Oxford | 468 | 18 | Crawley | 198 |
| 9 | Bristol | 434 | 19 | Canterbury | 197 |
| 10 | Brighton | 317 | 20 | Aberdeen | 190 |

Note: these are **inbound (overseas) visits only**. VisitBritain warns the figures for cities other than London come from small samples.

### How bookings and hotels are spread across cities

**Decision:** Zipf (θ = 0.99) over the real ranking above. The city *order* comes from VisitBritain, and the *skew* follows YCSB [17]. The real inbound shares (London 66%) were not used, because they are too extreme and cover overseas visitors only.

Expected shares (hotels are spread in the same proportions; the 500 hotels add up exactly):

| Rank | City | Share | Bookings (of 100k) | Hotels (of 500) |
|---|---|---|---|---|
| 1 | London | 27.4% | 27,449 | 137 |
| 2 | Edinburgh | 13.8% | 13,820 | 69 |
| 3 | Manchester | 9.3% | 9,251 | 46 |
| 4 | Liverpool | 7.0% | 6,958 | 35 |
| 5 | Glasgow | 5.6% | 5,579 | 28 |
| 6 | Birmingham | 4.7% | 4,658 | 23 |
| 7 | Cambridge | 4.0% | 3,998 | 20 |
| 8 | Oxford | 3.5% | 3,503 | 18 |
| 9 | Bristol | 3.1% | 3,118 | 16 |
| 10 | Brighton | 2.8% | 2,809 | 14 |
| 11 | York | 2.6% | 2,556 | 13 |
| 12 | Bath | 2.3% | 2,345 | 12 |
| 13 | Cardiff | 2.2% | 2,166 | 11 |
| 14 | Inverness | 2.0% | 2,013 | 10 |
| 15 | Leeds | 1.9% | 1,880 | 9 |
| 16 | Newcastle upon Tyne | 1.8% | 1,764 | 9 |
| 17 | Nottingham | 1.7% | 1,661 | 8 |
| 18 | Crawley | 1.6% | 1,570 | 8 |
| 19 | Canterbury | 1.5% | 1,488 | 7 |
| 20 | Aberdeen | 1.4% | 1,414 | 7 |

Booking counts are expected values. The actual counts come from the seeded random run.

## 3. Room types and base prices (3★ hotel, £ per night)

| Code | Type | Base price | Share of bookings | `numGuests` |
|---|---|---|---|---|
| S | Single | 60–90 | 20% | 1 |
| D | Double | 90–130 | 40% | 1–2 |
| T | Twin | 90–130 | 20% | 1–2 |
| F | Family | 130–180 | 15% | 2–4 |
| X | Suite | 250–400 | 5% | 1–4 |

## 4. Star multipliers

Only **3★–5★** are used. The AA and VisitEngland replaced 1★ and 2★ with an entry-level assessment (The Caterer, Which?), so only 3★–5★ are still official UK ratings.

| Stars | Multiplier | Example: £112 Double |
|---|---|---|
| 3★ | × 1.0 | £112 |
| 4★ | × 1.4 | £157 |
| 5★ | × 2.2 | £246 |

`price` = random base price for the type × star multiplier.

## 5. Dates

- `dateFrom` (check-in): between **1 Jan 2024 and 31 Dec 2026**.
- Length of stay: **1–14 nights**, most often **2 nights**:

  | Nights | Share |
  |---|---|
  | 1 | 20% |
  | 2 | 30% |
  | 3 | 20% |
  | 4–7 | 25% (spread evenly) |
  | 8–14 | 5% (spread evenly) |
- `dateTo` = `dateFrom` + nights.
- **Open bookings (`dateTo` = null):** only for current stays, meaning check-in during the **14 days up to the generation date**. **20%** of those get `dateTo` = null and `totalPrice` = null. That's about 250 bookings (≈0.25%) at 100k.
- `bookingDate` = `dateFrom` − lead time, where lead time is **0–180 days**, most often around **30**:

  | Days ahead | Share |
  |---|---|
  | 0–6 | 15% |
  | 7–20 | 20% |
  | 21–45 | 35% |
  | 46–90 | 20% |
  | 91–180 | 10% |

  (days are spread evenly inside each band)
- Rule: `bookingDate` can never be later than the data-generation date (no bookings made in the future). If it would be, draw the lead time again.

## 6. Status

Set from the dates, compared with the generation date (today):

| Status | Rule | Example |
|---|---|---|
| `completed` | `dateTo` is before today | 10–13 Mar 2025 |
| `checked-in` | `dateFrom` ≤ today and (`dateTo` ≥ today or `dateTo` is null) | 1–6 Dec 2026 |
| `confirmed` | `dateFrom` is after today | 20–22 Dec 2026 |
| `cancelled` | **10%** of bookings, chosen at random from past and future bookings (not open bookings) | – |

Open bookings (`dateTo` = null) are always `checked-in`, never `cancelled`.

## 7. Random seed

**Seed = 2102** (from the course code SEG2102). The same seed always gives the same dataset.

## 8. Guests

| Group | Guests | Bookings each | Bookings in total |
|---|---|---|---|
| One-time guests | 92,000 | exactly 1 | 92,000 (92%) |
| Repeat guests | 2,000 | 2–6 (about 4 on average) | 8,000 (8%) |
| **Total** | **94,000** | | **100,000** |

This is a **design assumption**. It fits an industry opinion figure that about 8–10% of guests on a given night are repeat guests (Hospitality Net, not peer-reviewed). If a repeat guest's two bookings clash on the unique key (same hotel and same check-in day), the generator draws that booking again.

## 9. Rooms per hotel

| Stars | Rooms per hotel |
|---|---|
| 3★ | 40–80 |
| 4★ | 80–150 |
| 5★ | 150–300 |

**Rooms are created first, then bookings pick a room.** This matches the SQL `room` table (roomNo, hotelNo, type, price):
- Each room gets a **fixed type**, using the 20/40/20/15/5 mix, and a **fixed price** (random base price for its type × star multiplier).
- A booking picks a room in its hotel and copies that room's `roomType` and `price`. So the same room always has the same type and price.

Known simplification: the generator does **not** stop two bookings of the same room on overlapping dates. Measured share of active (non-cancelled) bookings that overlap another one: **1.6% at 100k, 7.3% at 500k, 13.9% at 1M**. Hotels and rooms stay the same at every size, so more bookings means more overlaps. No query in the workload checks room availability, so this does not change what the queries measure. It is stated as a limitation in Section V-D.

---

**Spec complete (4 Dec 2026).** Generator: `code/generate_bookings.py`. Dry-run summary at 100k: `code/dataset_summary_100k_seed2102_dryrun.json`.

## 10. The three dataset sizes (seed 2102)

| | 100k | 500k | 1M |
|---|---|---|---|
| Collection in `hotelbench` | `bookings_100k` | `bookings_500k` | `bookings_1000k` |
| London bookings | 27,413 (27.4%) | 136,856 (27.4%) | 274,645 (27.5%) |
| Aberdeen bookings | 1,444 (1.4%) | 7,146 (1.4%) | 14,247 (1.4%) |
| Different guests | 94,000 | 470,000 | 940,000 |
| Confirmed | 2,150 | 11,141 | 22,187 |
| Checked-in | 523 | 2,720 | 5,290 |
| Cancelled | 9,792 | 49,996 | 99,159 |
| Open bookings (no check-out) | 233 | 1,257 | 2,496 |

All three sizes use the same 500 hotels (432 / 51 / 17 by stars) and the same 34,855 rooms.

## 11. Access control

| Account | Used by | Can | Cannot |
|---|---|---|---|
| `appUser` | the booking website | read, add and update bookings | create or drop indexes, delete bookings, change the validator, read the profiler |
| `advisorAdmin` | WACI | read bookings and the profiler, create and drop indexes, build trial indexes in `hotelbench_sample` | add, change or delete bookings, change the validator |

Custom roles are needed because MongoDB's built-in `readWrite` role also allows creating indexes (confirmed by the test).

Scripts: `create_roles.py` makes the accounts and `test_roles.py` checks them. On 7 Dec 2026, 25 of 25 checks passed on a temporary MongoDB 9.0 with access control on. The accounts are not on the normal server, which runs without access control.

Known limit: `advisorAdmin` can also drop the unique index, because MongoDB's `dropIndex` permission covers every index in a collection.

## 12. Test machine (for Section III-A)

| Item | Value |
|---|---|
| CPU | Intel Core i7-12650H (12th Gen), 10 cores, 16 threads |
| RAM | 16 GB, 3200 MT/s |
| Disk | 512 GB-class NVMe SSD (477 GB usable) |
| Operating system | Windows 11 Pro, build 26200 |
| Database | MongoDB 9.0.8, single node, WiredTiger, 7.35 GB cache |
| Software | Python 3.13.3, pymongo 4.20.2 |

Size of each dataset before any advisor adds indexes:

| | 100k | 500k | 1M |
|---|---|---|---|
| Data, uncompressed | 26.9 MB | 134.5 MB | 268.9 MB |
| Data on disk, compressed | 9.4 MB | 47.6 MB | 95.0 MB |
| The two fixed indexes | 2.9 MB | 14.7 MB | 29.9 MB |

Limitation for Section V-D: even the 1M dataset fits fully in MongoDB's 7.35 GB cache. The tests therefore measure in-memory speed, and the results may differ for data larger than memory.
