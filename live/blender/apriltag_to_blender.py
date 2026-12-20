"""Send two AprilTag prop poses to Blender on the same computer."""

import argparse
import ctypes
import json
import os
from pathlib import Path
import select
import socket
import sys
import threading
import time

import cv2
import numpy as np

from apriltag_demo import FACE_NAMES, detect, make_detector
from virtual_stage_test import (
    BLOCK_EDGE, FACES, HEIGHT, KEY_FRAMES, LAST_FRAME, TAG_EDGE, TAG_QUADS, WIDTH,
    Pose, render_sensor, simulation_inputs, stage_poses, track,
)


ADDRESS = ("127.0.0.1", 48275)
ROLES = ("ship", "camera", "ship_b")
QUICK_SHIPS = (("ship", 0, (-.06, .055, .075)), ("ship_b", 6, (.07, .085, .065)))
CAMERA_TO_BLENDER = np.array([[1., 0, 0], [0, 0, 1], [0, -1, 0]])
SHORT_GAP_SECONDS = .12
QUICK_TRANSLATION_GAIN = np.array([.85, .38, .38])
RECENTER_COMMAND = b"stage.recenter"


def encode_pose(pose):
    if pose is None:
        return None
    return {"position": pose.position.tolist(), "rotation": pose.rotation.tolist()}


def sample(frame, source, poses):
    return {
        "frame": frame,
        "source": source,
        "poses": {role: encode_pose(pose) for role, pose in zip(ROLES, poses)},
    }


def simulated_takes():
    detector, tiles, cameras, backgrounds = simulation_inputs()

    def capture(index, poses, covered):
        image = render_sensor(cameras[index], backgrounds[index], poses, tiles, covered)
        estimates, _ = track(image, cameras[index], detector)
        return estimates

    original = {}
    for frame in KEY_FRAMES:
        poses = capture(0, stage_poses(frame, retake=False), False)
        original[frame] = sample(frame, "top", poses)["poses"]
    replay = []
    for frame in range(LAST_FRAME + 1):
        truth = stage_poses(frame, retake=True)
        top = capture(0, truth, 15 <= frame < 38)
        side = capture(1, truth, 30 <= frame < 38)
        source = "top" if top[0] else "side" if side[0] else "lost"
        replay.append(sample(frame, source, (top[0] or side[0], top[1] or side[1])))
    return {"original": original, "replay": replay}


def send_simulation(stream, frames, once):
    print("正在向 Blender 回放虚拟摄像头数据。Ctrl+C 停止。", flush=True)
    while True:
        start = time.monotonic()
        for frame, observation in enumerate(frames):
            time.sleep(max(0.0, start + frame / 10 - time.monotonic()))
            stream.sendto(json.dumps(observation).encode("utf-8"), ADDRESS)
        if once:
            return
        time.sleep(.6)


def calibration(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    intrinsic = np.asarray(data["camera_matrix"], dtype=float)
    distortion = np.asarray(data["distortion"], dtype=float)
    camera_in_table = np.asarray(data["camera_to_table"], dtype=float)
    if (intrinsic.shape != (3, 3) or camera_in_table.shape != (4, 4)
            or distortion.size not in (4, 5, 8, 12, 14)
            or not all(np.isfinite(array).all() for array in (intrinsic, distortion, camera_in_table))):
        raise ValueError("标定文件需要 3×3 camera_matrix、distortion 和 4×4 camera_to_table。")
    block_edge = float(data.get("block_edge_m", BLOCK_EDGE))
    tag_edge = float(data.get("tag_edge_m", TAG_EDGE))
    if not 0 < tag_edge < block_edge or not np.isfinite(block_edge):
        raise ValueError("请填写实际立方体边长和标签黑框边长，单位为米。")
    tag_quads = []
    for normal, up in FACES:
        normal, up = np.asarray(normal), np.asarray(up)
        right = np.cross(up, normal)
        corners = np.array([-right + up, right + up, right - up, -right - up])
        tag_quads.append(normal * block_edge / 2 + corners * tag_edge / 2)
    width, height = data["image_size"]
    if width <= 0 or height <= 0:
        raise ValueError("image_size 需要标定时的画面宽、高。")
    return (intrinsic, distortion, Pose(camera_in_table[:3, 3], camera_in_table[:3, :3]),
            np.array(tag_quads), (width, height))


def send_camera(stream, index, calibration_path):
    intrinsic, distortion, camera_pose, quads, size = calibration(calibration_path)
    detector = make_detector()
    settings = detector.getDetectorParameters()
    settings.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector.setDetectorParameters(settings)
    camera = cv2.VideoCapture(index)
    try:
        if not camera.isOpened():
            raise RuntimeError(f"无法打开摄像头 {index}。")
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
        frame = 0
        while True:
            ok, image = camera.read()
            if not ok:
                raise RuntimeError(f"摄像头 {index} 读帧失败。")
            if image.shape[:2] != (size[1], size[0]):
                raise ValueError("实拍分辨率与标定文件不一致。")
            poses, image = track(image, camera_pose, detector, intrinsic, distortion, quads)
            stream.sendto(json.dumps(sample(frame, "camera", poses)).encode("utf-8"), ADDRESS)
            cv2.imshow("AprilTag to Blender - Q or Esc to quit", image)
            if (cv2.waitKey(1) & 0xFF) in (27, ord("q")):
                return
            frame += 1
    finally:
        camera.release()
        cv2.destroyAllWindows()


def cube_pose_candidates(locals_by_face, pixels_by_face, intrinsic):
    good, rotation, offset = cv2.solvePnP(
        locals_by_face.reshape(-1, 3), pixels_by_face.reshape(-1, 2),
        intrinsic, None, flags=cv2.SOLVEPNP_SQPNP,
    )
    if good:
        yield rotation, offset
    square = TAG_EDGE / 2 * np.array([[-1., 1, 0], [1., 1, 0], [1., -1, 0], [-1., -1, 0]])
    for local, pixels in zip(locals_by_face, pixels_by_face):
        right = (local[1] - local[0]) / TAG_EDGE
        up = (local[0] - local[3]) / TAG_EDGE
        face_axes = np.column_stack((right, up, np.cross(right, up)))
        center = local.mean(axis=0)
        _, rotations, offsets, _ = cv2.solvePnPGeneric(
            square, pixels, intrinsic, None, flags=cv2.SOLVEPNP_IPPE_SQUARE,
        )
        for face_rotation, face_offset in zip(rotations, offsets):
            if np.isfinite(face_rotation).all() and np.isfinite(face_offset).all():
                cube_rotation = cv2.Rodrigues(face_rotation)[0] @ face_axes.T
                cube_offset = face_offset - (cube_rotation @ center).reshape(3, 1)
                yield cv2.Rodrigues(cube_rotation)[0], cube_offset


def choose_cube_pose(locals_by_face, pixels_by_face, intrinsic, pixel_tolerance, prior):
    local = locals_by_face.reshape(-1, 3)
    best = None
    best_score = None
    for rotation, offset in cube_pose_candidates(locals_by_face, pixels_by_face, intrinsic):
        if not np.isfinite(offset).all() or not np.isfinite(rotation).all():
            continue
        orientation = cv2.Rodrigues(rotation)[0]
        depth = (local @ orientation.T + offset.ravel())[:, 2].reshape(-1, 4)
        projected, _ = cv2.projectPoints(local, rotation, offset, intrinsic, None)
        errors = np.linalg.norm(projected.reshape(-1, 4, 2) - pixels_by_face, axis=2)
        supported = (depth.min(axis=1) > 0) & (errors.max(axis=1) <= pixel_tolerance)
        if not supported.any():
            continue
        # A group of tags is useful only when its shared geometry is consistent, or
        # when an existing track can disambiguate a single good face at the handoff.
        if len(supported) > 1 and supported.sum() == 1 and prior is None:
            continue
        pose = Pose(CAMERA_TO_BLENDER @ offset.ravel(), CAMERA_TO_BLENDER @ orientation)
        cost = float(errors[supported].mean()) / pixel_tolerance
        if prior is not None:
            angle = np.linalg.norm(cv2.Rodrigues(pose.rotation @ prior.rotation.T)[0])
            distance = np.linalg.norm(pose.position - prior.position)
            if supported.sum() == 1 and len(supported) > 1 and (angle > .7 or distance > .065):
                continue
            cost += .7 * angle + 15 * distance
        score = (-int(supported.sum()), cost)
        if best_score is None or score < best_score:
            best, best_score = pose, score
    return best


def marker_observations(image, detector, origin=(0, 0)):
    corners, ids, _ = detect(image, detector)
    if ids is None:
        return []
    offset = np.asarray(origin, dtype=np.float32)
    return [(int(tag_id), corner + offset) for tag_id, corner in zip(ids.ravel(), corners)
            if 0 <= int(tag_id) < 12]


def quick_observations(image, detector, previous=()):
    matched = []
    # Keep the source resolution when scanning around both already-visible ships.
    # A new or missing ship gets a full-frame search immediately.
    if {tag_id // 6 for tag_id, _ in previous} == {0, 1}:
        points = np.stack([corner.reshape(4, 2) for _, corner in previous])
        padding = max(64, int(np.ptp(points, axis=1).max() * 2))
        height, width = image.shape[:2]
        x0, y0 = np.maximum(np.floor(points.min(axis=(0, 1))).astype(int) - padding, 0)
        x1, y1 = np.minimum(np.ceil(points.max(axis=(0, 1))).astype(int) + padding, (width, height))
        if (x1 - x0) * (y1 - y0) < .75 * width * height:
            matched = marker_observations(image[y0:y1, x0:x1], detector, (x0, y0))
            if {tag_id // 6 for tag_id, _ in matched} != {0, 1}:
                matched = []
    if not matched:
        matched = marker_observations(image, detector)
    if matched:
        cv2.aruco.drawDetectedMarkers(image, [corner for _, corner in matched],
                                       np.array([[tag_id] for tag_id, _ in matched], dtype=np.int32))
    return matched


def quick_cube_read(image, detector, prior=None, *, id_offset=0, observations=None):
    """Read this cube's faces from the shared camera observations."""
    observations = quick_observations(image, detector) if observations is None else observations
    matched = [(tag_id - id_offset, corner) for tag_id, corner in observations
               if 0 <= tag_id - id_offset < 6]
    if not matched:
        return set(), None
    seen = {tag_id for tag_id, _ in matched}
    seen_ids = {tag_id + id_offset for tag_id in seen}
    if len(seen) != len(matched) or any({face, face + 1} <= seen for face in (0, 2, 4)):
        return seen_ids, None
    h, w = image.shape[:2]
    focal_length = w / (2 * np.tan(np.deg2rad(35)))
    intrinsic = np.array([[focal_length, 0, w / 2], [0, focal_length, h / 2], [0, 0, 1]])
    local = np.array([TAG_QUADS[tag_id] for tag_id, _ in matched])
    pixels = np.array([corner.reshape(4, 2) for _, corner in matched], dtype=np.float64)
    return seen_ids, choose_cube_pose(local, pixels, intrinsic, 5 * w / WIDTH, prior)


def quick_follow(measured, origin, previous, dt, handoff, anchor=(.02, .055, .075)):
    target = np.asarray(anchor) + QUICK_TRANSLATION_GAIN * (measured.position - origin.position)
    # The model nose and each cube front both point along local +Y.
    # Recenter position only so the first detected face cannot redefine forward.
    rotation = measured.rotation
    if previous is None:
        return Pose(target, rotation)
    dt = min(max(dt, 1 / 120), 1 / 20)
    distance = target - previous.position
    travel = float(np.clip((np.linalg.norm(distance) - .005) / .025, 0., 1.))
    position_time = .16 if handoff else .085 - .045 * travel
    rotation_time = .16 if handoff else .085
    shift = distance * (1 - np.exp(-dt / position_time))
    turn = cv2.Rodrigues(rotation @ previous.rotation.T)[0] * (1 - np.exp(-dt / rotation_time))
    position_limit = .17 if handoff else .34 + .18 * travel
    shift *= min(1., position_limit * dt / max(np.linalg.norm(shift), 1e-9))
    turn *= min(1., (2.7 if handoff else 5.0) * dt / max(np.linalg.norm(turn), 1e-9))
    return Pose(previous.position + shift, cv2.Rodrigues(turn)[0] @ previous.rotation)


def settle_during_gap(last_measurement, origin, previous, dt, age, anchor=(.02, .055, .075)):
    """Finish easing toward the last measured target during brief detection gaps."""
    if last_measurement is None or age > SHORT_GAP_SECONDS:
        return None
    return quick_follow(last_measurement, origin, previous, dt, True, anchor)


class QuickShipTracker:
    def __init__(self, role, id_offset, anchor):
        self.role = role
        self.id_offset = id_offset
        self.anchor = anchor
        self.checked = set()
        self.reset()

    def reset(self):
        self.origin = self.previous = self.last_measurement = None
        self.last_seen = set()
        self.last_valid = float("-inf")
        self.handoff_until = 0.
        self.miss_reason = None
        self.motion_reported = False
        self.tracking = False

    def update(self, image, detector, observations, now, dt):
        prior = self.last_measurement if now - self.last_valid < .26 else None
        visible, measured = quick_cube_read(image, detector, prior, id_offset=self.id_offset,
                                            observations=observations)
        for tag_id in sorted(visible - self.checked):
            print(f"FACE_SEEN {tag_id} {self.role} {FACE_NAMES[tag_id - self.id_offset]}", flush=True)
        self.checked.update(visible)
        active = measured is not None
        if active != self.tracking:
            event = "CUBE_TRACKED" if active else "CUBE_LOST"
            print(f"{event} {self.role}", flush=True)
            self.tracking = active
        reason = None if active else "POSE_REJECTED" if visible else "NO_TAG"
        if reason != self.miss_reason and reason is not None:
            print(f"{reason} {self.role} {sorted(visible)}", flush=True)
        self.miss_reason = reason

        if not active:
            settled = settle_during_gap(self.last_measurement, self.origin, self.previous,
                                        dt, now - self.last_valid, self.anchor)
            if settled is not None:
                self.previous = settled
            return settled

        if self.last_seen and self.last_seen != visible:
            self.handoff_until = now + .20
            print(f"FACE_HANDOFF {self.role} {sorted(self.last_seen)} -> {sorted(visible)}", flush=True)
        elif now - self.last_valid > .07:
            self.handoff_until = now + .20
        if self.origin is None:
            self.origin = measured
        self.previous = quick_follow(measured, self.origin, self.previous, dt,
                                     now < self.handoff_until, self.anchor)
        self.last_measurement = measured
        self.last_seen = visible
        self.last_valid = now
        if not self.motion_reported and np.linalg.norm(measured.position - self.origin.position) > .045:
            print(f"CUBE_MOTION {self.role}", flush=True)
            self.motion_reported = True
        return self.previous

    def preview_status(self):
        state = "TRACKING" if self.tracking else "HOLD" if self.previous is not None else "WAITING"
        return f"{state}   SEEN {len(self.checked)}/6"


def send_quick_camera(stream, index, stop_event=None):
    stream.bind(("127.0.0.1", 0))
    cv2.setNumThreads(min(4, cv2.getNumThreads()))
    if os.name == "nt":
        # HighGUI is a shortcut-only preview. Prevent IME composition on its window thread.
        ctypes.windll.imm32.ImmDisableIME(ctypes.windll.kernel32.GetCurrentThreadId())
    camera = cv2.VideoCapture(index)
    detector = make_detector()
    parameters = detector.getDetectorParameters()
    parameters.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector.setDetectorParameters(parameters)
    window = "Camera live | Two ships | R recenter | Q quit"
    try:
        if not camera.isOpened():
            raise RuntimeError(f"无法打开摄像头 {index}。")
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, WIDTH)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, HEIGHT)
        camera.set(cv2.CAP_PROP_FPS, 30)
        cv2.namedWindow(window, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
        cv2.resizeWindow(window, 488, 275)
        if hasattr(ctypes, "windll"):
            screen_width = ctypes.windll.user32.GetSystemMetrics(0)
            screen_height = ctypes.windll.user32.GetSystemMetrics(1)
            cv2.moveWindow(window, max(0, screen_width - 530), min(230, max(0, screen_height - 325)))
            cv2.setWindowProperty(window, cv2.WND_PROP_TOPMOST, 1)
        trackers = [QuickShipTracker(*settings) for settings in QUICK_SHIPS]
        last_frame_time = time.perf_counter()
        both_reported = False
        recenter = False
        reset_count = 0
        frame = 0
        observations = []
        vision_times = []
        sample_start = last_frame_time
        while stop_event is None or not stop_event.is_set():
            ok, image = camera.read()
            if not ok:
                raise RuntimeError(f"摄像头 {index} 读帧失败。")
            if frame == 0:
                fps = camera.get(cv2.CAP_PROP_FPS)
                print(f"CAMERA_READY {image.shape[1]}x{image.shape[0]} device={index} fps={fps:g}", flush=True)
            while select.select([stream], [], [], 0)[0]:
                try:
                    command, address = stream.recvfrom(256)
                except ConnectionResetError:
                    break
                if address == ADDRESS and command == RECENTER_COMMAND:
                    recenter = True
            if recenter:
                for tracker in trackers:
                    tracker.reset()
                reset_count += 1
                recenter = False
                print(f"RECENTER {reset_count}", flush=True)
            now = time.perf_counter()
            observations = quick_observations(image, detector, observations if frame % 8 else ())
            ship, ship_b = [tracker.update(image, detector, observations, now, now - last_frame_time)
                            for tracker in trackers]
            vision_finished = time.perf_counter()
            vision_times.append((vision_finished - now) * 1000)
            if len(vision_times) == 120:
                elapsed = vision_finished - sample_start
                print(f"TRACKING_PERF fps={120/elapsed:.1f} vision_ms={np.median(vision_times):.1f} "
                      f"p95_ms={np.percentile(vision_times, 95):.1f}", flush=True)
                vision_times.clear()
                sample_start = vision_finished
            if not both_reported and all(tracker.tracking for tracker in trackers):
                print("TWO_SHIPS_TRACKED", flush=True)
                both_reported = True
            last_frame_time = now
            packet = sample(frame, "camera", (ship, None, ship_b))
            packet["quick_reset"] = reset_count
            for tracker, pose in zip(trackers, (ship, ship_b)):
                if pose is not None:
                    packet["poses"][tracker.role]["screen_offset"] = (pose.position - tracker.anchor).tolist()
            stream.sendto(json.dumps(packet).encode("utf-8"), ADDRESS)
            cv2.rectangle(image, (12, 12), (620, 142), (30, 28, 24), -1)
            cv2.putText(image, f"A  0-5     {trackers[0].preview_status()}", (32, 55),
                        cv2.FONT_HERSHEY_SIMPLEX, .90, (246, 228, 163), 2, cv2.LINE_AA)
            cv2.putText(image, f"B  6-11   {trackers[1].preview_status()}", (32, 92),
                        cv2.FONT_HERSHEY_SIMPLEX, .90, (107, 195, 252), 2, cv2.LINE_AA)
            cv2.putText(image, "R  RECENTER     Q  QUIT", (32, 126), cv2.FONT_HERSHEY_SIMPLEX, .65, (230, 230, 230), 2, cv2.LINE_AA)
            cv2.imshow(window, image)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("r"), ord("R")):
                recenter = True
            if key in (27, ord("q"), ord("Q")) or cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                return
            frame += 1
    finally:
        camera.release()
        cv2.destroyAllWindows()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--simulate", action="store_true")
    modes.add_argument("--camera", type=int)
    modes.add_argument("--export", type=Path, help="Write the synthetic test data to JSON.")
    real_camera = parser.add_mutually_exclusive_group()
    real_camera.add_argument("--calibration", type=Path)
    real_camera.add_argument("--quickstart", action="store_true", help="Try two cubes, tag IDs 0-5 and 6-11, with estimated optics.")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--watch-stdin", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.camera is not None and args.calibration is None and not args.quickstart:
        parser.error("--camera requires --calibration or --quickstart")
    if args.watch_stdin and (args.camera is None or not args.quickstart):
        parser.error("--watch-stdin requires a quickstart camera")
    if args.export:
        args.export.write_text(json.dumps(simulated_takes(), ensure_ascii=False), encoding="utf-8")
        return
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as stream:
        try:
            if args.simulate:
                send_simulation(stream, simulated_takes()["replay"], args.once)
            elif args.quickstart:
                stop_event = None
                if args.watch_stdin:
                    stop_event = threading.Event()

                    def watch_blender():
                        try:
                            os.read(sys.stdin.fileno(), 1)
                        finally:
                            stop_event.set()

                    threading.Thread(target=watch_blender, daemon=True).start()
                send_quick_camera(stream, args.camera, stop_event)
            else:
                send_camera(stream, args.camera, args.calibration)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
