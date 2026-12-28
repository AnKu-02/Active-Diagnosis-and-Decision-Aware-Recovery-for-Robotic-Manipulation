"""Validate saved capture artifacts without connecting to ROS."""
import json
from datetime import datetime
from hashlib import sha256
from math import isfinite
from pathlib import Path


def _stamp_ns(header):
    secs, nsecs = header["stamp"]["secs"], header["stamp"]["nsecs"]
    if type(secs) is not int or type(nsecs) is not int or secs < 0 or not 0 <= nsecs < 10**9:
        raise ValueError("Invalid ROS header timestamp")
    total = secs * 10**9 + nsecs
    if not total:
        raise ValueError("Missing ROS header timestamp")
    return total


def _jpeg_shape(image):
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise ValueError("Capture validation requires OpenCV and NumPy from the lab environment") from exc

    frame = cv2.imdecode(np.frombuffer(image, dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError("Could not decode frame.jpg")
    return frame.shape


def inspect_capture(directory):
    """Return verified evidence and report the gap between the two ROS stamps."""
    directory = Path(directory)
    metadata_bytes = (directory / "observation.json").read_bytes()
    record = json.loads(metadata_bytes)
    if record.get("schema_version") != 1 or record.get("source") != "ros1_read_only":
        raise ValueError("Expected a version 1 read-only ROS capture")
    if record.get("image_file") != "frame.jpg":
        raise ValueError("Expected the capture image to be frame.jpg")
    image = (directory / "frame.jpg").read_bytes()
    if sha256(image).hexdigest() != record["image_sha256"]:
        raise ValueError("frame.jpg does not match the recorded SHA-256")
    if not image.startswith(b"\xff\xd8") or not image.endswith(b"\xff\xd9"):
        raise ValueError("frame.jpg is missing JPEG markers")

    camera = record["camera"]
    dimensions = (camera["decoded_height"], camera["decoded_width"], camera["decoded_channels"])
    if _jpeg_shape(image) != dimensions:
        raise ValueError("JPEG dimensions do not match the camera metadata")

    joints = record["joint_state"]
    if joints["status"] != "observed":
        raise ValueError("The capture has no joint-state sample")
    names = joints["names"]
    if not names or not all(isinstance(name, str) and name for name in names) or len(set(names)) != len(names):
        raise ValueError("Expected nonempty, unique joint names")
    for field in ("positions", "velocities", "efforts"):
        values = joints[field]
        if (len(values) != len(names) and (values or field == "positions")) or any(
            type(value) not in (int, float) or not isfinite(value) for value in values
        ):
            raise ValueError("Invalid joint-state {}".format(field))

    camera_ns = _stamp_ns(camera["header"])
    joint_ns = _stamp_ns(joints["header"])
    captured_at = datetime.fromisoformat(record["captured_at_utc"])
    if captured_at.utcoffset() is None:
        raise ValueError("Expected a timezone-aware host capture timestamp")
    camera_offset = round(camera_ns / 1e9 - captured_at.timestamp(), 6)
    joint_offset = round(joint_ns / 1e9 - captured_at.timestamp(), 6)
    timing_warnings = []
    if max(abs(camera_offset), abs(joint_offset)) > 5:
        timing_warnings.append("ROS header and capture-host timestamps differ by more than five seconds. Verify clock alignment.")
    return {
        "observation_sha256": sha256(metadata_bytes).hexdigest(),
        "observation": record,
        "validation": {
            "jpeg_verified": True,
            "joint_count": len(names),
            "timing_method": "sequential ROS samples; synchronization unverified",
            "joint_minus_camera_header_ns": joint_ns - camera_ns,
            "camera_header_minus_host_capture_seconds": camera_offset,
            "joint_header_minus_host_capture_seconds": joint_offset,
            "clock_alignment_verified": False,
            "timing_warnings": timing_warnings,
        },
    }


def trial_capture_paths(trial, trial_directory):
    """Resolve operator-assigned capture roles without ordering by ROS timestamps."""
    references = {}
    if "captures" in trial:
        captures = trial["captures"]
        if not isinstance(captures, dict) or set(captures) != {"before", "after"}:
            raise ValueError("trial captures must contain before and after directories")
        references.update(captures)
    for index, diagnostic in enumerate(trial.get("diagnostic_outcomes", []), start=1):
        if "capture" in diagnostic:
            references["diagnostic_{:02d}".format(index)] = diagnostic["capture"]
    if references and trial["source"] == "hypothetical":
        raise ValueError("Hypothetical trials cannot include a real capture")

    paths = {}
    for phase, directory in references.items():
        if not isinstance(directory, str) or not directory.strip():
            raise ValueError("{} capture must be a nonempty directory path".format(phase))
        paths[phase] = (trial_directory / directory).resolve()
    if "before" in paths and paths["before"] == paths["after"]:
        raise ValueError("Before and after must be separate captures")
    return paths
