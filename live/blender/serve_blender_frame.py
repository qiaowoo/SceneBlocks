#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 blender_preview_loop.py 输出的 PNG 转成 MJPEG 流。

用法（需要 Pillow）：
    python serve_blender_frame.py --file /tmp/blender_live.png --port 8765

页面里把预览源地址设为：
    http://127.0.0.1:8765
"""

from __future__ import annotations

import argparse
import io
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from PIL import Image


class FrameServer(ThreadingHTTPServer):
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

    def _send_json(self, obj):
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
                seq = self.server.state["seq"]
                jpeg = self.server.state["jpeg"]
                width = self.server.state["width"]
                height = self.server.state["height"]
                updated = self.server.state["updated"]
            age = 0.0 if updated is None else time.time() - updated
            self._send_json({
                "status": "ok" if jpeg is not None else "waiting",
                "service": "blender_render_stream",
                "window_title": "Blender 03 实时追踪 (local)",
                "width": width,
                "height": height,
                "source_width": width,
                "source_height": height,
                "fps_target": self.server.fps,
                "frames": seq,
                "last_frame_age_s": round(age, 3),
                "clients": self.server.state["clients"],
                "stream_path": "/preview.mjpg",
                "error": None,
            })
            return

        if path != "/preview.mjpg":
            self._send_json({"error": "not found"})
            return

        self.server.state["clients"] += 1
        try:
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            last_seq = -1
            while True:
                with self.server.cond:
                    self.server.cond.wait_for(
                        lambda: self.server.state["seq"] != last_seq, timeout=2.0)
                    seq = self.server.state["seq"]
                    jpeg = self.server.state["jpeg"]
                if jpeg is None or seq == last_seq:
                    continue
                last_seq = seq
                header = (b"--frame\r\nContent-Type: image/jpeg\r\n"
                          b"Content-Length: " + str(len(jpeg)).encode("ascii") + b"\r\n\r\n")
                self.wfile.write(header)
                self.wfile.write(jpeg)
                self.wfile.write(b"\r\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        finally:
            self.server.state["clients"] -= 1


def _candidate_paths(path):
    paths = [path]
    root, ext = os.path.splitext(path)
    for alt_ext in (".jpg", ".jpeg", ".png"):
        alt = root + alt_ext
        if alt not in paths:
            paths.append(alt)
    if ext.lower() not in {".jpg", ".jpeg", ".png"}:
        paths.append(path + ".jpg")
    return paths


def _newest_frame(path):
    newest = None
    newest_key = None
    for candidate in _candidate_paths(path):
        try:
            st = os.stat(candidate)
        except OSError:
            continue
        key = (st.st_mtime_ns, st.st_size, candidate)
        if newest_key is None or key > newest_key:
            newest = candidate
            newest_key = key
    return newest, newest_key


def watch_loop(path, state, cond, quality):
    last = None
    while True:
        try:
            frame_path, key = _newest_frame(path)
            if frame_path and key != last:
                with open(frame_path, "rb") as handle:
                    raw = handle.read()
                if len(raw) < 32:
                    time.sleep(0.01)
                    continue
                img = Image.open(io.BytesIO(raw))
                width, height = img.size
                if img.format == "JPEG":
                    jpeg = raw
                else:
                    buf = io.BytesIO()
                    img.convert("RGB").save(buf, "JPEG", quality=quality)
                    jpeg = buf.getvalue()
                with cond:
                    state["jpeg"] = jpeg
                    state["seq"] += 1
                    state["width"] = width
                    state["height"] = height
                    state["updated"] = time.time()
                    cond.notify_all()
                last = key
        except Exception:
            pass
        time.sleep(0.01)


def main():
    p = argparse.ArgumentParser(description="Serve a rendered PNG as MJPEG")
    p.add_argument("--file", default=os.path.join(os.environ.get("SCENEBLOCKS_RUNTIME_DIR") or ("/tmp" if os.path.isdir("/tmp") else __import__("tempfile").gettempdir()), "blender_live.jpg"))
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--fps", type=float, default=24.0)
    p.add_argument("--quality", type=int, default=90)
    args = p.parse_args()

    state = {"jpeg": None, "seq": 0, "width": 0, "height": 0,
             "updated": None, "clients": 0}
    cond = threading.Condition()
    threading.Thread(target=watch_loop, args=(args.file, state, cond, args.quality),
                     daemon=True).start()
    server = FrameServer((args.host, args.port), Handler, state, cond, args.fps)
    print(f"[blender_stream] http://{args.host}:{args.port}/preview.mjpg "
          f"(health /health, source {args.file})", flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
