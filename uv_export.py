# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the PhotonView contributors
"""Data tables for Origin, pictures and PowerPoint slides."""
from __future__ import annotations

from io import BytesIO

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from PIL import Image

from uv_read import FAMILY, HC, KINDS


# --------------------------------------------------------------------------
# Data. A column is (long name, unit, comment, values): the three header rows of Origin
# --------------------------------------------------------------------------
def scan_columns(name, r):
    """Everything of one measurement against the wavelength or the Raman shift"""
    if r.kind in FAMILY:
        out = [("Raman shift" if r.kind == "RAMAN" else "Wavenumber", "cm⁻¹", name, r.x)] if r.kind != "PL" else [("Wavelength", "nm", name, r.x), ("Photon energy", "eV", name, HC / r.x)]
        out.append(({"A": "Absorbance", "T": "Transmittance", "R": "Reflectance"}.get(r.sub, "Intensity"), "%" if r.sub in ("T", "R") else "", name, r.raw))
        return out + ([("Smoothed", "", name, r.smooth_raw)] if r.smooth_raw is not None else [])
    out = [("Wavelength", "nm", name, r.x), (KINDS[r.kind], "%" if r.kind in ("T", "R") else "", name, r.raw)]
    if r.smooth_raw is not None:
        out.append(("Smoothed", out[1][1], name, r.smooth_raw))
    if r.kind in ("T", "R"):
        out.append((f"log(1/{r.kind})", "", name, r.absorb))
    if r.kind == "R":
        out.append(("F(R)", "", name, r.km))
    if r.alpha is not None:
        out.append(("α", "cm⁻¹", name, r.alpha))
    return out


def tauc_columns(name, r, part):
    """Tauc plot and its straight line against the photon energy, in the full unit"""
    t = getattr(r, part)
    unit = ("eV²" if part == "direct" else "eV^½") + ({"direct": " cm⁻²", "indirect": " cm^-½"}[part] if r.sign == "α" else "")
    what = f"({r.sign}·hν)" + ("²" if part == "direct" else "^½")
    out = [("Photon energy", "eV", name, t.e), (what, unit, name, t.y)]
    if t.eg == t.eg:
        x = np.array([t.eg, t.hi])
        out += [("Line, energy", "eV", f"{name}, Eg = {t.eg:.3f} eV", x), ("Line", unit, name, t.slope * x + t.cut)]
    return out


def origin_tables(items):
    """items: [(legend text, result), ...]. Returns [(sheet name, columns), ...]"""
    out = [({"PL": "PL", "RAMAN": "Raman", "FTIR": "FTIR"}[f], [c for name, r in items if r.kind == f for c in scan_columns(name, r)]) for f in FAMILY if any(r.kind == f for _, r in items)]
    items = [(name, r) for name, r in items if r.kind not in FAMILY]
    if not items:
        return out
    return [("Absorbance", [c for name, r in items for c in scan_columns(name, r)]),
            ("Tauc_direct", [c for name, r in items for c in tauc_columns(name, r, "direct")]),
            ("Tauc_indirect", [c for name, r in items for c in tauc_columns(name, r, "indirect")])] + out


def _rows(columns):
    for k in range(3):
        yield [c[k] for c in columns]
    for i in range(max(len(c[3]) for c in columns)):
        yield [float(f"{c[3][i]:.10g}") if i < len(c[3]) and np.isfinite(c[3][i]) else None for c in columns]


def save_origin_xlsx(tables, path):
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter
    wb = Workbook(write_only=True)
    for name, columns in tables:
        ws = wb.create_sheet(name)
        for i in range(len(columns)):
            ws.column_dimensions[get_column_letter(i + 1)].width = 16
        for row in _rows(columns):
            ws.append(row)
    wb.save(path)


def save_origin_txt(columns, path):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        for row in _rows(columns):
            f.write("\t".join("" if v is None else str(v) for v in row) + "\r\n")


def save_csv(columns, path):
    """One measurement with its fits"""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        f.write(",".join(c[0] + (f" ({c[1]})" if c[1] else "") for c in columns) + "\r\n")
        for row in list(_rows(columns))[3:]:
            f.write(",".join("" if v is None else str(v) for v in row) + "\r\n")


# --------------------------------------------------------------------------
# Pictures and slides
# --------------------------------------------------------------------------
class Picture:
    """A figure drawn once at the final resolution and saved in any number of formats."""
    def __init__(self, fig, dpi):
        self.fig, self.dpi, self.size = fig, dpi, tuple(fig.get_size_inches())
        self._pixels = None

    def pixels(self):
        if self._pixels is None:
            old = self.fig.dpi
            self.fig.set_dpi(self.dpi)
            canvas = FigureCanvasAgg(self.fig)
            canvas.draw()
            self._pixels = Image.fromarray(np.array(np.asarray(canvas.buffer_rgba())[..., :3]))   # plain RGB
            self.fig.set_dpi(old)
        return self._pixels

    def save(self, target, fmt):
        if fmt in ("pdf", "svg"):
            self.fig.savefig(target, format=fmt, facecolor="white")
            return
        opt = {"tiff": {"compression": "tiff_lzw"}, "jpg": {"quality": 95, "subsampling": 0}}.get(fmt, {})
        self.pixels().save(target, {"jpg": "JPEG"}.get(fmt, fmt.upper()), dpi=(self.dpi, self.dpi), **opt)


class Slides:
    """One PowerPoint file. Figures with the same title in a row share a slide."""
    def __init__(self):
        self.pages = []

    def add(self, title, picture):
        pic = BytesIO()
        picture.save(pic, "png")
        if not self.pages or self.pages[-1][0] != title:
            self.pages.append((title, []))
        self.pages[-1][1].append((pic, *picture.size))

    def save(self, path):
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.enum.text import MSO_ANCHOR
        from pptx.util import Inches, Pt
        prs = Presentation()
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
        layout = next(x for x in prs.slide_layouts if x.name == "Title Only")
        for title, pics in self.pages:
            slide = prs.slides.add_slide(layout)
            t = slide.shapes.title
            t.left, t.top, t.width, t.height = Inches(0.5), Inches(0.3), Inches(12.333), Inches(0.8)
            t.text_frame.text = title
            t.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
            run = t.text_frame.paragraphs[0].runs[0].font
            run.size, run.bold, run.name, run.color.rgb = Pt(26), True, "Arial", RGBColor(0x1E, 0x23, 0x29)
            gap, W, H = 0.3, 12.333, 5.9
            k = min((W - gap * (len(pics) - 1)) / sum(w for _, w, _ in pics), H / max(h for *_, h in pics))
            x = (13.333 - k * sum(w for _, w, _ in pics) - gap * (len(pics) - 1)) / 2
            for pic, w, h in pics:
                pic.seek(0)
                shape = slide.shapes.add_picture(pic, Inches(x), Inches(1.2 + (H - k * h) / 2), Inches(k * w), Inches(k * h))
                shape.name = title
                x += k * w + gap
        prs.save(path)
