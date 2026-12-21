"""
Synthetic hotel-booking generator for the SEG2102 WACI project.

Builds hotels -> rooms -> guests -> bookings following Dataset_Spec.md, then
(optionally) loads them into MongoDB with a $jsonSchema validator and a unique
index on (hotelNo, guestNo, dateFrom).

Same --seed and same --today always give exactly the same dataset.

Examples
--------
  # Check the numbers only (no MongoDB needed):
  python generate_bookings.py --n 100000 --dry-run

  # Load 100k bookings into MongoDB (drops the old collection first):
  python generate_bookings.py --n 100000 --drop
"""

import argparse
import json
import random
import time
from collections import Counter
from datetime import date, datetime, timedelta

# ---------------------------------------------------------------------------
# 1. Fixed settings from Dataset_Spec.md
# ---------------------------------------------------------------------------

DEFAULT_SEED = 2102
# Fixed "today" so re-runs on another day still give the same data.
DEFAULT_TODAY = "2026-12-04"

N_HOTELS = 500
ZIPF_THETA = 0.99

# 20 cities ranked by VisitBritain 2025 inbound visits (rank 1 = most popular).
CITIES = [
    "London", "Edinburgh", "Manchester", "Liverpool", "Glasgow",
    "Birmingham", "Cambridge", "Oxford", "Bristol", "Brighton",
    "York", "Bath", "Cardiff", "Inverness", "Leeds",
    "Newcastle upon Tyne", "Nottingham", "Crawley", "Canterbury", "Aberdeen",
]

# Star ratings (3-5 only). Overall about 84% / 12% / 4%; 5-star hotels are
# placed mostly in the 5 most popular cities.
STAR_PROBS_TOP5 = {3: 0.825, 4: 0.12, 5: 0.055}
STAR_PROBS_OTHER = {3: 0.866, 4: 0.12, 5: 0.014}
STAR_MULTIPLIER = {3: 1.0, 4: 1.4, 5: 2.2}
ROOMS_PER_HOTEL = {3: (40, 80), 4: (80, 150), 5: (150, 300)}

# code: (name, base price low, base price high (3-star, GBP/night), share, min guests, max guests)
ROOM_TYPES = {
    "S": ("Single", 60, 90, 0.20, 1, 1),
    "D": ("Double", 90, 130, 0.40, 1, 2),
    "T": ("Twin", 90, 130, 0.20, 1, 2),
    "F": ("Family", 130, 180, 0.15, 2, 4),
    "X": ("Suite", 250, 400, 0.05, 1, 4),
}

DATE_START = date(2024, 1, 1)
DATE_END = date(2026, 12, 31)

# (min nights, max nights, share)
NIGHTS_BANDS = [(1, 1, 0.20), (2, 2, 0.30), (3, 3, 0.20), (4, 7, 0.25), (8, 14, 0.05)]
# (min days ahead, max days ahead, share)
LEAD_BANDS = [(0, 6, 0.15), (7, 20, 0.20), (21, 45, 0.35), (46, 90, 0.20), (91, 180, 0.10)]

OPEN_WINDOW_DAYS = 14      # "current stay" = check-in within the last 14 days
OPEN_SHARE = 0.20          # 20% of current stays have no check-out yet
CANCEL_SHARE = 0.10        # 10% of (non-open) bookings are cancelled

ONE_TIME_SHARE = 0.92      # 92% of bookings come from one-time guests
REPEAT_GUEST_SHARE = 0.02  # repeat guests = 2% of n (2,000 at 100k)
REPEAT_MIN, REPEAT_MAX = 2, 6

STATUSES = ["completed", "checked-in", "confirmed", "cancelled"]

# Word lists for synthetic names (no real people or hotels intended).
HOTEL_WORDS_A = ["Silversky", "Alvater", "Aiken", "Sutera", "Riverside", "Kingsway",
                 "Harbour", "Oakfield", "Westgate", "Northgate", "Abbey", "Victoria",
                 "Parkview", "Station", "Castle", "Bridge", "Garden", "Crown",
                 "Highfield", "Meadow", "Cathedral", "Regent", "Lakeside", "Market"]
HOTEL_WORDS_B = ["Hotel", "House", "Inn", "Lodge", "Court", "Rooms", "Suites", "Grand Hotel"]
FIRST_NAMES = ["John", "Aline", "Mike", "Mary", "Oliver", "Amelia", "George", "Isla",
               "Harry", "Ava", "Jack", "Emily", "Noah", "Sophia", "Leo", "Grace",
               "Arthur", "Lily", "Muhammad", "Freya", "Oscar", "Ella", "Charlie", "Mia",
               "Thomas", "Chloe", "Henry", "Ruby", "Aisha", "Wei", "Priya", "Arjun",
               "Siti", "Daniel", "Hannah", "Ethan", "Zara", "Lucas", "Nur", "Kenji"]
LAST_NAMES = ["Smith", "Jones", "Taylor", "Brown", "Williams", "Wilson", "Johnson",
              "Davies", "Patel", "Robinson", "Wright", "Thompson", "Evans", "Walker",
              "White", "Roberts", "Green", "Hall", "Wood", "Jackson", "Clarke", "Khan",
              "Lewis", "Hughes", "Edwards", "Turner", "Hill", "Moore", "Lee", "Tan",
              "Wong", "Singh", "Ahmed", "Murray", "Campbell", "Stewart", "Kelly",
              "Morgan", "Scott", "Baker"]


# ---------------------------------------------------------------------------
# 2. Small helpers
# ---------------------------------------------------------------------------

def zipf_weights(k, theta):
    """Zipf weights 1/i^theta for ranks 1..k, normalised to sum to 1."""
    w = [1.0 / (i ** theta) for i in range(1, k + 1)]
    s = sum(w)
    return [x / s for x in w]


def split_exact(total, weights):
    """Split an integer total by weights so the parts add up exactly (largest remainder)."""
    raw = [total * w for w in weights]
    parts = [int(x) for x in raw]
    order = sorted(range(len(raw)), key=lambda i: raw[i] - parts[i], reverse=True)
    for i in order[: total - sum(parts)]:
        parts[i] += 1
    return parts


def pick_weighted(rng, items, weights):
    return rng.choices(items, weights=weights, k=1)[0]


def draw_band(rng, bands):
    lo, hi, _ = pick_weighted(rng, bands, [b[2] for b in bands])
    return rng.randint(lo, hi)


def to_dt(d):
    """BSON stores datetimes, not dates."""
    return datetime(d.year, d.month, d.day)


# ---------------------------------------------------------------------------
# 3. Build hotels, rooms and guests
# ---------------------------------------------------------------------------

def build_hotels(rng, city_weights):
    hotels_per_city = split_exact(N_HOTELS, city_weights)
    hotels = []          # list of dicts
    by_city = []         # by_city[c] = list of hotel indexes in that city
    hotel_no = 1
    for c, count in enumerate(hotels_per_city):
        probs = STAR_PROBS_TOP5 if c < 5 else STAR_PROBS_OTHER
        ids = []
        for _ in range(count):
            stars = pick_weighted(rng, list(probs), list(probs.values()))
            name = f"{rng.choice(HOTEL_WORDS_A)} {rng.choice(HOTEL_WORDS_B)}"
            hotels.append({"hotelNo": hotel_no, "hotelName": name,
                           "city": CITIES[c], "stars": stars, "rooms": []})
            ids.append(len(hotels) - 1)
            hotel_no += 1
        by_city.append(ids)
    return hotels, by_city, hotels_per_city


def build_rooms(rng, hotels):
    codes = list(ROOM_TYPES)
    shares = [ROOM_TYPES[c][3] for c in codes]
    for h in hotels:
        lo, hi = ROOMS_PER_HOTEL[h["stars"]]
        for room_no in range(1, rng.randint(lo, hi) + 1):
            code = pick_weighted(rng, codes, shares)
            _, p_lo, p_hi, _, g_lo, g_hi = ROOM_TYPES[code]
            price = round(rng.uniform(p_lo, p_hi) * STAR_MULTIPLIER[h["stars"]])
            h["rooms"].append((room_no, code, price, g_lo, g_hi))


def build_guest_sequence(rng, n):
    """Return (list of guestNo, one per booking, shuffled) and the guest-name table."""
    n_one_time = round(n * ONE_TIME_SHARE)
    n_repeat_guests = round(n * REPEAT_GUEST_SHARE)
    repeat_bookings = n - n_one_time
    if repeat_bookings < n_repeat_guests * REPEAT_MIN or repeat_bookings > n_repeat_guests * REPEAT_MAX:
        raise ValueError("Repeat-guest settings cannot add up for this n")

    # Each repeat guest starts with 2 bookings; spread the rest randomly (max 6 each).
    counts = [REPEAT_MIN] * n_repeat_guests
    extra = repeat_bookings - REPEAT_MIN * n_repeat_guests
    open_slots = list(range(n_repeat_guests))
    while extra > 0:
        i = rng.randrange(len(open_slots))
        g = open_slots[i]
        counts[g] += 1
        extra -= 1
        if counts[g] == REPEAT_MAX:
            open_slots[i] = open_slots[-1]
            open_slots.pop()

    total_guests = n_one_time + n_repeat_guests
    guest_ids = list(range(1, total_guests + 1))
    rng.shuffle(guest_ids)
    repeat_ids = guest_ids[:n_repeat_guests]
    one_time_ids = guest_ids[n_repeat_guests:]

    sequence = list(one_time_ids)
    for gid, c in zip(repeat_ids, counts):
        sequence.extend([gid] * c)
    rng.shuffle(sequence)

    names = {gid: f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
             for gid in range(1, total_guests + 1)}
    return sequence, names, n_one_time, n_repeat_guests


# ---------------------------------------------------------------------------
# 4. Build bookings
# ---------------------------------------------------------------------------

def draw_booking_date(rng, date_from, today):
    """bookingDate = dateFrom - lead time, never later than today."""
    if (date_from - today).days > LEAD_BANDS[-1][1]:
        return today  # only possible if --today is set far in the past
    for _ in range(1000):
        lead = draw_band(rng, LEAD_BANDS)
        booked = date_from - timedelta(days=lead)
        if booked <= today:
            return booked
    return today


def generate(n, seed, today):
    rng = random.Random(seed)
    city_weights = zipf_weights(len(CITIES), ZIPF_THETA)

    hotels, by_city, hotels_per_city = build_hotels(rng, city_weights)
    build_rooms(rng, hotels)
    guest_seq, guest_names, n_one_time, n_repeat_guests = build_guest_sequence(rng, n)

    span_days = (DATE_END - DATE_START).days + 1
    used_keys = set()
    city_idx = list(range(len(CITIES)))
    bookings = []
    clashes = 0

    for guest_no in guest_seq:
        c = pick_weighted(rng, city_idx, city_weights)
        h = hotels[rng.choice(by_city[c])]
        room_no, code, price, g_lo, g_hi = rng.choice(h["rooms"])

        # Unique key (hotelNo, guestNo, dateFrom): redraw the date if it clashes.
        while True:
            date_from = DATE_START + timedelta(days=rng.randrange(span_days))
            key = (h["hotelNo"], guest_no, date_from)
            if key not in used_keys:
                used_keys.add(key)
                break
            clashes += 1

        nights = draw_band(rng, NIGHTS_BANDS)
        date_to = date_from + timedelta(days=nights)
        booking_date = draw_booking_date(rng, date_from, today)
        total_price = price * nights

        is_current = today - timedelta(days=OPEN_WINDOW_DAYS - 1) <= date_from <= today
        if is_current and rng.random() < OPEN_SHARE:
            date_to = None
            total_price = None
            status = "checked-in"
        elif rng.random() < CANCEL_SHARE:
            status = "cancelled"
        elif date_from > today:
            status = "confirmed"
        elif date_to < today:
            status = "completed"
        else:
            status = "checked-in"

        bookings.append({
            "hotelNo": h["hotelNo"],
            "roomNo": room_no,
            "guestNo": guest_no,
            "dateFrom": to_dt(date_from),
            "dateTo": to_dt(date_to) if date_to else None,
            "hotelName": h["hotelName"],
            "city": h["city"],
            "stars": h["stars"],
            "roomType": code,
            "price": price,
            "guestName": guest_names[guest_no],
            "status": status,
            "numGuests": rng.randint(g_lo, g_hi),
            "totalPrice": total_price,
            "bookingDate": to_dt(booking_date),
        })

    meta = {
        "seed": seed, "today": today.isoformat(), "n": n,
        "hotels_per_city": dict(zip(CITIES, hotels_per_city)),
        "hotels_by_stars": dict(sorted(Counter(h["stars"] for h in hotels).items())),
        "rooms_total": sum(len(h["rooms"]) for h in hotels),
        "guests_one_time": n_one_time, "guests_repeat": n_repeat_guests,
        "unique_key_redraws": clashes,
    }
    return bookings, meta


# ---------------------------------------------------------------------------
# 5. Summary (for checking against the spec and for Section III)
# ---------------------------------------------------------------------------

def summarise(bookings, meta):
    n = len(bookings)
    pct = lambda c: {k: f"{v} ({100 * v / n:.1f}%)" for k, v in c.most_common()}
    nights = [(b["dateTo"] - b["dateFrom"]).days for b in bookings if b["dateTo"]]
    leads = [(b["dateFrom"] - b["bookingDate"]).days for b in bookings]
    per_guest = Counter(b["guestNo"] for b in bookings)
    return {
        **meta,
        "bookings_by_city": pct(Counter(b["city"] for b in bookings)),
        "bookings_by_room_type": pct(Counter(b["roomType"] for b in bookings)),
        "bookings_by_stars": pct(Counter(b["stars"] for b in bookings)),
        "bookings_by_status": pct(Counter(b["status"] for b in bookings)),
        "open_bookings_dateTo_null": sum(1 for b in bookings if b["dateTo"] is None),
        "nights_mean": round(sum(nights) / len(nights), 2),
        "nights_2_share": f"{100 * sum(1 for x in nights if x == 2) / len(nights):.1f}%",
        "lead_days_mean": round(sum(leads) / n, 1),
        "lead_days_max": max(leads),
        "price_min": min(b["price"] for b in bookings),
        "price_max": max(b["price"] for b in bookings),
        "distinct_guests": len(per_guest),
        "bookings_from_one_time_guests": sum(1 for c in per_guest.values() if c == 1),
        "max_bookings_per_guest": max(per_guest.values()),
    }


# ---------------------------------------------------------------------------
# 6. Load into MongoDB
# ---------------------------------------------------------------------------

VALIDATOR = {
    "$jsonSchema": {
        "bsonType": "object",
        "required": ["hotelNo", "roomNo", "guestNo", "dateFrom", "dateTo", "hotelName",
                     "city", "stars", "roomType", "price", "guestName", "status",
                     "numGuests", "totalPrice", "bookingDate"],
        "properties": {
            "hotelNo": {"bsonType": "int", "minimum": 1},
            "roomNo": {"bsonType": "int", "minimum": 1},
            "guestNo": {"bsonType": "int", "minimum": 1},
            "dateFrom": {"bsonType": "date"},
            "dateTo": {"bsonType": ["date", "null"]},
            "hotelName": {"bsonType": "string"},
            "city": {"enum": CITIES},
            "stars": {"bsonType": "int", "minimum": 3, "maximum": 5},
            "roomType": {"enum": list(ROOM_TYPES)},
            "price": {"bsonType": "int", "minimum": 1},
            "guestName": {"bsonType": "string"},
            "status": {"enum": STATUSES},
            "numGuests": {"bsonType": "int", "minimum": 1, "maximum": 4},
            "totalPrice": {"bsonType": ["int", "null"]},
            "bookingDate": {"bsonType": "date"},
        },
    }
}


def load_into_mongo(bookings, uri, db_name, coll_name, drop):
    from pymongo import MongoClient, ASCENDING  # imported here so --dry-run needs no pymongo

    client = MongoClient(uri)
    db = client[db_name]
    if coll_name in db.list_collection_names():
        if not drop:
            raise SystemExit(f"{db_name}.{coll_name} already exists. Re-run with --drop to replace it.")
        db[coll_name].drop()

    db.create_collection(coll_name, validator=VALIDATOR, validationLevel="strict",
                         validationAction="error")
    coll = db[coll_name]

    start = time.perf_counter()
    batch = 10_000
    for i in range(0, len(bookings), batch):
        coll.insert_many(bookings[i:i + batch], ordered=False)
    load_s = time.perf_counter() - start

    # Same rule as the SQL primary key booking_PK(hotelNo, guestNo, dateFrom).
    coll.create_index([("hotelNo", ASCENDING), ("guestNo", ASCENDING), ("dateFrom", ASCENDING)],
                      unique=True, name="uniq_hotel_guest_dateFrom")
    return coll.count_documents({}), load_s


# ---------------------------------------------------------------------------
# 7. Command line
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Generate synthetic hotel bookings (Dataset_Spec.md).")
    ap.add_argument("--n", type=int, default=100_000, help="number of bookings (100000, 500000, 1000000)")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--today", default=DEFAULT_TODAY, help="fixed 'today' date, YYYY-MM-DD")
    ap.add_argument("--uri", default="mongodb://localhost:27017")
    ap.add_argument("--db", default="hotelbench")
    ap.add_argument("--collection", default=None, help="default: bookings_<n>")
    ap.add_argument("--drop", action="store_true", help="replace the collection if it exists")
    ap.add_argument("--dry-run", action="store_true", help="generate and summarise only, no MongoDB")
    ap.add_argument("--summary", default=None, help="where to save the summary JSON")
    args = ap.parse_args()

    today = date.fromisoformat(args.today)
    coll_name = args.collection or f"bookings_{args.n // 1000}k"

    t0 = time.perf_counter()
    bookings, meta = generate(args.n, args.seed, today)
    gen_s = time.perf_counter() - t0
    summary = summarise(bookings, meta)
    summary["generate_seconds"] = round(gen_s, 1)

    if not args.dry_run:
        count, load_s = load_into_mongo(bookings, args.uri, args.db, coll_name, args.drop)
        summary.update({"mongo_collection": f"{args.db}.{coll_name}",
                        "mongo_count": count, "load_seconds": round(load_s, 1)})

    out = args.summary or f"dataset_summary_{args.n // 1000}k_seed{args.seed}.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2))
    print(f"\nSummary saved to {out}")


if __name__ == "__main__":
    main()
