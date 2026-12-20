"""Blender text script for the tabletop tracking prototype."""

import json
import math
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import tempfile
import time

import bpy
from mathutils import Matrix, Quaternion, Vector


ADDRESS = ("127.0.0.1", 48275)
SESSION = "tabletop_pose_receiver"
LIVE_SCENE = "03 实时追踪"
FRAME_MARGIN = .08
LIVE_CAMERA_DISTANCE = .30
MIN_SHIP_DISTANCE = .15
MAX_SHIP_DISTANCE = .60
DEPTH_LIFT_GAIN = .5  # cube lift (m) -> virtual camera depth change (m); positive lift = closer
SHIP_TARGET_LENGTH = .06  # 60 mm physical cube edge: keep ships about the same size as a cube
TABLE_CAMERA_NAME = "虚拟45°俯视摄像机"
TABLE_OBJECT_NAME = "操作台面"
TABLE_GRID_NAME = "操作台网格"
TABLE_CAMERA_LENS = 24.0
TABLE_CAMERA_MARGIN = .45
TABLE_CAMERA_MARGIN_GRASS = .55  # 草地（forest）环境：顶视相机再拉高一点
TABLE_SHIP_BASE_Z = .018
TABLE_SPEED_GAIN = 1.0  # virtual object movement speed = real cube movement speed (1:1)
TABLE_SHIP_RADIUS = .034  # half extent kept inside the boundary (60 mm ship + margin)
BOUNDS_OBJECT_NAME = "识别界限"
# Props recognised by the built-in camera and mirrored on the virtual tabletop.
# Each is built from its 22-piece STL (mm, optical/lamp axis = local +Z, rear at z=0); the beam
# cone + real device (SPOT light / CAMERA) are parented to the model at the lamp mouth / lens.
PROP_SPECS = {
    "spot_02": {  # 灯光「聚光灯02」: 03_Spot.stl 60 x 60 x 70 mm
        "name": "聚光灯02",
        "stl": "03_Spot.stl",
        "beam_name": "聚光灯02 光束",
        "device_name": "聚光灯02 灯光",
        "device_type": "SPOT",
        "device_color": (1.0, .78, .42),
        "device_energy": 6.0,
        "mouth": (0.0, 0.0, .070),
        "beam_radius": (.014, .040),
        "beam_length": .11,
        "radius": .036,
        "body_material": "聚光灯02材质",
        "body_color": (1.0, .58, .06, 1.0),
        "beam_material": "聚光灯02光束材质",
        "beam_color": (1.0, .80, .25, 1.0),
        "object_color": (1.0, .72, .25, 1.0),
    },
    "cam_01": {  # 摄像机 01: 02_Camera.stl 70 x 60 x 80 mm, lens centre (-3, 0, 80) mm
        "name": "摄像机01",
        "stl": "02_Camera.stl",
        "beam_name": "摄像机01 视锥",
        "device_name": "摄像机01 镜头",
        "device_type": "CAMERA",
        "device_lens": 28.0,
        "mouth": (-.003, 0.0, .080),
        "beam_radius": (.008, .050),
        "beam_length": .14,
        "radius": .048,
        "body_material": "摄像机01材质",
        "body_color": (.04, .26, .86, 1.0),
        "beam_material": "摄像机01视锥材质",
        "beam_color": (.35, .65, 1.0, 1.0),
        "object_color": (.25, .55, .95, 1.0),
    },
}
PROP_ROLES = tuple(PROP_SPECS)
PROP_STL_DIR = Path(__file__).resolve().parent / "方块拍片_22件模型" / "STL"

# Active Blender camera, cycled by the 切换摄像头 button in the 桌面追踪 panel:
#   "prop"  = 实体摄像头（摄像机01 的镜头相机，识别到 摄像机01 时跟随它的位置/朝向）
#   "stage" = 虚拟45°俯视舞台摄像机
#   "film"  = 原工程的虚拟摄影机
camera_mode = "prop"
CAMERA_MODE_LABELS = {"prop": "实体摄像头(摄像机01)", "stage": "虚拟45°舞台", "film": "虚拟摄影机"}
# Camera stabilisation (防抖): exponential smoothing of the camera prop's position / rotation.
# Strength 0..100 % (0 = off) scales the smoothing time constants up to the maxima below.
camera_stab_strength = 50
STAB_STRENGTH_STEP = 10
STAB_POSITION_TAU = .24
STAB_ROTATION_TAU = .32
camera_stab = {"pos": None, "quat": None, "time": 0.0}
# 画面大小 = output picture size (render resolution, 16:9 presets by long side; focal length is NOT changed)
# and frame orientation (横排/竖排).
CAMERA_SIZE_PRESETS = (480, 640, 960, 1280, 1600, 1920)
CAMERA_FOCAL_MIN = 14.0   # 焦距调节范围 (mm): 调小=广角, 调大=长焦特写
CAMERA_FOCAL_MAX = 85.0
CAMERA_FOCAL_STEP = 3.0
camera_lens_mm = 28.0     # 摄像机01 镜头 focal length (焦距调节)
camera_portrait = False   # False = 横排 960x540, True = 竖排 540x960
# 实体摄像头镜头自动取景：当镜头指向操作台时，沿光轴后拉（dolly，不改焦距）到刚好拍全整个工作台，
# 让整张台子完整入画并尽量放大；关掉则镜头回到实体镜头口原位。
prop_camera_autofit = True
PROP_CAMERA_FIT_MARGIN = .05     # 画面边缘留白比例
PROP_CAMERA_FIT_MAX_PULL = 3.0   # 最大后拉距离 (m)
# Spotlight controls (灯光固定 / 隐藏 / 亮度).
light_locked = False
light_hidden = False
LIGHT_ENERGY_MIN = .3
LIGHT_ENERGY_MAX = 60.0
LIGHT_ENERGY_FACTOR = 1.25
spot_light_energy = 6.0   # 聚光灯02 灯光亮度 (W)
# 网页 UI 远程控制（blender_control_http.py 直接改这些全局量，receiver 在下一次 poll 时应用）
white_model_yaw = 0.0            # 整个白模绕竖直轴（Z）的整体旋转，弧度
camera_model_hidden = False      # 隐藏「摄像机01」模型+视锥，但镜头相机仍然可用
light_model_hidden = False       # 隐藏「聚光灯02」模型+光束，但灯光仍然发光
# Recording of the current lens picture (开始录制 / 结束录制 buttons in the 桌面追踪 sidebar panel).
RECORD_DIR = Path(__file__).resolve().parent / "recordings"
RECORD_ENCODE_SCRIPT = Path(__file__).resolve().parent / "recording_encode.py"
RECORD_FPS = 15.0
RECORD_ENCODER_PY = str(Path(__file__).resolve().parent.parent / ".venv" / "Scripts" / "python.exe")
OPENCV_PACKAGE = "opencv-python==5.1.0.95"
CAMERA_GRACE = .65
RECENTER_COMMAND = b"stage.recenter"


def apply_pose(obj, pose):
    if obj is None or pose is None:
        return
    location = tuple(pose["position"])
    rotation = tuple(tuple(row) for row in pose["rotation"])
    if len(location) != 3 or len(rotation) != 3 or any(len(row) != 3 for row in rotation):
        return
    if not all(math.isfinite(value) for value in (*location, *sum(rotation, ()))):
        return
    obj.location = location
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = Matrix(rotation).to_quaternion()


def fit_ship_in_frame(scene, ship):
    """Keep the entire visible ship inside the live camera's safe area."""
    camera = scene.camera
    if ship is None or camera is None or camera.data.type != "PERSP":
        return
    scene.view_layers[0].update()
    camera_world = camera.matrix_world.normalized()
    inverse_camera = camera_world.inverted()
    depth_shift = 0.0  # keep the depth chosen by screen_position (the third/vertical coordinate)
    points = []
    for part in (ship, *ship.children_recursive):
        if part.type == "MESH" and not part.hide_viewport and not part.hide_render:
            transform = inverse_camera @ part.matrix_world
            points.extend(transform @ Vector(corner) - Vector((0, 0, depth_shift))
                          for corner in part.bound_box)
    if not points:
        return

    screen = camera.data.view_frame(scene=scene)
    left, right = (bound(point.x / -point.z for point in screen) for bound in (min, max))
    bottom, top = (bound(point.y / -point.z for point in screen) for bound in (min, max))
    x_margin, y_margin = FRAME_MARGIN * (right - left), FRAME_MARGIN * (top - bottom)
    left, right, bottom, top = left + x_margin, right - x_margin, bottom + y_margin, top - y_margin

    # Find a translation that puts every projected bounding-box corner in view.
    low_x = max(left * -point.z - point.x for point in points)
    high_x = min(right * -point.z - point.x for point in points)
    low_y = max(bottom * -point.z - point.y for point in points)
    high_y = min(top * -point.z - point.y for point in points)
    back = max(0., camera.data.clip_start * 1.1 + max(point.z for point in points),
               (low_x - high_x) / (right - left), (low_y - high_y) / (top - bottom))
    dx = min(max(0., low_x + left * back), high_x + right * back)
    dy = min(max(0., low_y + bottom * back), high_y + top * back)
    depth_shift += back
    if abs(dx) + abs(dy) + abs(depth_shift) > 1e-8:
        transform = ship.matrix_world.copy()
        transform.translation += camera_world.to_3x3() @ Vector((dx, dy, -depth_shift))
        ship.matrix_world = transform


def tracked_ships(scene):
    """Cube-driven objects on the stage: ship / ship_b / ship_c (whatever roots the scene defines)."""
    items = []
    for role, key in (("ship", "ship_object"), ("ship_b", "ship_b_object"), ("ship_c", "ship_c_object")):
        name = scene.get(key)
        obj = scene.objects.get(name) if name else None
        if obj is not None:
            items.append((role, obj))
    if not items:
        return ()
    if len(items) == 1:
        return (("ship", items[0][1], .5),)
    slots = (.25, .5, .75) if len(items) == 3 else (.34, .66)
    return tuple((role, obj, slot) for (role, obj), slot in zip(items, slots))


def screen_position(scene, slot, offset):
    camera = scene.camera
    if camera is None or camera.data.type != "PERSP":
        return None
    frame = camera.data.view_frame(scene=scene)
    points = [point * (LIVE_CAMERA_DISTANCE / -point.z) for point in frame]
    left, right = min(point.x for point in points), max(point.x for point in points)
    bottom, top = min(point.y for point in points), max(point.y for point in points)
    dx, dy, dz = offset
    # dy is the third (vertical/height) coordinate from the top camera: use it as virtual depth.
    distance = min(max(LIVE_CAMERA_DISTANCE + dy, MIN_SHIP_DISTANCE), MAX_SHIP_DISTANCE)
    return camera.matrix_world.normalized() @ Vector(
        (left + (right - left) * slot + dx, (top + bottom) / 2 + dz, -distance)
    )


def recenter_live_ships(scene):
    scene.view_layers[0].update()
    for _, ship, slot in tracked_ships(scene):
        location = screen_position(scene, slot, (0., 0., 0.))
        if ship is not None and location is not None:
            ship.location = location
            fit_ship_in_frame(scene, ship)


def _bounds_values(bounds):
    if not isinstance(bounds, dict):
        return None
    xs, zs = bounds.get("x"), bounds.get("z")
    if not (isinstance(xs, (list, tuple)) and len(xs) == 2 and isinstance(zs, (list, tuple)) and len(zs) == 2):
        return None
    try:
        x0, x1 = sorted(float(v) for v in xs)
        z0, z1 = sorted(float(v) for v in zs)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x0, x1, z0, z1)):
        return None
    return x0, x1, z0, z1


def _ship_world_length(meshes):
    """Longest world-space axis extent of the given mesh parts (via local bound_box * world scale)."""
    length = 0.0
    for part in meshes:
        box = part.bound_box
        if not box:
            continue
        scale = part.matrix_world.to_scale()
        for axis in range(3):
            extent = max(corner[axis] for corner in box) - min(corner[axis] for corner in box)
            length = max(length, extent * abs(scale[axis]))
    return length


def scale_ships_to_cube(scene, target=SHIP_TARGET_LENGTH):
    """Scale each tracked ship so its longest mesh dimension matches the physical cube edge."""
    scene.view_layers[0].update()
    for _, ship, _slot in tracked_ships(scene):
        if ship is None:
            continue
        meshes = [part for part in (ship, *ship.children_recursive)
                  if part.type == "MESH" and not part.hide_viewport and not part.hide_render]
        if not meshes:
            continue
        length = _ship_world_length(meshes)
        if length <= 1e-9:
            continue
        # 每个方块可以有自己的目标尺寸（扫描时选的小/中/大），默认用全局 target
        try:
            ship_target = float(ship.get("target_length", target)) or target
        except (TypeError, ValueError):
            ship_target = target
        factor = ship_target / length
        ship.scale = tuple(v * factor for v in ship.scale)
    scene.view_layers[0].update()


TABLE_ROTATION = Matrix(((1., 0., 0.), (0., 0., 1.), (0., -1., 0.)))


def table_position(scene, bounds, box_uv, lift=0.0, base_z=TABLE_SHIP_BASE_Z, radius_limit=TABLE_SHIP_RADIUS,
                   clamp_inside=True, max_z=.5):
    """Operation-box (s,t) in 0..1 (top-left origin) -> world position on the virtual tabletop.
    clamp_inside=False lets the object leave the operation box (used for the camera prop so that a
    运镜 / dolly-back move outside the table boundary keeps going instead of stopping at the frame)."""
    values = _bounds_values(bounds)
    if values is None or not (isinstance(box_uv, (list, tuple)) and len(box_uv) >= 2):
        return None
    try:
        s_min, s_max = (-0.5, 1.5) if clamp_inside else (-2.0, 3.0)
        s = min(max(float(box_uv[0]), s_min), s_max)
        t = min(max(float(box_uv[1]), s_min), s_max)
        lift_value = float(lift or 0.0)
    except (TypeError, ValueError):
        return None
    x0, x1, z0, z1 = values
    s = 0.5 + (s - 0.5) * TABLE_SPEED_GAIN
    t = 0.5 + (t - 0.5) * TABLE_SPEED_GAIN
    px = x0 + s * (x1 - x0)
    py = z1 - t * (z1 - z0)
    if clamp_inside:
        # Keep the whole object inside the fixed boundary (1.5x speed applies only inside it).
        radius = min(radius_limit, (x1 - x0) / 2.0, (z1 - z0) / 2.0)
        px = min(max(px, x0 + radius), x1 - radius)
        py = min(max(py, z0 + radius), z1 - radius)
    if white_model_yaw:
        cx = (x0 + x1) * 0.5
        cy = (z0 + z1) * 0.5
        dx, dy = px - cx, py - cy
        c, s = math.cos(white_model_yaw), math.sin(white_model_yaw)
        px = cx + dx * c - dy * s
        py = cy + dx * s + dy * c
    pz = min(max(float(base_z) + lift_value * TABLE_SPEED_GAIN, .0005), max_z)
    return Vector((px, py, pz))


def table_rotation(rotation):
    """Top-camera rotation (camera-derived axes) -> flat-on-table yaw (ship parallel to the table)."""
    try:
        measured = TABLE_ROTATION @ Matrix(rotation)
    except (TypeError, ValueError):
        return rotation
    nose = measured @ Vector((0.0, 1.0, 0.0))
    if Vector((nose.x, nose.y)).length < 1e-4:
        return rotation
    yaw = math.atan2(-nose.x, nose.y) + white_model_yaw
    return Matrix.Rotation(yaw, 3, "Z")


def _stage_material(name, color):
    material = bpy.data.materials.get(name)
    if material is None:
        material = bpy.data.materials.new(name)
    material.diffuse_color = color
    return material


def _stage_mesh(scene, name, vertices, faces, material):
    mesh = bpy.data.meshes.get(name)
    if mesh is None:
        mesh = bpy.data.meshes.new(name)
    mesh.clear_geometry()
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    if material is not None and not mesh.materials:
        mesh.materials.append(material)
    obj = bpy.data.objects.get(name)
    if obj is None:
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
    else:
        obj.data = mesh
    obj.parent = None
    obj.location = (0.0, 0.0, 0.0)
    obj.rotation_euler = (0.0, 0.0, 0.0)
    obj.scale = (1.0, 1.0, 1.0)
    return obj


def _stl_vertices(path):
    """Binary STL -> ([(x, y, z), ...] in file units, [(i, j, k), ...])."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return [], []
    if len(data) < 84:
        return [], []
    count = struct.unpack_from("<I", data, 80)[0]
    vertices, faces = [], []
    offset = 84
    for _ in range(count):
        if offset + 50 > len(data):
            break
        values = struct.unpack_from("<9f", data, offset + 12)
        base = len(vertices)
        vertices.extend((values[0:3], values[3:6], values[6:9]))
        faces.append((base, base + 1, base + 2))
        offset += 50
    return vertices, faces


def _prop_beam_geometry(mouth, r0, r1, length):
    """Cone from the lamp mouth / lens along the prop's forward axis (local +Z), in metres."""
    segments = 24
    x0, y0, z0 = mouth
    z1 = z0 + length
    vertices, faces = [], []
    for radius, z in ((r0, z0), (r1, z1)):
        for i in range(segments):
            angle = 2.0 * math.pi * i / segments
            vertices.append((x0 + radius * math.cos(angle), y0 + radius * math.sin(angle), z))
    for i in range(segments):
        a, b = i, (i + 1) % segments
        faces.append((a, b, b + segments, a + segments))
    return vertices, faces


def prop_parts(scene, role):
    spec = PROP_SPECS[role]
    parts = []
    for name in (spec["name"], spec["beam_name"], spec["device_name"]):
        obj = scene.objects.get(name)
        if obj is not None:
            parts.append(obj)
    return parts


def set_prop_visible(scene, role, visible):
    for part in prop_parts(scene, role):
        part.hide_viewport = not visible
        part.hide_render = not visible


def set_prop_model_visible(scene, role, visible):
    """只隐藏/显示道具的「模型 + 视锥/光束」，不动里面的真实镜头相机或灯光设备。"""
    spec = PROP_SPECS[role]
    for name in (spec["name"], spec["beam_name"]):
        obj = scene.objects.get(name)
        if obj is not None:
            obj.hide_viewport = not visible
            obj.hide_render = not visible


def ensure_prop_object(scene, role):
    """Create (once) a virtual prop: STL mesh + beam/frustum cone + real SPOT light or CAMERA."""
    spec = PROP_SPECS[role]
    name = spec["name"]
    existing = scene.objects.get(name)
    if existing is not None:
        return existing
    raw_vertices, faces = _stl_vertices(PROP_STL_DIR / spec["stl"])
    vertices = [(x * .001, y * .001, z * .001) for x, y, z in raw_vertices]
    if not faces:  # fallback: 60 x 60 x 70 mm box (rear at local z=0, forward axis +Z)
        vertices = [(-.03, -.03, 0.), (.03, -.03, 0.), (.03, .03, 0.), (-.03, .03, 0.),
                    (-.03, -.03, .07), (.03, -.03, .07), (.03, .03, .07), (-.03, .03, .07)]
        faces = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    mesh.materials.append(_stage_material(spec["body_material"], spec["body_color"]))
    model = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(model)
    model.rotation_mode = "QUATERNION"
    model.color = spec["object_color"]
    model["stage_prop"] = role

    beam_vertices, beam_faces = _prop_beam_geometry(
        spec["mouth"], spec["beam_radius"][0], spec["beam_radius"][1], spec["beam_length"])
    beam_mesh = bpy.data.meshes.new(spec["beam_name"])
    beam_mesh.from_pydata(beam_vertices, [], beam_faces)
    beam_mesh.update()
    beam_mesh.materials.append(_stage_material(spec["beam_material"], spec["beam_color"]))
    beam = bpy.data.objects.new(spec["beam_name"], beam_mesh)
    scene.collection.objects.link(beam)
    beam.parent = model
    beam.color = spec["beam_color"]
    beam["stage_prop"] = role

    if spec["device_type"] == "SPOT":
        device_data = bpy.data.lights.new(spec["device_name"], "SPOT")
        device_data.energy = spot_light_energy
        device_data.color = spec.get("device_color", (1.0, .78, .42))
        device_data.spot_size = math.radians(55.0)
        device_data.spot_blend = .35
        device_data.shadow_soft_size = .01
    else:
        device_data = bpy.data.cameras.new(spec["device_name"])
        device_data.lens = camera_lens_mm
        device_data.sensor_width = 36.0
        device_data.clip_start = .01
        device_data.clip_end = 10.0
    device = bpy.data.objects.new(spec["device_name"], device_data)
    scene.collection.objects.link(device)
    device.parent = model
    mouth = spec["mouth"]
    device.location = (mouth[0], mouth[1], mouth[2] + .002)
    device.rotation_mode = "XYZ"
    # Lights shine and cameras look along local -Z; half-turn about Y maps -Z -> prop +Z (lens axis)
    # while keeping local +Y (up) aligned with the prop's top / arrow face.
    device.rotation_euler = (0.0, math.pi, 0.0)
    device["stage_prop"] = role

    set_prop_visible(scene, role, False)
    return model


def _table_camera(scene, x0, x1, z0, z1):
    """Virtual top-down overhead camera: directly above the table, looking straight down."""
    cam = bpy.data.objects.get(TABLE_CAMERA_NAME)
    if cam is None or cam.type != "CAMERA":
        cam = bpy.data.objects.new(TABLE_CAMERA_NAME, bpy.data.cameras.new(TABLE_CAMERA_NAME))
        scene.collection.objects.link(cam)
    data = cam.data
    data.type = "PERSP"
    data.lens = TABLE_CAMERA_LENS
    data.sensor_width = 36.0
    data.sensor_fit = "AUTO"
    data.clip_start = .001
    data.clip_end = 10.0
    data.shift_x = 0.0
    data.shift_y = 0.0
    center = Vector(((x0 + x1) / 2.0, (z0 + z1) / 2.0, 0.0))
    direction = Vector((0.0, 0.0, 1.0))  # 顶视：正上方垂直往下
    render = scene.render
    aspect = (render.resolution_x * render.pixel_aspect_x) / max(1e-6, render.resolution_y * render.pixel_aspect_y)
    margin = TABLE_CAMERA_MARGIN
    try:
        if scene.get("current_env") == "forest":
            margin = TABLE_CAMERA_MARGIN_GRASS
    except Exception:  # noqa: BLE001
        pass
    limit_x = (18.0 / data.lens) * (1.0 - margin)
    limit_y = limit_x / aspect
    corners = [Vector((x, y, z)) for x in (x0, x1) for y in (z0, z1) for z in (0.0, .12)]
    distance = .15
    for _ in range(120):
        cam.location = center + direction * distance
        cam.rotation_mode = "QUATERNION"
        cam.rotation_quaternion = (center - cam.location).normalized().to_track_quat("-Z", "Y")
        scene.view_layers[0].update()
        inverse = cam.matrix_world.inverted()
        fits = True
        for corner in corners:
            local = inverse @ corner
            depth = -local.z
            if depth <= .01 or abs(local.x) > depth * limit_x or abs(local.y) > depth * limit_y:
                fits = False
                break
        if fits:
            break
        distance += .01
    # 地球仪 → 绕场景中心转「观察角度」（轨道）：yaw 方位角、pitch 俯仰角
    try:
        _orb_yaw = float(scene.get("stage_orbit_yaw", 0.0) or 0.0)
        _orb_pitch = float(scene.get("stage_orbit_pitch", 0.0) or 0.0)
    except Exception:  # noqa: BLE001
        _orb_yaw = _orb_pitch = 0.0
    if abs(_orb_yaw) > 1e-4 or abs(_orb_pitch) > 1e-4:
        from mathutils import Quaternion
        _phi = math.radians(_orb_yaw)
        _theta = math.radians(min(55.0, abs(_orb_pitch)))
        _dir = Vector((math.sin(_theta) * math.sin(_phi), -math.sin(_theta) * math.cos(_phi), math.cos(_theta)))
        cam.location = center + _dir * distance
        cam.rotation_quaternion = (center - cam.location).normalized().to_track_quat("-Z", "Y")
        if _theta < 1e-5:
            cam.rotation_quaternion = Quaternion((0.0, 0.0, 1.0), _phi) @ cam.rotation_quaternion
        scene.view_layers[0].update()
    return cam


def apply_table_stage(scene, bounds):
    """Virtual tabletop stage: table plane, 0..1 coordinate grid, boundary frame, 45-degree camera."""
    values = _bounds_values(bounds)
    if values is None:
        return
    x0, x1, z0, z1 = values
    _stage_mesh(scene, TABLE_OBJECT_NAME,
                [(x0, z0, -.0005), (x1, z0, -.0005), (x1, z1, -.0005), (x0, z1, -.0005)],
                [(0, 1, 2, 3)], _stage_material("操作台面材质", (.10, .12, .17, 1.0)))

    def bar(vertices, faces, xa, xb, ya, yb, height):
        base = len(vertices)
        vertices.extend(((xa, ya, height), (xb, ya, height), (xb, yb, height), (xa, yb, height)))
        faces.append((base, base + 1, base + 2, base + 3))

    grid_vertices, grid_faces = [], []
    thickness = .0016
    for k in (1, 2, 3):
        fraction = k / 4.0
        gx = x0 + fraction * (x1 - x0)
        gy = z0 + fraction * (z1 - z0)
        bar(grid_vertices, grid_faces, gx - thickness / 2, gx + thickness / 2, z0, z1, .0004)
        bar(grid_vertices, grid_faces, x0, x1, gy - thickness / 2, gy + thickness / 2, .0004)
    _stage_mesh(scene, TABLE_GRID_NAME, grid_vertices, grid_faces,
                _stage_material("操作台网格材质", (.22, .30, .42, 1.0)))

    frame_vertices, frame_faces = [], []
    thickness = .004
    bar(frame_vertices, frame_faces, x0 - thickness / 2, x1 + thickness / 2,
        z0 - thickness / 2, z0 + thickness / 2, .0018)
    bar(frame_vertices, frame_faces, x0 - thickness / 2, x1 + thickness / 2,
        z1 - thickness / 2, z1 + thickness / 2, .0018)
    bar(frame_vertices, frame_faces, x0 - thickness / 2, x0 + thickness / 2,
        z0 - thickness / 2, z1 + thickness / 2, .0018)
    bar(frame_vertices, frame_faces, x1 - thickness / 2, x1 + thickness / 2,
        z0 - thickness / 2, z1 + thickness / 2, .0018)
    frame = _stage_mesh(scene, BOUNDS_OBJECT_NAME, frame_vertices, frame_faces,
                        _stage_material("识别界限材质", (1.0, .72, .12, 1.0)))
    frame["stage_bounds"] = True

    scene.camera = _table_camera(scene, x0, x1, z0, z1)
    for _, ship, _slot in tracked_ships(scene):
        if ship is None:
            continue
        ship.location = ((x0 + x1) / 2.0, (z0 + z1) / 2.0, TABLE_SHIP_BASE_Z)
        ship.rotation_mode = "QUATERNION"
        ship.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
    for role in PROP_ROLES:
        prop = ensure_prop_object(scene, role)
        if prop is not None:
            prop.location = ((x0 + x1) / 2.0, (z0 + z1) / 2.0, 0.0)
            prop.rotation_mode = "QUATERNION"
            prop.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
            prop["stage_placed"] = False
            set_prop_visible(scene, role, False)
    camera_stab["pos"] = camera_stab["quat"] = None
    scene.view_layers[0].update()


class Receiver:
    def __init__(self):
        self.socket = None
        self.scene_id = None
        self.last_update = 0
        self.last_camera_update = float("-inf")
        self.quick_session = None
        self.reset_deadline = 0.
        self.bounds = None
        self.bounds_key = None
        self.status = "接收已停止"

    def open(self, scene):
        with_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            with_socket.bind(ADDRESS)
            with_socket.setblocking(False)
        except OSError:
            with_socket.close()
            raise
        self.socket = with_socket
        self.scene_id = scene.as_pointer()
        self.last_update = time.monotonic()
        self.last_camera_update = float("-inf")
        self.status = "等待发送端"

    def close(self):
        if self.socket is not None:
            self.socket.close()
            self.socket = None
        self.status = "接收已停止"
        self.last_camera_update = float("-inf")
        self.quick_session = None
        self.reset_deadline = 0.

    def camera_recent(self):
        return time.monotonic() - self.last_camera_update < CAMERA_GRACE

    def request_recenter(self, scene):
        recenter_live_ships(scene)
        if self.socket is not None and self.quick_session is not None and self.camera_recent():
            peer, _ = self.quick_session
            self.socket.sendto(RECENTER_COMMAND, peer)
            self.reset_deadline = time.monotonic() + .65

    def poll(self):
        scene = bpy.data.scenes.get(LIVE_SCENE)
        if self.socket is None or scene is None or scene.as_pointer() != self.scene_id:
            self.close()
            camera_launcher.stop()
            return None
        packet = None
        camera_packet = None
        camera_peer = None
        for _ in range(64):
            try:
                data, peer = self.socket.recvfrom(4096)
            except BlockingIOError:
                break
            except OSError:
                self.close()
                camera_launcher.stop()
                return None
            try:
                sample = json.loads(data)
            except (ValueError, UnicodeError):
                continue
            if not isinstance(sample, dict):
                continue
            if sample.get("source") == "camera":
                camera_packet = sample
                camera_peer = peer
            else:
                packet = sample
        if camera_packet is not None:
            self.last_camera_update = time.monotonic()
        if self.camera_recent():
            packet = camera_packet
        previous = self.status
        if packet is not None:
            try:
                poses = packet["poses"]
                bounds = packet.get("bounds")
                if bounds is not None:
                    key = json.dumps(bounds, sort_keys=True)
                    if key != self.bounds_key:
                        self.bounds_key = key
                        self.bounds = bounds
                        apply_table_stage(scene, bounds)
                physical_camera = packet["source"] == "camera"
                quick_reset = packet.get("quick_reset")
                quick_mode = physical_camera and isinstance(quick_reset, int)
                if quick_mode:
                    session = (camera_peer, quick_reset)
                    if session != self.quick_session:
                        self.quick_session = session
                        self.reset_deadline = 0.
                        recenter_live_ships(scene)
                elif physical_camera:
                    self.quick_session = None
                    self.reset_deadline = 0.
                apply_pose(scene.objects.get(scene["camera_object"]), poses["camera"])
                if not quick_mode or time.monotonic() >= self.reset_deadline:
                    for role, ship, slot in tracked_ships(scene):
                        pose = poses.get(role)
                        if pose is None or ship is None:
                            continue
                        table_abs = False
                        if quick_mode and "box_uv" in pose and self.bounds is not None:
                            location = table_position(scene, self.bounds, pose["box_uv"],
                                                      pose.get("box_lift", 0.0))
                            if location is not None:
                                if pose.get("box_rot") is not None:
                                    rotation = Matrix(pose["box_rot"])
                                elif pose.get("box_yaw") is not None:
                                    rotation = Matrix.Rotation(float(pose["box_yaw"]), 3, "Z")
                                else:
                                    rotation = table_rotation(pose.get("rotation"))
                                pose = {**pose, "position": location,
                                        "rotation": [list(row) for row in rotation]}
                                table_abs = True
                        elif quick_mode and "screen_offset" in pose:
                            location = screen_position(scene, slot, pose["screen_offset"])
                            if location is not None:
                                pose = {**pose, "position": location}
                        apply_pose(ship, pose)
                        if physical_camera and not table_abs:
                            fit_ship_in_frame(scene, ship)
                    if quick_mode:
                        # Props (聚光灯02, 摄像机01): shown only after the first recognised pose, then
                        # they follow the prop's (s,t) / lift / orientation. The light can be locked /
                        # hidden, the camera prop is stabilised (防抖) before it drives the lens.
                        now_mono = time.monotonic()
                        for role in PROP_ROLES:
                            prop = ensure_prop_object(scene, role)
                            if role == "spot_02":
                                if light_hidden:
                                    if not prop.hide_viewport:
                                        set_prop_visible(scene, role, False)
                                    continue
                                if light_locked:
                                    if prop.get("stage_placed") and prop.hide_viewport:
                                        set_prop_visible(scene, role, True)
                                    continue
                            prop_pose = poses.get(role)
                            location = None
                            if prop_pose is not None and "box_uv" in prop_pose and self.bounds is not None:
                                if role == "cam_01":
                                    # camera prop may leave the operation box (dolly / 运镜 back beyond the frame)
                                    location = table_position(scene, self.bounds, prop_pose["box_uv"],
                                                              prop_pose.get("box_lift", 0.0),
                                                              base_z=0.0, radius_limit=PROP_SPECS[role]["radius"],
                                                              clamp_inside=False, max_z=1.2)
                                else:
                                    location = table_position(scene, self.bounds, prop_pose["box_uv"],
                                                              prop_pose.get("box_lift", 0.0),
                                                              base_z=0.0, radius_limit=PROP_SPECS[role]["radius"])
                            if location is not None:
                                quaternion = None
                                if prop_pose.get("box_rot") is not None:
                                    rotation_matrix = Matrix(prop_pose["box_rot"])
                                    quaternion = rotation_matrix.to_quaternion()
                                    box = prop.bound_box
                                    if box:
                                        # keep the lowest point of the (rotated) model on the table /
                                        # at the lift height instead of sinking its origin below the plane
                                        min_z = min((rotation_matrix @ Vector(corner)).z for corner in box)
                                        if min_z < 0:
                                            location = Vector((location.x, location.y, location.z - min_z))
                                if role == "cam_01":
                                    if quaternion is None:
                                        quaternion = prop.rotation_quaternion.copy()
                                    location, quaternion = stabilize_camera(camera_stab, location, quaternion, now_mono)
                                prop.location = location
                                if quaternion is not None:
                                    prop.rotation_mode = "QUATERNION"
                                    prop.rotation_quaternion = quaternion
                                prop["stage_placed"] = True
                                if prop.hide_viewport:
                                    set_prop_visible(scene, role, True)
                            elif not prop.hide_viewport:
                                set_prop_visible(scene, role, False)
                                if role == "cam_01":
                                    camera_stab["pos"] = camera_stab["quat"] = None
                            # 网页 UI 的「隐藏模型」开关：只藏模型/视锥(光束)，不动镜头相机/灯光设备
                            if prop.get("stage_placed") and not prop.hide_viewport:
                                if role == "cam_01":
                                    set_prop_model_visible(scene, role, not camera_model_hidden)
                                elif role == "spot_02":
                                    set_prop_model_visible(scene, role, not light_model_hidden)
                        frame_prop_camera(scene)
                        apply_camera_choice(scene)
                self.last_update = time.monotonic()
                source = {"top": "顶摄", "side": "侧摄接力", "lost": "飞船遮挡，保持姿态",
                          "camera": "实拍摄像头"}.get(packet["source"], "接收位姿")
                self.status = f"{int(packet['frame']) / 10:.1f} 秒 · {source}" if packet["source"] != "camera" else source
            except (KeyError, TypeError, ValueError, OverflowError):
                pass
        elif time.monotonic() - self.last_update > 1.5:
            self.status = "等待发送端数据"
        launcher_changed = camera_launcher.poll()
        if (self.status != previous or launcher_changed or recorder.active) and bpy.context.window_manager is not None:
            for window in bpy.context.window_manager.windows:
                for area in window.screen.areas:
                    if area.type == "VIEW_3D":
                        area.tag_redraw()
        return 1 / 30


receiver = Receiver()


def stabilize_camera(state, location, quaternion, now, strength=None):
    """防抖: exponential smoothing of the camera prop transform; strength 0..100 scales the taus.
    Snaps on the first sample or on large jumps so it does not lag far behind."""
    if strength is None:
        strength = camera_stab_strength
    if strength <= 0:
        state["pos"], state["quat"], state["time"] = location.copy(), quaternion.copy(), now
        return location, quaternion
    last_pos, last_quat = state.get("pos"), state.get("quat")
    if last_pos is None or last_quat is None:
        state["pos"], state["quat"], state["time"] = location.copy(), quaternion.copy(), now
        return location, quaternion
    dt = min(max(now - state.get("time", now), 0.0), 0.25)
    state["time"] = now
    if (location - last_pos).length > .12 or last_quat.rotation_difference(quaternion).angle > 1.0:
        state["pos"], state["quat"] = location.copy(), quaternion.copy()
        return location, quaternion
    if dt <= 0.0:
        return last_pos.copy(), last_quat.copy()
    if last_quat.dot(quaternion) < 0:
        quaternion = Quaternion((-quaternion.w, -quaternion.x, -quaternion.y, -quaternion.z))
    k = min(max(float(strength), 0.0), 100.0) / 100.0
    tau_pos = max(STAB_POSITION_TAU * k, 1e-3)
    tau_rot = max(STAB_ROTATION_TAU * k, 1e-3)
    new_pos = last_pos.lerp(location, 1.0 - math.exp(-dt / tau_pos))
    new_quat = last_quat.slerp(quaternion, 1.0 - math.exp(-dt / tau_rot))
    state["pos"], state["quat"] = new_pos.copy(), new_quat.copy()
    return new_pos, new_quat


def apply_picture_size(scene, step):
    """画面大小: step the output picture (render resolution) through 16:9 presets by long side.
    step=+1 放大 / step=-1 缩小; keeps the current orientation (横排/竖排). Focal length is unchanged."""
    render = scene.render
    width, height = render.resolution_x, render.resolution_y
    portrait = height > width
    long_side = max(width, height)
    presets = CAMERA_SIZE_PRESETS
    index = min(range(len(presets)), key=lambda i: abs(presets[i] - long_side))
    index = max(0, min(len(presets) - 1, index + int(step)))
    target = presets[index]
    short_side = int(round(target * 9.0 / 16.0))
    if portrait:
        render.resolution_x, render.resolution_y = short_side, target
    else:
        render.resolution_x, render.resolution_y = target, short_side
    return render.resolution_x, render.resolution_y


def apply_light_energy(scene):
    """灯光亮度: apply spot_light_energy to the 聚光灯02 SPOT light."""
    light = scene.objects.get(PROP_SPECS["spot_02"]["device_name"])
    if light is not None and light.type == "LIGHT":
        light.data.energy = spot_light_energy
        return True
    return False


def toggle_frame_orientation(scene):
    """竖排/横排: swap the render resolution (960x540 <-> 540x960); viewport frame and 录制 follow it."""
    global camera_portrait
    render = scene.render
    render.resolution_x, render.resolution_y = render.resolution_y, render.resolution_x
    camera_portrait = render.resolution_x < render.resolution_y
    return camera_portrait


def frame_prop_camera(scene):
    """实体摄像头镜头自动取景（dolly 后拉，不改焦距）.

    When the camera prop's lens points at the tabletop (optical axis pointing down), move the lens
    camera back along its own optical axis just far enough that the whole operation table (stage
    bounds box) fits the current frame with a small margin — the table is captured completely and
    as large as possible. Lens direction / up vector still come from the physical camera; when the
    lens does not point at the table (horizontal / up), the camera stays at the real lens mouth."""
    lens_cam = scene.objects.get(PROP_SPECS["cam_01"]["device_name"])
    model = scene.objects.get(PROP_SPECS["cam_01"]["name"])
    if lens_cam is None or model is None or lens_cam.type != "CAMERA":
        return
    mouth = PROP_SPECS["cam_01"]["mouth"]
    local_pos = Vector((mouth[0], mouth[1], mouth[2] + .002))
    local_rot = Matrix.Rotation(math.pi, 3, "Y")  # lens axis local -Z -> prop +Z (lens direction)
    values = _bounds_values(getattr(receiver, "bounds", None))
    if not prop_camera_autofit or values is None:
        lens_cam.location = local_pos
        return
    if model.rotation_mode == "QUATERNION":
        prop_rot = model.rotation_quaternion.to_matrix()
    else:
        prop_rot = model.rotation_euler.to_matrix()
    prop_loc = Vector(model.location)
    world_rot = prop_rot @ local_rot
    forward = world_rot @ Vector((0.0, 0.0, -1.0))  # where the lens looks (world)
    if forward.z > -0.12:  # not pointing at the tabletop -> keep the real lens mouth position
        lens_cam.location = local_pos
        return
    p0 = prop_loc + prop_rot @ local_pos
    x0, x1, z0, z1 = values
    corners = [Vector((x, y, z)) for x in (x0, x1) for y in (z0, z1) for z in (0.0, .12)]
    data = lens_cam.data
    focal = max(1e-3, float(data.lens))
    render = scene.render
    aspect = (render.resolution_x * render.pixel_aspect_x) / max(1e-6, render.resolution_y * render.pixel_aspect_y)
    if aspect >= 1.0:
        tan_x = 18.0 / focal
        tan_y = tan_x / aspect
    else:
        tan_y = 18.0 / focal
        tan_x = tan_y * aspect
    limit_x = tan_x * (1.0 - PROP_CAMERA_FIT_MARGIN)
    limit_y = tan_y * (1.0 - PROP_CAMERA_FIT_MARGIN)
    inverse = world_rot.inverted()
    pull = 0.0
    for corner in corners:
        c = inverse @ (corner - p0)  # camera-local offset from the lens mouth (x right, y up, depth = -z)
        depth0 = -c.z
        pull = max(pull, abs(c.x) / limit_x - depth0, abs(c.y) / limit_y - depth0, .05 - depth0)
    pull = min(max(pull, 0.0), PROP_CAMERA_FIT_MAX_PULL)
    new_world = p0 - forward * pull
    lens_cam.location = prop_rot.inverted() @ (new_world - prop_loc)


def film_camera(scene):
    """The project's original film camera (neither the 45° stage camera nor the prop's lens camera)."""
    preferred = scene.objects.get("虚拟摄影机.002")
    if preferred is not None and preferred.type == "CAMERA":
        return preferred
    skip = {TABLE_CAMERA_NAME, PROP_SPECS["cam_01"]["device_name"]}
    for obj in scene.objects:
        if obj.type == "CAMERA" and obj.name not in skip:
            return obj
    return None


def apply_camera_choice(scene):
    """Active Blender camera for the current camera_mode (实体摄像头镜头 / 虚拟45°舞台 / 虚拟摄影机)."""
    lens_cam = scene.objects.get(PROP_SPECS["cam_01"]["device_name"])
    stage_cam = scene.objects.get(TABLE_CAMERA_NAME)
    lens_visible = lens_cam is not None and not lens_cam.hide_viewport
    wanted = stage_cam
    if camera_mode == "prop" and lens_visible:
        wanted = lens_cam
    elif camera_mode == "film" and film_camera(scene) is not None:
        wanted = film_camera(scene)
    # The camera prop's own frustum cone sits right in front of its lens camera: hide it whenever
    # the lens camera is the active view (and while the prop itself is hidden).
    model = scene.objects.get(PROP_SPECS["cam_01"]["name"])
    beam = scene.objects.get(PROP_SPECS["cam_01"]["beam_name"])
    if beam is not None:
        model_visible = model is not None and not model.hide_viewport
        hide_beam = (not model_visible) or (wanted is lens_cam and lens_cam is not None)
        if beam.hide_viewport != hide_beam:
            beam.hide_viewport = hide_beam
            beam.hide_render = hide_beam
    if wanted is not None and scene.camera is not wanted:
        scene.camera = wanted
        return True
    return False


def camera_command():
    if not bpy.data.filepath:
        raise FileNotFoundError("请先打开已保存的桌面追踪工程。")
    source = Path(bpy.data.filepath).parent / "apriltag_to_blender.py"
    if not source.is_file():
        raise FileNotFoundError("工程旁找不到 apriltag_to_blender.py。")
    uv = shutil.which("uv")
    if not uv:
        fallback = Path.home() / ".local" / "bin" / "uv.exe"
        if not fallback.is_file():
            raise FileNotFoundError("找不到 Python 环境启动器 uv。")
        uv = str(fallback)
    command = [uv, "run", "--no-project", "--python", "3.12"]
    cache = Path(tempfile.gettempdir()) / "codex-apriltag-demo-51a8df"
    if any(cache.glob("opencv_python-5.1.0.95-*.whl")):
        command.extend(["--offline", "--find-links", str(cache)])
    command.extend(["--with", OPENCV_PACKAGE, str(source), "--camera", "0", "--quickstart", "--watch-stdin"])
    return command, source.parent


class CameraLauncher:
    def __init__(self):
        self.process = None
        self.start_after = None
        self.message = ""
        self.log = Path(tempfile.gettempdir()) / f"desktop-stage-camera-{os.getpid()}.log"

    def request(self):
        if self.start_after is None and self.process is None and not receiver.camera_recent():
            self.start_after = time.monotonic() + CAMERA_GRACE
            self.message = "正在启动摄像头…"

    def poll(self):
        previous = (self.message, self.start_after, self.process)
        if self.start_after is not None and time.monotonic() >= self.start_after:
            self.start_after = None
            if not receiver.camera_recent():
                try:
                    command, work_dir = camera_command()
                    with self.log.open("w", encoding="utf-8") as log:
                        self.process = subprocess.Popen(
                            command, cwd=work_dir, stdin=subprocess.PIPE,
                            stdout=log, stderr=subprocess.STDOUT,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                            env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"},
                        )
                except OSError as exc:
                    self.message = str(exc)
        if self.process is not None:
            result = self.process.poll()
            if result is not None:
                self.process.stdin.close()
                self.process = None
                if result == 0:
                    self.message = ""
                else:
                    self.message = "摄像头启动失败，检查设备后可重试。"
                    print(f"桌面追踪摄像头日志 {self.log}")
        if receiver.camera_recent():
            self.start_after = None
            self.message = ""
        return previous != (self.message, self.start_after, self.process)

    def stop(self):
        self.start_after = None
        self.message = ""
        if self.process is not None:
            self.process.stdin.close()
            self.process = None


camera_launcher = CameraLauncher()


class CameraRecorder:
    """Records the current Blender lens picture: viewport (OpenGL) render at ~15 fps, encoded on stop."""

    def __init__(self):
        self.active = False
        self.frame_dir = None
        self.video_path = None
        self.frames_written = 0
        self.started_at = 0.0
        self.last_capture = 0.0
        self.elapsed = 0.0
        self.last_message = ""
        self.error = ""
        self._saved_settings = None
        self._bound_tick = self._tick

    def start(self):
        if self.active:
            return "已在录制中"
        scene = bpy.data.scenes.get(LIVE_SCENE)
        if scene is None:
            return "请先打开桌面追踪工程。"
        stamp = time.strftime("%Y%m%d_%H%M%S")
        self.frame_dir = RECORD_DIR / f"camera_{stamp}" / "frames"
        try:
            self.frame_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return f"无法创建录制目录：{exc}"
        self.video_path = RECORD_DIR / f"camera_{stamp}.mp4"
        self.frames_written = 0
        self.elapsed = 0.0
        self.started_at = time.monotonic()
        self.last_capture = 0.0
        self.error = ""
        settings = scene.render.image_settings
        self._saved_settings = (scene, scene.render.filepath, settings.file_format, settings.quality)
        settings.file_format = "JPEG"
        settings.quality = 90
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D" and area.spaces.active.region_3d is not None:
                    area.spaces.active.region_3d.view_perspective = "CAMERA"
        self.active = True
        self.last_message = f"录制中：{self.video_path.name}"
        if not bpy.app.timers.is_registered(self._bound_tick):
            bpy.app.timers.register(self._bound_tick, first_interval=0.05, persistent=True)
        print("RECORD_START", self.video_path, flush=True)
        return None

    def _restore_settings(self):
        saved, self._saved_settings = self._saved_settings, None
        if not saved:
            return
        scene, path, fmt, quality = saved
        try:
            scene.render.filepath = path
            scene.render.image_settings.file_format = fmt
            scene.render.image_settings.quality = quality
        except Exception:  # noqa: BLE001
            pass

    def stop(self):
        was_active = self.active
        self.active = False
        if bpy.app.timers.is_registered(self._bound_tick):
            bpy.app.timers.unregister(self._bound_tick)
        if not was_active:
            return "当前没有在录制"
        self.elapsed = time.monotonic() - self.started_at
        self._restore_settings()
        frames = self.frames_written
        if frames == 0:
            self.last_message = "没有录到画面"
            print("RECORD_STOP frames=0", self.error, flush=True)
            return self.last_message
        fps = frames / max(self.elapsed, 1e-3)
        result = self._encode(fps)
        if result is None or "video" not in result:
            self.last_message = f"录制结束，但视频编码失败（{frames} 帧留在 {self.frame_dir.parent}）"
            if result is not None:
                self.error = str(result.get("error", result))
            print("RECORD_STOP encode_failed", self.frame_dir, self.error, flush=True)
        else:
            self.last_message = f"已保存 {result['video']}（{frames} 帧 / {self.elapsed:.1f} 秒）"
            print("RECORD_STOP", json.dumps(result, ensure_ascii=False), flush=True)
            shutil.rmtree(self.frame_dir.parent, ignore_errors=True)
        return self.last_message

    def _encode(self, fps):
        script = RECORD_ENCODE_SCRIPT
        if not script.is_file():
            self.error = "missing recording_encode.py"
            return None
        python_cmd = None
        if Path(RECORD_ENCODER_PY).is_file():
            python_cmd = [RECORD_ENCODER_PY, "-X", "utf8"]
        else:
            uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv.exe")
            if uv and Path(uv).is_file():
                python_cmd = [uv, "run", "--no-project", "--python", "3.12", "--with", OPENCV_PACKAGE]
        if python_cmd is None:
            self.error = "找不到带 OpenCV 的 Python（runtime）"
            return None
        command = python_cmd + [str(script), str(self.frame_dir), str(self.video_path), f"{fps:.3f}"]
        try:
            proc = subprocess.run(command, capture_output=True, text=True, timeout=300,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError) as exc:
            self.error = str(exc)
            return None
        for line in reversed((proc.stdout or "").splitlines()):
            line = line.strip()
            if line.startswith("{"):
                try:
                    return json.loads(line)
                except ValueError:
                    continue
        self.error = (proc.stderr or proc.stdout or "encode failed")[-400:]
        return None

    def _viewport(self):
        best = None
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type != "VIEW_3D":
                    continue
                region = next((r for r in area.regions if r.type == "WINDOW"), None)
                if region is None:
                    continue
                space = area.spaces.active
                if space is not None and space.region_3d is not None and space.region_3d.view_perspective == "CAMERA":
                    return window, area, region
                best = best or (window, area, region)
        return best

    def _capture(self):
        view = self._viewport()
        if view is None:
            self.error = "找不到 3D 视图"
            return False
        window, area, region = view
        scene = bpy.data.scenes.get(LIVE_SCENE)
        if scene is None:
            self.error = "找不到场景"
            return False
        before = {p.name for p in self.frame_dir.iterdir()}
        scene.render.filepath = str(self.frame_dir / f"frame_{self.frames_written + 1:05d}")
        with bpy.context.temp_override(window=window, area=area, region=region):
            result = bpy.ops.render.opengl(write_still=True, view_context=True)
        if "FINISHED" not in result:
            self.error = "视口渲染失败"
            return False
        created = [p for p in self.frame_dir.iterdir() if p.name not in before]
        if not created:
            self.error = "视口渲染没有输出文件"
            return False
        newest = max(created, key=lambda p: p.stat().st_mtime)
        target = self.frame_dir / f"frame_{self.frames_written + 1:05d}{newest.suffix or '.jpg'}"
        if newest != target:
            try:
                os.replace(newest, target)
            except OSError:
                return False
        return True

    def _tick(self):
        if not self.active:
            return None
        now = time.monotonic()
        if now - self.last_capture < 1.0 / RECORD_FPS:
            return 0.015
        self.last_capture = now
        try:
            ok = self._capture()
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
            ok = False
        if ok:
            self.frames_written += 1
        return 0.015


recorder = CameraRecorder()


class DESKTOPSTAGE_OT_connect(bpy.types.Operator):
    bl_idname = "desktop_stage.connect"
    bl_label = "开始接收"

    def execute(self, context):
        scene = bpy.data.scenes.get(LIVE_SCENE)
        if scene is None:
            self.report({"ERROR"}, "请打开桌面追踪演示工程。")
            return {"CANCELLED"}
        try:
            if receiver.socket is None:
                receiver.open(scene)
                bpy.app.timers.register(poll_timer, first_interval=0.0, persistent=True)
        except OSError:
            self.report({"ERROR"}, f"端口 {ADDRESS[1]} 已被占用。")
            return {"CANCELLED"}
        context.window.scene = scene
        return {"FINISHED"}


class DESKTOPSTAGE_OT_start_camera(bpy.types.Operator):
    bl_idname = "desktop_stage.start_camera"
    bl_label = "一键启动摄像头"
    bl_description = "打开本机摄像头预览并进入实时追踪"

    def execute(self, context):
        if bpy.ops.desktop_stage.connect() != {"FINISHED"}:
            return {"CANCELLED"}
        camera_launcher.request()
        return {"FINISHED"}


class DESKTOPSTAGE_OT_disconnect(bpy.types.Operator):
    bl_idname = "desktop_stage.disconnect"
    bl_label = "停止接收"

    def execute(self, context):
        stop()
        return {"FINISHED"}


class DESKTOPSTAGE_OT_recenter(bpy.types.Operator):
    bl_idname = "desktop_stage.recenter"
    bl_label = "重新居中"
    bl_description = "把飞船放回画框中线，并重新取标签位置为起点"

    def execute(self, context):
        scene = bpy.data.scenes.get(LIVE_SCENE)
        if scene is None:
            self.report({"ERROR"}, "请打开桌面追踪演示工程。")
            return {"CANCELLED"}
        context.window.scene = scene
        try:
            receiver.request_recenter(scene)
        except OSError:
            self.report({"WARNING"}, "飞船已居中，摄像头连接正在恢复。")
        return {"FINISHED"}


class DESKTOPSTAGE_OT_record_start(bpy.types.Operator):
    bl_idname = "desktop_stage.record_start"
    bl_label = "开始录制"
    bl_description = "开始录制当前 Blender 镜头画面（实体摄像头控制的镜头视角）"

    def execute(self, context):
        problem = recorder.start()
        if problem:
            self.report({"WARNING"}, problem)
            return {"CANCELLED"}
        return {"FINISHED"}


class DESKTOPSTAGE_OT_record_stop(bpy.types.Operator):
    bl_idname = "desktop_stage.record_stop"
    bl_label = "结束录制"
    bl_description = "结束录制并保存视频（output/recordings）"

    def execute(self, context):
        message = recorder.stop()
        self.report({"INFO"}, message or "已结束录制")
        return {"FINISHED"}


class DESKTOPSTAGE_OT_switch_camera(bpy.types.Operator):
    bl_idname = "desktop_stage.switch_camera"
    bl_label = "切换摄像头"
    bl_description = "切换 Blender 当前摄像头：实体摄像头(摄像机01 镜头) → 虚拟45°舞台 → 虚拟摄影机"

    def execute(self, context):
        global camera_mode
        scene = bpy.data.scenes.get(LIVE_SCENE)
        order = ["prop", "stage"]
        if scene is not None and film_camera(scene) is not None:
            order.append("film")
        try:
            index = order.index(camera_mode)
        except ValueError:
            index = -1
        camera_mode = order[(index + 1) % len(order)]
        if scene is not None:
            apply_camera_choice(scene)
        self.report({"INFO"}, "当前摄像头：" + CAMERA_MODE_LABELS.get(camera_mode, camera_mode))
        return {"FINISHED"}


class DESKTOPSTAGE_OT_stab_adjust(bpy.types.Operator):
    bl_idname = "desktop_stage.stab_adjust"
    bl_label = "防抖强度"
    bl_description = "调节摄像头防抖强度（0-100%，0 为关闭）"
    step: bpy.props.IntProperty(default=10)

    def execute(self, context):
        global camera_stab_strength
        camera_stab_strength = max(0, min(100, int(camera_stab_strength) + int(self.step)))
        self.report({"INFO"}, f"防抖强度：{camera_stab_strength}%")
        return {"FINISHED"}


class DESKTOPSTAGE_OT_size_adjust(bpy.types.Operator):
    bl_idname = "desktop_stage.size_adjust"
    bl_label = "画面大小"
    bl_description = "调节画面大小（输出分辨率：480 / 640 / 960 / 1280 / 1600 / 1920 长边，16:9，不改焦距）"
    step: bpy.props.IntProperty(default=1)

    def execute(self, context):
        scene = bpy.data.scenes.get(LIVE_SCENE)
        if scene is None:
            return {"CANCELLED"}
        width, height = apply_picture_size(scene, int(self.step))
        self.report({"INFO"}, f"画面大小：{width}×{height}")
        return {"FINISHED"}


class DESKTOPSTAGE_OT_toggle_orientation(bpy.types.Operator):
    bl_idname = "desktop_stage.toggle_orientation"
    bl_label = "竖排横排切换"
    bl_description = "切换画面方向：横排（960×540）↔ 竖排（540×960）；视口画面与录制同时生效"

    def execute(self, context):
        scene = bpy.data.scenes.get(LIVE_SCENE)
        if scene is None:
            return {"CANCELLED"}
        portrait = toggle_frame_orientation(scene)
        self.report({"INFO"}, "画面方向：竖排" if portrait else "画面方向：横排")
        return {"FINISHED"}


class DESKTOPSTAGE_OT_toggle_autofit(bpy.types.Operator):
    bl_idname = "desktop_stage.toggle_autofit"
    bl_label = "自动取景（拍全工作台）"
    bl_description = "实体摄像头镜头指向操作台时自动沿光轴后拉到刚好拍全整个工作台（不改焦距）；关闭则回到实体镜头口位置"

    def execute(self, context):
        global prop_camera_autofit
        prop_camera_autofit = not prop_camera_autofit
        scene = bpy.data.scenes.get(LIVE_SCENE)
        if scene is not None:
            frame_prop_camera(scene)
            apply_camera_choice(scene)
        self.report({"INFO"}, "自动取景：开（拍全整个工作台）" if prop_camera_autofit else "自动取景：关（实体镜头口原位）")
        return {"FINISHED"}


class DESKTOPSTAGE_OT_focal_adjust(bpy.types.Operator):
    bl_idname = "desktop_stage.focal_adjust"
    bl_label = "焦距"
    bl_description = "调节 摄像机01 镜头焦距（调大=长焦特写，调小=广角）；调焦距时会自动关闭『自动取景』让变焦生效"
    step: bpy.props.FloatProperty(default=3.0)

    def execute(self, context):
        global camera_lens_mm, prop_camera_autofit
        camera_lens_mm = max(CAMERA_FOCAL_MIN, min(CAMERA_FOCAL_MAX, float(camera_lens_mm) + float(self.step)))
        was_autofit = prop_camera_autofit
        if prop_camera_autofit:
            prop_camera_autofit = False
        scene = bpy.data.scenes.get(LIVE_SCENE)
        if scene is not None:
            cam = scene.objects.get(PROP_SPECS["cam_01"]["device_name"])
            if cam is not None and cam.type == "CAMERA":
                cam.data.lens = camera_lens_mm
            frame_prop_camera(scene)
            apply_camera_choice(scene)
        note = "（已关闭自动取景，变焦/运镜生效）" if was_autofit else ""
        self.report({"INFO"}, f"焦距：{camera_lens_mm:.0f}mm{note}")
        return {"FINISHED"}


class DESKTOPSTAGE_OT_toggle_light_lock(bpy.types.Operator):
    bl_idname = "desktop_stage.toggle_light_lock"
    bl_label = "灯光固定"
    bl_description = "固定 / 取消固定 聚光灯02：固定后灯光停在当前位置，不再跟随实体移动"

    def execute(self, context):
        global light_locked
        light_locked = not light_locked
        self.report({"INFO"}, "灯光已固定" if light_locked else "灯光恢复跟随实体")
        return {"FINISHED"}


class DESKTOPSTAGE_OT_toggle_light_hidden(bpy.types.Operator):
    bl_idname = "desktop_stage.toggle_light_hidden"
    bl_label = "灯光隐藏"
    bl_description = "隐藏 / 显示 聚光灯02"

    def execute(self, context):
        global light_hidden
        light_hidden = not light_hidden
        scene = bpy.data.scenes.get(LIVE_SCENE)
        if scene is not None and light_hidden:
            set_prop_visible(scene, "spot_02", False)
        self.report({"INFO"}, "灯光已隐藏" if light_hidden else "灯光已显示")
        return {"FINISHED"}


class DESKTOPSTAGE_OT_light_brightness(bpy.types.Operator):
    bl_idname = "desktop_stage.light_brightness"
    bl_label = "灯光亮度"
    bl_description = "调节 聚光灯02 灯光亮度"
    factor: bpy.props.FloatProperty(default=1.25)

    def execute(self, context):
        global spot_light_energy
        spot_light_energy = max(LIGHT_ENERGY_MIN, min(LIGHT_ENERGY_MAX, float(spot_light_energy) * float(self.factor)))
        scene = bpy.data.scenes.get(LIVE_SCENE)
        if scene is not None:
            apply_light_energy(scene)
        self.report({"INFO"}, f"灯光亮度：{spot_light_energy:.1f} W")
        return {"FINISHED"}


class DESKTOPSTAGE_PT_panel(bpy.types.Panel):
    bl_label = "桌面追踪"
    bl_category = "桌面追踪"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"

    def draw(self, context):
        column = self.layout.column()
        button = column.row()
        camera_on = receiver.camera_recent()
        button.enabled = not camera_on and camera_launcher.start_after is None and camera_launcher.process is None
        button.operator(DESKTOPSTAGE_OT_start_camera.bl_idname, icon="CAMERA_DATA")
        column.operator(DESKTOPSTAGE_OT_recenter.bl_idname)
        column.operator(DESKTOPSTAGE_OT_switch_camera.bl_idname,
                        text="切换摄像头（当前：" + CAMERA_MODE_LABELS.get(camera_mode, camera_mode) + "）")
        stab_row = column.row(align=True)
        op = stab_row.operator(DESKTOPSTAGE_OT_stab_adjust.bl_idname, text="防抖 −")
        op.step = -STAB_STRENGTH_STEP
        op = stab_row.operator(DESKTOPSTAGE_OT_stab_adjust.bl_idname, text="防抖 +")
        op.step = STAB_STRENGTH_STEP
        column.label(text=f"防抖强度：{camera_stab_strength}%" + ("（关闭）" if camera_stab_strength <= 0 else ""))
        focal_row = column.row(align=True)
        op = focal_row.operator(DESKTOPSTAGE_OT_focal_adjust.bl_idname, text="焦距 −")
        op.step = -CAMERA_FOCAL_STEP
        op = focal_row.operator(DESKTOPSTAGE_OT_focal_adjust.bl_idname, text="焦距 ＋")
        op.step = CAMERA_FOCAL_STEP
        column.label(text=f"焦距：{camera_lens_mm:.0f}mm（特写调大，广角调小）")
        size_row = column.row(align=True)
        op = size_row.operator(DESKTOPSTAGE_OT_size_adjust.bl_idname, text="画面 缩小")
        op.step = -1
        op = size_row.operator(DESKTOPSTAGE_OT_size_adjust.bl_idname, text="画面 放大")
        op.step = 1
        live_scene = bpy.data.scenes.get(LIVE_SCENE) or context.scene
        res_x = live_scene.render.resolution_x if live_scene is not None else 0
        res_y = live_scene.render.resolution_y if live_scene is not None else 0
        column.label(text=f"画面大小：{res_x}×{res_y}")
        column.operator(DESKTOPSTAGE_OT_toggle_orientation.bl_idname,
                        text=("竖排" if res_y > res_x else "横排") + f" {res_x}×{res_y}（点击切换竖排/横排）")
        column.operator(DESKTOPSTAGE_OT_toggle_autofit.bl_idname,
                        text="自动取景：拍全工作台 ✓" if prop_camera_autofit else "自动取景：关（实体镜头口原位）")
        light_row = column.row(align=True)
        light_row.operator(DESKTOPSTAGE_OT_toggle_light_lock.bl_idname,
                           text="灯光固定 ✓" if light_locked else "灯光固定")
        light_row.operator(DESKTOPSTAGE_OT_toggle_light_hidden.bl_idname,
                           text="灯光显示" if light_hidden else "灯光隐藏")
        bright_row = column.row(align=True)
        op = bright_row.operator(DESKTOPSTAGE_OT_light_brightness.bl_idname, text="亮度 −")
        op.factor = 1.0 / LIGHT_ENERGY_FACTOR
        op = bright_row.operator(DESKTOPSTAGE_OT_light_brightness.bl_idname, text="亮度 +")
        op.factor = LIGHT_ENERGY_FACTOR
        column.label(text=f"灯光亮度：{spot_light_energy:.1f} W")
        record_row = column.row(align=True)
        start_cell = record_row.row()
        start_cell.enabled = not recorder.active
        start_cell.operator(DESKTOPSTAGE_OT_record_start.bl_idname, text="开始录制")
        stop_cell = record_row.row()
        stop_cell.enabled = recorder.active
        stop_cell.operator(DESKTOPSTAGE_OT_record_stop.bl_idname, text="结束录制")
        if recorder.active:
            column.label(text=f"● 录制中  {recorder.frames_written} 帧 / {time.monotonic() - recorder.started_at:.1f} 秒")
        elif recorder.last_message:
            column.label(text=recorder.last_message[:60])
        if recorder.error and not recorder.active:
            column.label(text=("录制错误：" + recorder.error)[:60])
        if camera_launcher.message:
            column.label(text=camera_launcher.message)
        if receiver.socket is None:
            column.operator(DESKTOPSTAGE_OT_connect.bl_idname)
        else:
            column.operator(DESKTOPSTAGE_OT_disconnect.bl_idname)
        column.label(text=receiver.status)


CLASSES = (
    DESKTOPSTAGE_OT_connect, DESKTOPSTAGE_OT_start_camera,
    DESKTOPSTAGE_OT_disconnect, DESKTOPSTAGE_OT_recenter,
    DESKTOPSTAGE_OT_record_start, DESKTOPSTAGE_OT_record_stop,
    DESKTOPSTAGE_OT_switch_camera,
    DESKTOPSTAGE_OT_stab_adjust, DESKTOPSTAGE_OT_focal_adjust, DESKTOPSTAGE_OT_size_adjust,
    DESKTOPSTAGE_OT_toggle_orientation, DESKTOPSTAGE_OT_toggle_autofit,
    DESKTOPSTAGE_OT_toggle_light_lock,
    DESKTOPSTAGE_OT_toggle_light_hidden, DESKTOPSTAGE_OT_light_brightness,
    DESKTOPSTAGE_PT_panel,
)
# Blender's timer API needs the same callable object for register and unregister.
poll_timer = receiver.poll


def stop():
    if recorder.active:
        recorder.stop()
    camera_launcher.stop()
    if bpy.app.timers.is_registered(poll_timer):
        bpy.app.timers.unregister(poll_timer)
    receiver.close()


def unregister():
    stop()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


def register():
    state = bpy.app.driver_namespace
    previous = state.get(SESSION)
    if previous:
        previous()
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    state[SESSION] = unregister


if __name__ == "__main__":
    register()
