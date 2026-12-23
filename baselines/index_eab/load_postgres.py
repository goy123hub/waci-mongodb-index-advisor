import argparse

import psycopg2
from psycopg2.extras import execute_values
from pymongo import MongoClient

parser = argparse.ArgumentParser()
parser.add_argument("--size", choices=["100k", "500k", "1000k"], default="100k")
parser.add_argument("--pg-db", default="hotelbench")
args = parser.parse_args()

collection_name = "bookings_" + args.size
bookings = MongoClient("mongodb://localhost:27017")["hotelbench"][collection_name]

fields = ["hotelNo", "roomNo", "guestNo", "dateFrom", "dateTo", "hotelName", "city", "stars",
          "roomType", "price", "guestName", "status", "numGuests", "totalPrice", "bookingDate"]

pg = psycopg2.connect(dbname=args.pg_db, host="localhost")
pg.autocommit = True
cur = pg.cursor()

cur.execute(f"drop table if exists {collection_name}")
cur.execute(f"""
    create table {collection_name} (
        hotelno integer not null,
        roomno integer not null,
        guestno integer not null,
        datefrom timestamp not null,
        dateto timestamp,
        hotelname text not null,
        city text not null,
        stars integer not null,
        roomtype text not null,
        price integer not null,
        guestname text not null,
        status text not null,
        numguests integer not null,
        totalprice integer,
        bookingdate timestamp not null,
        primary key (hotelno, guestno, datefrom)
    )
""")

rows = []
for booking in bookings.find({}, {"_id": 0}):
    rows.append(tuple(booking.get(field) for field in fields))
    if len(rows) == 10000:
        execute_values(cur, f"insert into {collection_name} values %s", rows)
        rows = []
if rows:
    execute_values(cur, f"insert into {collection_name} values %s", rows)

cur.execute(f"analyze {collection_name}")
cur.execute("create extension if not exists hypopg")

cur.execute(f"select count(*) from {collection_name}")
print(collection_name, "rows in postgres:", cur.fetchone()[0])
print("mongodb count:", bookings.count_documents({}))
