"""接口数据模型（Pydantic），是前端 / Blender / AI 三方共用的契约。"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


AssetSource = Literal["preset", "ai", "gameplay"]


class Asset(BaseModel):
    id: str
    name: str
    category: str  # 交通工具 / 动物 / 人物 / 自然植物 / 建筑 / 其他道具
    source: AssetSource = "preset"
    model_stl_url: str = ""          # 绑进 Blender 的正式文件（.stl）
    thumbnail_url: str = ""          # rendered_image_url
    preview_glb_url: str = ""        # 可选，网页预览
    scale: float = 1.0


class BlockSlot(BaseModel):
    id: str
    name: str
    tag_range: str  # 例如 "0-5"
    role: str       # ship / ship_c / ship_b / cam_01 / spot_02
    fixed: bool = False  # 道具固定功能，不参与素材绑定


class Binding(BaseModel):
    id: str
    session_id: str
    block_slot_id: str
    asset_id: str


class Scene(BaseModel):
    id: str
    name: str
    blender_collection: str  # 例如 "env_white" / "env_moon" / "env_forest" / "env_sea"


class Session(BaseModel):
    id: str
    scene_id: str = "white"
    status: str = "idle"
    bindings: list[Binding] = []


class Take(BaseModel):
    id: str
    session_id: str
    source: str                     # 录制摄像头：blender（虚拟）/ external / network
    duration_seconds: float
    white_model_video_url: str = "" # OSS 直链
    pose_jsonl_url: str = ""
    voice_text: str = ""


class GenerateRequest(BaseModel):
    prompt: str
    format: str = "stl"             # 主路径 A：Tripo 直接出 STL


class GenerateJob(BaseModel):
    id: str
    prompt: str
    status: Literal["pending", "running", "success", "failed"] = "pending"
    asset_id: Optional[str] = None
    error: Optional[str] = None


class RenderRequest(BaseModel):
    take_id: str
    prompt: str                     # 语音提示词
    video_url: str                  # 白模视频 OSS 直链
    environment: str                # 环境（white/moon/forest/sea）


class RenderJob(BaseModel):
    id: str
    take_id: str
    status: Literal["pending", "running", "success", "failed"] = "pending"
    result_video_url: Optional[str] = None
    error: Optional[str] = None


class BindRequest(BaseModel):
    asset_id: str
    block_slot_id: Optional[str] = None  # 为空时走「识别框识别」自动确定槽位
    size: Optional[str] = None  # 模型大小预设：small / medium / large
