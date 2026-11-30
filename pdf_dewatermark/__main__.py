"""pdf_dewatermark CLI — remove overlay watermarks from scanned PDFs.

Usage:
    python -m pdf_dewatermark input.pdf                 # -> input_clean.pdf
    python -m pdf_dewatermark input.pdf -o out.pdf      # custom output
    python -m pdf_dewatermark input.pdf --margin 0.05   # wider white margin
    python -m pdf_dewatermark input.pdf --scale 0.55 -q 80  # small file
"""

import argparse
import sys
from pathlib import Path

from .dewatermark import dewatermark_pdf


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="pdf_dewatermark",
        description="Crop overlay watermarks from a scanned PDF and re-emit a "
        "clean, uniform-size PDF (content kept intact, white margin added).",
    )
    p.add_argument("pdf", type=Path, help="Input PDF file")
    p.add_argument("-o", "--output", type=Path, default=None,
                   help="Output PDF (default: <input>_clean.pdf)")
    p.add_argument("--dpi", type=int, default=300,
                   help="Render resolution for extracted content (default 300)")
    p.add_argument("-q", "--quality", type=int, default=76,
                   help="JPEG quality 1-100 (default 76)")
    p.add_argument("--scale", type=float, default=1.0,
                   help="Pixel downsample factor, <1 shrinks file size "
                        "(default 1.0; physical page size is unchanged)")
    p.add_argument("--margin", type=float, default=0.04,
                   help="White margin as fraction of largest content edge "
                        "(default 0.04)")
    p.add_argument("--subsampling", type=int, default=2, choices=[0, 1, 2],
                   help="JPEG chroma subsampling 0=4:4:4 .. 2=4:2:0 (default 2)")
    args = p.parse_args(argv)

    out = dewatermark_pdf(
        args.pdf,
        output_path=args.output,
        dpi=args.dpi,
        quality=args.quality,
        scale=args.scale,
        margin=args.margin,
        subsampling=args.subsampling,
    )
    size_mb = out.stat().st_size / 1e6
    print(f"wrote {out} ({size_mb:.2f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
