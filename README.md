# 咕噜摆摆 GULUBAI / SceneBlocks

让孩子像搭积木一样拍电影。

咕噜摆摆是面向零三维基础创作者的桌面口袋片场。孩子移动带 AprilTag 的实体积木、相机和灯光道具，在浏览器中观察实时构图，选择角色与场景，体验镜头和光影如何改变故事。产品将实体搭建、影视美育与 AI 创作工作台连在一起。

![项目封面](cover.jpg)

## BayHack 现场原型

- **实体积木追踪**：顶视 USB 摄像头和侧视网络摄像头捕捉标记，通过 OpenCV 识别 AprilTag，将角色的位置和姿态传给 Blender。
- **Blender 实时片场**：浏览器显示 1280 × 720 的实时 JPEG 视频流。现场服务目标为 24 fps，实际速度受电脑性能和场景影响。
- **素材与绑定**：灵感库内有飞船、星球、小汽车、太空站、恐龙和蘑菇。将方块放入扫描框并选择素材后，后端向 Blender 发送绑定命令。
- **导演工作台**：支持白模、月球、森林和海底环境，提供镜头切换、摄像机显示、环境光和场景旋转控制。
- **AI 创作入口**：提供文字或语音故事描述、模型生成接口及视频请求导出。Tripo 文本生成模型接口已接入代码，需要自行配置服务密钥。网页录制素材回传与 Seedance 成片仍待完整联调。

现场已运行 UI、FastAPI 后端、Blender 预览和 USB 摄像头流。积木遮挡、侧视标定及方块丢失仍需实物重复验证，详见 [项目状态](docs/project-status.md)。

## 快速运行（Windows）

### 1. 准备

- Windows 64 位电脑、Python 3.12（现场使用 3.12.10）、Blender 5.x（现场使用 5.3）、Chrome 或 Edge。
- 一台顶视 USB 摄像头、一台可以输出 MJPEG 的侧视网络摄像头、带 AprilTag 36h11 的实体积木及相机、灯光道具。
- 两台摄像头应覆盖同一操作台。按 [硬件设计与装配](docs/hardware.md) 打印模型、贴码并固定设备。

### 2. 安装与启动

1. 克隆本仓库，进入 `live/`。
2. 双击 [01_一键部署.bat](live/01_一键部署.bat) 创建 Python 虚拟环境并安装依赖。
3. 打开 [config.bat](live/config.bat)，设置顶视摄像头的 `CAMERA_INDEX` 和侧视摄像头的 `SIDE_CAM_URL`，必要时填写 Blender 可执行文件路径。
4. 摄像头位置与现场布置相同时可将 `live/blender/side_plane.example.json` 复制为 `side_plane.json`。换用其它机位时，按硬件文档完成标定。
5. 双击 [02_一键启动.bat](live/02_一键启动.bat)。浏览器访问 [http://127.0.0.1:8810/](http://127.0.0.1:8810/)。
6. 在素材库中选择一个 STL 模型，将对应方块放入中央扫描框，等到真实识别后绑定。移动积木观察 Blender 画面，切换环境与取景，用实体相机和灯光道具改变构图。
7. 结束时在各个启动的 SB 服务窗口按 Ctrl+C，再关闭本次启动的 Blender 窗口。

已有现场服务占用相关端口时，先结束原服务再启动另一套。AI 模型或外部存储服务需要自行设置 `live/backend/.env`（参考 `.env.example`）；核心追踪和本地预览无需云服务密钥。

### 3. 核对服务

| 服务 | 本地地址 |
| --- | --- |
| 网页片场 | http://127.0.0.1:8810/ |
| 后端健康检查 | http://127.0.0.1:8800/health |
| 后端 API 文档 | http://127.0.0.1:8800/docs |
| Blender 预览健康检查 | http://127.0.0.1:8765/health |
| 顶视摄像头健康检查 | http://127.0.0.1:8767/health |
| 扫描识别状态 | http://127.0.0.1:8800/api/bind/scan-status |

网页由仓库根目录提供，`live/` 下的启动脚本会自动启动这个最新界面。开发时也可以单独运行 `python -m http.server 8810 --bind 127.0.0.1`，实时画面仍需要其余服务。

## 仓库结构

```text
README.md                 项目介绍与运行步骤
README.en.md              英文简介
LICENSE                   MIT License
cover.jpg                 项目封面
deck.pdf                  路演材料
index.html                浏览器工作台
assets/                   实时片场使用的 STL / GLB 模型与缩略图
branding/                 视觉素材
live/backend/             FastAPI 后端、扫描识别和配置示例
live/blender/             实时追踪、预览、Blender 工程、贴图、实体 STL 与贴码坐标
live/scripts/             本地运行脚本
docs/                     硬件设计、实现状态、验收计划、接口与来源
vendor/capsule-club-ui/   第三方胶囊交互组件
```

## 文档与材料

- [硬件设计与装配](docs/hardware.md)
- [当前实现状态](docs/project-status.md)
- [双积木验收计划](docs/mvp.md)
- [AI 视频接口](docs/video-api.md)
- [产品定位](docs/product.md)
- [导演课](docs/director.md)
- [来源与授权](docs/sources.md)
- [路演 Deck](deck.pdf)

真实服务密钥、Python 虚拟环境、现场摄像头帧、运行日志、录制素材和本机生成的标定文件均由各部署环境自行管理。

## 许可证

项目代码采用 [MIT License](LICENSE)。第三方组件与外部素材遵循各自原始授权，详见 [来源与授权](docs/sources.md)。
