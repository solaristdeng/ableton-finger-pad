from __future__ import annotations

import heapq
import threading
import time
from dataclasses import dataclass
from typing import Any

import mido
from pythonosc.udp_client import SimpleUDPClient

from .config import ActionConfig, AppConfig


class OscOutput:
    def __init__(self, host: str, port: int) -> None:
        self._client = SimpleUDPClient(host, port)

    def send(self, address: str, *args: Any) -> None:
        self._client.send_message(address, list(args))


class MidiOutput:
    def __init__(self, output_name: str) -> None:
        available = mido.get_output_names()
        if output_name not in available:
            available_text = ", ".join(available) if available else "(no MIDI outputs found)"
            raise ValueError(
                f"MIDI output '{output_name}' was not found. Available outputs: {available_text}"
            )
        self.output_name = output_name
        self._port = mido.open_output(output_name)
        self._cv = threading.Condition()
        self._pending: list[tuple[float, int, mido.Message]] = []
        self._next_event_id = 0
        self._closed = False
        self._worker = threading.Thread(target=self._worker_loop, name="midi-output", daemon=True)
        self._worker.start()

    def send_note(self, note: int, velocity: int, duration_ms: int, channel: int) -> None:
        now = time.monotonic()
        note_on = mido.Message("note_on", note=note, velocity=velocity, channel=channel)
        note_off = mido.Message("note_off", note=note, velocity=0, channel=channel)
        off_at = now + max(duration_ms, 1) / 1000.0
        with self._cv:
            self._push_event(now, note_on)
            self._push_event(off_at, note_off)
            self._cv.notify()

    def close(self) -> None:
        with self._cv:
            self._closed = True
            self._cv.notify_all()
        self._worker.join(timeout=1.0)
        self._port.close()

    def _push_event(self, send_at: float, message: mido.Message) -> None:
        heapq.heappush(self._pending, (send_at, self._next_event_id, message))
        self._next_event_id += 1

    def _worker_loop(self) -> None:
        while True:
            with self._cv:
                while not self._closed and not self._pending:
                    self._cv.wait()
                if self._closed and not self._pending:
                    return

                send_at, _event_id, message = self._pending[0]
                now = time.monotonic()
                delay = send_at - now
                if delay > 0:
                    self._cv.wait(timeout=delay)
                    continue
                heapq.heappop(self._pending)

            self._port.send(message)


@dataclass
class OutputRouter:
    config: AppConfig

    def __post_init__(self) -> None:
        self.osc = OscOutput(self.config.osc.host, self.config.osc.port)
        self.midi = None
        print(f"[midi] available outputs: {mido.get_output_names()}", flush=True)
        if self.config.midi.enabled:
            if not self.config.midi.output_name:
                raise ValueError("MIDI is enabled but no output_name is configured")
            self.midi = MidiOutput(self.config.midi.output_name)
            print(f"[midi] opened output: {self.config.midi.output_name}", flush=True)
        else:
            print("[midi] disabled", flush=True)

    def close(self) -> None:
        if self.midi is not None:
            self.midi.close()

    def trigger(self, action: ActionConfig, value: float | None = None) -> None:
        kind = action.type
        payload = action.payload

        if kind == "clip_slot_fire":
            self.osc.send("/live/clip_slot/fire", int(payload["track"]), int(payload["scene"]))
            return

        if kind == "clip_fire":
            self.osc.send("/live/clip/fire", int(payload["track"]), int(payload["clip"]))
            return

        if kind == "device_parameter":
            if value is None:
                raise ValueError("device_parameter action requires a value")
            mapped_value = _map_range(
                value=value,
                minimum=float(payload.get("min", 0.0)),
                maximum=float(payload.get("max", 1.0)),
                invert=bool(payload.get("invert", False)),
            )
            self.osc.send(
                "/live/device/set/parameter/value",
                int(payload["track"]),
                int(payload["device"]),
                int(payload["parameter"]),
                float(mapped_value),
            )
            return

        if kind == "osc_message":
            args = payload.get("args", [])
            self.osc.send(str(payload["address"]), *args)
            return

        if kind == "midi_note":
            if self.midi is None:
                raise RuntimeError("midi_note action requested but MIDI output is not enabled")
            note = int(payload["note"])
            velocity = int(payload.get("velocity", 100))
            duration_ms = int(payload.get("duration_ms", 120))
            channel = int(payload.get("channel", 0))
            self.midi.send_note(
                note=note,
                velocity=velocity,
                duration_ms=duration_ms,
                channel=channel,
            )
            return

        raise ValueError(f"Unsupported action type: {kind}")


def _map_range(value: float, minimum: float, maximum: float, invert: bool) -> float:
    clamped = min(max(value, 0.0), 1.0)
    if invert:
        clamped = 1.0 - clamped
    return minimum + clamped * (maximum - minimum)
