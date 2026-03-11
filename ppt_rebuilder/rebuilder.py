"""
Rebuilder: create a new presentation with editable slides.
For flattened slides: add text boxes from layout; optionally overlay on background image (overlay mode).
For non-flattened slides: copy existing shapes (pictures and text) to preserve them.
"""
from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Any

import numpy as np
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Emu, Pt

from .config import (
    NOTEBOOKLM_CORNER_BOTTOM_RATIO,
    NOTEBOOKLM_CORNER_RIGHT_RATIO,
    OVERLAY_MODE,
)
from .layout import LayoutElement
from .reader import get_picture_blob, get_slide_width_height_emu
from .utils import blob_to_numpy, numpy_to_pil_rgb, px_to_emu

logger = logging.getLogger(__name__)


def _mask_notebooklm_corner(
    image: np.ndarray,
    right_ratio: float = NOTEBOOKLM_CORNER_RIGHT_RATIO,
    bottom_ratio: float = NOTEBOOKLM_CORNER_BOTTOM_RATIO,
) -> np.ndarray:
    """
    Mask (white fill) the bottom-right corner to remove NotebookLM logo.
    Returns a copy with that region filled white; dimensions unchanged.
    """
    out = image.copy()
    h, w = out.shape[:2]
    x0 = int(w * (1 - right_ratio))
    y0 = int(h * (1 - bottom_ratio))
    if x0 >= w or y0 >= h:
        return out
    if out.ndim == 2:
        out[y0:, x0:] = 255
    else:
        out[y0:, x0:, :] = 255
    return out


def _encode_image_to_bytes(image: np.ndarray, fmt: str = "PNG") -> bytes:
    """Encode numpy image (RGB or BGR) to bytes for insertion into pptx."""
    pil = numpy_to_pil_rgb(image)
    buf = io.BytesIO()
    pil.save(buf, format=fmt if fmt.upper() != "JPEG" else "JPEG", quality=90)
    return buf.getvalue()


def _add_text_box(
    slide: Any,
    left_emu: int,
    top_emu: int,
    width_emu: int,
    height_emu: int,
    text: str,
    font_size_pt: float = 12.0,
    bold: bool = False,
) -> None:
    """Add a single text box to the slide with the given properties."""
    shape = slide.shapes.add_textbox(
        Emu(left_emu),
        Emu(top_emu),
        Emu(width_emu),
        Emu(height_emu),
    )
    tf = shape.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text or ""
    p.font.size = Pt(font_size_pt)
    p.font.bold = bold
    p.font.name = "Arial"


def _copy_slide_pictures_only(
    source_slide: Any,
    dest_slide: Any,
) -> None:
    """
    Copy only picture shapes from source to dest (no text). Used for images-only output.
    """
    for shape in source_slide.shapes:
        try:
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                blob_ext = get_picture_blob(shape)
                if blob_ext:
                    blob, ext = blob_ext
                    left = int(shape.left)
                    top = int(shape.top)
                    width = int(shape.width)
                    height = int(shape.height)
                    dest_slide.shapes.add_picture(
                        io.BytesIO(blob),
                        Emu(left),
                        Emu(top),
                        Emu(width),
                        Emu(height),
                    )
        except Exception as e:
            logger.warning("Could not copy picture shape: %s", e)


def _copy_slide_shapes(
    source_slide: Any,
    dest_slide: Any,
    slide_width_emu: int,
    slide_height_emu: int,
) -> None:
    """
    Copy shapes from source slide to destination (for non-flattened slides).
    Copies pictures (from blob) and text frames.
    """
    for shape in source_slide.shapes:
        try:
            if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                blob_ext = get_picture_blob(shape)
                if blob_ext:
                    blob, ext = blob_ext
                    left = int(shape.left)
                    top = int(shape.top)
                    width = int(shape.width)
                    height = int(shape.height)
                    dest_slide.shapes.add_picture(
                        io.BytesIO(blob),
                        Emu(left),
                        Emu(top),
                        Emu(width),
                        Emu(height),
                    )
            elif shape.has_text_frame:
                left = int(shape.left)
                top = int(shape.top)
                width = int(shape.width)
                height = int(shape.height)
                new_shape = dest_slide.shapes.add_textbox(
                    Emu(left), Emu(top), Emu(width), Emu(height)
                )
                new_shape.text_frame.text = shape.text_frame.text or ""
                try:
                    first = shape.text_frame.paragraphs[0]
                    new_first = new_shape.text_frame.paragraphs[0]
                    new_first.font.size = first.font.size
                    new_first.font.bold = first.font.bold
                except Exception:
                    pass
        except Exception as e:
            logger.warning("Could not copy shape: %s", e)


def _rebuild_flattened_slide(
    dest_slide: Any,
    layout_elements: list[LayoutElement],
    slide_image: np.ndarray | None,
    slide_width_emu: int,
    slide_height_emu: int,
    overlay_mode: bool,
) -> None:
    """
    Add layout elements as text boxes to the slide. If overlay_mode, add slide_image
    as background first (cropped to remove NotebookLM corner), then text boxes on top.
    """
    img_h, img_w = slide_image.shape[:2] if slide_image is not None else (0, 0)

    if overlay_mode and slide_image is not None and img_w > 0 and img_h > 0:
        # Mask NotebookLM corner (white fill) and add as full-slide background
        masked = _mask_notebooklm_corner(slide_image)
        img_bytes = _encode_image_to_bytes(masked)
        dest_slide.shapes.add_picture(
            io.BytesIO(img_bytes),
            Emu(0),
            Emu(0),
            Emu(slide_width_emu),
            Emu(slide_height_emu),
        )

    for el in layout_elements:
        x1, y1, x2, y2 = el.bbox
        w_px = max(10, x2 - x1)
        h_px = max(10, y2 - y1)
        if img_w <= 0 or img_h <= 0:
            continue
        left_emu, top_emu, width_emu, height_emu = px_to_emu(
            x1, y1, w_px, h_px,
            img_w, img_h,
            slide_width_emu, slide_height_emu,
        )
        # Ensure minimum size for readability (e.g. ~0.4" min width)
        width_emu = max(width_emu, 36000)
        height_emu = max(height_emu, 18000)
        _add_text_box(
            dest_slide,
            left_emu,
            top_emu,
            width_emu,
            height_emu,
            el.text,
            font_size_pt=el.font_size_pt,
            bold=el.is_bold,
        )


def _rebuild_flattened_slide_images_only(
    dest_slide: Any,
    slide_image: np.ndarray | None,
    slide_width_emu: int,
    slide_height_emu: int,
) -> None:
    """
    Add only the (masked) slide image to the slide—no text boxes. For images-only output.
    """
    if slide_image is None:
        return
    img_h, img_w = slide_image.shape[:2]
    if img_w <= 0 or img_h <= 0:
        return
    masked = _mask_notebooklm_corner(slide_image)
    img_bytes = _encode_image_to_bytes(masked)
    dest_slide.shapes.add_picture(
        io.BytesIO(img_bytes),
        Emu(0),
        Emu(0),
        Emu(slide_width_emu),
        Emu(slide_height_emu),
    )


def build_presentation(
    source_prs: Presentation,
    slide_results: list[tuple[bool, list[LayoutElement] | None, np.ndarray | None]],
    output_path: str | Path,
    overlay_mode: bool = OVERLAY_MODE,
    images_only: bool = False,
) -> None:
    """
    Build a new presentation from detection + layout results.
    slide_results: list of (is_flattened, layout_elements_or_none, slide_image_or_none) per slide.
    If images_only is True, only slide images are added (no text boxes); NotebookLM corner is still masked.
    """
    output_path = Path(output_path)
    slide_width_emu, slide_height_emu = get_slide_width_height_emu(source_prs)
    dest_prs = Presentation()
    dest_prs.slide_width = slide_width_emu
    dest_prs.slide_height = slide_height_emu

    # Use blank layout: index 2 is often blank in default theme; fallback to last or first
    layouts = dest_prs.slide_layouts
    try:
        blank_layout = layouts[2] if len(layouts) > 2 else layouts[0]
    except IndexError:
        blank_layout = layouts[0]
    for slide_idx, (is_flattened, layout_elements, slide_image) in enumerate(slide_results):
        dest_slide = dest_prs.slides.add_slide(blank_layout)
        if is_flattened:
            if images_only:
                _rebuild_flattened_slide_images_only(
                    dest_slide,
                    slide_image,
                    slide_width_emu,
                    slide_height_emu,
                )
            else:
                _rebuild_flattened_slide(
                    dest_slide,
                    layout_elements or [],
                    slide_image,
                    slide_width_emu,
                    slide_height_emu,
                    overlay_mode,
                )
        else:
            source_slide = source_prs.slides[slide_idx]
            if images_only:
                _copy_slide_pictures_only(source_slide, dest_slide)
            else:
                _copy_slide_shapes(
                    source_slide,
                    dest_slide,
                    slide_width_emu,
                    slide_height_emu,
                )
    dest_prs.save(str(output_path))
    logger.info("Saved presentation to %s", output_path)
