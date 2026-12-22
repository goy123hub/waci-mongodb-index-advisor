import unittest

from .collect import collect, summarize


def find(query, direction=1):
    return {"op": "query", "command": {"find": "bookings_100k", "filter": query,
                                       "sort": {"price": direction}}}


class CollectorTests(unittest.TestCase):
    def test_values_and_order_do_not_split_a_shape(self):
        report = summarize([find({"roomType": "D", "city": "London"}),
                            find({"city": "Edinburgh", "roomType": {"$eq": "T"}}),
                            {"op": "getmore", "command": {}},
                            {"op": "command", "command": {"killCursors": "bookings_100k"}}])
        self.assertEqual(report["reads"], 2)
        self.assertEqual(len(report["shapes"]), 1)
        self.assertEqual(list(report["shapes"][0]["filter"]), ["roomType", "city"])
        self.assertEqual(report["shapes"][0]["frequency"], 1)

    def test_operator_and_sort_direction_matter(self):
        report = summarize([find({"stars": 5}), find({"stars": {"$gte": 4}}),
                            find({"stars": 5}, -1)])
        self.assertEqual(len(report["shapes"]), 3)

    def test_reject_incomplete_log(self):
        with self.assertRaises(ValueError):
            summarize([{"op": "query", "command": {"$truncated": "..."}}])

    def test_reject_same_seed_or_excess_operations_before_connecting(self):
        with self.assertRaises(ValueError):
            collect(None, None, None, None, 2102, 2102, 4000)
        with self.assertRaises(ValueError):
            collect(None, None, None, None, 2103, 2102, 4001)
