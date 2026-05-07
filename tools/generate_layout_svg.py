from __future__ import annotations

import argparse
import base64
from pathlib import Path
import sys

import cv2

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ableton_finger_pad.config import load_config


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate printable SVG layout from config")
    parser.add_argument("--config", default=str(Path("config") / "example_config.json"))
    parser.add_argument("--output", default=str(Path("output") / "paper_layout.svg"))
    args = parser.parse_args()

    config = load_config(args.config)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(build_svg(config), encoding="utf-8")
    print(output_path)
    return 0


def build_svg(config) -> str:
    paper_w = config.paper.width
    paper_h = config.paper.height
    blocks = []
    for zone in config.zones:
        fill = "white"
        stroke = "#111"
        blocks.append(
            f'<rect x="{zone.x}" y="{zone.y}" width="{zone.width}" height="{zone.height}" '
            f'rx="4" ry="4" fill="{fill}" stroke="{stroke}" stroke-width="1.2" />'
        )
        if zone.kind == "pad":
            blocks.append(
                f'<text x="{zone.x + zone.width / 2}" y="{zone.y + zone.height / 2}" '
                f'font-family="Arial, sans-serif" font-size="7" font-weight="700" text-anchor="middle" dominant-baseline="middle" '
                f'fill="{stroke}">{zone.label}</text>'
            )
        else:
            blocks.append(
                f'<text x="{zone.x + zone.width / 2}" y="{zone.y + zone.height / 2}" '
                f'font-family="Arial, sans-serif" font-size="8" font-weight="700" text-anchor="middle" dominant-baseline="middle" '
                f'fill="{stroke}">{zone.label}</text>'
            )

    marker_blocks = []
    marker_size = config.paper.calibration_marker_size_mm
    marker_margin = config.paper.calibration_marker_margin_mm
    marker_positions = [
        (config.paper.calibration_marker_ids[0], marker_margin, marker_margin, "TL"),
        (config.paper.calibration_marker_ids[1], paper_w - marker_margin - marker_size, marker_margin, "TR"),
        (config.paper.calibration_marker_ids[2], paper_w - marker_margin - marker_size, paper_h - marker_margin - marker_size, "BR"),
        (config.paper.calibration_marker_ids[3], marker_margin, paper_h - marker_margin - marker_size, "BL"),
    ]
    for marker_id, x, y, label in marker_positions:
        marker_blocks.append(
            f'<rect x="{x - 2}" y="{y - 2}" width="{marker_size + 4}" height="{marker_size + 4}" '
            f'fill="white" stroke="#111" stroke-width="0.8" />'
        )
        marker_blocks.append(
            f'<image x="{x}" y="{y}" width="{marker_size}" height="{marker_size}" '
            f'href="{build_marker_data_uri(marker_id)}" preserveAspectRatio="none" />'
        )
        marker_blocks.append(
            f'<text x="{x + marker_size / 2}" y="{y - 3.5}" font-family="Arial, sans-serif" '
            f'font-size="4.5" text-anchor="middle" fill="#111">{label} / ID {marker_id}</text>'
        )

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{paper_w}mm" height="{paper_h}mm" viewBox="0 0 {paper_w} {paper_h}">
  <rect x="0.5" y="0.5" width="{paper_w - 1}" height="{paper_h - 1}" fill="white" stroke="#111" stroke-width="1"/>
  <text x="{paper_w / 2}" y="11" font-family="Arial, sans-serif" font-size="6" font-weight="700" text-anchor="middle" fill="#111">
    Ableton Finger Pad Template
  </text>
  <text x="{paper_w / 2}" y="{paper_h - 8}" font-family="Arial, sans-serif" font-size="5" text-anchor="middle" fill="#111">
    Show all 4 corner markers to camera, then press C only if auto calibration does not lock in.
  </text>
  {''.join(marker_blocks)}
  {''.join(blocks)}
</svg>
"""
def build_marker_data_uri(marker_id: int, pixels: int = 220) -> str:
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    marker = cv2.aruco.generateImageMarker(dictionary, marker_id, pixels)
    ok, encoded = cv2.imencode(".png", marker)
    if not ok:
        raise RuntimeError(f"Unable to encode marker {marker_id}")
    payload = base64.b64encode(encoded.tobytes()).decode("ascii")
    return f"data:image/png;base64,{payload}"


if __name__ == "__main__":
    raise SystemExit(main())
