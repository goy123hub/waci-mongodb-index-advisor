"""Run with Python and typst and pymupdf to regenerate the print assets."""
from pathlib import Path

import pymupdf
import typst

folder = Path(__file__).resolve().parent
for name in ("overview", "algorithm"):
    source = folder / (name + ".typ")
    for fmt in ("pdf", "svg"):
        typst.compile(str(source), output=str(source.with_suffix("." + fmt)),
                      format=fmt, timestamp=0)
    with pymupdf.open(source.with_suffix(".pdf")) as doc:
        assert len(doc) == 1 and doc[0].rect.width == 252
        image = doc[0].get_pixmap(dpi=600)
        assert image.width == 2100
        image.save(source.with_suffix(".png"))

typst.compile(str(folder / "section.typ"), output=str(folder / "section.png"),
              format="png", ppi=180, timestamp=0)
