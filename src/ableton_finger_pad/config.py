from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CameraConfig:
    index: int
    width: int
    height: int
    flip_horizontal: bool
    rotation_degrees: int
    buffer_size: int | None
    latest_frame_only: bool


@dataclass(frozen=True)
class PaperConfig:
    width: float
    height: float
    calibration_marker_margin_mm: float
    calibration_marker_size_mm: float
    calibration_marker_ids: tuple[int, int, int, int]


@dataclass(frozen=True)
class TrackingConfig:
    max_num_hands: int
    min_detection_confidence: float
    min_tracking_confidence: float
    swap_left_right_labels: bool
    pad_cooldown_ms: int
    pad_target_radius_mm: float
    pad_trigger_mode: str
    pad_dwell_ms: int
    pad_stability_radius_mm: float
    pad_two_finger_margin_mm: float
    continuous_update_hz: float
    exit_margin_mm: float
    processing_width: int | None
    draw_landmarks: bool


@dataclass(frozen=True)
class OscConfig:
    host: str
    port: int


@dataclass(frozen=True)
class MidiConfig:
    enabled: bool
    output_name: str | None


@dataclass(frozen=True)
class ActionConfig:
    type: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class ZoneConfig:
    id: str
    label: str
    kind: str
    x: float
    y: float
    width: float
    height: float
    action: ActionConfig | None = None
    x_action: ActionConfig | None = None
    y_action: ActionConfig | None = None

    @property
    def x2(self) -> float:
        return self.x + self.width

    @property
    def y2(self) -> float:
        return self.y + self.height


@dataclass(frozen=True)
class AppConfig:
    camera: CameraConfig
    paper: PaperConfig
    tracking: TrackingConfig
    osc: OscConfig
    midi: MidiConfig
    zones: list[ZoneConfig]


def _require(data: dict[str, Any], key: str) -> Any:
    if key not in data:
        raise ValueError(f"Missing config key: {key}")
    return data[key]


def _action(raw: dict[str, Any] | None) -> ActionConfig | None:
    if raw is None:
        return None
    kind = raw.get("type")
    if not kind:
        raise ValueError("Action is missing 'type'")
    payload = {key: value for key, value in raw.items() if key != "type"}
    return ActionConfig(type=kind, payload=payload)


def load_config(path: str | Path) -> AppConfig:
    config_path = Path(path)
    raw = json.loads(config_path.read_text(encoding="utf-8"))

    camera_raw = _require(raw, "camera")
    paper_raw = _require(raw, "paper")
    tracking_raw = _require(raw, "tracking")
    osc_raw = _require(raw, "osc")
    midi_raw = raw.get("midi", {})
    marker_ids = tuple(int(value) for value in paper_raw.get("calibration_marker_ids", [0, 1, 2, 3]))
    if len(marker_ids) != 4 or len(set(marker_ids)) != 4:
        raise ValueError("paper.calibration_marker_ids must contain exactly 4 unique marker ids")

    zones: list[ZoneConfig] = []
    for zone_raw in _require(raw, "zones"):
        if not bool(zone_raw.get("enabled", True)):
            continue
        zone = ZoneConfig(
            id=str(_require(zone_raw, "id")),
            label=str(zone_raw.get("label", zone_raw["id"])),
            kind=str(_require(zone_raw, "kind")),
            x=float(_require(zone_raw, "x")),
            y=float(_require(zone_raw, "y")),
            width=float(_require(zone_raw, "width")),
            height=float(_require(zone_raw, "height")),
            action=_action(zone_raw.get("action")),
            x_action=_action(zone_raw.get("x_action")),
            y_action=_action(zone_raw.get("y_action")),
        )
        if zone.kind not in {"pad", "xy"}:
            raise ValueError(f"Unsupported zone kind: {zone.kind}")
        if zone.kind == "pad" and zone.action is None:
            raise ValueError(f"Pad zone '{zone.id}' requires action")
        if zone.kind == "xy" and (zone.x_action is None or zone.y_action is None):
            raise ValueError(f"XY zone '{zone.id}' requires x_action and y_action")
        zones.append(zone)

    return AppConfig(
        camera=CameraConfig(
            index=int(camera_raw.get("index", 0)),
            width=int(camera_raw.get("width", 1280)),
            height=int(camera_raw.get("height", 720)),
            flip_horizontal=bool(camera_raw.get("flip_horizontal", True)),
            rotation_degrees=_camera_rotation_degrees(int(camera_raw.get("rotation_degrees", 0))),
            buffer_size=_optional_int(camera_raw.get("buffer_size", 1)),
            latest_frame_only=bool(camera_raw.get("latest_frame_only", True)),
        ),
        paper=PaperConfig(
            width=float(_require(paper_raw, "width")),
            height=float(_require(paper_raw, "height")),
            calibration_marker_margin_mm=float(paper_raw.get("calibration_marker_margin_mm", 10.0)),
            calibration_marker_size_mm=float(paper_raw.get("calibration_marker_size_mm", 16.0)),
            calibration_marker_ids=marker_ids,
        ),
        tracking=TrackingConfig(
            max_num_hands=int(tracking_raw.get("max_num_hands", 2)),
            min_detection_confidence=float(tracking_raw.get("min_detection_confidence", 0.6)),
            min_tracking_confidence=float(tracking_raw.get("min_tracking_confidence", 0.6)),
            swap_left_right_labels=bool(tracking_raw.get("swap_left_right_labels", False)),
            pad_cooldown_ms=int(tracking_raw.get("pad_cooldown_ms", 250)),
            pad_target_radius_mm=float(tracking_raw.get("pad_target_radius_mm", 8.0)),
            pad_trigger_mode=_pad_trigger_mode(str(tracking_raw.get("pad_trigger_mode", "instant"))),
            pad_dwell_ms=int(tracking_raw.get("pad_dwell_ms", 60)),
            pad_stability_radius_mm=float(tracking_raw.get("pad_stability_radius_mm", 4.5)),
            pad_two_finger_margin_mm=float(tracking_raw.get("pad_two_finger_margin_mm", 6.0)),
            continuous_update_hz=float(tracking_raw.get("continuous_update_hz", 20.0)),
            exit_margin_mm=float(tracking_raw.get("exit_margin_mm", 3.0)),
            processing_width=_optional_int(tracking_raw.get("processing_width", 640)),
            draw_landmarks=bool(tracking_raw.get("draw_landmarks", False)),
        ),
        osc=OscConfig(
            host=str(osc_raw.get("host", "127.0.0.1")),
            port=int(osc_raw.get("port", 11000)),
        ),
        midi=MidiConfig(
            enabled=bool(midi_raw.get("enabled", False)),
            output_name=midi_raw.get("output_name"),
        ),
        zones=zones,
    )


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    parsed = int(value)
    return parsed if parsed > 0 else None


def _pad_trigger_mode(value: str) -> str:
    supported = {"instant", "dwell", "tap_like", "two_finger", "full_pad"}
    if value not in supported:
        raise ValueError(f"Unsupported tracking.pad_trigger_mode: {value}")
    return value


def _camera_rotation_degrees(value: int) -> int:
    supported = {0, 90, 180, 270}
    if value not in supported:
        raise ValueError(f"Unsupported camera.rotation_degrees: {value}")
    return value
