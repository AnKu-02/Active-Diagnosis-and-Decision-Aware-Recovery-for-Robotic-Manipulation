import json
import unittest
from pathlib import Path
from trace_lab.core import ModelError, Scenario


class TestReasoning(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = json.loads((Path(__file__).parent.parent / "config" / "illustrative_pick.json").read_text())
        cls.model = Scenario(data)

    def test_posterior_sums_to_one(self):
        posterior = self.model.update(self.model.prior, "supervised_reobserve", "pose_offset_visible")
        self.assertAlmostEqual(sum(posterior.values()), 1)
        self.assertGreater(posterior["pose_offset"], self.model.prior["pose_offset"])

    def test_recommendation_is_structured(self):
        result = self.model.recommend()
        self.assertIn(result["recommendation_type"], ("probe", "recover"))
        self.assertEqual(len(result["probes"]), 2)
        for score in result["probes"]:
            self.assertGreaterEqual(score["information_gain_bits"], -1e-9)

    def test_probability_validation(self):
        bad = {"name": "broken", "hypotheses": ["a", "b"],
               "prior": {"a": .1, "b": .1}, "recoveries": {"x": {"a": 1, "b": 0}}, "probes": {}}
        with self.assertRaises(ModelError):
            Scenario(bad)

    def test_no_probes_selects_recovery(self):
        data = {"name": "simple", "hypotheses": ["a"], "prior": {"a": 1},
                "recoveries": {"continue": {"a": 1}}, "probes": {}}
        self.assertEqual(Scenario(data).recommend()["recommendation"], "continue")

    def test_abstain_option(self):
        data = {"name": "risky", "hypotheses": ["a"], "prior": {"a": 1},
                "recoveries": {"continue": {"a": -2}}, "probes": {}}
        self.assertEqual(Scenario(data).recommend()["recommendation"], "abstain")


if __name__ == "__main__":
    unittest.main()
