"""Fast Windows screen capture and JPEG compression for grid, focus, demo, and Full HD screenshots."""

from __future__ import annotations

import base64
import io
from typing import Any

import mss
from PIL import Image

STREAM_PROFILES: dict[str, dict[str, Any]] = {
    "grid": {
        "max_width": 380,
        "quality": 45,
        "interval_sec": 3.0,
    },
    "focus": {
        "max_width": 1600,
        "quality": 82,
        "interval_sec": 0.25,
    },
    "demo": {
        "max_width": 1920,
        "quality": 85,
        "interval_sec": 0.3,
    },
}


def capture_screen_frame(mode: str = "grid") -> dict[str, Any] | None:
    """Capture the primary monitor and return a base64 JPEG payload."""
    profile = STREAM_PROFILES.get(mode)
    if profile is None:
        return None

    with mss.mss() as sct:
        monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
        raw = sct.grab(monitor)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    orig_w, orig_h = img.size
    max_w = int(profile["max_width"])
    if orig_w > max_w:
        scale = max_w / float(orig_w)
        new_size = (max_w, max(1, int(orig_h * scale)))
        resampler = Image.Resampling.LANCZOS if mode in ("focus", "demo") else Image.Resampling.BILINEAR
        img = img.resize(new_size, resampler)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=int(profile["quality"]), optimize=(mode in ("focus", "demo")))
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return {
        "mode": mode,
        "image_b64": b64,
        "width": img.size[0],
        "height": img.size[1],
        "orig_width": orig_w,
        "orig_height": orig_h,
    }


def capture_full_hd_png_bytes() -> bytes:
    """Capture primary monitor at native full resolution as crisp PNG bytes."""
    with mss.mss() as sct:
        monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
        raw = sct.grab(monitor)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
