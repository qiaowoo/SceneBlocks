# AI 视频生成接入

网页的「AI 生成视频」面板将语音识别结果或手动输入的故事描述、视频比例、时长以及当前分镜提交给项目后端。模型供应商尚未选定，当前不会生成模拟的 AI 视频结果。

## 前端请求约定

在面板的「更多设置」中填写后端 HTTP/HTTPS 地址。网页以 `POST` 和 `Content-Type: application/json` 发送以下结构：

```json
{
  "version": 1,
  "prompt": "小火箭缓缓升空",
  "aspect_ratio": "16:9",
  "duration_seconds": 5,
  "references": [
    {
      "index": 1,
      "scene": "moon",
      "white_model": false,
      "camera": {"x": 268, "y": 392},
      "character": {"x": 547, "y": 231},
      "image_svg": "<svg>...</svg>"
    }
  ]
}
```

后端负责把 SVG 转换为供应商支持的参考图片格式、保管 API 密钥、提交生成任务、轮询任务并返回可访问的视频地址。首次接入可采用同步 HTTP 响应，前端等待上限为 240 秒：

```json
{"video_url":"https://example.com/generated.mp4"}
```

失败时返回合适的 HTTP 状态码或 `{"error":"错误说明"}`。跨域部署时，后端须允许工作台网页的来源访问。不要在前端存储模型服务的 API 密钥。

## 开发预览

- 使用 localhost 或 HTTPS 打开 `index.html`；真实摄像头需浏览器授权。
- 语音输入使用浏览器 SpeechRecognition（中文 zh-CN），支持情况受浏览器和网络影响。
- 没有后端时，仍可在「更多设置」中使用「导出生成素材」获取相同的 JSON 请求。
- 现在的虚拟视图沿用 SVG 原型：俯拍显示摆放场景，取景显示模拟的可旋转、可缩放摄影机预览；尚未接入真实三维渲染引擎和积木跟踪数据。
