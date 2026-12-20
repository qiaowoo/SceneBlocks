"""Recognize the printed AprilTag 36h11 sheet from a webcam or image."""

import argparse
from pathlib import Path
import sys

import cv2
import numpy as np


FACE_NAMES = {0: "上", 1: "下", 2: "左", 3: "右", 4: "前", 5: "后"}
WINDOW_NAME = "AprilTag 36h11 - Q or Esc to quit"


def make_detector():
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    return cv2.aruco.ArucoDetector(dictionary)


def detect(frame, detector):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    corners, ids, _ = detector.detectMarkers(gray)
    tag_ids = sorted(set(ids.ravel().tolist())) if ids is not None else []
    return corners, ids, tag_ids


def print_detections(tag_ids):
    if tag_ids:
        labels = [f"{FACE_NAMES[tag]} (ID {tag})" if tag in FACE_NAMES else f"ID {tag}"
                  for tag in tag_ids]
        print("识别到 " + "、".join(labels), flush=True)
    else:
        print("当前画面未识别到标签。", flush=True)


def scan_image(path, detector):
    encoded = np.fromfile(path, dtype=np.uint8)
    frame = cv2.imdecode(encoded, cv2.IMREAD_COLOR) if encoded.size else None
    if frame is None:
        raise ValueError(f"无法读取图片 {path}")
    _, _, tag_ids = detect(frame, detector)
    print_detections(tag_ids)


def scan_camera(camera_index, detector):
    camera = cv2.VideoCapture(camera_index)
    try:
        if not camera.isOpened():
            raise RuntimeError(f"无法打开摄像头 {camera_index}，请检查连接、权限和摄像头编号。")
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        camera.set(cv2.CAP_PROP_FPS, 30)
        previous_ids = None
        while True:
            ok, frame = camera.read()
            if not ok:
                raise RuntimeError(f"摄像头 {camera_index} 无法读取画面。")
            corners, ids, tag_ids = detect(frame, detector)
            if ids is not None:
                cv2.aruco.drawDetectedMarkers(frame, corners, ids)
            if tag_ids != previous_ids:
                print_detections(tag_ids)
                previous_ids = tag_ids
            cv2.imshow(WINDOW_NAME, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q")) or cv2.getWindowProperty(WINDOW_NAME, cv2.WND_PROP_VISIBLE) < 1:
                break
    finally:
        camera.release()
        cv2.destroyAllWindows()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--camera", type=int, default=0, help="webcam index (default: 0)")
    source.add_argument("--image", type=Path, help="scan a local PNG or JPEG instead")
    args = parser.parse_args()
    detector = make_detector()
    try:
        if args.image is not None:
            scan_image(args.image, detector)
        else:
            scan_camera(args.camera, detector)
    except (OSError, RuntimeError, ValueError, cv2.error) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
