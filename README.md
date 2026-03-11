# PPT Rebuilder — Image-based PowerPoint to Editable .pptx

Convert PowerPoint slides that are flattened into images (e.g. exported from NotebookLM or screenshots) into an editable `.pptx` with real text boxes and optional background image.

## Features

- **Detects** image-based (flattened) slides vs already-editable slides
- **OCR** on slide images (Tesseract or EasyOCR) with preprocessing
- **Layout analysis**: groups text into title, body, and bullet blocks; estimates font size and alignment
- **NotebookLM removal**: strips text and logo from the bottom-right corner (configurable region)
- **Two modes**:
  - **Full reconstruction**: only editable text boxes from OCR (no background image)
  - **Overlay mode** (`--overlay-mode`): keeps the original slide image as background (with NotebookLM corner masked) and overlays editable text boxes
- **Preserves** non-flattened slides by copying their shapes into the new deck

## Requirements

- Python 3.9+
- **Tesseract OCR** (binary) must be installed on your system

### Installing Tesseract

- **macOS**: `brew install tesseract`
- **Linux (Debian/Ubuntu)**: `sudo apt install tesseract-ocr`
- **Windows**: Download installer from [GitHub](https://github.com/UB-Mannheim/tesseract/wiki) and add Tesseract to your PATH

If Tesseract is not in your PATH, set it before running:

```bash
export TESSDATA_PREFIX=/usr/share/tesseract-ocr  # adjust if needed
```

## Install

```bash
cd ppteditable
pip install -r requirements.txt
```

Or use a virtual environment (recommended):

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Optional (better OCR, larger install):

```bash
pip install easyocr
```

Then use `--ocr-engine easyocr` when running.

## Usage

Basic:

```bash
python main.py --input path/to/slides.pptx --output path/to/editable.pptx
```

With options:

```bash
python main.py --input input.pptx --output editable_output.pptx \
  --ocr-engine tesseract \
  --confidence-threshold 0.6 \
  --overlay-mode \
  --save-intermediate-images \
  --debug
```

### CLI Options

| Option | Description |
|--------|-------------|
| `--input`, `-i` | Input .pptx path (required) |
| `--output`, `-o` | Output .pptx path (required) |
| `--ocr-engine` | `tesseract` (default) or `easyocr` |
| `--confidence-threshold` | Min OCR confidence 0–1 (default: 0.6) |
| `--overlay-mode` | Keep slide image as background and overlay text boxes |
| `--output-images-only` *PATH* | Also write a second .pptx with only slide images (no text), same slide order |
| `--save-intermediate-images` | Save preprocessed slide images for debugging |
| `--debug` | Enable debug logging |

## How It Works

1. **Reader** loads the .pptx and exposes slides and shapes.
2. **Detector** marks each slide as editable (has text frames) or flattened (e.g. one full-slide picture). For flattened slides, the slide image is taken from the picture shape’s blob.
3. **OCR** (Tesseract or EasyOCR) runs on the slide image after preprocessing (grayscale, denoise, contrast). Results are words/lines with bounding boxes and confidence.
4. **Layout** filters out the NotebookLM corner and any text containing “notebooklm”, then groups OCR into title/body/caption blocks and assigns reading order and font size.
5. **Rebuilder** writes a new .pptx: for flattened slides it adds text boxes (and in overlay mode a masked background image); for editable slides it copies existing shapes.

## NotebookLM Logo Removal

By default, text and the logo in the **bottom-right corner** are removed:

- OCR results in that region are dropped (configurable via `NOTEBOOKLM_CORNER_RIGHT_RATIO` and `NOTEBOOKLM_CORNER_BOTTOM_RATIO` in `ppt_rebuilder/config.py`).
- Any OCR text containing “notebooklm” (case-insensitive) is dropped.
- In overlay mode, that corner is filled white on the background image so the logo does not appear.

## Limitations

- **Slide image source**: Flattened slides must have their content as an embedded picture (e.g. one full-slide image). The tool does not render slides to images; if your deck is flattened in another way, you may need to export slides to images first and re-import, or use a future “render slide” option (e.g. LibreOffice).
- **Layout**: Title/body/bullet assignment is heuristic (position, size, alignment). Complex layouts may need manual tweaking.
- **Copying editable slides**: Shape copying is best-effort (pictures and text frames). Some formatting or special shapes may not clone perfectly.

## Project Structure

```
main.py                 # CLI entrypoint
ppt_rebuilder/
  __init__.py
  config.py             # Defaults and constants
  reader.py             # Load .pptx, slide dimensions, shapes
  detector.py           # Flattened vs editable, slide image extraction
  ocr_engine.py         # Preprocess + Tesseract/EasyOCR
  layout.py             # Group OCR into blocks, NotebookLM filter
  rebuilder.py          # Build new .pptx, overlay mode
  utils.py              # EMU/px, image I/O
requirements.txt
README.md
```

## License

Use and modify as needed for your project.
