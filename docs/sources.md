# 来源与授权

项目自身代码采用根目录 [LICENSE](../LICENSE) 的 MIT 条款。第三方组件、原始模型、贴图与外部服务仍遵循各自原始授权。

## 第三方组件与运行环境

| 名称 | 位置 / 用途 | 来源 |
| --- | --- | --- |
| Capsule Club UI | `vendor/capsule-club-ui/`，胶囊开关、抓取、投放等组件 | [Justin Fink / capsule-club-ui](https://github.com/finktheartist/capsule-club-ui)，MIT 原许可保留 |
| Fredoka | 页面标题字体，由 Google Fonts 加载 | [Google Fonts](https://fonts.google.com/specimen/Fredoka)，SIL OFL 1.1 |
| Blender | 实时片场、三维模型和环境渲染 | [Blender](https://www.blender.org/) |
| OpenCV | AprilTag 检测及姿态估算 | [OpenCV](https://opencv.org/) |
| FastAPI、Uvicorn、NumPy、Pillow 等 | 后端、识别与图像传输 | 依赖列表见 [live/requirements.txt](../live/requirements.txt)，按各项目自身条款使用 |

## 模型与素材

- `branding/` 的品牌图、场景缩略图与部分界面插画由团队现场制作或使用 AI 图像工具辅助生成。
- `assets/models/` 与 `live/blender/` 收录队伍现场使用的角色模型、实体道具 STL、Blender 场景和贴图及标记坐标。外部素材的权利仍归对应权利人，具体素材来源需由队伍根据原始文件和制作记录核对。
- `cover.jpg` 使用项目 logo `branding/gulubai-logo.png`。`deck.pdf` 使用场内设计稿。
- 现场使用 Blender、OpenCV、Python HTTP 服务及浏览器标准能力。Tripo、Seedance、OSS 等外部服务由部署方按需配置账户和使用权限。

## 开发记录与硬件

Git 提交记录始于 2026-12-18 BayHack 开赛期间。实时硬件链路由现场运行目录整理进 `live/`。硬件连接与打印文件见 [hardware.md](hardware.md)。本地配置示例使用空白密钥，真实密钥由部署环境保管。
