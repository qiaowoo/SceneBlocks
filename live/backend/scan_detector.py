#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""方块扫描识别器：读外接 USB 顶部摄像头，检测「识别框」内的 AprilTag，写出 blockId。

识别框 = 画面中心的一块小矩形（归一化坐标）。只有 tag 中心点落在框内，才算被识别。
结果写到 /tmp/sceneblocks_scan.json，后端 /api/bind/scan-status 读它。

延迟优化：用后台线程持续把 MJPEG 流读干净（丢弃旧帧），检测循环只取「最新一帧」，
避免消费速度慢于 15fps 生产速度时 TCP 缓冲越积越延迟。

运行（用带 OpenCV 的 python）：
    python scan_detector.py
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time

import cv2


_RUNTIME = os.environ.get("SCENEBLOCKS_RUNTIME_DIR") or ("/tmp" if os.path.isdir("/tmp") else tempfile.gettempdir())
OUT_FILE = os.path.join(_RUNTIME, "sceneblocks_scan.json")
CAMERA_URL = "http://127.0.0.1:8767/preview.mjpg"  # 外接 USB 顶部摄像头的本地 MJPEG
# 识别框（归一化 u,v，画面中心较小的一块）
SCAN_REGION = (0.38, 0.36, 0.62, 0.64)

# tag 范围 -> 方块槽位（与 dual_camera_bridge 的 (cube-1)*6 对齐）
TAG_TO_SLOT = {}
for _t in range(6):          # 0-5   -> 方块1 ship
    TAG_TO_SLOT[_t] = "ship"
for _t in range(24, 30):     # 24-29 -> 方块5 ship_c
    TAG_TO_SLOT[_t] = "ship_c"
for _t in range(30, 36):     # 30-35 -> 方块6 ship_b
    TAG_TO_SLOT[_t] = "ship_b"

SLOT_NAMES = {"ship": "方块1", "ship_c": "方块5", "ship_b": "方块6"}


def _write(payload):
    tmp = OUT_FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp, OUT_FILE)
    except OSError:
        pass


class FrameReader(threading.Thread):
    """持续读 MJPEG，只保留最新一帧（丢弃旧帧，消除积压延迟）。"""

    def __init__(self, url):
        super().__init__(daemon=True)
        self.url = url
        self.lock = threading.Lock()
        self.frame = None
        self.seq = 0
        self.read_ts = 0.0

    def run(self):
        cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
        if not cap.isOpened():
            print(f"[scan] 无法打开 {self.url}", flush=True)
            return
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                time.sleep(0.03)
                continue
            with self.lock:
                self.frame = frame
                self.seq += 1
                self.read_ts = time.time()

    def latest(self):
        with self.lock:
            return self.frame, self.seq, self.read_ts


def main():
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    detector = cv2.aruco.ArucoDetector(dictionary, cv2.aruco.DetectorParameters())
    reader = FrameReader(CAMERA_URL)
    reader.start()

    print(f"[scan] 监听 {CAMERA_URL}，识别框 {SCAN_REGION}", flush=True)
    last_seq = -1
    while True:
        frame, seq, read_ts = reader.latest()
        if frame is None:
            _write({"blockId": None, "tags": [], "detected": [], "ts": time.time()})
            time.sleep(0.1)
            continue
        if seq == last_seq:
            time.sleep(0.01)  # 等下一帧
            continue
        last_seq = seq

        h, w = frame.shape[:2]
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        corners, ids, _ = detector.detectMarkers(gray)

        detected = []
        found = None
        found_tags = []
        umin, vmin, umax, vmax = SCAN_REGION
        if ids is not None:
            for c, tid in zip(corners, ids.flatten()):
                slot = TAG_TO_SLOT.get(int(tid))
                if not slot:
                    continue
                center = c[0].mean(axis=0)
                cu = float(center[0]) / w
                cv_ = float(center[1]) / h
                detected.append({
                    "tag": int(tid),
                    "slot": slot,
                    "blockName": SLOT_NAMES.get(slot),
                    "u": round(cu, 3),
                    "v": round(cv_, 3),
                })
                if umin <= cu <= umax and vmin <= cv_ <= vmax:
                    found = slot
                    found_tags.append(int(tid))

        _write({
            "blockId": found,
            "blockName": SLOT_NAMES.get(found) if found else None,
            "tags": sorted(set(t for d in detected for t in [d["tag"]])),
            "detected": detected,
            "region": list(SCAN_REGION),
            "frame_ts": read_ts,
            "ts": time.time(),
        })


if __name__ == "__main__":
    raise SystemExit(main())
