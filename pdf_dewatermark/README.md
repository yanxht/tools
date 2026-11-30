# pdf_dewatermark

Remove overlay watermarks from scanned PDFs by cropping to the real content.

Many scanner apps (CamScanner, etc.) stamp a small logo/watermark image onto the
page margin **outside** the scanned content. That watermark is a *separate*
embedded image, so cropping each page to the largest embedded image (the actual
content) removes the watermark without touching the document. Each page is then
centered on a uniform white canvas with a real margin, so:

- the document's own page edge stays visible (nothing is clipped to look "cut"),
- every output page is the **same size** — equalized by *padding*, not by
  trimming content,
- overlay watermark images are excluded.

It accepts **multiple input PDFs** and concatenates their pages in order, which
is handy for prepending a separately-scanned page (e.g. an ID page) to a
booklet scan. Because the inputs may come from scans of very different physical
scales (a full-booklet scan vs. a single high-resolution page), each page's
content is normalized to a common pixel width first, so the merged output is
visually consistent.

Only [PyMuPDF](https://pymupdf.readthedocs.io/) and Pillow are needed (no system
dependencies).

## Install

```bash
pip install -r requirements.txt
```

## Usage

```bash
# Default: -> input_clean.pdf, small white margin
python -m pdf_dewatermark input.pdf

# Custom output
python -m pdf_dewatermark input.pdf -o clean.pdf

# Prepend an ID page to a booklet scan (pages concatenated in order)
python -m pdf_dewatermark idpage.pdf booklet.pdf -o combined_clean.pdf

# Wider white margin around each page (5% of largest content edge)
python -m pdf_dewatermark input.pdf --margin 0.05

# Smaller file (same physical page size, lower pixel resolution)
python -m pdf_dewatermark input.pdf --scale 0.55 -q 80 -o small.pdf
```

## Options

| Flag | Default | Meaning |
|------|---------|---------|
| `-o, --output` | `<first_input>_clean.pdf` | Output PDF path |
| `--width` | `3000` | Normalize each content crop to ~this pixel width (keeps mixed-scale inputs consistent) |
| `--dpi` | `300` | Nominal resolution used only to set physical page size |
| `-q, --quality` | `76` | JPEG quality (1–100) |
| `--scale` | `1.0` | Pixel downsample factor (<1 shrinks file size, physical page size unchanged) |
| `--margin` | `0.04` | White margin as fraction of the largest content edge |
| `--subsampling` | `2` | JPEG chroma subsampling (0=4:4:4, 2=4:2:0) |

## Two-file pattern (parity + compact)

To produce one file roughly matching the original size and one small file:

```bash
python -m pdf_dewatermark idpage.pdf booklet.pdf -o clean.pdf           # q76
python -m pdf_dewatermark idpage.pdf booklet.pdf -o clean_small.pdf \
    --scale 0.55 -q 80                                                  # <2 MB
```

Both share the same physical page size and margin; only pixel resolution differs.

## API

```python
from pdf_dewatermark import dewatermark_pdf

dewatermark_pdf(["idpage.pdf", "booklet.pdf"], output_path="clean.pdf", margin=0.04)
```

## How it works

1. For each page (across all inputs, in order), find the largest embedded image
   (the real content).
2. Render the page at a zoom chosen so that content crop is ~`--width` pixels
   wide — this normalizes pages captured at different physical scales.
3. Crop to that image's rectangle — this drops any small watermark/logo images
   sitting in the margins.
4. Paste each crop, centered, onto one shared white canvas sized to the largest
   content plus a uniform margin.
5. Emit one identically-sized page per input page.

If a page has no raster content, the whole page is used instead.
