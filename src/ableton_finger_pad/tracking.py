from __future__ import annotations

from dataclasses import dataclass

import cv2
import mediapipe as mp
import numpy as np

from .config import TrackingConfig


@dataclass
class HandState:
    hand_id: str
    index_pixel: tuple[int, int]
    middle_pixel: tuple[int, int] | None
    confidence: float


class HandTracker:
    def __init__(self, config: TrackingConfig) -> None:
        self._config = config
        self._track_middle_finger = config.pad_trigger_mode == "two_finger"
        self._swap_left_right_labels = config.swap_left_right_labels
        self._mp_hands = mp.solutions.hands
        self._hands = self._mp_hands.Hands(
            static_image_mode=False,
            max_num_hands=config.max_num_hands,
            min_detection_confidence=config.min_detection_confidence,
            min_tracking_confidence=config.min_tracking_confidence,
        )
        self._drawing = mp.solutions.drawing_utils
        self._drawing_styles = mp.solutions.drawing_styles

    def process(self, frame_bgr: np.ndarray) -> tuple[list[HandState], np.ndarray]:
        processing_frame = _resize_for_tracking(frame_bgr, self._config.processing_width)
        frame_rgb = cv2.cvtColor(processing_frame, cv2.COLOR_BGR2RGB)
        frame_rgb.flags.writeable = False
        result = self._hands.process(frame_rgb)
        overlay = frame_bgr.copy()
        if not result.multi_hand_landmarks:
            return [], overlay

        hand_states: list[HandState] = []
        handedness_list = result.multi_handedness or []

        for index, hand_landmarks in enumerate(result.multi_hand_landmarks):
            if self._config.draw_landmarks:
                self._drawing.draw_landmarks(
                    overlay,
                    hand_landmarks,
                    self._mp_hands.HAND_CONNECTIONS,
                    self._drawing_styles.get_default_hand_landmarks_style(),
                    self._drawing_styles.get_default_hand_connections_style(),
                )

            index_tip = hand_landmarks.landmark[self._mp_hands.HandLandmark.INDEX_FINGER_TIP]
            index_px = int(index_tip.x * overlay.shape[1])
            index_py = int(index_tip.y * overlay.shape[0])
            middle_pixel: tuple[int, int] | None = None
            if self._track_middle_finger:
                middle_tip = hand_landmarks.landmark[self._mp_hands.HandLandmark.MIDDLE_FINGER_TIP]
                middle_px = int(middle_tip.x * overlay.shape[1])
                middle_py = int(middle_tip.y * overlay.shape[0])
                middle_pixel = (middle_px, middle_py)
            hand_id, confidence = _hand_identity(
                handedness_list,
                index,
                swap_left_right_labels=self._swap_left_right_labels,
            )
            cv2.circle(overlay, (index_px, index_py), 10, (0, 255, 0), -1)
            if middle_pixel is not None:
                cv2.circle(overlay, middle_pixel, 10, (0, 200, 255), -1)
            cv2.putText(
                overlay,
                hand_id,
                (index_px + 12, index_py - 12),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 0),
                2,
                cv2.LINE_AA,
            )
            hand_states.append(
                HandState(
                    hand_id=hand_id,
                    index_pixel=(index_px, index_py),
                    middle_pixel=middle_pixel,
                    confidence=confidence,
                )
            )

        return hand_states, overlay

    def close(self) -> None:
        self._hands.close()


def _hand_identity(handedness_list, index: int, swap_left_right_labels: bool) -> tuple[str, float]:
    if index < len(handedness_list):
        handedness = handedness_list[index].classification[0]
        label = handedness.label.lower()
        if swap_left_right_labels:
            if label == "left":
                label = "right"
            elif label == "right":
                label = "left"
        return label, float(handedness.score)
    return f"hand_{index + 1}", 1.0


def _resize_for_tracking(frame_bgr: np.ndarray, processing_width: int | None) -> np.ndarray:
    if processing_width is None or frame_bgr.shape[1] <= processing_width:
        return frame_bgr

    scale = processing_width / frame_bgr.shape[1]
    height = max(int(round(frame_bgr.shape[0] * scale)), 1)
    return cv2.resize(frame_bgr, (processing_width, height), interpolation=cv2.INTER_AREA)
