#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 USB 摄像头（按设备名，而非会变的 index）转成浏览器 MJPEG。

设备名用 macOS 里的「USB相机」（UVC Camera VendorID_3141 ProductID_25454），
通过 ffmpeg 的 AVFoundation 后端打开，避免 USB 插拔导致 OpenCV index 漂移。

用法：
    python serve_usb_camera.py --device "USB相机" --port 8767
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import imageio_ffmpeg


SOI = b"\xff\xd8"
EOI = b"\xff\xd9"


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
                "device": self.server.state["device"],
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


def read_ffmpeg(device, width, height, fps, quality, state, cond):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    while True:
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error",
            "-f", "avfoundation", "-framerate", str(fps),
            "-video_size", f"{width}x{height}",
            "-i", device,
            "-f", "mjpeg", "-q:v", str(quality), "pipe:1",
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        buf = bytearray()
        try:
            while True:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    break
                buf.extend(chunk)
                while True:
                    soi = buf.find(SOI)
                    if soi < 0:
                        # keep only a possible trailing partial SOI
                        if len(buf) > 2:
                            del buf[:-2]
                        break
                    if soi > 0:
                        del buf[:soi]
                    eoi = buf.find(EOI, 2)
                    if eoi < 0:
                        break
                    jpeg = bytes(buf[:eoi + 2])
                    del buf[:eoi + 2]
                    with cond:
                        state["jpeg"] = jpeg
                        state["frame_id"] += 1
                        state["ts"] = time.time()
                        state["error"] = None
                        cond.notify_all()
        except Exception as exc:  # noqa: BLE001
            with cond:
                state["error"] = f"read error: {exc}"
                cond.notify_all()
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        with cond:
            state["error"] = f"camera unavailable, retrying ({device})"
            cond.notify_all()
        time.sleep(2.0)


def main():
    p = argparse.ArgumentParser(description="Serve a named USB camera as MJPEG")
    p.add_argument("--device", default="USB相机",
                   help="AVFoundation device name (default: USB相机)")
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=720)
    p.add_argument("--fps", type=float, default=15.0)
    p.add_argument("--quality", type=int, default=5, help="ffmpeg -q:v (2-31, lower = better)")
    p.add_argument("--port", type=int, default=8767)
    p.add_argument("--host", default="127.0.0.1")
    args = p.parse_args()

    state = {"jpeg": None, "width": args.width, "height": args.height, "frame_id": 0,
             "ts": None, "error": None, "clients": 0, "device": args.device}
    cond = threading.Condition()
    threading.Thread(target=read_ffmpeg,
                     args=(args.device, args.width, args.height, args.fps, args.quality, state, cond),
                     daemon=True).start()
    server = CameraServer((args.host, args.port), Handler, state, cond, args.fps)
    print(f"[usb_camera] http://{args.host}:{args.port}/preview.mjpg "
          f"(device={args.device!r}, health /health)", flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    sys.exit(main())
