# 咕噜摆摆 GULUBAI / SceneBlocks

让孩子像搭积木一样拍电影。

咕噜摆摆是面向零三维基础创作者的口袋片场。孩子在浏览器里选择片场和角色，拖动积木与机位完成构图，拍下多个分镜，再用文字或语音描述故事，把分镜交给 AI 生成短片。产品同时服务美育：同一只小恐龙，平视显得友善，低机位向上拍就会显得巨大。恐龙没有变大，是镜头变了。

当前仓库提交的是 BayHack 现场完成的可运行浏览器原型。评委可以按下面的步骤在本机打开完整交互流程。

## 核心功能

- **四种片场**：白模、月球、恐龙森林、海底。
- **内置角色与道具**：火箭、小恐龙、潜水艇、汽车、宇航员、卫星、月球车、土星等。
- **搭景与取景**：拖动角色、额外物体和虚拟机位；搭景模式看摆放，取景模式看当前构图。
- **灵感库**：按类别浏览、搜索、替换模型；支持导入本地 GLB / GLTF。
- **分镜**：保存当前机位与角色姿态，回放、恢复或删除分镜。
- **实体摄像头预览**：通过浏览器调用电脑或外接摄像头，便于现场对照实物。
- **AI 视频请求**：支持文字或语音描述、16:9 / 9:16 / 1:1、5 秒或 10 秒；可提交到自建后端，也可导出请求 JSON。

## 当前实现边界

请按实际能力验收，不要把规划功能当成已经完成：

- 场景目前是浏览器 SVG 原型，不是 WebGL / Three.js 实时三维片场。
- 实体摄像头目前用于预览和积木扫描入口；ArUco 姿态跟踪尚未把积木运动实时映射到虚拟场景。界面中的「模拟积木 2/2」表示当前演示使用软件内的角色与机位。
- GLB / GLTF 可以导入和下载，尚未在片场中完成真实三维放置。
- 仓库不包含可用的模型服务密钥，也没有默认视频生成后端。没有后端时，仍可走完搭景、取景、分镜，并导出 `sceneblocks-video-request.json`。
- 分镜保存在当前页面内存中，刷新后不会恢复。

硬件方向是「已有电脑 + 普通摄像头 + 带标记的积木」，不依赖定制电路板。完整电路原理图不适用于当前原型；现场演示以电脑、摄像头和浏览器工作台为准。

## 目录结构

```text
README.md                 项目介绍与运行步骤
README.en.md              英文简介
LICENSE                   MIT License
cover.jpg                 项目封面
deck.pdf                  路演文稿
index.html                页面入口
viewport.js / .css        实体摄像头预览
assets.js / .css          灵感库、模型替换、文件导入
creator.js / .css         故事描述、视频请求与结果展示
ui-handoff.js / .css      摄像头来源与主画面交接
capsule-shell.js          胶囊交互反馈
capsule-theme.css         全局视觉主题
miniature.css             片场布局
mechanical-feedback.css   机械交互反馈
branding/                 标志、封面素材、场景与模型图
docs/                     产品定位、导演课、验收计划、视频接口、来源说明
vendor/capsule-club-ui/   第三方胶囊交互组件（MIT）
```

## 运行环境

- Windows、macOS 或 Linux
- Python 3.8 及以上，仅用于启动本地静态服务器
- Chrome、Edge 或其他支持 ES Module 的现代浏览器
- 摄像头预览需要 localhost 或 HTTPS，并授予浏览器摄像头权限
- 语音输入依赖浏览器 SpeechRecognition，中文识别受浏览器和网络影响
- 不需要 Node.js，没有构建步骤，也不需要安装第三方 Python 包

## 运行步骤

1. 克隆本仓库，进入仓库根目录。
2. 启动本地静态服务器：

```bash
python -m http.server 8176 --bind 127.0.0.1
```

3. 用浏览器打开 [http://127.0.0.1:8176/index.html](http://127.0.0.1:8176/index.html)。
4. 选择片场，打开灵感库挑选角色，拖动角色和机位调整构图。
5. 切换到取景模式查看当前镜头，保存分镜后可回放或恢复机位。
6. 如需摄像头画面，点击开启摄像头并允许浏览器授权。
7. 打开 AI 视频创作面板，输入或说出故事。若已部署后端，在「生成设置」中填写接口地址；否则导出生成素材。

Windows 也可在仓库根目录执行：

```powershell
py -m http.server 8176 --bind 127.0.0.1
```

不要直接用 `file://` 打开页面来验收摄像头。摄像头和部分浏览器能力需要安全上下文。

## 外部服务与配置

视频面板向配置的地址发送 JSON `POST`。前端不保存模型服务密钥。后端需要保管密钥、把分镜参考图交给模型服务，并返回：

```json
{"video_url":"https://example.com/generated.mp4"}
```

请求与响应约定见 [docs/video-api.md](docs/video-api.md)。示例配置只包含接口地址，不含真实密钥、密码或受限数据。

未连接后端时，原型仍可完整演示搭景、取景和分镜；AI 成片步骤会提示导出请求文件。

## 开发记录

- 开赛时间：2026-12-18 12:00（北京时间）。
- 本仓库 Git 历史从 2026-12-18 开始，记录产品定位、交互原型、片场流程、视觉主题和现场迭代。
- 赛前没有把既有完整产品代码带入本仓库。现场使用了通用浏览器能力、Python 静态服务器，以及下列第三方组件与素材。

## 来源与授权

详见 [docs/sources.md](docs/sources.md)。摘要如下：

- 项目代码以 MIT License 发布，见 [LICENSE](LICENSE)。
- `vendor/capsule-club-ui/` 来自 [capsule-club-ui](https://github.com/finktheartist/capsule-club-ui)，MIT License，版权归 Justin Fink。
- 页面字体使用 Google Fonts 的 Fredoka。
- 部分品牌图、场景图和模型缩略图在开发过程中借助 AI 图像工具生成，再由团队筛选和接入界面。
- 摄像头、语音识别和本地文件导入使用浏览器标准接口。

## 文档

- [docs/product.md](docs/product.md)：产品定位与使用场景
- [docs/director.md](docs/director.md)：导演大师课「小恐龙变巨兽」
- [docs/mvp.md](docs/mvp.md)：双积木原型验收计划
- [docs/video-api.md](docs/video-api.md)：AI 视频接口约定
- [docs/project-status.md](docs/project-status.md)：实现进度与限制
- [docs/sources.md](docs/sources.md)：第三方来源与授权

## 许可证

本项目采用 [MIT License](LICENSE)。第三方组件继续遵循其原许可证。
