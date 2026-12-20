"""Render two virtual cameras and test AprilTag tracking and selective keyframes."""

import argparse
import base64
import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from apriltag_demo import detect, make_detector


WIDTH, HEIGHT = 1280, 720
LAST_FRAME = 50
KEY_FRAMES = (0, 12, 27, 40, 50)
BLOCK_EDGE = 0.06
TAG_EDGE = 0.04
FACES = (
    ((0, 0, 1), (0, 1, 0)),
    ((0, 0, -1), (0, 1, 0)),
    ((-1, 0, 0), (0, 0, 1)),
    ((1, 0, 0), (0, 0, 1)),
    ((0, 1, 0), (0, 0, 1)),
    ((0, -1, 0), (0, 0, 1)),
)
PALETTE = ((42, 144, 229), (151, 150, 38))
K = np.array([[914.0, 0, WIDTH / 2], [0, 914.0, HEIGHT / 2], [0, 0, 1]])


@dataclass(frozen=True)
class Pose:
    position: np.ndarray
    rotation: np.ndarray

    def points(self, local):
        return np.asarray(local) @ self.rotation.T + self.position


def normalize(vector):
    return vector / np.linalg.norm(vector)


def look_at(eye, target, up):
    eye = np.array(eye)
    forward = normalize(np.array(target) - eye)
    right = normalize(np.cross(forward, up))
    down = np.cross(forward, right)
    return Pose(eye, np.column_stack((right, down, forward)))


def project(camera, world, intrinsic=K):
    camera_xyz = (np.asarray(world) - camera.position) @ camera.rotation
    pixels = camera_xyz @ intrinsic.T
    return pixels[:, :2] / pixels[:, 2, None], camera_xyz[:, 2]


def face_quad(face, edge):
    normal, up = (np.array(axis) for axis in FACES[face])
    center = BLOCK_EDGE / 2 * normal
    right = np.cross(up, normal)
    diagonal = np.array([-right + up, right + up, right - up, -right - up])
    return center + edge / 2 * diagonal


TAG_QUADS = np.array([face_quad(i, TAG_EDGE) for i in range(6)])
FACE_QUADS = np.array([face_quad(i, BLOCK_EDGE) for i in range(6)])
BOARD = np.array([[-.30, -.20, 0], [.30, -.20, 0], [.30, .20, 0], [-.30, .20, 0]])


def euler(yaw, pitch):
    c, s = np.cos(yaw), np.sin(yaw)
    p, q = np.cos(pitch), np.sin(pitch)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) @ np.array(
        [[1, 0, 0], [0, p, -q], [0, q, p]]
    )


def stage_poses(frame, retake):
    u = frame / LAST_FRAME
    arc = np.sin(np.pi * u)
    ship = Pose(np.array([-.16 + .23 * u, .052 + .078 * arc if retake else .052 - .018 * arc,
                          .045 + (.080 if retake else .028) * arc]),
                euler(-.31 + 1.05 * u if retake else -.32 + .46 * u, .18 * arc))
    rig = Pose(np.array([.138 - .052 * u, -.142 - (.022 * arc if retake else 0), .042]),
               euler(.53 - .46 * u + (.18 * arc if retake else 0), 0))
    return ship, rig


def polygon(image, pixels, color):
    cv2.fillConvexPoly(image, np.rint(pixels).astype(np.int32), color, lineType=cv2.LINE_AA)


def stroke(image, pixels, color, width=1, closed=True):
    cv2.polylines(image, [np.rint(pixels).astype(np.int32)], closed, color, width, cv2.LINE_AA)


def table_background(camera):
    image = np.full((HEIGHT, WIDTH, 3), (232, 229, 220), np.uint8)
    board_pixels, _ = project(camera, BOARD)
    polygon(image, board_pixels, (208, 224, 232))
    for x in np.arange(-.25, .26, .05):
        pixels, _ = project(camera, [[x, -.20, 0], [x, .20, 0]])
        stroke(image, pixels, (183, 202, 214), closed=False)
    for y in np.arange(-.15, .16, .05):
        pixels, _ = project(camera, [[-.30, y, 0], [.30, y, 0]])
        stroke(image, pixels, (183, 202, 214), closed=False)
    stroke(image, board_pixels, (126, 151, 166), 2)
    return image


def render_sensor(camera, background, objects, marker_tiles, cover):
    image = background.copy()
    visible_faces = []
    for index, pose in enumerate(objects):
        for face, (normal, _) in enumerate(FACES):
            center = pose.points(np.asarray(normal) * BLOCK_EDGE / 2)
            if (pose.rotation @ normal) @ (camera.position - center) <= 0:
                continue
            face_screen, depth = project(camera, pose.points(FACE_QUADS[face]))
            tile_screen, _ = project(camera, pose.points(face_quad(face, .05)))
            visible_faces.append((depth.mean(), index, face, face_screen, tile_screen))
    for _, index, face, face_screen, tile_screen in sorted(visible_faces, reverse=True):
        polygon(image, face_screen, PALETTE[index])
        margin = np.array([[0, 0], [99, 0], [99, 99], [0, 99]], dtype=np.float32)
        mapping = cv2.getPerspectiveTransform(margin, tile_screen.astype(np.float32))
        cv2.warpPerspective(marker_tiles[6 * index + face], mapping, (WIDTH, HEIGHT),
                            dst=image, flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_TRANSPARENT)
    if cover:
        ship_pixels, _ = project(camera, objects[0].points(FACE_QUADS.reshape(-1, 3)))
        low, high = np.rint([ship_pixels.min(axis=0), ship_pixels.max(axis=0)]).astype(int)
        cv2.rectangle(image, tuple(low - 8), tuple(high + 8), (147, 177, 205), -1)
        cv2.rectangle(image, tuple(low - 8), tuple(high + 8), (83, 113, 148), 2)
        cv2.line(image, tuple(low - 5), tuple(high + 5), (108, 137, 167), 2, cv2.LINE_AA)
    return image


def track(image, camera, detector, intrinsic=K, distortion=None, tag_quads=TAG_QUADS):
    corners, ids, _ = detect(image, detector)
    if ids is None:
        return (None, None), image
    estimates = []
    for index in range(2):
        matches = [(int(tag_id) % 6, corner.reshape(4, 2))
                   for tag_id, corner in zip(ids.ravel(), corners)
                   if int(tag_id) // 6 == index]
        if not matches:
            estimates.append(None)
            continue
        local = np.concatenate([tag_quads[face] for face, _ in matches])
        pixels = np.concatenate([corner for _, corner in matches]).astype(np.float64)
        good, rotation, offset = cv2.solvePnP(local, pixels, intrinsic, distortion, flags=cv2.SOLVEPNP_SQPNP)
        estimates.append(Pose(camera.points(offset.ravel()), camera.rotation @ cv2.Rodrigues(rotation)[0])
                         if good and offset[2, 0] > 0 else None)
    cv2.aruco.drawDetectedMarkers(image, corners, ids)
    return tuple(estimates), image


def thumbnail(image, pixels=(304, 171)):
    small = cv2.resize(image, pixels, interpolation=cv2.INTER_AREA)
    good, compressed = cv2.imencode('.webp', small, [cv2.IMWRITE_WEBP_QUALITY, 53])
    if not good:
        raise RuntimeError('Failed to encode frame')
    return base64.b64encode(compressed).decode('ascii')


def film_camera(rig):
    eye = rig.points([0, -.055, .048])
    forward = rig.rotation @ np.array([0, 1, -.09])
    up = rig.rotation @ np.array([0, 0, 1])
    return look_at(eye, eye + forward, up)


def film_frame(ship, rig):
    width, height = 400, 224
    image = np.full((height, width, 3), (38, 27, 24), np.uint8)
    camera = film_camera(rig)
    intrinsic = np.array([[248., 0, width / 2], [0, 248., height / 2], [0, 0, 1]])
    for x in range(16, width, 26):
        for y in range(12, height, 22):
            cv2.circle(image, ((x + 3*y) % width, (y + x*x) % height), 1,
                       (105 + x%97, 108 + x%93, 112 + x%85), -1, cv2.LINE_AA)
    planet, planet_depth = project(camera, [[.14, .48, .23]], intrinsic)
    if planet_depth[0] > .05:
        center = tuple(np.rint(planet[0]).astype(int))
        radius = int(248 * .053 / planet_depth[0])
        cv2.circle(image, center, radius, (107, 69, 78), -1, cv2.LINE_AA)
        cv2.ellipse(image, center, (radius, max(1, radius // 3)), 152, 0, 180, (153, 110, 125), 1, cv2.LINE_AA)
    vertices = ship.points([
        [0, .048, 0], [-.013, -.032, .006], [.013, -.032, .006],
        [0, -.008, .015], [0, -.035, -.008], [-.050, -.040, -.007],
        [.050, -.040, -.007], [-.022, -.013, -.004], [.022, -.013, -.004],
        [0, .006, .013], [0, -.055, .001],
    ])
    pixels, depths = project(camera, vertices, intrinsic)
    faces = [
        ((1, 7, 5), (160, 172, 188)), ((2, 6, 8), (136, 150, 178)),
        ((0, 1, 4), (80, 123, 212)), ((0, 4, 2), (108, 161, 242)),
        ((0, 3, 1), (183, 209, 236)), ((0, 2, 3), (213, 228, 242)),
        ((1, 3, 2), (165, 180, 200)), ((9, 3, 1), (131, 95, 52)),
        ((9, 2, 3), (161, 121, 69)), ((1, 2, 10), (239, 182, 86)),
    ]
    for indices, color in sorted(faces, key=lambda face: -depths[list(face[0])].mean()):
        face_ids = list(indices)
        if depths[face_ids].min() > .02:
            polygon(image, pixels[face_ids], color)
    return thumbnail(image, (400, 224))


def interpolate(track, frame):
    if frame in track:
        return track[frame]
    before = max(key for key in track if key < frame)
    after = min(key for key in track if key > frame)
    a, b = track[before], track[after]
    fraction = (frame - before) / (after - before)
    delta = cv2.Rodrigues(b.rotation @ a.rotation.T)[0] * fraction
    return Pose(a.position * (1 - fraction) + b.position * fraction,
                cv2.Rodrigues(delta)[0] @ a.rotation)


def record(tracks, selected, frame, estimate):
    if any(estimate[index] is None for index in selected):
        return False
    for index in selected:
        tracks[index][frame] = estimate[index]
    return True


def simulation_inputs():
    detector = make_detector()
    parameters = detector.getDetectorParameters()
    parameters.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector.setDetectorParameters(parameters)
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    tiles = [cv2.cvtColor(cv2.copyMakeBorder(cv2.aruco.generateImageMarker(dictionary, index, 80),
                                            10, 10, 10, 10, cv2.BORDER_CONSTANT, value=255),
                          cv2.COLOR_GRAY2BGR) for index in range(12)]
    cameras = (look_at([0, 0, .75], [0, 0, 0], [0, 1, 0]),
               look_at([-.37, -.46, .55], [0, 0, .04], [0, 0, 1]))
    backgrounds = [table_background(camera) for camera in cameras]
    return detector, tiles, cameras, backgrounds


def run():
    detector, tiles, cameras, backgrounds = simulation_inputs()
    original = ({}, {})
    for frame in KEY_FRAMES:
        truth = stage_poses(frame, retake=False)
        estimate, _ = track(render_sensor(cameras[0], backgrounds[0], truth, tiles, False),
                            cameras[0], detector)
        if not record(original, (0, 1), frame, estimate):
            raise RuntimeError(f'Original keyframe {frame} was not tracked')
    edited = (original[0].copy(), original[1].copy())
    frames = []
    errors = []
    handoff_offsets = []
    last_mono = last_dual = original[0][0]
    for frame in range(LAST_FRAME + 1):
        truth = stage_poses(frame, retake=True)
        top_hidden, side_hidden = 15 <= frame < 38, 30 <= frame < 38
        (top_ship, top_rig), top_image = track(
            render_sensor(cameras[0], backgrounds[0], truth, tiles, top_hidden), cameras[0], detector)
        (side_ship, side_rig), side_image = track(
            render_sensor(cameras[1], backgrounds[1], truth, tiles, side_hidden), cameras[1], detector)
        estimate = (top_ship or side_ship, top_rig or side_rig)
        source = 'top' if top_ship else 'side' if side_ship else 'lost'
        if estimate[0]:
            errors.append(float(np.linalg.norm(estimate[0].position - truth[0].position) * 1000))
        if top_ship is not None and side_ship is not None:
            handoff_offsets.append(float(np.linalg.norm(top_ship.position - side_ship.position) * 1000))
        if frame in KEY_FRAMES:
            if not record(edited, (0,), frame, estimate):
                raise RuntimeError(f'Retake keyframe {frame} was not tracked')
        if frame == 27:
            assert estimate[1] is not None
            assert np.linalg.norm(estimate[1].position - original[1][frame].position) > .01
        if frame == 34:
            assert not record(edited, (0,), frame, estimate)
            assert frame not in edited[0]
        last_mono = top_ship or last_mono
        last_dual = estimate[0] or last_dual
        rig = interpolate(original[1], frame)
        frames.append({
            'source': source, 'topOK': bool(top_ship), 'sideOK': bool(side_ship),
            'top': thumbnail(top_image), 'side': thumbnail(side_image),
            'mono': film_frame(last_mono, rig),
            'dual': film_frame(last_dual, rig),
            'original': film_frame(interpolate(original[0], frame), rig),
        })

    assert tuple(edited[1]) == KEY_FRAMES
    for frame, observation in enumerate(frames):
        old_rig, actual_rig = interpolate(original[1], frame), interpolate(edited[1], frame)
        assert np.array_equal(old_rig.position, actual_rig.position)
        assert np.array_equal(old_rig.rotation, actual_rig.rotation)
        observation['retake'] = film_frame(interpolate(edited[0], frame), actual_rig)
    assert np.linalg.norm(original[0][27].position - edited[0][27].position) > .05
    counts = {source: sum(frame['source'] == source for frame in frames)
              for source in ('top', 'side', 'lost')}
    assert all(frames[frame]['source'] == 'side' for frame in range(15, 30)), counts
    assert all(frames[frame]['source'] == 'lost' for frame in range(30, 38)), counts
    assert all(frames[frame]['source'] == 'top' for frame in list(range(15)) + list(range(38, 51))), counts
    print(f'Sources by frame: {counts}; 51/51 original camera poses preserved; blocked keyframe rejected.')
    print(f'Ship position error in synthetic views: median {np.median(errors):.2f} mm, max {max(errors):.2f} mm.')
    print(f'Maximum position disagreement between overlapping cameras: {max(handoff_offsets):.2f} mm.')
    return {'frames': frames, 'keys': KEY_FRAMES}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='Path for the frame data JSON')
    args = parser.parse_args()
    args.output.write_text(json.dumps(run(), separators=(',', ':')), encoding='utf-8')
