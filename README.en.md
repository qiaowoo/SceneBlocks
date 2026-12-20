# GULUBAI / SceneBlocks

Let children make films the way they build with blocks.

GULUBAI is a pocket film studio for creators with no 3D background. In the browser, users pick a set and characters, drag blocks and a camera to frame shots, save storyboards, then describe the story in text or speech and send the shots to an AI video backend.

This repository is the runnable BayHack prototype. The current scene is an SVG studio, not a full WebGL engine. Webcam support is a live preview. Marker tracking is not yet mapping physical blocks onto the virtual set. The repo contains no model API keys and no default video backend.

## Run

Requirements: Python 3.8+, a modern browser, and localhost for camera access. No Node.js build step.

```bash
python -m http.server 8176 --bind 127.0.0.1
```

Open [http://127.0.0.1:8176/index.html](http://127.0.0.1:8176/index.html).

If a video backend is available, paste its URL in the AI video panel. Otherwise export `sceneblocks-video-request.json`. See [docs/video-api.md](docs/video-api.md).

## License

MIT. Third-party notices are in [docs/sources.md](docs/sources.md). Capsule Club UI remains under its original MIT license.
