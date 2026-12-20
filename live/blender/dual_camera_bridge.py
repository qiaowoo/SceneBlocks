#!/usr/bin/env python3
"""Two-camera AprilTag -> Blender live preview bridge.

Feeds Blender's "03 实时追踪" scene (blender_pose_receiver.py, UDP 127.0.0.1:48275) from two
capture sources at once:

    top  : external USB camera (default index 1, 640x480)            -- primary
    side : network MJPEG camera (default the PineaCam at :8080)      -- relay when the top
           view has no valid pose for a cube (occlusion / blind spot)

Each camera keeps its own QuickShipTracker per cube (same algorithm as
apriltag_to_blender.py --quickstart).  For every cube the top-view tracker is preferred; when
it cannot solve a pose the side-view tracker takes over.  On handoff a constant offset bias
keeps the ship continuous, and orientation is kept from the last top-view measurement.
Both trackers always keep running, even while the other camera is active.
"""
from __future__ import annotations

import argparse
import json
import math
import select
import socket
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import apriltag_demo as demo  # noqa: E402
import apriltag_to_blender as atb  # noqa: E402

ADDRESS = ("127.0.0.1", 48275)
SECOND_ADDRESS = ("127.0.0.1", 48277)  # 本地 headless 预览循环（供网页 UI 显示）
RECENTER_COMMAND = b"stage.recenter"

# Boundary calibration (virtual camera plane at LIVE_CAMERA_DISTANCE = 0.30 m, lens 20 mm, 16:9)
FOV_HALF_TAN = math.tan(math.radians(35.0))  # same intrinsics estimate as quick_cube_read
VIRTUAL_HALF_W = 0.27                        # 0.30 m * 18 mm / 20 mm
VIRTUAL_HALF_H = VIRTUAL_HALF_W * 9.0 / 16.0
MIN_BOUND_X = 0.15
MIN_BOUND_Z = 0.10
CALIB_SECONDS = 3.0
# Smoothing time constants (seconds) for the absolute box coordinates (top camera runs ~15 fps)
POSITION_TAU = 0.16
LIFT_TAU = 0.30
YAW_TAU = 0.30
ROT_TAU = 0.25  # full 3D rotation (yaw + pitch + roll) smoothing
TABLE_ROT = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])

# Fixed recognition bounds (measured once when the three cubes marked the three corners of the
# operation box; no longer recalibrated from the cube positions on start/recenter).
FIXED_BOUNDS = {
    "x": [-0.2013, 0.1719],
    "z": [-0.1097, 0.0991],
    "uv": {"u": [0.1273, 0.8184], "v": [0.1739, 0.8612]},
    "baseline_y": {"1": 0.5398, "5": 0.5744, "6": 0.5799},
}
FIXED_U0, FIXED_U1 = FIXED_BOUNDS["uv"]["u"]
FIXED_V0, FIXED_V1 = FIXED_BOUNDS["uv"]["v"]
SIDE_PLANE_FILE = BASE / "side_plane.json"

# New objects driven by the built-in laptop camera: physical props from the 22-piece kit.
# Tag corner geometry comes straight from the printed-sheet map (mm, STL local frame).
#   spot_02: 灯光「聚光灯02」  (03_Spot.stl,   tags 354-357: 上/左/右/后)
#   cam_01 : 摄像机 01         (02_Camera.stl, tags 300-303: 上/左/右/后)
BUILTIN_PROPS = (
    ("spot_02", (354, 355, 356, 357)),
    ("cam_01", (300, 301, 302, 303)),
)
BUILTIN_ROLES = tuple(role for role, _ in BUILTIN_PROPS)
TAG_MAP_FILE = BASE / "pdf" / "apriltag-layout.json"
PROP_UV_GAIN = 1.0  # built-in camera image fraction -> operation box (s, t), 1.0 = full frame
PROP_PIXEL_TOLERANCE = 6.0


def compute_bounds(samples, aspect):
    """Cube positions (top-camera frame metres) -> recognition bounds on the virtual view plane.

    samples: {group: [(x_right, y_depth, z_up), ...]}; aspect = frame width / height.
    Each cube is converted to normalized top-view coordinates (u right, v down) using the
    quick-mode intrinsics estimate, then the bounding box is mapped 1:1 (by view fraction)
    onto the 16:9 virtual camera plane in metres.
    """
    us, vs, used, baselines = [], [], {}, {}
    for group, arr in samples.items():
        if len(arr) < 8:
            continue
        pos = np.mean(np.asarray(arr), axis=0)
        x, y, z = float(pos[0]), float(pos[1]), float(pos[2])
        if y <= 0.01:
            continue
        u = 0.5 + x / (2.0 * y * FOV_HALF_TAN)
        v = 0.5 - z * aspect / (2.0 * y * FOV_HALF_TAN)
        us.append(u)
        vs.append(v)
        used[str(group + 1)] = [round(u, 3), round(v, 3)]
        baselines[str(group + 1)] = round(y, 4)
    if not us:
        return None
    u0, u1 = max(0.0, min(us)), min(1.0, max(us))
    v0, v1 = max(0.0, min(vs)), min(1.0, max(vs))
    x0 = (u0 - 0.5) * 2 * VIRTUAL_HALF_W
    x1 = (u1 - 0.5) * 2 * VIRTUAL_HALF_W
    z0 = (0.5 - v1) * 2 * VIRTUAL_HALF_H
    z1 = (0.5 - v0) * 2 * VIRTUAL_HALF_H
    if x1 - x0 < MIN_BOUND_X:
        center = (x0 + x1) / 2
        x0, x1 = center - MIN_BOUND_X / 2, center + MIN_BOUND_X / 2
    if z1 - z0 < MIN_BOUND_Z:
        center = (z0 + z1) / 2
        z0, z1 = center - MIN_BOUND_Z / 2, center + MIN_BOUND_Z / 2
    x0, x1 = max(-VIRTUAL_HALF_W, x0), min(VIRTUAL_HALF_W, x1)
    z0, z1 = max(-VIRTUAL_HALF_H, z0), min(VIRTUAL_HALF_H, z1)
    return {
        "x": [round(x0, 4), round(x1, 4)],
        "z": [round(z0, 4), round(z1, 4)],
        "uv": {"u": [round(u0, 4), round(u1, 4)], "v": [round(v0, 4), round(v1, 4)]},
        "baseline_y": baselines,
        "cubes": used,
    }

# Same anchors as QUICK_SHIPS in apriltag_to_blender.py
ANCHORS = {
    "ship": np.array([-0.06, 0.055, 0.075], dtype=float),
    "ship_b": np.array([0.07, 0.085, 0.065], dtype=float),
    "ship_c": np.array([0.0, 0.07, 0.06], dtype=float),
}
# (role, cube-number argument name, anchor key)
ROLE_SPECS = (
    ("ship", "ship_cube", "ship"),
    ("ship_b", "ship_b_cube", "ship_b"),
    ("ship_c", "ship_c_cube", "ship_c"),
)


def collect_observations(image, detector, max_id=60):
    """AprilTag IDs 0..max_id-1 on a frame -> [(tag_id, corners)] (full frame, no <12 filter)."""
    corners, ids, _ = demo.detect(image, detector)
    if ids is None:
        return []
    observations = []
    for tag_id, corner in zip(ids.ravel(), corners):
        tid = int(tag_id)
        if 0 <= tid < max_id:
            observations.append((tid, corner))
    return observations


def open_capture(source, width, height, fps):
    text = str(source).strip()
    if text.startswith(("http://", "https://", "rtsp://")):
        capture = cv2.VideoCapture(text, cv2.CAP_FFMPEG)
        try:
            capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        return capture
    if not text.lstrip("-").isdigit():
        # Local video file (e.g. --builtin clip.avi for replay testing); reader reopens it on EOF.
        return cv2.VideoCapture(text)
    backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_DSHOW
    capture = cv2.VideoCapture(int(text), backend)
    if width > 0 and height > 0:
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    capture.set(cv2.CAP_PROP_FPS, fps)
    return capture


class CameraReader:
    """Reads one source in its own thread; detects AprilTags; keeps the latest result."""

    def __init__(self, name, source, width, height, fps, detector, max_id=60):
        self.name = name
        self.source = str(source)
        self.width = int(width)
        self.height = int(height)
        self.fps = float(fps)
        self.detector = detector
        self.max_id = int(max_id)
        self.lock = threading.Lock()
        self.capture = None
        self.frame = None
        self.observations = []
        self.tags = ()
        self.seq = 0
        self.count = 0
        self.error = ""
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name=f"cam-{name}", daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.stop_event.set()

    def _release(self):
        capture, self.capture = self.capture, None
        if capture is not None:
            try:
                capture.release()
            except Exception:
                pass

    def _open(self):
        try:
            capture = open_capture(self.source, self.width, self.height, self.fps)
        except Exception as exc:  # noqa: BLE001
            self.error = f"open error: {exc}"
            return False
        if not capture.isOpened():
            self.error = f"cannot open {self.source}"
            try:
                capture.release()
            except Exception:
                pass
            return False
        self.capture = capture
        self.error = ""
        return True

    def _run(self):
        while not self.stop_event.is_set():
            if self.capture is None and not self._open():
                self.stop_event.wait(1.0)
                continue
            try:
                ok, frame = self.capture.read()
            except Exception as exc:  # noqa: BLE001
                ok, frame = False, None
                self.error = f"read error: {exc}"
            if not ok or frame is None:
                self.error = self.error or "read failed"
                self._release()
                self.stop_event.wait(0.3)
                continue
            try:
                observations = collect_observations(frame, self.detector, self.max_id)
            except Exception as exc:  # noqa: BLE001
                observations = []
                self.error = f"detect error: {exc}"
            tags = tuple(sorted(tid for tid, _ in observations))
            with self.lock:
                self.frame = frame
                self.observations = observations
                self.tags = tags
                self.seq += 1
                self.count += 1
                self.error = ""
        self._release()

    def latest(self):
        with self.lock:
            return self.seq, self.frame, self.observations, self.tags, self.count, self.error


def make_state(readers, roles):
    """Fresh trackers / handoff state (used at start and on recenter)."""
    ship_cams = [cam for cam in readers if cam != "builtin"]
    trackers = {
        cam: {role: atb.QuickShipTracker(role, (cube - 1) * 6, tuple(ANCHORS[anchor_key]))
              for role, cube, anchor_key in roles}
        for cam in ship_cams
    }
    return {
        "trackers": trackers,
        "results": {cam: {role: (None, False) for role, _, _ in roles} for cam in ship_cams},
        "last_seq": {cam: -1 for cam in readers},
        "last_time": {cam: time.perf_counter() for cam in readers},
        "tags": {cam: () for cam in readers},
        "counts_at": {cam: 0 for cam in readers},
        "fps_at": {cam: time.perf_counter() for cam in readers},
        "aspect": {"top": 16.0 / 9.0, "side": 4.0 / 3.0, "builtin": 16.0 / 9.0},
        "active": {role: None for role, _, _ in roles},
        "bias": {role: np.zeros(3) for role, _, _ in roles},
        "last_offset": {role: None for role, _, _ in roles},
        "last_rot": {role: None for role, _, _ in roles},
        "hop_count": {role: 0 for role, _, _ in roles},
    }


def draw_preview(windows, readers, state, bounds, abs_state):
    """Show the latest frames of both cameras with detected tag overlays (main thread)."""
    for cam, win in list(windows.items()):
        _seq, frame, observations, tags, _count, error = readers[cam].latest()
        if frame is None:
            continue
        try:
            if cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1:
                cv2.destroyWindow(win)
                windows.pop(cam, None)
                continue
        except cv2.error:
            pass
        view = frame.copy()
        if observations:
            ids_array = np.array([[tid] for tid, _ in observations], dtype=np.int32)
            corners = [corner for _, corner in observations]
            try:
                cv2.aruco.drawDetectedMarkers(view, corners, ids_array)
            except cv2.error:
                pass
        if cam == "top" and bounds and bounds.get("uv"):
            u0, u1 = bounds["uv"]["u"]
            v0, v1 = bounds["uv"]["v"]
            height, width = view.shape[:2]
            x0, x1 = int(round(u0 * width)), int(round(u1 * width))
            y0, y1 = int(round(v0 * height)), int(round(v1 * height))
            cv2.rectangle(view, (x0, y0), (x1, y1), (0, 220, 255), 2)
            for k in range(5):
                frac = k / 4.0
                gx = int(round(x0 + frac * (x1 - x0)))
                gy = int(round(y0 + frac * (y1 - y0)))
                color = (0, 220, 255) if k in (0, 4) else (100, 150, 60)
                cv2.line(view, (gx, y0), (gx, y1), color, 1)
                cv2.line(view, (x0, gy), (x1, gy), color, 1)
                cv2.putText(view, f"{frac:.2f}", (gx + 2, y0 + 12), cv2.FONT_HERSHEY_SIMPLEX,
                            0.38, (0, 255, 255), 1, cv2.LINE_AA)
                cv2.putText(view, f"{frac:.2f}", (max(0, x0 - 30), gy + 4), cv2.FONT_HERSHEY_SIMPLEX,
                            0.38, (0, 255, 255), 1, cv2.LINE_AA)
        parts = []
        for role, st in abs_state.items():
            if st is not None and st["s"] is not None:
                parts.append(f"{role}({st['s']:.2f},{st['t']:.2f})")
            else:
                parts.append(f"{role}:{state['active'].get(role) or '-'}")
        label = f"{cam.upper()}  {len(tags)} tags | " + " ".join(parts)
        cv2.rectangle(view, (0, 0), (view.shape[1], 26), (20, 20, 20), -1)
        cv2.putText(view, label, (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (240, 240, 240), 1, cv2.LINE_AA)
        if error:
            cv2.putText(view, error[:60], (8, view.shape[0] - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        (80, 80, 255), 1, cv2.LINE_AA)
        cv2.imshow(win, view)
    if windows:
        key = cv2.waitKey(1) & 0xFF
        if key in (27, ord("q")):
            # Close only the preview windows; tracking keeps running.
            for win in list(windows.values()):
                try:
                    cv2.destroyWindow(win)
                except cv2.error:
                    pass
            windows.clear()
    return windows


def load_tag_map():
    """All tag corner quads (metres, STL local frame) from the printed-sheet tag map."""
    try:
        data = json.loads(TAG_MAP_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    tags = {}
    for item in data.get("tags", []):
        try:
            tid = int(item.get("id"))
        except (TypeError, ValueError):
            continue
        corners = item.get("corners")
        if isinstance(corners, list) and len(corners) == 4:
            try:
                tags[tid] = np.asarray(corners, dtype=float) / 1000.0
            except (TypeError, ValueError):
                continue
    return tags


def load_prop_tags():
    """{role: {tag_id: (4, 3) local corners in metres}} for the built-in-camera props."""
    tag_map = load_tag_map()
    return {role: {tid: tag_map[tid] for tid in ids if tid in tag_map}
            for role, ids in BUILTIN_PROPS}


def spot_pose_candidates(tag_quads, matched, intrinsic):
    """Yield (rvec, tvec) object-frame PnP solutions: multi-tag SQPNP + per-tag IPPE fallback."""
    local = np.concatenate([tag_quads[tid] for tid, _ in matched])
    pixels = np.concatenate([corner.reshape(4, 2) for _, corner in matched]).astype(np.float64)
    try:
        good, rotation, offset = cv2.solvePnP(local, pixels, intrinsic, None, flags=cv2.SOLVEPNP_SQPNP)
    except cv2.error:
        good, rotation, offset = False, None, None
    if good and rotation is not None and offset is not None and np.isfinite(offset).all():
        yield rotation, offset
    for tid, corner in matched:
        quad = tag_quads[tid]
        side = 0.5 * (float(np.linalg.norm(quad[1] - quad[0])) + float(np.linalg.norm(quad[2] - quad[3])))
        if side <= 1e-6:
            continue
        right = (quad[1] - quad[0]) / side
        up = (quad[0] - quad[3]) / side
        face_axes = np.column_stack((right, up, np.cross(right, up)))
        center = quad.mean(axis=0)
        square = side / 2.0 * np.array([[-1., 1, 0], [1., 1, 0], [1., -1, 0], [-1., -1, 0]])
        try:
            _, rotations, offsets, _ = cv2.solvePnPGeneric(
                square, corner.reshape(4, 2).astype(np.float64), intrinsic, None,
                flags=cv2.SOLVEPNP_IPPE_SQUARE)
        except cv2.error:
            continue
        for face_rotation, face_offset in zip(rotations, offsets):
            if face_rotation is None or face_offset is None:
                continue
            if not (np.isfinite(face_rotation).all() and np.isfinite(face_offset).all()):
                continue
            obj_rotation = cv2.Rodrigues(face_rotation)[0] @ face_axes.T
            obj_offset = face_offset - (obj_rotation @ center).reshape(3, 1)
            yield cv2.Rodrigues(obj_rotation)[0], obj_offset


def choose_spot_pose(tag_quads, matched, intrinsic, pixel_tolerance, prior):
    """Pick the PnP candidate with the most supported tags (all 4 corners inside tolerance)."""
    local_all = np.concatenate([tag_quads[tid] for tid, _ in matched])
    pixels_all = np.array([corner.reshape(4, 2) for _, corner in matched], dtype=np.float64)
    best = None
    best_score = None
    for rotation, offset in spot_pose_candidates(tag_quads, matched, intrinsic):
        if not (np.isfinite(offset).all() and np.isfinite(rotation).all()):
            continue
        orientation = cv2.Rodrigues(rotation)[0]
        depth = (local_all @ orientation.T + offset.ravel())[:, 2].reshape(-1, 4)
        projected, _ = cv2.projectPoints(local_all, rotation, offset, intrinsic, None)
        errors = np.linalg.norm(projected.reshape(-1, 4, 2) - pixels_all, axis=2)
        supported = (depth.min(axis=1) > 0) & (errors.max(axis=1) <= pixel_tolerance)
        if not supported.any():
            continue
        # Without a prior, a multi-tag view must be consistent across tags before we trust it.
        if len(matched) > 1 and supported.sum() == 1 and prior is None:
            continue
        pose = atb.Pose(atb.CAMERA_TO_BLENDER @ offset.ravel(), atb.CAMERA_TO_BLENDER @ orientation)
        cost = float(errors[supported].mean()) / pixel_tolerance
        if prior is not None:
            angle = float(np.linalg.norm(cv2.Rodrigues(pose.rotation @ prior.rotation.T)[0]))
            distance = float(np.linalg.norm(pose.position - prior.position))
            if supported.sum() == 1 and len(supported) > 1 and (angle > .7 or distance > .065):
                continue
            cost += .7 * angle + 15 * distance
        score = (-int(supported.sum()), cost)
        if best_score is None or score < best_score:
            best, best_score = pose, score
    return best


class PropTracker:
    """Tracks a tagged physical prop (tag corner quads given) from one camera."""

    def __init__(self, role, tag_quads, label=None):
        self.role = role
        self.label = label or role
        self.tag_quads = tag_quads
        self.reset()

    def reset(self):
        self.last_measurement = None
        self.last_valid = float("-inf")
        self.tracking = False
        self.seen_ids = ()
        self.miss_reason = None

    def update(self, frame, observations, now):
        matched = []
        seen = set()
        for tid, corner in observations:
            if tid in self.tag_quads and tid not in seen:
                seen.add(tid)
                matched.append((tid, corner))
        if not matched:
            self.tracking = False
            return None
        height, width = frame.shape[:2]
        focal = width / (2.0 * FOV_HALF_TAN)
        intrinsic = np.array([[focal, 0.0, width / 2.0], [0.0, focal, height / 2.0], [0.0, 0.0, 1.0]])
        prior = self.last_measurement if now - self.last_valid < 0.30 else None
        pose = choose_spot_pose(self.tag_quads, matched, intrinsic,
                                PROP_PIXEL_TOLERANCE * width / 1280.0, prior)
        ids = tuple(sorted(seen))
        if ids != self.seen_ids:
            print("PROP_FACE_SEEN", self.label, list(ids), flush=True)
            self.seen_ids = ids
        if pose is None:
            if self.miss_reason != "POSE_REJECTED":
                print("PROP_POSE_REJECTED", self.label, list(ids), flush=True)
                self.miss_reason = "POSE_REJECTED"
            self.tracking = False
            return None
        self.miss_reason = None
        if not self.tracking:
            print("PROP_TRACKED", self.label, flush=True)
        self.tracking = True
        self.last_measurement = pose
        self.last_valid = now
        return pose


def run(args):
    detector = demo.make_detector()
    roles = [(role, int(getattr(args, attr)), anchor_key) for role, attr, anchor_key in ROLE_SPECS]
    for role, cube, _ in roles:
        if not 1 <= cube <= 10:
            raise SystemExit(f"--{role.replace('_', '-')}-cube must be 1..10 (got {cube})")

    readers = {
        "top": CameraReader("top", args.top, args.top_width, args.top_height, args.fps, detector, max_id=400).start(),
        "side": CameraReader("side", args.side, args.side_width, args.side_height, args.fps, detector, max_id=400).start(),
    }
    builtin_enabled = str(args.builtin).strip().lower() not in ("", "-1", "none", "off")
    if builtin_enabled:
        readers["builtin"] = CameraReader("builtin", args.builtin, args.builtin_width, args.builtin_height,
                                          args.fps, detector, max_id=400).start()
    preview_windows = {}
    if args.preview:
        preview_sizes = {"top": (480, 270), "side": (400, 300), "builtin": (360, 203)}
        preview_positions = {"top": (8, 30), "side": (8, 306), "builtin": (8, 612)}
        for cam in ("top", "side", "builtin"):
            if cam not in readers:
                continue
            window = f"SceneBlocks cam: {cam.upper()}"
            cv2.namedWindow(window, cv2.WINDOW_NORMAL)
            cv2.resizeWindow(window, *preview_sizes[cam])
            cv2.moveWindow(window, *preview_positions[cam])
            preview_windows[cam] = window
    state = make_state(readers, roles)

    def new_calib():
        return {"start": None, "samples": {}, "done": False, "bounds": None, "warned": False,
                "trackers": {}, "times": {}}

    def new_abs_state():
        result = {role: {"s": None, "t": None, "lift": 0.0, "yaw": None, "rot": None, "base_y": None,
                         "base_samples": [], "last_pose": None, "last_seen": 0.0, "last_time": 0.0,
                         "hist": []}
                  for role, _, _ in roles}
        for role in BUILTIN_ROLES:
            result[role] = {"s": None, "t": None, "lift": 0.0, "yaw": None, "rot": None, "base_y": None,
                            "base_samples": [], "last_pose": None, "last_seen": 0.0, "last_time": 0.0,
                            "hist": []}
        return result

    prop_tags = load_prop_tags()
    prop_trackers = {
        cam: {role: PropTracker(role, prop_tags[role], label=f"{role}@{cam}") for role, _ in BUILTIN_PROPS}
        for cam in readers
    }
    print("PROP tags loaded: " + ", ".join(f"{role}<-{sorted(prop_tags[role])}" for role in BUILTIN_ROLES)
          + f" from {TAG_MAP_FILE} (cameras: top+side{'+builtin' if builtin_enabled else ''})", flush=True)

    def prop_uv(prop_pose, aspect):
        """Camera-frame prop pose -> normalized image coordinates (u right, v down)."""
        x, y, z = (float(value) for value in prop_pose.position)
        if y <= 0.01:
            return None
        return (0.5 + x / (2.0 * y * FOV_HALF_TAN),
                0.5 - z * aspect / (2.0 * y * FOV_HALF_TAN))

    def side_to_box(u, v):
        """Side-camera normalized (u, v) -> operation-box (s, t) through the calibrated plane map."""
        if side_calib["homography"] is not None:
            hmat = side_calib["homography"]
            denom = hmat[2][0] * u + hmat[2][1] * v + hmat[2][2]
            if abs(denom) < 1e-6:
                return None
            return ((hmat[0][0] * u + hmat[0][1] * v + hmat[0][2]) / denom,
                    (hmat[1][0] * u + hmat[1][1] * v + hmat[1][2]) / denom)
        if side_calib["affine"] is not None:
            aff = side_calib["affine"]
            return (aff[0][0] * u + aff[0][1] * v + aff[0][2],
                    aff[1][0] * u + aff[1][1] * v + aff[1][2])
        return None

    def commit_prop_abs(role, source, s, tt, y_depth, raw_rot, prop_pose, now):
        """Shared smoothing for a prop measured by the top / side / built-in camera."""
        st = abs_state[role]
        s = min(max(s, -0.5), 1.5)
        tt = min(max(tt, -0.5), 1.5)
        if st.get("last_source") != source:
            st["hist"] = []
            st["last_source"] = source
        if source == "side":
            # Side view has no calibrated orientation: keep the last rotation and hold the lift.
            lift = st["lift"] if st["s"] is not None else 0.0
            raw_rot = None
        else:
            bases = st.setdefault("bases", {})
            base = bases.setdefault(source, {"samples": [], "y": None})
            if len(base["samples"]) < 20:
                base["samples"].append(y_depth)
                base["y"] = float(np.median(base["samples"]))
                lift = 0.0
            else:
                lift = float(base["y"]) - y_depth
                # the camera prop can be lifted much higher for 运镜/俯拍; other props stay low
                lift = min(max(lift, -0.01), 0.60 if role == "cam_01" else 0.15)
        try:
            raw_rot = None if raw_rot is None else np.asarray(raw_rot, dtype=float)
        except (TypeError, ValueError):
            raw_rot = None
        if st["s"] is None or st["last_time"] <= 0:
            st["s"], st["t"], st["lift"] = s, tt, lift
            if raw_rot is not None or st.get("rot") is None:
                st["rot"] = raw_rot
            st["hist"] = [(s, tt, lift)]
        else:
            hist = st.setdefault("hist", [])
            hist.append((s, tt, lift))
            if len(hist) > 3:
                del hist[0]
            if len(hist) == 3:
                med = np.median(np.asarray(hist), axis=0)
                ms, mt, mlift = float(med[0]), float(med[1]), float(med[2])
            else:
                ms, mt, mlift = s, tt, lift
            dt_abs = max(0.0, now - st["last_time"])
            alpha = min(max(1.0 - math.exp(-dt_abs / POSITION_TAU), 0.05), 1.0)
            st["s"] += alpha * (ms - st["s"])
            st["t"] += alpha * (mt - st["t"])
            alpha_lift = min(max(1.0 - math.exp(-dt_abs / LIFT_TAU), 0.03), 1.0)
            st["lift"] += alpha_lift * (mlift - st["lift"])
            if raw_rot is not None:
                if st["rot"] is None:
                    st["rot"] = raw_rot
                else:
                    alpha_rot = min(max(1.0 - math.exp(-dt_abs / ROT_TAU), 0.04), 1.0)
                    delta = raw_rot @ st["rot"].T
                    rotvec = cv2.Rodrigues(delta)[0] * alpha_rot
                    smoothed = cv2.Rodrigues(rotvec)[0] @ st["rot"]
                    u_svd, _s_svd, vt_svd = np.linalg.svd(smoothed)
                    st["rot"] = u_svd @ vt_svd
                    if np.linalg.det(st["rot"]) < 0:
                        st["rot"] = -st["rot"]
        st["last_pose"] = prop_pose
        st["last_seen"] = now
        st["last_time"] = now

    def prop_seen_by_higher(role, cam, now):
        """True when a higher-priority camera is currently tracking this prop (top > side > builtin)."""
        order = ("top", "side", "builtin")
        for other in order[:order.index(cam)]:
            tracker = prop_trackers.get(other, {}).get(role)
            if (tracker is not None and tracker.tracking and tracker.last_measurement is not None
                    and (now - tracker.last_valid) < 0.35):
                return True
        return False

    def handle_builtin_props(frame, observations, aspect_b, t):
        for prop_role in BUILTIN_ROLES:
            tracker = prop_trackers["builtin"][prop_role]
            prop_pose = tracker.update(frame, observations, t)
            state["results"].setdefault("builtin", {})[prop_role] = (prop_pose, tracker.tracking)
            if prop_pose is None or prop_seen_by_higher(prop_role, "builtin", t):
                continue
            uv = prop_uv(prop_pose, aspect_b)
            if uv is None:
                continue
            u, v = uv
            commit_prop_abs(prop_role, "builtin",
                            0.5 + (u - 0.5) * PROP_UV_GAIN, 0.5 + (v - 0.5) * PROP_UV_GAIN,
                            float(prop_pose.position[1]), prop_pose.rotation, prop_pose, t)

    def handle_placement_props(t, aspect_top, aspect_side, bounds):
        """Props on the tabletop seen by the top / side cameras, mapped onto the operation box."""
        u0, u1 = bounds["uv"]["u"]
        v0, v1 = bounds["uv"]["v"]
        for prop_role in BUILTIN_ROLES:
            tracker = prop_trackers.get("top", {}).get(prop_role)
            prop_pose = None
            source = None
            if tracker is not None and tracker.tracking and tracker.last_measurement is not None:
                prop_pose = tracker.last_measurement
                source = "top"
            else:
                side_tracker = prop_trackers.get("side", {}).get(prop_role)
                if (side_tracker is not None and side_tracker.last_measurement is not None
                        and (t - side_tracker.last_valid) <= 0.35
                        and (side_calib["homography"] is not None or side_calib["affine"] is not None)):
                    prop_pose = side_tracker.last_measurement
                    source = "side"
            if prop_pose is None:
                continue
            uv = prop_uv(prop_pose, aspect_top if source == "top" else aspect_side)
            if uv is None:
                continue
            u, v = uv
            if source == "top":
                s = (u - u0) / max(1e-6, u1 - u0)
                tt = (v - v0) / max(1e-6, v1 - v0)
                raw_rot = TABLE_ROT @ np.asarray(prop_pose.rotation, dtype=float)
            else:
                mapped = side_to_box(u, v)
                if mapped is None:
                    continue
                s, tt = mapped
                raw_rot = None
            commit_prop_abs(prop_role, source, s, tt, float(prop_pose.position[1]), raw_rot, prop_pose, t)

    calib = new_calib()
    calib["bounds"] = json.loads(json.dumps(FIXED_BOUNDS))
    calib["done"] = True
    abs_state = new_abs_state()

    # Remote (side) camera plane calibration: affine map from the side camera's normalized
    # coordinates (ur, vr) to the fixed operation-box (s, t). Collected automatically from cubes
    # seen by both cameras at the same time; saved to side_plane.json and reused afterwards.
    side_calib = {"points": [], "affine": None, "homography": None, "done": False, "file_mtime": 0.0,
                  "prior_top": {}, "prior_side": {}, "last_top": {}, "last_side": {}}

    def load_plane_file():
        if not SIDE_PLANE_FILE.is_file():
            return False
        try:
            stored = json.loads(SIDE_PLANE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return False
        homography = stored.get("homography")
        affine = stored.get("affine")
        if (isinstance(homography, list) and len(homography) == 3
                and all(isinstance(row, list) and len(row) == 3 for row in homography)):
            side_calib["homography"] = [[float(v) for v in row] for row in homography]
            side_calib["affine"] = None
            side_calib["done"] = True
            print("SIDE_PLANE loaded homography " + json.dumps(side_calib["homography"]), flush=True)
            return True
        if (isinstance(affine, list) and len(affine) == 2
                and all(isinstance(row, list) and len(row) == 3 for row in affine)):
            side_calib["affine"] = [[float(v) for v in row] for row in affine]
            side_calib["homography"] = None
            side_calib["done"] = True
            print("SIDE_PLANE loaded affine " + json.dumps(side_calib["affine"]), flush=True)
            return True
        return False

    load_plane_file()
    try:
        side_calib["file_mtime"] = SIDE_PLANE_FILE.stat().st_mtime if SIDE_PLANE_FILE.is_file() else 0.0
    except OSError:
        side_calib["file_mtime"] = 0.0

    def _plane_uv(pose_pos, aspect):
        x, y, z = (float(v) for v in pose_pos)
        if y <= 0.01:
            return None
        return (0.5 + x / (2.0 * y * FOV_HALF_TAN),
                0.5 - z * aspect / (2.0 * y * FOV_HALF_TAN))

    def _solve_cube_loose(frame, matched, group, prior):
        """Calibration-only measurement: same solver as quick_cube_read but a looser 12 px tolerance."""
        height, width = frame.shape[:2]
        focal = width / (2.0 * FOV_HALF_TAN)
        intrinsic = np.array([[focal, 0.0, width / 2.0], [0.0, focal, height / 2.0], [0.0, 0.0, 1.0]])
        faces = [tid - group * 6 for tid, _ in matched]
        local = np.array([atb.TAG_QUADS[face] for face in faces])
        pixels = np.array([corner.reshape(4, 2) for _, corner in matched], dtype=np.float64)
        return atb.choose_cube_pose(local, pixels, intrinsic, 12.0 * width / 1280.0, prior)

    def calib_measure(frame, observations, cam, now, aspect):
        priors = side_calib["prior_" + cam]
        lasts = side_calib["last_" + cam]
        for group in sorted({tid // 6 for tid, _ in observations}):
            matched = [(tid, c) for tid, c in observations if tid // 6 == group]
            _seen, pose = atb.quick_cube_read(frame, detector, priors.get(group),
                                              id_offset=group * 6, observations=matched)
            if pose is None:
                try:
                    pose = _solve_cube_loose(frame, matched, group, priors.get(group))
                except Exception:  # noqa: BLE001
                    pose = None
            if pose is None:
                # Single-tag fallback: multi-face solves are rejected without a prior at bootstrap.
                for tid, corner in matched:
                    _seen_single, single = atb.quick_cube_read(
                        frame, detector, priors.get(group), id_offset=group * 6,
                        observations=[(tid, corner)])
                    if single is not None:
                        pose = single
                        break
            if pose is not None:
                priors[group] = pose
                uv = _plane_uv(pose.position, aspect)
                if uv is not None:
                    lasts[group] = (now, uv)

    def try_plane_pairs(now):
        if side_calib["done"]:
            return
        points = side_calib["points"]
        for group, (t_top, top_uv) in list(side_calib["last_top"].items()):
            entry = side_calib["last_side"].get(group)
            if entry is None:
                continue
            t_side, side_uv = entry
            if abs(t_top - t_side) > 0.30 or abs(now - t_top) > 0.6 or abs(now - t_side) > 0.6:
                continue
            s = (top_uv[0] - FIXED_U0) / (FIXED_U1 - FIXED_U0)
            t = (top_uv[1] - FIXED_V0) / (FIXED_V1 - FIXED_V0)
            if not (-0.15 <= s <= 1.15 and -0.15 <= t <= 1.15):
                continue
            if any(abs(side_uv[0] - p[2]) < 0.035 and abs(side_uv[1] - p[3]) < 0.035 for p in points):
                continue
            points.append((s, t, side_uv[0], side_uv[1]))
            print("SIDE_PLANE point %d cube %d top=(%.3f,%.3f) side_uv=(%.3f,%.3f)"
                  % (len(points), group + 1, s, t, side_uv[0], side_uv[1]), flush=True)
            if len(points) >= 3:
                matrix = np.array([[p[2], p[3], 1.0] for p in points])
                condition = float(np.linalg.cond(matrix)) if np.linalg.matrix_rank(matrix) >= 3 else float("inf")
                if condition < 200.0:
                    targets_s = np.array([p[0] for p in points])
                    targets_t = np.array([p[1] for p in points])
                    a, *_ = np.linalg.lstsq(matrix, targets_s, rcond=None)
                    b, *_ = np.linalg.lstsq(matrix, targets_t, rcond=None)
                    side_calib["affine"] = [[float(v) for v in a], [float(v) for v in b]]
                    print("SIDE_PLANE fitted points=%d cond=%.1f affine=%s"
                          % (len(points), condition, json.dumps(side_calib["affine"])), flush=True)
                    try:
                        SIDE_PLANE_FILE.write_text(json.dumps({
                            "affine": side_calib["affine"],
                            "points": [[round(float(v), 4) for v in p] for p in points],
                        }, ensure_ascii=False, indent=2), encoding="utf-8")
                    except OSError:
                        pass
                elif not side_calib.get("spread_warned"):
                    side_calib["spread_warned"] = True
                    print("SIDE_PLANE waiting for wider spread (points=%d cond=%.1f)"
                          % (len(points), condition), flush=True)
            if len(points) >= 24 or (len(points) >= 12 and side_calib["affine"] is not None):
                side_calib["done"] = True
                break
    reset_count = 0
    frame_index = 0

    sock = None
    if not args.dry_run:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))

    print("dual_camera_bridge: top=%r side=%r top_size=%dx%d" % (
        args.top, args.side, args.top_width, args.top_height), flush=True)
    print("roles: " + ", ".join(f"{role}<-cube {cube} (tags {(cube - 1) * 6}-{(cube - 1) * 6 + 5})"
                                for role, cube, _ in roles)
          + ", " + ", ".join(f"{role}<-tags {list(dict(BUILTIN_PROPS)[role])}"
                             for role in BUILTIN_ROLES)
          + f" (props via top+side{'+builtin' if builtin_enabled else ''})",
          flush=True)
    print("udp target: %s:%d + %s:%d%s" % (
        ADDRESS[0], ADDRESS[1], SECOND_ADDRESS[0], SECOND_ADDRESS[1],
        " (dry run)" if args.dry_run else ""), flush=True)
    print("BOUNDS fixed " + json.dumps(FIXED_BOUNDS), flush=True)

    started = time.perf_counter()
    last_status = started
    try:
        while True:
            now = time.perf_counter()
            if args.duration and now - started >= args.duration:
                break

            # Recenter command from Blender's "重新居中" button
            if sock is not None:
                while select.select([sock], [], [], 0)[0]:
                    try:
                        data, peer = sock.recvfrom(256)
                    except (ConnectionResetError, OSError):
                        break
                    if data == RECENTER_COMMAND and peer == ADDRESS:
                        reset_count += 1
                        state = make_state(readers, roles)
                        calib = new_calib()
                        calib["bounds"] = json.loads(json.dumps(FIXED_BOUNDS))
                        calib["done"] = True
                        abs_state = new_abs_state()
                        for cam_prop_trackers in prop_trackers.values():
                            for tracker in cam_prop_trackers.values():
                                tracker.reset()
                        print(f"RECENTER {reset_count}", flush=True)

            # Process any new frame from each camera
            for cam, reader in readers.items():
                seq, frame, observations, tags, _count, _error = reader.latest()
                if frame is None or seq == state["last_seq"][cam]:
                    continue
                state["last_seq"][cam] = seq
                state["tags"][cam] = tags
                t = time.perf_counter()
                dt = t - state["last_time"][cam]
                state["last_time"][cam] = t
                if cam == "builtin":
                    # Built-in laptop camera: recognises the tagged props (聚光灯02 / 摄像机01) and maps
                    # their image positions onto the operation box; ships ignore this source.
                    aspect_b = frame.shape[1] / max(1, frame.shape[0])
                    state["aspect"][cam] = aspect_b
                    handle_builtin_props(frame, observations, aspect_b, t)
                    continue
                for role, _cube, _anchor in roles:
                    tracker = state["trackers"][cam][role]
                    pose = tracker.update(frame, detector, observations, t, dt)
                    state["results"][cam][role] = (pose, tracker.tracking)
                for prop_role in BUILTIN_ROLES:
                    prop_tracker = prop_trackers[cam][prop_role]
                    prop_pose = prop_tracker.update(frame, observations, t)
                    state["results"].setdefault(cam, {})[prop_role] = (prop_pose, prop_tracker.tracking)
                state["aspect"][cam] = frame.shape[1] / max(1, frame.shape[0])
                if not side_calib["done"]:
                    calib_measure(frame, observations, cam, t, state["aspect"][cam])
                    try_plane_pairs(t)
                if cam == "top" and not calib["done"]:
                    # Calibration window: measure every cube group visible in the top view,
                    # then turn their bounding box into the recognition boundary.
                    if calib["start"] is None:
                        calib["start"] = t
                    for group in sorted({tid // 6 for tid, _ in observations}):
                        tracker = calib["trackers"].get(group)
                        if tracker is None:
                            tracker = atb.QuickShipTracker(f"cal{group + 1}", group * 6, (0.0, 0.0, 0.0))
                            calib["trackers"][group] = tracker
                        previous_t = calib["times"].get(group, t - 1.0 / 30.0)
                        calib["times"][group] = t
                        tracker.update(frame, detector, observations, t, max(1e-3, t - previous_t))
                        measured = tracker.last_measurement
                        if tracker.tracking and measured is not None and len(calib["samples"].get(group, ())) < 90:
                            calib["samples"].setdefault(group, []).append(measured.position.copy())
                    if t - calib["start"] >= CALIB_SECONDS:
                        height_px, width_px = frame.shape[:2]
                        bounds = compute_bounds(calib["samples"], width_px / max(1, height_px))
                        if bounds is not None:
                            calib["bounds"] = bounds
                            calib["done"] = True
                            counts = {k + 1: len(v) for k, v in sorted(calib["samples"].items())}
                            print("BOUNDS " + json.dumps(bounds) + " samples=" + str(counts), flush=True)
                        elif not calib["warned"]:
                            calib["warned"] = True
                            print("BOUNDS waiting: no cube pose collected yet", flush=True)
                if cam == "top" and calib["done"] and calib["bounds"]:
                    # Absolute mapping: cube position inside the operation box -> (s, t) in 0..1.
                    # Top camera is primary; when it loses a cube, the side camera's measurement is
                    # mapped into the same box coordinates through the calibrated plane affine.
                    bounds = calib["bounds"]
                    u0, u1 = bounds["uv"]["u"]
                    v0, v1 = bounds["uv"]["v"]
                    aspect_top = state["aspect"].get("top", 16.0 / 9.0)
                    aspect_side = state["aspect"].get("side", 4.0 / 3.0)
                    for role, cube, _anchor in roles:
                        st = abs_state[role]
                        tracker = state["trackers"]["top"][role]
                        from_side = False
                        if tracker.tracking and tracker.last_measurement is not None:
                            cube_pose = tracker.last_measurement
                        else:
                            side_tracker = state["trackers"]["side"][role]
                            if ((side_calib["affine"] is None and side_calib["homography"] is None)
                                    or side_tracker.last_measurement is None
                                    or (t - side_tracker.last_valid) > 0.35):
                                continue
                            cube_pose = side_tracker.last_measurement
                            from_side = True
                        x, y, z = (float(value) for value in cube_pose.position)
                        if y <= 0.01:
                            continue
                        u = 0.5 + x / (2.0 * y * FOV_HALF_TAN)
                        if from_side:
                            v = 0.5 - z * aspect_side / (2.0 * y * FOV_HALF_TAN)
                            if side_calib["homography"] is not None:
                                hmat = side_calib["homography"]
                                denom = hmat[2][0] * u + hmat[2][1] * v + hmat[2][2]
                                if abs(denom) < 1e-6:
                                    continue
                                s = (hmat[0][0] * u + hmat[0][1] * v + hmat[0][2]) / denom
                                tt = (hmat[1][0] * u + hmat[1][1] * v + hmat[1][2]) / denom
                            else:
                                aff = side_calib["affine"]
                                s = aff[0][0] * u + aff[0][1] * v + aff[0][2]
                                tt = aff[1][0] * u + aff[1][1] * v + aff[1][2]
                        else:
                            v = 0.5 - z * aspect_top / (2.0 * y * FOV_HALF_TAN)
                            s = (u - u0) / max(1e-6, u1 - u0)
                            tt = (v - v0) / max(1e-6, v1 - v0)
                        s = min(max(s, -0.5), 1.5)
                        tt = min(max(tt, -0.5), 1.5)
                        source = "side" if from_side else "top"
                        if st.get("last_source") != source:
                            st["hist"] = []
                            st["last_source"] = source
                        lift = st["lift"] if from_side else 0.0
                        raw_yaw = None
                        raw_rot = None
                        if not from_side:
                            base_samples = st.setdefault("base_samples", [])
                            if len(base_samples) < 20:
                                # Robust resting-height baseline: median of the first 20 samples.
                                base_samples.append(y)
                                st["base_y"] = float(np.median(base_samples))
                                lift = 0.0
                            else:
                                lift = float(st["base_y"]) - y  # positive: cube raised above resting height
                                lift = min(max(lift, -0.01), 0.15)
                            try:
                                measured_rot = np.asarray(cube_pose.rotation, dtype=float)
                                raw_rot = TABLE_ROT @ measured_rot  # table-world full 3D orientation
                                nose = raw_rot @ np.array([0.0, 1.0, 0.0])
                                if math.hypot(float(nose[0]), float(nose[1])) > 1e-3:
                                    raw_yaw = math.atan2(-float(nose[0]), float(nose[1]))
                            except (TypeError, ValueError):
                                raw_yaw = None
                                raw_rot = None
                        if st["s"] is None or st["last_time"] <= 0:
                            st["s"], st["t"], st["lift"] = s, tt, lift
                            st["yaw"] = raw_yaw
                            st["rot"] = raw_rot
                            st["hist"] = [(s, tt, lift)]
                        else:
                            # Median-of-3 kills single-frame face-subset spikes before smoothing.
                            hist = st.setdefault("hist", [])
                            hist.append((s, tt, lift))
                            if len(hist) > 3:
                                del hist[0]
                            if len(hist) == 3:
                                med = np.median(np.asarray(hist), axis=0)
                                ms, mt, mlift = float(med[0]), float(med[1]), float(med[2])
                            else:
                                ms, mt, mlift = s, tt, lift
                            dt_abs = max(0.0, t - st["last_time"])
                            alpha = min(max(1.0 - math.exp(-dt_abs / POSITION_TAU), 0.05), 1.0)
                            st["s"] += alpha * (ms - st["s"])
                            st["t"] += alpha * (mt - st["t"])
                            alpha_lift = min(max(1.0 - math.exp(-dt_abs / LIFT_TAU), 0.03), 1.0)
                            st["lift"] += alpha_lift * (mlift - st["lift"])
                            if raw_yaw is not None:
                                alpha_yaw = min(max(1.0 - math.exp(-dt_abs / YAW_TAU), 0.04), 1.0)
                                if st["yaw"] is None:
                                    st["yaw"] = raw_yaw
                                else:
                                    diff = (raw_yaw - st["yaw"] + math.pi) % (2.0 * math.pi) - math.pi
                                    st["yaw"] += alpha_yaw * diff
                            if raw_rot is not None:
                                if st["rot"] is None:
                                    st["rot"] = raw_rot
                                else:
                                    # Exponential-map smoothing of the full rotation: R <- exp(a*log(R_raw R^T)) R
                                    alpha_rot = min(max(1.0 - math.exp(-dt_abs / ROT_TAU), 0.04), 1.0)
                                    delta = raw_rot @ st["rot"].T
                                    rotvec = cv2.Rodrigues(delta)[0] * alpha_rot
                                    smoothed = cv2.Rodrigues(rotvec)[0] @ st["rot"]
                                    u_svd, _s_svd, vt_svd = np.linalg.svd(smoothed)
                                    st["rot"] = u_svd @ vt_svd
                                    if np.linalg.det(st["rot"]) < 0:
                                        st["rot"] = -st["rot"]
                        st["last_pose"] = cube_pose
                        st["last_seen"] = t
                        st["last_time"] = t
                    # 聚光灯02 / 摄像机01 seen by the top or side camera -> (s, t) on the same box
                    handle_placement_props(t, aspect_top, aspect_side, bounds)

            # Pick the active camera per cube: top primary, side relay, with handoff bias
            poses_out = {}
            choices = {}
            for role, _cube, anchor_key in roles:
                top_pose, top_tracking = state["results"]["top"][role]
                side_pose, side_tracking = state["results"]["side"][role]
                if top_tracking and top_pose is not None:
                    chosen, cam = top_pose, "top"
                elif side_tracking and side_pose is not None:
                    chosen, cam = side_pose, "side"
                elif top_pose is not None:
                    chosen, cam = top_pose, "top"
                elif side_pose is not None:
                    chosen, cam = side_pose, "side"
                else:
                    chosen, cam = None, None
                if chosen is None:
                    poses_out[role] = None
                    choices[role] = "-"
                    state["active"][role] = None
                    continue
                anchor = ANCHORS[anchor_key]
                offset = chosen.position - anchor
                previous_cam = state["active"][role]
                if previous_cam is not None and cam != previous_cam and state["last_offset"][role] is not None:
                    state["bias"][role] = state["last_offset"][role] - offset
                    state["hop_count"][role] += 1
                sent_offset = offset + state["bias"][role]
                state["last_offset"][role] = sent_offset
                state["active"][role] = cam
                if cam == "top" and top_tracking:
                    state["last_rot"][role] = chosen.rotation
                if cam == "top":
                    rotation = chosen.rotation
                elif state["last_rot"][role] is not None:
                    rotation = state["last_rot"][role]
                else:
                    rotation = chosen.rotation
                entry = {
                    "position": [float(v) for v in chosen.position],
                    "rotation": rotation.tolist(),
                    "screen_offset": [float(v) for v in sent_offset],
                }
                st = abs_state.get(role)
                if st is not None and st["s"] is not None:
                    entry["box_uv"] = [round(st["s"], 4), round(st["t"], 4)]
                    entry["box_lift"] = round(st["lift"], 4)
                    if st["yaw"] is not None:
                        entry["box_yaw"] = round(st["yaw"], 4)
                    if st["rot"] is not None:
                        entry["box_rot"] = [[round(float(value), 5) for value in row] for row in st["rot"]]
                poses_out[role] = entry
                choices[role] = cam

            # Props (聚光灯02, 摄像机01) recognised by the top / side / built-in cameras: always send
            # the last recognised pose so the virtual objects stay where they were placed;
            # None until seen at least once.
            for prop_role in BUILTIN_ROLES:
                prop_st = abs_state.get(prop_role)
                if prop_st is not None and prop_st["s"] is not None:
                    prop_entry = {
                        "box_uv": [round(prop_st["s"], 4), round(prop_st["t"], 4)],
                        "box_lift": round(prop_st["lift"], 4),
                    }
                    prop_rot = prop_st.get("rot")
                    if prop_rot is not None:
                        grid = [[round(float(value), 5) for value in row] for row in prop_rot]
                        prop_entry["box_rot"] = grid
                        prop_entry["rotation"] = grid
                    last_pose = prop_st.get("last_pose")
                    if last_pose is not None:
                        prop_entry["position"] = [float(v) for v in last_pose.position]
                    poses_out[prop_role] = prop_entry
                    live_source = None
                    for cam in ("top", "side", "builtin"):
                        cam_tracker = prop_trackers.get(cam, {}).get(prop_role)
                        if cam_tracker is not None and cam_tracker.tracking:
                            live_source = cam
                            break
                    choices[prop_role] = live_source or "hold"
                else:
                    poses_out[prop_role] = None
                    choices[prop_role] = "-"

            frame_index += 1
            if sock is not None:
                packet = {
                    "frame": frame_index,
                    "source": "camera",
                    "poses": {
                        "ship": poses_out.get("ship"),
                        "camera": None,
                        "ship_b": poses_out.get("ship_b"),
                        "ship_c": poses_out.get("ship_c"),
                        **{prop_role: poses_out.get(prop_role) for prop_role in BUILTIN_ROLES},
                    },
                    "quick_reset": reset_count,
                }
                if calib["bounds"] is not None:
                    packet["bounds"] = {"x": calib["bounds"]["x"], "z": calib["bounds"]["z"]}
                try:
                    sock.sendto(json.dumps(packet).encode("utf-8"), ADDRESS)
                    sock.sendto(json.dumps(packet).encode("utf-8"), SECOND_ADDRESS)
                except OSError:
                    pass

            if preview_windows:
                preview_windows = draw_preview(preview_windows, readers, state, calib["bounds"], abs_state)

            if now - last_status >= 1.0:
                try:
                    mtime = SIDE_PLANE_FILE.stat().st_mtime if SIDE_PLANE_FILE.is_file() else 0.0
                except OSError:
                    mtime = 0.0
                if mtime != side_calib.get("file_mtime", 0.0):
                    side_calib["file_mtime"] = mtime
                    if mtime:
                        load_plane_file()
                parts = []
                for cam, reader in readers.items():
                    _seq, _frame, _obs, tags, count, error = reader.latest()
                    dt_fps = now - state["fps_at"][cam]
                    fps = (count - state["counts_at"][cam]) / dt_fps if dt_fps > 0 else 0.0
                    state["counts_at"][cam] = count
                    state["fps_at"][cam] = now
                    note = f" tags={list(tags)}" if tags else ""
                    if error:
                        note += f" err={error}"
                    parts.append(f"{cam} {fps:4.1f}fps{note}")
                extra = " ".join(
                    f"{role}={choices.get(role, '-')}"
                    + (f"({abs_state[role]['s']:.2f},{abs_state[role]['t']:.2f},h={abs_state[role]['lift']:.3f})"
                       if abs_state[role]["s"] is not None else "")
                    for role, _, _ in roles)
                for prop_role in BUILTIN_ROLES:
                    prop_st = abs_state.get(prop_role) or {}
                    if prop_st.get("s") is not None:
                        extra += (f" | {prop_role}={choices.get(prop_role, '-')}"
                                  f"({prop_st['s']:.2f},{prop_st['t']:.2f},h={prop_st['lift']:.3f})")
                    else:
                        extra += f" | {prop_role}={choices.get(prop_role, '-')}"
                print(f"[{now - started:6.1f}s] " + " | ".join(parts) + " | " + extra, flush=True)
                last_status = now

            sleep = 1.0 / max(1.0, args.loop_hz) - (time.perf_counter() - now)
            if sleep > 0:
                time.sleep(sleep)
    except KeyboardInterrupt:
        print("stopping...", flush=True)
    finally:
        for reader in readers.values():
            reader.stop()
        if sock is not None:
            sock.close()
        try:
            cv2.destroyAllWindows()
        except Exception:
            pass
        summary = ", ".join(
            f"{role}: hops={state['hop_count'][role]}, active={state['active'][role]}"
            for role, _, _ in roles
        )
        print(f"SUMMARY {summary} frames_sent={frame_index}", flush=True)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--top", default="1", help="top-view source: camera index or URL (default: 1 = USB Camera)")
    parser.add_argument("--side", required=True,
                        help="side-view source: camera index or MJPEG URL")
    parser.add_argument("--top-width", type=int, default=960, help="top camera capture width (960x540 sees all three cubes)")
    parser.add_argument("--top-height", type=int, default=540)
    parser.add_argument("--side-width", type=int, default=0, help="side camera width (0 = native stream size)")
    parser.add_argument("--side-height", type=int, default=0)
    parser.add_argument("--fps", type=float, default=30.0, help="requested capture fps for local cameras")
    parser.add_argument("--ship-cube", type=int, default=1, help="cube number 1..10 driving 'ship' (default 1 -> tags 0-5)")
    parser.add_argument("--ship-b-cube", type=int, default=2, help="cube number 1..10 driving 'ship_b' (default 2 -> tags 6-11)")
    parser.add_argument("--ship-c-cube", type=int, default=5, help="cube number 1..10 driving 'ship_c' (default 5 -> tags 24-29)")
    parser.add_argument("--builtin", default="0",
                        help="built-in camera source for 聚光灯02 (index, URL or video file; -1 disables; default 0)")
    parser.add_argument("--builtin-width", type=int, default=1280, help="built-in camera capture width")
    parser.add_argument("--builtin-height", type=int, default=720)
    parser.add_argument("--loop-hz", type=float, default=30.0, help="UDP send / tracker update rate")
    parser.add_argument("--duration", type=float, default=0.0, help="stop after N seconds (0 = run until Ctrl+C)")
    parser.add_argument("--dry-run", action="store_true", help="do not send UDP packets")
    parser.add_argument("--preview", action="store_true", help="show two OpenCV preview windows (TOP / SIDE) with tag overlays")
    args = parser.parse_args(argv)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
