import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from trace_lab.cli import main
from trace_lab.core import ModelError, Scenario
from trace_lab.trial import replay_trial


CONFIG = Path(__file__).resolve().parents[1] / "config"


def hypothetical_trial(*outcomes, label="failure", **options):
    return {"source": "hypothetical",
            "task_observation": {"label": label, "note": "Hypothetical outcome for testing"},
            "diagnostic_outcomes": [{"probe": probe, "outcome": outcome, "note": "Hypothetical diagnostic result"}
                                    for probe, outcome in outcomes],
            **options}


def deterministic_scenario():
    hypotheses = ("a", "b", "c")
    return Scenario({
        "name": "algorithm_test_only",
        "hypotheses": hypotheses,
        "prior": {"a": 0.5, "b": 0.3, "c": 0.2},
        "recoveries": {"recover_" + target: {h: 1 if h == target else -1 for h in hypotheses}
                       for target in hypotheses},
        "probes": {"check_" + target: {"cost": cost, "outcomes": ["yes", "no"],
                                       "likelihoods": {h: {"yes": int(h == target), "no": int(h != target)}
                                                       for h in hypotheses}}
                   for target, cost in (("a", 0.05), ("b", 0.06))},
    })


class TestTrial(unittest.TestCase):
    def test_exact_posterior_and_recovery(self):
        model = Scenario(json.loads((CONFIG / "illustrative_pick.json").read_bytes()))
        trial = json.loads((CONFIG / "hypothetical_pick_trial.json").read_bytes())
        replay = replay_trial(model, trial)
        initial, after = replay["sequence"]
        self.assertEqual(initial["decision"]["recommendation"], "supervised_grip_check")
        self.assertAlmostEqual(after["outcome_probability"], 0.41)
        self.assertAlmostEqual(after["decision"]["belief"]["weak_grasp"], 0.315 / 0.41)
        self.assertAlmostEqual(sum(after["decision"]["belief"].values()), 1.0)
        self.assertEqual(after["decision"]["recommendation"], "retry_grip_check")

    def test_replans_with_another_probe_and_keeps_uncertainty(self):
        replay = replay_trial(deterministic_scenario(), hypothetical_trial(("check_a", "no"), ("check_b", "yes")))
        initial, after_first, after_second = replay["sequence"]
        self.assertEqual(initial["decision"]["recommendation"], "check_a")
        self.assertEqual(after_first["decision"]["recommendation"], "check_b")
        self.assertGreater(after_first["decision"]["entropy_bits"], 0.9)
        self.assertAlmostEqual(after_first["decision"]["belief"]["b"], 0.6)
        self.assertTrue(after_second["followed_recommendation"])
        self.assertEqual(after_second["decision"]["probes"], [])
        self.assertEqual(replay["result"]["recommendation"], "recover_b")

    def test_abstains_when_no_probe_and_no_positive_recovery(self):
        replay = replay_trial(deterministic_scenario(), hypothetical_trial(available_probes=[]))
        self.assertEqual(replay["result"]["recommendation_type"], "abstain")
        self.assertEqual(replay["result"]["direct_recovery_value"], 0.0)
        self.assertGreater(replay["result"]["entropy_bits"], 1.0)

    def test_success_skips_failure_model(self):
        result = replay_trial(deterministic_scenario(), hypothetical_trial(label="success"))["result"]
        self.assertEqual(result["recommendation_type"], "no_action")
        self.assertIsNone(result["belief"])

    def test_rejects_bad_diagnostic_observations(self):
        invalid = [
            (hypothetical_trial(label="unknown"), "success or failure"),
            (hypothetical_trial(("unknown", "yes")), "unknown"),
            (hypothetical_trial(("check_a", "ambiguous")), "unknown outcome"),
            (hypothetical_trial(("check_a", "yes"), ("check_b", "yes")), "impossible observation"),
            (hypothetical_trial(("check_a", "yes"), ("check_a", "yes")), "already used"),
            (hypothetical_trial(("check_a", "yes"), label="success"), "successful task"),
        ]
        for trial, error in invalid:
            with self.subTest(error=error), self.assertRaisesRegex(ModelError, error):
                replay_trial(deterministic_scenario(), trial)

    def test_evsi_and_information_gain_can_choose_different_actions(self):
        data = json.loads((CONFIG / "illustrative_pick.json").read_bytes())
        data["probes"]["supervised_grip_check"]["cost"] = 0.30
        result = replay_trial(Scenario(data), hypothetical_trial())["result"]
        self.assertEqual(result["information_gain_only_baseline"], "supervised_grip_check")
        self.assertEqual(result["recommendation"], "supervised_reobserve")
        self.assertEqual(result["best_direct_recovery"], "retry_pose_adjustment")

    def test_cli_writes_replayable_hypothetical_log_and_rejects_real_capture_attachment(self):
        argv = ["trace-lab", "--scenario", str(CONFIG / "illustrative_pick.json"),
                "--trial", str(CONFIG / "hypothetical_pick_trial.json")]
        with tempfile.TemporaryDirectory() as parent:
            log = Path(parent) / "trial.json"
            with patch("sys.argv", argv + ["--log", str(log)]), redirect_stdout(io.StringIO()):
                main()
            record = json.loads(log.read_bytes())
            experiment = record["experiment"]
            self.assertEqual(experiment["result_scope"], "algorithm_test_only")
            self.assertIsNone(experiment["capture"])
            replay = replay_trial(Scenario(experiment["scenario_model"]), experiment["trial_input"])
            self.assertEqual(experiment["reasoning_sequence"], replay["sequence"])
            self.assertEqual(record["result"], replay["result"])
        with patch("sys.argv", argv + ["--capture", "unused"]), redirect_stderr(io.StringIO()) as errors:
            with self.assertRaises(SystemExit) as exc:
                main()
        self.assertEqual(exc.exception.code, 2)
        self.assertIn("Hypothetical trials cannot include a real capture", errors.getvalue())
