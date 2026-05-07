from __future__ import annotations

import time
from dataclasses import dataclass, field

from .config import ActionConfig, TrackingConfig, ZoneConfig


@dataclass
class HandRuntime:
    is_inside: bool = False
    last_trigger_ms: float = 0.0
    last_continuous_ms: float = 0.0
    entry_ms: float | None = None
    settle_ms: float | None = None
    settle_point_mm: tuple[float, float] | None = None
    triggered_this_entry: bool = False


@dataclass
class ZoneRuntime:
    zone: ZoneConfig
    hands: dict[str, HandRuntime] = field(default_factory=dict)


@dataclass
class ZoneEngine:
    tracking: TrackingConfig
    zones: list[ZoneConfig]
    runtime: dict[str, ZoneRuntime] = field(init=False)

    def __post_init__(self) -> None:
        self.runtime = {zone.id: ZoneRuntime(zone=zone) for zone in self.zones}

    def update(
        self,
        hand_points_mm: list[tuple[str, dict[str, tuple[float, float]]]],
    ) -> tuple[list[tuple[ActionConfig, float | None]], list[ZoneConfig]]:
        now_ms = time.monotonic() * 1000.0
        actions: list[tuple[ActionConfig, float | None]] = []
        active_zones: list[ZoneConfig] = []
        active_zone_ids: set[str] = set()
        active_hand_ids = {hand_id for hand_id, _point in hand_points_mm}

        for zone in self.zones:
            state = self.runtime[zone.id]
            for hand_id, finger_points_mm in hand_points_mm:
                hand_state = state.hands.setdefault(hand_id, HandRuntime())
                index_point_mm = finger_points_mm.get("index")
                if zone.kind == "pad":
                    if self.tracking.pad_trigger_mode == "two_finger":
                        inside = _contains_two_finger_pad(
                            zone,
                            finger_points_mm,
                            self.tracking.pad_two_finger_margin_mm,
                        )
                        norm_x = None
                        norm_y = None
                    elif self.tracking.pad_trigger_mode == "full_pad":
                        if index_point_mm is None:
                            inside, norm_x, norm_y = False, None, None
                        else:
                            inside, norm_x, norm_y = _contains(
                                zone,
                                index_point_mm,
                                self.tracking.exit_margin_mm,
                            )
                    else:
                        if index_point_mm is None:
                            inside, norm_x, norm_y = False, None, None
                        else:
                            inside, norm_x, norm_y = _contains_pad_target(
                                zone,
                                index_point_mm,
                                self.tracking.pad_target_radius_mm,
                                self.tracking.exit_margin_mm,
                                hand_state.is_inside,
                            )
                else:
                    if index_point_mm is None:
                        inside, norm_x, norm_y = False, None, None
                    else:
                        inside, norm_x, norm_y = _contains(zone, index_point_mm, self.tracking.exit_margin_mm)

                if zone.kind == "pad":
                    if inside and not hand_state.is_inside:
                        _start_pad_entry(hand_state, index_point_mm, now_ms)
                    elif inside and index_point_mm is not None:
                        _update_pad_stability(hand_state, index_point_mm, now_ms, self.tracking.pad_stability_radius_mm)

                    if inside:
                        if zone.id not in active_zone_ids:
                            active_zones.append(zone)
                            active_zone_ids.add(zone.id)
                        should_trigger = _should_trigger_pad(hand_state, self.tracking, now_ms)
                        if should_trigger and zone.action is not None:
                            actions.append((zone.action, None))
                            hand_state.last_trigger_ms = now_ms
                            hand_state.triggered_this_entry = True
                    elif hand_state.is_inside:
                        _reset_pad_entry(hand_state)
                    hand_state.is_inside = inside
                    continue

                if zone.kind == "xy":
                    if inside and norm_x is not None and norm_y is not None:
                        if zone.id not in active_zone_ids:
                            active_zones.append(zone)
                            active_zone_ids.add(zone.id)
                        interval_ms = 1000.0 / max(self.tracking.continuous_update_hz, 1.0)
                        if now_ms - hand_state.last_continuous_ms >= interval_ms:
                            actions.append((zone.x_action, norm_x))
                            actions.append((zone.y_action, norm_y))
                            hand_state.last_continuous_ms = now_ms
                    hand_state.is_inside = inside

            stale_hand_ids = [hand_id for hand_id in state.hands if hand_id not in active_hand_ids]
            for hand_id in stale_hand_ids:
                state.hands[hand_id].is_inside = False
                _reset_pad_entry(state.hands[hand_id])

        return actions, active_zones


def _contains(zone: ZoneConfig, point_mm: tuple[float, float], margin_mm: float) -> tuple[bool, float | None, float | None]:
    x, y = point_mm
    inside = (
        zone.x - margin_mm <= x <= zone.x2 + margin_mm
        and zone.y - margin_mm <= y <= zone.y2 + margin_mm
    )
    if not inside:
        return False, None, None

    norm_x = (x - zone.x) / zone.width
    norm_y = (y - zone.y) / zone.height
    return True, min(max(norm_x, 0.0), 1.0), min(max(norm_y, 0.0), 1.0)


def _contains_pad_target(
    zone: ZoneConfig,
    point_mm: tuple[float, float],
    radius_mm: float,
    margin_mm: float,
    was_inside: bool,
) -> tuple[bool, float | None, float | None]:
    center_x = zone.x + zone.width / 2.0
    center_y = zone.y + zone.height / 2.0
    dx = point_mm[0] - center_x
    dy = point_mm[1] - center_y
    effective_radius = min(radius_mm, zone.width / 2.0, zone.height / 2.0)
    if was_inside:
        effective_radius += margin_mm
    inside = dx * dx + dy * dy <= effective_radius * effective_radius
    if not inside:
        return False, None, None

    norm_x = (dx + effective_radius) / (effective_radius * 2.0)
    norm_y = (dy + effective_radius) / (effective_radius * 2.0)
    return True, min(max(norm_x, 0.0), 1.0), min(max(norm_y, 0.0), 1.0)


def _should_trigger_pad(hand_state: HandRuntime, tracking: TrackingConfig, now_ms: float) -> bool:
    if hand_state.triggered_this_entry:
        return False
    if now_ms - hand_state.last_trigger_ms < tracking.pad_cooldown_ms:
        return False

    if tracking.pad_trigger_mode == "full_pad":
        return hand_state.entry_ms == now_ms
    if tracking.pad_trigger_mode == "two_finger":
        return hand_state.entry_ms == now_ms
    if tracking.pad_trigger_mode == "instant":
        return hand_state.entry_ms == now_ms
    if tracking.pad_trigger_mode == "dwell":
        return hand_state.entry_ms is not None and now_ms - hand_state.entry_ms >= tracking.pad_dwell_ms
    if tracking.pad_trigger_mode == "tap_like":
        return hand_state.settle_ms is not None and now_ms - hand_state.settle_ms >= tracking.pad_dwell_ms
    raise ValueError(f"Unsupported pad trigger mode: {tracking.pad_trigger_mode}")


def _start_pad_entry(hand_state: HandRuntime, point_mm: tuple[float, float] | None, now_ms: float) -> None:
    hand_state.entry_ms = now_ms
    hand_state.settle_ms = now_ms
    hand_state.settle_point_mm = point_mm
    hand_state.triggered_this_entry = False


def _update_pad_stability(
    hand_state: HandRuntime,
    point_mm: tuple[float, float],
    now_ms: float,
    stability_radius_mm: float,
) -> None:
    if hand_state.settle_point_mm is None:
        hand_state.settle_point_mm = point_mm
        hand_state.settle_ms = now_ms
        return

    if _distance_mm(hand_state.settle_point_mm, point_mm) > stability_radius_mm:
        hand_state.settle_point_mm = point_mm
        hand_state.settle_ms = now_ms


def _reset_pad_entry(hand_state: HandRuntime) -> None:
    hand_state.entry_ms = None
    hand_state.settle_ms = None
    hand_state.settle_point_mm = None
    hand_state.triggered_this_entry = False


def _distance_mm(a: tuple[float, float], b: tuple[float, float]) -> float:
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    return (dx * dx + dy * dy) ** 0.5


def _contains_two_finger_pad(
    zone: ZoneConfig,
    finger_points_mm: dict[str, tuple[float, float]],
    margin_mm: float,
) -> bool:
    index_point = finger_points_mm.get("index")
    middle_point = finger_points_mm.get("middle")
    if index_point is None or middle_point is None:
        return False
    index_inside, _, _ = _contains(zone, index_point, margin_mm)
    if not index_inside:
        return False
    middle_inside, _, _ = _contains(zone, middle_point, margin_mm)
    return middle_inside
