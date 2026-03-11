"""
OCR engine: preprocess slide images and extract text with bounding boxes and confidence.
Supports Tesseract and EasyOCR with a unified output structure.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from .config import CONFIDENCE_THRESHOLD

logger = logging.getLogger(__name__)


@dataclass
class OCRItem:
    """Single OCR result: text, bounding box (pixels), confidence."""
    text: str
    bbox: tuple[float, float, float, float]  # x1, y1, x2, y2
    confidence: float
    block_num: int = 0
    line_num: int = 0


def preprocess_for_ocr(image: np.ndarray) -> np.ndarray:
    """
    Preprocess image for better OCR: grayscale, denoise, threshold/contrast, optional deskew.
    Returns a single-channel uint8 image (often used with Tesseract).
    """
    if image.ndim == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    else:
        gray = image.copy()
    # Denoise
    try:
        gray = cv2.fastNlMeansDenoising(gray, None, h=10, templateWindowSize=7, searchWindowSize=21)
    except Exception:
        pass
    # Contrast: CLAHE
    try:
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        gray = clahe.apply(gray)
    except Exception:
        pass
    # Optional: adaptive threshold for very low contrast (can produce binary image)
    # Tesseract often works better on grayscale; we use grayscale by default
    return gray


def _deskew_if_needed(image: np.ndarray) -> np.ndarray:
    """Attempt to correct slight skew. Returns image (possibly rotated)."""
    try:
        coords = np.column_stack(np.where(image < 128))
        if coords.size < 100:
            return image
        angle = cv2.minAreaRect(coords)[-1]
        if angle < -45:
            angle = 90 + angle
        elif angle > 45:
            angle = angle - 90
        if abs(angle) < 0.5:
            return image
        h, w = image.shape[:2]
        M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        return cv2.warpAffine(image, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    except Exception:
        return image


def run_tesseract(
    image: np.ndarray,
    preprocess: bool = True,
    confidence_threshold: float = CONFIDENCE_THRESHOLD,
) -> list[OCRItem]:
    """
    Run Tesseract OCR on the image. Returns list of OCRItem.
    image: RGB or grayscale numpy array (H, W) or (H, W, 3).
    """
    try:
        import pytesseract
        from pytesseract import Output
    except ImportError:
        raise ImportError("pytesseract is required. Install with: pip install pytesseract. Also install Tesseract binary.")

    if preprocess:
        img = preprocess_for_ocr(image)
    else:
        img = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    img_uint8 = np.asarray(img, dtype=np.uint8)
    if img_uint8.ndim == 3:
        img_uint8 = cv2.cvtColor(img_uint8, cv2.COLOR_RGB2GRAY)

    try:
        data = pytesseract.image_to_data(img_uint8, output_type=Output.DICT)
    except Exception as e:
        logger.warning("Tesseract failed: %s", e)
        return []

    items: list[OCRItem] = []
    n = len(data.get("text", []))
    for i in range(n):
        text = (data["text"][i] or "").strip()
        if not text:
            continue
        conf = float(data.get("conf", [0])[i] or 0)
        if conf < 0:
            conf = 0
        conf_pct = conf / 100.0
        if conf_pct < confidence_threshold:
            continue
        x = int(data["left"][i])
        y = int(data["top"][i])
        w = int(data["width"][i])
        h = int(data["height"][i])
        items.append(OCRItem(
            text=text,
            bbox=(float(x), float(y), float(x + w), float(y + h)),
            confidence=conf_pct,
            block_num=int(data.get("block_num", [0])[i]),
            line_num=int(data.get("line_num", [0])[i]),
        ))
    return items


def run_easyocr(
    image: np.ndarray,
    preprocess: bool = True,
    confidence_threshold: float = CONFIDENCE_THRESHOLD,
) -> list[OCRItem]:
    """
    Run EasyOCR on the image. Returns list of OCRItem.
    image: RGB numpy array (H, W, 3) or grayscale (H, W).
    """
    try:
        import easyocr
    except ImportError:
        raise ImportError("easyocr is required. Install with: pip install easyocr")

    if preprocess:
        img = preprocess_for_ocr(image)
        if img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
    else:
        img = image if image.ndim == 3 else cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)

    # Lazy-init reader to avoid loading model on import
    if not hasattr(run_easyocr, "_reader"):
        run_easyocr._reader = easyocr.Reader(["en"], gpu=False, verbose=False)
    reader: Any = run_easyocr._reader
    try:
        results = reader.readtext(img)
    except Exception as e:
        logger.warning("EasyOCR failed: %s", e)
        return []

    items: list[OCRItem] = []
    for idx, (box, text, conf) in enumerate(results):
        text = (text or "").strip()
        if not text:
            continue
        if conf < confidence_threshold:
            continue
        # box is list of 4 points [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        x1, x2 = min(xs), max(xs)
        y1, y2 = min(ys), max(ys)
        items.append(OCRItem(
            text=text,
            bbox=(float(x1), float(y1), float(x2), float(y2)),
            confidence=float(conf),
            block_num=0,
            line_num=idx,
        ))
    return items


def run_ocr(
    image: np.ndarray,
    engine: str = "tesseract",
    preprocess: bool = True,
    confidence_threshold: float = CONFIDENCE_THRESHOLD,
) -> list[OCRItem]:
    """
    Run OCR using the specified engine. Returns list of OCRItem.
    engine: "tesseract" | "easyocr"
    """
    if engine.lower() == "easyocr":
        return run_easyocr(image, preprocess=preprocess, confidence_threshold=confidence_threshold)
    return run_tesseract(image, preprocess=preprocess, confidence_threshold=confidence_threshold)
