"""pdf_dewatermark — remove overlay watermarks from scanned PDFs by cropping.

Many scanner apps (e.g. CamScanner) stamp a small logo/watermark image onto the
page margin *outside* the real scanned content. Because that watermark is a
separate embedded image placed beside the content, cropping each page to the
real content image removes the watermark without touching the document.

This tool crops every page to its largest embedded image (the actual content),
then pastes it, centered, onto a uniform white canvas with a real margin so the
document's own page edge stays visible and every output page is the same size.
Size is equalized by padding, never by trimming content.
"""

from .dewatermark import dewatermark_pdf

__all__ = ["dewatermark_pdf"]
