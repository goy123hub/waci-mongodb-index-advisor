import unittest
from collections import Counter
from unittest.mock import Mock

from bson import BSON

from .selectivity import sample_rows, summarize_filters, training_filters


class SelectivityTests(unittest.TestCase):
    def test_weight_repeated_values_and_count_zero_matches(self):
        sample = Mock()
        sample.find.return_value.explain.side_effect = [
            {"executionStats": {"executionSuccess": True, "nReturned": n, "totalDocsExamined": 100}}
            for n in [30, 0]
        ]
        filters = Counter({BSON.encode({"city": "London"}): 3, BSON.encode({"city": "York"}): 1})
        row = summarize_filters(sample, filters, 1000, 100)
        self.assertEqual(row["selectivity"], 90 / 400)
        self.assertEqual(row["estimated_docs_with_index"], 225)
        self.assertEqual(row["zero_match_reads"], 1)
        self.assertEqual(sample.find.call_count, 2)

    def test_reject_changed_source_size(self):
        source = Mock()
        source.name = "bookings_100k"
        source.count_documents.return_value = 100120
        with self.assertRaises(ValueError):
            sample_rows(source, 2104)

    def test_no_timed_seed_replay(self):
        source = Mock()
        source.name = "bookings_100k"
        report = {"collection": source.name, "dataset_seed": 2102,
                  "training_seed": 2103, "timed_seed": 2103}
        with self.assertRaises(ValueError):
            training_filters(source, report)
        source.find.assert_not_called()

    def test_reject_failed_explain(self):
        sample = Mock()
        sample.find.return_value.explain.return_value = {"executionStats": {"executionSuccess": False}}
        with self.assertRaises(RuntimeError):
            summarize_filters(sample, {BSON.encode({"guestNo": 42}): 1}, 1000, 100)
