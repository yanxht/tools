"""Core implementation for pdf_dewatermark."""

from __future__ import annotations

import io
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image


def _content_rects(pdf_path: Path) -> list[tuple]:
    """Return display-space (rotated) content rects, one per page.

    The content is the page's largest embedded image; small overlay images
    (scanner watermarks/logos) are ignored.
    """
    doc = fitz.open(pdf_path)
    try:
        rects = []
        for page in doc:
            infos = page.get_image_info()
            if not infos:
                # No rasters: fall back to the whole page.
                rects.append(page.rect)
                continue
            main = max(infos, key=lambda b: b["width"] * b["height"])
            rot = page.rotation_matrix  # unrotated -> display (upright) coords
            rects.append(fitz.Rect(main["bbox"]) * rot)
        return rects
    finally:
        doc.close()


def dewatermark_pdf(
    pdf_path: Path,
    output_path: Path | None = None,
    dpi: int = 300,
    quality: int = 76,
    scale: float = 1.0,
    margin: float = 0.04,
    subsampling: int = 2,
) -> Path:
    """Crop watermark overlays and re-emit a clean, uniform PDF.

    Args:
        pdf_path: Input PDF.
        output_path: Output PDF. Defaults to ``<stem>_clean.pdf``.
        dpi: Render resolution for the extracted content (default 300).
        quality: JPEG quality 1-100 for the embedded pages (default 76).
        scale: Extra pixel downsampling factor for the content (default 1.0).
            Lower values shrink file size without changing physical page size.
        margin: White margin as a fraction of the largest content dimension
            (default 0.04 = 4%). This is what keeps the page edge visible and
            makes every page the same physical size.
        subsampling: JPEG chroma subsampling (0=4:4:4, 2=4:2:0).

    Returns:
        Path to the written PDF.
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    if output_path is None:
        output_path = pdf_path.with_name(f"{pdf_path.stem}_clean.pdf")
    output_path = Path(output_path)

    doc = fitz.open(pdf_path)
    try:
        sf = dpi / 72.0
        items = []  # (PIL image, content_w_pt, content_h_pt)
        for page, rect in zip(doc, _content_rects(pdf_path)):
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)

            box = (
                max(0, int(round(rect.x0 * sf))),
                max(0, int(round(rect.y0 * sf))),
                min(im.width, int(round(rect.x1 * sf))),
                min(im.height, int(round(rect.y1 * sf))),
            )
            crop = im.crop(box)
            if scale != 1.0:
                crop = crop.resize(
                    (max(1, int(round(crop.width * scale))),
                     max(1, int(round(crop.height * scale)))),
                    Image.LANCZOS,
                )
            items.append((crop, rect.width, rect.height))
    finally:
        doc.close()

    # Uniform physical page size = largest content + white margin on all sides.
    max_w_pt = max(w for _, w, _ in items)
    max_h_pt = max(h for _, _, h in items)
    pad_pt = margin * max(max_w_pt, max_h_pt)
    page_w_pt = max_w_pt + 2 * pad_pt
    page_h_pt = max_h_pt + 2 * pad_pt

    out = fitz.open()
    try:
        for crop, w_pt, h_pt in items:
            buf = io.BytesIO()
            crop.save(buf, "JPEG", quality=quality,
                      subsampling=subsampling, optimize=True)

            page = out.new_page(width=page_w_pt, height=page_h_pt)
            x0 = (page_w_pt - w_pt) / 2.0
            y0 = (page_h_pt - h_pt) / 2.0
            rect = fitz.Rect(x0, y0, x0 + w_pt, y0 + h_pt)
            page.insert_image(rect, stream=buf.getvalue())

        out.set_metadata({"title": f"{pdf_path.stem} (watermark removed)"})
        output_path.parent.mkdir(parents=True, exist_ok=True)
        out.save(output_path, deflate=True, garbage=4)
    finally:
        out.close()

    return output_path
