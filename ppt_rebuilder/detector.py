"""
Detect whether a slide is image-based (flattened) and extract the slide image.
If the slide has editable text frames, it is not flattened. If it has a single
full-slide picture (or mostly pictures), we treat it as flattened and use that image.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import numpy as np
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.slide import Slide

from .config import FLATTENED_IMAGE_AREA_RATIO
from .reader import get_picture_blob, get_shape_info, get_slide_shapes
from .utils import blob_to_numpy

logger = logging.getLogger(__name__)


@dataclass
class SlideDetectionResult:
    """Result of classifying a single slide."""
    is_flattened: bool
    slide_image: np.ndarray | None
    source_shape: Any | None  # python-pptx Shape if we used its image


def _slide_area_emu(slide_width_emu: int, slide_height_emu: int) -> float:
    """Slide area in EMU² (for ratio comparison)."""
    return float(slide_width_emu * slide_height_emu)


def _shape_area_emu(shape_info: dict[str, Any]) -> float:
    """Shape area from info dict; 0 if dimensions missing."""
    w = shape_info.get("width") or 0
    h = shape_info.get("height") or 0
    return float(w * h)


def _is_full_slide_picture(
    shape_info: dict[str, Any],
    slide_width_emu: int,
    slide_height_emu: int,
    area_ratio: float = FLATTENED_IMAGE_AREA_RATIO,
) -> bool:
    """True if this shape is a picture covering at least area_ratio of the slide."""
    if not shape_info.get("has_image"):
        return False
    area = _shape_area_emu(shape_info)
    total = _slide_area_emu(slide_width_emu, slide_height_emu)
    if total <= 0:
        return False
    return (area / total) >= area_ratio


def detect_slide(
    slide: Slide,
    slide_width_emu: int,
    slide_height_emu: int,
    area_ratio: float = FLATTENED_IMAGE_AREA_RATIO,
) -> SlideDetectionResult:
    """
    Determine if the slide is image-based (flattened) and, if so, extract the slide image.
    - If the slide has any text frame with non-empty text → not flattened (editable).
    - If there is a single picture covering a large fraction of the slide → flattened; use its blob.
    - If multiple large pictures and no text → flattened; use the largest picture.
    """
    shapes_info = get_slide_shapes(slide)
    has_editable_text = any(s.get("has_text") for s in shapes_info)
    if has_editable_text:
        return SlideDetectionResult(
            is_flattened=False,
            slide_image=None,
            source_shape=None,
        )

    total_area = _slide_area_emu(slide_width_emu, slide_height_emu)
    picture_shapes: list[tuple[Any, dict[str, Any]]] = []
    for shape in slide.shapes:
        info = get_shape_info(shape)
        if not info.get("has_image"):
            continue
        picture_shapes.append((shape, info))

    if not picture_shapes:
        # No pictures and no text: could be blank or shapes-only. Treat as not flattened.
        return SlideDetectionResult(
            is_flattened=False,
            slide_image=None,
            source_shape=None,
        )

    # Prefer one full-slide picture
    for shape, info in picture_shapes:
        if _is_full_slide_picture(info, slide_width_emu, slide_height_emu, area_ratio):
            blob_ext = get_picture_blob(shape)
            if blob_ext:
                blob, ext = blob_ext
                try:
                    arr = blob_to_numpy(blob, ext)
                    return SlideDetectionResult(
                        is_flattened=True,
                        slide_image=arr,
                        source_shape=shape,
                    )
                except Exception as e:
                    logger.warning("Failed to load slide image from shape: %s", e)

    # Otherwise use largest picture (multiple large images, no text)
    def area_key(item: tuple[Any, dict[str, Any]]) -> float:
        return _shape_area_emu(item[1])

    picture_shapes.sort(key=area_key, reverse=True)
    shape, _ = picture_shapes[0]
    blob_ext = get_picture_blob(shape)
    if blob_ext:
        blob, ext = blob_ext
        try:
            arr = blob_to_numpy(blob, ext)
            return SlideDetectionResult(
                is_flattened=True,
                slide_image=arr,
                source_shape=shape,
            )
        except Exception as e:
            logger.warning("Failed to load slide image from largest picture: %s", e)

    return SlideDetectionResult(
        is_flattened=True,
        slide_image=None,
        source_shape=None,
    )
