"""
Create the two least-privilege MongoDB accounts for the WACI project.

  appUser       the booking website: can read, add and update bookings,
                but CANNOT create or drop indexes.
  advisorAdmin  where WACI runs: can read bookings and the profiler and can
                create or drop indexes, but CANNOT change any booking.

Why custom roles: MongoDB's built-in "readWrite" role also allows createIndex
and dropIndex, so it would let the website change the indexes.

MongoDB only enforces these roles when access control (authorization) is on.
WARNING: before turning it on for a real server, create an administrator
account first, or you can lock yourself out.

Usage (asks for a password for each account):
  python create_roles.py --uri "mongodb://localhost:27017"
"""

import argparse
import getpass

from pymongo import MongoClient

DB = "hotelbench"
SAMPLE_DB = "hotelbench_sample"  # WACI builds trial indexes on a copy here

# Roles live in "admin" because advisorAdmin needs privileges on two databases.
ROLES = {
    "bookingApp": [
        {"resource": {"db": DB, "collection": ""},
         "actions": ["find", "insert", "update"]},
    ],
    "indexAdvisor": [
        # Read bookings and statistics, manage indexes, switch the profiler on/off.
        {"resource": {"db": DB, "collection": ""},
         "actions": ["find", "listCollections", "listIndexes", "collStats", "indexStats",
                     "createIndex", "dropIndex", "enableProfiler"]},
        # An empty collection name does not cover system collections.
        {"resource": {"db": DB, "collection": "system.profile"},
         "actions": ["find"]},
        # Scratch area for estimating index size on a sample.
        {"resource": {"db": SAMPLE_DB, "collection": ""},
         "actions": ["find", "insert", "createCollection", "dropCollection",
                     "listCollections", "listIndexes", "collStats",
                     "createIndex", "dropIndex"]},
    ],
}

USERS = {"appUser": "bookingApp", "advisorAdmin": "indexAdvisor"}


def create_roles_and_users(client, passwords):
    admin = client["admin"]
    for role, privileges in ROLES.items():
        exists = admin.command("rolesInfo", role)["roles"]
        cmd = "updateRole" if exists else "createRole"
        admin.command(cmd, role, privileges=privileges, roles=[])
    for user, role in USERS.items():
        exists = admin.command("usersInfo", user)["users"]
        cmd = "updateUser" if exists else "createUser"
        admin.command(cmd, user, pwd=passwords[user], roles=[{"role": role, "db": "admin"}])


def main():
    ap = argparse.ArgumentParser(description="Create appUser and advisorAdmin.")
    ap.add_argument("--uri", default="mongodb://localhost:27017")
    args = ap.parse_args()
    passwords = {u: getpass.getpass(f"Choose a password for {u}: ") for u in USERS}
    if not all(passwords.values()):
        raise SystemExit("Passwords cannot be empty.")
    create_roles_and_users(MongoClient(args.uri), passwords)
    print("Created:", ", ".join(f"{u} ({r})" for u, r in USERS.items()))


if __name__ == "__main__":
    main()
