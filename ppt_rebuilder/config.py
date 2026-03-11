"""
Configuration constants and defaults for the PPT rebuilder.
Values can be overridden via CLI flags.
"""
from __future__ import annotations

# OCR
OCR_ENGINE: str = "tesseract"  # "tesseract" | "easyocr"
CONFIDENCE_THRESHOLD: float = 0.6

# Modes
OVERLAY_MODE: bool = False  # If True: keep slide image as background + overlay text boxes

# NotebookLM / footer logo removal: bottom-right corner exclusion (fraction of width/height)
NOTEBOOKLM_CORNER_RIGHT_RATIO: float = 0.15
NOTEBOOKLM_CORNER_BOTTOM_RATIO: float = 0.12
NOTEBOOKLM_TEXT_FILTER: str = "notebooklm"  # Case-insensitive substring to drop

# Debug
DEBUG: bool = False
SAVE_INTERMEDIATE_IMAGES: bool = False

# Slide detection: minimum fraction of slide area for "full-slide image" to be considered flattened
FLATTENED_IMAGE_AREA_RATIO: float = 0.80

# Default slide dimensions in EMU (10" x 5.625" at 91440 EMU per inch)
DEFAULT_SLIDE_WIDTH_EMU: int = 914400
DEFAULT_SLIDE_HEIGHT_EMU: int = 514350
EMU_PER_INCH: int = 91440
