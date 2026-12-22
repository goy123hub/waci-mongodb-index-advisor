import unittest
from collections import Counter
from datetime import datetime, timedelta
from random import Random

from .collect import summarize
from .workload import TODAY, changes_for, query, schedule


class WorkloadTests(unittest.TestCase):
    def test_exact_counts(self):
        for mix, reads, writes in [
            ("read-heavy", 3800, [120, 50, 30]),
            ("mixed", 2000, [1200, 500, 300]),
            ("write-heavy", 800, [1920, 800, 480]),
        ]:
            plan = schedule(mix, Random(2103))
            self.assertEqual(len(plan), 4000)
            self.assertEqual(plan, schedule(mix, Random(2103)))
            self.assertNotEqual(plan, schedule(mix, Random(2102)))
            counts = Counter(plan)
            expected = [reads * p // 100 for p in [20, 10, 5, 15, 15, 2, 28, 5]]
            self.assertEqual([counts[f"Q{i}"] for i in range(1, 9)], expected)
            self.assertEqual([counts[f"W{i}"] for i in range(1, 4)], writes)

    def test_checkout_variants(self):
        staying = {"status": "checked-in", "dateFrom": TODAY - timedelta(days=3),
                   "dateTo": None, "price": 100}
        opened = changes_for(staying)
        self.assertEqual(opened, {"status": "completed", "dateTo": TODAY, "totalPrice": 300})
        staying["dateTo"] = TODAY
        closed = changes_for(staying)
        self.assertEqual(closed, {"status": "completed"})
        entries = [{"op": "query", "command": {"find": "bookings_100k"}}]
        for change in [opened, closed, {"status": "cancelled"}]:
            entries.append({"op": "update", "command": {"u": {"$set": change}}})
        report = summarize(entries)
        self.assertEqual(report["writes"], {"W1": 0, "W2": 1, "W3": 2})
        self.assertEqual(report["open_checkouts"], 1)

    def test_search_boundaries(self):
        rng = Random(2103)
        match, sort, limit = query("Q7", rng, [], {})
        self.assertEqual((match["roomType"], match["numGuests"], sort, limit),
                         ("F", 4, [("price", 1)], 20))
        for _ in range(100):
            month = query("Q3", rng, [], {})[0]["dateFrom"]
            self.assertEqual(month["$gte"].day, 1)
            self.assertEqual(month["$lt"].day, 1)
            self.assertIn((month["$lt"] - month["$gte"]).days, range(28, 32))
            days = query("Q8", rng, [], {})[0]["bookingDate"]
            self.assertEqual(days["$lte"] - days["$gte"], timedelta(days=2))
            self.assertTrue(datetime(2024, 1, 3) <= days["$lte"] <= TODAY)
