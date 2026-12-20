#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地（macOS/headless）Blender 预览渲染循环 —— 适配 2026-12-19 新版项目。

用法（在 output/ 目录）：
    blender -b 桌面追踪演示_模型库三件.blend --python blender_preview_loop.py -- \
        --scene "03 实时追踪" --width 640 --height 360 --fps 15 \
        --out /tmp/blender_live.png --duration 0

和旧版区别：
  * 使用新版 blender_pose_receiver.py 的 Receiver（UDP 报文是
    {"frame", "source": "camera", "poses": {...}, "bounds": ..., "quick_reset": 0}）
  * 调用 receiver.poll() 来驱动最新的 ship / ship_b / ship_c / 聚光灯02 / 摄像机01
  * 用场景当前 camera 渲染成 PNG（Eevee），供 serve_blender_frame.py 转 MJPEG
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time

import bpy


def load_receiver_module(module_path):
    spec = importlib.util.spec_from_file_location("blender_pose_receiver_preview", module_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []
    p = argparse.ArgumentParser(description="Headless Blender preview render loop (2026-12-19 project)")
    p.add_argument("--scene", default="03 实时追踪")
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=360)
    p.add_argument("--fps", type=float, default=15.0)
    p.add_argument("--out", default=os.path.join(os.environ.get("SCENEBLOCKS_RUNTIME_DIR") or ("/tmp" if os.path.isdir("/tmp") else __import__("tempfile").gettempdir()), "blender_live.png"))
    p.add_argument("--samples", type=int, default=8,
                   help="Eevee TAA render samples (960 设置默认 64，预览用 8 提速)")
    p.add_argument("--port", type=int, default=48277,
                   help="UDP 接收端口（GUI Blender 用 48275，headless 预览用 48277）")
    p.add_argument("--duration", type=float, default=0.0,
                   help="运行秒数，0 = 一直循环直到被终止")
    return p.parse_args(argv)


def main():
    args = parse_args()
    scene = bpy.data.scenes.get(args.scene)
    if scene is None:
        print(f"[blender_preview] 找不到场景: {args.scene!r}", file=sys.stderr)
        return 2

    blend_dir = os.path.dirname(os.path.abspath(bpy.data.filepath))
    receiver_path = os.path.join(blend_dir, "blender_pose_receiver.py")
    if not os.path.isfile(receiver_path):
        print(f"[blender_preview] 找不到 blender_pose_receiver.py: {receiver_path}",
              file=sys.stderr)
        return 2
    rx = load_receiver_module(receiver_path)

    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    try:
        scene.eevee.taa_render_samples = max(4, args.samples)
    except Exception:
        pass

    # 和 start_dual_preview.py 的初始化一致：缩放到真实方块尺寸、让三个角色先站在舞台上
    try:
        rx.scale_ships_to_cube(scene)
        rx.recenter_live_ships(scene)
    except Exception as exc:  # noqa: BLE001
        print(f"[blender_preview] 初始化角色位置失败: {exc}", file=sys.stderr)

    rx.ADDRESS = ("127.0.0.1", args.port)
    try:
        rx.receiver.open(scene)
    except OSError as exc:
        print(f"[blender_preview] UDP 127.0.0.1:{args.port} 绑定失败: {exc}", file=sys.stderr)
        return 2

    out_path = os.path.abspath(args.out)
    interval = 1.0 / max(1.0, args.fps)
    t0 = time.monotonic()
    frame_count = 0
    print(f"[blender_preview] scene={scene.name} {args.width}x{args.height} "
          f"fps={args.fps:g} out={out_path}", flush=True)

    try:
        while True:
            now = time.monotonic()
            if args.duration > 0 and (now - t0) >= args.duration:
                break

            # 1) 读 UDP 并应用新版 receiver 的全部逻辑（ship / ship_b / ship_c / props / camera）
            rx.receiver.poll()

            # 2) 渲染当前画面
            bpy.ops.render.render(write_still=False, scene=scene.name)
            img = bpy.data.images["Render Result"]
            img.save_render(out_path, scene=scene)
            frame_count += 1

            sidecar = {
                "scene": scene.name,
                "frame": frame_count,
                "updated_at": time.time(),
                "width": args.width,
                "height": args.height,
                "status": rx.receiver.status,
            }
            try:
                with open(out_path + ".json", "w", encoding="utf-8") as f:
                    json.dump(sidecar, f, ensure_ascii=False)
            except OSError:
                pass

            if frame_count % max(1, int(args.fps * 5)) == 0:
                print(f"[blender_preview] frame={frame_count} "
                      f"elapsed={now - t0:.1f}s status={rx.receiver.status}", flush=True)

            sleep = interval - (time.monotonic() - now)
            if sleep > 0:
                time.sleep(sleep)
    except KeyboardInterrupt:
        print("\n[blender_preview] 用户中断。", flush=True)
    finally:
        rx.receiver.close()

    print(f"[blender_preview] 结束，共渲染 {frame_count} 帧。", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
