"""Encode recorded lens frames (JPG/PNG sequence) into a video. Runs with the bundled runtime Python (OpenCV).

Paths on this machine contain non-ASCII characters (D:\\物理世界ai视频\\...): OpenCV's imread/VideoWriter
do not open such paths on Windows, so frames are decoded via imdecode and the video is written to an
ASCII temp path first and then moved into place with shutil.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np


def read_image(path):
    data = np.fromfile(str(path), dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def main():
    if len(sys.argv) < 4:
        print(json.dumps({"error": "usage: recording_encode.py <frames_dir> <video_path> <fps>"}))
        return 1
    frames_dir = Path(sys.argv[1])
    video_path = Path(sys.argv[2])
    fps = float(sys.argv[3])
    files = sorted(p for p in frames_dir.iterdir()
                   if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp"))
    if not files:
        print(json.dumps({"error": "no frames"}))
        return 1
    first = read_image(files[0])
    if first is None:
        print(json.dumps({"error": "cannot read first frame"}))
        return 1
    height, width = first.shape[:2]
    temp_dir = Path(tempfile.gettempdir())
    temp_video = temp_dir / f"sceneblocks_rec_{abs(hash(str(video_path))) % 10**8}.mp4"
    writer = cv2.VideoWriter(str(temp_video), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    out = video_path
    if not writer.isOpened():
        temp_video = temp_video.with_suffix(".avi")
        out = video_path.with_suffix(".avi")
        writer = cv2.VideoWriter(str(temp_video), cv2.VideoWriter_fourcc(*"MJPG"), fps, (width, height))
    if not writer.isOpened():
        print(json.dumps({"error": "VideoWriter failed"}))
        return 1
    count = 0
    for f in files:
        img = read_image(f)
        if img is None:
            continue
        if img.shape[:2] != (height, width):
            img = cv2.resize(img, (width, height))
        writer.write(img)
        count += 1
    writer.release()
    if count == 0:
        print(json.dumps({"error": "no decodable frames"}))
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        if out.exists():
            out.unlink()
        shutil.move(str(temp_video), str(out))
    except OSError as exc:
        print(json.dumps({"error": f"move failed: {exc}"}))
        return 1
    print(json.dumps({"video": str(out), "frames": count, "width": width, "height": height,
                      "fps": round(fps, 2)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
