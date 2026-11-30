"""Core implementation for pdf_dewatermark."""

from __future__ import annotations

import io
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image


def _iter_pages(inputs: list[Path]):
    """Yield (page, content_rect_display) for every page across all inputs.

    The content rect is the page's largest embedded image in display (upright)
    coordinates. Small overlay images (scanner watermarks/logos) are ignored.
    """
    for path in inputs:
        doc = fitz.open(path)
        try:
            for page in doc:
                infos = page.get_image_info()
                if not infos:
                    yield page, page.rect.copy()
                    continue
                main = max(infos, key=lambda b: b["width"] * b["height"])
                yield page, fitz.Rect(main["bbox"]) * page.rotation_matrix
        finally:
            doc.close()


def dewatermark_pdf(
    inputs,
    output_path: Path | None = None,
    width: int = 3000,
    dpi: int = 300,
    quality: int = 76,
    scale: float = 1.0,
    margin: float = 0.04,
    subsampling: int = 2,
) -> Path:
    """Crop watermark overlays across one or more PDFs into a clean, uniform PDF.

    Each page is cropped to its largest embedded image (the real content),
    excluding overlay scanner watermark images. Every content crop is
    normalized to roughly ``width`` pixels wide (so pages from scans of
    different physical scales line up), then all pages are pasted centered on
    one shared white canvas with a margin. Result: equal page size for every
    page, page edges visible, no watermarks, no content trimmed.

    Args:
        inputs: A single PDF path or a list of PDF paths (concatenated in order).
        output_path: Output PDF. Defaults to ``<first_stem>_clean.pdf``.
        width: Normalize each content crop to ~this pixel width (default 3000).
            Makes multi-file / mixed-scale inputs visually consistent.
        dpi: Nominal resolution used only to set the physical page size
            (page_pt = canvas_px * 72 / dpi). Default 300.
        quality: JPEG quality 1-100 (default 76).
        scale: Extra pixel downsample factor (<1 shrinks file size; physical
            page size is unchanged).
        margin: White margin as a fraction of the largest content dimension.
        subsampling: JPEG chroma subsampling (0=4:4:4, 2=4:2:0).

    Returns:
        Path to the written PDF.
    """
    if isinstance(inputs, (str, Path)):
        inputs = [inputs]
    inputs = [Path(p) for p in inputs]
    for p in inputs:
        if not p.exists():
            raise FileNotFoundError(f"PDF not found: {p}")
    if output_path is None:
        output_path = inputs[0].with_name(f"{inputs[0].stem}_clean.pdf")
    output_path = Path(output_path)

    # Extract a near-`width`-pixel content crop for every page.
    crops: list[Image.Image] = []
    for page, rect in _iter_pages(inputs):
        cw_pt = rect.width or 1.0
        zoom = width / cw_pt  # px = pt * zoom
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        box = (
            max(0, int(round(rect.x0 * zoom))),
            max(0, int(round(rect.y0 * zoom))),
            min(im.width, int(round(rect.x1 * zoom))),
            min(im.height, int(round(rect.y1 * zoom))),
        )
        crops.append(im.crop(box))

    # One shared canvas = largest content + uniform white margin.
    max_w = max(c.width for c in crops)
    max_h = max(c.height for c in crops)
    pad = int(round(margin * max(max_w, max_h)))
    canvas_w, canvas_h = max_w + 2 * pad, max_h + 2 * pad
    page_w_pt = canvas_w * 72.0 / dpi
    page_h_pt = canvas_h * 72.0 / dpi

    out = fitz.open()
    try:
        for crop in crops:
            canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
            canvas.paste(crop, ((canvas_w - crop.width) // 2,
                                (canvas_h - crop.height) // 2))
            if scale != 1.0:
                canvas = canvas.resize(
                    (max(1, int(round(canvas_w * scale))),
                     max(1, int(round(canvas_h * scale)))),
                    Image.LANCZOS,
                )
            buf = io.BytesIO()
            canvas.save(buf, "JPEG", quality=quality,
                        subsampling=subsampling, optimize=True)

            page = out.new_page(width=page_w_pt, height=page_h_pt)
            page.insert_image(page.rect, stream=buf.getvalue())

        out.set_metadata({"title": f"{output_path.stem}"})
        output_path.parent.mkdir(parents=True, exist_ok=True)
        out.save(output_path, deflate=True, garbage=4)
    finally:
        out.close()

    return output_path
