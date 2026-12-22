"""The Step 1 training workload from Workload_Spec.md."""

import sys
from datetime import datetime, timedelta
from pathlib import Path
from random import Random

# Reuse Member A's generator without changing it.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "code"))
import generate_bookings as gen

TODAY = datetime(2026, 12, 4)
WEIGHTS = gen.zipf_weights(len(gen.CITIES), gen.ZIPF_THETA)
READ_PERCENT = {"read-heavy": 95, "mixed": 50, "write-heavy": 20}
READ_SHARES = [20, 10, 5, 15, 15, 2, 28, 5]
WRITE_SHARES = [60, 25, 15]
KEY = ["hotelNo", "guestNo", "dateFrom"]


def schedule(mix, rng):
    """4,000 operations give whole numbers for every share in every mix."""
    reads = 4000 * READ_PERCENT[mix] // 100
    plan = []
    for i, share in enumerate(READ_SHARES, 1):
        plan.extend([f"Q{i}"] * (reads * share // 100))
    for i, share in enumerate(WRITE_SHARES, 1):
        plan.extend([f"W{i}"] * ((4000 - reads) * share // 100))
    rng.shuffle(plan)
    return plan


def city(rng):
    return rng.choices(gen.CITIES, weights=WEIGHTS)[0]


def query(q, rng, guests, hotels):
    """Return the filter, ordered sort and limit. Q6 uses this filter in $match."""
    if q == "Q1":
        return {"guestNo": rng.choice(guests)}, [("dateFrom", -1)], 0
    if q in ("Q2", "Q5"):
        hotel = rng.choice(hotels[city(rng)])["hotelNo"]
        if q == "Q2":
            week = {"$gt": TODAY, "$lte": TODAY + timedelta(days=7)}
            return {"hotelNo": hotel, "status": "confirmed", "dateFrom": week}, [("dateFrom", 1)], 0
        return {"hotelNo": hotel, "status": "checked-in"}, [("roomNo", 1)], 0
    if q == "Q3":
        year, month = divmod(rng.randrange(36), 12)
        start = datetime(2024 + year, month + 1, 1)
        end = (start + timedelta(days=31)).replace(day=1)
        return {"city": city(rng), "status": "cancelled", "dateFrom": {"$gte": start, "$lt": end}}, [], 0
    if q == "Q4":
        return {"city": city(rng), "stars": {"$gte": 4}, "price": {"$lt": 150}}, [], 0
    if q == "Q6":
        year = {"$gte": datetime(2026, 1, 1), "$lt": datetime(2027, 1, 1)}
        return {"status": {"$in": ["completed", "checked-in"]}, "dateFrom": year}, [], 0
    if q == "Q7":
        return {"city": city(rng), "roomType": "F", "numGuests": 4}, [("price", 1)], 20
    if q == "Q8":
        first = datetime(2024, 1, 3)
        day = first + timedelta(days=rng.randint(0, (TODAY - first).days))
        return {"bookingDate": {"$gte": day - timedelta(days=2), "$lte": day}}, [("bookingDate", -1)], 0
    raise ValueError(q)


def read(collection, q, parameters):
    match, sort, limit = parameters
    if q == "Q6":
        group = {"_id": "$city", "revenue": {"$sum": "$totalPrice"}}
        return list(collection.aggregate([{"$match": match}, {"$group": group}], comment=q))
    cursor = collection.find(match, comment=q)
    if sort:
        cursor = cursor.sort(sort)
    return list(cursor.limit(limit))


def new_booking(rng, hotels, guest, name, used):
    hotel = rng.choice(hotels[city(rng)])
    room, code, price, low, high = rng.choice(hotel["rooms"])
    arrival = TODAY + timedelta(days=rng.randint(1, (gen.DATE_END - TODAY.date()).days))
    while (hotel["hotelNo"], guest, arrival) in used:
        arrival = TODAY + timedelta(days=rng.randint(1, (gen.DATE_END - TODAY.date()).days))
    used.add((hotel["hotelNo"], guest, arrival))
    nights = gen.draw_band(rng, gen.NIGHTS_BANDS)
    return {
        "hotelNo": hotel["hotelNo"], "hotelName": hotel["hotelName"],
        "city": hotel["city"], "stars": hotel["stars"], "roomNo": room,
        "roomType": code, "price": price, "numGuests": rng.randint(low, high),
        "guestNo": guest, "guestName": name,
        "bookingDate": TODAY, "status": "confirmed", "dateFrom": arrival,
        "dateTo": arrival + timedelta(days=nights), "totalPrice": price * nights,
    }


def changes_for(booking):
    if booking["status"] == "confirmed":
        return {"status": "cancelled"}
    changes = {"status": "completed"}
    if booking["dateTo"] is None:
        nights = max(1, (TODAY - booking["dateFrom"]).days)
        changes.update(dateTo=TODAY, totalPrice=nights * booking["price"])
    return changes


def prepare_operations(collection, mix):
    """Read setup data once. Generate the same operations for training and replay."""
    catalog_rng = Random(gen.DEFAULT_SEED)
    catalog, by_city, _ = gen.build_hotels(catalog_rng, WEIGHTS)
    gen.build_rooms(catalog_rng, catalog)
    hotels = {name: [catalog[i] for i in ids] for name, ids in zip(gen.CITIES, by_city)}
    guests = sorted(collection.distinct("guestNo"))
    pools = {}
    for op, status in [("W2", "confirmed"), ("W3", "checked-in")]:
        rows = collection.find({"status": status}, KEY + ["status", "dateTo", "price"])
        pools[op] = list(rows.sort([(field, 1) for field in KEY]))

    def operations(rng):
        plan = schedule(mix, rng)
        for op, rows in pools.items():
            if len(rows) < plan.count(op):
                raise ValueError(f"Insufficient {op} targets. Reload fresh data.")
            rng.shuffle(rows)
        # Give the new cohort disjoint IDs while keeping the generator's repeat guests.
        sequence, names, _, _ = gen.build_guest_sequence(rng, plan.count("W1"))
        used = set()
        for op in plan:
            if op.startswith("Q"):
                yield op, query(op, rng, guests, hotels)
            elif op == "W1":
                guest = sequence.pop()
                yield op, new_booking(rng, hotels, guests[-1] + guest, names[guest], used)
            else:
                booking = pools[op].pop()
                key = {field: booking[field] for field in KEY}
                yield op, (key, changes_for(booking))

    return operations


def prepare(collection, mix):
    """Prepare outside the profiler, then execute one training pass."""
    operations = prepare_operations(collection, mix)

    def run_once(target, rng):
        for op, parameters in operations(rng):
            if op.startswith("Q"):
                read(target, op, parameters)
            elif op == "W1":
                target.insert_one(parameters)
            else:
                key, changes = parameters
                result = target.update_one(key, {"$set": changes})
                if result.modified_count != 1:
                    raise RuntimeError(f"{op} failed to change one booking")

    return run_once
