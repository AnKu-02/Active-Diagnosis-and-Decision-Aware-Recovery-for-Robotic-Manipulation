#!/usr/bin/env python3
"""READ-ONLY ROS1 camera and joint-state capture for the lab PC."""
import argparse

from trace_lab.hardware.ros1_observer import CaptureRequest, capture, write_capture


def main():
    parser = argparse.ArgumentParser(description="ROS1 read-only capture, no robot commands")
    parser.add_argument("--camera-topic", default="/camera/color/image_raw")
    parser.add_argument("--joint-topic", default="/joint_states")
    parser.add_argument("--camera-message", choices=("auto", "raw", "compressed"), default="auto",
                        help="auto treats topics ending in /compressed as CompressedImage")
    parser.add_argument("--output", required=True, help="Folder for captured observation")
    parser.add_argument("--timeout", type=float, default=10.0, help="camera wait timeout in seconds")
    parser.add_argument("--joint-timeout", type=float, default=2.0)
    args = parser.parse_args()
    request = CaptureRequest(camera_topic=args.camera_topic, joint_topic=args.joint_topic,
                             camera_message=args.camera_message, camera_timeout=args.timeout,
                             joint_timeout=args.joint_timeout)
    frame, record = capture(request)
    destination = write_capture(args.output, frame, record)
    print("Captured read-only data to", destination)


if __name__ == "__main__":
    main()
