import unittest
from unittest.mock import Mock, patch

from .storage import estimate_storage, measure_candidates
from .workload import KEY


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.source = Mock()
        self.source.name = "bookings_100k"
        self.source.count_documents.return_value = 100000
        self.sample = Mock()
        self.sample.name = "waci_test"
        self.sample.database.name = "hotelbench_sample"
        self.sample.count_documents.return_value = 10000
        self.sample.index_information.return_value = {
            "_id_": {"key": [("_id", 1)]},
            "uniq_hotel_guest_dateFrom": {"key": [(k, 1) for k in KEY], "unique": True},
        }
        self.rows = [{"queries": ["Q8"], "keys": [["bookingDate", -1]]}]
        self.proposal = {"collection": self.source.name, "dataset_seed": 2102,
                         "training_seed": 2103, "candidates": self.rows}

    @patch("waci.storage.storage_stats")
    def test_scale_only_extra_indexes_in_decimal_mb(self, stats):
        self.sample.create_index.return_value = "bookingDate_-1"
        stats.side_effect = [{"size": 30000000}, {"indexSizes": {
            "_id_": 500000, "uniq_hotel_guest_dateFrom": 600000, "bookingDate_-1": 120000}}]
        result = estimate_storage(self.source, self.sample, self.proposal)
        self.sample.create_index.assert_called_once_with([("bookingDate", -1)])
        self.source.create_index.assert_not_called()
        self.assertEqual(result["total_estimated_bytes"], 1200000)
        self.assertEqual(result["candidates"][0]["estimated_mb"], 1.2)

    def test_wrong_sample_size(self):
        self.sample.count_documents.return_value = 9999
        with self.assertRaises(ValueError):
            estimate_storage(self.source, self.sample, self.proposal)
        self.sample.create_index.assert_not_called()

    def test_refuse_main_database(self):
        self.sample.database.name = "hotelbench"
        with self.assertRaises(ValueError):
            estimate_storage(self.source, self.sample, self.proposal)
        self.sample.create_index.assert_not_called()

    def test_duplicate_or_permanent_key(self):
        for rows in [self.rows * 2, [{"keys": [["_id", 1]]}],
                     [{"keys": [(field, 1) for field in KEY]}]]:
            with self.assertRaises(ValueError):
                measure_candidates(self.sample, rows)
        self.sample.create_index.assert_not_called()

    @patch("waci.storage.storage_stats")
    def test_missing_size_cannot_be_scored_as_free(self, stats):
        stats.return_value = {"indexSizes": {}}
        with self.assertRaises(RuntimeError):
            measure_candidates(self.sample, self.rows)
