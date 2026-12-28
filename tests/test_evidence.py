import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from trace_lab.cli import main
from trace_lab.evidence import inspect_capture


class TestCaptureEvidence(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.image = b"\xff\xd8mock JPEG\xff\xd9"
        (self.directory / "frame.jpg").write_bytes(self.image)
        self.metadata = {
            "schema_version": 1,
            "source": "ros1_read_only",
            "captured_at_utc": "2026-12-27T15:00:00+00:00",
            "camera": {"header": {"stamp": {"secs": 100, "nsecs": 950_000_000}},
                       "decoded_width": 2, "decoded_height": 3, "decoded_channels": 3},
            "joint_state": {"status": "observed", "names": ["joint1"], "positions": [0.1],
                            "velocities": [], "efforts": [],
                            "header": {"stamp": {"secs": 101, "nsecs": 50_000_000}}},
            "image_file": "frame.jpg",
            "image_sha256": sha256(self.image).hexdigest(),
        }
        (self.directory / "observation.json").write_text(json.dumps(self.metadata), encoding="utf-8")

    def test_records_offset_across_second_boundary_without_asserting_sync(self):
        with patch("trace_lab.evidence._jpeg_shape", return_value=(3, 2, 3)):
            evidence = inspect_capture(self.directory)
        validation = evidence["validation"]
        self.assertTrue(validation["jpeg_verified"])
        self.assertEqual(validation["joint_minus_camera_header_ns"], 100_000_000)
        self.assertFalse(validation["clock_alignment_verified"])
        self.assertTrue(validation["timing_warnings"])
        self.assertEqual(evidence["observation"], self.metadata)

    def test_rejects_an_image_changed_after_capture(self):
        (self.directory / "frame.jpg").write_bytes(self.image + b"changed")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            inspect_capture(self.directory)

    def test_cli_links_baseline_and_manually_labeled_case_without_updating_prior(self):
        scenario = Path(__file__).resolve().parents[1] / "config" / "illustrative_pick.json"
        for label in (None, "Test label describing a missed lift"):
            with self.subTest(label=label):
                log = self.directory / ("failure.json" if label else "baseline.json")
                argv = ["trace-lab", "--scenario", str(scenario), "--capture", str(self.directory), "--log", str(log)]
                if label:
                    argv.extend(["--failure-label", label])
                with patch("sys.argv", argv), patch("trace_lab.evidence._jpeg_shape", return_value=(3, 2, 3)):
                    with redirect_stdout(io.StringIO()):
                        main()
                record = json.loads(log.read_bytes())
                experiment = record["experiment"]
                self.assertEqual(experiment["operator_failure_label"], label)
                expected_scope = "failure_case_advisory" if label else "conditional_model_preview"
                self.assertEqual(experiment["result_scope"], expected_scope)
                self.assertEqual(record["result"]["belief"], experiment["scenario_model"]["prior"])
                self.assertEqual(record["result"]["recommendation"], "supervised_grip_check")

    def test_operator_trial_logs_before_after_and_recorded_probe_capture(self):
        folder = self.directory / "trial"
        folder.mkdir()
        for phase in ("before", "after", "probe_01"):
            capture = folder / phase
            capture.mkdir()
            (capture / "frame.jpg").write_bytes(self.image)
            (capture / "observation.json").write_text(json.dumps(self.metadata), encoding="utf-8")
        scenario = Path(__file__).resolve().parents[1] / "config" / "illustrative_pick.json"
        case = folder / "trial.json"
        for label in ("success", "failure"):
            with self.subTest(label=label):
                diagnostics = [] if label == "success" else [{
                    "probe": "supervised_grip_check", "outcome": "grip_issue_visible",
                    "note": "Simulated evidence fixture", "capture": "probe_01",
                }]
                case.write_text(json.dumps({
                    "source": "operator_recorded", "trial_id": "test_fixture",
                    "captures": {"before": "before", "after": "after"},
                    "task_observation": {"label": label, "note": "Simulated test label"},
                    "diagnostic_outcomes": diagnostics,
                }), encoding="utf-8")
                log = self.directory / (label + ".json")
                argv = ["trace-lab", "--scenario", str(scenario), "--trial", str(case), "--log", str(log)]
                with patch("sys.argv", argv), patch("trace_lab.evidence._jpeg_shape", return_value=(3, 2, 3)):
                    with redirect_stdout(io.StringIO()):
                        main()
                record = json.loads(log.read_bytes())
                captures = record["experiment"]["captures"]
                self.assertEqual(captures["before"]["observation"], self.metadata)
                self.assertEqual(Path(captures["after"]["directory"]), folder / "after")
                if label == "success":
                    self.assertEqual(set(captures), {"before", "after"})
                    self.assertEqual(record["result"]["recommendation"], "no_action")
                else:
                    self.assertEqual(Path(captures["diagnostic_01"]["directory"]), folder / "probe_01")
                    self.assertAlmostEqual(record["result"]["belief"]["weak_grasp"], 0.315 / 0.41)
                    self.assertEqual(record["result"]["recommendation"], "retry_grip_check")


if __name__ == "__main__":
    unittest.main()
