# 来源与授权

本文说明咕噜摆摆 / SceneBlocks 使用的第三方组件、素材、模型接口和 AI 工具。项目自身代码以根目录 [LICENSE](../LICENSE) 的 MIT 条款发布。第三方材料继续遵循原许可证，不因收入本仓库而改授。

## 开源组件

| 名称 | 位置 | 许可证 | 说明 |
| --- | --- | --- | --- |
| Capsule Club UI | `vendor/capsule-club-ui/` | MIT | 作者 Justin Fink（finktheartist）。来源：https://github.com/finktheartist/capsule-club-ui 。组件用于胶囊开关、抓取、投放、装填和发射等交互。原许可证文本保留在 `vendor/capsule-club-ui/LICENSE`。 |
| Fredoka | 页面通过 Google Fonts 加载 | SIL Open Font License 1.1 | 用于界面标题字体。字体文件不随仓库分发。 |

## 浏览器与运行环境

- 页面运行在现代浏览器中，使用 DOM、SVG、ES Module、`getUserMedia`、SpeechRecognition 和本地文件读取等标准能力。
- 本地预览使用 Python 标准库 `http.server`，无额外 Python 依赖。
- 项目不捆绑商业三维引擎，也不在前端保存模型服务密钥。

## 模型、数据与外部服务

- AI 视频生成依赖队伍自行部署的后端。当前仓库只约定请求/响应 JSON，见 [video-api.md](video-api.md)。
- 文字生成 3D 模型的接口同样只预留配置，默认不连接任何供应商。
- 仓库、示例配置和文档中不含 API Key、Token、密码或受限数据。

## 素材与 AI 工具

- `branding/` 中的标志、场景图、模型缩略图和部分界面插画，由团队在开发中使用 AI 图像工具生成或辅助生成，再筛选、裁切并接入产品。
- 路演封面 `cover.jpg` 与 `deck.pdf` 使用同一套现场视觉稿。
- 演示视频如使用上述界面与素材，权利来源与本仓库一致。

## 硬件

当前原型使用通用电脑和普通摄像头，不包含定制 PCB、自制电路或第三方硬件设计文件。带标记积木与 ArUco 跟踪属于产品方案和验收计划，见 [product.md](product.md) 与 [mvp.md](mvp.md)。现场可运行版本以软件片场和摄像头预览为准。

## 开发记录

Git 提交历史从 2026-12-18 BayHack 开赛后开始。请结合提交记录核验现场新增工作。赛前准备限于通用编程能力、公开文档和对开源组件的了解，没有把既有完整产品代码导入本仓库。
