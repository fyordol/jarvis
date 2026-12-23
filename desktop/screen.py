"""Скриншот для агента и перевод его координат в экранные."""
from __future__ import annotations

import base64
import io

from core.config import get
from core.paths import BUS_DIR

SCREEN = BUS_DIR / "screen.jpg"


def capture() -> tuple[str, int, int, int, int]:
    """(jpeg base64, ширина и высота картинки, ширина и высота экрана). Кладёт копию в bus/screen.jpg."""
    import pyautogui
    from PIL import Image

    screen_w, screen_h = pyautogui.size()
    img = pyautogui.screenshot().convert("RGB")
    max_size = int(get("screen.max_size", 1280))
    if max(img.size) > max_size:
        scale = max_size / max(img.size)
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.Resampling.BILINEAR)
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=int(get("screen.jpeg_quality", 75)))
    BUS_DIR.mkdir(parents=True, exist_ok=True)
    SCREEN.write_bytes(buffer.getvalue())
    return base64.b64encode(buffer.getvalue()).decode(), img.width, img.height, screen_w, screen_h


def to_screen(x: float, y: float, frame: tuple[int, int], screen: tuple[int, int]) -> tuple[int, int]:
    """x, y в системе frame (пиксели картинки или сетка 1000×1000) → пиксели экрана."""
    sx = int(float(x) * screen[0] / max(1, frame[0]))
    sy = int(float(y) * screen[1] / max(1, frame[1]))
    return max(0, min(screen[0] - 1, sx)), max(0, min(screen[1] - 1, sy))
