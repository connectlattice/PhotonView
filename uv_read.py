# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the PhotonView contributors
"""Reads UV-Vis-NIR, photoluminescence, Raman and FTIR spectra: text of PerkinElmer (.asc), Shimadzu, Agilent Cary, JASCO, Thermo, Ocean Insight, Horiba, Renishaw, B&W Tek and others, and
any text or Excel table with one or many spectra. The format is recognized by the content, not by the file name."""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

TEXT = (".txt", ".csv", ".asc", ".dat", ".xy", ".tsv", ".prn", ".dpt")
EXCEL = (".xlsx", ".xlsm", ".xls")
SUPPORTED = TEXT + EXCEL
BINARY = {".spc": "GRAMS", ".sp": "PerkinElmer", ".dsw": "Cary WinUV", ".bsw": "Cary WinUV", ".spd": "Shimadzu UVProbe", ".unk": "Shimadzu UVProbe", ".jws": "JASCO", ".wdf": "Renishaw WiRE", ".wip": "WITec", ".spa": "Thermo OMNIC", ".srs": "Thermo OMNIC", ".0": "Bruker OPUS",
          ".l6s": "Horiba LabSpec", ".ngs": "Horiba LabSpec", ".opj": "Origin", ".opju": "Origin"}
KINDS = {"A": "Absorbance", "T": "Transmittance", "R": "Reflectance", "F": "Kubelka–Munk F(R)", "PL": "Photoluminescence", "RAMAN": "Raman", "FTIR": "FTIR"}
FAMILY = {"PL": "PL", "RAMAN": "RAMAN", "FTIR": "FTIR"}            # all others are absorption data, "OPT"
HC = 1239.841984            # eV·nm


class DataError(Exception):
    """A message for the user."""


@dataclass
class Scan:
    path: Path
    label: str
    x: np.ndarray                       # wavelength in nm, or Raman shift or wavenumber in cm⁻¹; rising
    y: np.ndarray                       # absorbance, F(R), intensity, or transmittance and reflectance as a share (0 to 1)
    kind: str = "A"                     # a key of KINDS
    percent: bool = False               # the file gives T or R in %
    raw: np.ndarray | None = None       # the numbers in the file, in the order of x
    said: bool = True                   # the file says what was measured; False = guessed
    meta: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    file_x: np.ndarray | None = None    # the two columns as they are in the file
    file_y: np.ndarray | None = None
    sub: str = ""                       # FTIR: "A", "T" or "R", what the numbers are
    unit: str = ""                      # unit of file_x, "" if the file does not say it

    def data(self, kind):
        """(x, numbers of the file), with the x axis that belongs to this type"""
        if self.file_x is None or kind == self.kind or not {kind, self.kind} & {"RAMAN", "FTIR"}:
            return self.x, self.raw
        return in_order(self.file_x, self.file_y, self.unit, kind)

    def values(self, kind):
        """(x, y) of the data, taken as this type"""
        x, y = self.data(kind)
        return x, y / 100 if self.is_percent(kind) else y

    def ir(self):
        """FTIR: "A", "T" or "R". Without a word in the file: bands point down in transmittance and up in absorbance"""
        if self.sub or self.kind in ("A", "T", "R"):
            return self.sub or self.kind
        lo, mid, hi = np.nanpercentile(self.raw, (2, 50, 98))
        return "T" if hi > 6 or lo > -0.05 and hi <= 1.2 and hi - mid < mid - lo else "A"

    def is_percent(self, kind):
        if kind == "FTIR":
            return self.ir() != "A" and (self.percent or float(np.nanpercentile(self.raw, 98)) > 2)
        return kind in ("T", "R") and (self.percent or float(np.nanpercentile(self.raw, 98)) > 2)


def number(text):
    """'1.5', '1,5' and '1.5E+03' work; None if it is not a number."""
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        return float(text) if np.isfinite(text) else None
    s = str(text).strip().strip("\"'").replace("−", "-")
    if s.count(",") == 1 and "." not in s:
        s = s.replace(",", ".")
    if not re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?", s):
        return None
    return float(s)


# --------------------------------------------------------------------------
# What the columns are
# --------------------------------------------------------------------------
def quantity_of(text):
    """'%T', 'Abs', 'Reflectance' → "T", "A", "R"; "F" for Kubelka-Munk; "PL"; "RAMAN"; "I" for an intensity of unknown origin; "" if unknown"""
    t = str(text).strip().lower()
    if re.search(r"raman", t):
        return "RAMAN"
    if re.search(r"luminesc|fluoresc|emission|(?<![a-z])(pl|ple)(?![a-z])", t):
        return "PL"
    if re.search(r"kubelka|f\s*\(\s*r|(?<![a-z])k[-/]?m(?![a-z])", t):
        return "F"
    if re.search(r"transm|%\s*t(?![a-z])|(?<![a-z])t\s*[(\[]?\s*%|^t$", t):
        return "T"
    if re.search(r"reflec|diffuse|%\s*r(?![a-z])|(?<![a-z])r\s*[(\[]?\s*%|^r$|(?<![a-z])drs(?![a-z])", t):
        return "R"
    if re.search(r"absorb|(?<![a-z])abs(?![a-z])|extinction|optical density|(?<![a-z])o\.?d\.?(?![a-z])|^a$", t):
        return "A"
    if re.search(r"intens|(?<![a-z])(counts?|cnts?|cps)(?![a-z])", t):
        return "I"
    return ""


def unit_of(text):
    """Unit of the x axis: "nm", "eV", "1/cm", "um" or "" """
    t = str(text).strip().lower().replace("⁻¹", "-1").replace("^", "").replace("µ", "u").replace("μ", "u")
    if re.search(r"(?<![a-z])ev(?![a-z])|electron.?volt|photon energy", t):
        return "eV"
    if re.search(r"raman\s*shift|wave\s*number|cm\s*-\s*1|1\s*/\s*cm", t):
        return "1/cm"
    if re.search(r"(?<![a-z])um(?![a-z])|micron|micromet", t):
        return "um"
    if re.search(r"(?<![a-z])nm(?![a-z])|nanomet|wave\s*length|lambda|λ", t):
        return "nm"
    return ""


# --------------------------------------------------------------------------
# Rows of text
# --------------------------------------------------------------------------
def read_text(path):
    raw = Path(path).read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    if len(raw) > 3 and (raw[1:4:2] == b"\0\0") != (raw[0:3:2] == b"\0\0"):          # UTF-16 without a mark
        return raw.decode("utf-16-le" if raw[1] == 0 else "utf-16-be", "replace")
    if b"\0" in raw[:4000]:
        raise DataError("This is a binary file. Save the spectrum as text (.txt, .csv or .asc) in the program of your spectrometer.")
    for enc in ("utf-8-sig", "gb18030", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


def split(line):
    for d in ("\t", ";"):
        if d in line:
            return [c.strip().strip('"') for c in line.split(d)]
    if "," in line and not re.match(r"\s*[-+]?\d+,\d+\s+[-+]?\d", line):              # "800,5 0,12": decimal commas
        return [c.strip() for c in next(csv.reader([line]))]
    return line.split()


def tables(rows):
    """[(header rows, data rows), ...]. A new table starts after text, or when the wavelength jumps back."""
    out, head, data = [], [], []
    steps = []

    def close():
        nonlocal head, data, steps
        if len(data) >= 8:
            out.append((head, data))
            head = []
        else:
            head += data
        data, steps = [], []
    for cells in rows:
        v = [number(c) for c in cells]
        if sum(x is not None for x in v) > 1 and all(x is not None or not str(c).strip() for x, c in zip(v, cells)):
            if len(cells) == 2 and data and len(data[-1]) == 2 and len(steps) > 1:
                step = v[0] - number(data[-1][0])
                if step * steps[0] < 0:                 # the next spectrum starts
                    close()
            if data and None not in (v[0], number(data[-1][0])):
                steps.append(v[0] - number(data[-1][0]))
            data.append(cells)
        elif any(str(c).strip() for c in cells):
            if data:
                close()
            head.append(cells)
    close()
    return out


def read_meta(head):
    meta = {}
    for cells in head:
        cells = [str(c).strip() for c in cells if str(c).strip()]
        line = " ".join(cells)
        m = re.match(r"[#;!%*]*\s*([^=:]{1,60}?)\s*[=:]\s*(.+)", line)
        if len(cells) == 2 and number(cells[0]) is None:
            meta[cells[0].rstrip(":= ").lstrip("#*_ ")] = cells[1].strip("'\"")
        elif m:
            meta[m[1].strip().lstrip("_")] = m[2].strip().strip("'\"")
    return meta


def heads_of(head, width):
    """(names of the columns, names of the samples above them), as lists with one text per column"""
    names, above = [""] * width, [""] * width
    for k in range(len(head) - 1, max(-1, len(head) - 5), -1):
        cells = [str(c).strip() for c in head[k]]
        if len(cells) == 1:
            cells = [c for c in re.split(r"\t|\s{2,}|,|;", cells[0].lstrip("#%! ")) if c]
        if len(cells) != width and width == 2 and len(cells) > 2:                    # "Wavelength (nm) Abs" cut at the spaces
            line = " ".join(cells)
            m = re.match(r"(.*?(?:\(.*?\)|\[.*?\]|nm\.?|ev))\s+(.+)", line, re.I)
            cells = [m[1], m[2]] if m else cells
        if len(cells) > width and sum(bool(c) for c in cells) == width:                  # "#Wave", "", "#Intensity"
            cells = [c for c in cells if c]
        if len(cells) < 2 or number(cells[0]) is not None or cells[0].rstrip().endswith(("=", ":")):
            continue
        if unit_of(cells[0]) or any(quantity_of(c) for c in cells[1:]) or any(unit_of(c) for c in cells[:2]):
            names = (cells + [""] * width)[:width]
            if k and len(head[k - 1]) >= max(2, width - 1) and sum(bool(str(c).strip()) for c in head[k - 1]) >= 1:
                above = ([str(c).strip() for c in head[k - 1]] + [""] * width)[:width]
            break
        if width > 2 and len(cells) >= width - 1 and not any(names):                     # only names of samples
            names = (cells + [""] * width)[:width]
    return names, above


def scans_in_rows(path, rows, sheet=""):
    out, common = [], {}
    found = tables(rows)
    for head, data in found:
        common = {**common, **read_meta(head)}
        meta = dict(common)
        width = max(len(r) for r in data)
        a = np.array([[v if (v := number(c)) is not None else np.nan for c in list(r) + [""] * (width - len(r))] for r in data])
        keep = [i for i in range(width) if np.isfinite(a[:, i]).sum() >= 8]
        names, above = heads_of(head, width)
        if len(keep) < 2:
            continue
        xs = [i for i in keep if unit_of(names[i]) and (not quantity_of(names[i]) or re.search(r"shift", names[i], re.I))]
        if not xs:
            xs = [keep[0]]
            for i in keep[2::2]:                          # x1, y1, x2, y2 … without names
                c = a[np.isfinite(a[:, i]), i]
                d = np.diff(c)
                if len(keep) % 2 == 0 and ((d > 0).all() or (d < 0).all()) and np.nanmax(c) > 50:
                    xs.append(i)
        info = " ".join(str(c) for r in head for c in r)
        for n, i in enumerate(xs):
            end = xs[n + 1] if n + 1 < len(xs) else width
            for j in (c for c in keep if i < c < end):
                if re.search(r"std|err|dev|reference beam|dark", names[j], re.I):
                    continue
                ok = np.isfinite(a[:, i]) & np.isfinite(a[:, j])
                if ok.sum() < 8:
                    continue
                own = names[j] if not quantity_of(names[j]) or len(re.sub(r"[^a-zA-Z0-9]", "", names[j])) > 16 else ""
                sample = above[i] or above[j] or own
                s = make(path, a[ok, i], a[ok, j], names[i], names[j], meta, info)
                s.label = sample if len(xs) > 1 or len([c for c in keep if c not in xs]) > 1 or len(found) > 1 else ""
                if not s.label and len([c for c in keep if c not in xs]) > 1:
                    s.label = names[j]
                s.label = " ".join(t for t in (sheet, s.label) if t)
                out.append(s)
    return out


def in_order(x, y, unit, kind):
    """x in nm (or the Raman shift or wavenumber in cm⁻¹), rising, every value once"""
    if kind == "RAMAN":
        if unit in ("nm", "um", "eV"):
            raise DataError("Raman spectra need the Raman shift in cm⁻¹, but this file gives " + {"nm": "a wavelength.", "um": "a wavelength.", "eV": "an energy."}[unit])
        ok = np.isfinite(x)
        x, y = x[ok], y[ok]
    elif kind == "FTIR":
        ok = x > 0
        x, y = x[ok], y[ok]
        x = {"nm": 1e7 / x, "um": 1e4 / x, "eV": 1e7 * x / HC}.get(unit, x)
    else:
        ok = x > 0
        x, y = x[ok], y[ok]
        x = {"eV": HC / x, "1/cm": 1e7 / x, "um": 1000 * x}.get(unit, x)
    order = np.argsort(x, kind="stable")
    x, y = x[order], y[order]
    if len(x) and (np.diff(x) <= 1e-9).any():                      # the same wavelength twice (change of the lamp or detector)
        ux, inv = np.unique(np.round(x, 6), return_inverse=True)
        y = np.bincount(inv, y) / np.bincount(inv)
        x = ux
    if len(x) < 8 or x[-1] - x[0] < 5:
        raise DataError("The table does not look like a spectrum: the range of the first column is too short.")
    if kind not in ("RAMAN", "FTIR") and not (60 < x[0] and x[-1] < 60000):
        raise DataError(f"The first column runs from {x[0]:.4g} to {x[-1]:.4g} nm. This is not a UV-Vis-NIR spectrum. "
                        "If it is a Raman or FTIR spectrum, write “Raman” or “FTIR” into the file name.")
    return x, y


def make(path, x, y, x_name, y_name, meta, info=""):
    """One spectrum from two columns"""
    notes = []
    unit = unit_of(x_name) or next((u for k, v in meta.items() if re.search(r"x.?units?|abscissa|axisunit\[1\]", k, re.I) and (u := unit_of(v))), "")
    lo, hi = float(np.min(x)), float(np.max(x))
    top, low = float(np.percentile(y, 98)), float(np.percentile(y, 2))
    kind, text, said = quantity_of(y_name), y_name, True
    if not kind:
        for k, v in meta.items():
            if re.search(r"y.?units?|y.?label|ordinate|photometric|measur\w* mode|^mode$|data.?mode|data.?type|y.?axis|scan.?mode|axis(unit|type)\[0\]", k, re.I) and quantity_of(v):
                kind, text = quantity_of(v), v
                break
    stem = re.sub(r"[_\-.]+", " ", Path(path).stem)
    words = r"ft[\s_-]?ir|infra[\s-]?red|(?<![a-z])atr(?![a-z])"
    named = bool(re.search(words, f"{stem} {y_name}", re.I)) or unit in ("1/cm", "um") and bool(re.search(words, info, re.I))
    range_ir = unit == "1/cm" and lo <= 2500 and hi <= 15000 or unit == "um" and hi > 3.4 and hi <= 60
    sub = ""
    if kind not in ("PL", "RAMAN", "F") and quantity_of(x_name) != "RAMAN" and quantity_of(stem) not in ("PL", "RAMAN") and (
            named or range_ir and kind not in ("I", "") or range_ir and top <= 150 and quantity_of(info) != "RAMAN"
            or not unit and not kind and 3400 <= hi <= 8500 and lo >= 300 and top <= 150):
        sub = kind if kind in ("A", "T", "R") else ""
        if not (named or kind or unit):
            said = False
            notes.append("The file does not say what was measured. It looks like FTIR data and is used as that. If this is wrong, right-click the file and choose the type.")
        kind = "FTIR"
    if kind in ("", "I"):                               # the x axis, the file name and the header may say it
        if quantity_of(x_name) == "RAMAN":
            kind = "RAMAN"
        elif (q := quantity_of(stem)) in ("PL", "RAMAN") or q and not kind and re.search(
                r"transmi|reflect|absorb|(?<![a-z])(abs|drs)(?![a-z])|%", stem, re.I) and q != "I":
            kind = q
        elif (kind == "I" or top > 150) and (q := quantity_of(info)) in ("PL", "RAMAN"):
            kind = q
        elif kind == "I" and unit == "1/cm":
            kind = "RAMAN"
    if kind in ("", "I"):
        said = False
        if not unit and hi > 60 and lo < 170:           # no UV-Vis spectrum starts there
            kind = "RAMAN"
        elif kind == "I" or top > 150:                  # an intensity
            kind = "RAMAN" if unit in ("", "1/cm") and (lo < 300 or hi > 1800 or hi - lo > 1100) else "PL"
        else:
            n = max(2, len(y) // 8)
            order = np.argsort(x)
            a, b = np.median(y[order[:n]]), np.median(y[order[-n:]])
            if unit in ("eV", "1/cm"):
                a, b = b, a
            falls = a < 0.6 * b                         # low in the UV, high at long wavelengths
            kind = "T" if top > 10 or falls and top <= 1.1 and low > -0.05 else "A"
        notes.append(f"The file does not say what was measured. It looks like {KINDS[kind] if kind in ('RAMAN', 'FTIR') else KINDS[kind].lower()} data and is used as that. "
                     "If this is wrong, right-click the file and choose the type.")
    if not unit and kind not in ("RAMAN", "FTIR"):
        guess = "eV" if hi < 15 else "nm" if hi < 4000 else "1/cm"
        if guess != "nm":
            unit = guess
            notes.append(f"The file does not give the unit of the first column. It is taken as {'photon energy in eV' if unit == 'eV' else 'wavenumber in cm⁻¹'}.")
    px, py = in_order(x, y, unit, kind)
    s = Scan(Path(path), "", px, py, kind=kind, percent="%" in text and kind in ("T", "R", "FTIR"), raw=py, said=said, meta=meta, notes=notes, file_x=x, file_y=y, unit=unit, sub=sub)
    s.y = s.values(kind)[1]
    return s


def perkin_elmer(path, lines):
    """PerkinElmer ASCII: the units follow the line #GR, the numbers follow #DATA"""
    k = lines.index("#DATA")
    unit = [x.strip() for x in lines[lines.index("#GR") + 1:][:2]] if "#GR" in lines else ["nm", ""]
    rows = [[number(c) for c in split(x)] for x in lines[k + 1:] if x.strip()]
    rows = np.array([r[:2] for r in rows if len(r) > 1 and None not in r[:2]], float)
    if len(rows) < 8:
        raise DataError("No spectrum was found after #DATA.")
    head = [x.strip() for x in lines[:k] if x.strip()]
    meta = {f"Line {i}": x for i, x in enumerate(head, 1) if number(x) is None}
    return [make(path, rows[:, 0], rows[:, 1], unit[0] or "nm", unit[1] if len(unit) > 1 else "", meta)]


def bw_tek(path, lines):
    """B&W Tek: many columns (pixel, wavelength, Raman shift, dark, raw …). The Raman shift and the dark-subtracted data are used"""
    k = next(i for i, x in enumerate(lines) if x.startswith("Pixel;"))
    names = [c.strip() for c in lines[k].split(";")]
    rows = [x.split(";") for x in lines[k + 1:] if x.strip()]

    def column(*words):
        return next((i for w in words for i, n in enumerate(names) if n.lower().startswith(w)), None)
    i, j = column("raman shift"), column("dark subtracted", "raw data")
    if i is None or j is None:
        raise DataError("This B&W Tek file has no Raman shift. Save it again with the laser wavelength set in the program of the spectrometer.")
    xy = [(number(r[i]), number(r[j])) for r in rows if len(r) > max(i, j)]
    xy = np.array([v for v in xy if None not in v], float)
    meta = {c[0].strip(): c[1].strip() for x in lines[:k] if len(c := x.split(";")) > 1 and c[1].strip()}
    if len(xy) < 8:
        raise DataError("No Raman spectrum was found in this B&W Tek file.")
    return [make(path, xy[:, 0], xy[:, 1], "Raman shift (cm-1)", "Intensity", meta)]


def load_text(path):
    lines = [x.rstrip("\r") for x in read_text(path).split("\n")]
    clean = [x.strip() for x in lines]
    if "#DATA" in clean:
        return perkin_elmer(path, clean)
    if any(x.startswith("Pixel;") for x in clean[:200]) and "Raman Shift" in "".join(clean[:200]):
        return bw_tek(path, clean)
    return scans_in_rows(path, [split(x) for x in lines])


def load_excel(path):
    from python_calamine import CalamineWorkbook
    try:
        book = CalamineWorkbook.from_path(str(path))
    except Exception:
        try:
            return load_text(path)                  # some instruments write plain text with an .xls name
        except Exception:
            raise DataError("This Excel file could not be read.") from None
    out = []
    for name in book.sheet_names:
        rows = [["" if c is None else c for c in r] for r in book.get_sheet_by_name(name).to_python(skip_empty_area=True)]
        out += scans_in_rows(path, rows, name if len(book.sheet_names) > 1 else "")
    return out


def load_file(path):
    """All spectra in a file, as a list of Scan"""
    path = Path(path)
    kind = path.suffix.lower()
    if kind in BINARY:
        raise DataError(f"This is a binary {BINARY[kind]} file, which PhotonView cannot read. Save the spectrum as text (.txt, .csv or .asc) "
                        "in the program of your spectrometer, then open that file.")
    scans = load_excel(path) if kind in EXCEL else load_text(path)
    if not scans:
        raise DataError("No spectrum was found. The file needs a column with the wavelength (nm), energy (eV), wavenumber or Raman shift (cm⁻¹) "
                        "and a column with the measured values.")
    seen = {}
    for s in scans:
        name = f"{path.stem}: {s.label}" if s.label else path.stem
        seen[name] = seen.get(name, 0) + 1
        s.label = name if seen[name] == 1 else f"{name} ({seen[name]})"
    return scans
