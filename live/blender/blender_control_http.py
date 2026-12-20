#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""网页 UI 控制 Blender 的轻量 HTTP 桥（控制端口 8751）。

直接改 blender_pose_receiver 的全局开关，receiver 在下一次 poll 时应用，不跨线程操作 bpy。

端点：
  GET  /health          -> 当前状态
  POST /rotate          -> 白模整体绕竖直轴旋转（body: {"delta_deg": 15}）
  POST /camera-model    -> 隐藏/显示摄像机模型（body: {"visible": true|false}）
  POST /light-model     -> 隐藏/显示灯光模型（body: {"visible": true|false}）
"""

from __future__ import annotations

import json
import math
import os
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


COMMANDS = queue.Queue()  # bpy 操作只能在主线程执行，HTTP 线程把命令丢这里，由 timer 处理
ENV_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "环境素材")
# 场景 id -> (blend 文件, 世界名)；world 为 None 表示白模（关闭世界）
ENVIRONMENTS = {
    "white":  {"file": "白模背景.blend", "world": None, "table": True, "grass": False},
    "moon":   {"file": "宇宙背景.blend", "world": "深空 · 星河背景", "table": False, "grass": False},
    "forest": {"file": "草地场景_蓝天版.blend", "world": "蓝天背景｜Kloofendal 48d · 晴昼积云",
               "grass_file": "草地场景1.blend", "table": True, "grass": True},
    "sea":    {"file": "海洋背景.blend", "world": "海洋背景", "table": False, "grass": False},
}

# 无限地面（替代操作台/边界）
INFINITE_GROUND_NAME = "无限地面"
INFINITE_GROUND_SIZE = 300.0      # 300m × 300m，延伸到地平线
GRASS_METERS_PER_TILE = 5.65      # 草地贴图每 5.65m 平铺一次（与原 5.65m 地面对应）
GRASS_Z_SHIFT = 0.14              # 草丛 z=-0.14 → 抬到 z=0（对齐方块活动层）

# —— 环境光亮度 / 背景旋转（地球仪）状态 ——
_AMBIENT_FACTOR = 1.0
_WORLD_YAW_DEG = 0.0
_WORLD_TILT_DEG = 0.0
_WORLD_STATE = {}  # world name -> {"strength": 基准亮度, "rot": 基准 Mapping 旋转}


def _rx():
    import blender_pose_receiver as rx  # noqa: E402
    return rx


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _cors(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_OPTIONS(self):
        self._cors()

    def do_GET(self):
        if self.path.split("?")[0] == "/health":
            rx = _rx()
            self._send({
                "ok": True,
                "white_model_yaw_deg": round(math.degrees(rx.white_model_yaw), 1),
                "camera_model_hidden": rx.camera_model_hidden,
                "light_model_hidden": rx.light_model_hidden,
            })
        elif self.path.split("?")[0] == "/debug":
            import bpy
            import blender_pose_receiver as rx2
            sc = bpy.data.scenes.get(rx2.LIVE_SCENE)
            cam = sc.camera if sc else None
            cam_fwd = None
            if cam is not None:
                from mathutils import Vector as _Vec
                cam_fwd = [round(v, 2) for v in (cam.matrix_world.to_quaternion() @ _Vec((0, 0, -1)))]
            wstr = None
            wrot = None
            if sc is not None and sc.world is not None and sc.world.use_nodes and sc.world.node_tree is not None:
                _wbg = next((n for n in sc.world.node_tree.nodes if n.type == "BACKGROUND"), None)
                _wmp = next((n for n in sc.world.node_tree.nodes if n.type == "MAPPING"), None)
                if _wbg is not None:
                    wstr = round(_wbg.inputs["Strength"].default_value, 3)
                if _wmp is not None:
                    wrot = [round(v, 3) for v in _wmp.inputs["Rotation"].default_value]
            ships = []
            try:
                if sc is not None:
                    for _role, _ship, _slot in rx2.tracked_ships(sc):
                        if _ship is None:
                            continue
                        _meshes = [p for p in (_ship, *_ship.children_recursive) if p.type == "MESH"]
                        ships.append({
                            "role": _role,
                            "children": [c.name for c in _ship.children],
                            "target_length": round(float(_ship.get("target_length", 0) or 0), 4),
                            "length": round(float(rx2._ship_world_length(_meshes)), 4) if _meshes else 0,
                        })
            except Exception as _exc:  # noqa: BLE001
                ships = [{"error": str(_exc)}]
            self._send({
                "scene": sc.name if sc else None,
                "camera": cam.name if cam else None,
                "camera_loc": list(cam.location) if cam else None,
                "objects": len(sc.objects) if sc else 0,
                "has_table": bool(sc and sc.objects.get("操作台面")),
                "world": sc.world.name if sc and sc.world else None,
                "grid_hidden": (sc.objects.get("操作台网格").hide_render if sc and sc.objects.get("操作台网格") else None),
                "table_hidden": (sc.objects.get("操作台面").hide_render if sc and sc.objects.get("操作台面") else None),
                "infinite_ground": bool(sc and sc.objects.get("无限地面")),
                "camera_mode": rx2.camera_mode,
                "camera_fwd": cam_fwd,
                "world_strength": wstr,
                "world_rot": wrot,
                "ships": ships,
            })
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):
        rx = _rx()
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            data = {}
        path = self.path.split("?")[0]
        if path == "/rotate":
            try:
                delta = float(data.get("delta_deg", 15.0))
            except (TypeError, ValueError):
                delta = 15.0
            rx.white_model_yaw = (rx.white_model_yaw + math.radians(delta)) % (2 * math.pi)
            self._send({"ok": True, "white_model_yaw_deg": round(math.degrees(rx.white_model_yaw), 1)})
        elif path == "/camera-model":
            visible = bool(data.get("visible", not rx.camera_model_hidden))
            rx.camera_model_hidden = not visible
            self._send({"ok": True, "camera_model_hidden": rx.camera_model_hidden})
        elif path == "/light-model":
            visible = bool(data.get("visible", not rx.light_model_hidden))
            rx.light_model_hidden = not visible
            self._send({"ok": True, "light_model_hidden": rx.light_model_hidden})
        elif path == "/bind":
            role = data.get("role", "")
            stl_path = data.get("stl_path", "")
            if not role or not stl_path:
                self._send({"error": "role and stl_path required"}, 400)
                return
            COMMANDS.put({"type": "bind", "role": role, "stl_path": stl_path, "size": data.get("size", "medium")})
            self._send({"ok": True, "queued": True, "role": role})
        elif path == "/environment":
            scene = data.get("scene", "white")
            COMMANDS.put({"type": "environment", "scene": scene})
            self._send({"ok": True, "queued": True, "scene": scene})
        elif path == "/camera-mode":
            mode = data.get("mode", "")
            if mode not in ("stage", "prop", "film"):
                self._send({"error": "mode must be stage / prop / film"}, 400)
                return
            rx.camera_mode = mode  # 下一帧 receiver 的 apply_camera_choice 会切 scene.camera
            self._send({"ok": True, "camera_mode": mode})
        elif path == "/ambient":
            COMMANDS.put({"type": "ambient", "strength": data.get("strength", 1.0)})
            self._send({"ok": True, "queued": True, "strength": data.get("strength", 1.0)})
        elif path == "/world-rotate":
            COMMANDS.put({"type": "world-rotate", "yaw": data.get("yaw", 0.0), "tilt": data.get("tilt", 0.0)})
            self._send({"ok": True, "queued": True, "yaw": data.get("yaw", 0.0), "tilt": data.get("tilt", 0.0)})
        elif path == "/clear":
            COMMANDS.put({"type": "clear"})
            self._send({"ok": True, "queued": True})
        else:
            self._send({"error": "not found"}, 404)


def _apply_bind(cmd):
    """主线程：把 STL 导入并挂到对应方块跟踪根，替换旧占位模型。"""
    import bpy
    import blender_pose_receiver as rx  # noqa: E402

    role = cmd["role"]
    stl_path = cmd["stl_path"]
    scene = bpy.data.scenes.get(rx.LIVE_SCENE)
    if scene is None:
        print("[bind] 找不到场景", flush=True)
        return

    target = None
    for r, obj, _slot in rx.tracked_ships(scene):
        if r == role:
            target = obj
            break
    if target is None:
        print(f"[bind] 未找到角色 {role}", flush=True)
        return

    try:
        before = set(bpy.data.objects)
        bpy.ops.wm.stl_import(filepath=stl_path)
        imported = [o for o in bpy.data.objects if o not in before]
    except Exception as exc:  # noqa: BLE001
        print(f"[bind] STL 导入失败 {stl_path}: {exc}", flush=True)
        return
    if not imported:
        print("[bind] 没有导入任何对象", flush=True)
        return

    model = imported[0]
    for child in list(target.children):
        if child.type == "MESH":
            bpy.data.objects.remove(child, do_unlink=True)
    model.parent = target
    model.location = (0.0, 0.0, 0.0)
    model.rotation_euler = (0.0, 0.0, 0.0)
    # 扫描时选的小/中/大 → 固定目标尺寸（最长边，米）
    size_key = str(cmd.get("size") or "medium").lower()
    size_map = {"small": 0.04, "medium": 0.06, "large": 0.09, "xlarge": 0.15}
    target["target_length"] = size_map.get(size_key, size_map["medium"])
    rx.scale_ships_to_cube(scene)
    print(f"[bind] 已把 {stl_path} 绑定到 {role}（尺寸 {size_key}: {target['target_length']}m）", flush=True)
    try:
        bpy.ops.wm.save_mainfile()
        print("[bind] 已保存当前场景（含尺寸）", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[bind] 场景保存失败: {exc}", flush=True)


def _apply_environment(cmd):
    """主线程：切换背景世界（天空 HDRI）。"""
    import bpy
    import blender_pose_receiver as rx  # noqa: E402

    scene_id = cmd.get("scene", "white")
    env = ENVIRONMENTS.get(scene_id, ENVIRONMENTS["white"])
    scene = bpy.data.scenes.get(rx.LIVE_SCENE)
    if scene is None:
        print("[env] 找不到场景", flush=True)
        return
    scene["current_env"] = scene_id  # 供 _apply_world_lighting 判断（草地特殊处理）

    world_name = env["world"]
    if world_name:
        world = bpy.data.worlds.get(world_name)
        if world is None:
            filepath = os.path.join(ENV_DIR, env["file"])
            try:
                bpy.ops.wm.append(filepath=filepath, directory=filepath + "/World/", filename=world_name)
                world = bpy.data.worlds.get(world_name)
            except Exception as exc:  # noqa: BLE001
                print(f"[env] 追加世界失败 {world_name}: {exc}", flush=True)
        if world is not None:
            scene.world = world
    else:
        # 白模：Blender 默认那种黑灰背景世界
        world = bpy.data.worlds.get("白模黑灰背景")
        if world is None:
            world = bpy.data.worlds.new("白模黑灰背景")
            world.use_nodes = True
        bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
        if bg is not None:
            bg.inputs["Color"].default_value = (0.04, 0.04, 0.04, 1.0)
            bg.inputs["Strength"].default_value = 1.0
        scene.world = world
        # 白模补光：深灰背景下让台面可见（像刚打开 Blender 那样有默认光照）
        sun = bpy.data.objects.get("白模补光")
        if sun is None:
            sun_data = bpy.data.lights.new("白模补光", type="SUN")
            sun_data.energy = 2.5
            sun = bpy.data.objects.new("白模补光", sun_data)
            scene.collection.objects.link(sun)
        sun.location = (0.0, -0.5, 0.9)
        sun.rotation_euler = (0.9, 0.0, 0.0)

    _remember_world(scene.world)
    _apply_world_lighting(scene)

    # 旧操作台 + 识别界限：全部隐藏（不要边界限制）
    for _name in ("操作台面", "识别界限", "操作台网格"):
        _obj = scene.objects.get(_name)
        if _obj is not None:
            _obj.hide_viewport = True
            _obj.hide_render = True

    # 草地草丛（含 5.65m 草地地面材质）
    show_grass = env.get("grass", False)
    if show_grass and env.get("grass_file") and not scene.objects.get("草地地面"):
        _append_grass(scene, env["grass_file"])
    if show_grass:
        # 实时场景里往往已经有「草地地面」，贴图仍指向队友机器旧路径，每次切森林都要重指本地文件
        _fix_grass_texture()
    _ground = scene.objects.get("草地地面")
    if _ground is not None:
        _ground.hide_viewport = True
        _ground.hide_render = True
    for _g in [o for o in scene.objects if o.name.startswith("操作台草丛")]:
        _g.hide_viewport = not show_grass
        _g.hide_render = not show_grass

    # 无限地面（白模 + 草地；宇宙/海洋隐藏）
    plane = _ensure_infinite_ground(scene)
    show_ground = scene_id in ("white", "forest")
    if show_ground:
        if scene_id == "forest" and _ground is not None and _ground.active_material is not None:
            plane.data.materials.clear()
            plane.data.materials.append(_ground.active_material)
        else:
            plane.data.materials.clear()
            plane.data.materials.append(_plain_ground_material())
        plane.hide_viewport = False
        plane.hide_render = False
    else:
        plane.hide_viewport = True
        plane.hide_render = True

    # 顶视相机：草地（forest）环境要更高一点；环境切换后按当前 bounds 重新取景
    try:
        scene["current_env"] = scene_id
        _bounds = rx.receiver.bounds
        if _bounds is not None:
            _vals = rx._bounds_values(_bounds)
            if _vals is not None:
                _cam = rx._table_camera(scene, *_vals)
                if rx.camera_mode == "stage":
                    scene.camera = _cam
    except Exception as exc:  # noqa: BLE001
        print(f"[env] 顶视相机调整失败: {exc}", flush=True)

    print(f"[env] 已切换环境 -> {scene_id} ({world_name or '白模'})", flush=True)


def _remember_world(world):
    """第一次见到某个 world 时，记下它的基准亮度 / Mapping 基准旋转。"""
    if world is None or not world.use_nodes or world.node_tree is None:
        return
    if world.name in _WORLD_STATE:
        return
    nt = world.node_tree
    bg = next((n for n in nt.nodes if n.type == "BACKGROUND"), None)
    mp = next((n for n in nt.nodes if n.type == "MAPPING"), None)
    _WORLD_STATE[world.name] = {
        "strength": bg.inputs["Strength"].default_value if bg is not None else 1.0,
        "rot": tuple(mp.inputs["Rotation"].default_value) if mp is not None else None,
    }


def _apply_world_lighting(scene):
    """把当前的 _AMBIENT_FACTOR / _WORLD_YAW_DEG 应用到 scene.world。"""
    import bpy
    world = scene.world
    if world is not None and world.use_nodes and world.node_tree is not None:
        st = _WORLD_STATE.get(world.name, {})
        nt = world.node_tree
        bg = next((n for n in nt.nodes if n.type == "BACKGROUND"), None)
        if bg is not None and "strength" in st:
            bg.inputs["Strength"].default_value = st["strength"] * _AMBIENT_FACTOR
        mp = next((n for n in nt.nodes if n.type == "MAPPING"), None)
        if mp is not None and st.get("rot") is not None:
            # 天空/太阳不再跟地球仪转 —— 地球仪现在转的是「舞台相机的观察角度」
            mp.inputs["Rotation"].default_value = st["rot"]
    sun = bpy.data.objects.get("白模补光")
    if sun is not None and sun.type == "LIGHT":
        sun.data.energy = 2.5 * _AMBIENT_FACTOR


def _apply_ambient(cmd):
    global _AMBIENT_FACTOR
    import bpy
    import blender_pose_receiver as rx  # noqa: E402
    scene = bpy.data.scenes.get(rx.LIVE_SCENE)
    if scene is None:
        return
    try:
        s = float(cmd.get("strength", 1.0))
    except (TypeError, ValueError):
        s = 1.0
    _AMBIENT_FACTOR = max(0.05, min(2.0, s))
    _apply_world_lighting(scene)
    print(f"[ambient] strength -> {_AMBIENT_FACTOR:.2f}", flush=True)


def _apply_world_rotate(cmd):
    global _WORLD_YAW_DEG, _WORLD_TILT_DEG
    import bpy
    import blender_pose_receiver as rx  # noqa: E402
    scene = bpy.data.scenes.get(rx.LIVE_SCENE)
    if scene is None:
        return
    try:
        _WORLD_YAW_DEG = float(cmd.get("yaw", 0.0))
        _WORLD_TILT_DEG = float(cmd.get("tilt", 0.0))
    except (TypeError, ValueError):
        return
    # 地球仪 = 转「舞台（顶视）相机的观察角度」：绕场景中心轨道 (yaw 方位 / tilt 俯仰)
    try:
        scene["stage_orbit_yaw"] = _WORLD_YAW_DEG
        scene["stage_orbit_pitch"] = _WORLD_TILT_DEG
    except Exception:  # noqa: BLE001
        pass
    _refresh_stage_camera(scene)
    _apply_world_lighting(scene)


def _refresh_stage_camera(scene):
    """按当前 stage_orbit_yaw / stage_orbit_pitch 重新摆一下顶视相机。"""
    import blender_pose_receiver as rx  # noqa: E402
    try:
        bounds = rx.receiver.bounds
        if bounds is None:
            return
        vals = rx._bounds_values(bounds)
        if vals is None:
            return
        cam = rx._table_camera(scene, *vals)
        if rx.camera_mode == "stage":
            scene.camera = cam
    except Exception as exc:  # noqa: BLE001
        print(f"[stage] 视角刷新失败: {exc}", flush=True)


def _append_grass(scene, file):
    """从草地场景 .blend 追加「大地面 + 草丛」到实时追踪场景。"""
    import bpy
    filepath = os.path.join(ENV_DIR, file)
    try:
        with bpy.data.libraries.load(filepath, link=False) as (data_from, data_to):
            data_to.objects = [n for n in data_from.objects if n.startswith("操作台草丛") or n == "操作台面"]
        for obj in data_to.objects:
            if obj.name.startswith("操作台面"):
                obj.name = "草地地面"  # 大地面，改名避免和现有小台面冲突
            if obj.name == "草地地面" or obj.name.startswith("操作台草丛"):
                obj.location.z += GRASS_Z_SHIFT  # 抬到 z≈0，和方块活动层对齐
            if obj.name not in scene.collection.objects:
                scene.collection.objects.link(obj)
        print(f"[env] 追加草地物体 {len(data_to.objects)} 个", flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[env] 追加草地失败: {exc}", flush=True)


def _ensure_infinite_ground(scene):
    """创建一块 300m × 300m 的无限感地面（替代操作台/边界）。"""
    import bpy
    plane = scene.objects.get(INFINITE_GROUND_NAME)
    if plane is not None:
        return plane
    S = INFINITE_GROUND_SIZE
    mesh = bpy.data.meshes.new(INFINITE_GROUND_NAME)
    mesh.from_pydata([(-S, -S, 0.0), (S, -S, 0.0), (S, S, 0.0), (-S, S, 0.0)], [], [(0, 1, 2, 3)])
    mesh.update()
    uv = mesh.uv_layers.new(name="UVMap")
    for loop in mesh.loops:
        v = mesh.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (v.x / GRASS_METERS_PER_TILE, v.y / GRASS_METERS_PER_TILE)
    plane = bpy.data.objects.new(INFINITE_GROUND_NAME, mesh)
    scene.collection.objects.link(plane)
    print(f"[env] 无限地面已创建 {S * 2:.0f}m", flush=True)
    return plane


def _plain_ground_material():
    """白模用的素色地面材质。"""
    import bpy
    mat = bpy.data.materials.get("无限地面_白模材质")
    if mat is None:
        mat = bpy.data.materials.new("无限地面_白模材质")
        mat.use_nodes = True
    bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is not None:
        # 柔和的蓝灰色，比纯灰更有质感
        bsdf.inputs["Base Color"].default_value = (0.62, 0.68, 0.75, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.85
    return mat


def _fix_grass_texture():
    """把草地贴图从队友机器旧路径重指到本地 stage_grass.png。"""
    import bpy
    local = os.path.join(ENV_DIR, "stage_grass.png")
    if not os.path.isfile(local):
        print(f"[env] 本地草地贴图不存在 -> {local}", flush=True)
        return
    for img in bpy.data.images:
        path = (img.filepath or "").replace("\\", "/")
        name = img.name or ""
        if not (name.startswith("stage_grass") or "stage_grass" in path):
            continue
        try:
            img.filepath = local
            img.reload()
            print(f"[env] 草地贴图已重指 {name} -> {local}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[env] 草地贴图重载失败: {exc}", flush=True)


def _apply_clear(cmd):
    """主线程：删除三个角色方块上的所有素材模型（占位 + STL），只保留背景/道具/跟踪根。"""
    import bpy
    import blender_pose_receiver as rx  # noqa: E402

    scene = bpy.data.scenes.get(rx.LIVE_SCENE)
    if scene is None:
        print("[clear] 找不到场景", flush=True)
        return

    removed = 0
    for _role, ship_obj, _slot in rx.tracked_ships(scene):
        for child in list(ship_obj.children):
            if child.type == "MESH":
                bpy.data.objects.remove(child, do_unlink=True)
                removed += 1
    print(f"[clear] 已删除 {removed} 个素材模型", flush=True)


def _process_commands():
    try:
        while True:
            cmd = COMMANDS.get_nowait()
            if cmd.get("type") == "bind":
                _apply_bind(cmd)
            elif cmd.get("type") == "environment":
                _apply_environment(cmd)
            elif cmd.get("type") == "clear":
                _apply_clear(cmd)
            elif cmd.get("type") == "ambient":
                _apply_ambient(cmd)
            elif cmd.get("type") == "world-rotate":
                _apply_world_rotate(cmd)
    except queue.Empty:
        pass
    return 0.1


def start(host="127.0.0.1", port=8751):
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    import bpy
    if not bpy.app.timers.is_registered(_process_commands):
        bpy.app.timers.register(_process_commands, first_interval=0.1, persistent=True)
    _fix_grass_texture()
    print(f"[blender_control] http://{host}:{port} (rotate / camera-model / light-model / bind)", flush=True)
    return server
