# SPDX-License-Identifier: GPL-3.0-only
"""Run with: python -m unittest discover -s tests"""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import made_up as us      # noqa: E402
from uv_core import Options, Smoothing, process, smoothed      # noqa: E402
from uv_read import HC, DataError, Scan, load_file, quantity_of, unit_of      # noqa: E402

X, Y = us.spectrum(3.3, noise=0)


def table(x, y, sep="\t", digits=5):
    return "\n".join(f"{a:.2f}{sep}{b:.{digits}f}" for a, b in zip(x, y))


def scan(x, y, kind="A"):
    return Scan(Path("a.txt"), "a", x, y, kind=kind, raw=y)


class Reading(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    def read(self, name, data):
        p = self.dir / name
        p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return load_file(p)

    def check(self, s, y=Y, kind="A", tol=2e-4):
        np.testing.assert_allclose(s.x, X, atol=0.02)
        np.testing.assert_allclose(s.y, y, atol=tol)
        self.assertEqual((s.kind, s.said), (kind, True))

    def test_words(self):
        for text, want in (("Abs", "A"), ("Absorbance", "A"), ("%T", "T"), ("% T", "T"), ("Transmittance (%)", "T"), ("T%", "T"), ("%R", "R"), ("R (%)", "R"), ("Reflectance", "R"),
                           ("F(R)", "F"), ("Kubelka-Munk", "F"), ("A", "A"), ("Sample T3", ""), ("Intensity", "I"), ("PL intensity", "PL"), ("Fluorescence", "PL"), ("Raman intensity", "RAMAN"), ("Sample PLD 3", ""), ("Diffuse reflectance", "R"), ("Wavelength (nm)", ""), ("Tensile", "")):
            self.assertEqual(quantity_of(text), want, text)
        for text, want in (("Wavelength (nm)", "nm"), ("nm", "nm"), ("Energy (eV)", "eV"), ("Wavenumber (cm-1)", "1/cm"), ("cm^-1", "1/cm"), ("Wavelength (µm)", "um"), ("Raman shift (cm-1)", "1/cm"), ("Abs", "")):
            self.assertEqual(unit_of(text), want, text)

    def test_plain_tables(self):
        for sep in ("\t", ",", ";", "  "):
            self.check(self.read("a.txt", f"Wavelength (nm){sep}Abs\n" + table(X, Y, sep))[0])
        self.check(self.read("a.txt", "Wavelength (nm) Abs\n" + table(X[::-1], Y[::-1], " "))[0])

    def test_decimal_comma(self):
        text = ("Wellenlänge nm\tAbs\n" + table(X, Y)).replace(".", ",")
        self.check(self.read("a.txt", text)[0])
        self.check(self.read("b.txt", text.encode("utf-16"))[0])

    def test_perkin_elmer(self):
        head = "PE UV       SUBTECH     SPECTRUM    ASCII       PEDS        4.00\n0\nfilm.asc\n26/11/03\n#HDR\n-1\n600.0\n#GR\nnm\n{}\n1.0\n0.0\n800.000000\n-1.000000\n601\n4\n1.8\n-0.1\n#DATA\n"
        self.check(self.read("f.Sample.asc", head.format("A") + table(X[::-1], Y[::-1]) + "\n")[0])
        t = self.read("g.asc", head.format("%T") + table(X[::-1], 100 * 10 ** -Y[::-1]) + "\n")[0]
        self.check(t, 10 ** -Y, "T")
        self.assertTrue(t.percent)

    def test_shimadzu(self):
        self.check(self.read("a.txt", '"film - RawData"\n"Wavelength nm.","Abs."\n' + table(X[::-1], Y[::-1], ","))[0])
        self.check(self.read("b.txt", '"film - RawData"\n"Wavelength nm.","T%"\n' + table(X[::-1], 100 * 10 ** -Y[::-1], ","))[0], 10 ** -Y, "T")

    def test_cary_pairs(self):
        rows = "\n".join(f"{x:.2f},{a:.5f},{x:.2f},{a / 2:.5f}," for x, a in zip(X[::-1], Y[::-1]))
        text = "Film 1,,Film 2,,\nWavelength (nm),Abs,Wavelength (nm),Abs,\n" + rows + "\n\nFilm 1\nCollection Time: 11/3/2026 10:20:31 AM\n\nScan Software Version: 5.0\nStart (nm) 800.0\nStop (nm) 200.0\n"
        a, b = self.read("cary.csv", text)
        self.check(a)
        self.check(b, Y / 2)
        self.assertEqual([a.label, b.label], ["cary: Film 1", "cary: Film 2"])

    def test_cary_different_lengths(self):
        lines = [f"{x:.2f},{a:.5f}," + (f"{x:.2f},{a / 2:.5f}," if i < 300 else ",,") for i, (x, a) in enumerate(zip(X[::-1], Y[::-1]))]
        a, b = self.read("cary.csv", "F1,,F2,,\nWavelength (nm),%R,Wavelength (nm),%R,\n" + "\n".join(lines) + "\n")
        self.assertEqual((len(a.x), len(b.x), a.kind), (601, 300, "R"))

    def test_jasco(self):
        text = f"TITLE\tfilm\nDATA TYPE\tUV/VIS SPECTRUM\nXUNITS\tNANOMETERS\nYUNITS\tABSORBANCE\nFIRSTX\t800\nLASTX\t200\nNPOINTS\t601\nXYDATA\n{table(X[::-1], Y[::-1])}\n\n##### Extended Information\n[Comments]\nSample name\tfilm\n"
        self.check(self.read("a.txt", text)[0])

    def test_ocean(self):
        text = "Data from film.txt Node\n\nXAxis mode: Wavelengths\nY Axis: Absorbance\nNumber of Pixels in Spectrum: 601\n>>>>>Begin Spectral Data<<<<<\n" + table(X, Y)
        self.check(self.read("a.txt", text)[0])

    def test_many_samples(self):
        rows = "\n".join(f"{x:.1f}\t{a:.5f}\t{a * 2:.5f}\t{a * 3:.5f}" for x, a in zip(X, Y))
        got = self.read("series.txt", "Wavelength (nm)\tS1\tS2\tS3\n" + rows)
        self.assertEqual([s.label for s in got], ["series: S1", "series: S2", "series: S3"])
        np.testing.assert_allclose(got[2].y, 3 * Y, atol=1e-3)

    def test_t_and_r_in_one_file(self):
        rows = "\n".join(f"{x:.1f},{80 * 10 ** -a:.4f},{10 + a:.4f}" for x, a in zip(X, Y))
        got = self.read("a.csv", "Wavelength (nm),%T,%R\n" + rows)
        self.assertEqual([(s.kind, s.percent) for s in got], [("T", True), ("R", True)])

    def test_other_units(self):
        e = np.sort(HC / X)
        got = self.read("a.txt", "Energy (eV)\tAbs\n" + "\n".join(f"{v:.6f}\t{a:.6f}" for v, a in zip(e, Y[::-1])))[0]
        np.testing.assert_allclose(got.x, X, atol=0.02)
        got = self.read("b.txt", "Wavenumber (cm-1)\tAbs\n" + "\n".join(f"{1e7 / v:.3f}\t{a:.6f}" for v, a in zip(X, Y)))[0]
        np.testing.assert_allclose(got.x, X, atol=0.02)

    def test_guess(self):
        for y, want in ((Y, "A"), (10 ** -Y, "T"), (90 * 10 ** -Y, "T")):
            s = self.read("a.txt", table(X, y))[0]
            self.assertEqual((s.kind, s.said), (want, False))
            self.assertTrue(any("does not say" in n for n in s.notes))
        self.assertEqual(self.read("film_DRS.txt", table(X, 90 * 10 ** -Y))[0].kind, "R")

    def test_excel(self):
        from openpyxl import Workbook
        wb = Workbook()
        for row in (["Wavelength (nm)", "Abs"], *zip(X.tolist(), Y.tolist())):
            wb.active.append(list(row))
        wb.save(self.dir / "a.xlsx")
        self.check(load_file(self.dir / "a.xlsx")[0])

    def test_pl(self):
        y = np.round(50 + 4000 * np.exp(-0.5 * ((X - 520) / 14) ** 2))
        for name, head, said in (("a.txt", "Wavelength (nm)\tPL intensity (a.u.)\n", True), ("film_PL.txt", "", True), ("a.txt", "Emission scan\nnm\tCPS\n", True), ("a.txt", "", False)):
            s = self.read(name, head + table(X[150:], y[150:]))[0]
            self.assertEqual((s.kind, s.said), ("PL", said), (name, head))
            p, = process(s).peaks
            self.assertAlmostEqual(p.x, 520, 1)
            self.assertAlmostEqual(p.fwhm, 14 * 2.3548, 0)

    def test_raman(self):
        x = np.arange(100, 1000, 1.0)
        y = np.round(200 + 6000 / (1 + ((x - 520.4) / 3) ** 2) + 900 / (1 + ((x - 303) / 9) ** 2))
        horiba = "#Acq. time (s)=\t10\n#Laser=\t532nm\n#AxisType[0]=\tIntens\n#AxisUnit[0]=\tCnt/sec\n#AxisType[1]=\tSpectr\n#AxisUnit[1]=\t1/cm\n"
        for name, head, said in (("a.txt", "Raman shift (cm-1)\tIntensity\n", True), ("h.txt", horiba, True), ("r.txt", "#Wave\t\t#Intensity\n", False), ("si_raman.txt", "", True), ("a.txt", "", False)):
            s = self.read(name, head + table(x, y))[0]
            self.assertEqual((s.kind, s.said), ("RAMAN", said), (name, head))
            np.testing.assert_allclose(s.x, x)
            a, b = process(s).peaks
            self.assertLess(abs(b.x - 520.4) + abs(a.x - 303), 0.3)
            self.assertLess(abs(b.fwhm - 6) + abs(a.fwhm - 18), 1.0)
        s = self.read("a.txt", table(np.arange(65, 4016, 2.0), 1 + 0.0 * np.arange(65, 4016, 2.0)))[0]
        self.assertEqual(s.kind, "RAMAN")
        s = self.read("a.txt", "Raman shift (cm-1)\tIntensity\n" + table(x - 500, y))[0]            # anti-Stokes side
        self.assertEqual(s.x[0], -400)

    def test_bw_tek(self):
        rows = "\n".join(f"{i};{532 + i / 9:.2f};{18000 - i};{100 + i};90.0;65535;{190 + i % 3};{100 + i % 3 + (4000 if i == 420 else 0)};" for i in range(900))
        s, = self.read("a.txt", "File Version;BWRam4.11\nlaser_wavelength;532\nPixel;Wavelength;Wavenumber;Raman Shift;Dark;Reference;Raw data #1;Dark Subtracted #1;\n" + rows)
        self.assertEqual((s.kind, s.said, len(s.x), s.x[int(np.argmax(s.y))]), ("RAMAN", True, 900, 520))

    def test_ftir(self):
        x = np.arange(400, 4001, 2.0)
        a = 0.02 + 0.5 / (1 + ((x - 1080) / 30) ** 2) + 0.3 / (1 + ((x - 2920) / 20) ** 2)
        pe = "PE IR\n#HDR\n#GR\ncm-1\n%T\n#DATA\n"
        jasco = "XUNITS\t1/CM\nYUNITS\t%T\nXYDATA\n"
        for name, head, y, sub, said in (("a.csv", "cm-1\t%T\n", 100 * 10 ** -a, "T", True), ("a.csv", "Wavenumber (cm-1)\tAbsorbance\n", a, "A", True), ("a.asc", pe, 100 * 10 ** -a, "T", True),
                                         ("j.txt", jasco, 100 * 10 ** -a, "T", True), ("film_FTIR.dpt", "", a, "A", True), ("a.dpt", "", a, "A", False), ("a.csv", "", 100 * 10 ** -a, "T", False),
                                         ("a.csv", "", 10 ** -a, "T", False)):
            s = self.read(name, head + table(x[::-1], y[::-1]))[0]
            self.assertEqual((s.kind, s.ir(), s.said), ("FTIR", sub, said), (name, head))
            r = process(s)
            self.assertEqual([round(p.x) for p in r.peaks], [1080, 2920], (name, head))
            self.assertEqual(r.raw.max() > 50, sub == "T")
        s = self.read("um.csv", "Wavelength (um)\t%T\n" + "\n".join(f"{1e4 / p:.6f}\t{100 * 10 ** -q:.4f}" for p, q in zip(x, a)))[0]
        self.assertEqual((s.kind, round(s.x[0])), ("FTIR", 400))
        s = self.read("nir.csv", "Wavelength (nm)\t%T\n" + table(np.arange(300, 2501, 2.0), np.linspace(10, 80, 1101)))[0]
        self.assertEqual(s.kind, "T")

    def test_change_of_type(self):
        s = self.read("a.txt", table(X, Y))[0]
        np.testing.assert_allclose(s.data("RAMAN")[0], X, atol=0.01)
        s = self.read("b.txt", "Wavelength (nm)\tAbs\n" + table(X, Y))[0]
        with self.assertRaises(DataError):
            s.data("RAMAN")

    def test_wrong_files(self):
        for name, data in (("a.txt", "hello\nworld\n"), ("a.dsw", "x"), ("a.txt", bytes(range(256)) * 20), ("a.txt", "")):
            with self.assertRaises(DataError):
                self.read(name, data)


class Gaps(unittest.TestCase):
    def test_ideal_edges(self):
        for power, name in ((0.5, "direct"), (2, "indirect")):
            for gap in np.arange(1.6, 5.5, 0.3):
                for seed in range(3):
                    x, y = us.spectrum(gap, power, top=1.8, noise=0.003, seed=seed)
                    t = getattr(process(scan(x, y)), name)
                    self.assertLess(abs(t.eg - gap), 0.025, f"{name} {gap}")

    def test_thickness_keeps_the_gap(self):
        x, y = us.spectrum(3.3)
        a, b = process(scan(x, y)), process(scan(x, y), thickness=150)
        self.assertAlmostEqual(a.direct.eg, b.direct.eg, 6)
        self.assertAlmostEqual(a.indirect.eg, b.indirect.eg, 6)
        self.assertEqual((a.sign, b.sign, a.alpha), ("A", "α", None))
        np.testing.assert_allclose(b.alpha, np.log(10) * y / 150e-7)

    def test_transmittance_and_reflectance(self):
        x, y = us.spectrum(3.0, 2, noise=0)
        self.assertAlmostEqual(process(scan(x, 100 * 10 ** -y, "T")).indirect.eg, process(scan(x, y)).indirect.eg, 6)
        f = 6 * y + 1e-6
        r = 1 + f - np.sqrt(f * f + 2 * f)
        got = process(scan(x, r, "R"), thickness=100)
        self.assertEqual((got.sign, got.alpha), ("F(R)", None))
        self.assertAlmostEqual(got.indirect.eg, 3.0, 1)

    def test_kubelka_munk(self):
        x = np.arange(300, 801, 1.0)
        r = np.linspace(0.05, 0.95, len(x))
        for share in (r, 100 * r):
            np.testing.assert_allclose(process(scan(x, share, "R")).km, (1 - r) ** 2 / (2 * r))
        self.assertIsNone(process(scan(x, r, "T")).km)

    def test_no_false_peaks(self):
        rng = np.random.default_rng(3)
        x = np.arange(400, 800, 0.5)
        for seed in range(20):
            y = rng.poisson(100 + 900 * np.exp(-0.5 * ((x - 600) / 40) ** 2))
            got = process(scan(x, y.astype(float), "PL")).peaks
            self.assertEqual(len(got), 1, [round(p.x) for p in got])
            self.assertLess(abs(got[0].x - 600), 3)
            self.assertLess(abs(got[0].fwhm - 94.2), 8)
            self.assertEqual(process(scan(x, rng.poisson(100, len(x)).astype(float), "PL")).peaks, [])

    def test_saturated_edge_with_background(self):
        """Edges that end in a plateau, on a background: the constant baseline brings the gaps together"""
        x = np.arange(200, 801, 1.0)
        e = HC / x
        got = {b: [] for b in ("none", "level")}
        for back, seed in ((0.0, 1), (0.3, 2), (0.6, 3)):
            y = back + 1.6 / (1 + np.exp(-(e - 5.6) / 0.09)) + np.random.default_rng(seed).normal(0, 0.003, len(x))
            for b in got:
                got[b].append(process(scan(x, y), opt=Options(b)).direct.eg)
        # steepest point of y² for y = 1/(1+exp(-(E-5.6)/w)): 2/3 of the height; its tangent meets zero at 5.6 + w ln 2 - 1.5 w
        self.assertTrue(all(abs(v - (5.6 + 0.09 * (np.log(2) - 1.5))) < 0.02 for v in got["level"]), got)
        self.assertLess(np.ptp(got["level"]), 0.03)
        self.assertGreater(np.ptp(got["none"]), np.ptp(got["level"]))

    def test_no_edge(self):
        x = np.arange(300, 801, 1.0)
        r = process(scan(x, 0.1 + np.random.default_rng(1).normal(0, 0.01, len(x))))
        self.assertTrue(np.isnan(r.direct.eg) and np.isnan(r.indirect.eg))
        self.assertTrue(any("No clear" in n for n in r.notes))

    def test_two_edges(self):
        x = np.arange(200, 801, 1.0)
        e = HC / x
        y = 0.6 / (1 + np.exp(-(e - 3.35) / 0.05)) + 2.5 / (1 + np.exp(-(e - 4.6) / 0.06))
        r = process(scan(x, y))
        self.assertTrue(any("another edge near 3.3" in n for n in r.notes), r.notes)
        r = process(scan(x, y), ranges={"direct": (3.25, 3.45)})
        self.assertTrue(r.direct.manual and 3.1 < r.direct.eg < 3.3)

    def test_edge_beyond_the_data(self):
        x, y = us.spectrum(3.3, nm=np.arange(370, 800, 1.0))
        self.assertTrue(any("end of the data" in n for n in process(scan(x, y)).notes))

    def test_bad_ranges(self):
        x, y = us.spectrum(3.3)
        for lo, hi in ((10, 11), (1.6, 2.0), (3.5, 3.501)):
            r = process(scan(x, y), ranges={"direct": (lo, hi), "indirect": (lo, hi)})
            self.assertTrue(np.isnan(r.direct.eg) or r.notes)

    def test_smoothing(self):
        t = np.linspace(0, 1, 101)
        for m in ("mean", "sg", "gauss"):
            np.testing.assert_allclose(smoothed(2 * t + 1, Smoothing(m, 9)), 2 * t + 1, atol=1e-9)
        np.testing.assert_allclose(smoothed(t ** 2, Smoothing("sg", 9))[5:-5], (t ** 2)[5:-5], atol=1e-9)
        x, y = us.spectrum(3.3, noise=0.02)
        self.assertAlmostEqual(process(scan(x, y), opt=Options(smooth=Smoothing("sg", 9))).direct.eg, process(scan(x, y)).direct.eg, 9)


class Origin(unittest.TestCase):
    """The stand-in in pretend_origin.py plays the part of Origin"""
    def send(self, *figures, limits=None):
        import pretend_origin
        op = pretend_origin.load()
        if op is None:
            self.skipTest("originpro is not installed")
        op.po.Attach()
        import uv_origin
        import uv_send
        pages = [uv_origin.describe(f, "Films", "Plot", ["Film", "Film, indirect"], limits) for f in figures]
        out = uv_send.send({"name": "PhotonView: Films", "pages": pages, "sheets": self.sheets}, op)
        self.assertEqual((out["ok"], out["failed"]), (True, []), out["error"] + out["log"])
        return pretend_origin.APP

    def setUp(self):
        import uv_export as fx
        import uv_origin
        import uv_plots as pp
        self.pp = pp
        with tempfile.TemporaryDirectory() as d:
            self.items = [(p.stem, process(load_file(p)[0], thickness=100)) for p in us.write(d)]
        self.views = {"abs": pp.View(), "tauc": pp.View(), "PL": pp.View(), "RAMAN": pp.View(norm=True, offset=1), "FTIR": pp.View(y="raw")}
        self.sheets = uv_origin.sheets(fx.origin_tables(self.items))

    def test_both_gaps_with_two_y_axes(self):
        app = self.send(self.pp.part_figure(*self.items[0], self.pp.Style(), self.views, "both"))
        left, right = app.Pages[-1].Layers
        self.assertTrue(right.right and not left.right)
        r = self.items[0][1]
        self.assertEqual(len(left.DataPlots[0].x), len(r.direct.e))
        self.assertAlmostEqual(app.Pages[-1].props["width"] / 600 * 25.4, 80, 3)
        self.assertEqual([left.props["x.showAxes"], left.props["y.showAxes"], right.props["y.showAxes"], right.props["x.showAxes"]], [3, 1, 2, 0])
        self.assertEqual([left.props[k] for k in ("x.from", "x.to")], [right.props[k] for k in ("x.from", "x.to")])

    def test_ftir_runs_from_high_to_low(self):
        app = self.send(self.pp.compare_figure(self.items[9:11], self.pp.Style(), self.views, "FTIR", [("#112233", "-"), ("#445566", "--")]))
        layer = app.Pages[-1].Layers[0]
        self.assertEqual([layer.props[k] for k in ("x.from", "x.to", "x.reverse")], [400, 4000, 1])
        self.assertGreater(layer.props["x.inc"], 0)
        self.assertEqual({int(p.props["color"]) for p in layer.DataPlots}, {0x1112233, 0x1445566})
        self.assertEqual(sum("Film" in line for line in next(t.Text for t in layer.GraphObjects if t.name == "Legend").split("\n")), 2)

    def test_zoom_arrives(self):
        app = self.send(self.pp.part_figure(*self.items[7], self.pp.Style(), self.views, "spec"), limits=[((450, 600), (0, 9000))])
        layer = app.Pages[-1].Layers[0]
        self.assertEqual([layer.props.get(k) for k in ("x.from", "x.to", "y.from", "y.to")], [450, 600, 0, 9000])
        self.assertIn("520.5", [t.Text for t in layer.GraphObjects])
        self.assertNotIn("639.1", [t.Text for t in layer.GraphObjects])

    def test_the_format_is_always_the_same(self):
        """Frame of the axes 80 x 60 mm on a page of 4.092 x 3.252 inch (wider for long numbers), Fixed Factor 1, names 18 pt, numbers 12 pt"""
        pp, st = self.pp, self.pp.Style(frame=True)
        figs = [pp.part_figure(*self.items[0], st, self.views, part) for part in ("abs", "direct", "indirect", "both")]
        figs += [pp.compare_figure(self.items[k:k + 2], st, self.views, part) for k, part in ((0, "indirect"), (5, "PL"), (7, "RAMAN"), (9, "FTIR"))]
        for k, fig in enumerate(figs):
            app = self.send(fig)
            page, layers = app.Pages[-1], app.Pages[-1].Layers
            wide = page.props["width"] / 600
            self.assertAlmostEqual(page.props["height"] / 600, 3.252, delta=0.001)
            if k in (0, 1):
                self.assertAlmostEqual(wide, 4.092, delta=0.001)
            for layer in layers:
                self.assertEqual([round(layer.props[p], 3) for p in ("unit", "top", "width", "height", "fixed", "factor")], [4, 3.725, 80, 60, 1, 1])      # unit 4: mm
                self.assertEqual(layer.props["y2.label.pt" if layer.right else "y.label.pt"], 12)
                self.assertAlmostEqual(layer.props["tickL"], 4.2)                # points
                for t in layer.GraphObjects:
                    if t.name in ("XB", "YL", "YR") and t.Text:
                        self.assertEqual(t.props["fsize"], 18)
                    if t.name in ("YL", "YR"):                                  # the name beside the numbers stands on the page
                        lo, hi = layer.props["x.from"], layer.props["x.to"]
                        lo, hi = (hi, lo) if layer.props.get("x.reverse") else (lo, hi)
                        at = layer.props["left"] + (t.props["x"] - lo) / (hi - lo) * 80
                        self.assertTrue(3 < at < wide * 25.4 - 3, (k, t.name, at, wide))

    def test_symbols(self):
        pp = self.pp

        def curve(**mark):
            app = self.send(pp.part_figure(*self.items[0], pp.Style(frame=True, marks={"tauc": pp.Mark(**mark)}), self.views, "direct"))
            plots = app.Pages[-1].Layers[0].DataPlots
            self.assertEqual([p.kind for p in plots[1:]], [200, 201])            # the fit stays a line, the gap stays a point
            return plots[0]
        p = curve(plot="scatter", symbol="*", fill="left", size=8, edge=1, every=4)
        self.assertEqual((p.kind, p.props["symbol.kind"], p.props["kf"], p.props["symbol.size"], p.props["kh"], p.props["skip"]), (201, 18, 11, 8, 25, 4))
        p = curve(plot="both", symbol="s", fill="open", every=1)
        self.assertEqual((p.kind, p.props["symbol.kind"], p.props["kf"], p.props["skip"]), (202, 1, 1, 1))          # skip 1: no gap at the symbols
        self.assertGreater(curve(plot="both").props["skip"], 2)                  # evenly spaced: about as many as in PhotonView
        self.assertEqual(curve(plot="line").kind, 200)

    def test_settings_of_one_file(self):
        pp = self.pp
        looks = [("#112233", "-", {"PL": {"plot": "scatter", "symbol": "^"}}), ("#445566", "-", {"tauc": {"plot": "both"}})]
        app = self.send(pp.compare_figure(self.items[5:7], pp.Style(frame=True), self.views, "PL", looks))
        self.assertEqual(sorted(p.kind for p in app.Pages[-1].Layers[0].DataPlots), [200, 201])

    def test_symbols_on_a_log_axis_with_gaps(self):
        pp = self.pp
        views = {**self.views, "abs": pp.View(scale="log")}
        fig = pp.part_figure(*self.items[0], pp.Style(marks={"abs": pp.Mark("both")}), views, "abs")
        fig.savefig(io.BytesIO(), format="png", dpi=50)

    def test_origin_is_opened_like_a_double_click(self):
        """Started for another program, Origin before 2024b draws a line over every text"""
        import subprocess
        from unittest import mock
        import uv_send
        exe, windows = Path("Origin64.exe"), iter([0, 0, 7, 7, 7])
        for version, count, starts in (((10, 1, 5, 132), 0, False), ((10, 1, 0, 178), 1, False), ((10, 1, 0, 178), 0, True)):
            notes = []
            with mock.patch.multiple(uv_send, program=lambda: exe, file_version=lambda p: version, running=lambda p: count, main_window=lambda p: next(windows)), \
                    mock.patch.object(subprocess, "Popen") as popen, mock.patch("time.sleep"):
                uv_send.start(notes.append)
            self.assertEqual(popen.called, starts, version)
        popen.assert_called_once_with(["explorer.exe", "Origin64.exe"])
        self.assertEqual(notes, ["starting Origin 10.1.0.178", "Origin is ready"])

    def test_all_data_sheets(self):
        self.assertEqual([s["name"][9:] for s in self.sheets], ["Absorbance", "Tauc_direct", "Tauc_indirect", "PL", "Raman", "FTIR"])
        for s in self.sheets:
            self.assertEqual(s["columns"][0][4], "X")
            self.assertIn("Y", [c[4] for c in s["columns"]])


class Window(unittest.TestCase):
    def test_graph_properties(self):
        import app as A
        from PySide6.QtCore import QSettings
        qt = A.QApplication.instance() or A.QApplication([])
        with tempfile.TemporaryDirectory() as d:
            store = QSettings(str(Path(d) / "s.ini"), QSettings.IniFormat)
            w = A.Main(store)
            w.show()
            w.add_files(us.write(Path(d)), remember=False)

            def tab(key, row):
                w.files.selectRow(row)
                w.tabs.setCurrentIndex([k for k, _ in A.TABS].index(key))
                qt.processEvents()
            g = w.graph
            tab("tauc", 0)
            w.open_graph()
            g.put(plot="both", symbol="s")
            self.assertEqual(w.marks["tauc"].symbol, "s")
            g.curve.setCurrentIndex(2)                                          # one file alone
            g.put(plot="line")
            kinds = [m.get_marker() not in ("None", "", None) for m in w.visible_plot().fig.axes[0].get_lines() if m.get_gid() == "data"]
            self.assertEqual(kinds, [True, False, True, True, True])
            self.assertEqual(A.read_marks(store.value("marks")), w.marks)      # kept for the next start
            for key, row in (("scan", 0), ("abs", 0), ("PL", 5), ("RAMAN", 7), ("FTIR", 9), ("all", 0)):
                tab(key, row)
                self.assertTrue(w.visible_plot().bar.graph.isEnabled())
                for page in range(3):
                    g.pages.setCurrentIndex(page)
            tab("scan", 0)
            g.present(2)
            self.assertEqual(g.axes.which.count(), 3)
            g.axes.which.setCurrentIndex(1)
            g.axes.rows["direct_x"][0].setText("3")
            g.axes.apply()
            self.assertEqual(w.axis["direct_x"].lo, 3)
            self.assertIn("(set)", g.pages.tabText(2))
            g.axes.reset()
            self.assertEqual(w.axis, {})
            tab("tauc", 0)
            g.curve.setCurrentIndex(0)
            g.reset()
            self.assertEqual((w.marks, w.entries[1].mark), ({}, {}))
            w.close()

    def test_broken_settings_are_left_out(self):
        import app as A
        self.assertEqual(A.read_marks('{"tauc": {"symbol": "?"}, "PL": {"size": 7}, "x": {}}'), {"PL": A.pp.Mark(size=7)})
        self.assertEqual(A.read_marks("nonsense"), {})


if __name__ == "__main__":
    unittest.main()
