from __future__ import annotations

import threading
import time

import cv2
import numpy as np

from .config import CameraConfig


class CameraStream:
    def __init__(self, config: CameraConfig) -> None:
        self._capture = cv2.VideoCapture(config.index)
        self._capture.set(cv2.CAP_PROP_FRAME_WIDTH, config.width)
        self._capture.set(cv2.CAP_PROP_FRAME_HEIGHT, config.height)
        if config.buffer_size is not None:
            self._capture.set(cv2.CAP_PROP_BUFFERSIZE, config.buffer_size)
        if not self._capture.isOpened():
            raise RuntimeError("Unable to open camera")

        self._latest_frame_only = config.latest_frame_only
        self._frame_lock = threading.Lock()
        self._frame_ready = threading.Event()
        self._latest_frame: np.ndarray | None = None
        self._closed = False
        self._reader: threading.Thread | None = None

        if self._latest_frame_only:
            self._reader = threading.Thread(target=self._reader_loop, name="camera-reader", daemon=True)
            self._reader.start()

    def read(self) -> tuple[bool, np.ndarray | None]:
        if not self._latest_frame_only:
            ok, frame = self._capture.read()
            return ok, frame

        if not self._frame_ready.wait(timeout=1.0):
            return False, None
        with self._frame_lock:
            frame = self._latest_frame
        if frame is None:
            return False, None
        return True, frame

    def close(self) -> None:
        self._closed = True
        if self._reader is not None:
            self._reader.join(timeout=1.0)
        self._capture.release()

    def _reader_loop(self) -> None:
        while not self._closed:
            ok, frame = self._capture.read()
            if not ok:
                time.sleep(0.005)
                continue
            with self._frame_lock:
                self._latest_frame = frame
            self._frame_ready.set()
