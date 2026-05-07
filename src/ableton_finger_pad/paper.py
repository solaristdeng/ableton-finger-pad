from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .config import PaperConfig


@dataclass
class PaperCalibrator:
    paper: PaperConfig

    def __post_init__(self) -> None:
        self.points: list[tuple[int, int]] = []
        self.matrix: np.ndarray | None = None
        self.window_name = "Finger Pad"
        self.detected_markers: dict[int, np.ndarray] = {}
        self._aruco_dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        self._aruco_detector = cv2.aruco.ArucoDetector(self._aruco_dictionary, cv2.aruco.DetectorParameters())

    def handle_click(self, event: int, x: int, y: int, _flags: int, _userdata: object) -> None:
        if event != cv2.EVENT_LBUTTONDOWN:
            return
        if len(self.points) >= 4:
            self.reset()
        self.points.append((x, y))
        if len(self.points) == 4:
            self._build_matrix_from_paper_corners()

    def auto_calibrate(self, frame: np.ndarray) -> bool:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        corners, ids, _rejected = self._aruco_detector.detectMarkers(gray)
        self.detected_markers.clear()
        if ids is None:
            return False

        for marker_corners, marker_id in zip(corners, ids.flatten()):
            marker_id = int(marker_id)
            if marker_id in self.paper.calibration_marker_ids:
                self.detected_markers[marker_id] = marker_corners[0]

        if not all(marker_id in self.detected_markers for marker_id in self.paper.calibration_marker_ids):
            return False

        source_points: list[list[float]] = []
        destination_points: list[list[float]] = []
        for marker_id in self.paper.calibration_marker_ids:
            source_points.extend(self.detected_markers[marker_id].tolist())
            destination_points.extend(self._destination_marker_corners(marker_id))

        matrix, _mask = cv2.findHomography(
            np.array(source_points, dtype=np.float32),
            np.array(destination_points, dtype=np.float32),
            method=0,
        )
        if matrix is None:
            return False

        self.matrix = matrix
        self.points.clear()
        return True

    def draw_overlay(self, frame: np.ndarray) -> np.ndarray:
        output = frame.copy()
        for marker_id, marker_corners in self.detected_markers.items():
            polygon = np.array(marker_corners, dtype=np.int32)
            cv2.polylines(output, [polygon], True, (0, 255, 0), 2)
            anchor = tuple(polygon[0])
            cv2.putText(
                output,
                f"id {marker_id}",
                (anchor[0] + 6, anchor[1] - 6),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2,
                cv2.LINE_AA,
            )
        for index, point in enumerate(self.points):
            cv2.circle(output, point, 8, (0, 255, 255), -1)
            cv2.putText(
                output,
                str(index + 1),
                (point[0] + 8, point[1] - 8),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 255),
                2,
                cv2.LINE_AA,
            )
        if len(self.points) >= 2:
            cv2.polylines(output, [np.array(self.points, dtype=np.int32)], False, (0, 255, 255), 2)
        return output

    @property
    def is_ready(self) -> bool:
        return self.matrix is not None

    def transform_point(self, point: tuple[float, float]) -> tuple[float, float] | None:
        if self.matrix is None:
            return None
        source = np.array([[[point[0], point[1]]]], dtype=np.float32)
        transformed = cv2.perspectiveTransform(source, self.matrix)
        x_mm, y_mm = transformed[0][0]
        return float(x_mm), float(y_mm)

    def reset(self) -> None:
        self.points.clear()
        self.matrix = None
        self.detected_markers.clear()

    def _build_matrix_from_paper_corners(self) -> None:
        source = np.array(self.points, dtype=np.float32)
        destination = np.array(
            [
                [0.0, 0.0],
                [self.paper.width, 0.0],
                [self.paper.width, self.paper.height],
                [0.0, self.paper.height],
            ],
            dtype=np.float32,
        )
        self.matrix = cv2.getPerspectiveTransform(source, destination)

    def _destination_marker_corners(self, marker_id: int) -> list[list[float]]:
        size = self.paper.calibration_marker_size_mm
        margin = self.paper.calibration_marker_margin_mm
        right = self.paper.width - margin - size
        bottom = self.paper.height - margin - size
        origin_by_marker = {
            self.paper.calibration_marker_ids[0]: (margin, margin),
            self.paper.calibration_marker_ids[1]: (right, margin),
            self.paper.calibration_marker_ids[2]: (right, bottom),
            self.paper.calibration_marker_ids[3]: (margin, bottom),
        }
        origin_x, origin_y = origin_by_marker[marker_id]
        return [
            [origin_x, origin_y],
            [origin_x + size, origin_y],
            [origin_x + size, origin_y + size],
            [origin_x, origin_y + size],
        ]
