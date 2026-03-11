"""
Utility functions: EMU/px conversion, image I/O, logging helpers.
"""
from __future__ import annotations

import io
import logging
from typing import Any

import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


def px_to_emu(
    left_px: float,
    top_px: float,
    width_px: float,
    height_px: float,
    image_width_px: int,
    image_height_px: int,
    slide_width_emu: int,
    slide_height_emu: int,
) -> tuple[int, int, int, int]:
    """
    Convert a rectangle from pixel coordinates (in slide image space) to EMU.
    Returns (left_emu, top_emu, width_emu, height_emu).
    """
    if image_width_px <= 0 or image_height_px <= 0:
        raise ValueError("Image dimensions must be positive")
    scale_x = slide_width_emu / image_width_px
    scale_y = slide_height_emu / image_height_px
    left_emu = int(left_px * scale_x)
    top_emu = int(top_px * scale_y)
    width_emu = int(width_px * scale_x)
    height_emu = int(height_px * scale_y)
    return left_emu, top_emu, width_emu, height_emu


def blob_to_numpy(blob: bytes, ext: str | None = None) -> np.ndarray:
    """
    Load image from bytes (e.g. from python-pptx shape.image.blob) into a numpy array (RGB).
    """
    img = Image.open(io.BytesIO(blob))
    if img.mode != "RGB":
        img = img.convert("RGB")
    return np.array(img)


def numpy_to_pil_rgb(arr: np.ndarray) -> Image.Image:
    """Convert numpy array (RGB or BGR) to PIL Image RGB."""
    if arr.ndim == 2:
        return Image.fromarray(arr).convert("RGB")
    if arr.shape[2] == 3:
        # OpenCV uses BGR
        try:
            import cv2
            if arr.dtype == np.uint8:
                arr = cv2.cvtColor(arr, cv2.COLOR_BGR2RGB)
        except Exception:
            pass
        return Image.fromarray(arr)
    return Image.fromarray(arr).convert("RGB")


def save_debug_image(arr: np.ndarray, path: str) -> None:
    """Save a numpy image (RGB or grayscale) to path for debugging."""
    if arr.ndim == 2:
        Image.fromarray(arr).save(path)
    else:
        numpy_to_pil_rgb(arr).save(path)
    logger.debug("Saved debug image: %s", path)


def get_slide_dimensions_emu(prs: Any) -> tuple[int, int]:
    """
    Get presentation slide dimensions in EMU. Uses presentation's slide width/height
    if available, else defaults.
    """
    from .config import DEFAULT_SLIDE_HEIGHT_EMU, DEFAULT_SLIDE_WIDTH_EMU
    try:
        w = getattr(prs, "slide_width", None) or DEFAULT_SLIDE_WIDTH_EMU
        h = getattr(prs, "slide_height", None) or DEFAULT_SLIDE_HEIGHT_EMU
        return int(w), int(h)
    except Exception:
        return DEFAULT_SLIDE_WIDTH_EMU, DEFAULT_SLIDE_HEIGHT_EMU
