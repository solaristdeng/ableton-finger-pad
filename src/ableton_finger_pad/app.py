from __future__ import annotations

import argparse
from pathlib import Path

import cv2

from .capture import CameraStream
from .config import AppConfig, load_config
from .outputs import OutputRouter
from .paper import PaperCalibrator
from .tracking import HandState, HandTracker
from .zones import ZoneEngine


def main() -> int:
    parser = argparse.ArgumentParser(description="Paper-based finger controller for Ableton Live")
    parser.add_argument(
        "--config",
        default=str(Path("config") / "example_config.json"),
        help="Path to JSON config file",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    return run(config)


def run(config: AppConfig) -> int:
    capture = CameraStream(config.camera)
    tracker = HandTracker(config.tracking)
    outputs = OutputRouter(config)
    calibrator = PaperCalibrator(config.paper)
    engine = ZoneEngine(config.tracking, config.zones)

    window_name = "Finger Pad"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL | cv2.WINDOW_KEEPRATIO)
    cv2.setMouseCallback(window_name, calibrator.handle_click)
    window_sized = False

    try:
        while True:
            ok, frame = capture.read()
            if not ok or frame is None:
                break
            frame = _rotate_frame(frame, config.camera.rotation_degrees)
            if config.camera.flip_horizontal:
                frame = cv2.flip(frame, 1)
            if not window_sized:
                cv2.resizeWindow(window_name, frame.shape[1], frame.shape[0])
                window_sized = True
            if not calibrator.is_ready:
                calibrator.auto_calibrate(frame)

            hand_states, tracked_frame = tracker.process(frame)
            paper_hands: list[tuple[str, dict[str, tuple[float, float]]]] = []
            if calibrator.is_ready:
                for hand_state in hand_states:
                    paper_hand = _to_paper_hand(calibrator, hand_state)
                    if paper_hand is not None:
                        paper_hands.append(paper_hand)

            actions, active_zones = engine.update(paper_hands)
            for action, value in actions:
                if action is None:
                    continue
                try:
                    outputs.trigger(action, value)
                except Exception as exc:
                    print(f"[output error] {exc}")

            frame_with_ui = draw_ui(tracked_frame, calibrator, config, paper_hands, active_zones)
            _enforce_window_aspect(window_name, frame_with_ui)
            cv2.imshow(window_name, frame_with_ui)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("r"):
                calibrator.reset()
            if key == ord("c"):
                calibrator.auto_calibrate(frame)
        return 0
    finally:
        tracker.close()
        outputs.close()
        capture.close()
        cv2.destroyAllWindows()


def draw_ui(
    frame,
    calibrator: PaperCalibrator,
    config: AppConfig,
    paper_hands: list[tuple[str, dict[str, tuple[float, float]]]],
    active_zones,
):
    frame = calibrator.draw_overlay(frame)
    trigger_hint = "Trigger: hit each pad center target"
    if config.tracking.pad_trigger_mode == "two_finger":
        trigger_hint = "Trigger: index + middle enter same pad"
    elif config.tracking.pad_trigger_mode == "full_pad":
        trigger_hint = "Trigger: touch anywhere inside each pad"
    elif config.tracking.pad_trigger_mode in {"dwell", "tap_like"}:
        trigger_hint = "Trigger: settle on each pad target"
    info_lines = [
        "Auto: show all 4 corner markers to camera",
        trigger_hint,
        f"Hands: up to {config.tracking.max_num_hands}",
        "C: force marker-based calibration",
        "Fallback: click paper corners TL, TR, BR, BL",
        "R: recalibrate",
        "Q: quit",
    ]

    for index, line in enumerate(info_lines):
        cv2.putText(
            frame,
            line,
            (20, 30 + index * 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )

    status_y = 240
    if calibrator.is_ready:
        cv2.putText(
            frame,
            f"paper: {config.paper.width:.0f} x {config.paper.height:.0f} mm",
            (20, status_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
    else:
        cv2.putText(
            frame,
            "paper calibration pending",
            (20, status_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 200, 255),
            2,
            cv2.LINE_AA,
        )

    for hand_index, (hand_id, finger_points) in enumerate(paper_hands[:2]):
        index_point = finger_points.get("index")
        middle_point = finger_points.get("middle")
        if index_point is None:
            continue
        line = f"{hand_id} idx {index_point[0]:6.1f},{index_point[1]:6.1f}"
        if middle_point is not None:
            line += f" mid {middle_point[0]:6.1f},{middle_point[1]:6.1f}"
        cv2.putText(
            frame,
            line,
            (20, status_y + 30 + hand_index * 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.62,
            (0, 255, 0),
            2,
            cv2.LINE_AA,
        )

    zone_text = "active: " + (", ".join(zone.label for zone in active_zones) if active_zones else "-")
    cv2.putText(
        frame,
        zone_text,
        (20, status_y + 120),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (0, 255, 0) if active_zones else (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    if calibrator.detected_markers:
        marker_text = "markers: " + ", ".join(str(marker_id) for marker_id in sorted(calibrator.detected_markers))
        cv2.putText(
            frame,
            marker_text,
            (20, status_y + 90),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (0, 255, 0),
            2,
            cv2.LINE_AA,
        )
    return frame


def _to_paper_hand(
    calibrator: PaperCalibrator,
    hand_state: HandState,
) -> tuple[str, dict[str, tuple[float, float]]] | None:
    index_point = calibrator.transform_point(hand_state.index_pixel)
    if index_point is None:
        return None
    finger_points = {"index": index_point}
    if hand_state.middle_pixel is not None:
        middle_point = calibrator.transform_point(hand_state.middle_pixel)
        if middle_point is not None:
            finger_points["middle"] = middle_point
    return (
        hand_state.hand_id,
        finger_points,
    )


def _rotate_frame(frame, rotation_degrees: int):
    if rotation_degrees == 0:
        return frame
    if rotation_degrees == 90:
        return cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
    if rotation_degrees == 180:
        return cv2.rotate(frame, cv2.ROTATE_180)
    if rotation_degrees == 270:
        return cv2.rotate(frame, cv2.ROTATE_90_COUNTERCLOCKWISE)
    raise ValueError(f"Unsupported camera rotation: {rotation_degrees}")


def _enforce_window_aspect(window_name: str, frame) -> None:
    try:
        _x, _y, target_w, target_h = cv2.getWindowImageRect(window_name)
    except cv2.error:
        return

    if target_w <= 0 or target_h <= 0:
        return

    frame_h, frame_w = frame.shape[:2]
    aspect = frame_w / frame_h
    current_aspect = target_w / target_h
    if abs(current_aspect - aspect) < 0.01:
        return

    fitted_h = max(int(round(target_w / aspect)), 1)
    fitted_w = max(int(round(target_h * aspect)), 1)

    width_error = abs(fitted_w - target_w)
    height_error = abs(fitted_h - target_h)
    if width_error < height_error:
        cv2.resizeWindow(window_name, fitted_w, target_h)
    else:
        cv2.resizeWindow(window_name, target_w, fitted_h)
