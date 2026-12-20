"""Blender GUI startup + 网页预览输出（单实例版）。

和 start_dual_preview.py 一样：注册接收端、连接 UDP 48275、切到 03 实时追踪。
额外做一件事：定时把当前画面写成 blender_live.jpg，供网页 UI 的 MJPEG 服务读取。

预览走 3D 视口离屏绘制（Material Preview + 世界背景），避免每帧完整 Eevee 渲染和 PNG 落盘。
这样只开一个 Blender（GUI），你在 Blender 里改的相机/灯光/画幅等参数会直接反映到网页 UI。
"""
import os
import tempfile
import time

import bpy
import gpu
import sys
from pathlib import Path

base = Path(__file__).resolve().parent
sys.path.insert(0, str(base))
import blender_pose_receiver as rx  # noqa: E402
import blender_control_http as control  # noqa: E402

try:
    import OpenImageIO as oiio
except ImportError:
    oiio = None


_RUNTIME = os.environ.get("SCENEBLOCKS_RUNTIME_DIR") or ("/tmp" if os.path.isdir("/tmp") else tempfile.gettempdir())
PREVIEW_PATH = os.path.join(_RUNTIME, "blender_live.jpg")
PREVIEW_TMP = os.path.join(_RUNTIME, "blender_live.part.jpg")
PREVIEW_FPS = 24.0
PREVIEW_LONG_SIDE = 1280
PREVIEW_JPEG_QUALITY = 90
PREVIEW_IMAGE_NAME = "_sceneblocks_preview"

_offscreen = None
_offscreen_size = (0, 0)
_preview_mode = None
_preview_frames = 0
_preview_fail_logged = False


rx.register()
scene = bpy.data.scenes[rx.LIVE_SCENE]
bpy.context.window.scene = scene
scene.frame_set(1)
rx.scale_ships_to_cube(scene)
rx.recenter_live_ships(scene)
for _prop_role in rx.PROP_ROLES:
    rx.ensure_prop_object(scene, _prop_role)
# 用「虚拟45°舞台」相机（默认是「实体摄像头镜头」，导致 UI 回显和 Blender 不一致），
# 并拉远一点让台面在画面里占合适比例。
rx.camera_mode = "stage"
rx.apply_camera_choice(scene)
# 虚拟摄像头模型默认隐藏（网页上的「显示摄像头」开关可再打开）
rx.camera_model_hidden = True
# 把虚拟摄像头模型（机身 + 视锥）做小一点；只缩网格，不动镜头相机的位置和视角
def _shrink_camera_model(factor=0.65):
    from mathutils import Matrix
    for _name in ("摄像机01", "摄像机01 视锥"):
        _o = scene.objects.get(_name)
        if _o is not None and not _o.get("model_shrunk"):
            _o.data.transform(Matrix.Scale(factor, 4))
            _o.data.update()
            _o["model_shrunk"] = 1
_shrink_camera_model()
for area in bpy.context.screen.areas:
    if area.type == "VIEW_3D":
        space = area.spaces.active
        space.region_3d.view_perspective = "CAMERA"
        space.overlay.show_overlays = False
        space.shading.type = "MATERIAL"  # Material Preview：显示世界 HDRI 背景
        space.shading.color_type = "MATERIAL"
        space.shading.background_type = "WORLD"
if bpy.ops.desktop_stage.connect() != {"FINISHED"}:
    raise RuntimeError("UDP 48275 is occupied")

# 实时预览默认 1280×720；竖排时对调。用户仍可用「画面大小」继续加减。
if scene.render.resolution_y > scene.render.resolution_x:
    scene.render.resolution_x = int(round(PREVIEW_LONG_SIDE * 9.0 / 16.0))
    scene.render.resolution_y = PREVIEW_LONG_SIDE
else:
    scene.render.resolution_x = PREVIEW_LONG_SIDE
    scene.render.resolution_y = int(round(PREVIEW_LONG_SIDE * 9.0 / 16.0))
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "JPEG"
scene.render.image_settings.quality = PREVIEW_JPEG_QUALITY
scene.render.filepath = PREVIEW_PATH
print("DUAL_PREVIEW_READY", flush=True)


def _preview_size():
    width = max(2, int(scene.render.resolution_x) * int(scene.render.resolution_percentage) // 100)
    height = max(2, int(scene.render.resolution_y) * int(scene.render.resolution_percentage) // 100)
    long_side = max(width, height)
    if long_side > 1920:
        scale = 1920.0 / long_side
        width = max(2, int(round(width * scale)))
        height = max(2, int(round(height * scale)))
    return width, height


def _view3d():
    for window in bpy.context.window_manager.windows:
        screen = window.screen
        if screen is None:
            continue
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            region = next((r for r in area.regions if r.type == "WINDOW"), None)
            space = area.spaces.active
            if region is not None and space is not None:
                return window, area, region, space
    return None


def _ensure_offscreen(width, height):
    global _offscreen, _offscreen_size
    if _offscreen is not None and _offscreen_size == (width, height):
        return _offscreen
    if _offscreen is not None:
        try:
            _offscreen.free()
        except Exception:
            pass
    _offscreen = gpu.types.GPUOffScreen(width, height)
    _offscreen_size = (width, height)
    return _offscreen


def _save_jpeg(pixel_bytes, width, height, path):
    import numpy as np
    rgba = np.frombuffer(pixel_bytes, dtype=np.uint8).reshape(height, width, 4)
    # GPU 读出来是底向上，JPEG 按顶向下写。
    rgb = np.ascontiguousarray(rgba[::-1, :, :3])
    if oiio is not None:
        spec = oiio.ImageSpec(width, height, 3, "uint8")
        spec.attribute("Compression", "jpeg")
        spec.attribute("CompressionQuality", PREVIEW_JPEG_QUALITY)
        out = oiio.ImageOutput.create(path)
        if out is None:
            raise RuntimeError("OpenImageIO 无法创建 JPEG")
        try:
            if not out.open(path, spec):
                raise RuntimeError(out.geterror() or "OpenImageIO open failed")
            if not out.write_image(rgb):
                raise RuntimeError(out.geterror() or "OpenImageIO write failed")
        finally:
            out.close()
        return

    image = bpy.data.images.get(PREVIEW_IMAGE_NAME)
    if image is None or tuple(image.size) != (width, height):
        if image is not None:
            bpy.data.images.remove(image)
        image = bpy.data.images.new(PREVIEW_IMAGE_NAME, width, height, alpha=False)
    pixels = np.empty((height, width, 4), dtype=np.float32)
    pixels[..., :3] = rgba[..., :3] * (1.0 / 255.0)
    pixels[..., 3] = 1.0
    image.pixels.foreach_set(pixels.reshape(-1))
    image.filepath_raw = path
    image.file_format = "JPEG"
    image.save()


def _publish_preview(tmp_path):
    os.replace(tmp_path, PREVIEW_PATH)


def _capture_offscreen():
    view = _view3d()
    camera = scene.camera
    if view is None or camera is None:
        raise RuntimeError("找不到 3D 视图或相机")
    window, area, region, space = view
    width, height = _preview_size()
    offscreen = _ensure_offscreen(width, height)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    view_matrix = camera.matrix_world.inverted()
    projection = camera.calc_matrix_camera(depsgraph, x=width, y=height)
    with bpy.context.temp_override(window=window, area=area, region=region, space_data=space):
        offscreen.draw_view3d(
            scene,
            bpy.context.view_layer,
            space,
            region,
            view_matrix,
            projection,
            do_color_management=True,
            draw_background=True,
        )
        with offscreen.bind():
            fb = gpu.state.active_framebuffer_get()
            pixel_data = fb.read_color(0, 0, width, height, 4, 0, "UBYTE")
    pixel_data.dimensions = width * height * 4
    _save_jpeg(pixel_data, width, height, PREVIEW_TMP)
    _publish_preview(PREVIEW_TMP)


def _capture_opengl():
    view = _view3d()
    if view is None:
        raise RuntimeError("找不到 3D 视图")
    window, area, region, _space = view
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = PREVIEW_JPEG_QUALITY
    scene.render.filepath = PREVIEW_TMP
    before = time.time()
    with bpy.context.temp_override(window=window, area=area, region=region):
        result = bpy.ops.render.opengl(write_still=True, view_context=True)
    if "FINISHED" not in result:
        raise RuntimeError("视口 OpenGL 渲染失败")
    written = PREVIEW_TMP if os.path.isfile(PREVIEW_TMP) else None
    if written is None:
        folder = Path(_RUNTIME)
        candidates = [p for p in folder.glob("blender_live.part*") if p.is_file() and p.stat().st_mtime >= before - 1]
        if not candidates:
            raise RuntimeError("视口渲染没有输出文件")
        written = str(max(candidates, key=lambda p: p.stat().st_mtime))
    _publish_preview(written)


def _capture_eevee():
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = PREVIEW_JPEG_QUALITY
    scene.render.filepath = PREVIEW_TMP
    scene.render.engine = "BLENDER_EEVEE"
    bpy.ops.render.render(write_still=True, scene=scene.name)
    written = PREVIEW_TMP if os.path.isfile(PREVIEW_TMP) else PREVIEW_TMP + ".jpg"
    if not os.path.isfile(written):
        raise RuntimeError("Eevee 预览没有输出文件")
    _publish_preview(written)


def _render_preview():
    global _preview_mode, _preview_frames, _preview_fail_logged
    recorder = getattr(rx, "recorder", None)
    if recorder is not None and recorder.active:
        return 0.05
    t0 = time.perf_counter()
    errors = []
    for mode, capture in (("offscreen", _capture_offscreen), ("opengl", _capture_opengl), ("eevee", _capture_eevee)):
        try:
            capture()
            if _preview_mode != mode:
                print("PREVIEW_MODE", mode, "%dx%d" % _preview_size(), flush=True)
                _preview_mode = mode
            _preview_fail_logged = False
            break
        except Exception as exc:  # noqa: BLE001
            errors.append("%s: %s" % (mode, exc))
    else:
        if not _preview_fail_logged:
            print("PREVIEW_FAIL", " | ".join(errors), flush=True)
            _preview_fail_logged = True
        return 0.2
    _preview_frames += 1
    elapsed = time.perf_counter() - t0
    if _preview_frames == 1 or _preview_frames % 48 == 0:
        print("PREVIEW_FRAME", _preview_frames, "mode=%s" % _preview_mode,
              "ms=%.1f" % (elapsed * 1000.0), "%dx%d" % _preview_size(), flush=True)
    return max(0.0, (1.0 / PREVIEW_FPS) - elapsed)


def _status():
    try:
        if rx.receiver.socket is None:
            try:
                result = bpy.ops.desktop_stage.connect()
                print("RX_RECONNECT", result, flush=True)
            except Exception as exc:  # noqa: BLE001
                print("RX_RECONNECT_FAIL", exc, flush=True)
        print("RX_STATUS", rx.receiver.status,
              "recent=%s" % rx.receiver.camera_recent(), flush=True)
    except Exception as exc:  # noqa: BLE001
        print("RX_STATUS error", exc, flush=True)
    return 1.0


bpy.app.timers.register(_render_preview, first_interval=0.0, persistent=True)
bpy.app.timers.register(_status, first_interval=1.0, persistent=True)
control.start()
