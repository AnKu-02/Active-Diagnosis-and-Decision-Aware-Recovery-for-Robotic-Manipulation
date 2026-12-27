"""Read-only ROS1 observation adapter.

ROS dependencies are imported only inside :func:`capture`, so the offline TRACE
reasoner and its tests remain usable on machines without ROS.  This module has no
publisher, service client, action client, NeuraPy import, or actuator API.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path


class ObservationError(ValueError):
    """Invalid capture request or an observation that cannot be persisted."""


def _topic(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.startswith("/") or any(c.isspace() for c in value):
        raise ObservationError("{} must be an absolute ROS topic without whitespace".format(field))
    return value


@dataclass(frozen=True)
class CaptureRequest:
    """Configuration for one camera frame and one nearby joint-state sample."""

    camera_topic: str = "/camera/color/image_raw"
    joint_topic: str = "/joint_states"
    camera_message: str = "auto"
    camera_timeout: float = 10.0
    joint_timeout: float = 2.0

    def __post_init__(self):
        _topic(self.camera_topic, "camera_topic")
        _topic(self.joint_topic, "joint_topic")
        if self.camera_message not in ("auto", "raw", "compressed"):
            raise ObservationError("camera_message must be auto, raw, or compressed")
        for field in ("camera_timeout", "joint_timeout"):
            value = getattr(self, field)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
                raise ObservationError("{} must be a positive number".format(field))

    @property
    def resolved_camera_message(self) -> str:
        if self.camera_message == "auto":
            return "compressed" if self.camera_topic.endswith("/compressed") else "raw"
        return self.camera_message


def _stamp(stamp):
    return {"secs": int(stamp.secs), "nsecs": int(stamp.nsecs)}


def _header(header):
    return {"frame_id": str(header.frame_id), "stamp": _stamp(header.stamp)}


def _joint_record(message, topic: str):
    """Convert a sensor_msgs/JointState-like object to JSON-safe data."""
    return {
        "status": "observed",
        "topic": topic,
        "header": _header(message.header),
        "names": [str(value) for value in message.name],
        "positions": [float(value) for value in message.position],
        "velocities": [float(value) for value in message.velocity],
        "efforts": [float(value) for value in message.effort],
    }


def capture(request: CaptureRequest):
    """Return ``(BGR frame, observation metadata)`` after read-only ROS waits."""
    import rospy
    from cv_bridge import CvBridge
    from sensor_msgs.msg import CompressedImage, Image, JointState

    if not rospy.core.is_initialized():
        rospy.init_node("trace_readonly_observer", anonymous=True, disable_signals=True)

    bridge = CvBridge()
    kind = request.resolved_camera_message
    message_class = CompressedImage if kind == "compressed" else Image
    image = rospy.wait_for_message(request.camera_topic, message_class,
                                   timeout=request.camera_timeout)
    if kind == "compressed":
        frame = bridge.compressed_imgmsg_to_cv2(image, desired_encoding="bgr8")
        image_details = {"message_type": "sensor_msgs/CompressedImage",
                         "format": str(image.format)}
    else:
        frame = bridge.imgmsg_to_cv2(image, desired_encoding="bgr8")
        image_details = {
            "message_type": "sensor_msgs/Image",
            "encoding": str(image.encoding),
            "width": int(image.width),
            "height": int(image.height),
            "step": int(image.step),
        }
    if frame is None or getattr(frame, "size", 0) == 0:
        raise ObservationError("camera message converted to an empty frame")

    try:
        joints = rospy.wait_for_message(request.joint_topic, JointState,
                                        timeout=request.joint_timeout)
        joint_state = _joint_record(joints, request.joint_topic)
    except rospy.ROSException as exc:
        joint_state = {"status": "unavailable", "topic": request.joint_topic,
                       "reason": str(exc)}

    camera = {"topic": request.camera_topic, "header": _header(image.header)}
    camera.update(image_details)
    camera["decoded_width"] = int(frame.shape[1])
    camera["decoded_height"] = int(frame.shape[0])
    camera["decoded_channels"] = int(frame.shape[2]) if len(frame.shape) > 2 else 1
    record = {
        "schema_version": 1,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": "ros1_read_only",
        "camera": camera,
        "joint_state": joint_state,
        "operator_annotation": None,
        "notes": "No command, service, action, NeuraPy, or gripper interface was used.",
    }
    return frame, record


def write_capture(destination, frame, record, cv2_module=None):
    """Persist one immutable observation directory without overwriting evidence."""
    if cv2_module is None:
        import cv2 as cv2_module

    destination = Path(destination)
    try:
        destination.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise ObservationError("output directory already exists: {}".format(destination)) from exc

    ok, encoded = cv2_module.imencode(".jpg", frame)
    if not ok:
        raise ObservationError("could not encode camera frame as JPEG")
    image_bytes = encoded.tobytes()
    record = dict(record)
    record["image_file"] = "frame.jpg"
    record["image_sha256"] = sha256(image_bytes).hexdigest()
    try:
        with (destination / "frame.jpg").open("xb") as handle:
            handle.write(image_bytes)
        with (destination / "observation.json").open("x", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2)
            handle.write("\n")
    except Exception:
        # Leave any created evidence in place; never silently replace or remove it.
        raise
    return destination.resolve()
