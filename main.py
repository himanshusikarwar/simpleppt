#!/usr/bin/env python3
"""
CLI entrypoint: convert image-based PowerPoint to editable .pptx.
Usage: python main.py --input input.pptx --output editable_output.pptx
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from ppt_rebuilder import __version__
from ppt_rebuilder.config import (
    CONFIDENCE_THRESHOLD,
    NOTEBOOKLM_CORNER_BOTTOM_RATIO,
    NOTEBOOKLM_CORNER_RIGHT_RATIO,
    OCR_ENGINE,
    OVERLAY_MODE,
    SAVE_INTERMEDIATE_IMAGES,
)
from ppt_rebuilder.detector import detect_slide
from ppt_rebuilder.layout import analyze_layout
from ppt_rebuilder.ocr_engine import run_ocr
from ppt_rebuilder.reader import get_slide_width_height_emu, iter_slides, load_presentation
from ppt_rebuilder.rebuilder import build_presentation
from ppt_rebuilder.utils import save_debug_image

logger = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert image-based PowerPoint slides into an editable .pptx file.",
    )
    parser.add_argument("--input", "-i", required=True, help="Input .pptx path")
    parser.add_argument("--output", "-o", required=True, help="Output .pptx path (editable version)")
    parser.add_argument(
        "--output-images-only",
        metavar="PATH",
        default=None,
        help="Also write a second .pptx with only slide images (no text boxes), e.g. for one editable + one images-only",
    )
    parser.add_argument(
        "--ocr-engine",
        choices=["tesseract", "easyocr"],
        default=OCR_ENGINE,
        help="OCR engine to use (default: tesseract)",
    )
    parser.add_argument(
        "--confidence-threshold",
        type=float,
        default=CONFIDENCE_THRESHOLD,
        help="Minimum OCR confidence (0–1) to keep text (default: 0.6)",
    )
    parser.add_argument(
        "--overlay-mode",
        action="store_true",
        default=OVERLAY_MODE,
        help="Keep original slide image as background and overlay editable text boxes",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging",
    )
    parser.add_argument(
        "--save-intermediate-images",
        action="store_true",
        default=SAVE_INTERMEDIATE_IMAGES,
        help="Save preprocessed/OCR debug images to current directory",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser.parse_args()


def run(
    input_path: str | Path,
    output_path: str | Path,
    ocr_engine: str = "tesseract",
    confidence_threshold: float = CONFIDENCE_THRESHOLD,
    overlay_mode: bool = False,
    debug: bool = False,
    save_intermediate_images: bool = False,
    output_images_only: str | Path | None = None,
) -> dict:
    """
    Run the full pipeline: load → detect → OCR → layout → rebuild.
    Returns a summary dict with counts and any slides needing review.
    """
    input_path = Path(input_path)
    output_path = Path(output_path)

    prs = load_presentation(input_path)
    slide_width_emu, slide_height_emu = get_slide_width_height_emu(prs)
    total_slides = len(prs.slides)

    slide_results: list[tuple[bool, list | None, any]] = []
    reconstructed = 0
    preserved = 0
    low_confidence_slides: list[int] = []
    all_confidences: list[float] = []

    for slide_idx, slide in iter_slides(prs):
        detection = detect_slide(slide, slide_width_emu, slide_height_emu)
        if not detection.is_flattened:
            slide_results.append((False, None, None))
            preserved += 1
            logger.info("Slide %d: preserved (already editable)", slide_idx + 1)
            continue

        if detection.slide_image is None:
            logger.warning("Slide %d: flattened but no image available; adding blank", slide_idx + 1)
            slide_results.append((True, [], None))
            continue

        img = detection.slide_image
        img_h, img_w = img.shape[:2]

        if save_intermediate_images:
            save_debug_image(img, f"slide_{slide_idx + 1:02d}_source.png")

        ocr_items = run_ocr(
            img,
            engine=ocr_engine,
            preprocess=True,
            confidence_threshold=confidence_threshold,
        )
        confidences = [it.confidence for it in ocr_items]
        if confidences:
            all_confidences.extend(confidences)
            avg_conf = sum(confidences) / len(confidences)
            if avg_conf < 0.7:
                low_confidence_slides.append(slide_idx + 1)

        layout_elements = analyze_layout(ocr_items, img_w, img_h)
        slide_results.append((True, layout_elements, img))
        reconstructed += 1
        logger.info(
            "Slide %d: reconstructed (%d layout elements)",
            slide_idx + 1,
            len(layout_elements),
        )

    build_presentation(prs, slide_results, output_path, overlay_mode=overlay_mode, images_only=False)

    if output_images_only is not None:
        output_images_only = Path(output_images_only)
        build_presentation(
            prs,
            slide_results,
            output_images_only,
            overlay_mode=True,
            images_only=True,
        )

    avg_conf = (sum(all_confidences) / len(all_confidences)) if all_confidences else 0.0
    return {
        "total_slides": total_slides,
        "reconstructed": reconstructed,
        "preserved": preserved,
        "avg_confidence": round(avg_conf, 3),
        "low_confidence_slides": low_confidence_slides,
        "output_path": str(output_path),
        "output_images_only_path": str(output_images_only) if output_images_only is not None else None,
    }


def main() -> int:
    args = parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(levelname)s: %(message)s",
    )
    # Apply CLI to config-like behavior for save_intermediate_images
    if args.save_intermediate_images:
        import ppt_rebuilder.config as cfg
        cfg.SAVE_INTERMEDIATE_IMAGES = True

    try:
        summary = run(
            input_path=args.input,
            output_path=args.output,
            ocr_engine=args.ocr_engine,
            confidence_threshold=args.confidence_threshold,
            overlay_mode=args.overlay_mode,
            debug=args.debug,
            save_intermediate_images=args.save_intermediate_images,
            output_images_only=args.output_images_only,
        )
    except FileNotFoundError as e:
        logger.error("%s", e)
        return 1
    except Exception as e:
        logger.exception("Failed: %s", e)
        return 1

    print("\n--- Summary ---")
    print(f"Slides processed: {summary['total_slides']}")
    print(f"Slides reconstructed (OCR): {summary['reconstructed']}")
    print(f"Slides preserved (editable): {summary['preserved']}")
    print(f"OCR confidence (avg): {summary['avg_confidence']}")
    if summary["low_confidence_slides"]:
        print(f"Slides needing manual review (low confidence): {summary['low_confidence_slides']}")
    print(f"Output: {summary['output_path']}")
    if summary.get("output_images_only_path"):
        print(f"Output (images only): {summary['output_images_only_path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
