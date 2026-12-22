import json
import unittest
from pathlib import Path

from .candidates import candidates, esr_key


def shape(query, fields):
    return {"query": query, "filter": {field: ["$eq"] for field in fields}, "sort": []}


class CandidateTests(unittest.TestCase):
    def test_all_recorded_shapes(self):
        path = Path(__file__).resolve().parents[1] / "results/training/100k-read-heavy-2103.json"
        report = json.loads(path.read_text())
        rows = candidates(report["shapes"], {"stars": 0.1, "price": 0.8})
        expected = {
            "Q1": (("guestNo", 1), ("dateFrom", -1)),
            "Q2": (("hotelNo", 1), ("status", 1), ("dateFrom", 1)),
            "Q3": (("city", 1), ("status", 1), ("dateFrom", 1)),
            "Q4": (("city", 1), ("stars", 1), ("price", 1)),
            "Q5": (("hotelNo", 1), ("status", 1), ("roomNo", 1)),
            "Q6": (("status", 1), ("dateFrom", 1)),
            "Q7": (("city", 1), ("roomType", 1), ("numGuests", 1), ("price", 1)),
            "Q8": (("bookingDate", -1),),
        }
        self.assertEqual({row["queries"][0]: row["keys"] for row in rows}, expected)

    def test_esr_reorders_an_unordered_filter(self):
        example = {"query": "test", "filter": {"stars": ["$gte"], "city": ["$eq"]},
                   "sort": [["price", -1]]}
        self.assertEqual(esr_key(example, {}), (("city", 1), ("price", -1), ("stars", 1)))

    def test_more_selective_range_first(self):
        q4 = {"query": "Q4", "filter": {"city": ["$eq"], "stars": ["$gte"], "price": ["$lt"]},
              "sort": []}
        key = esr_key(q4, {"stars": 0.8, "price": 0.2})
        self.assertEqual(key, (("city", 1), ("price", 1), ("stars", 1)))

    def test_prefix_and_duplicate_are_counted_once(self):
        shapes = [shape("a", ["city"]), shape("b", ["city", "status"]),
                  shape("c", ["city", "status"]), shape("d", ["city", "stars"])]
        rows = candidates(shapes, {})
        self.assertEqual(len(rows), 2)
        self.assertEqual(sorted(q for row in rows for q in row["queries"]), list("abcd"))
        self.assertEqual(rows, candidates(reversed(shapes), {}))

    def test_direction_is_part_of_the_prefix(self):
        short = {"query": "a", "filter": {}, "sort": [["price", -1]]}
        long = shape("b", ["price", "city"])
        self.assertEqual(len(candidates([short, long], {})), 2)
