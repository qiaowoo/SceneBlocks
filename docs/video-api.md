# AI 视频生成接口

片场包含故事描述、浏览器语音输入、画幅和时长选择，以及导出生成请求的入口。网页录制素材回传及 Seedance 视频生成须完整联调，接口代码与前端状态保留在仓库中。

## 前端请求

在生成设置中填写项目后端地址。网页向配置地址发送 JSON POST 请求，包含当前录制会话、故事描述以及画幅与时长，例如：

```json
{
  "version": 1,
  "prompt": "小火箭缓缓升空",
  "aspect_ratio": "16:9",
  "duration_seconds": 5,
  "recording": {
    "id": "example",
    "source": "film",
    "source_label": "俯视",
    "duration_seconds": 5,
    "media_url": null
  }
}
```

真实视频生成需要录制素材 URL。服务端负责保管外部 API 密钥，提交并轮询生成任务，返回：

```json
{"video_url":"https://example.com/generated.mp4"}
```

后端 `live/backend/main.py` 提供 `/api/take/start`、`/api/take/stop`、`/api/voice`、`/api/render` 与 `/api/render/{job_id}` 等编排接口。当前画面录制、素材上传与 Seedance 成片尚需完整接入，网页可导出请求 JSON。Tripo 模型接口 `/api/model` 已实现请求和轮询流程，服务密钥在部署环境中配置。

浏览器语音输入依赖 SpeechRecognition 和本地麦克风授权。
