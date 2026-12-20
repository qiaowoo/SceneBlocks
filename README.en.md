# GULUBAI / SceneBlocks

Let children make films the way they build with blocks.

GULUBAI is a tabletop film studio that combines physical blocks, filmmaking education and a browser-based creative workspace. Top and side cameras detect AprilTags on blocks and props. OpenCV tracking drives a live Blender scene displayed in the browser.

## Run on Windows

1. Install Python 3.12, Blender 5.x, and a modern browser.
2. Prepare a USB top-view camera, an MJPEG side-view camera and AprilTag 36h11 blocks. See the [hardware guide](docs/hardware.md).
3. Run `live/01_一键部署.bat`, then configure the cameras in `live/config.bat`.
4. Run `live/02_一键启动.bat` and open [http://127.0.0.1:8810/](http://127.0.0.1:8810/).

The repository contains the frontend, local backend, tracking scripts, Blender scenes and printable props. The preset-model binding and live preview run locally without cloud credentials. Recording integration, video generation and repeated tracking stability tests remain in progress. API credentials for optional external services are configured locally.

## License

MIT for the project code. Third-party materials retain their original terms. See [sources and notices](docs/sources.md).
