"""
Load PowerPoint presentations and expose slides, shapes, and dimensions.
Uses python-pptx; no rendering, only structure and embedded blobs.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Iterator

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.slide import Slide

from .config import DEFAULT_SLIDE_HEIGHT_EMU, DEFAULT_SLIDE_WIDTH_EMU

logger = logging.getLogger(__name__)


def load_presentation(path: str | Path) -> Presentation:
    """Load a .pptx file and return a python-pptx Presentation object."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    if path.suffix.lower() != ".pptx":
        logger.warning("File does not have .pptx extension: %s", path)
    return Presentation(str(path))


def get_slide_width_height_emu(prs: Presentation) -> tuple[int, int]:
    """Return (slide_width_emu, slide_height_emu) for the presentation."""
    try:
        w = prs.slide_width
        h = prs.slide_height
        return int(w), int(h)
    except Exception:
        return DEFAULT_SLIDE_WIDTH_EMU, DEFAULT_SLIDE_HEIGHT_EMU


def iter_slides(prs: Presentation) -> Iterator[tuple[int, Slide]]:
    """Yield (0-based slide index, slide) for each slide in the presentation."""
    for idx, slide in enumerate(prs.slides):
        yield idx, slide


def get_shape_info(shape: Any) -> dict[str, Any]:
    """
    Return a small dict describing a shape: type, has_text, has_image, position, size.
    Position/size in EMU (left, top, width, height).
    """
    info: dict[str, Any] = {
        "shape_type": getattr(shape.shape_type, "name", str(shape.shape_type)),
        "has_text": False,
        "has_image": False,
        "left": None,
        "top": None,
        "width": None,
        "height": None,
    }
    try:
        info["left"] = int(shape.left)
        info["top"] = int(shape.top)
        info["width"] = int(shape.width)
        info["height"] = int(shape.height)
    except Exception:
        pass
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        info["has_image"] = True
        try:
            _ = shape.image.blob
        except Exception:
            info["has_image"] = False
    if shape.has_text_frame:
        try:
            tf = shape.text_frame
            text = (tf.text or "").strip()
            info["has_text"] = bool(text)
        except Exception:
            pass
    return info


def get_slide_shapes(slide: Slide) -> list[dict[str, Any]]:
    """Return list of shape info dicts for the slide."""
    return [get_shape_info(s) for s in slide.shapes]


def get_picture_blob(shape: Any) -> tuple[bytes, str] | None:
    """
    If the shape is a picture, return (image_blob, extension). Otherwise None.
    Extension is e.g. 'png', 'jpeg' without dot.
    """
    if getattr(shape, "shape_type", None) != MSO_SHAPE_TYPE.PICTURE:
        return None
    try:
        img = shape.image
        blob = img.blob
        ext = (img.ext or "png").lstrip(".")
        return blob, ext
    except Exception:
        return None
