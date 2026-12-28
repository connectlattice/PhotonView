# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the PhotonView contributors
"""Absorbance, Kubelka-Munk function, absorption coefficient, Tauc plots and band gaps; peaks of PL, Raman and FTIR spectra. No interface code here."""
from __future__ import annotations

import csv
from dataclasses import dataclass, field

import numpy as np

from uv_read import FAMILY, HC, KINDS, DataError

NAN = float("nan")
POWER = {"direct": 2.0, "indirect": 0.5}             # (αhν)^power is a straight line for allowed transitions
BASES = {"none": "None (read the gap at zero)", "level": "Constant: subtract the lowest value below the edge",
         "line": "Line: read the gap where fit and baseline cross"}


@dataclass
class Smoothing:
    method: str = ""                    # "" = off, "mean", "sg" (Savitzky-Golay), "gauss"
    points: int = 9                     # width of the window (Gauss: FWHM), in points
    fit: bool = False                   # calculate with the smoothed data, not only show them


@dataclass
class Options:
    base: str = "none"                  # a key of BASES
    peak: float = 3.0                   # PL, Raman: smallest peak, in % of the highest one
    smooth: Smoothing = field(default_factory=Smoothing)


@dataclass
class Tauc:
    """One Tauc plot with its straight line y = slope · E + cut"""
    e: np.ndarray                       # eV, rising
    y: np.ndarray                       # (αhν)^power
    lo: float = NAN                     # fit range, eV
    hi: float = NAN
    slope: float = NAN
    cut: float = NAN
    eg: float = NAN
    err: float = NAN
    r2: float = NAN
    points: int = 0
    base: tuple | None = None           # baseline: (slope, cut, from, to)
    manual: bool = False


@dataclass
class Result:
    kind: str
    x: np.ndarray                       # nm, rising
    raw: np.ndarray                     # as measured: A, F(R), or T and R in %
    absorb: np.ndarray                  # A, log(1/T), log(1/R) or F(R)
    smooth_raw: np.ndarray | None
    smooth_absorb: np.ndarray | None
    alpha: np.ndarray | None            # cm⁻¹, only if the thickness is known
    smooth_alpha: np.ndarray | None
    sign: str                           # what stands in the Tauc plot: "A", "α" or "F(R)"
    thickness: float | None             # nm
    direct: Tauc
    indirect: Tauc
    km: np.ndarray | None = None        # Kubelka-Munk function F(R), for reflectance
    smooth_km: np.ndarray | None = None
    level: float = 0.0                  # subtracted from the absorbance for the Tauc plots
    notes: list = field(default_factory=list)


@dataclass
class Peak:
    x: float                            # nm or cm⁻¹
    height: float                       # intensity at the peak
    rise: float                         # height above its surroundings
    fwhm: float                         # width at half of that height, same unit as x
    left: float
    right: float


@dataclass
class Spectrum:
    """Result for photoluminescence, Raman and FTIR"""
    kind: str
    x: np.ndarray                       # nm or cm⁻¹, rising
    raw: np.ndarray
    smooth_raw: np.ndarray | None
    peaks: list
    sub: str = ""                       # FTIR: "A", "T" or "R"; T and R are in %
    notes: list = field(default_factory=list)


def smoothed(y, how):
    """The curve after smoothing. The ends are mirrored, so they do not bend."""
    if not how or not how.method or len(y) < 7:
        return None
    n = min(int(how.points) | 1, (len(y) - 1) | 1)
    n = n if n <= len(y) else n - 2
    h = n // 2
    if how.method == "gauss":
        s = n / 2.3548
        h = min(int(np.ceil(3 * s)), len(y) - 1)
        w = np.exp(-0.5 * (np.arange(-h, h + 1) / s) ** 2)
    elif how.method == "sg":
        t = np.arange(-h, h + 1)
        a = np.vander(t / max(h, 1), min(3, n), increasing=True)
        w = np.linalg.pinv(a)[0]
    else:
        w = np.ones(n)
    p = np.r_[2 * y[0] - y[h:0:-1], y, 2 * y[-1] - y[-2:-h - 2:-1]]
    return np.convolve(p, w[::-1] / w.sum(), "valid")


def local_lines(e, y, half):
    """(value, slope, rms) of a straight line through the points within ±half of every point; at least 5 points"""
    n = len(e)
    a, b = np.searchsorted(e, e - half), np.searchsorted(e, e + half, "right")
    i = np.arange(n)
    a, b = np.clip(np.minimum(a, i - 2), 0, max(0, n - 5)), np.clip(np.maximum(b, i + 3), min(5, n), n)
    x0, y0 = e.mean(), y.mean()
    x, v = e - x0, y - y0

    def run(z):
        c = np.r_[0.0, np.cumsum(z)]
        return c[b] - c[a]
    m = b - a
    sx, sy, sxx, sxy, syy = run(x), run(v), run(x * x), run(x * v), run(v * v)
    dx = np.maximum(sxx - sx ** 2 / m, 1e-30)
    slope = (sxy - sx * sy / m) / dx
    value = sy / m + slope * (x - sx / m) + y0
    rms = np.sqrt(np.maximum(syy - sy ** 2 / m - slope ** 2 * dx, 0) / np.maximum(m - 2, 1))
    return value, slope, rms


def line_fit(x, y):
    """(slope, cut, crossing with zero, its standard error, R²)"""
    n, mx, my = len(x), x.mean(), y.mean()
    sxx = ((x - mx) ** 2).sum()
    if n < 3 or sxx <= 0:
        return NAN, NAN, NAN, NAN, NAN
    m = ((x - mx) * (y - my)).sum() / sxx
    c = my - m * mx
    rest = ((y - m * x - c) ** 2).sum()
    total = ((y - my) ** 2).sum()
    if m == 0 or total <= 0:
        return m, c, NAN, NAN, NAN
    x0 = -c / m
    s = np.sqrt(rest / (n - 2))
    return m, c, x0, s / abs(m) * np.sqrt(1 / n + (x0 - mx) ** 2 / sxx), 1 - rest / total


def noise_of(y):
    """Local scatter of the points, from their second differences: the median over 41 points"""
    if len(y) < 12:
        return np.zeros(len(y))
    d = np.abs(y[2:] - 2 * y[1:-1] + y[:-2]) / np.sqrt(6) / 0.6745
    h = min(20, (len(d) - 1) // 2)
    w = np.lib.stride_tricks.sliding_window_view(np.pad(d, h, mode="reflect"), 2 * h + 1)
    m = np.median(w, axis=1)
    return np.r_[m[0], m, m[-1]]


def edge_region(e, a):
    """What can hold an absorption edge: (mask, edges in eV). a: absorbance against rising energy"""
    value, slope, rms = local_lines(e, a, 0.1)
    low, high = np.percentile(value, 3), value.max()
    height, noise = high - low, noise_of(a)
    none = np.zeros(len(e), bool), []
    if height <= 0 or height < max(0.02 * abs(high), 5 * np.median(noise)):
        return none
    share = (value - low) / height
    top = int(np.argmax(share >= 0.97))                    # behind this the curve is flat: the end of the band edge, or of the detector
    first = np.flatnonzero(share[:top + 1] < 0.05)
    first = int(first[-1]) if len(first) else 0
    if top - first < 5:
        return none
    ok = np.zeros(len(e), bool)
    ok[first:top + 1] = True
    # clear edges: steep places with a flatter part between them
    tops, steep = [], np.where(ok & (slope * 0.2 > 3 * noise), slope, 0)
    for i in np.argsort(-steep):
        if steep[i] < 0.25 * steep.max() or steep[i] <= 0:
            break
        if all(min(slope[min(i, j):max(i, j) + 1]) < 0.4 * steep[i] for j in tops):
            tops.append(int(i))
    return ok, [float(e[i]) for i in tops]


def straight_part(e, y, region):
    """(first, last) index of the steepest straight part. Every window is judged by its slope minus three times the uncertainty
    of the slope, so noise cannot pose as a steep edge. Of the windows that are practically as steep as the best one, the longest is taken."""
    i0, i1 = np.flatnonzero(region)[[0, -1]]
    x, v, s = e[i0:i1 + 1], y[i0:i1 + 1], noise_of(y)[i0:i1 + 1]
    n = len(x)
    if n < 5:
        return None
    x0, v0 = x.mean(), v.mean()
    c = [np.r_[0.0, np.cumsum(z)] for z in (x - x0, v - v0, (x - x0) ** 2, (x - x0) * (v - v0), (v - v0) ** 2, s ** 2)]
    found = []
    sizes = np.unique(np.round(np.geomspace(5, n, 60)).astype(int))
    for m in sizes:
        a = np.arange(0, n - m + 1)
        sx, sy, sxx, sxy, syy, ss = (z[a + m] - z[a] for z in c)
        dx = np.maximum(sxx - sx ** 2 / m, 1e-30)
        k = (sxy - sx * sy / m) / dx
        rest = np.sqrt(np.maximum(syy - sy ** 2 / m - k ** 2 * dx, 0) / (m - 2))
        # a bend shows up as a large rest; the noise of the points protects against windows that look straight by chance
        sure = k - 3 * np.maximum(rest, np.sqrt(ss / m)) / np.sqrt(dx)
        wide = x[a + m - 1] - x[a] >= min(0.06, x[-1] - x[0])
        rise = k * (x[a + m - 1] - x[a])
        found.append(np.column_stack([np.where(wide & (k > 0), sure, -np.inf), a, np.full(len(a), m), x[a + m - 1] - x[a], rest / np.maximum(rise, 1e-300)]))
    t = np.vstack(found)
    best = t[:, 0].max()
    if not np.isfinite(best) or best <= 0:
        return None
    limit = max(0.02, 1.3 * float(t[np.argmax(t[:, 0]), 4]))
    good = t[(t[:, 0] >= 0.9 * best) & (t[:, 4] <= limit)]
    a, m = good[np.argmax(good[:, 3])][1:3].astype(int)
    return i0 + a, i0 + a + m - 1


def tauc(e, a, power, region=None, limits=None, base="none"):
    """Tauc plot with its straight line. a: α, A or F(R) against rising energy; limits: fit range chosen by hand"""
    y = np.maximum(a * e, 0) ** power
    t = Tauc(e, y)
    if limits:
        lo, hi = limits
        m = (e >= lo - 1e-9) & (e <= hi + 1e-9)
        t.manual = True
        if m.sum() < 3:
            return t
        i0, i1 = np.flatnonzero(m)[[0, -1]]
    else:
        if region is None or not region.any():
            return t
        part = straight_part(e, y, region)
        if part is None:
            return t
        i0, i1 = part
        for _ in range(3):                                    # points below the gap do not belong to the straight part
            gap = line_fit(e[i0:i1 + 1], y[i0:i1 + 1])[2]
            first = int(np.searchsorted(e, gap)) if gap == gap else i0
            if first <= i0 or i1 - first < 4:
                break
            i0 = first
    x, v = e[i0:i1 + 1], y[i0:i1 + 1]
    t.lo, t.hi, t.points = float(x[0]), float(x[-1]), len(x)
    t.slope, t.cut, eg, err, t.r2 = line_fit(x, v)
    if not t.slope > 0:
        t.slope = t.cut = t.r2 = NAN
        return t
    if not limits and t.r2 < 0.9:                             # noise, not an edge
        return Tauc(e, y)
    # how much the gap moves when the range is a little shorter on one side
    n = len(x) // 5
    if n and len(x) - n >= 4:
        for part in (slice(n, None), slice(None, -n)):
            m2, _, other, _, _ = line_fit(x[part], v[part])
            if m2 > 0:
                err = max(err, abs(other - eg))
    if base == "line":
        for width in (0.5, 0.3):
            m = (e >= eg - 0.15 - width) & (e <= eg - 0.15)
            if m.sum() >= 4:
                q, c = np.polyfit(e[m], y[m], 1)
                if abs(q) < 0.15 * t.slope:
                    t.base = float(q), float(c), float(e[m][0]), float(e[m][-1])
                    eg = (c - t.cut) / (t.slope - q)
                break
    t.eg, t.err = float(eg), float(err)
    return t


def kubelka_munk(r):
    """F(R) = (1 - R)² / 2R, the ratio of absorption and scattering. r: share from 0 to 1"""
    r = np.clip(r, 1e-9, 1.0)
    return (1 - r) ** 2 / (2 * r)


def find_peaks(x, y, smallest=3.0):
    """Peaks that rise above their surroundings by more than the noise and by this share (%) of the highest one"""
    n = len(y)
    sg = lambda v, m: v if (s := smoothed(v, Smoothing("sg", m))) is None else s            # noqa: E731
    v = sg(y, 5)
    noise = float(np.median(noise_of(y)))
    tops = np.flatnonzero((v[1:-1] > v[:-2]) & (v[1:-1] >= v[2:])) + 1
    found = []
    for i in tops:
        higher = np.flatnonzero(v[:i] > v[i])
        a = int(higher[-1]) if len(higher) else 0
        higher = np.flatnonzero(v[i + 1:] > v[i])
        b = i + 1 + int(higher[0]) if len(higher) else n - 1
        found.append((float(v[i] - max(v[a:i + 1].min(), v[i:b + 1].min())), int(i)))
    if not found:
        return []
    limit = max(6 * noise, smallest / 100 * max(r for r, _ in found))
    out = []
    for rise, i in sorted(found, reverse=True):
        if rise < limit:
            break

        def cross(c, half):
            k, m = i, i
            while k > 0 and c[k] > half:
                k -= 1
            while m < n - 1 and c[m] > half:
                m += 1
            left = x[k] + (half - c[k]) / (c[k + 1] - c[k]) * (x[k + 1] - x[k]) if c[k] < half else x[k]
            right = x[m] - (half - c[m]) / (c[m - 1] - c[m]) * (x[m] - x[m - 1]) if c[m] < half else x[m]
            return float(left), float(right), m - k
        left, right, wide = cross(v, v[i] - rise / 2)
        if wide > 24:                                          # a wide peak: the noise is averaged over a part of its width
            left, right, wide = cross(sg(y, wide // 4), v[i] - rise / 2)
        near = np.flatnonzero((x >= left) & (x <= right) & (v > v[i] - 0.3 * rise))
        near = near[(near >= i - max(2, wide // 3)) & (near <= i + max(2, wide // 3))]
        px, top = float(x[i]), float(v[i])
        if len(near) >= 3:                                     # the top is a parabola: finer than the distance of the points
            c = x[near] - x[i]
            q = np.polyfit(c, y[near], 2)
            if q[0] < 0 and c[0] <= -q[1] / (2 * q[0]) <= c[-1]:
                px = float(x[i] - q[1] / (2 * q[0]))
                top = float(np.polyval(q, px - x[i]))
        if any(p.left <= px <= p.right and right - left < 1.5 * p.fwhm and rise < 6 * noise * 2 for p in out):
            continue                                           # noise on the top of a wide peak
        out.append(Peak(px, top, rise, right - left, left, right))
    return sorted(out[:40], key=lambda p: p.x)


def process(scan, kind=None, thickness=None, opt=None, ranges=None):
    """Everything for one spectrum. thickness in nm; ranges: {"direct": (from, to), "indirect": (from, to)} in eV"""
    kind, opt, ranges = kind or scan.kind, opt or Options(), ranges or {}
    x, y = scan.values(kind)
    notes = list(scan.notes) if kind == scan.kind else []
    ok = np.isfinite(y)
    if kind in FAMILY:
        x, y = x[ok], y[ok]
        if len(x) < 8:
            raise DataError("Too few usable points.")
        soft = smoothed(y, opt.smooth)
        sub, use = scan.ir() if kind == "FTIR" else "", soft if soft is not None and opt.smooth.fit else y
        down = sub in ("T", "R")                              # bands point down
        if down:
            y, soft, use = y * 100, None if soft is None else soft * 100, use * -100
        peaks = find_peaks(x, use, opt.peak)
        for p in peaks if down else ():
            p.height = -p.height
        if not peaks:
            notes.append("No clear peak was found. Lower the smallest peak on the left if you see one.")
        if soft is not None and opt.smooth.fit:
            notes.append("The peaks are read from smoothed data.")
        return Spectrum(kind, x, y, soft, peaks, sub, notes)
    if kind in ("T", "R"):
        bad = ok & (y <= 0)
        if bad.any():
            notes.append(f"{bad.sum()} points with {KINDS[kind].lower()} of zero or less are left out: too little light reached the detector there.")
        ok &= y > 0
        if (y[ok] > 1.05).mean() > 0.1 if ok.any() else False:
            notes.append(f"The {KINDS[kind].lower()} is above 100 % in a part of the spectrum. Check the baseline of the measurement, or the type.")
    x, y = x[ok], y[ok]
    if len(x) < 8:
        raise DataError(f"Too few usable points for {KINDS[kind].lower()}.")
    soft = smoothed(y, opt.smooth)

    def change(v):
        return v if kind in ("A", "F") else -np.log10(np.maximum(v, 1e-9))
    shown = 100.0 if kind in ("T", "R") else 1.0
    a, sa = change(y), None if soft is None else change(soft)
    d = thickness if thickness and kind in ("A", "T") else None
    k = np.log(10) / (d * 1e-7) if d else None                              # cm⁻¹ per unit of absorbance
    use = sa if sa is not None and opt.smooth.fit else a
    km = skm = None
    if kind in ("R", "F"):
        km, skm = (None if v is None else kubelka_munk(v) if kind == "R" else v for v in (y, soft))
        use = skm if skm is not None and opt.smooth.fit else km
    e, w = (HC / x)[::-1], use[::-1]
    region, edges = edge_region(e, w)
    level = 0.0
    if opt.base == "level" and region.any():
        value, slope, _ = local_lines(e, w, 0.1)
        at = int(np.argmax(np.where(region, slope, 0)))
        start = e[int(np.argmax(region))]
        near = (e < e[at]) & (e > start - 1.5)
        level = float(value[near].min()) if near.any() else float(value[:at + 1].min())
        w = w - level
        region, edges = edge_region(e, w)
    q = w * k if k else w
    out = {}
    for name, power in POWER.items():
        out[name] = tauc(e, q, power, region, ranges.get(name), opt.base)
    sign = "α" if k else "F(R)" if kind in ("R", "F") else "A"
    r = Result(kind, x, y * shown, a, None if soft is None else soft * shown, sa, a * k if k else None, sa * k if k and sa is not None else None,
               sign, d, out["direct"], out["indirect"], km, skm, level, notes)
    judge(r, e, w, edges, opt)
    return r


def judge(r, e, w, edges, opt):
    """Notes that help to decide whether a gap can be trusted"""
    notes = r.notes
    if r.kind == "R":
        notes.append("Reflectance: the Tauc plots use the Kubelka–Munk function F(R) = (1−R)²/2R, which is meant for diffuse reflectance of powders and "
                     "rough samples. Choose Kubelka–Munk F(R) above the absorbance plot to see it.")
    if not r.direct.manual and not r.indirect.manual and r.direct.eg != r.direct.eg and r.indirect.eg != r.indirect.eg:
        notes.append("No clear absorption edge was found. If you see one, drag over its straight part in the Tauc plot of the Scan tab.")
        return
    for name in POWER:
        t = getattr(r, name)
        if t.manual and t.eg != t.eg:
            notes.append(f"The {name} fit range from {t.lo:.3g} to {t.hi:.3g} eV gives no rising line." if t.lo == t.lo else
                         f"The {name} fit range holds too few points.")
        elif t.eg == t.eg and t.eg <= 0:
            notes.append(f"The {name} line crosses zero below 0 eV, so it gives no gap. Set the fit range by hand, or subtract the baseline.")
            t.eg = t.err = NAN
        elif t.eg == t.eg and t.r2 < 0.98:
            notes.append(f"The {name} fit is not very straight (R² = {t.r2:.3f}). Check its range.")
    auto = [getattr(r, n) for n in POWER if not getattr(r, n).manual and getattr(r, n).eg == getattr(r, n).eg]
    if any(t.hi >= t.e[-3] for t in auto):
        notes.append(f"The edge goes on to the end of the data at {HC / e[-1]:.0f} nm. The real gap can be larger than the value given here.")
    if auto and len(edges) > 1:
        used = max(auto, key=lambda t: t.eg)
        mid = (used.lo + used.hi) / 2
        rest = [v for v in edges if abs(v - mid) > 0.25]
        if rest:
            notes.append("There is another edge near " + " and ".join(f"{v:.2f} eV" for v in sorted(rest)[:3]) + ". The fit uses the steepest one. "
                         "Substrates such as glass have an edge too: if the other one belongs to your sample, drag over it in the Tauc plot.")
    if len(auto) == 2 and (r.direct.lo - r.indirect.hi > 0.3 or r.indirect.lo - r.direct.hi > 0.3) and len(edges) > 1:
        notes.append("The direct and the indirect fit sit on different edges. Set both ranges on the edge of your sample.")
    if r.kind in ("A", "T") and float(np.percentile(r.absorb, 99)) > 3:
        notes.append("The absorbance goes above 3, where many spectrometers are no longer linear. Check that the fit range is below that.")
    if opt.base == "none" and auto:                              # an offset moves the gap, most of all in the indirect plot
        t = r.indirect
        if t.eg == t.eg:
            under = (t.e < t.eg - 0.05) & (t.e > t.eg - 0.5)
            if under.sum() > 3 and np.median(t.y[under]) > 0.35 * (t.slope * t.hi + t.cut):
                notes.append("The absorption below the edge is high (scattering, reflection or an offset), which makes the gap too small. Try a baseline.")
    if opt.base == "line":
        miss = [n for n in POWER if getattr(r, n).eg == getattr(r, n).eg and getattr(r, n).base is None]
        if miss:
            notes.append(f"No flat baseline was found below the {' and the '.join(miss)} edge, so that gap is read at zero.")
    if opt.smooth.method and opt.smooth.fit:
        notes.append("The gaps are calculated from smoothed data.")


# --------------------------------------------------------------------------
# Results table
# --------------------------------------------------------------------------
PEAK_COLUMNS = {"PL": (("x", "Peak", "nm"), ("ev", "Energy", "eV"), ("height", "Intensity", ""), ("fwhm", "FWHM", "nm"), ("mev", "FWHM", "meV")),
                "RAMAN": (("x", "Raman shift", "cm⁻¹"), ("height", "Intensity", ""), ("fwhm", "FWHM", "cm⁻¹")),
                "FTIR": (("x", "Wavenumber", "cm⁻¹"), ("height", "Value", ""), ("fwhm", "FWHM", "cm⁻¹"))}


def peak_rows(r):
    """Values in the order of PEAK_COLUMNS, one row per peak"""
    if r.kind != "PL":
        return [[p.x, p.height, p.fwhm] for p in r.peaks]
    return [[p.x, HC / p.x, p.height, p.fwhm, 1000 * (HC / p.left - HC / p.right)] for p in r.peaks]


def save_peaks(kind, items, path):
    """items: [(name, scan, result), ...] of PL, Raman or FTIR spectra"""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Measurement"] + [a + (f" ({u})" if u else "") for _, a, u in PEAK_COLUMNS[kind]] + ["File", "Notes"])
        for name, s, r in items:
            for row in peak_rows(r) or [[""] * len(PEAK_COLUMNS[kind])]:
                w.writerow([name] + [v if v == "" else f"{v:.7g}" for v in row] + [s.path.name, " ".join(r.notes)])


COLUMNS = (("kind", "Type", ""), ("sign", "Tauc\nquantity", ""), ("d_eg", "Direct gap", "eV"), ("d_err", "±", "eV"), ("d_range", "Direct fit range", "eV"), ("d_r2", "R²\ndirect", ""),
           ("i_eg", "Indirect gap", "eV"), ("i_err", "±", "eV"), ("i_range", "Indirect fit range", "eV"), ("i_r2", "R²\nindirect", ""))


def table_row(r):
    out = [KINDS[r.kind].split()[0], r.sign]
    for t in (r.direct, r.indirect):
        out += [t.eg, t.err, f"{t.lo:.2f}–{t.hi:.2f}" + (" (set)" if t.manual else "") if t.lo == t.lo else "", t.r2]
    return out


def save_table(items, base, path):
    """items: [(name, scan, result), ...]"""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Measurement", "Type", "Tauc quantity", "Thickness (nm)", "Direct gap (eV)", "Direct ± (eV)", "Direct fit from (eV)", "Direct fit to (eV)", "Direct R²",
                    "Indirect gap (eV)", "Indirect ± (eV)", "Indirect fit from (eV)", "Indirect fit to (eV)", "Indirect R²", "Fit range chosen by", "Baseline",
                    "Subtracted level", "File", "Notes"])

        def n(v):
            return "" if v is None or v != v else f"{v:.6g}"
        for name, s, r in items:
            w.writerow([name, KINDS[r.kind], r.sign, n(r.thickness)] + [n(getattr(t, k)) for t in (r.direct, r.indirect) for k in ("eg", "err", "lo", "hi", "r2")]
                       + ["hand" if r.direct.manual and r.indirect.manual else "hand (direct)" if r.direct.manual else "hand (indirect)" if r.indirect.manual else "program",
                          BASES[base].split(":")[0].split(" (")[0], n(r.level), s.path.name, " ".join(r.notes)])
