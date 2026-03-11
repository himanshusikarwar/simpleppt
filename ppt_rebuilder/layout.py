"""
Layout analysis: group OCR items into title, body, bullet blocks; assign reading order;
estimate font size; filter out NotebookLM corner and text.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from .config import (
    NOTEBOOKLM_CORNER_BOTTOM_RATIO,
    NOTEBOOKLM_CORNER_RIGHT_RATIO,
    NOTEBOOKLM_TEXT_FILTER,
)
from .ocr_engine import OCRItem

logger = logging.getLogger(__name__)


@dataclass
class LayoutElement:
    """One logical block of text for the slide (title, body, or bullet block)."""
    type: str  # "title" | "body" | "bullet_block" | "caption"
    text: str
    bbox: tuple[float, float, float, float]  # x1, y1, x2, y2
    font_size_pt: float
    alignment: str  # "left" | "center" | "right"
    order: int
    is_bold: bool = False


def _bbox_center(bbox: tuple[float, float, float, float]) -> tuple[float, float]:
    x1, y1, x2, y2 = bbox
    return ((x1 + x2) / 2, (y1 + y2) / 2)


def _bbox_area(bbox: tuple[float, float, float, float]) -> float:
    x1, y1, x2, y2 = bbox
    return max(0, (x2 - x1) * (y2 - y1))


def _in_notebooklm_corner(
    bbox: tuple[float, float, float, float],
    image_width: int,
    image_height: int,
    right_ratio: float = NOTEBOOKLM_CORNER_RIGHT_RATIO,
    bottom_ratio: float = NOTEBOOKLM_CORNER_BOTTOM_RATIO,
) -> bool:
    """True if bbox centroid or any part lies in the bottom-right corner (NotebookLM logo area)."""
    x1, y1, x2, y2 = bbox
    cx, cy = _bbox_center(bbox)
    right_edge = image_width * (1 - right_ratio)
    bottom_edge = image_height * (1 - bottom_ratio)
    return cx >= right_edge or cy >= bottom_edge or x1 >= right_edge or y1 >= bottom_edge


def _text_contains_notebooklm(text: str, filter_substring: str = NOTEBOOKLM_TEXT_FILTER) -> bool:
    return filter_substring.lower() in (text or "").lower()


def filter_notebooklm(
    items: list[OCRItem],
    image_width: int,
    image_height: int,
) -> list[OCRItem]:
    """
    Remove OCR items that fall in the bottom-right corner or contain 'notebooklm'.
    """
    filtered: list[OCRItem] = []
    for item in items:
        if _text_contains_notebooklm(item.text):
            continue
        if _in_notebooklm_corner(item.bbox, image_width, image_height):
            continue
        filtered.append(item)
    return filtered


def _merge_bbox(boxes: list[tuple[float, float, float, float]]) -> tuple[float, float, float, float]:
    if not boxes:
        return (0, 0, 0, 0)
    x1 = min(b[0] for b in boxes)
    y1 = min(b[1] for b in boxes)
    x2 = max(b[2] for b in boxes)
    y2 = max(b[3] for b in boxes)
    return (x1, y1, x2, y2)


def _bbox_height(bbox: tuple[float, float, float, float]) -> float:
    return max(0, bbox[3] - bbox[1])


def _height_to_pt(height_px: float, ref_height_px: float = 40.0, ref_pt: float = 24.0) -> float:
    """Heuristic: map bbox height in px to approximate font size in pt."""
    if ref_height_px <= 0:
        return 12.0
    return max(8, min(72, (height_px / ref_height_px) * ref_pt))


def _cluster_left_edges(items: list[OCRItem], num_bins: int = 5) -> list[list[OCRItem]]:
    """Group items by similar left edge (for bullet indent levels)."""
    if not items:
        return []
    lefts = [item.bbox[0] for item in items]
    min_left = min(lefts)
    max_left = max(lefts)
    if max_left <= min_left:
        return [items]
    bin_width = (max_left - min_left) / num_bins + 1e-6
    bins: dict[int, list[OCRItem]] = {}
    for item in items:
        idx = int((item.bbox[0] - min_left) / bin_width)
        idx = min(idx, num_bins - 1)
        bins.setdefault(idx, []).append(item)
    # Return groups in order of left position
    keys = sorted(bins.keys(), key=lambda k: min(it.bbox[0] for it in bins[k]))
    return [bins[k] for k in keys]


def _group_into_lines(items: list[OCRItem], line_threshold_px: float = 25.0) -> list[list[OCRItem]]:
    """Group items by vertical proximity into lines (same line = similar top)."""
    if not items:
        return []
    sorted_items = sorted(items, key=lambda it: (it.bbox[1], it.bbox[0]))
    lines: list[list[OCRItem]] = []
    current: list[OCRItem] = [sorted_items[0]]
    for item in sorted_items[1:]:
        prev_bottom = current[-1].bbox[3]
        curr_top = item.bbox[1]
        if curr_top - prev_bottom <= line_threshold_px:
            current.append(item)
        else:
            lines.append(current)
            current = [item]
    if current:
        lines.append(current)
    return lines


def _classify_block(
    line_groups: list[list[OCRItem]],
    image_height: int,
    top_ratio_title: float = 0.20,
    bottom_ratio_caption: float = 0.85,
) -> str:
    """Classify as title (top), body/bullet (middle), or caption (bottom)."""
    if not line_groups:
        return "body"
    first_bbox = line_groups[0][0].bbox
    top = first_bbox[1]
    if top < image_height * top_ratio_title:
        return "title"
    if top >= image_height * bottom_ratio_caption:
        return "caption"
    return "body"


def analyze_layout(
    items: list[OCRItem],
    image_width: int,
    image_height: int,
) -> list[LayoutElement]:
    """
    Group OCR items into layout elements: title, body, bullet blocks.
    Apply NotebookLM filter, then cluster by position and left-edge for bullets.
    """
    filtered = filter_notebooklm(items, image_width, image_height)
    if not filtered:
        return []

    # Sort by reading order (top, then left)
    filtered.sort(key=lambda it: (it.bbox[1], it.bbox[0]))

    # Group into lines
    lines = _group_into_lines(filtered)
    if not lines:
        return []

    # Build blocks: consecutive lines that belong together (same indent family -> bullet block)
    elements: list[LayoutElement] = []
    order = 0
    i = 0
    while i < len(lines):
        line_items = lines[i]
        line_bbox = _merge_bbox([it.bbox for it in line_items])
        line_text = " ".join(it.text for it in line_items).strip()
        line_height = _bbox_height(line_bbox)
        font_pt = _height_to_pt(line_height)

        block_type = _classify_block(lines[i : i + 1], image_height)
        # Heuristic: title = first block in top 20% and larger font
        if i == 0 and line_bbox[1] < image_height * 0.25 and line_height > image_height * 0.04:
            block_type = "title"

        # Alignment from left position
        cx = (line_bbox[0] + line_bbox[2]) / 2
        if cx < image_width * 0.33:
            alignment = "left"
        elif cx > image_width * 0.66:
            alignment = "right"
        else:
            alignment = "center"

        elements.append(
            LayoutElement(
                type=block_type,
                text=line_text,
                bbox=line_bbox,
                font_size_pt=round(font_pt, 1),
                alignment=alignment,
                order=order,
                is_bold=(block_type == "title" or line_height > image_height * 0.035),
            )
        )
        order += 1
        i += 1

    return elements
