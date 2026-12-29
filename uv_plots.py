# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the PhotonView contributors
"""Drawing functions shared by the screen and by the exported figures."""
from __future__ import annotations

import re
from dataclasses import dataclass, field as _field, replace
from functools import lru_cache

import matplotlib
import numpy as np
from matplotlib import font_manager
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.markers import MarkerStyle
from matplotlib.path import Path
from matplotlib.textpath import TextPath
from matplotlib.ticker import AutoMinorLocator, LogLocator, MaxNLocator, MultipleLocator, NullFormatter, NullLocator
from matplotlib.transforms import Affine2D

from uv_colors import PALETTES, curve_colors
from uv_read import FAMILY, HC

BLUE, RED, INK, GRAY, PALE = "#1F5FA8", "#C4401F", "#1E2329", "#7A828D", "#B9C2CC"

_installed = {f.name for f in font_manager.fontManager.ttflist}
matplotlib.rcParams["font.family"] = "sans-serif"
matplotlib.rcParams["font.sans-serif"] = [
    f for f in ("Arial", "Helvetica", "Liberation Sans", "DejaVu Sans") if f in _installed]
matplotlib.rcParams["mathtext.default"] = "regular"
matplotlib.rcParams["axes.unicode_minus"] = True
matplotlib.rcParams["svg.fonttype"] = "none"   # text stays editable
matplotlib.rcParams["pdf.fonttype"] = 42


@dataclass
class Axis:
    """User settings of one axis, None = automatic."""
    lo: float | None = None
    hi: float | None = None
    step: float | None = None
    minor: int | None = None   # minor ticks between two major ticks
    title: str = ""            # own text of the axis, "" = automatic
    major_dir: str = ""        # "in", "out", "none"; "" = automatic (in)
    minor_dir: str = ""

    def look(self):
        """Without the range: the part that is worth keeping for the next time"""
        return Axis(None, None, None, self.minor, self.title, self.major_dir, self.minor_dir)


# The symbols of Origin, with their numbers there (LabTalk: set -k). STROKES have no inside
SHAPES = {"s": 1, "o": 2, "^": 3, "v": 4, "D": 5, "<": 15, ">": 16, "h": 17, "*": 18, "p": 19}
STROKES = {"+": 6, "x": 7, "a": 8, "_": 9, "|": 10}
# what is inside a symbol (set -kf): filled, empty, a dot, +, ×, − or |, or one half filled
FILLS = {"solid": 0, "open": 1, "dot": 2, "+": 4, "x": 5, "-": 6, "|": 7, "top": 8, "right": 9, "bottom": 10, "left": 11}


@dataclass
class Mark:
    """How the curves of one kind of plot are drawn: the tab Lines and symbols of the window Graph properties"""
    plot: str = "line"         # "line", "scatter" or "both"
    symbol: str = "o"          # one of SHAPES or STROKES
    fill: str = "solid"        # one of FILLS
    each: bool = False         # the next symbol for every curve
    size: float = 4            # of the symbols, points
    edge: float = 0            # of the symbols, points. 0 = automatic
    every: int = 0             # 1 = a symbol at every point, 5 = at one of five points, 0 = automatic
    width: float = 0           # of the line, points. 0 = as in the Export window

    @property
    def rim(self):
        """Thickness of the edge in points. The automatic one grows with the symbol"""
        return self.edge or min(1.5, 0.3 + 0.16 * self.size)


# kind of plot: its usual look
MARKS = {"abs": Mark(), "tauc": Mark(), "PL": Mark(), "RAMAN": Mark(), "FTIR": Mark()}


@dataclass
class Style:
    """Defaults for exported figures."""
    width_mm: float = 80
    height_mm: float = 60
    label_pt: float = 18
    tick_pt: float = 12
    frame_lw: float = 2
    line_lw: float = 1.5
    dpi: int = 600
    fmt: str = "tiff"
    data_color: str = BLUE
    fit_color: str = RED
    axes: dict = _field(default_factory=dict)      # axis name: Axis
    marks: dict = _field(default_factory=dict)     # kind of plot: Mark, only those the user has changed
    small: float = 1          # symbols of the small plots on the screen, compared with their size in points
    frame: bool = False       # width_mm and height_mm are those of the frame of the axes, not of the whole figure

    def mark(self, kind, own=None):
        """own: the settings of one file, {kind of plot: {field of Mark: value}}"""
        return replace(self.marks.get(kind) or MARKS[kind], **(own or {}).get(kind, {}))

    @property
    def size_in(self):
        return self.width_mm / 25.4, self.height_mm / 25.4


SCREEN = Style(label_pt=12, tick_pt=10, frame_lw=1.2, line_lw=1.3)
SCREEN_SMALL = Style(label_pt=9, tick_pt=8, frame_lw=1.0, line_lw=1.0, small=0.75)


@dataclass
class View:
    """What to show: absorbance, Tauc plots, PL, Raman and FTIR have one each"""
    y: str = "A"               # absorbance: "A", "F" (Kubelka-Munk), "K" (absorption coefficient), "raw" (as measured); FTIR: "raw", "A", "T"
    scale: str = "lin"         # absorbance: "lin", "log"
    x: str = "nm"              # absorbance: "nm", "eV"
    norm: bool = False         # comparisons: every curve has height 1
    offset: float = 0          # comparisons: heights between the curves
    fit: bool = True           # Tauc: straight line and gap
    labels: bool = True        # Tauc: the gap as text; PL, Raman, FTIR: position at every peak of a single spectrum
    tags: bool = False         # the same for comparisons


NAMES = {"direct": "Direct", "indirect": "Indirect"}


def plain(text):
    """Typed text: H_{2}O and cm^{-1} become small digits"""
    return re.sub(r"(?<!\\)([_^])\{([^{}$]+)\}", r"$\1{\2}$", text) if "$" not in text else text


# --------------------------------------------------------------------------
# From results to plotted numbers
# --------------------------------------------------------------------------
def curve(r, view, soft=False):
    """Absorbance plot: (x, y). soft: the smoothed curve"""
    if r.kind == "FTIR":
        y = r.smooth_raw if soft else r.raw
        if y is None or view.y == "raw" or view.y == r.sub or view.y == "T" and r.sub != "A":
            return r.x, y
        return r.x, 100 * 10.0 ** -y if view.y == "T" else -np.log10(np.maximum(y, 1e-3) / 100)
    if r.kind in FAMILY:
        return (HC / r.x if view.x == "eV" and r.kind == "PL" else r.x), (r.smooth_raw if soft else r.raw)
    y = {"F": (r.km, r.smooth_km), "A": (r.absorb, r.smooth_absorb), "K": (r.alpha, r.smooth_alpha), "raw": (r.raw, r.smooth_raw)}[view.y][1 if soft else 0]
    return (HC / r.x if view.x == "eV" else r.x), y


def y_text(results, view):
    kinds = {r.kind for r in results}
    if kinds == {"FTIR"}:
        subs = {r.sub for r in results} if view.y == "raw" else {view.y}
        return {"A": "Absorbance (a.u.)", "T": "Transmittance (%)", "R": "Reflectance (%)"}[subs.pop()] if len(subs) == 1 else "Signal (a.u.)"
    if kinds <= set(FAMILY):
        return "PL intensity (a.u.)" if kinds == {"PL"} else "Intensity (a.u.)"
    if view.y == "K":
        return "α (cm$^{-1}$)"
    if view.y == "F":
        return "F(R) (a.u.)"
    if len(kinds) > 1:
        return "Absorbance (a.u.)" if view.y == "A" else "Signal (a.u.)"
    k = kinds.pop()
    if view.y == "raw":
        return {"A": "Absorbance (a.u.)", "T": "Transmittance (%)", "R": "Reflectance (%)", "F": "F(R) (a.u.)"}[k]
    return {"R": "log(1/R)", "F": "F(R) (a.u.)"}.get(k, "Absorbance (a.u.)")


def tauc_text(sign, name, ten=0, norm=False):
    unit = "eV$^2$" if name == "direct" else "eV$^{1/2}$"
    if sign == "α":
        unit += " cm$^{-2}$" if name == "direct" else " cm$^{-1/2}$"
    power = "$^2$" if name == "direct" else "$^{1/2}$"
    what = {"α": "(αhν)", "A": "(Ahν)", "F(R)": "(F(R)hν)"}.get(sign, "(αhν)") + power
    if norm:
        return what + " (norm.)"
    if not sign:
        return what + " (a.u.)"
    return f"{what} ({f'10$^{{{ten}}}$ ' if ten else ''}{unit})"


def ten_of(top):
    """Power of ten taken out of the numbers of the axis"""
    n = int(np.floor(np.log10(top))) if top > 0 and np.isfinite(top) else 0
    return n if n >= 4 or n <= -3 else 0


def tauc_window(ts):
    """The part of the energy axis that matters: from somewhat below the lowest gap to the end of the data"""
    lo, hi = min(t.e[0] for t in ts), max(t.e[-1] for t in ts)
    gaps = [t.eg for t in ts if t.eg == t.eg]
    if gaps:
        lo = max(lo, min(gaps) - max(0.6, 0.35 * (hi - min(gaps))))
    return float(lo), float(hi)


# --------------------------------------------------------------------------
# Drawing
# --------------------------------------------------------------------------
def _lines(ax):
    return [np.asarray(v.get_ydata(), float) for v in ax.get_lines() if v.get_gid() in ("data", "raw")]


def _grow(ax, st, name, room=0.07, below=0.03, zero=True):
    """Room above and below the curves inside the visible x range"""
    lo, hi = ax.get_xlim()
    ys = []
    for v in ax.get_lines():
        if v.get_gid() == "data":
            x, y = (np.asarray(z, float) for z in v.get_data())
            m = (x >= min(lo, hi)) & (x <= max(lo, hi)) & np.isfinite(y)
            ys.append(y[m])
    y = np.concatenate(ys) if ys else np.array([0.0, 1.0])
    if not len(y):
        y = np.array([0.0, 1.0])
    if ax.get_yscale() == "log":
        y = y[y > 0] if (y > 0).any() else np.array([0.1, 1])
        top = y.max()
        low = max(np.percentile(y, 1) / 1.5, top * 1e-8)
        ax.set_ylim(low, top * (top / low) ** 0.05 * 1.1)
        return
    top, low = y.max(), min(y.min(), 0) if zero else y.min()
    ax.set_ylim(low, top if top > low else low + 1)
    stretch(ax, room, below)


def _minor(ax, which, st, direction="in"):
    ax.tick_params(axis=which, which="minor", direction=direction, width=st.frame_lw * 0.55, length=max(2, st.tick_pt * 0.2), color=INK)


def stretch(ax, room, below=0.0):
    """More empty height above (and below) the curves: shares of the new height, right for every scale"""
    t = ax.yaxis.get_transform()
    lo, hi = t.transform(np.array(ax.get_ylim(), float))
    full = (hi - lo) / max(1 - room - below, 0.05)
    lo, hi = lo - below * full, lo - below * full + full
    ax.set_ylim(*t.inverted().transform(np.array([lo, hi])))


@lru_cache(maxsize=None)
def symbol(shape, fill="solid"):
    """The marker of matplotlib for a symbol of Origin"""
    if shape in STROKES:
        return MarkerStyle((8, 2, 0) if shape == "a" else shape)
    if FILLS[fill] < 2:
        return MarkerStyle(shape)
    if FILLS[fill] > 7:
        return MarkerStyle(shape, fill)
    edge = MarkerStyle(shape)
    edge = edge.get_path().transformed(edge.get_transform())
    corners = edge.to_polygons()[0]
    a, b = corners, np.roll(corners, -1, axis=0)
    middle = corners[:-1].mean(axis=0) if np.allclose(corners[0], corners[-1]) else corners.mean(axis=0)

    def rim(angle):
        """Where a line from the middle in this direction leaves the symbol"""
        d, e = np.array([np.cos(angle), np.sin(angle)]), b - a
        with np.errstate(all="ignore"):
            det = d[0] * -e[:, 1] + d[1] * e[:, 0]
            v = a - middle
            t, u = (-v[:, 0] * e[:, 1] + v[:, 1] * e[:, 0]) / det, (d[0] * v[:, 1] - d[1] * v[:, 0]) / det
        return middle + d * max(t[(u >= -1e-9) & (u <= 1 + 1e-9) & (t > 0) & np.isfinite(t)])
    if fill == "dot":
        inside = [Path.unit_circle().transformed(Affine2D().scale(0.02).translate(*middle))]
    else:
        inside = [Path([rim(np.radians(k + 180)), rim(np.radians(k))]) for k in {"+": (0, 90), "x": (45, 135), "-": (0,), "|": (90,)}[fill]]
    path = Path.make_compound_path(edge, *inside)
    return MarkerStyle(path, transform=Affine2D().scale(2 * np.abs(path.vertices).max()))        # matplotlib makes it 1 wide: back to its size


def next_symbol(shape, i):
    """The symbol of curve i, when every curve has its own and the first one has this shape"""
    row = list(SHAPES if shape in SHAPES else STROKES)
    return row[(row.index(shape) + i) % len(row)]


def _curve(ax, x, y, st, kind, look, i=0, **more):
    """One curve as a line, as symbols, or both, as set in the window Graph properties.

    look: (color, line style) and perhaps the settings of this file alone, see Style.mark. i: number of the curve"""
    color, ls, own = (*look, {})[:3]
    m = st.mark(kind, own)
    style = {"color": color, "ls": ls if m.plot != "scatter" else "", "lw": m.width * st.small or st.line_lw}
    shape = fill = ""
    if m.plot != "line":
        shape, fill = next_symbol(m.symbol, i) if m.each and "symbol" not in (own or {}).get(kind, {}) else m.symbol, m.fill
        # automatic: every point, but on a line only so many that they do not touch, evenly spaced along the curve. As a part of the plot's diagonal
        n = m.every if m.every > 1 else None if m.every or m.plot == "scatter" else 0.035 + 0.006 * m.size
        inside = color if fill == "solid" or FILLS[fill] > 7 else "white"
        style |= {"marker": symbol(shape, fill), "ms": m.size * st.small, "mew": m.rim * st.small,
                  "mec": color, "mfc": inside, "markerfacecoloralt": "white", "markevery": n}
    line, = ax.plot(x, y, **style, **more)
    line.fv_symbol = shape, fill                          # for Origin
    ax.fv_kinds = {**getattr(ax, "fv_kinds", {}), kind: True}
    return line


class _SmallTicks(LogLocator):
    """The small ticks of a log axis: 2 to 9, and the decades where the number is left out"""
    def __init__(self):
        super().__init__(subs="auto")

    def tick_values(self, vmin, vmax):
        ticks = super().tick_values(vmin, vmax)
        lo, hi = sorted((vmin, vmax))
        if len(ticks) and lo > 0 and hi > 1000 * lo:
            ticks = np.sort(np.append(ticks, 10.0 ** np.arange(np.ceil(np.log10(lo)), np.floor(np.log10(hi)) + 1)))
        return ticks


def draw_absorbance(ax, items, st, view, looks=None, size=None):
    """One or more spectra: absorbance, PL or Raman. items: [(legend text, result), ...]. looks: [(color, line style, own settings), ...]"""
    many = len(items) > 1
    looks = looks or ([(st.data_color, "-")] if not many else curve_colors(PALETTES["Default"], len(items)))
    results = [r for _, r in items]
    kind, moves = results[0].kind, []
    for i, ((label, r), look) in enumerate(zip(items, looks)):
        x, y = curve(r, view)
        if y is None:
            continue
        k, up = 1.0, 0.0
        soft = curve(r, view, True)[1]
        main = y if soft is None else soft
        if many:
            top = float(np.nanmax(main)) or 1.0
            k = 1 / abs(top) if view.norm else 1.0
        if many and view.offset and view.scale == "lin":
            up = view.offset * i * (1.0 if view.norm else max(float(np.nanmax(c)) for r2 in results if (c := curve(r2, view)[1]) is not None))
        elif many and view.offset:
            k *= 10 ** (view.offset * i)

        def put(v, k=k, up=up):
            v = v * k + up
            return np.where(v > 0, v, np.nan) if view.scale == "log" else v
        moves.append(put)
        if soft is not None and not many:                            # the measured points stay visible
            ax.plot(x, put(y), color=PALE, lw=st.line_lw * 0.7, gid="raw", zorder=1)
        _curve(ax, x, put(main), st, FAMILY.get(kind, "abs"), look, i, label=label, gid="data", zorder=3 + len(items) - i)
    n = 4 if st.label_pt > 14 else 6
    hide = many and view.offset > 0
    text = y_text(results, view)
    if many and view.norm:
        text = re.sub(r"\s*\([^()]*\)$", "", text) + " (norm.)"
    if view.scale == "log":
        ax.set_yscale("log")
    ax.set_xlim(*ax.dataLim.intervalx)
    ten = 0
    if view.scale == "lin" and view.y == "K" and not (many and view.norm) and ax.get_lines():
        ten = ten_of(max(np.nanmax(v) for v in _lines(ax)))
        for v in ax.get_lines():
            v.set_ydata(np.asarray(v.get_ydata()) / 10.0 ** ten)
        text = f"α (10$^{{{ten}}}$ cm$^{{-1}}$)" if ten else text
        ax.relim()
    if kind == "FTIR":                                                # high wavenumbers on the left, as usual
        ax.set_xlim(*ax.get_xlim()[::-1])
    down = kind == "FTIR" and (view.y == "T" or view.y == "raw" and all(r.sub != "A" for r in results))
    ev = view.x == "eV" and kind in ("PL", "A", "T", "R", "F")
    _dress(ax, st, "Raman shift (cm$^{-1}$)" if kind == "RAMAN" else "Wavenumber (cm$^{-1}$)" if kind == "FTIR" else "Photon energy (eV)" if ev else "Wavelength (nm)", text, nx=n, ny=n)
    if view.scale == "log":
        ax.yaxis.set_major_locator(LogLocator(numticks=n + 1))
        ax.yaxis.set_minor_locator(_SmallTicks())
        ax.yaxis.set_minor_formatter(NullFormatter())
        _minor(ax, "y", st)
    _grow(ax, st, "", zero=not down)
    if hide:
        ax.tick_params(axis="y", which="both", labelleft=False)
        if view.scale == "lin":
            ax.set_yticks([])
    if kind in FAMILY:
        if view.tags if many else view.labels:
            _peak_labels(ax, results, view, st, moves, [c for c, *_ in looks] if many else [INK], size or (400, 300), down, [(*k, {})[2] for k in looks])
        _apply(ax, "x", "pl_ev" if ev else "pl_nm" if kind == "PL" else f"{kind.lower()}_x", view.x if kind == "PL" else "cm⁻¹", st)
        _apply(ax, "y", f"ftir_{view.y.lower()}{view.scale}" if kind == "FTIR" else f"{kind.lower()}_i{view.scale}", "", st)
        return
    _apply(ax, "x", f"abs_{'ev' if ev else 'nm'}", view.x, st)
    _apply(ax, "y", f"abs_{view.y.lower()}{view.scale}", f"10^{ten} cm⁻¹" if ten else "", st)


def peak_text(r, view, p):
    return f"{HC / p.x:.2f}" if r.kind == "PL" and view.x == "eV" else f"{p.x:.0f}" if r.kind in ("PL", "FTIR") else f"{p.x:.1f}"


def _peak_labels(ax, results, view, st, moves, colors, size, down=False, own=()):
    """Position above every peak. A label that would touch a higher one is left out."""
    w_pt, h_pt = size
    fs = max(6.0, st.tick_pt * (0.8 if len(results) == 1 else 0.7))
    tall = (_text_width("888.8", fs) + 6) / h_pt
    if any(r.peaks for r in results):
        stretch(ax, 0 if down else min(0.35, tall), min(0.35, tall) if down else 0)
    used, looks = [], [st.mark(FAMILY[r.kind], o) for r, o in zip(results, own)]
    away = [3 + (m.size * st.small / 2 if m.plot != "line" else 0) for m in looks]                       # above the symbols
    flat = lambda x, y: ax.transLimits.transform(ax.transScale.transform((x, y)))                   # noqa: E731
    for i, r in reversed(list(enumerate(results))):
        for p in sorted(r.peaks, key=lambda p: -p.rise):
            x = HC / p.x if r.kind == "PL" and view.x == "eV" else p.x
            height = p.height
            if r.kind == "FTIR":
                a, b = curve(r, view)
                height = float(np.interp(p.x, a, b))
            y = float(moves[i](np.array([height]))[0])
            if not np.isfinite(y):
                continue
            u, v = flat(x, y)
            if not 0 <= u <= 1 or any(abs(u - a) * w_pt < fs * 1.15 and v < b + tall and b < v + tall for a, b in used):
                continue
            used.append((u, v))
            ax.annotate(peak_text(r, view, p), (x, y), xytext=(0, -away[i] if down else away[i]), textcoords="offset points", rotation=90, ha="center", va="top" if down else "bottom", fontsize=fs,
                        color=colors[i % len(colors)], annotation_clip=True, zorder=30,
                        bbox=dict(facecolor="white", edgecolor="none", pad=0.3, alpha=0.75) if len(results) > 1 else None)


def gap_text(name, t, sign=False):
    v = f"{t.eg:.2f} eV" if t.eg == t.eg else "not found"
    return f"{NAMES[name]} $E_g$ = {v}" if sign else f"$E_g$ = {v}"


def _tauc_curve(ax, t, k, look, i, st, view, line_color, label=None, z=3, fit=True):
    _curve(ax, t.e, t.y * k, st, "tauc", look, i, label=label, gid="data", zorder=z)
    if fit and view.fit and t.slope == t.slope and t.eg == t.eg:
        end = t.hi + 0.12 * (t.hi - t.eg)
        x0 = t.eg if t.base is None or t.eg < -t.cut / t.slope else t.eg
        x = np.array([x0, end])
        ax.plot(x, (t.slope * x + t.cut) * k, color=line_color, lw=st.line_lw * 0.9, ls=(0, (5, 2.2)), gid="line", zorder=z + 20)
        y0 = 0.0
        if t.base:
            q, c, a, _ = t.base
            xb = np.array([a, t.eg + 0.05])
            ax.plot(xb, (q * xb + c) * k, color=line_color, lw=st.line_lw * 0.7, ls=(0, (2, 1.5)), gid="line", zorder=z + 20)
            y0 = q * t.eg + c
        dot, = ax.plot([t.eg], [y0 * k], marker="o", ms=max(3.0, st.tick_pt * 0.38), color=line_color, mec="white", mew=0.5, ls="", gid="ref", clip_on=False, zorder=z + 21)
        dot.fv_symbol = "o", "solid"


def draw_tauc(ax, items, st, view, name, looks=None, size=None, window=None):
    """Tauc plot of one kind ("direct" or "indirect") for one or more spectra"""
    many = len(items) > 1
    looks = looks or ([(st.data_color, "-")] if not many else curve_colors(PALETTES["Default"], len(items)))
    ts = [getattr(r, name) for _, r in items]
    window = window or tauc_window(ts)
    signs = {r.sign for _, r in items}
    sign = signs.pop() if len(signs) == 1 else ""

    def top(t):
        """Height of a normalized curve: the end of its straight line, so that edges can be compared"""
        if t.slope == t.slope and t.eg == t.eg:
            return t.slope * t.hi + t.cut
        return float(t.y.max()) or 1.0
    norm = many and view.norm
    m = [t.y[(t.e >= window[0]) & (t.e <= window[1])] for t in ts]
    high = max((float(v.max()) for v in m if len(v)), default=1.0)
    ten = 0 if norm else ten_of(high)
    for i, ((label, r), t, look) in enumerate(zip(items, ts, looks)):
        k = 1 / top(t) if norm else 10.0 ** -ten
        text = f"{label}, {t.eg:.2f} eV" if many and view.labels and view.fit and t.eg == t.eg else label
        _tauc_curve(ax, t, k, look, i, st, view, look[0] if many else st.fit_color, text, 3 + len(items) - i)
    n = 4 if st.label_pt > 14 else 5
    _dress(ax, st, "hν (eV)", tauc_text(sign, name, ten, norm), nx=n, ny=n)
    ax.set_xlim(*window)
    _grow(ax, st, "", below=0.0)
    ax.set_ylim(0, ax.get_ylim()[1])
    _apply(ax, "x", f"{name}_x", "eV", st)
    _apply(ax, "y", f"{name}_y", f"10^{ten}" if ten else "", st)
    if not many and view.fit and view.labels:
        w_pt, h_pt = size or (400, 300)
        note_inside(ax, gap_text(name, ts[0]), w_pt, h_pt, st)


def draw_both(ax, r, st, view, size=None, own=None):
    """Direct (left axis) and indirect (right axis) Tauc plot of one spectrum in one frame. Returns the second axes"""
    other = ax.twinx()
    window = tauc_window([r.direct, r.indirect])
    n = 4 if st.label_pt > 14 else 5
    for i, (a, name, color) in enumerate(((ax, "direct", st.data_color), (other, "indirect", st.fit_color))):
        t = getattr(r, name)
        m = (t.e >= window[0]) & (t.e <= window[1])
        ten = ten_of(float(t.y[m].max()) if m.any() else 1.0)
        _tauc_curve(a, t, 10.0 ** -ten, (color, "-", own), i, st, view, INK if name == "direct" else GRAY)
        _dress(a, st, "hν (eV)" if a is ax else "", tauc_text(r.sign, name, ten), ycolor=color, nx=n, ny=n)
        a.set_xlim(*window)
        _grow(a, st, "", below=0.0)
        a.set_ylim(0, a.get_ylim()[1])
        if a is ax:
            _apply(a, "x", "direct_x", "eV", st)
        _apply(a, "y", f"{name}_y", f"10^{ten}" if ten else "", st)
    ax.tick_params(axis="y", right=False)
    if view.fit and view.labels:
        w_pt, h_pt = size or (400, 300)
        note_inside(other, "\n".join(gap_text(k, getattr(r, k), True) for k in NAMES), w_pt, h_pt, st, [ax, other])
    return other


PARTS = {"spec": "Spectrum", "abs": "Absorbance", "direct": "Direct gap", "indirect": "Indirect gap", "both": "Direct and indirect gap"}


def draw_part(ax, name, r, st, views, part, size=None, own=None):
    """One plot of one spectrum. own: lines and symbols of this file alone, see Style.mark"""
    one, looks = [(name, r)], [(st.data_color, "-", own)]
    if r.kind in FAMILY:
        draw_absorbance(ax, one, st, views[FAMILY[r.kind]], looks, size)
    elif part == "abs":
        draw_absorbance(ax, one, st, views["abs"], looks)
    elif part == "both":
        draw_both(ax, r, st, views["tauc"], size, own)
    else:
        draw_tauc(ax, one, st, views["tauc"], part, looks, size)


def shows(r, view):
    """False if this y axis does not exist for the spectrum: no thickness, or no reflectance"""
    return curve(r, view)[1] is not None


def _text_len(text, fs):
    return _text_width(re.sub(r"[${}\\_^]", "", text), fs)


def note_inside(ax, text, w_pt, h_pt, st, axes=None):
    """A few lines of text where they cover no curve."""
    lines = text.split("\n")
    count, spot = _occupied(axes or [ax]), None
    for fs in np.arange(max(6.0, st.tick_pt * 0.95), 4.9, -0.5):
        w = (max(_text_len(t, fs) for t in lines) + 3) / w_pt
        h = len(lines) * 1.3 * fs / h_pt
        spot = _free_spot(count, w, h, 5 / w_pt, 5 / h_pt)
        if spot:
            break
    spot = spot or _free_spot(count, min(w, 0.9), min(h, 0.9), 0.02, 0.02, any_spot=True) or (0.03, 0.6)
    ax.text(spot[0], spot[1] + h, text, transform=ax.transAxes, fontsize=fs, color=INK, va="top", linespacing=1.2, zorder=40)


# --------------------------------------------------------------------------
# Figures to export
# --------------------------------------------------------------------------
def _single(st, draw):
    """One panel of the exact size, with the legend inside if there is more than one curve. draw(ax, size in points)"""
    size = None
    for _ in range(2):                           # the second time with the final size of the panel
        fig = Figure(figsize=st.size_in)
        ax = fig.add_axes([0, 0, 1, 1])
        draw(ax, size)
        size = _place(fig, [fig.axes], st)
    if has_legend(ax):
        legend_inside([ax], *size, st)
        _place(fig, [fig.axes], st)                  # tick labels can change when the range grew
    return fig


def part_figure(name, r, st, views, part, own=None) -> Figure:
    return _single(st, lambda ax, size: draw_part(ax, name, r, st, views, part, size, own))


def compare_figure(items, st, views, part, looks=None) -> Figure:
    if part in FAMILY:
        return _single(st, lambda ax, size: draw_absorbance(ax, items, st, views[part], looks, size))
    if part == "abs":
        return _single(st, lambda ax, size: draw_absorbance(ax, items, st, views["abs"], looks))
    return _single(st, lambda ax, size: draw_tauc(ax, items, st, views["tauc"], part, looks, size))


def grid_figure(items, st, views, part="abs") -> Figure:
    """Up to three panels per row; every panel has the requested size. items: [(title, result, own settings), ...]"""
    n = len(items)
    cols = min(3, n)
    rows = -(-n // cols)
    w, h = st.size_in
    title_h = 0.22
    fig = Figure(figsize=(w * cols, (h + title_h) * rows))
    subs, panels = fig.subfigures(rows, cols, squeeze=False), []
    for k, (label, r, *own) in enumerate(items):
        sf = subs[k // cols][k % cols]
        sf.text(0.5, 1 - 0.02, shorten(label, int(w * 72 / 5.2)), ha="center", va="top", fontsize=9, color=INK)
        ax = sf.add_axes([0, 0, 1, 1])
        draw_part(ax, label, r, st, views, part, (w * 50, h * 50), *own)
        panels.append(sf.axes)
    _place(fig, panels, st, cols, title_h * 72)
    return fig


# --------------------------------------------------------------------------
# Axes, legends and margins
# --------------------------------------------------------------------------
def _dress(ax, st: Style, xlabel, ylabel, ycolor=INK, nx=5, ny=5):
    for sp in ax.spines.values():
        sp.set_linewidth(st.frame_lw)
        sp.set_color(INK)
    ax.tick_params(labelsize=st.tick_pt, width=st.frame_lw * 0.75, length=max(3, st.tick_pt * 0.35),
                   direction="in", color=INK)
    ax.tick_params(axis="y", labelcolor=ycolor)
    ax.set_axisbelow(False)          # ticks stay visible on shaded areas
    if st.frame:
        ax.tick_params(which="both", pad=NUMBERS)
    ax.set_xlabel(xlabel, fontsize=st.label_pt, color=INK, labelpad=3 if st.frame else 2)
    ax.set_ylabel(ylabel, fontsize=st.label_pt, color=ycolor, labelpad=3 if st.frame else 2)
    ax.xaxis.set_major_locator(MaxNLocator(nx, steps=[1, 2, 2.5, 5, 10]))
    ax.yaxis.set_major_locator(MaxNLocator(ny, steps=[1, 2, 2.5, 5, 10]))


def _apply(ax, which, name, unit, st: Style):
    """Range, increment and minor ticks chosen by the user."""
    # remembered, so the axis window can show and read the current range and text
    ax.xv_titles = {**getattr(ax, "xv_titles", {}), which: ax.get_xlabel() if which == "x" else ax.get_ylabel()}
    ax.fv_axes = {**getattr(ax, "fv_axes", {}), which: (name, unit)}
    a = st.axes.get(name)
    if not a:
        return
    get, put = (ax.get_xlim, ax.set_xlim) if which == "x" else (ax.get_ylim, ax.set_ylim)
    lo, hi = get()
    turned = lo > hi                                  # FTIR: from high to low
    lo, hi = sorted((lo, hi))
    lo = a.lo if a.lo is not None else lo
    hi = a.hi if a.hi is not None else hi
    log = (ax.get_xscale() if which == "x" else ax.get_yscale()) == "log"
    if lo < hi and not (log and lo <= 0):
        put(*((hi, lo) if turned else (lo, hi)))
    axis = ax.xaxis if which == "x" else ax.yaxis
    if a.title:
        (ax.set_xlabel if which == "x" else ax.set_ylabel)(plain(a.title))
    lo, hi = sorted(get())
    if not log and a.step and (hi - lo) / a.step <= 100:
        axis.set_major_locator(MultipleLocator(a.step))
    if not log and a.minor is not None:
        axis.set_minor_locator(AutoMinorLocator(a.minor + 1) if a.minor else NullLocator())
        _minor(ax, which, st)
    if a.major_dir:
        ax.tick_params(axis=which, which="major", **({"length": 0} if a.major_dir == "none" else {"direction": a.major_dir}))
    if a.minor_dir:
        if a.minor_dir != "none" and not log and isinstance(axis.get_minor_locator(), NullLocator) and a.minor is None:
            axis.set_minor_locator(AutoMinorLocator(2))             # asking for minor ticks turns them on
        _minor(ax, which, st, "in" if a.minor_dir == "none" else a.minor_dir)
        if a.minor_dir == "none":
            ax.tick_params(axis=which, which="minor", length=0)


def _text_width(text, size):
    if not text.strip():
        return 0.0
    return TextPath((0, 0), text, size=size, prop=FontProperties()).get_extents().width


def _occupied(axes, nx=160, ny=120):
    """Running count of the plot cells that a curve passes through."""
    grid = np.zeros((nx + 1, ny + 1))
    f = np.linspace(0, 1, 8)[:, None, None]
    for ax in axes:
        if hasattr(ax, "xv_top"):
            grid[1:, 1 + int((1 - ax.xv_top) * ny):] = 1
        for line in ax.get_lines():
            if line.get_gid() == "ref":
                continue
            xy = np.column_stack([np.asarray(v, float) for v in line.get_data()])
            if len(xy) < 2:
                continue
            with np.errstate(all="ignore"):
                p = ax.transLimits.transform(ax.transScale.transform(xy)) * (nx, ny)
            p = (p[:-1] * (1 - f) + p[1:] * f).reshape(-1, 2)
            p = p[np.isfinite(p).all(axis=1)].astype(int)
            p = p[((p >= 0) & (p < (nx, ny))).all(axis=1)]
            grid[p[:, 0] + 1, p[:, 1] + 1] = 1
    return grid.cumsum(0).cumsum(1), nx, ny


def _free_spot(count, w, h, mx, my, any_spot=False):
    """Lower left corner of an empty place of size w x h (plot fractions), nearest to a corner; or None.
    any_spot: when nothing is empty, take the place with the fewest curves."""
    grid, nx, ny = count
    if w + 2 * mx > 1 or h + 2 * my > 1:
        return None
    x, y = np.meshgrid(np.linspace(mx, 1 - w - mx, 40), np.linspace(my, 1 - h - my, 40), indexing="ij")

    def cell(v, n):
        return np.clip(v * n, 0, n).astype(int)
    i0, i1 = cell(x - mx * 0.7, nx), np.minimum(cell(x + w + mx * 0.7, nx) + 1, nx)
    j0, j1 = cell(y - my * 0.7, ny), np.minimum(cell(y + h + my * 0.7, ny) + 1, ny)
    hits = grid[i1, j1] - grid[i0, j1] - grid[i1, j0] + grid[i0, j0]
    if hits.min() > 0 and not any_spot:
        return None
    far = np.minimum(x, 1 - w - x) + np.minimum(y, 1 - h - y) - 0.001 * y     # equal corners: take the top one
    far[hits > hits.min()] = np.inf
    k = np.unravel_index(np.argmin(far), far.shape)
    return x[k], y[k]


def legend_inside(axes, w_pt, h_pt, st: Style):
    """Legend inside the plot without covering a curve.

    axes: a list with the axes. Takes the largest text that fits in an
    empty place; when there is none, the y range grows to make room above the curves.
    """
    handles, labels = axes[0].get_legend_handles_labels()
    n = len(labels)
    unit = max(_text_width(t, 10) for t in labels) / 10       # width of the longest name at 1 pt
    big = max((v.get_markersize() for ax in axes for v in ax.get_lines() if v.get_marker() not in ("None", "", " ", None)), default=0)
    mx, my = (4 + max(1, big / 2)) / w_pt, (4 + max(1, big / 2)) / h_pt

    def size(fs, cols):
        return ((cols * (unit + 2.1) + (cols - 1) * 0.8 + 0.4) * fs / w_pt,
                (-(-n // cols) * 1.24 + 0.4) * fs / h_pt)

    count, spot = _occupied(axes), None
    top = max(6.0, round(st.tick_pt * 0.85 * 2) / 2)
    for fs in np.arange(top, 5.9, -0.5):
        for cols in (1, 2, 3):
            if cols <= n:
                spot = _free_spot(count, *size(fs, cols), mx, my)
            if spot:
                break
        if spot:
            break
    fixed = any(st.axes.get(ax.fv_axes["y"][0]) and st.axes[ax.fv_axes["y"][0]].hi is not None for ax in axes)
    if not spot and fixed:                                   # the user's range is not changed
        for fs in np.arange(6, 3.9, -0.5):
            for cols in (1, 2, 3):
                spot = spot or _free_spot(count, *size(fs, cols), mx, my, any_spot=True)
            if spot:
                cols = next(c for c in (1, 2, 3) if _free_spot(count, *size(fs, c), mx, my, any_spot=True))
                break
    if not spot:
        for fs in np.arange(min(top, 8), 3.9, -0.5):
            cols = max([c for c in range(1, min(n, 8) + 1) if size(fs, c)[0] + 2 * mx <= 1], default=1)
            if size(fs, cols)[1] <= 0.36:
                break
        w, h = size(fs, cols)
        room = min(0.6, h + 2.2 * my)
        for ax in axes:                                  # same factor for both, so the zeros stay level
            stretch(ax, 1 - (1 - room) / 0.95)                              # the curves end at 95 %
        spot = mx, 1 - h - my
    leg = axes[-1].legend(handles, labels, loc="lower left", bbox_to_anchor=spot, fontsize=fs, ncols=cols,
                          borderaxespad=0, borderpad=0.2, labelspacing=0.22, handlelength=1.5, handletextpad=0.5,
                          columnspacing=0.8, markerscale=min(1, 0.9 * fs / max(big, 1)), framealpha=0.75, facecolor="white", edgecolor="none", fancybox=False)
    leg.set_in_layout(False)
    return leg


def has_legend(ax):
    """A single unnamed curve needs no legend."""
    return len(ax.get_legend_handles_labels()[1]) > 1


def _tick_chars(ax):
    p = ax.yaxis.get_tick_params()
    if not p.get("labelleft", True) and not p.get("labelright", False):
        return 0
    ticks = [v for v in ax.get_yticks() if ax.get_ylim()[0] <= v <= ax.get_ylim()[1]]
    texts = ax.yaxis.get_major_formatter().format_ticks(ticks)
    return max((3.2 if "$" in t else len(t) - t.count(".") / 2 for t in texts), default=3)      # "$" = power of ten. A point is half as wide


def _outward(ax, which):
    """Length of the ticks that point away from the plot, in points"""
    axis = ax.xaxis if which == "x" else ax.yaxis
    return max((t.get("length", 0) for t in (axis.get_tick_params("major"), axis.get_tick_params("minor")) if t.get("direction") == "out"), default=0)


# Graphs in Origin: room around the frame in mm (left, right, bottom, top). With a frame of 80 x 60 mm this is a page of 4.092 x 3.252 inch
ROOM = 19.219, 4.718, 18.876, 3.725
NUMBERS = 4.7           # points from the frame to the numbers in Origin: 1.13 times the length of the ticks, also when they point inwards. Measured in Origin 2024


def _margins(axes, st: Style, top_pt=0.0):
    """Left, right, bottom and top of the frame in points, worked out from the text size, so panels line up and nothing is cut off"""
    if st.frame:                                          # always the same page. Only long numbers, long names or a second y axis need more
        left, right, bottom, top = (v / 25.4 * 72 for v in ROOM)

        def side(ax):
            return max(left, NUMBERS + st.tick_pt * 0.556 * _tick_chars(ax) + 3 + st.label_pt * (1.25 if "^" in ax.get_ylabel() else 0.94) + 3)      # small raised letters
        tall = bottom + st.size_in[1] * 72 + top
        long = max(_text_width(a.get_ylabel(), st.label_pt) for a in axes) + 6
        return side(axes[0]), side(axes[1]) if len(axes) > 1 else right, bottom, top_pt + top + max(0, long - tall)
    out = {w: _outward(axes[0], w) for w in "xy"}

    def side(ax):
        return st.label_pt * 1.3 + st.tick_pt * (0.56 * _tick_chars(ax) + 0.5) + 6
    return (side(axes[0]) + out["y"], side(axes[1]) if len(axes) > 1 else st.tick_pt * 0.9, st.label_pt * 1.4 + st.tick_pt * 1.4 + 2 + out["x"],
            top_pt + st.frame_lw + 2)


def _place(fig, panels, st: Style, cols=1, top_pt=0.0):
    """Gives the figure its size and every frame its place. panels: the axes of every panel. Returns the size of a frame in points"""
    w, h = (v * 72 for v in st.size_in)
    m = [_margins(axes, st, top_pt) for axes in panels]
    pw = w + max(a + b for a, b, _, _ in m) if st.frame else w                   # one panel
    ph = h + max(c + d for _, _, c, d in m) if st.frame else h + top_pt
    fig.set_size_inches(pw * cols / 72, ph * -(-len(panels) // cols) / 72)
    for axes, (left, right, bottom, top) in zip(panels, m):
        size = (w, h) if st.frame else (max(0.05 * pw, pw - left - right), max(0.05 * ph, ph - bottom - top))
        low = ph - top - h if st.frame else bottom
        for a in axes:
            a.set_position([left / pw, low / ph, size[0] / pw, size[1] / ph])
            if st.frame:                                                         # the numbers keep their place when the ticks point outwards
                for which in "xy":
                    a.tick_params(axis=which, pad=NUMBERS - _outward(a, which))
            # a long name stays on the page: first it moves, then its letters get smaller
            for label, full, start, long_side, put in ((a.yaxis.label, ph - top_pt, low, size[1], a.yaxis.label.set_y), (a.xaxis.label, pw, left, size[0], a.xaxis.label.set_x)):
                long = _text_width(label.get_text(), st.label_pt)
                label.set_fontsize(st.label_pt * min(1, 0.98 * full / max(long, 1e-9)))
                half = min(long, 0.98 * full) / 2
                at = min(max(start + long_side / 2, half + 0.01 * full), 0.99 * full - half)
                put((at - start) / long_side)
    return size


def shorten(text, n):
    return text if len(text) <= n else text[: n // 2 - 1] + "…" + text[-(n // 2 - 1):]
