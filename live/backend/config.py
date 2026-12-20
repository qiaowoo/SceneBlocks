"""后端配置：从 .env 读取（OSS / Tripo / Seedance / Blender 控制端口）。"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    # OSS（已就绪）
    OSS_AK = os.getenv("OSS_AK", "")
    OSS_SK = os.getenv("OSS_SK", "")
    OSS_BUCKET = os.getenv("OSS_BUCKET", "")
    OSS_ENDPOINT = os.getenv("OSS_ENDPOINT", "https://oss-cn-beijing.aliyuncs.com")

    # 生成 / 渲染（key 后填）
    TRIPO_API_KEY = os.getenv("TRIPO_API_KEY", "")
    SEEDANCE_API_KEY = os.getenv("SEEDANCE_API_KEY", "")
    # Tripo v3 API（额度有限 → 用最便宜的 P1 低模）
    TRIPO_BASE_URL = os.getenv("TRIPO_BASE_URL", "https://openapi.tripo3d.com/v3")
    TRIPO_MODEL = os.getenv("TRIPO_MODEL", "P1-20260311")

    # Blender 控制桥（blender_control_http.py）
    BLENDER_CONTROL_URL = os.getenv("BLENDER_CONTROL_URL", "http://127.0.0.1:8751")


settings = Settings()
