from datetime import datetime, timedelta

cities = [
    "London", "Edinburgh", "Manchester", "Liverpool", "Glasgow",
    "Birmingham", "Cambridge", "Oxford", "Bristol", "Brighton",
    "York", "Bath", "Cardiff", "Inverness", "Leeds",
    "Newcastle upon Tyne", "Nottingham", "Crawley", "Canterbury", "Aberdeen",
]
city_weights = [1 / (rank ** 0.99) for rank in range(1, len(cities) + 1)]

hotels_in_city = {}
highest_guest = {"guestNo": 0}


def load_from(bookings):
    hotels_in_city.clear()
    for row in bookings.aggregate([{"$group": {"_id": {"city": "$city", "hotelNo": "$hotelNo"}}}]):
        hotels_in_city.setdefault(row["_id"]["city"], []).append(row["_id"]["hotelNo"])
    for city in hotels_in_city:
        hotels_in_city[city].sort()
    highest_guest["guestNo"] = bookings.find_one(sort=[("guestNo", -1)])["guestNo"]


def pick_city(rng):
    return rng.choices(cities, city_weights)[0]


def pick_hotel(rng):
    return rng.choice(hotels_in_city[pick_city(rng)])


def q1_my_bookings(rng):
    return {"filter": {"guestNo": rng.randint(1, highest_guest["guestNo"])},
            "sort": [("dateFrom", -1)]}


def q2_arrivals_next_week(rng):
    return {"filter": {"hotelNo": pick_hotel(rng), "status": "confirmed",
                       "dateFrom": {"$gt": datetime(2026, 12, 4), "$lte": datetime(2026, 12, 11)}},
            "sort": [("dateFrom", 1)]}


def q3_cancelled_in_month(rng):
    month = rng.randrange(36)
    start = datetime(2024 + month // 12, month % 12 + 1, 1)
    month += 1
    end = datetime(2024 + month // 12, month % 12 + 1, 1)
    return {"filter": {"city": pick_city(rng), "status": "cancelled",
                       "dateFrom": {"$gte": start, "$lt": end}}}


def q4_good_hotels_under_150(rng):
    return {"filter": {"city": pick_city(rng), "stars": {"$gte": 4}, "price": {"$lt": 150}}}


def q5_checked_in_now(rng):
    return {"filter": {"hotelNo": pick_hotel(rng), "status": "checked-in"},
            "sort": [("roomNo", 1)]}


def q6_revenue_per_city(rng):
    return {"pipeline": [
        {"$match": {"status": {"$in": ["completed", "checked-in"]},
                    "dateFrom": {"$gte": datetime(2026, 1, 1), "$lt": datetime(2027, 1, 1)}}},
        {"$group": {"_id": "$city", "revenue": {"$sum": "$totalPrice"}}},
    ]}


def q7_cheapest_family_rooms(rng):
    return {"filter": {"city": pick_city(rng), "roomType": "F", "numGuests": 4},
            "sort": [("price", 1)], "limit": 20}


def q8_booked_recently(rng):
    first_day = datetime(2024, 1, 3)
    day = first_day + timedelta(days=rng.randint(0, (datetime(2026, 12, 4) - first_day).days))
    return {"filter": {"bookingDate": {"$gte": day - timedelta(days=2), "$lte": day}},
            "sort": [("bookingDate", -1)]}


searches = {
    "Q1 my bookings": q1_my_bookings,
    "Q2 arrivals next week": q2_arrivals_next_week,
    "Q3 cancelled in a month": q3_cancelled_in_month,
    "Q4 4-star+ under 150": q4_good_hotels_under_150,
    "Q5 checked in now": q5_checked_in_now,
    "Q6 revenue per city": q6_revenue_per_city,
    "Q7 cheapest family rooms": q7_cheapest_family_rooms,
    "Q8 booked recently": q8_booked_recently,
}

search_shares = {
    "Q1 my bookings": 20,
    "Q2 arrivals next week": 10,
    "Q3 cancelled in a month": 5,
    "Q4 4-star+ under 150": 15,
    "Q5 checked in now": 15,
    "Q6 revenue per city": 2,
    "Q7 cheapest family rooms": 28,
    "Q8 booked recently": 5,
}


def run_search(bookings, search):
    if "pipeline" in search:
        return list(bookings.aggregate(search["pipeline"]))
    cursor = bookings.find(search["filter"])
    if "sort" in search:
        cursor = cursor.sort(search["sort"])
    if "limit" in search:
        cursor = cursor.limit(search["limit"])
    return list(cursor)
