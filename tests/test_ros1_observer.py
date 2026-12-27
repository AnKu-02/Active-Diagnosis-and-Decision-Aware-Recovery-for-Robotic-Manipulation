import json
import sys
import tempfile
import unittest
from pathlib import Path

from trace_lab.hardware.ros1_observer import (
    CaptureRequest,
    ObservationError,
    _joint_record,
    write_capture,
)


class Stamp:
    secs = 12
    nsecs = 34


class Header:
    frame_id = "base"
    stamp = Stamp()


class JointMessage:
    header = Header()
    name = ["joint_1", "joint_2"]
    position = [0.1, 0.2]
    velocity = [0.01, 0.02]
    effort = [1, 2]


class Encoded:
    def tobytes(self):
        return b"jpeg-data"


class FakeCv2:
    @staticmethod
    def imencode(extension, frame):
        return extension == ".jpg" and frame == "frame", Encoded()


class TestRos1ObservationBoundary(unittest.TestCase):
    def test_import_does_not_require_ros(self):
        self.assertNotIn("rospy", sys.modules)

    def test_camera_message_auto_detection(self):
        self.assertEqual(CaptureRequest().resolved_camera_message, "raw")
        request = CaptureRequest(camera_topic="/old/camera/compressed")
        self.assertEqual(request.resolved_camera_message, "compressed")

    def test_request_rejects_unsafe_or_ambiguous_values(self):
        with self.assertRaises(ObservationError):
            CaptureRequest(camera_topic="camera")
        with self.assertRaises(ObservationError):
            CaptureRequest(camera_timeout=0)

    def test_joint_state_keeps_position_velocity_and_effort(self):
        record = _joint_record(JointMessage(), "/joint_states")
        self.assertEqual(record["status"], "observed")
        self.assertEqual(record["positions"], [0.1, 0.2])
        self.assertEqual(record["velocities"], [0.01, 0.02])
        self.assertEqual(record["efforts"], [1.0, 2.0])

    def test_capture_is_written_once_with_checksum(self):
        with tempfile.TemporaryDirectory() as parent:
            destination = Path(parent) / "observation_01"
            write_capture(destination, "frame", {"source": "test"}, FakeCv2)
            saved = json.loads((destination / "observation.json").read_text())
            self.assertEqual(saved["image_file"], "frame.jpg")
            self.assertEqual(len(saved["image_sha256"]), 64)
            with self.assertRaises(ObservationError):
                write_capture(destination, "frame", {"source": "test"}, FakeCv2)


if __name__ == "__main__":
    unittest.main()
