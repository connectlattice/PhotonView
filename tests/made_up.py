# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the PhotonView contributors
"""Made-up spectra with known band gaps, only for the tests and for the pictures of the manual. Nothing here is a measurement."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

HC = 1239.841984


def alpha(e, gap, power, scale, tail=0.04):
    """α of an allowed transition with an exponential tail. power 0.5: direct, 2: indirect. The two parts meet with equal slope"""
    t = power * tail                                            # above gap + t: the band; below: the tail
    band = scale * np.maximum(e - gap, 1e-12) ** power / e
    join = scale * t ** power / (gap + t)
    return np.where(e > gap + t, band, join * np.exp(np.clip((e - gap - t) / tail, -80, 0)))


def spectrum(gap, power=0.5, top=1.6, noise=0.002, offset=0.0, seed=1, nm=None):
    nm = np.arange(200, 801, 1.0) if nm is None else nm
    e = HC / nm
    a = alpha(e, gap, power, 1.0)
    a = a / a.max() * top
    return nm, a + offset + np.random.default_rng(seed).normal(0, noise, len(nm))


def write(folder):
    """Files in the layouts of different programs. Returns the paths"""
    d, out = Path(folder), []

    def save(name, text):
        (d / name).write_text(text, encoding="utf-8")
        out.append(d / name)
    for name, gap, seed in (("Film_A", 3.30, 1), ("Film_B", 3.55, 2), ("Film_C", 3.80, 3)):
        nm, a = spectrum(gap, seed=seed)
        save(f"{name}.txt", "Wavelength (nm)\tAbs\n" + "\n".join(f"{x:.1f}\t{v:.5f}" for x, v in zip(nm[::-1], a[::-1])))
    nm, a = spectrum(3.0, 2, top=1.2, seed=4)
    save("Film_T.csv", "Wavelength (nm),%T\n" + "\n".join(f"{x:.1f},{100 * 10 ** -v:.4f}" for x, v in zip(nm, a)))
    nm, f = spectrum(3.2, 2, top=8, noise=0.004, offset=0.02, seed=5)
    f = np.maximum(f, 1e-4)
    r = 1 + f - np.sqrt(f * f + 2 * f)
    save("Powder_R.csv", "Wavelength (nm),%R\n" + "\n".join(f"{x:.1f},{100 * v:.4f}" for x, v in zip(nm, r)))
    rng = np.random.default_rng(6)
    x = np.arange(340, 701, 0.5)
    for name, a, b in (("Film_A_PL", 3.28, 0.25), ("Film_B_PL", 3.10, 0.6)):
        e = HC / x
        y = 9000 * np.exp(-0.5 * ((e - a) / 0.045) ** 2) + 9000 * b * np.exp(-0.5 * ((e - 2.35) / 0.17) ** 2) + 120
        save(f"{name}.txt", "Wavelength (nm)\tPL intensity (counts)\n" + "\n".join(f"{p:.1f}\t{q:.0f}" for p, q in zip(x, rng.poisson(y))))
    x = np.arange(100, 1200, 1.0)
    for name, move in (("Film_A_Raman", 0.0), ("Film_B_Raman", -4.0)):
        y = 300 + 200 * np.exp(-x / 500)
        for at, h, w in ((144 + move, 5000, 12), (398 + move, 900, 20), (520.5, 7000, 5), (639 + move, 1100, 24)):
            y = y + h / (1 + ((x - at) / (w / 2)) ** 2)
        save(f"{name}.txt", "Raman shift (cm-1)\tIntensity\n" + "\n".join(f"{p:.1f}\t{q:.0f}" for p, q in zip(x, rng.poisson(y))))
    x = np.arange(400, 4001, 2.0)
    for name, k in (("Film_A_FTIR", 1.0), ("Film_B_FTIR", 0.6)):
        a = 0.03 + sum(h * k / (1 + ((x - at) / (w / 2)) ** 2) for at, h, w in ((1080, 0.6, 70), (800, 0.15, 40), (1630, 0.12, 50), (2920, 0.09, 40), (3400, 0.3, 320)))
        save(f"{name}.csv", "Wavenumber (cm-1),%T\n" + "\n".join(f"{p:.1f},{100 * 10 ** -q:.4f}" for p, q in zip(x[::-1], (a + rng.normal(0, 0.0008, len(x)))[::-1])))
    return out


if __name__ == "__main__":
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    write(sys.argv[1])
