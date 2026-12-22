import json
import unittest

from .ablations import key_set
from .candidates import candidates, propose
from .pilot import MIXES, RESULTS, inputs
from .score import recommend


class AblationTests(unittest.TestCase):
    def test_default_matches_step_five(self):
        for mix in MIXES:
            saved = RESULTS / f"scoring/100k-{mix}-2103.json"
            self.assertEqual(recommend(*inputs(mix)), json.loads(saved.read_text()))

    def test_weight_one_per_shape(self):
        reports = inputs("write-heavy")
        result = recommend(*reports, ablation="no-frequency")
        for row in result["ranked"]:
            q, = row["queries"]
            stats = reports[1]["queries"][q]
            self.assertEqual(row["benefit"], 100000 - stats["estimated_docs_with_index"])
            self.assertEqual(row["write_penalty"], 5 * row["affected_writes"])
        self.assertEqual(result["budget_percent"], 20)

    def test_no_esr_preserves_filter_order_and_sort_direction(self):
        shape = {"query": "test", "filter": {"stars": ["$gte"], "city": ["$eq"]},
                 "sort": [["price", -1]]}
        normal = candidates([shape], {})[0]["keys"]
        original = candidates([shape], {}, no_esr=True)[0]["keys"]
        self.assertEqual(original, (("stars", 1), ("city", 1), ("price", -1)))
        self.assertNotEqual(original, normal)

    def test_no_esr_matches_current_templates(self):
        for mix in MIXES:
            reports = inputs(mix)
            data = type("Collection", (), {"name": "bookings_100k"})()
            proposal = propose(data, reports[0], no_esr=True)
            self.assertTrue(proposal["no_esr"])
            self.assertEqual(recommend(*reports, ablation="no-esr")["ranked"],
                             recommend(*reports)["ranked"])

    def test_refuse_stale_sizes_after_reordering(self):
        train, sel, storage = inputs("mixed")
        shape = next(s for s in train["shapes"] if s["query"] == "Q4")
        shape["filter"] = dict(reversed(list(shape["filter"].items())))
        with self.assertRaisesRegex(ValueError, "Query order changed"):
            recommend(train, sel, storage, ablation="no-esr")
        keys = [["price", 1], ["stars", 1], ["city", 1]]
        sel["queries"]["Q4"]["keys"] = keys
        next(r for r in storage["candidates"] if r["queries"] == ["Q4"])["keys"] = keys
        storage["no_esr"] = True
        recommend(train, sel, storage, ablation="no-esr")
        with self.assertRaises(ValueError):
            recommend(train, sel, storage)

    def test_no_budget_keeps_positive_score_requirement(self):
        for mix in MIXES:
            reports = inputs(mix)
            full = recommend(*reports)
            unlimited = recommend(*reports, ablation="no-budget")
            self.assertIsNone(unlimited["budget_bytes"])
            self.assertIsNone(unlimited["budget_percent"])
            for before, after in zip(full["ranked"], unlimited["ranked"]):
                self.assertEqual(before["score"], after["score"])
                self.assertEqual(after["decision"] == "selected", after["score"] > 0)
            self.assertEqual(key_set(full) == key_set(unlimited), mix != "read-heavy")

    def test_no_write_penalty_matches_zero_lambda(self):
        for mix in MIXES:
            reports = inputs(mix)
            result = recommend(*reports, ablation="no-write-penalty")
            self.assertEqual(result["lambda"], 0)
            self.assertEqual(result["ranked"], recommend(*reports, penalty=0)["ranked"])
            self.assertEqual(key_set(result) == key_set(recommend(*reports)), mix != "write-heavy")
