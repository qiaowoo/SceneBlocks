#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SceneBlocks 后端骨架。

现在只搭「结构 + 契约」，AI 生成(Tripo) / 渲染(Seedance) / Blender 命令这些
真实调用等 API key 和联调阶段再补；目前返回占位结果，方便前端先对接。
"""

from __future__ import annotations

import time
import uuid
import json
import os
import urllib.request
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from config import settings
from schemas import (
    Asset, BindRequest, Binding, BlockSlot, GenerateJob, GenerateRequest,
    RenderJob, RenderRequest, Scene, Session, Take,
)


ASSET_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "assets", "models"))
_ASSET_STL_FILES = {
    "planet_stl": "星球.stl",
    "ship_stl": "飞船.stl",
    "space_station": "太空站.stl",
    "car": "小汽车.stl",
    "dino": "恐龙.stl",
    "mushroom": "蘑菇.stl",
}


def _asset_stl_path(asset_id: str) -> str:
    fname = _ASSET_STL_FILES.get(asset_id)
    return os.path.join(ASSET_DIR, fname) if fname else ""


app = FastAPI(title="SceneBlocks Backend", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


# ---------- 内存存储（demo，后续换 SQLite/DB） ----------
scenes: dict[str, Scene] = {
    "white": Scene(id="white", name="白模", blender_collection="env_white"),
    "moon": Scene(id="moon", name="月球", blender_collection="env_moon"),
    "forest": Scene(id="forest", name="森林", blender_collection="env_forest"),
    "sea": Scene(id="sea", name="海洋", blender_collection="env_sea"),
}

block_slots: dict[str, BlockSlot] = {
    "ship": BlockSlot(id="ship", name="方块1", tag_range="0-5", role="ship"),
    "ship_c": BlockSlot(id="ship_c", name="方块5", tag_range="24-29", role="ship_c"),
    "ship_b": BlockSlot(id="ship_b", name="方块6", tag_range="30-35", role="ship_b"),
    "cam_01": BlockSlot(id="cam_01", name="摄像机01", tag_range="300-303", role="cam_01", fixed=True),
    "spot_02": BlockSlot(id="spot_02", name="聚光灯02", tag_range="354-357", role="spot_02", fixed=True),
}

# 预置素材（demo 占位；真实模型后面进资产库）
_MODEL_BASE = "http://127.0.0.1:8810/assets/models/"
assets: dict[str, Asset] = {
    "planet_stl": Asset(
        id="planet_stl", name="星球", category="其他道具", source="preset",
        model_stl_url=_MODEL_BASE + "星球.stl",
    ),
    "ship_stl": Asset(
        id="ship_stl", name="飞船", category="交通工具", source="preset",
        model_stl_url=_MODEL_BASE + "飞船.stl",
    ),
    "space_station": Asset(
        id="space_station", name="太空站", category="建筑", source="preset",
        model_stl_url=_MODEL_BASE + "太空站.stl",
    ),
    "car": Asset(
        id="car", name="小汽车", category="交通工具", source="preset",
        model_stl_url=_MODEL_BASE + "小汽车.stl",
    ),
    "dino": Asset(
        id="dino", name="恐龙", category="动物", source="preset",
        model_stl_url=_MODEL_BASE + "恐龙.stl",
    ),
    "mushroom": Asset(
        id="mushroom", name="蘑菇", category="自然植物", source="preset",
        model_stl_url=_MODEL_BASE + "蘑菇.stl",
    ),
}

sessions: dict[str, Session] = {}
bindings: dict[str, Binding] = {}
takes: dict[str, Take] = {}
generate_jobs: dict[str, GenerateJob] = {}
render_jobs: dict[str, RenderJob] = {}


# ---------- 健康检查 ----------
@app.get("/health")
def health():
    return {
        "ok": True,
        "service": "sceneblocks-backend",
        "blender_control": settings.BLENDER_CONTROL_URL,
        "oss_bucket": settings.OSS_BUCKET,
        "has_tripo_key": bool(settings.TRIPO_API_KEY),
        "has_seedance_key": bool(settings.SEEDANCE_API_KEY),
    }


# ---------- 素材库 ----------
@app.get("/api/assets")
def list_assets(category: Optional[str] = None):
    items = list(assets.values())
    if category and category != "全部":
        items = [a for a in items if a.category == category]
    return {"assets": items}


@app.post("/api/assets")
def register_asset(asset: Asset):
    assets[asset.id] = asset
    return {"asset": asset}


@app.get("/api/assets/random")
def random_asset(category: Optional[str] = None):
    """趣味玩法：随机抽一个已有素材。"""
    import random
    items = list(assets.values())
    if category and category != "全部":
        items = [a for a in items if a.category == category]
    if not items:
        return {"asset": None}
    return {"asset": random.choice(items)}


# ---------- AI 创作（Tripo：文本 -> STL） ----------
@app.post("/api/assets/generate")
def generate_asset(req: GenerateRequest):
    """TODO: 调 Tripo /generation/text-to-model → 轮询 → 下载 STL → 入资产库。"""
    job = GenerateJob(id=_id("gen"), prompt=req.prompt, status="running")
    generate_jobs[job.id] = job
    # 占位：真实实现成功后会创建 Asset 并回填 asset_id
    return {"job_id": job.id}


@app.get("/api/assets/generate/{job_id}")
def get_generate_job(job_id: str):
    job = generate_jobs.get(job_id)
    if not job:
        return {"error": "not found"}
    return {"job": job}


# ---------- AI 创作：Tripo v3 文本→模型（UI 的 /api/model，同步等结果） ----------
def _tripo_json(method: str, url: str, body: Optional[dict] = None, timeout: int = 30) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {settings.TRIPO_API_KEY}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


@app.post("/api/model")
def generate_model(payload: dict):
    """UI「AI 创作」：POST {prompt} → 等 Tripo 生成完 → {model_url}。

    额度有限：用最便宜的 P1 低模（P1-20260311），不出贴图（texture/pbr=false）。
    """
    prompt = (payload.get("prompt") or "").strip()
    if not prompt:
        return {"error": "prompt required"}
    if not settings.TRIPO_API_KEY:
        return {"error": "TRIPO_API_KEY not configured"}
    try:
        created = _tripo_json("POST", settings.TRIPO_BASE_URL + "/generation/text-to-model", {
            "prompt": prompt,
            "model": settings.TRIPO_MODEL,
            "texture": False,
            "pbr": False,
        })
    except Exception as exc:  # noqa: BLE001
        return {"error": f"tripo create failed: {exc}"}
    tid = (created.get("data") or {}).get("task_id")
    if not tid:
        return {"error": f"tripo create: {created}"}

    deadline = time.time() + 210  # UI 端 AbortSignal.timeout(240000)
    while time.time() < deadline:
        time.sleep(2)
        try:
            got = _tripo_json("GET", settings.TRIPO_BASE_URL + f"/tasks/{tid}")
        except Exception:  # noqa: BLE001
            continue
        d = got.get("data") or {}
        st = d.get("status")
        if st == "success":
            out = d.get("output") or {}
            url = out.get("model_url") or out.get("model")
            if not url:
                return {"error": "tripo success but no model_url", "task_id": tid}
            return {"model_url": url, "rendered_image_url": out.get("rendered_image_url"), "task_id": tid}
        if st in ("failed", "cancelled", "banned", "expired"):
            return {"error": f"tripo task {st}", "task_id": tid}
    return {"error": "tripo timeout", "task_id": tid}


# ---------- 场景 / 环境（Blender 集合切换） ----------
@app.get("/api/scenes")
def list_scenes():
    return {"scenes": list(scenes.values())}


@app.post("/api/scenes/active")
def set_scene(payload: dict):
    scene_id = payload.get("scene_id")
    if scene_id not in scenes:
        return {"error": "unknown scene"}
    # 调 Blender 控制桥 /environment：切换背景世界（天空 HDRI）
    try:
        req = urllib.request.Request(
            settings.BLENDER_CONTROL_URL + "/environment",
            data=json.dumps({"scene": scene_id}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=30).read()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"blender environment failed: {exc}"}
    return {"active_scene": scenes[scene_id]}


@app.post("/api/camera/active")
def set_camera_mode(payload: dict):
    """切换 Blender 当前使用的虚拟镜头：stage(45°俯视) / prop(摄像机01) / film(虚拟摄影机)。"""
    mode = payload.get("mode") or payload.get("camera") or payload.get("id")
    if mode not in ("stage", "prop", "film"):
        return {"error": "unknown camera mode"}
    try:
        req = urllib.request.Request(
            settings.BLENDER_CONTROL_URL + "/camera-mode",
            data=json.dumps({"mode": mode}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"blender camera mode failed: {exc}"}
    return {"camera_mode": mode}


@app.post("/api/camera-model")
def set_camera_model_visibility(payload: dict):
    """显示/隐藏 Blender 里的虚拟摄像头模型（摄像机01 + 视锥），不影响镜头相机本身。"""
    visible = bool(payload.get("visible", True))
    try:
        req = urllib.request.Request(
            settings.BLENDER_CONTROL_URL + "/camera-model",
            data=json.dumps({"visible": visible}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"blender camera model toggle failed: {exc}"}
    return {"ok": True, "visible": visible}


@app.post("/api/light/ambient")
def set_ambient(payload: dict):
    """环境光滑块：把 strength (0.25~1.0) 发给 Blender 调世界环境光。"""
    try:
        req = urllib.request.Request(
            settings.BLENDER_CONTROL_URL + "/ambient",
            data=json.dumps({"strength": payload.get("strength", 1.0)}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"blender ambient failed: {exc}"}
    return {"ok": True, "strength": payload.get("strength", 1.0)}


@app.post("/api/environment/rotate")
def set_environment_rotate(payload: dict):
    """地球仪：旋转背景（世界 Mapping 的 yaw / tilt）。"""
    try:
        req = urllib.request.Request(
            settings.BLENDER_CONTROL_URL + "/world-rotate",
            data=json.dumps({
                "yaw": payload.get("yaw", 0.0),
                "tilt": payload.get("tilt", 0.0),
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"blender world-rotate failed: {exc}"}
    return {"ok": True}


@app.post("/api/models/clear")
def clear_models():
    """一键清除场上的所有模型：调 Blender 控制桥 /clear。"""
    try:
        req = urllib.request.Request(
            settings.BLENDER_CONTROL_URL + "/clear",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"blender clear failed: {exc}"}
    return {"ok": True}


# ---------- 会话 ----------
@app.post("/api/session")
def create_session():
    s = Session(id=_id("session"))
    sessions[s.id] = s
    return {"session": s}


# ---------- 绑定（识别框自动识别） ----------
@app.post("/api/bind")
def bind_asset(req: BindRequest):
    """绑定素材到方块槽位，并让 Blender 把 STL 加载到对应跟踪根。"""
    if req.asset_id not in assets:
        return {"error": "unknown asset"}
    slot_id = req.block_slot_id or "ship"  # 占位：识别结果替换这里
    if slot_id not in block_slots:
        return {"error": "unknown slot"}
    stl_path = _asset_stl_path(req.asset_id)
    if not stl_path or not os.path.isfile(stl_path):
        return {"error": "no local stl for asset"}
    role = block_slots[slot_id].role
    # 调 Blender 控制桥 /bind，把 STL 挂到跟踪根
    try:
        req_ = urllib.request.Request(
            settings.BLENDER_CONTROL_URL + "/bind",
            data=json.dumps({"role": role, "stl_path": stl_path, "size": req.size or "medium"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        urllib.request.urlopen(req_, timeout=30).read()
    except Exception as exc:  # noqa: BLE001
        return {"error": f"blender bind failed: {exc}"}
    b = Binding(id=_id("bind"), session_id="demo", block_slot_id=slot_id, asset_id=req.asset_id)
    bindings[b.id] = b
    return {"binding": b, "role": role, "stl_path": stl_path}


@app.post("/api/bind/recognize")
def recognize_slot():
    """TODO: 识别桥「识别框区域过滤」，返回框内方块对应的槽位。"""
    return {"block_slot_id": "ship"}  # 占位


@app.get("/api/bind/scan-status")
def scan_status():
    """读取扫描识别器写出的最新结果（/tmp/sceneblocks_scan.json）。"""
    scan_file = os.environ.get("SCAN_FILE") or os.path.join(os.environ.get("SCENEBLOCKS_RUNTIME_DIR") or ("/tmp" if os.path.isdir("/tmp") else __import__("tempfile").gettempdir()), "sceneblocks_scan.json")
    try:
        with open(scan_file, encoding="utf-8") as f:
            data = json.load(f)
        if time.time() - float(data.get("ts", 0)) < 3.0:
            return {
                "blockId": data.get("blockId"),
                "blockName": data.get("blockName"),
                "tags": data.get("tags", []),
                "detected": data.get("detected", []),
                "region": data.get("region", []),
            }
    except (OSError, ValueError, TypeError):
        pass
    return {"blockId": None, "blockName": None, "tags": [], "detected": [], "region": []}


# ---------- 录制 ----------
@app.post("/api/take/start")
def take_start(payload: dict):
    """TODO: 通知 Blender 开始渲染录制；返回 take_id。"""
    take = Take(id=_id("take"), session_id="demo", source=payload.get("source", "blender"), duration_seconds=0)
    takes[take.id] = take
    return {"take_id": take.id}


@app.post("/api/take/stop")
def take_stop(payload: dict):
    """TODO: Blender 结束录制，拿 mp4 → 上传 OSS → 回填 white_model_video_url。"""
    take_id = payload.get("take_id")
    take = takes.get(take_id)
    if not take:
        return {"error": "unknown take"}
    take.duration_seconds = payload.get("duration_seconds", 0)
    return {"take": take}


@app.post("/api/voice")
def set_voice(payload: dict):
    take_id = payload.get("take_id")
    take = takes.get(take_id)
    if take:
        take.voice_text = payload.get("text", "")
    return {"ok": True}


# ---------- AI 视频渲染（Seedance 2.5） ----------
@app.post("/api/render")
def render(req: RenderRequest):
    """TODO: 白模视频 OSS 直链 + prompt + environment → Seedance 2.5 → 轮询成片。"""
    job = RenderJob(id=_id("render"), take_id=req.take_id, status="running")
    render_jobs[job.id] = job
    return {"job_id": job.id}


@app.get("/api/render/{job_id}")
def get_render_job(job_id: str):
    job = render_jobs.get(job_id)
    if not job:
        return {"error": "not found"}
    return {"job": job}


# ---------- 实时事件（前端把录制/环境光/晃动/位姿推给后端） ----------
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    try:
        while True:
            msg = await ws.receive_json()
            kind = msg.get("type")
            # TODO: 这里把 recording / ambient-light / block-shaken / pose 转成后端动作
            await ws.send_json({"ok": True, "echo": kind})
    except WebSocketDisconnect:
        pass


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8800, reload=True)
