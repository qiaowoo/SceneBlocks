#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把本地 USB 摄像头（顶视）转成浏览器能读的 MJPEG 流。

用途：SceneBlocks UI 的「真实摄像头」窗口显示外接摄像头实拍。

用法：
    python serve_camera_mjpeg.py --index 1 --port 8767
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import cv2


class CameraServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, state, cond, fps):
        super().__init__(address, handler)
        self.state = state
        self.cond = cond
        self.fps = fps


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _json(self, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            with self.server.cond:
                jpeg = self.server.state["jpeg"]
                w = self.server.state["width"]
                h = self.server.state["height"]
                fid = self.server.state["frame_id"]
                age = 0.0 if self.server.state["ts"] is None else time.time() - self.server.state["ts"]
                err = self.server.state["error"]
            self._json({
                "status": "ok" if jpeg is not None else ("error" if err else "waiting"),
                "service": "usb_camera_stream",
                "width": w,
                "height": h,
                "fps_target": self.server.fps,
                "frame_id": fid,
                "frame_age_ms": round(age * 1000, 1),
                "clients": self.server.state["clients"],
                "stream_path": "/preview.mjpg",
                "error": err,
            })
            return
        if path != "/preview.mjpg":
            self._json({"error": "not found"})
            return

        self.server.state["clients"] += 1
        try:
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            last = -1
            while True:
                with self.server.cond:
                    self.server.cond.wait_for(lambda: self.server.state["frame_id"] != last, timeout=2.0)
                    jpeg = self.server.state["jpeg"]
                    fid = self.server.state["frame_id"]
                if jpeg is None or fid == last:
                    continue
                last = fid
                header = (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                          + str(len(jpeg)).encode("ascii") + b"\r\n\r\n")
                self.wfile.write(header)
                self.wfile.write(jpeg)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            self.server.state["clients"] -= 1


def capture_loop(cap, state, cond, quality, target_fps):
    interval = 1.0 / max(1.0, target_fps)
    last = time.monotonic()
    while True:
        ok, frame = cap.read()
        if not ok or frame is None:
            with cond:
                state["error"] = "camera read failed"
                cond.notify_all()
            time.sleep(0.5)
            continue
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
        if not ok:
            time.sleep(0.05)
            continue
        with cond:
            state["jpeg"] = buf.tobytes()
            state["width"] = int(frame.shape[1])
            state["height"] = int(frame.shape[0])
            state["frame_id"] += 1
            state["ts"] = time.time()
            state["error"] = None
            cond.notify_all()
        sleep = interval - (time.monotonic() - last)
        if sleep > 0:
            time.sleep(sleep)
        last = time.monotonic()


def main():
    p = argparse.ArgumentParser(description="Serve a local camera as MJPEG")
    p.add_argument("--index", type=int, default=1, help="OpenCV camera index (macOS USB 顶视默认 1)")
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--fps", type=float, default=15.0)
    p.add_argument("--quality", type=int, default=85)
    p.add_argument("--port", type=int, default=8767)
    p.add_argument("--host", default="127.0.0.1")
    args = p.parse_args()

    backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_DSHOW
    cap = cv2.VideoCapture(args.index, backend)
    if not cap.isOpened():
        print(f"[camera] 无法打开摄像头 index={args.index}", file=sys.stderr)
        return 2
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    cap.set(cv2.CAP_PROP_FPS, args.fps)

    state = {"jpeg": None, "width": 0, "height": 0, "frame_id": 0,
             "ts": None, "error": None, "clients": 0}
    cond = threading.Condition()
    threading.Thread(target=capture_loop, args=(cap, state, cond, args.quality, args.fps),
                     daemon=True).start()
    server = CameraServer((args.host, args.port), Handler, state, cond, args.fps)
    print(f"[camera] http://{args.host}:{args.port}/preview.mjpg "
          f"(index={args.index}, health /health)", flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        cap.release()


if __name__ == "__main__":
    sys.exit(main())
