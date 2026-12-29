# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Shahbaz Afzal and the PhotonView contributors
"""PhotonView (UV-Vis-NIR spectra, band gaps, photoluminescence, Raman, FTIR): desktop interface. Start with:  python app.py"""
from __future__ import annotations

import sys

if __name__ == "__main__" and len(sys.argv) == 3 and sys.argv[1] == "--origin":       # the helper that talks to Origin, see uv_send.py
    import uv_send
    sys.exit(uv_send.main(sys.argv[2]))

import html
import json
import math
import re
import shutil
import tempfile
import time
from dataclasses import asdict, replace
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QProcess, QSettings, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QActionGroup, QColor, QDesktopServices, QFont, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPalette,
                           QPen, QPixmap)
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxyFactory, QNetworkReply, QNetworkRequest, QSslSocket
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit,
    QListWidget, QMainWindow, QMenu, QMenuBar, QMessageBox, QProgressDialog, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QSplitter,
    QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QSplashScreen, QToolButton, QVBoxLayout, QWidget)

APP = "PhotonView"
VERSION = "1.1"
HERE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))    # also right inside the .exe
STRIP = "#1B7F45"                      # green of the title strip
LOGO = HERE / "assets" / "photonview_logo.png"


def start_screen():
    """Logo and version, shown while the rest of the program loads"""
    k = 2
    pic = QPixmap(440 * k, 250 * k)
    pic.fill(QColor("#FFFFFF"))
    q = QPainter(pic)
    q.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
    q.fillRect(0, 0, 440 * k, 6 * k, QColor(STRIP))
    q.drawPixmap(34 * k, 62 * k, 120 * k, 120 * k, QPixmap(str(LOGO)))

    def text(y, size, words, color, bold=False):
        f = QFont()
        f.setPixelSize(size * k)
        f.setBold(bold)
        q.setFont(f)
        q.setPen(QColor(color))
        q.drawText(178 * k, y * k, words)
    text(106, 40, APP, "#1E2329", True)
    text(134, 16, f"Version {VERSION}", "#5B6470")
    text(162, 13, "UV-Vis, DRS, PL, Raman and FTIR", "#5B6470")
    text(224, 11, "Starting…", "#7A828D")
    q.setPen(QColor("#B9C0C9"))
    q.drawRect(0, 0, 440 * k - 1, 250 * k - 1)
    q.end()
    pic.setDevicePixelRatio(k)
    screen = QSplashScreen(pic)
    screen.show()
    return screen


SPLASH = None
if __name__ == "__main__" and "--selftest" not in sys.argv:
    _app = QApplication(sys.argv)
    SPLASH = start_screen()
    _app.processEvents()

import matplotlib                                                          # noqa: E402  (this takes a moment, so the start screen comes first)
matplotlib.use("QtAgg")
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from matplotlib.path import Path as Curve
from matplotlib.widgets import SpanSelector
import matplotlib.image

import uv_colors as fc
import uv_export as fx
import uv_origin as uo
import uv_plots as pp
from uv_core import BASES, COLUMNS, PEAK_COLUMNS, Options, Smoothing, peak_rows, process, save_peaks, save_table, table_row
from uv_read import FAMILY, HC, KINDS, SUPPORTED, DataError, load_file

MANUAL = "PhotonView_Manual.pdf"
COPYRIGHT = "Copyright (C) 2026 Shahbaz Afzal and the PhotonView contributors"
WEBSITE = "https://connectlattice.net"
EMAIL = "shahbazafzal2216@gmail.com"
SOURCE = "https://github.com/connectlattice/PhotonView"
RELEASES = "https://api.github.com/repos/connectlattice/PhotonView/releases?per_page=20"
TABS = (("scan", "Scan"), ("abs", "Absorbance"), ("tauc", "Tauc plot"), ("PL", "PL"), ("RAMAN", "Raman"), ("FTIR", "FTIR"), ("all", "All"))
COMPARE = ("abs", "tauc", *FAMILY)
HOME = {"OPT": "abs", **FAMILY}                              # the tab that compares this family
VIEW_KEYS = ("y", "scale", "x", "norm", "offset", "fit", "labels", "tags")
FIRST_VIEWS = {"abs": pp.View(), "tauc": pp.View(), "PL": pp.View(), "RAMAN": pp.View(norm=True, offset=1.0), "FTIR": pp.View(y="raw")}
SHOW_SCAN = (("Absorbance, direct and indirect gap", "abs|direct|indirect"), ("Direct and indirect gap", "direct|indirect"), ("Direct and indirect in one plot", "both"),
             ("Absorbance only", "abs"), ("Direct gap only", "direct"), ("Indirect gap only", "indirect"))
SHOW_TAUC = (("Direct and indirect gap", "direct|indirect"), ("Direct gap only", "direct"), ("Indirect gap only", "indirect"))
Y_AXES = (("Absorbance", "A"), ("Kubelka–Munk F(R)", "F"), ("Absorption coefficient", "K"), ("As measured", "raw"))
IR_AXES = (("As measured", "raw"), ("Absorbance", "A"), ("Transmittance", "T"))
SCALES = (("Linear scale", "lin"), ("Log scale", "log"))
X_AXES = (("against wavelength", "nm"), ("against energy", "eV"))
NEED = {"K": "Enter the film thickness to see the absorption coefficient.\nIt is not defined for reflectance.",
        "F": "The Kubelka–Munk function F(R) needs reflectance.\nIf the file holds reflectance, right-click it and choose the type."}
# parts of notes that deserve a look at the note
WARN = ("not very straight", "No clear", "goes on to the end", "another edge", "goes above 3", "is high", "gives no", "too few", "above 100", "does not say",
        "does not give", "No flat", "smoothed data", "different edges", "No clear peak")
AMBER, REDTXT, GREEN = QColor("#8A5A00"), QColor("#B3261E"), QColor("#1E6B3C")


def to_number(text):
    """'1256.64', '10,000' and '0,5' all work. Returns None if it is not a positive number."""
    s = str(text).strip().replace(" ", "")
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    try:
        v = float(s.replace(",", "."))
    except ValueError:
        return None
    return v if 0 < v < float("inf") else None


def to_float(text):
    """Any number, '-4.5' or '1e-3' or '0,5'. None if it is not one."""
    try:
        v = float(str(text).strip().replace("−", "-").replace(",", "."))
    except ValueError:
        return None
    return v if abs(v) < float("inf") else None


def version_key(text):
    """'v1.10' gives (1, 10), so that 1.10 is newer than 1.9. None if it is not a version number."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(text).strip())
    if not m:
        return None
    parts = [int(x) for x in m[1].split(".")]
    while len(parts) > 1 and parts[-1] == 0:      # 2.0 is the same as 2
        parts.pop()
    return tuple(parts)


def newest_release(releases):
    """Tag of the newest release on GitHub that has a Windows program to download. None if there is none."""
    tags = [r["tag_name"] for r in releases if not r.get("draft") and version_key(r["tag_name"])
            and any(a["name"].lower().endswith(".exe") for a in r.get("assets", []))]
    return max(tags, key=version_key, default=None)


def newer_version(releases):
    """(tag, address of the download) if a newer version is ready, otherwise None"""
    tag = newest_release(releases)
    if not tag or version_key(tag) <= version_key(VERSION):
        return None
    files = {a["name"]: a["browser_download_url"] for r in releases if r["tag_name"] == tag for a in r.get("assets") or () if a.get("state") == "uploaded"}
    safe = {n: u for n, u in files.items() if u.startswith(f"{SOURCE}/releases/download/")}
    setup = next((u for n, u in safe.items() if n.endswith("_Setup.exe")), None)
    if setup is None:                                     # GitHub needs some minutes to build the program after a release
        return None
    if not getattr(sys, "frozen", False):                 # started from the source
        return tag, f"{SOURCE}/releases/tag/{tag}"
    installed = (Path(sys.executable).parent / "unins000.exe").exists()
    return tag, setup if installed else next((u for n, u in safe.items() if n.endswith("_Portable.exe")), setup)


def show_number(v):
    return "" if v is None else f"{v:.10g}"


def strip_icon(colors, w=76, h=16):
    """The colors side by side in one small picture."""
    pic = QPixmap(w, h)
    pic.fill(QColor("#B9C0C9"))
    p = QPainter(pic)
    n = len(colors)
    for i, c in enumerate(colors):
        a, b = 1 + (w - 2) * i // n, 1 + (w - 2) * (i + 1) // n
        p.fillRect(a, 1, b - a, h - 2, QColor(c))
    p.end()
    icon = QIcon(pic)
    icon.addPixmap(pic, QIcon.Selected)   # keep the true color in a selected row
    return icon


def picture(draw, w, h=None):
    """An icon that is sharp on every screen. draw: function of a QPainter that works with w x h points"""
    icon, h = QIcon(), h or w
    for k in (1, 2, 3):
        pic = QPixmap(w * k, h * k)
        pic.setDevicePixelRatio(k)
        pic.fill(Qt.transparent)
        p = QPainter(pic)
        p.setRenderHint(QPainter.Antialiasing)
        draw(p)
        p.end()
        icon.addPixmap(pic)
    return icon


def paint_symbol(p, shape, fill, size, x, y, edge=1.2):
    """The same symbol as in the plots, with its middle at x, y"""
    m, ink = pp.symbol(shape, fill), QColor(pp.INK)
    p.setPen(QPen(ink, edge, Qt.SolidLine, Qt.FlatCap, Qt.MiterJoin))
    parts = [(m.get_path(), m.get_transform(), ink if fill == "solid" or pp.FILLS[fill] > 7 else Qt.white)]
    if m.get_alt_path() is not None:                         # the empty half
        parts.append((m.get_alt_path(), m.get_alt_transform(), Qt.white))
    for path, t, inside in parts:
        out = QPainterPath()
        for v, code in path.transformed(t).iter_segments(simplify=False):
            q = [QPointF(x + a * size, y - b * size) for a, b in zip(v[::2], v[1::2])]
            if code == Curve.CLOSEPOLY:
                out.closeSubpath()
            else:
                {Curve.MOVETO: out.moveTo, Curve.LINETO: out.lineTo, Curve.CURVE3: out.quadTo, Curve.CURVE4: out.cubicTo}[code](*q)
        p.setBrush(inside if shape in pp.SHAPES else Qt.NoBrush)
        p.drawPath(out)


def symbol_icon(shape, fill="solid", w=22):
    return picture(lambda p: paint_symbol(p, shape, fill, w * 0.62, w / 2, w / 2), w)


def type_icon(plot):
    """Line, scatter, or line + symbol"""
    def draw(p):
        spots = [QPointF(5, 17), QPointF(15, 11), QPointF(25, 5)]
        if plot != "scatter":
            p.setPen(QPen(QColor(pp.INK), 1.5))
            p.drawLine(QPointF(3, 18.2) if plot == "line" else spots[0], QPointF(27, 3.8) if plot == "line" else spots[2])
        if plot != "line":
            for q in spots:
                paint_symbol(p, "o", "solid", 5.5, q.x(), q.y(), 0.5)
    return picture(draw, 30, 22)


def graph_icon(mark=False):
    """A small graph with a gear, for the row of icons above the plot. mark: a dot, because an axis has a fixed range"""
    def draw(p):
        black = QColor("#000000")
        p.setPen(QPen(black, 2.2, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin))
        p.drawPolyline([QPointF(3.6, 3.2), QPointF(3.6, 20.2), QPointF(21, 20.2)])
        spots = [QPointF(7.4, 15.4), QPointF(11, 9), QPointF(15, 11), QPointF(19.4, 4)]
        p.setPen(QPen(black, 1.5))
        p.drawPolyline(spots)
        p.setPen(Qt.NoPen)
        p.setBrush(black)
        for q in spots:
            p.drawEllipse(q, 2, 2)
        x, y = 18, 17
        p.setBrush(QColor("#F7F8FA"))
        p.drawEllipse(QPointF(x, y), 6.6, 6.6)
        p.save()
        p.translate(x, y)
        p.setBrush(black)
        for _ in range(8):
            p.drawRect(-1, -6, 2, 3)
            p.rotate(45)
        p.drawEllipse(QPointF(0, 0), 4.3, 4.3)
        p.setBrush(QColor("#F7F8FA"))
        p.drawEllipse(QPointF(0, 0), 1.7, 1.7)
        p.restore()
        if mark:
            p.setBrush(QColor("#E07B00"))
            p.drawEllipse(QPointF(20.5, 3.5), 3.2, 3.2)
    return picture(draw, 24)


def read_marks(text):
    """{kind of plot: pp.Mark} from the saved settings. What does not fit is left out"""
    out = {}
    try:
        saved = dict(json.loads(text or "{}"))
    except (ValueError, TypeError):
        return out
    for kind, d in saved.items():
        try:
            m = replace(pp.MARKS[kind], **d)
            if (m.plot in ("line", "scatter", "both") and (m.symbol in pp.SHAPES or m.symbol in pp.STROKES) and m.fill in pp.FILLS
                    and 0.5 <= m.size <= 40 and 0 <= m.edge <= 10 and 0 <= m.width <= 10 and m.every == int(m.every) >= 0):
                out[kind] = m
        except (KeyError, TypeError, ValueError):
            pass
    return out


class SymbolPopup(QFrame):
    """The table of symbols as in Origin: a row for every shape, a column for what is inside"""
    def __init__(self, parent, now, pick):
        super().__init__(parent, Qt.Popup)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName("popup")
        g = QGridLayout(self)
        g.setContentsMargins(6, 6, 6, 6)
        g.setSpacing(1)
        self.cells = {}
        for r, shape in enumerate((*pp.SHAPES, None)):
            for c, (shape, fill) in enumerate([(shape, f) for f in pp.FILLS] if shape else [(x, "solid") for x in pp.STROKES]):
                b = self.cells[shape, fill] = QToolButton()
                b.setFixedSize(28, 28)
                b.setIconSize(QSize(22, 22))
                b.setIcon(symbol_icon(shape, fill))
                b.setAccessibleName(f"{shape} {fill}")
                b.setObjectName("chosen" if now == (shape, fill) else "cell")
                b.clicked.connect(lambda *_, x=(shape, fill): (self.close(), pick(*x)))
                g.addWidget(b, r, c)


class ColorPopup(QFrame):
    """Color menu: the current palette with lighter and darker shades, recent colors, any other color."""
    recent: list = []

    def __init__(self, parent, palette, pick, automatic=""):
        super().__init__(parent, Qt.Popup)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setObjectName("popup")
        self.pick = pick
        name, colors = palette
        colors = colors[:16]
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 8, 10, 10)
        v.addWidget(QLabel(f"Palette: {name}"))
        g = QGridLayout()
        g.setSpacing(3)
        for i, c in enumerate(colors):
            g.addWidget(self.cell(c), 0, i)
            for r, s in enumerate(fc.shades(c), 2):
                g.addWidget(self.cell(s), r, i)
        g.setRowMinimumHeight(1, 5)
        g.setColumnStretch(len(colors), 1)
        v.addLayout(g)
        if ColorPopup.recent:
            v.addWidget(QLabel("Recent colors"))
            h = QHBoxLayout()
            h.setSpacing(3)
            for c in ColorPopup.recent:
                h.addWidget(self.cell(c))
            h.addStretch(1)
            v.addLayout(h)
        h = QHBoxLayout()
        b = QPushButton("More colors…")
        b.setToolTip("Any color, by hex code, or picked from the screen.")
        b.clicked.connect(self.more)
        h.addWidget(b)
        if automatic:
            b = QPushButton(automatic)
            b.clicked.connect(lambda: self.done(None))
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)

    def cell(self, c):
        b = QToolButton()
        b.setFixedSize(22, 22)
        b.setToolTip(c)
        b.setAccessibleName(c)
        b.setStyleSheet(f"QToolButton{{background:{c};border:1px solid #8D95A0;border-radius:0}}"
                        "QToolButton:hover,QToolButton:focus{border:2px solid #1E2329}")
        b.clicked.connect(lambda *_: self.done(c))
        return b

    def more(self):
        parent, pick = self.parentWidget(), self.pick
        self.close()
        c = QColorDialog.getColor(QColor(ColorPopup.recent[0] if ColorPopup.recent else "#1F5FA8"), parent, "Choose a color")
        if c.isValid():
            ColorPopup.use(c.name().upper(), pick)

    def done(self, c):
        pick = self.pick
        self.close()
        ColorPopup.use(c, pick)

    @staticmethod
    def use(c, pick):
        if c:
            ColorPopup.recent = [c, *(x for x in ColorPopup.recent if x != c)][:10]
        pick(c)


class ColorButton(QPushButton):
    """Shows one color; click to change it."""
    def __init__(self, win, field, text, tip):
        super().__init__(text)
        self.win, self.field, self.default = win, field, getattr(pp.Style(), field)
        self.color = win.settings.value(f"color/{field}", self.default)
        self.setToolTip(tip)
        self.setIconSize(QSize(16, 16))
        self.setIcon(strip_icon([self.color], 16))
        self.clicked.connect(self.menu)

    def menu(self):
        p = ColorPopup(self.win, self.win.palette_now(), self.set, "Default color")
        p.move(self.mapToGlobal(QPoint(0, self.height() + 2)))
        p.show()

    def set(self, c):
        self.color = c or self.default
        self.win.settings.setValue(f"color/{self.field}", self.color)
        self.setIcon(strip_icon([self.color], 16))
        self.win.refresh_plot()


class PaletteDialog(QDialog):
    """Make, change and delete the user's own palettes."""
    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle("My palettes")
        self.palettes = {k: list(v) for k, v in win.user_palettes.items()}
        self.last = None
        self.resize(560, 360)
        root = QHBoxLayout(self)
        lv = QVBoxLayout()
        self.list = QListWidget()
        self.list.setIconSize(QSize(76, 16))
        self.list.currentTextChanged.connect(self.show_one)
        lv.addWidget(self.list, 1)
        h = QHBoxLayout()
        for text, fn in (("New", self.new), ("Copy built-in…", self.copy_menu), ("Delete", self.delete)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            h.addWidget(b)
        lv.addLayout(h)
        root.addLayout(lv, 1)
        rv = QVBoxLayout()
        rv.addWidget(QLabel("Name"))
        self.name = QLineEdit()
        self.name.editingFinished.connect(self.rename)
        rv.addWidget(self.name)
        rv.addWidget(QLabel("Colors (hex codes, in plotting order)"))
        self.codes = QLineEdit(placeholderText="#FF0000 #00A087 …")
        self.codes.textEdited.connect(self.codes_edited)
        rv.addWidget(self.codes)
        self.pic = QLabel()
        rv.addWidget(self.pic)
        h = QHBoxLayout()
        b = QPushButton("Add color…")
        b.setAutoDefault(False)
        b.clicked.connect(self.add)
        h.addWidget(b)
        b = QPushButton("Remove last")
        b.setAutoDefault(False)
        b.clicked.connect(lambda: self.set_colors(self.palettes.get(self.last, [])[:-1]))
        h.addWidget(b)
        h.addStretch(1)
        rv.addLayout(h)
        rv.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.finish)
        bb.rejected.connect(self.reject)
        rv.addWidget(bb)
        root.addLayout(rv, 1)
        self.fill(win.palette_now()[0])

    def fill(self, select=None):
        self.list.blockSignals(True)
        self.list.clear()
        for k, v in self.palettes.items():
            self.list.addItem(k)
            self.list.item(self.list.count() - 1).setIcon(strip_icon(v or ["#FFFFFF"]))
        self.list.blockSignals(False)
        keys = list(self.palettes)
        if keys:
            self.list.setCurrentRow(keys.index(select) if select in keys else 0)
        self.show_one(self.list.currentItem().text() if keys else "")

    def show_one(self, name):
        self.last = name or None
        colors = self.palettes.get(name, [])
        for w in (self.name, self.codes):
            w.setEnabled(bool(name))
        self.name.setText(name)
        self.codes.setText(" ".join(colors))
        self.pic.setPixmap(strip_icon(colors or ["#FFFFFF"], 250, 26).pixmap(250, 26))

    def unique(self, base):
        n, k = base, 2
        while n in self.palettes or n in fc.PALETTES:
            n, k = f"{base} {k}", k + 1
        return n

    def new(self):
        n = self.unique("New palette")
        self.palettes[n] = ["#FF0000"]
        self.fill(n)
        self.name.setFocus()
        self.name.selectAll()

    def copy_menu(self):
        m = QMenu(self)
        for k, v in fc.PALETTES.items():
            m.addAction(strip_icon(v), k, lambda k=k: self.copy(k))
        m.exec(self.sender().mapToGlobal(QPoint(0, 0)))

    def copy(self, k):
        n = self.unique(f"{k} copy")
        self.palettes[n] = list(fc.PALETTES[k])
        self.fill(n)

    def delete(self):
        if self.last:
            del self.palettes[self.last]
            self.fill()

    def rename(self):
        new = self.name.text().strip()
        if self.last and new and new != self.last:
            if new in self.palettes or new in fc.PALETTES:
                self.name.setText(self.last)
                return
            self.palettes = {new if k == self.last else k: v for k, v in self.palettes.items()}
            self.fill(new)

    def set_colors(self, colors, keep_text=False):
        if not self.last or not colors:
            return
        self.palettes[self.last] = colors
        if not keep_text:
            self.codes.setText(" ".join(colors))
        self.pic.setPixmap(strip_icon(colors, 250, 26).pixmap(250, 26))
        self.list.currentItem().setIcon(strip_icon(colors))

    def codes_edited(self, text):
        self.set_colors(fc.parse_colors(text), keep_text=True)

    def add(self):
        if not self.last:
            self.new()
        c = QColorDialog.getColor(QColor("#1F5FA8"), self, "Add a color")
        if c.isValid():
            self.set_colors(self.palettes[self.last] + [c.name().upper()])

    def finish(self):
        self.rename()
        self.accept()


class AxesPage(QWidget):
    """Graph properties → Axes: text, range, increment and ticks of the axes in the visible plot. One column for every axis"""
    NAMES = {"abs_nm": "Wavelength", "abs_ev": "Photon energy"} | {f"abs_{k}{s}": n + (", log scale" if s == "log" else "") for k, n in (
        ("a", "Absorbance"), ("f", "F(R)"), ("k", "Absorption coefficient"), ("raw", "As measured")) for s in ("lin", "log")} | {
        "direct_x": "Direct, energy", "direct_y": "Direct, (αhν)²", "indirect_x": "Indirect, energy", "indirect_y": "Indirect, (αhν)^½",
        "pl_nm": "Wavelength", "pl_ev": "Photon energy", "raman_x": "Raman shift", "ftir_x": "Wavenumber"} | {
        f"ftir_{k}{s}": n + (", log scale" if s == "log" else "") for k, n in (("raw", "As measured"), ("a", "Absorbance"), ("t", "Transmittance")) for s in ("lin", "log")} | {
        f"{k}_i{s}": "Intensity" + (", log scale" if s == "log" else "") for k in ("pl", "raman") for s in ("lin", "log")}

    def __init__(self, win):
        super().__init__()
        self.win, self.shown, self.rows, self.titles, self.ticks = win, None, {}, {}, {}
        v = QVBoxLayout(self)
        info = QLabel("Empty fields are automatic; the gray text is the current value. The settings apply to all measurements and to exported "
                      "figures. In a title, write H_{2}O for a subscript and cm^{-1} for a superscript.", wordWrap=True)
        info.setObjectName("hint")
        v.addWidget(info)
        self.which = QComboBox()                             # several plots side by side: the axes of one of them
        self.which.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.which.currentIndexChanged.connect(lambda *_: self.sync())
        h = QHBoxLayout()
        self.which_label = QLabel("Plot")
        h.addWidget(self.which_label)
        h.addWidget(self.which)
        h.addStretch(1)
        v.addLayout(h)
        self.box = QWidget()
        self.grid = QGridLayout(self.box)
        self.grid.setContentsMargins(0, 4, 0, 4)
        v.addWidget(self.box)
        self.error = QLabel(wordWrap=True)
        self.error.setStyleSheet("color:#B3261E")
        v.addWidget(self.error)
        h = QHBoxLayout()
        for text, tip, fn in (("Use zoomed view", "Take the ranges from the plot after zooming or moving it.", self.from_view),
                              ("Reset these axes", "Make the axes shown here automatic.", self.reset)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        v.addStretch(1)

    PLOTS = {"abs": "Absorbance", "direct": "Direct gap", "indirect": "Indirect gap"}

    def plots(self):
        """[(name, [axes, ...]), ...] of the visible plots. A second y axis belongs to the plot before it"""
        out = []
        for ax in self.win.visible_plot().fig.axes:
            names = getattr(ax, "fv_axes", {})
            if "x" in names:
                out.append((self.PLOTS.get(names["x"][0].split("_")[0], "Plot"), [ax]))
            elif names and out:
                out[-1][1].append(ax)
        return out

    def set_by_hand(self):
        """Has an axis of the visible plot settings that the user chose?"""
        return any(name in self.win.axis for _, axes in self.plots() for ax in axes for name, _ in ax.fv_axes.values())

    def found(self):
        """{axis name: (unit, is log, low, high, step, title)} of the chosen plot."""
        out, plots = {}, self.plots()
        for ax in plots[max(0, self.which.currentIndex())][1] if plots else ():
            for which, (name, unit) in getattr(ax, "fv_axes", {}).items():
                lim = ax.get_xlim() if which == "x" else ax.get_ylim()
                ticks = ax.get_xticks() if which == "x" else ax.get_yticks()
                log = (ax.get_xscale() if which == "x" else ax.get_yscale()) == "log"
                lim = sorted(lim)
                step = ticks[1] - ticks[0] if len(ticks) > 1 and (which == "x" or ax.get_yscale() in ("linear", "log")) else 0
                out.setdefault(name, (unit, log, *lim, step, getattr(ax, "xv_titles", {}).get(which, "")))
        return out

    @staticmethod
    def simple(title):
        """Text of the plot without the signs for math"""
        return re.sub(r"\$([_^])\{([^}]*)\}\$", r"\1{\2}", re.sub(r"\$([_^])(\w)\$", r"\1{\2}", title))

    def sync(self):
        """Called after every redraw."""
        names = [n for n, _ in self.plots()]
        if names != [self.which.itemText(i) for i in range(self.which.count())]:
            old = self.which.currentText()
            self.which.blockSignals(True)
            self.which.clear()
            self.which.addItems(names)
            self.which.setCurrentIndex(names.index(old) if old in names else 0)
            self.which.blockSignals(False)
        for w in (self.which, self.which_label):
            w.setVisible(len(names) > 1)
        now = self.found()
        if (key := [(n, v[0], v[1]) for n, v in now.items()]) != self.shown:
            self.build(now)
            self.shown = key
        for n, (_, log, lo, hi, step, title) in now.items():
            self.titles[n].setPlaceholderText(self.simple(title))
            for w, value in zip(self.rows[n][:3], (lo, hi, step)):
                w.setPlaceholderText("" if w is self.rows[n][2] and log else f"{value:.4g}" if value or w is not self.rows[n][2] else "")
            self.rows[n][2].setEnabled(not log)
            self.rows[n][3].setEnabled(not log)

    def build(self, now):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        self.rows, self.titles, self.ticks = {}, {}, {}
        order = [n for n in self.NAMES if n in now]
        for r, t in enumerate(("From", "To", "Increment", "Minor ticks between", "Title", "Major ticks", "Minor ticks") if order else (), 1):
            self.grid.addWidget(QLabel(t), r, 0)
        for c, n in enumerate(order, 1):
            unit, log = now[n][:2]
            a = self.win.axis.get(n, pp.Axis())
            self.grid.addWidget(QLabel(f"<b>{self.NAMES[n]}</b>" + (f" ({unit})" if unit else "")), 0, c)
            edits = []
            for r, v in enumerate((a.lo, a.hi, a.step), 1):
                w = QLineEdit("" if v is None else f"{v:.6g}")
                w.setMinimumWidth(130)
                w.editingFinished.connect(self.apply)
                self.grid.addWidget(w, r, c)
                edits.append(w)
            minor = QSpinBox(minimum=-1, maximum=9)
            minor.setSpecialValueText("Auto")
            minor.setValue(-1 if a.minor is None else a.minor)
            minor.valueChanged.connect(self.apply)
            self.grid.addWidget(minor, 4, c)
            self.rows[n] = (*edits, minor, log)
            w = self.titles[n] = QLineEdit(a.title)
            w.editingFinished.connect(self.apply)
            self.grid.addWidget(w, 5, c)
            pair = []
            for r, v in ((6, a.major_dir), (7, a.minor_dir)):
                w = QComboBox()
                for text, key in (("Auto", ""), ("In", "in"), ("Out", "out"), ("None", "none")):
                    w.addItem(text, key)
                w.setCurrentIndex(max(0, w.findData(v)))
                w.currentIndexChanged.connect(self.apply)
                self.grid.addWidget(w, r, c)
                pair.append(w)
            self.ticks[n] = pair

    def apply(self, *_):
        new, problems, others = {}, [], {}
        for n, (lo, hi, step, minor, log) in self.rows.items():
            name, vals = self.NAMES[n], []
            for w, what in ((lo, "From"), (hi, "To"), (step, "Increment")):
                v = to_float(w.text()) if w.text().strip() else None
                if w.text().strip() and v is None:
                    problems.append(f"{name}: “{w.text()}” in {what} is not a number.")
                vals.append(v)
            a, b, s = vals
            low = a if a is not None else to_float(lo.placeholderText())
            high = b if b is not None else to_float(hi.placeholderText())
            if (a is not None or b is not None) and low is not None and high is not None and low >= high:
                problems.append(f"{name}: From must be smaller than To.")
                a = b = None
            if log and a is not None and a <= 0:
                problems.append(f"{name}: a log scale must start above 0.")
                a = None
            if s is not None and s <= 0:
                problems.append(f"{name}: the increment must be greater than 0.")
                s = None
            elif s and not log and None not in (low, high) and (high - low) / s > 100:
                problems.append(f"{name}: this increment would give more than 100 ticks, so it is not used.")
                s = None
            x = pp.Axis(a, b, s, None if minor.value() < 0 else minor.value(), self.titles[n].text().strip(), *(w.currentData() for w in self.ticks[n]))
            if x != pp.Axis():
                new[n] = x
            if n[-3:] in ("lin", "log"):                  # text and ticks stay when the scale changes
                others[n[:-3] + ("log" if n.endswith("lin") else "lin")] = x.look()
        self.error.setText("\n".join(problems))
        rest = {n: a for n, a in self.win.axis.items() if n not in self.rows}
        for n, x in others.items():
            old = rest.pop(n, pp.Axis())
            x = replace(x, lo=old.lo, hi=old.hi, step=old.step)
            if x != pp.Axis():
                rest[n] = x
        if {**rest, **new} != self.win.axis:
            self.win.axis = {**rest, **new}
            self.win.save_axes()
            self.win.refresh_plot()

    def from_view(self):
        for n, (_, _, lo, hi, *_) in self.found().items():
            for w, v in zip(self.rows[n][:2], (lo, hi)):
                w.setText(f"{v:.4g}")
        self.apply()

    def reset(self):
        gone = set(self.rows) | {n[:-3] + t for n in self.rows if n[-3:] in ("lin", "log") for t in ("lin", "log")}
        self.win.axis = {n: a for n, a in self.win.axis.items() if n not in gone}
        self.win.save_axes()
        self.shown = None
        self.error.clear()
        self.win.refresh_plot()


class PointBox(QDoubleSpinBox):
    """A size in points. 0 is automatic: the field then says how much that is, and the arrows go on from there"""
    usual = 0.0

    def automatic(self, points):
        self.usual = points
        self.setSpecialValueText(f"{('Automatic')} ({points:.3g} pt)")

    def stepEnabled(self):
        both = self.StepEnabledFlag.StepUpEnabled | self.StepEnabledFlag.StepDownEnabled
        return both if self.usual and not self.value() else super().stepEnabled()

    def stepBy(self, n):
        if self.usual:
            self.setValue(max(self.singleStep(), (self.value() or self.usual) + n * self.singleStep()))
        else:
            super().stepBy(n)


class GraphDialog(QDialog):
    """Graph properties: lines and symbols, colors, and axes of the visible plot. Changes show at once."""
    PLOTS = {"abs": "Absorbance", "tauc": "Tauc plot", "PL": "Photoluminescence", "RAMAN": "Raman", "FTIR": "FTIR"}
    TYPES = (("line", "Line"), ("scatter", "Scatter"), ("both", "Line + Symbol"))
    EVERY = (0, 1, 2, 3, 5, 10, 20, 50, 100)

    def __init__(self, win):
        super().__init__(win)
        self.win, self.files, self.placed = win, [None], False
        self.setWindowTitle("Graph properties")
        v = QVBoxLayout(self)
        self.pages = QTabWidget()
        v.addWidget(self.pages)
        h = QHBoxLayout()
        note = QLabel("The settings also apply to exported figures and to Open in Origin.")
        note.setObjectName("hint")
        b = QPushButton("Close")
        b.setAutoDefault(False)
        b.clicked.connect(self.close)
        h.addWidget(note, 1)
        h.addWidget(b)
        v.addLayout(h)

        # ---- lines and symbols
        page = QWidget()
        f = self.form = QFormLayout(page)
        f.setContentsMargins(12, 12, 12, 8)
        f.setVerticalSpacing(9)
        f.setFieldGrowthPolicy(QFormLayout.FieldsStayAtSizeHint)
        self.kind, self.curve = QComboBox(), QComboBox()
        self.kind.setToolTip("This tab shows several kinds of plots. Each kind has its own settings.")
        self.curve.setToolTip("Change all curves together, or only the curve of one file.")
        for box in (self.kind, self.curve):
            box.setSizeAdjustPolicy(QComboBox.AdjustToContents)
            box.setMinimumWidth(200)
            box.currentIndexChanged.connect(lambda *_: self.sync())
        f.addRow("Plot", self.kind)
        f.addRow("Curve", self.curve)
        self.types, row, self.type_row = QButtonGroup(self), QHBoxLayout(), QWidget()
        row.setContentsMargins(0, 0, 0, 0)
        self.type_buttons = {}
        for key, name in self.TYPES:
            b = self.type_buttons[key] = QPushButton(type_icon(key), name)
            b.setIconSize(QSize(30, 22))
            b.setObjectName("type")
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.clicked.connect(lambda *_, k=key: self.put(plot=k))
            self.types.addButton(b)
            row.addWidget(b)
        row.addStretch(1)
        self.type_row.setLayout(row)
        f.addRow("Type", self.type_row)
        self.symbol = QPushButton("  ▾")
        self.symbol.setIconSize(QSize(22, 22))
        self.symbol.setToolTip("Choose a symbol from the table.")
        self.symbol.setAutoDefault(False)
        self.symbol.clicked.connect(self.choose_symbol)
        self.each = QCheckBox("Another symbol for every curve")
        self.each.setToolTip("The first curve gets this symbol, the next curves get the next ones of the table.")
        self.each.clicked.connect(lambda on: self.put(each=on))
        row, w = QHBoxLayout(), QWidget()
        row.setContentsMargins(0, 0, 0, 0)
        for x in (self.symbol, self.each):
            row.addWidget(x)
        row.addStretch(1)
        w.setLayout(row)
        self.symbol_row = w

        def spin(field, lo, hi, step, tip=""):
            w = PointBox(decimals=1 if step == 0.5 else 2, minimum=lo, maximum=hi, singleStep=step, suffix=" pt")
            w.setKeyboardTracking(False)
            w.setFixedWidth(170)
            w.setToolTip(tip)
            w.valueChanged.connect(lambda x: self.put(**{field: x}))
            return w
        self.size_ = spin("size", 1, 30, 0.5)
        self.edge = spin("edge", 0, 5, 0.25, "Thickness of the line around the symbols.")
        self.width_ = spin("width", 0, 10, 0.25, "Automatic: as wide as “Lines: curves” in the Export window.")
        self.every = QComboBox()
        self.every.setMinimumWidth(170)
        for n in self.EVERY:
            self.every.addItem("Automatic" if n == 0 else "All points" if n == 1 else f"1 of {n} points", n)
        self.every.setToolTip("How many symbols are drawn. Automatic: all points in a scatter plot. On a line only so many that they do not touch.")
        self.every.activated.connect(lambda *_: self.put(every=self.every.currentData()))
        for name, w in (("Line width", self.width_), ("Symbol", self.symbol_row), ("Size", self.size_), ("Edge thickness", self.edge), ("Symbols at", self.every)):
            f.addRow(name, w)
        b = self.b_reset = QPushButton("Reset")
        b.setToolTip("Back to the usual look of this plot.")
        b.setAutoDefault(False)
        b.clicked.connect(self.reset)
        row = QHBoxLayout()
        row.addWidget(b)
        row.addStretch(1)
        f.addRow("", row)
        self.fixed = QLabel("The fit line and the gap keep their own look.")
        self.fixed.setObjectName("hint")
        f.addRow("", self.fixed)
        self.pages.addTab(page, "Lines and symbols")

        # ---- colors: the fields belong to the main window
        page = QWidget()
        c = self.colors = QFormLayout(page)
        c.setContentsMargins(12, 12, 12, 8)
        c.setVerticalSpacing(9)
        c.addRow("Palette", win.pal)
        c.addRow("", win.spread)
        c.addRow("", win.reverse)
        self.single = QWidget()
        row = QHBoxLayout(self.single)
        row.setContentsMargins(0, 0, 0, 0)
        for b in (win.c_data, win.c_fit):
            b.setAutoDefault(False)
            row.addWidget(b)
        row.addStretch(1)
        c.addRow("Color of", self.single)
        info = QLabel("To color one curve yourself, click its color in the file list.", wordWrap=True)
        info.setObjectName("hint")
        c.addRow("", info)
        b = QPushButton("All colors from palette")
        b.setToolTip("Forget the colors that were chosen in the file list.")
        b.setAutoDefault(False)
        b.clicked.connect(win.reset_colors)
        self.back = QWidget()
        row = QHBoxLayout(self.back)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(b)
        row.addStretch(1)
        c.addRow("", self.back)
        self.of_palette = win.pal, win.spread, win.reverse, info, self.back
        self.pages.addTab(page, "Colors")
        self.axes = AxesPage(win)
        self.pages.addTab(self.axes, "Axes")
        self.setMinimumWidth(500)

    def present(self, page=0, entry=None):
        """Beside the plot, on the file list, so that the plot stays visible"""
        self.axes.shown = None
        self.pages.setCurrentIndex(page)
        self.sync()
        if entry is not None:
            i = next((k for k, e in enumerate(self.files) if e is entry), 0)
            self.curve.setCurrentIndex(i)
        self.show()
        if not self.placed:
            self.placed = True
            self.adjustSize()
            at = self.win.tabs.mapToGlobal(QPoint(-self.width() - 14, 60))
            self.move(max(self.win.screen().availableGeometry().x(), at.x()), at.y())
        self.raise_()
        self.activateWindow()

    @staticmethod
    def relist(box, items, i):
        box.blockSignals(True)
        if [(box.itemText(k), box.itemData(k)) for k in range(box.count())] != items:
            box.clear()
            for name, key in items:
                box.addItem(name, key)
        box.setCurrentIndex(i)
        box.blockSignals(False)

    def sync(self):
        """Called after every redraw: shows the settings of the visible plot"""
        self.axes.sync()
        self.pages.setTabText(2, "Axes (set)" if self.axes.set_by_hand() else "Axes")
        self.pages.setTabEnabled(2, TABS[self.win.tabs.currentIndex()][0] != "all")       # the small plots always have automatic axes
        win = self.win
        there = {k for ax in win.visible_plot().fig.axes for k in getattr(ax, "fv_kinds", ())}
        kinds = [k for k in self.PLOTS if k in there]
        self.pages.widget(0).setEnabled(bool(kinds))
        if not kinds:
            return
        old = self.kind.currentData()
        self.relist(self.kind, [(self.PLOTS[k], k) for k in kinds], kinds.index(old) if old in kinds else 0)
        self.form.setRowVisible(self.kind, len(kinds) > 1)
        kind, before = self.kind.currentData(), self.files[max(0, self.curve.currentIndex())] if self.files else None
        files = win.files_of(kind)
        self.files = [None, *files]
        names = ["All curves", *(name for name, _ in win.legend_items(files))]
        at = next((k for k, e in enumerate(self.files) if e is before), 0) if len(files) > 1 else 0
        self.relist(self.curve, [(n, i) for i, n in enumerate(names)], at)
        self.form.setRowVisible(self.curve, len(files) > 1)
        e = self.files[at] or (files[0] if len(files) == 1 else None)
        m = pp.Style(marks=win.marks).mark(kind, e.mark if e else None)
        self.form.setRowVisible(self.fixed, kind == "tauc")
        self.type_buttons[m.plot].setChecked(True)
        self.now = m.symbol, m.fill if m.symbol in pp.SHAPES else "solid"
        self.symbol.setIcon(symbol_icon(*self.now))
        self.each.setChecked(m.each)
        self.each.setVisible(at == 0 and len(files) > 1)
        for w, x in ((self.size_, m.size), (self.edge, m.edge), (self.width_, m.width)):
            w.blockSignals(True)
            w.setValue(x)
            w.blockSignals(False)
        self.edge.automatic(replace(m, edge=0).rim)
        self.width_.automatic(win.saved_style().line_lw)
        self.relist(self.every, [(self.every.itemText(k), self.every.itemData(k)) for k in range(self.every.count())], max(0, self.every.findData(m.every)))
        for w in (self.symbol_row, self.size_, self.edge, self.every):              # only the fields that belong to this type
            self.form.setRowVisible(w, m.plot != "line")
        self.form.setRowVisible(self.width_, m.plot != "scatter")
        c, compare = self.colors, TABS[win.tabs.currentIndex()][0] in COMPARE
        for w in self.of_palette:
            c.setRowVisible(w, compare)
        c.setRowVisible(self.single, not compare)
        win.c_fit.setVisible("tauc" in there)

    def choose_symbol(self):
        p = SymbolPopup(self, self.now, lambda shape, fill: self.put(symbol=shape, fill=fill))
        p.move(self.symbol.mapToGlobal(QPoint(0, self.symbol.height() + 2)))
        p.show()

    def put(self, **new):
        """These settings for all curves of this kind of plot, or for the chosen file alone"""
        kind, e = self.kind.currentData(), self.files[self.curve.currentIndex()]
        if e is None:
            self.win.marks[kind] = replace(self.win.marks.get(kind) or pp.MARKS[kind], **new)
            for x in self.files[1:]:
                x.mark = {**x.mark, kind: {k: v for k, v in x.mark.get(kind, {}).items() if k not in new}}
        else:
            e.mark = {**e.mark, kind: {**e.mark.get(kind, {}), **new}}
        self.win.marks_changed()

    def reset(self):
        kind, e = self.kind.currentData(), self.files[self.curve.currentIndex()]
        for x in self.files[1:] if e is None else [e]:
            x.mark = {k: v for k, v in x.mark.items() if k != kind}
        if e is None:
            self.win.marks.pop(kind, None)
        self.win.marks_changed()


class GuideDialog(QDialog):
    def __init__(self, win, title=f"{APP} user guide", files=("GUIDE.md",)):
        super().__init__(win)
        self.setWindowTitle(title)
        self.resize(820, 700)
        v = QVBoxLayout(self)
        self.view = QTextBrowser(openExternalLinks=True)
        texts = [(HERE / f).read_text(encoding="utf-8") for f in files if (HERE / f).exists()]
        if not texts:
            self.view.setPlainText(f"{files[0]} is missing from the program folder. See {SOURCE}")
        elif files[0].endswith(".md"):
            self.view.setMarkdown(texts[0])
        else:
            self.view.setPlainText(("\n\n" + "=" * 78 + "\n\n").join(texts))
        self.search = QLineEdit(placeholderText="Search, then press Enter for the next hit")
        self.search.returnPressed.connect(self.find)
        v.addWidget(self.search)
        v.addWidget(self.view, 1)

    def find(self):
        if not self.view.find(self.search.text()):
            self.view.moveCursor(self.view.textCursor().MoveOperation.Start)
            self.view.find(self.search.text())

    def go_to(self, heading):
        self.view.moveCursor(self.view.textCursor().MoveOperation.End)
        self.view.moveCursor(self.view.textCursor().MoveOperation.Start)
        block = self.view.document().begin()
        while block.isValid():
            if block.blockFormat().headingLevel() and block.text().strip() == heading:
                c = self.view.textCursor()
                c.setPosition(block.position())
                self.view.setTextCursor(c)
                bar = self.view.verticalScrollBar()
                bar.setValue(bar.value() + self.view.cursorRect().top() - 8)
                return
            block = block.next()


def color_title_bar(widget, background, text):
    """Color the window's own title bar. Works on Windows 11; returns False everywhere else."""
    if sys.platform != "win32" or sys.getwindowsversion().build < 22000:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        fn = ctypes.windll.dwmapi.DwmSetWindowAttribute
        fn.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        fn.restype = ctypes.c_long
        ok = True
        for attribute, color in ((35, background), (36, text), (34, background)):    # caption, text, border
            c = QColor(color)
            value = wintypes.DWORD(c.red() | c.green() << 8 | c.blue() << 16)
            ok &= fn(int(widget.winId()), attribute, ctypes.byref(value), ctypes.sizeof(value)) == 0
        return ok
    except Exception:                       # only decoration: never stop the program for it
        return False


class TitleStrip(QFrame):
    """Green strip at the top of the window: logo, file name, folder and program name."""
    def __init__(self, icon):
        super().__init__()
        self.setObjectName("strip")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 4, 10, 4)
        h.setSpacing(8)
        pic = QLabel()
        pic.setPixmap(icon.pixmap(20, 20))
        self.label = QLabel()
        self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)      # long names never widen the window
        h.addWidget(pic)
        h.addWidget(self.label, 1)
        self.text = ""

    def set_text(self, text):
        self.text = text
        self.setToolTip(text)
        self.label.setText(self.label.fontMetrics().elidedText(text, Qt.ElideMiddle, max(50, self.width() - 50)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.set_text(self.text)


class Toolbar(NavigationToolbar2QT):
    """Home, back, forward, move, zoom. Saving and axis settings have their own windows here."""
    toolitems = [t for t in NavigationToolbar2QT.toolitems if t[0] in ("Home", "Back", "Forward", "Pan", "Zoom")]
    properties = Signal()

    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        for a, tip in zip(self.actions(), ("Show the whole plot again", "Previous view", "Next view", "Move the plot with the mouse", "Zoom into a rectangle")):
            a.setToolTip(tip)
        self.graph = QAction(self)
        self.graph.triggered.connect(self.properties)
        self.addAction(self.graph)
        self.show_state(False, False)

    def show_state(self, plot, fixed):
        """plot: is there one? fixed: an axis has a range that was typed by the user"""
        self.graph.setEnabled(plot)
        self.graph.setIcon(graph_icon(fixed))
        self.graph.setToolTip("Graph properties: lines, symbols, colors and axes" + ("\n" + "An axis of this plot has a fixed range (orange dot)." if fixed else ""))


class Plot(QWidget):
    logo = None

    def __init__(self):
        super().__init__()
        self.fig = Figure(facecolor="white", dpi=100)
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.bar = Toolbar(self.canvas, self, coordinates=False)
        self.bar.setMinimumWidth(212)
        self.bar.setStyleSheet("QToolBar{border:0}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.top = QHBoxLayout()
        self.top.addWidget(self.bar, 1)
        lay.addLayout(self.top)
        self.second = QHBoxLayout()
        lay.addLayout(self.second)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setWidget(self.canvas)
        lay.addWidget(self.scroll, 1)

    def redraw(self, draw, message="", min_height=0, logo=False):
        self.fig.clear()
        self.fig.set_layout_engine("constrained" if draw else "none")          # nothing to arrange without axes
        self.canvas.setMinimumHeight(min_height)
        if logo and LOGO.exists():
            if Plot.logo is None:
                Plot.logo = matplotlib.image.imread(LOGO)
            w, h = self.fig.get_size_inches()
            side = min(1.7, 0.3 * h, 0.4 * w)
            ax = self.fig.add_axes([0.5 - side / 2 / w, 0.56, side / w, side / h])
            ax.imshow(Plot.logo, interpolation="lanczos")
            ax.set_axis_off()
        if message:
            self.fig.text(0.5, 0.42 if logo else 0.5, message, ha="center", va="center", fontsize=12, color="#5B6470", wrap=True)
        else:
            draw(self.fig)
        self.bar.update()          # forget the zoom history of the previous plot
        self.canvas.draw_idle()


class ResultsTable(QTableWidget):
    """Ctrl+C copies the selection with headers, ready for Origin or Excel."""
    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Copy):
            self.copy()
        else:
            super().keyPressEvent(e)

    def copy(self, everything=False):
        rows = list(range(self.rowCount())) if everything else sorted({i.row() for i in self.selectedIndexes()})
        cols = list(range(self.columnCount())) if everything else sorted({i.column() for i in self.selectedIndexes()})
        if not rows:
            return
        lines = ["\t".join(self.horizontalHeaderItem(c).text().replace("\n", " ") for c in cols)]
        lines += ["\t".join(self.item(r, c).text() for c in cols) for r in rows]
        QApplication.clipboard().setText("\n".join(lines).replace("−", "-"))


class Entry:
    """One row in the file list."""
    def __init__(self, scan):
        self.scan = scan
        self.label = scan.label
        self.color = None      # chosen by hand; None = from the palette
        self.legend_text = ""  # typed by hand; empty = automatic
        self.mark = {}         # lines and symbols of this file alone, see pp.Style.mark
        self.kind_set = None   # type chosen by hand
        self.thickness = None  # nm
        self.ranges = {}       # fit ranges chosen by hand: {"direct": (from, to), ...}, eV
        self.use = True
        self.result = None
        self.error = "Not calculated yet"
        self.done = None       # what the result was calculated with

    @property
    def kind(self):
        return self.kind_set or self.scan.kind

    @property
    def family(self):
        """"OPT" (absorption), "PL", "RAMAN" or "FTIR": what can be compared in one plot"""
        return FAMILY.get(self.kind, "OPT")

    @property
    def legend(self):
        return self.legend_text or self.label

    def run(self, options):
        now = repr((self.kind, self.thickness, sorted(self.ranges.items()), options))
        if now == self.done:
            return
        self.done, self.result, self.error = now, None, ""
        try:
            self.result = process(self.scan, self.kind, self.thickness, options, self.ranges)
        except DataError as e:
            self.error = str(e)
        except Exception as e:  # keep the other files working
            self.error = f"Could not process this file ({type(e).__name__}: {e})"


class Panel(QDialog):
    """A small window that stays open beside the main window; changes show at once."""
    def __init__(self, win, title, width=430):
        super().__init__(win)
        self.win, self.busy = win, False
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.body = QVBoxLayout(self)

    def group(self, title, rows):
        """rows: [(label, widget), ...]; a label of None gives the widget the whole width"""
        box = QGroupBox(title)
        g = QGridLayout(box)
        g.setColumnStretch(1, 1)
        for i, (name, w) in enumerate(rows):
            if name is None:
                g.addWidget(w, i, 0, 1, 2)
            else:
                g.addWidget(QLabel(name), i, 0)
                g.addWidget(w, i, 1)
        self.body.addWidget(box)
        return box

    def close_row(self, *buttons):
        self.body.addStretch(1)
        h = QHBoxLayout()
        for text, fn, tip in buttons:
            b = QPushButton(text, autoDefault=False)
            b.setToolTip(tip)
            b.clicked.connect(lambda *_, fn=fn: fn())
            h.addWidget(b)
        h.addStretch(1)
        b = QPushButton("Close", autoDefault=False)
        b.clicked.connect(self.close)
        h.addWidget(b)
        self.body.addLayout(h)

    def sync(self):
        """Called after every change in the main window"""

    def open(self):
        self.sync()
        self.show()
        self.raise_()


class KindPanel(Panel):
    """What was measured"""
    def __init__(self, win):
        super().__init__(win, "Type of measurement", 470)
        self.body.addWidget(QLabel("PhotonView finds the type in most files. Change it here if it is wrong.\n"
                                   "You can also right-click a file in the list. Percent or not is found from the file and the numbers.", wordWrap=True))
        self.kind = QComboBox()
        self.kind.addItem("As found in the file", None)
        for key, name in KINDS.items():
            self.kind.addItem(name, key)
        self.group("Set for the measurements in the list", (("Type", self.kind),))
        self.close_row(("Apply to all", lambda: win.set_kind(range(len(win.entries)), self.kind.currentData()), ""),
                       ("Apply to selected", lambda: win.set_kind(win.selected(), self.kind.currentData()), ""))


class SmoothPanel(Panel):
    """Smoothing of all spectra"""
    METHODS = (("Off", ""), ("Moving average", "mean"), ("Savitzky–Golay (keeps the shape best)", "sg"), ("Gauss", "gauss"))

    def __init__(self, win):
        super().__init__(win, "Smoothing", 470)
        self.body.addWidget(QLabel("For all measurements. The measured points stay visible in pale gray in the Scan tab. They are never changed.", wordWrap=True))
        self.method, self.points = QComboBox(), QSpinBox(minimum=3, maximum=501, singleStep=2, suffix=" points")
        for text, key in self.METHODS:
            self.method.addItem(text, key)
        self.points.setKeyboardTracking(False)
        self.points.setToolTip("Width of the window. More points: smoother, but details narrower than the window are lost.")
        self.use = QCheckBox("Calculate gaps and peaks with the smoothed data too")
        self.use.setToolTip("Off (recommended): the smoothed curve is only drawn, and the gaps use the measured points.\n"
                            "On: a strong smoothing makes the edge flatter, so the gap can change.")
        self.group("Curve", (("Method", self.method), ("Strength", self.points), (None, self.use)))
        self.method.currentIndexChanged.connect(self.changed)
        self.points.valueChanged.connect(self.changed)
        self.use.toggled.connect(self.changed)
        self.close_row()

    def sync(self):
        now = self.win.smooth
        self.busy = True
        self.method.setCurrentIndex(self.method.findData(now.method))
        self.points.setValue(now.points)
        self.use.setChecked(now.fit)
        self.points.setEnabled(bool(now.method))
        self.use.setEnabled(bool(now.method))
        self.busy = False

    def changed(self, *_):
        if self.busy:
            return
        self.win.smooth = Smoothing(self.method.currentData(), self.points.value(), self.use.isChecked())
        self.win.recalculate()
        self.sync()


class Calculator(QDialog):
    """Small conversions. Type into any field; the others follow."""
    def __init__(self, win, entry):
        super().__init__(win)
        self.setWindowTitle("Calculator")
        self.setMinimumWidth(380)
        v = QVBoxLayout(self)
        self.box = {}
        gap = entry.result.direct.eg if entry and entry.result and entry.family == "OPT" and entry.result.direct.eg == entry.result.direct.eg else 3.3
        thick = entry.thickness if entry and entry.thickness else 200
        for title, rows in (("Light", (("nm", "Wavelength", "nm", HC / gap), ("ev", "Photon energy", "eV", gap), ("cm", "Wavenumber", "cm⁻¹", 1e7 * gap / HC))),
                            ("Raman", (("laser", "Laser", "nm", 532.0), ("shift", "Raman shift", "cm⁻¹", 520.7), ("line", "Wavelength of the line", "nm", 1e7 / (1e7 / 532 - 520.7)))),
                            ("Absorption of a film", (("A", "Absorbance A", "", 1.0), ("T", "Transmittance", "%", 10.0), ("d", "Film thickness", "nm", thick),
                                                      ("alpha", "Absorption coefficient α", "cm⁻¹", math.log(10) / (thick * 1e-7))))):
            g = QGroupBox(title)
            f = QGridLayout(g)
            for i, (key, name, unit, value) in enumerate(rows):
                w = QLineEdit(f"{value:.6g}")
                w.textEdited.connect(lambda *_, key=key: self.changed(key))
                f.addWidget(QLabel(name), i, 0)
                f.addWidget(w, i, 1)
                f.addWidget(QLabel(unit), i, 2)
                self.box[key] = w
            v.addWidget(g)
        v.addWidget(QLabel("α = ln(10) · A / d", styleSheet="color:#5B6470"))
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def changed(self, key):
        g = {k: to_float(w.text()) for k, w in self.box.items()}
        v, new = g[key], {}
        if v is None or key not in ("A", "shift") and v <= 0:
            return
        if key in ("laser", "shift", "line"):
            laser, shift, line = (g[k] for k in ("laser", "shift", "line"))
            if key == "line" and laser:
                self.box["shift"].setText(f"{1e7 / laser - 1e7 / line:.6g}")
            elif laser and shift is not None and 1e7 / laser > shift:
                self.box["line"].setText(f"{1e7 / (1e7 / laser - shift):.6g}")
            return
        if key in ("nm", "ev", "cm"):
            nm = {"nm": v, "ev": HC / v, "cm": 1e7 / v}[key]
            new = {"nm": nm, "ev": HC / nm, "cm": 1e7 / nm}
        else:
            a, d = g["A"], g["d"]
            if key == "T":
                a = 2 - math.log10(v)
            elif key == "alpha" and d:
                a = v * d * 1e-7 / math.log(10)
            if a is not None:
                new = {"A": a, "T": 100 * 10 ** -a}
                if d:
                    new["alpha"] = math.log(10) * a / (d * 1e-7)
        for k, x in new.items():
            if k != key:
                self.box[k].setText(f"{x:.6g}")


class HeaderDialog(QDialog):
    """Everything the spectrometer wrote in the header of one measurement."""
    def __init__(self, win, entry):
        super().__init__(win)
        self.setWindowTitle(f"File header: {entry.label}")
        self.resize(560, 620)
        v = QVBoxLayout(self)
        path = QLabel(str(entry.scan.path), wordWrap=True, textInteractionFlags=Qt.TextSelectableByMouse)
        v.addWidget(path)
        self.search = QLineEdit(placeholderText="Search")
        v.addWidget(self.search)
        meta = list(entry.scan.meta.items())
        self.t = ResultsTable(len(meta), 2)
        self.t.setHorizontalHeaderLabels(["Parameter", "Value"])
        self.t.verticalHeader().hide()
        self.t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t.setAlternatingRowColors(True)
        self.t.horizontalHeader().setStretchLastSection(True)
        for r, (k, x) in enumerate(meta):
            self.t.setItem(r, 0, QTableWidgetItem(k))
            self.t.setItem(r, 1, QTableWidgetItem(str(x)))
        self.t.resizeColumnToContents(0)
        v.addWidget(self.t, 1)
        if not meta:
            v.addWidget(QLabel("This file has no header."))
        self.search.textChanged.connect(self.filter)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        b = bb.addButton("Copy all", QDialogButtonBox.ActionRole)
        b.clicked.connect(lambda: self.t.copy(True))
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def filter(self, text):
        for r in range(self.t.rowCount()):
            self.t.setRowHidden(r, not any(text.lower() in self.t.item(r, c).text().lower() for c in (0, 1)))


class ExportDialog(QDialog):
    def __init__(self, win, entries, current):
        super().__init__(win)
        self.setWindowTitle("Export")
        self.win, self.entries = win, entries
        self.current = current if current in entries else entries[0]
        s = win.settings
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        root.addLayout(left)

        box = QGroupBox(f"What to save ({len(entries)} measurement{'s' if len(entries) > 1 else ''})")
        v = QVBoxLayout(box)
        v.setSpacing(2)
        self.checks = {}
        many = len(entries) > 1
        for key, text, on in (("origin_xlsx", "Spectra, F(R) and Tauc plots for Origin, Excel (.xlsx)", True),
                              ("origin_txt", "Spectra, F(R) and Tauc plots for Origin, text (.txt)", False),
                              ("results", "Results tables: gaps, PL, Raman and FTIR peaks (CSV)", True),
                              ("each", "Figures per measurement, as shown in the Scan tab", True),
                              ("compare", "Comparison figures: absorbance, Tauc plots, PL, Raman, FTIR", many),
                              ("grid", "All measurements in one figure, 3 per row", False),
                              ("csv", "Spectra, one file per measurement (.csv)", False)):
            c = QCheckBox(text)
            c.setChecked(on)
            if key == "grid" and not many:
                c.setEnabled(False)
            self.checks[key] = c
            v.addWidget(c)
        left.addWidget(box)

        box = QGroupBox("Figure format")
        f = QFormLayout(box)
        d = pp.Style()

        def spin(name, default, lo, hi, step, suffix):
            w = QDoubleSpinBox(decimals=1, minimum=lo, maximum=hi, singleStep=step, suffix=suffix)
            w.setValue(float(s.value(f"style/{name}", default)))
            w.valueChanged.connect(lambda *_: self.timer.start(200))
            return w
        self.width = spin("width_mm", d.width_mm, 30, 400, 5, " mm")
        self.height_ = spin("height_mm", d.height_mm, 30, 400, 5, " mm")
        self.label = spin("label_pt", d.label_pt, 4, 40, 1, " pt")
        self.tick = spin("tick_pt", d.tick_pt, 4, 40, 1, " pt")
        self.frame = spin("frame_lw", d.frame_lw, 0.5, 6, 0.5, " pt")
        self.line = spin("line_lw", d.line_lw, 0.5, 6, 0.5, " pt")
        self.symbols = spin("symbols", 100, 20, 400, 10, " %")
        self.symbols.setDecimals(0)
        self.symbols.setToolTip("100 %: the size that was set in Graph properties.")
        self.dpi = QSpinBox(minimum=72, maximum=1000, singleStep=100, suffix=" dpi")
        self.dpi.setValue(int(s.value("style/dpi", d.dpi)))
        saved = str(s.value("style/formats", d.fmt)).split(",")
        self.fmt = {}
        types = QWidget()
        tg = QGridLayout(types)
        tg.setContentsMargins(0, 0, 0, 0)
        for i, (name, key, tip) in enumerate((
                ("TIFF", "tiff", ""), ("JPG", "jpg", ""), ("PNG", "png", ""),
                ("PDF", "pdf", "Vector, can be edited"), ("SVG", "svg", "Vector, can be edited"),
                ("PowerPoint", "pptx", "One .pptx file with all figures"))):
            c = QCheckBox(name)
            c.setToolTip(tip)
            c.setChecked(key in saved)
            self.fmt[key] = c
            tg.addWidget(c, i // 3, i % 3)

        def pair(a, b):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(a)
            h.addWidget(b)
            return w
        for name, w in (("Width, height", pair(self.width, self.height_)),
                        ("Text: labels, numbers", pair(self.label, self.tick)),
                        ("Lines: frame, curves", pair(self.frame, self.line)), ("Size of the symbols", self.symbols),
                        ("Resolution", self.dpi), ("File types", types)):
            f.addRow(name, w)
        b = QPushButton("Reset to defaults")
        b.clicked.connect(self.reset)
        f.addRow("", b)
        left.addWidget(box)

        box = QGroupBox("Save in")
        h = QHBoxLayout(box)
        self.folder = QLineEdit(str(self.current.scan.path.parent / "Results"))
        self.folder.setMinimumWidth(320)
        b = QPushButton("Browse…")
        b.clicked.connect(self.browse)
        h.addWidget(self.folder, 1)
        h.addWidget(b)
        left.addWidget(box)
        left.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        ok = bb.addButton("Export", QDialogButtonBox.AcceptRole)
        ok.setDefault(True)
        ok.setObjectName("primary")
        bb.accepted.connect(self.go)
        bb.rejected.connect(self.reject)
        left.addWidget(bb)

        right = QGroupBox("Preview")
        rv = QVBoxLayout(right)
        self.which = QComboBox()
        self.which.addItem(pp.shorten(self.current.label, 60), "scan")
        for key, name in (("abs", "absorbance"), ("direct", "direct gap"), ("indirect", "indirect gap")):
            if any(e.family == "OPT" for e in entries):
                self.which.addItem(f"Comparison, {name}", key)
        for key in FAMILY:
            if any(e.family == key for e in entries):
                self.which.addItem(f"Comparison, {KINDS[key]}", key)
        self.which.setCurrentIndex(max(0, self.which.findData({"abs": "abs", "tauc": "direct", "PL": "PL", "RAMAN": "RAMAN", "FTIR": "FTIR"}.get(TABS[win.tabs.currentIndex()][0], "scan"))))
        self.which.currentIndexChanged.connect(lambda *_: self.preview())
        rv.addWidget(self.which)
        self.pic = QLabel(alignment=Qt.AlignCenter)
        self.pic.setMinimumSize(620, 420)
        self.pic.setStyleSheet("background:#E3E6EA")
        rv.addWidget(self.pic, 1)
        root.addWidget(right, 1)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.preview)
        self.preview()

    def style_(self):
        return pp.Style(self.width.value(), self.height_.value(), self.label.value(), self.tick.value(),
                        self.frame.value(), self.line.value(), self.dpi.value(), small=self.symbols.value() / 100, **self.win.colors())

    def reset(self):
        d = pp.Style()
        for w, v in ((self.width, d.width_mm), (self.height_, d.height_mm), (self.label, d.label_pt),
                     (self.tick, d.tick_pt), (self.frame, d.frame_lw), (self.line, d.line_lw), (self.symbols, 100), (self.dpi, d.dpi)):
            w.setValue(v)
        for k, c in self.fmt.items():
            c.setChecked(k == d.fmt)

    def items(self, part):
        """(legend items, looks) of the comparison"""
        group = [e for e in self.entries if e.family == (part if part in FAMILY else "OPT")]
        looks = self.win.looks(group)
        if part == "abs":
            both = [(e, k) for e, k in zip(group, looks) if pp.shows(e.result, self.win.views["abs"])]
            group, looks = [e for e, _ in both], [k for _, k in both]
        return self.win.legend_items(group), looks

    def compare(self, part, st):
        items, looks = self.items(part)
        return pp.compare_figure(items, st, self.win.views, part, looks) if items else None

    def preview(self):
        st, key, e = self.style_(), self.which.currentData(), self.current
        figs = [pp.part_figure(e.legend, e.result, st, self.win.views_for(e), p, e.mark) for p in self.win.scan_parts(e)] if key == "scan" else [self.compare(key, st)]
        if figs == [None]:
            self.pic.setText(NEED.get(self.win.views["abs"].y, ""))
            return
        # separate figures are shown next to each other with a gap, because they are separate files
        gap = 10
        w, h = figs[0].get_size_inches()
        dpi = min((600 - gap * (len(figs) - 1)) / (w * len(figs)), 400 / h)
        pics = []
        for fig in figs:
            canvas = FigureCanvasAgg(fig)
            fig.set_dpi(dpi)
            canvas.draw()
            buf = canvas.buffer_rgba()
            pics.append(QImage(bytes(buf), buf.shape[1], buf.shape[0], buf.shape[1] * 4,
                               QImage.Format_RGBA8888).copy())
        sheet = QPixmap(sum(p.width() for p in pics) + gap * (len(pics) - 1), pics[0].height())
        sheet.fill(Qt.transparent)
        painter, x0 = QPainter(sheet), 0
        for p in pics:
            painter.drawImage(x0, 0, p)
            x0 += p.width() + gap
        painter.end()
        self.pic.setPixmap(sheet)

    def browse(self):
        d = QFileDialog.getExistingDirectory(self, "Save in", str(Path(self.folder.text()).parent))
        if d:
            self.folder.setText(d)

    def go(self):
        st, win = self.style_(), self.win
        on = {k: c.isChecked() for k, c in self.checks.items()}
        formats = [k for k, c in self.fmt.items() if c.isChecked()]
        if not any(on.values()):
            QMessageBox.information(self, APP, "Tick at least one thing to save.")
            return
        if any(on[k] for k in ("each", "compare", "grid")) and not formats:
            QMessageBox.information(self, APP, "Tick at least one file type for the figures.")
            return
        out = Path(self.folder.text().strip())
        # unique, filesystem-safe names, also when two folders hold the same file name
        names, seen = [], set()
        for e in self.entries:
            base = re.sub(r'[<>:"/\\|?*]', "_", e.label)
            n, k = base, 2
            while n.lower() in seen:
                n, k = f"{base}_{k}", k + 1
            seen.add(n.lower())
            names.append(n)
        jobs = []                    # ([file names], function)
        slides = fx.Slides() if "pptx" in formats else None

        def data(name, fn):
            jobs.append(([name], lambda: fn(out / name)))

        def figure(name, title, make):
            files = [f"{name}.{x}" for x in formats if x != "pptx"]

            def job():
                pic = fx.Picture(make(), st.dpi)
                for f in files:
                    pic.save(out / f, f.rsplit(".", 1)[1])
                if slides:
                    slides.add(title, pic)
            jobs.append((files, job))

        if on["origin_xlsx"] or on["origin_txt"]:
            tables = fx.origin_tables(win.legend_items(self.entries))
            if on["origin_xlsx"]:
                data("Origin_data.xlsx", lambda p: fx.save_origin_xlsx(tables, p))
            if on["origin_txt"]:
                for sheet, columns in tables:
                    data(f"Origin_{sheet}.txt", lambda p, c=columns: fx.save_origin_txt(c, p))
        if on["results"]:
            found = {f: [(e.label, e.scan, e.result) for e in self.entries if e.family == f] for f in HOME}
            if found["OPT"]:
                data("Band_gaps.csv", lambda p: save_table(found["OPT"], win.options().base, p))
            for f in FAMILY:
                if found[f]:
                    data(f"{f.capitalize() if f == 'RAMAN' else f}_peaks.csv", lambda p, f=f: save_peaks(f, found[f], p))
        tail = {"spec": "spectrum", "PL": "PL", "RAMAN": "Raman", "FTIR": "FTIR", "abs": "absorbance", "direct": "Tauc_direct", "indirect": "Tauc_indirect", "both": "Tauc_both"}
        for n, e in zip(names, self.entries):
            if on["csv"]:
                data(f"{n}_spectrum.csv", lambda p, e=e: fx.save_csv(fx.scan_columns(e.label, e.result), p))
            if on["each"]:
                for part in win.scan_parts(e):
                    figure(f"{n}_{tail[part]}", e.legend, lambda e=e, part=part: pp.part_figure(e.legend, e.result, st, win.views_for(e), part, e.mark))
        if on["compare"]:
            for part in ("abs", "direct", "indirect", *FAMILY):
                if self.items(part)[0]:
                    figure(f"Compare_{tail[part]}", f"Comparison, {pp.PARTS.get(part) or KINDS[part]}", lambda part=part: self.compare(part, st))
        if on["grid"]:
            for part in ("abs", "direct", "indirect", *FAMILY):
                items = [(pp.shorten(e.legend, 44), e.result, e.mark) for e in self.entries if e.family == (part if part in FAMILY else "OPT")
                         and (part != "abs" or pp.shows(e.result, win.views["abs"]))]
                pages = [items[i:i + 12] for i in range(0, len(items), 12)]
                for i, page in enumerate(pages, 1):
                    more = f"_{i}" if len(pages) > 1 else ""
                    figure(f"All_{tail[part]}{more}", f"All measurements, {pp.PARTS.get(part) or KINDS[part]}{more.replace('_', ' ')}",
                           lambda page=page, part=part: pp.grid_figure(page, st, win.views, part))
        if slides and any(on[k] for k in ("each", "compare", "grid")):
            data("Figures.pptx", slides.save)

        files = [f for fs, _ in jobs for f in fs]
        exist = [f for f in files if (out / f).exists()]
        if exist and QMessageBox.question(
                self, APP, f"{len(exist)} file(s) with the same name are already in this folder, "
                f"for example {exist[0]}.\n\nReplace them?") != QMessageBox.Yes:
            return
        prog = QProgressDialog("Saving…", "Stop", 0, len(jobs), self)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(400)
        done = 0
        try:
            out.mkdir(parents=True, exist_ok=True)
            for i, (fs, job) in enumerate(jobs):
                prog.setLabelText(f"Saving {fs[0]}" if fs else "Drawing figures for PowerPoint")
                prog.setValue(i)
                QApplication.processEvents()
                if prog.wasCanceled():
                    break
                job()
                done += len(fs)
        except MemoryError:
            prog.close()
            QMessageBox.warning(self, APP, f"Saved {done} of {len(files)} files, then ran out of memory.\n\n"
                                "Choose a lower resolution or tick fewer measurements.")
            return
        except (OSError, ValueError, ImportError) as err:
            prog.close()
            QMessageBox.warning(self, APP, f"Saved {done} of {len(files)} files, then stopped:\n\n{err}\n\n"
                                "If the file is open in Excel or another program, close it and try again.")
            return
        prog.setValue(len(jobs))
        for k in ("width_mm", "height_mm", "label_pt", "tick_pt", "frame_lw", "line_lw", "dpi"):
            self.win.settings.setValue(f"style/{k}", getattr(st, k))
        self.win.settings.setValue("style/symbols", self.symbols.value())
        self.win.settings.setValue("style/formats", ",".join(formats))
        self.win.exported(out, done)
        self.accept()



class Main(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.net = None                       # connection for the update check, made when needed
        self.settings = settings or QSettings(APP, APP)
        self.entries: list[Entry] = []
        self.busy = False
        self.axis = {}              # axis name: pp.Axis, only the ones changed by the user
        self.marks = read_marks(self.settings.value("marks", ""))       # kind of plot: pp.Mark, only the ones changed by the user
        try:
            self.user_palettes = json.loads(self.settings.value("palettes", "") or "{}")
            ColorPopup.recent = json.loads(self.settings.value("recent", "") or "[]")
            saved = json.loads(self.settings.value("views", "") or "{}")
            for n, v in json.loads(self.settings.value("axes", "") or "{}").items():
                self.axis[n] = pp.Axis(None, None, None, *v)
        except (ValueError, TypeError, AttributeError):
            self.user_palettes, saved = {}, {}
        self.smooth = Smoothing()
        self.panels = {}
        self.spans = []                       # selectors for the fit range in the visible Tauc plots
        self.views = {}
        for key, view in FIRST_VIEWS.items():
            known = {k: v for k, v in (saved.get(key) or {}).items() if k in VIEW_KEYS and type(v) in (type(getattr(view, k)), int, float)}
            self.views[key] = replace(view, **known)
        self.setWindowTitle(f"{APP} {VERSION}")
        self.setAcceptDrops(True)
        self.setWindowIcon(QIcon(str(HERE / "photonview.ico")))
        room = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1480, room.width() - 20), min(860, room.height() - 50))

        # ---- left: files, fit range, thickness
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(10, 10, 6, 10)
        row = QHBoxLayout()
        b_open = QPushButton("Open files…")
        b_open.clicked.connect(self.open_dialog)
        self.b_remove = QPushButton("Remove")
        self.b_remove.setToolTip("Take the selected rows off the list. The files themselves are not touched.")
        self.b_remove.clicked.connect(self.remove)
        self.b_export = QPushButton("Export…")
        self.b_export.setObjectName("primary")
        self.b_export.clicked.connect(self.export)
        self.b_origin = QPushButton("Open in Origin")
        self.b_origin.setToolTip("Draw the visible plot in Origin, with its data in a workbook.\nNeeds Origin 2021 or later on this computer.")
        self.b_origin.clicked.connect(self.open_in_origin)
        self.origin = None                    # the helper while it works
        self.origin_log = ""
        row.addWidget(b_open)
        row.addWidget(self.b_remove)
        row.addStretch(1)
        row.addWidget(self.b_origin)
        row.addWidget(self.b_export)
        lv.addLayout(row)

        self.files = QTableWidget(0, 6)
        self.files.setWordWrap(False)
        self.files.setHorizontalHeaderLabels(["Measurement", "Type", "Thickness\n(nm)", "Range", "Status", "Color"])
        self.files.verticalHeader().hide()
        self.files.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.files.setAlternatingRowColors(True)
        self.files.setTextElideMode(Qt.ElideMiddle)
        hh = self.files.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Interactive)
        self.files.setColumnWidth(0, 165)
        for c in (1, 2, 3, 4):
            hh.setSectionResizeMode(c, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.Fixed)
        self.files.setColumnWidth(5, 48)
        hh.moveSection(5, 1)            # shown next to the name
        self.files.setIconSize(QSize(28, 14))
        self.files.cellClicked.connect(lambda r, c: self.color_menu([r], r) if c == 5 else None)
        self.files.setContextMenuPolicy(Qt.CustomContextMenu)
        self.files.customContextMenuRequested.connect(self.row_menu)
        self.files.itemChanged.connect(self.cell_edited)
        self.files.itemSelectionChanged.connect(self.selection_changed)
        lv.addWidget(self.files, 1)

        def button(text, fn, tip=""):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda *_: fn())
            return b

        box = self.thick_box = QGroupBox("Film thickness")
        g = QGridLayout(box)
        self.thick = QLineEdit(placeholderText="Optional, for example 200")
        self.thick.setToolTip("With the thickness, PhotonView calculates the absorption coefficient α in cm⁻¹ and plots (αhν)².\n"
                              "Without it, it plots (Ahν)². The gap is the same, because the thickness only changes the height of the curve.\n"
                              "You can also type it into the column “Thickness” of the list.")
        self.thick.returnPressed.connect(lambda: self.apply_thickness(False))
        g.addWidget(self.thick, 0, 0)
        g.addWidget(QLabel("nm"), 0, 1)
        g.addWidget(button("Apply to selected", lambda: self.apply_thickness(False)), 0, 2)
        g.addWidget(button("Apply to all", lambda: self.apply_thickness(True)), 0, 3)
        lv.addWidget(box)

        self.box = QGroupBox("Tauc fit")
        g = QGridLayout(self.box)
        self.range = {}
        for i, name in enumerate(("direct", "indirect")):
            pair = []
            for k, word in enumerate(("start", "end")):
                w = QDoubleSpinBox(decimals=2, minimum=0, maximum=20, singleStep=0.05, suffix=" eV")
                w.setSpecialValueText("Auto")
                w.setKeyboardTracking(False)
                w.setToolTip(f"{word.capitalize()} of the {name} fit range of the selected measurement.\nEasier: drag over the straight part of the curve in the Scan tab.")
                w.valueChanged.connect(lambda *_, name=name: self.range_edited(name))
                g.addWidget(w, i, 1 + 2 * k)
                pair.append(w)
            g.addWidget(QLabel(f"{pp.NAMES[name]}, from"), i, 0)
            g.addWidget(QLabel("to"), i, 2)
            self.range[name] = pair
        self.base = QComboBox()
        for key, text in BASES.items():
            self.base.addItem(text, key)
        self.base.setToolTip("For samples that absorb, scatter or reflect below the edge. It applies to all measurements,\n"
                             "so that their gaps can be compared.")
        self.base.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.base.setCurrentIndex(max(0, self.base.findData(self.settings.value("base", "none"))))
        self.base.currentIndexChanged.connect(self.recalculate)
        g.addWidget(QLabel("Baseline"), 2, 0)
        g.addWidget(self.base, 2, 1, 1, 3)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(3, 1)
        h = QHBoxLayout()
        self.b_auto = button("Automatic range", self.reset_ranges, "Let PhotonView choose the fit range of the selected measurements again")
        self.b_all = button("Same range for all", self.same_ranges, "Use the fit range of this measurement for all measurements in the list")
        for b in (self.b_auto, self.b_all, button("Smoothing…", lambda: self.panel(SmoothPanel))):
            h.addWidget(b)
        h.addStretch(1)
        g.addLayout(h, 3, 0, 1, 4)
        lv.addWidget(self.box)

        self.peak_box = QGroupBox("Peaks")
        h = QHBoxLayout(self.peak_box)
        self.peak = QDoubleSpinBox(decimals=1, minimum=0.1, maximum=90, singleStep=1, suffix=" % of the highest")
        self.peak.setKeyboardTracking(False)
        self.peak.setValue(to_number(self.settings.value("peak", 3)) or 3)
        self.peak.setToolTip("Lower: weaker peaks are found too. A peak must always stand out from the noise.")
        self.peak.valueChanged.connect(self.recalculate)
        h.addWidget(QLabel("Smallest peak"))
        h.addWidget(self.peak)
        h.addWidget(button("Smoothing…", lambda: self.panel(SmoothPanel)))
        h.addStretch(1)
        lv.addWidget(self.peak_box)
        self.hidden_on = QLabel(wordWrap=True)                        # settings that are not visible here but change the results
        self.hidden_on.setStyleSheet("color:#8A5A00")
        lv.addWidget(self.hidden_on)

        # ---- right: plots over results
        self.show_scan, self.show_tauc = QComboBox(), QComboBox()
        for w, items in ((self.show_scan, SHOW_SCAN), (self.show_tauc, SHOW_TAUC)):
            for name, key in items:
                w.addItem(name, key)
            w.setToolTip("Which plots to show")
        self.show_scan.setCurrentIndex(max(0, self.show_scan.findData(self.settings.value("show_scan", ""))))
        self.show_tauc.setCurrentIndex(max(0, self.show_tauc.findData(self.settings.value("show_tauc", ""))))
        self.y_axis, self.scale, self.x_axis = QComboBox(), QComboBox(), QComboBox()
        self.y_axis.setToolTip("What the y axis of the absorbance plot shows")
        self.x_axis.setToolTip("What the x axis of the absorbance plot shows")
        self.scale.setToolTip("Scale of the y axis of the absorbance plot")
        self.y_ir = QComboBox()
        self.y_ir.setToolTip("What the y axis of the FTIR plot shows")
        self.y_ir.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        for w, items, v in ((self.y_ir, IR_AXES, self.views["FTIR"].y), (self.y_axis, Y_AXES, self.views["abs"].y), (self.scale, SCALES, self.views["abs"].scale), (self.x_axis, X_AXES, self.views["abs"].x)):
            for name, key in items:
                w.addItem(name, key)
            w.setCurrentIndex(max(0, w.findData(v)))
        for w in (self.show_scan, self.show_tauc, self.y_axis, self.scale, self.x_axis):
            w.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.norm = QCheckBox("Normalize")
        self.norm.setToolTip("Absorbance: divide every curve by its highest value.\nTauc plot: give every straight line the same height, so that the edges can be compared.")
        self.offset = QDoubleSpinBox(decimals=2, minimum=0, maximum=20, singleStep=0.1)
        self.offset.setSpecialValueText("None")
        self.offset.setToolTip("Distance between the curves: decades on a log scale, full heights on a linear one")
        self.offset.setKeyboardTracking(False)
        self.offset_label = QLabel("Offset")
        self.fit_on = QCheckBox("Fit")
        self.fit_on.setToolTip("Show the straight line that gives the gap")
        self.tags = QCheckBox("Peak labels")
        self.tags.setToolTip("Write the position at every peak")
        self.labels = QCheckBox("Gap values")
        self.labels.setToolTip("Write the gap into the plot, or into the legend when several curves are compared")
        self.fit_on.setChecked(self.views["tauc"].fit)
        self.labels.setChecked(self.views["tauc"].labels)
        self.tabs = QTabWidget()
        self.plots = {}
        for key, name in TABS:
            self.plots[key] = Plot()
            self.tabs.addTab(self.plots[key], name)
        self.tabs.currentChanged.connect(self.tab_changed)
        self.fit = QTimer(self, singleShot=True, interval=150)
        self.fit.timeout.connect(lambda: TABS[self.tabs.currentIndex()][0] != "all" and self.refresh_plot())
        for key in ("scan", *COMPARE):
            self.plots[key].canvas.mpl_connect("resize_event", lambda *_: self.fit.start())
        corner = QWidget()
        ch = QHBoxLayout(corner)
        ch.setContentsMargins(0, 2, 6, 2)
        row2 = QWidget()
        ch2 = QHBoxLayout(row2)
        ch2.setContentsMargins(0, 0, 6, 2)
        ch2.addStretch(1)
        for w in (self.show_scan, self.show_tauc):
            ch.addWidget(w)
        self.pal = QComboBox()
        self.pal.setIconSize(QSize(76, 16))
        self.pal.setFixedWidth(230)
        self.pal.view().setMinimumWidth(220)
        self.pal.setMaxVisibleItems(32)
        self.pal.setToolTip("Colors for the curves in this plot, in the order of the file list.\n"
                            "To color one curve yourself, click its color in the file list.")
        self.spread = QCheckBox("Spread")
        self.spread.setToolTip("On: space the colors evenly over the whole palette (good for a series, e.g. composition).\n"
                               "Off: take the colors one after the other.")
        self.reverse = QCheckBox("Reverse")
        self.c_data = ColorButton(self, "data_color", "Data", "Color of the measured curve")
        self.c_fit = ColorButton(self, "fit_color", "Fit", "Color of the straight line, and of the indirect curve when both are in one plot")
        for w in (self.y_axis, self.y_ir, self.scale, self.x_axis, self.norm, self.offset_label, self.offset, self.fit_on, self.labels, self.tags):
            ch2.addWidget(w)
        self.fill_palettes(self.settings.value("palette", "Default"))
        self.spread.setChecked(self.settings.value("spread", "false") in (True, "true"))
        self.reverse.setChecked(self.settings.value("reverse", "false") in (True, "true"))
        self.pal.activated.connect(self.palette_chosen)
        for w in (self.spread, self.reverse):
            w.toggled.connect(self.colors_changed)
        self.controls, self.controls2 = corner, row2        # moved into the visible tab
        self.graph = GraphDialog(self)                      # takes the fields for the colors
        for p in self.plots.values():
            p.bar.properties.connect(self.open_graph)
        for w in (self.y_axis, self.y_ir, self.scale, self.x_axis, self.show_scan, self.show_tauc):
            w.currentIndexChanged.connect(self.view_changed)
        for w in (self.norm, self.fit_on, self.labels, self.tags):
            w.toggled.connect(self.view_changed)
        self.offset.valueChanged.connect(self.view_changed)

        bottom = QWidget()
        bv = QVBoxLayout(bottom)
        bv.setContentsMargins(0, 4, 0, 0)
        self.note = QLabel(wordWrap=True, textInteractionFlags=Qt.TextSelectableByMouse)
        self.note.setObjectName("note")
        bv.addWidget(self.note)
        self.table = ResultsTable(0, 1)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        bv.addWidget(self.table, 1)
        cr = QHBoxLayout()
        b = QPushButton("Copy table")
        b.setToolTip("Copy all results, ready to paste into Origin or Excel.")
        b.clicked.connect(lambda: (self.table.copy(True), self.statusBar().showMessage("Results copied", 4000)))
        self.hint = QLabel("Drag over the straight part of a Tauc curve to set the fit range yourself.")
        self.hint.setStyleSheet("color:#5B6470")
        cr.addWidget(self.hint)
        cr.addStretch(1)
        cr.addWidget(b)
        bv.addLayout(cr)

        vs = QSplitter(Qt.Vertical)
        vs.addWidget(self.tabs)
        vs.addWidget(bottom)
        vs.setSizes([590, 240])
        vs.setCollapsible(0, False)
        hs = QSplitter()
        hs.addWidget(left)
        hs.addWidget(vs)
        hs.setSizes([530, 950])
        hs.setStretchFactor(1, 1)
        hs.setCollapsible(0, False)
        self.setCentralWidget(hs)
        act = QAction(self, shortcut=QKeySequence.Delete)
        act.setShortcutContext(Qt.WidgetShortcut)
        act.triggered.connect(self.remove)
        self.files.addAction(act)
        self.statusBar()
        self.build_menus()
        self.rebuild()

    # ---- menus ----------------------------------------------------------
    def build_menus(self):
        # the green strip sits above the menus
        bar = QMenuBar()
        self.strip = TitleStrip(self.windowIcon())
        top = QWidget()
        v = QVBoxLayout(top)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(self.strip)
        v.addWidget(bar)
        self.setMenuWidget(top)

        def add(menu, text, fn, key=None, tip=""):
            a = menu.addAction(text)
            a.triggered.connect(lambda *_: fn())
            if key:
                a.setShortcut(key)
            a.setStatusTip(tip)
            return a
        m = bar.addMenu("&File")
        self.a_export = add(m, "&Export…", self.export, QKeySequence.Save, "Figures, data for Origin, PowerPoint, results table")
        self.a_origin = add(m, "Open in &Origin", self.open_in_origin, "Ctrl+Shift+G", "The visible plot as a graph in Origin, with its data in a workbook")
        m.addSeparator()
        self.a_remove = add(m, "&Remove selected from list", self.remove, None, "The files themselves are not touched")
        self.a_clear = add(m, "Remove &all from list", self.remove_all, None, "The files themselves are not touched")
        m.addSeparator()
        add(m, "E&xit", self.close, QKeySequence.Quit)

        m = bar.addMenu("&Import")
        add(m, "&Files…", self.open_dialog, QKeySequence.Open, "UV-Vis, reflectance, photoluminescence, Raman and FTIR, from any spectrometer that saves text or Excel")
        add(m, "F&older…", self.open_folder, "Ctrl+Shift+O", "All measurement files in one folder")
        self.m_recent = m.addMenu("&Recent files")
        self.m_recent.aboutToShow.connect(self.fill_recent)
        m = bar.addMenu("&Edit")
        self.a_copy = add(m, "Copy results &table", lambda: self.table.copy(True), "Ctrl+Shift+C", "Ready to paste into Origin or Excel")
        self.a_copyplot = add(m, "Copy &plot as picture", self.copy_plot, "Ctrl+Shift+P", "The visible plot, at 300 dpi")
        m.addSeparator()
        self.a_legend = add(m, "&Legend text…", lambda: self.edit_legend(self.selected()[0]))
        self.a_color = add(m, "&Color of selected…", lambda: self.color_menu(self.selected(), self.selected()[0]))
        add(m, "All colors from pale&tte", self.reset_colors)

        m = bar.addMenu("&View")
        group = QActionGroup(self)
        self.a_tabs = []
        for i in range(self.tabs.count()):
            a = add(m, self.tabs.tabText(i), lambda i=i: self.tabs.setCurrentIndex(i), f"Ctrl+{i + 1}")
            a.setCheckable(True)
            group.addAction(a)
            self.a_tabs.append(a)
        self.tabs.currentChanged.connect(lambda i: self.a_tabs[i].setChecked(True))
        self.a_tabs[self.tabs.currentIndex()].setChecked(True)
        m.addSeparator()
        self.a_graph = add(m, "&Graph properties…", self.open_graph, "Ctrl+G", "Line, scatter or line + symbol, the symbols and their size, colors and axes")
        self.a_axes = add(m, "&Axes…", self.open_axes, "Ctrl+Shift+A", "Titles, ranges and ticks")
        add(m, "All axes a&utomatic", self.reset_axes)
        add(m, "Reset &zoom", lambda: self.visible_plot().bar.home(), "Ctrl+0")

        m = bar.addMenu("&Analysis")
        self.a_auto_range = add(m, "&Automatic fit range", self.reset_ranges, "Ctrl+B", "Let PhotonView choose the fit range of the selected measurements again")
        self.a_same = add(m, "Same fit range for a&ll", self.same_ranges, None, "Use the fit range of the selected measurement for all")
        m.addSeparator()
        add(m, "&Smoothing…", lambda: self.panel(SmoothPanel), "Ctrl+M", "Moving average, Savitzky-Golay or Gauss")

        m = bar.addMenu("&Tools")
        add(m, "&Calculator…", self.open_calculator, "Ctrl+K", "Wavelength, energy and wavenumber; absorbance and transmittance; absorption coefficient")
        self.a_header = add(m, "File &header…", lambda: HeaderDialog(self, self.current()).exec(), "Ctrl+I",
                            "All settings and values the spectrometer wrote in the selected file")

        m = bar.addMenu("&Settings")
        add(m, "&Type of measurement…", lambda: self.panel(KindPanel), "Ctrl+T", "If PhotonView took a file for the wrong type")
        add(m, "My &palettes…", self.edit_palettes)
        m.addSeparator()
        add(m, "&Reset all settings…", self.reset_settings)

        m = bar.addMenu("&Help")
        add(m, "User &manual (PDF)", self.open_manual, None, "Step by step, with pictures. For reading and printing")
        add(m, "&User guide", lambda: self.open_guide(), QKeySequence.HelpContents)
        add(m, "How the &values are calculated", lambda: self.open_guide("Calculations"))
        add(m, "Which &files can be opened", lambda: self.open_guide("Files"))
        add(m, "&Keyboard shortcuts", self.show_shortcuts)
        m.addSeparator()
        self.a_update = add(m, "&Check for updates…", self.check_updates)
        self.a_auto = add(m, "Check for updates at the &start", self.set_auto_update, None, "Once a day. Sends nothing about you or your measurements")
        self.a_auto.setCheckable(True)
        self.a_auto.setChecked(self.settings.value("auto_update", "true") in (True, "true"))
        add(m, "&Report a problem", lambda: QDesktopServices.openUrl(QUrl(f"{SOURCE}/issues")))
        self.a_origin_log = add(m, "Details of the last plot in &Origin…", self.show_origin_log, None, "What PhotonView asked Origin to do. Useful when a plot looks wrong")
        self.a_origin_log.setEnabled(False)
        add(m, "&Licenses", self.show_licenses)
        add(m, f"&About {APP}", self.about)
        self.menus = bar

    def show_title(self):
        """File, folder and program name, in the window title and in the green strip."""
        cur = self.current()
        name = f"{APP} {VERSION} {'64' if sys.maxsize > 2 ** 32 else '32'}-bit"
        if cur is not None:
            name = f"{cur.scan.path.name} - {cur.scan.path.parent} - {name}"
        self.setWindowTitle(name)
        self.strip.set_text(name)

    def showEvent(self, e):
        super().showEvent(e)
        # Windows 11 can color the title bar itself, so a second strip is not needed there
        self.strip.setVisible(not color_title_bar(self, STRIP, "#FFFFFF"))

    def sync_menus(self):
        self.show_title()
        cur = self.current()
        for a in (self.a_remove, self.a_legend, self.a_color, self.a_header):
            a.setEnabled(cur is not None)
        for w in (self.a_auto_range, self.b_auto):
            w.setEnabled(any(self.entries[i].ranges for i in self.selected()))
        for w in (self.a_same, self.b_all):
            w.setEnabled(bool(cur is not None and cur.result) and cur.family == "OPT" and len(self.entries) > 1)
        self.a_export.setEnabled(self.b_export.isEnabled())
        self.a_clear.setEnabled(bool(self.entries))
        self.a_copy.setEnabled(self.table.rowCount() > 0)

    def open_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Import a folder", self.settings.value("dir", ""))
        if d:
            files = sorted(p for p in Path(d).iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED)
            if not files:
                QMessageBox.information(self, APP, "No measurement files were found in this folder.")
            self.add_files(files, folder=True)

    def recent_files(self):
        try:
            return [p for p in json.loads(self.settings.value("recent_files", "") or "[]") if isinstance(p, str)]
        except ValueError:
            return []

    def fill_recent(self):
        self.m_recent.clear()
        files = self.recent_files()
        for i, p in enumerate(files, 1):
            a = self.m_recent.addAction(f"&{i % 10}  {Path(p).name}")
            a.setStatusTip(p)
            a.setToolTip(p)
            a.setEnabled(Path(p).exists())
            a.triggered.connect(lambda *_, p=p: self.add_files([p]))
        if files:
            self.m_recent.addSeparator()
            self.m_recent.addAction("Clear this list").triggered.connect(lambda *_: self.settings.remove("recent_files"))
        else:
            self.m_recent.addAction("No recent files").setEnabled(False)

    def remove_all(self):
        self.entries = []
        self.rebuild()

    def copy_plot(self):
        pic = fx.Picture(self.visible_plot().fig, 300).pixels()
        img = QImage(pic.tobytes(), pic.width, pic.height, pic.width * 3, QImage.Format_RGB888).copy()
        self.visible_plot().canvas.draw_idle()
        QApplication.clipboard().setImage(img)
        self.statusBar().showMessage("Plot copied", 4000)

    def reset_axes(self):
        self.axis = {}
        self.save_axes()
        self.graph.axes.shown = None
        self.refresh_plot()

    def open_calculator(self):
        self.calculator = Calculator(self, self.current())
        self.calculator.show()

    def open_guide(self, heading=None):
        self.guide = GuideDialog(self)
        self.guide.show()
        if heading:
            QTimer.singleShot(0, lambda: self.guide.go_to(heading))

    def show_licenses(self):
        self.licenses = GuideDialog(self, "Licenses", ("LICENSE", "THIRD_PARTY_NOTICES.txt"))
        self.licenses.show()

    def shortcuts(self):
        out = []
        for m in self.menus.actions():
            for a in m.menu().actions():
                if not a.shortcut().isEmpty():
                    out.append((a.shortcut().toString(QKeySequence.NativeText), a.text().replace("&", "").rstrip("…")))
        return out + [("Delete", "Remove selected from list (when the list is active)"), ("Ctrl+C", "Copy selected cells of a table")]

    def show_shortcuts(self):
        rows = "".join(f"<tr><td style='padding:3px 18px 3px 0'><b>{k}</b></td><td>{t}</td></tr>" for k, t in self.shortcuts())
        box = QMessageBox(QMessageBox.NoIcon, "Keyboard shortcuts", f"<table>{rows}</table>", QMessageBox.Close, self)
        box.exec()

    def about_text(self):
        import PySide6
        return (f"<h2 style='margin-bottom:0'>{APP}</h2><p style='margin-top:2px'>Version {VERSION}</p>"
                "<p>Absorbance, Kubelka–Munk and Tauc plots with direct and indirect band gaps, from UV-Vis-NIR spectra measured as absorbance, "
                "transmittance or diffuse reflectance (DRS). Photoluminescence, Raman and FTIR spectra with peak positions and widths.</p>"
                "<p>Developed by <b>Shahbaz Afzal</b>, PhD student in Professor Changjian LI’s group, Department of Materials Science "
                "and Engineering, Southern University of Science and Technology (SUSTech), Shenzhen, China</p>"
                f"<p>{COPYRIGHT}</p>"
                f"<p>Free software under the GNU GPL, version 3. It comes with no warranty. "
                f"<a href='{SOURCE}'>Source code</a></p>"
                f"<p style='color:#5B6470'>Python {sys.version.split()[0]}, Qt for Python {PySide6.__version__}, "
                f"Matplotlib {matplotlib.__version__}<br>Independent software, not a product of any maker of spectrometers.</p>"
                f"<p>Website: <a href='{WEBSITE}'>{WEBSITE}</a><br>"
                f"Email: <a href='mailto:{EMAIL}?subject={APP}%20{VERSION}'>{EMAIL}</a></p>")

    def ask_github(self):
        """The list of releases. Sends nothing about the user"""
        if self.net is None:
            QNetworkProxyFactory.setUseSystemConfiguration(True)
            self.net = QNetworkAccessManager(self)
        request = QNetworkRequest(QUrl(RELEASES))
        request.setHeader(QNetworkRequest.UserAgentHeader, APP)
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setTransferTimeout(20000)
        return self.net.get(request)

    def set_auto_update(self, *_):
        self.settings.setValue("auto_update", self.a_auto.isChecked())

    def look_for_update(self):
        """At the start, once a day: a window appears only if there is a newer version. Without internet nothing happens."""
        today = time.strftime("%Y-%m-%d")
        if not self.a_auto.isChecked() or self.settings.value("update_day", "") == today:
            return
        reply = self.ask_github()

        def done():
            reply.deleteLater()
            if reply.error() != QNetworkReply.NoError:
                return                                    # tried again at the next start
            try:
                new = newer_version(json.loads(bytes(reply.readAll())))
            except (ValueError, KeyError, TypeError, AttributeError):
                return
            self.settings.setValue("update_day", today)
            if new and new[0] != self.settings.value("update_skip", ""):
                self.offer_update(*new)
        reply.finished.connect(done)

    def offer_update(self, tag, url):
        box = QMessageBox(self)
        box.setWindowTitle(f"{APP} update")
        box.setIconPixmap(self.windowIcon().pixmap(48, 48))
        box.setText(f"<b>{APP} {tag.lstrip('v')} is available. Update now?</b>")
        box.setInformativeText(f"You have version {VERSION}. If you choose Yes, your browser downloads the new version. "
                               + ("Then close PhotonView and open the downloaded file. It replaces the old version, and your settings are kept."
                                  if url.endswith("_Setup.exe") else "Your settings are kept."))
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        box.setDefaultButton(QMessageBox.Yes)
        never = QCheckBox("Do not ask again for this version")
        box.setCheckBox(never)
        answer = box.exec()
        if answer == QMessageBox.Yes:
            QDesktopServices.openUrl(QUrl(url))
        elif never.isChecked():
            self.settings.setValue("update_skip", tag)

    def check_updates(self):
        """Help → Check for updates"""
        self.a_update.setEnabled(False)
        reply = self.ask_github()
        wait = QProgressDialog("Checking for updates…", "Cancel", 0, 0, self)
        wait.setWindowTitle(APP)
        wait.setWindowModality(Qt.WindowModal)
        wait.setMinimumDuration(400)
        wait.setValue(0)                        # starts the clock for showing it
        stopped = []
        wait.canceled.connect(lambda: (stopped.append(True), reply.abort()))
        reply.finished.connect(lambda: self.updates_checked(reply, wait, stopped))

    def updates_checked(self, reply, wait, stopped):
        self.a_update.setEnabled(True)
        wait.blockSignals(True)                 # closing it must not count as Cancel
        wait.close()
        wait.deleteLater()
        reply.deleteLater()
        if stopped:
            return
        page = f"{SOURCE}/releases"
        try:
            if reply.error() != QNetworkReply.NoError:
                raise ValueError(reply.errorString())
            data = json.loads(bytes(reply.readAll()))
            tag, new = newest_release(data), newer_version(data)
        except (ValueError, KeyError, TypeError, AttributeError):
            self.update_box("Could not check for updates.", "GitHub did not answer. Check your internet connection and try "
                            "again, or look at the releases page yourself.", "Open releases page", page)
            return
        if new:
            self.offer_update(*new)
        elif tag and version_key(tag) > version_key(VERSION):                  # published, but the files are still being built
            self.update_box(f"{APP} {tag.lstrip('v')} is available.", f"You have version {VERSION}. Download the new Setup file, "
                            f"close {APP} and run it. Your settings are kept.", "Open download page", f"{page}/tag/{tag}")
        else:
            self.update_box(f"{APP} is up to date.", f"You have version {VERSION}.")

    def update_box(self, title, text, button=None, url=None):
        box = QMessageBox(self)
        box.setWindowTitle("Check for updates")
        box.setIconPixmap(self.windowIcon().pixmap(48, 48))
        box.setText(f"<b>{title}</b>")
        box.setInformativeText(text)
        go = box.addButton(button, QMessageBox.AcceptRole) if button else None
        box.addButton(QMessageBox.Close)
        box.exec()
        if go is not None and box.clickedButton() is go:
            QDesktopServices.openUrl(QUrl(url))

    def about(self):
        box = QMessageBox(self)
        box.setWindowTitle(f"About {APP}")
        box.setIconPixmap(self.windowIcon().pixmap(72, 72))
        box.setTextFormat(Qt.RichText)
        box.setText(self.about_text())
        box.setStandardButtons(QMessageBox.Close)
        box.exec()

    def open_manual(self):
        """Opens a copy, because the files of the portable program are deleted when it closes."""
        copy = Path(tempfile.gettempdir()) / f"{APP}_{VERSION}_Manual.pdf"
        try:
            shutil.copyfile(HERE / MANUAL, copy)
        except OSError:                       # still open in the PDF reader from the last time
            pass
        if not copy.exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(copy))):
            QMessageBox.information(self, APP, "The manual could not be opened. Is a PDF reader installed?\n\nThe same topics are in Help → User guide.")

    def panel(self, cls):
        """Open one of the small windows"""
        if cls not in self.panels:
            self.panels[cls] = cls(self)
        self.panels[cls].open()

    def save_axes(self):
        """Titles and ticks are kept for the next time, ranges are not"""
        keep = {n: [a.minor, a.title, a.major_dir, a.minor_dir] for n, a in self.axis.items() if a.look() != pp.Axis()}
        self.settings.setValue("axes", json.dumps(keep))

    def reset_settings(self):
        if QMessageBox.question(self, APP, "Reset colors, axes, plot and figure settings and the recent file list to the "
                                "defaults, and delete your own palettes?\n\nThe open measurements stay. "
                                "This cannot be undone.") != QMessageBox.Yes:
            return
        self.settings.clear()
        self.user_palettes, self.axis, ColorPopup.recent, self.smooth, self.marks = {}, {}, [], Smoothing(), {}
        for e in self.entries:
            e.mark = {}
        self.busy = True
        self.views = {k: replace(v) for k, v in FIRST_VIEWS.items()}
        a, t = self.views["abs"], self.views["tauc"]
        for w, v in ((self.y_axis, a.y), (self.scale, a.scale), (self.x_axis, a.x), (self.base, "none")):
            w.setCurrentIndex(w.findData(v))
        for w in (self.show_scan, self.show_tauc):
            w.setCurrentIndex(0)
        self.fit_on.setChecked(t.fit)
        self.labels.setChecked(t.labels)
        self.peak.setValue(3)
        self.busy = False
        for b in (self.c_data, self.c_fit):
            b.set(None)
        self.fill_palettes("Default")
        self.spread.setChecked(False)
        self.reverse.setChecked(False)
        self.reset_colors()
        self.recalculate()

    # ---- colors ---------------------------------------------------------
    def palette_now(self):
        name = self.pal.currentData() or "Default"
        return name, self.user_palettes.get(name) or fc.PALETTES.get(name) or fc.PALETTES["Default"]

    def fill_palettes(self, select):
        self.pal.clear()
        for k, v in fc.PALETTES.items():
            self.pal.addItem(strip_icon(v), k, k)
        if self.user_palettes:
            self.pal.insertSeparator(self.pal.count())
        for k, v in self.user_palettes.items():
            self.pal.addItem(strip_icon(v), k, k)
        self.pal.insertSeparator(self.pal.count())
        self.pal.addItem("My palettes…", None)
        self.pal.setCurrentIndex(max(0, self.pal.findData(select)))
        self.pal_last = self.pal.currentData()

    def palette_chosen(self, *_):
        name = self.pal.currentData()
        if name is None:                      # "My palettes…"
            self.pal.setCurrentIndex(max(0, self.pal.findData(self.pal_last)))
            if not self.edit_palettes(False):
                return
        if self.pal.currentData() != self.pal_last or name is None:
            self.pal_last = self.pal.currentData()
            self.spread.blockSignals(True)
            self.spread.setChecked(self.pal_last in fc.GRADIENTS)
            self.spread.blockSignals(False)
        self.colors_changed()

    def edit_palettes(self, apply=True):
        d = PaletteDialog(self)
        if d.exec() != QDialog.Accepted:
            return False
        self.user_palettes = d.palettes
        self.settings.setValue("palettes", json.dumps(d.palettes))
        last = self.pal_last
        self.fill_palettes(d.last if d.last else last)
        if apply:                             # from the menu
            self.spread.setChecked(self.pal_last in fc.GRADIENTS)
            self.colors_changed()
        return True

    def colors_changed(self, *_):
        self.settings.setValue("palette", self.pal_last)
        self.settings.setValue("spread", self.spread.isChecked())
        self.settings.setValue("reverse", self.reverse.isChecked())
        self.refresh_view()

    def colors(self):
        """Colors and axis settings, as arguments for pp.Style."""
        return {b.field: b.color for b in (self.c_data, self.c_fit)} | {"axes": self.axis, "marks": self.marks}

    def visible_plot(self):
        return list(self.plots.values())[self.tabs.currentIndex()]

    def open_graph(self, entry=None):
        """The window Graph properties. entry: show the settings of this file"""
        self.graph.present(0, entry)

    def open_axes(self):
        self.graph.present(2)

    def files_of(self, kind):
        """The files in the visible plot that are drawn as this kind of plot, see pp.MARKS"""
        tab, cur = TABS[self.tabs.currentIndex()][0], self.current()
        files = [cur] if tab == "scan" and cur is not None and cur.result else [] if tab == "scan" else self.active()
        return [e for e in files if (e.family if e.family in FAMILY else kind if kind in ("abs", "tauc") else "") == kind
                and (tab != "abs" or pp.shows(e.result, self.views["abs"]))]

    def marks_changed(self):
        """Lines and symbols: keep them for the next start and draw again"""
        usual = {k: asdict(pp.MARKS[k]) for k in self.marks}
        self.marks = {k: m for k, m in self.marks.items() if m != pp.MARKS[k]}
        self.settings.setValue("marks", json.dumps({k: {f: v for f, v in asdict(m).items() if v != usual[k][f]} for k, m in self.marks.items()}))
        self.refresh_plot()

    def looks(self, group):
        """(color, line style, line and symbol of this file alone) of every curve in the comparison"""
        auto = fc.curve_colors(self.palette_now()[1], len(group), self.spread.isChecked(), self.reverse.isChecked())
        return [(*((e.color, "-") if e.color else a), e.mark) for e, a in zip(group, auto)]

    @staticmethod
    def legend_items(group):
        """[(legend text, result), ...] of the comparison. A beginning that all names share is left out."""
        names = [e.label for e in group]
        if len(group) > 1:
            k = min(map(len, names))
            while k and (len({n[:k] for n in names}) > 1 or names[0][k - 1] not in "_- .:"):
                k -= 1
            if all(len(n) > k for n in names):
                names = [n[k:] for n in names]
        return [(e.legend_text or pp.shorten(n, 44), e.result) for e, n in zip(group, names)]

    def edit_legend(self, row):
        e = self.entries[row]
        text, ok = QInputDialog.getText(self, "Legend text", f"Legend text for {e.label}\n(leave empty for automatic):", text=e.legend_text)
        if ok:
            e.legend_text = text.strip()
            self.refresh_view()

    def color_menu(self, rows, at):
        def pick(c):
            for r in rows:
                self.entries[r].color = c
            self.settings.setValue("recent", json.dumps(ColorPopup.recent))
            self.refresh_view()
        p = ColorPopup(self, self.palette_now(), pick, "From palette")
        rect = self.files.visualItemRect(self.files.item(at, 5))
        p.move(self.files.viewport().mapToGlobal(rect.bottomLeft() + QPoint(0, 2)))
        p.show()

    def row_menu(self, pos):
        rows = self.selected()
        if not rows:
            return
        m = QMenu(self)
        m.addAction("Set color…", lambda: self.color_menu(rows, rows[0]))
        m.addAction("Line and symbol…", lambda: self.open_graph(self.entries[rows[0]]))
        m.addAction("Legend text…", lambda: self.edit_legend(rows[0]))
        m.addAction("Set all colors from palette", self.reset_colors)
        m.addSeparator()
        sub = m.addMenu("Type")
        kinds = {self.entries[r].kind_set for r in rows}
        for name, key in (("As found in the file", None), *((n, k) for k, n in KINDS.items())):
            a = sub.addAction(name, lambda key=key: self.set_kind(rows, key))
            a.setCheckable(True)
            a.setChecked(kinds == {key})
        m.addAction("Thickness…", lambda: self.ask_thickness(rows))
        m.addAction("Automatic fit range", self.reset_ranges).setEnabled(any(self.entries[r].ranges for r in rows))
        m.addSeparator()
        m.addAction("Remove", self.remove)
        m.exec(self.files.viewport().mapToGlobal(pos))

    def reset_colors(self):
        for e in self.entries:
            e.color = None
        self.refresh_view()

    # ---- files ----------------------------------------------------------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = []
        for u in e.mimeData().urls():
            p = Path(u.toLocalFile())
            paths += sorted(q for q in p.iterdir() if q.suffix.lower() in SUPPORTED) if p.is_dir() else [p]
        self.add_files(paths)

    def open_dialog(self):
        pats = " ".join("*" + s for s in SUPPORTED)
        files, _ = QFileDialog.getOpenFileNames(self, "Open measurement files", self.settings.value("dir", ""),
                                                f"Measurement files ({pats});;All files (*)")
        self.add_files(files)

    def add_files(self, paths, folder=False, remember=True):
        failed, first_new = [], len(self.entries)
        have = {e.scan.path for e in self.entries}
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for p in map(Path, paths):
                p = p.resolve()
                if p in have:
                    continue
                try:
                    self.entries += [Entry(s) for s in load_file(p)]
                except DataError as e:
                    failed.append(f"{p.name}: {e}")
                    continue
                except Exception as e:
                    failed.append(f"{p.name}: could not be read ({type(e).__name__}: {e})")
                    continue
                have.add(p)
                if remember:
                    self.settings.setValue("dir", str(p.parent))
                    recent = [str(p)] + [x for x in self.recent_files() if x != str(p)]
                    self.settings.setValue("recent_files", json.dumps(recent[:10]))
        finally:
            QApplication.restoreOverrideCursor()
        new = self.entries[first_new:]
        self.rebuild(select=first_new if new else None)
        if failed and folder:                 # other text files in a folder are normal
            n = len({e.scan.path for e in new})
            self.statusBar().showMessage(f"{n} measurement file(s) imported, {len(failed)} other file(s) skipped", 10000)
        elif failed:
            QMessageBox.warning(self, APP, f"{len(failed)} file(s) could not be opened:\n\n" + "\n\n".join(failed[:12]))

    def selected(self):
        return sorted({i.row() for i in self.files.selectedIndexes()})

    def current(self):
        rows = self.selected()
        return self.entries[rows[0]] if rows and rows[0] < len(self.entries) else None

    def remove(self):
        rows = set(self.selected())
        if rows:
            self.entries = [e for i, e in enumerate(self.entries) if i not in rows]
            self.rebuild(select=min(min(rows), len(self.entries) - 1))

    # ---- type, thickness, fit range --------------------------------------
    def set_kind(self, rows, kind):
        for r in rows:
            self.entries[r].kind_set = kind
        self.recalculate()

    def set_thickness(self, rows, text):
        """text: nm, or empty for none. False if it is not a number"""
        v = to_number(text) if text.strip() else None
        if text.strip() and (v is None or v > 1e8):
            return False
        for r in rows:
            self.entries[r].thickness = v
        self.recalculate()
        return True

    def ask_thickness(self, rows):
        text, ok = QInputDialog.getText(self, "Film thickness", "Film thickness in nm (leave empty if not known):",
                                        text=show_number(self.entries[rows[0]].thickness))
        if ok and not self.set_thickness(rows, text):
            QMessageBox.information(self, APP, "The thickness must be a number in nm, for example 200.")

    def apply_thickness(self, everything):
        rows = list(range(len(self.entries))) if everything else self.selected()
        if not rows:
            QMessageBox.information(self, APP, "Open or select a measurement first.")
        elif not self.set_thickness(rows, self.thick.text()):
            QMessageBox.information(self, APP, "The thickness must be a number in nm, for example 200.")

    def set_range(self, name, lo, hi):
        """Fit range of the selected measurement, chosen by hand"""
        e = self.current()
        if e is not None and e.result and e.family == "OPT" and hi - lo > 0.01:
            e.ranges[name] = (round(float(lo), 4), round(float(hi), 4))
            self.recalculate()

    def range_edited(self, name):
        e = self.current()
        if self.busy or e is None or not e.result or e.family != "OPT":
            return
        lo, hi = (w.value() for w in self.range[name])
        t = getattr(e.result, name)
        if not lo and not hi:
            e.ranges.pop(name, None)
        else:                                 # the other end stays where the program put it
            lo, hi = lo or (t.lo if t.lo == t.lo else float(t.e[0])), hi or (t.hi if t.hi == t.hi else float(t.e[-1]))
            if lo >= hi:
                self.statusBar().showMessage("The start of the fit range must be smaller than its end.", 6000)
                return
            e.ranges[name] = lo, hi
        self.recalculate()

    def reset_ranges(self):
        for r in self.selected():
            self.entries[r].ranges = {}
        self.recalculate()

    def same_ranges(self):
        cur = self.current()
        if cur is None or not cur.result or cur.family != "OPT":
            return
        now = {n: (t.lo, t.hi) for n in pp.NAMES if (t := getattr(cur.result, n)).lo == t.lo}
        for e in self.entries:
            if e.family == "OPT":
                e.ranges = dict(now)
        self.recalculate()

    def cell_edited(self, item):
        if self.busy:
            return
        c = item.column()
        if c == 0:
            self.entries[item.row()].use = item.checkState() == Qt.Checked
            self.refresh_view()
        elif c == 2:
            if not self.set_thickness([item.row()], item.text()):
                self.statusBar().showMessage("Enter the thickness in nm, for example 200.", 5000)
                self.recalculate()

    # ---- calculate and show ---------------------------------------------
    def options(self):
        return Options(base=self.base.currentData(), smooth=replace(self.smooth), peak=self.peak.value())

    def rebuild(self, select=None):
        self.busy = True
        self.files.setRowCount(len(self.entries))
        for i, e in enumerate(self.entries):
            it = QTableWidgetItem(e.label)
            it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if e.use else Qt.Unchecked)
            it.setToolTip(f"{e.label}\n{e.scan.path}")
            self.files.setItem(i, 0, it)
            for c in (1, 2, 3, 4, 5):
                self.files.setItem(i, c, QTableWidgetItem())
            it = self.files.item(i, 5)
            it.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
            it.setToolTip("Color when several measurements are plotted together. Click to change.")
        if select is not None and self.entries:
            self.files.selectRow(max(0, select))
            self.tabs.setCurrentIndex(self.tab_for(self.current()))
        self.busy = False
        self.recalculate()

    def recalculate(self, *_):
        if self.busy:
            return
        opt = self.options()
        self.settings.setValue("base", opt.base)
        self.settings.setValue("peak", opt.peak)
        self.busy = True
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for i, e in enumerate(self.entries):
                e.run(opt)
                fixed = Qt.ItemIsSelectable | Qt.ItemIsEnabled
                it = self.files.item(i, 1)
                it.setFlags(fixed)
                it.setText({"A": "A", "F": "F(R)", "RAMAN": "Raman"}.get(e.kind, e.kind) + (" (%)" if e.scan.is_percent(e.kind) else ""))
                it.setForeground(QColor("#1E2329" if e.kind_set or e.scan.said else "#8A5A00"))
                it.setToolTip(KINDS[e.kind] + (", chosen by you" if e.kind_set else ", from the file" if e.scan.said else ", guessed from the numbers. Right-click to change"))
                it = self.files.item(i, 2)
                it.setText(show_number(e.thickness) if e.family == "OPT" else "")
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                it.setToolTip("Not used for this type" if e.kind not in ("A", "T") else "Film thickness in nm. Double-click to type it. The gap does not depend on it.")
                it = self.files.item(i, 3)
                it.setFlags(fixed)
                it.setText(f"{e.scan.x[0]:.4g}–{e.scan.x[-1]:.4g}")
                it.setToolTip("cm⁻¹" if e.kind in ("RAMAN", "FTIR") else "nm")
                it = self.files.item(i, 4)
                it.setFlags(fixed)
                warn = e.result and any(k in n for n in e.result.notes for k in WARN)
                text, color = (("Check note", AMBER) if warn else ("OK", GREEN)) if e.result else ("Error", REDTXT)
                it.setText(text)
                it.setForeground(color)
                it.setToolTip("\n".join(e.result.notes) if e.result else e.error)
        finally:
            QApplication.restoreOverrideCursor()
            self.busy = False
        self.refresh_view()

    def active(self):
        return [e for e in self.entries if e.use and e.result]

    def group(self, family):
        """Ticked measurements of one family that could be calculated"""
        return [e for e in self.active() if e.family == family]

    def tab_for(self, entry):
        """The tab that can show this measurement: the visible one if possible"""
        tab, keys = TABS[self.tabs.currentIndex()][0], [k for k, _ in TABS]
        fits = entry is None or tab not in COMPARE or (tab in FAMILY and tab == entry.family) or (tab not in FAMILY and entry.family == "OPT")
        return keys.index(tab if fits else HOME[entry.family])

    def family(self):
        """The family on the screen"""
        tab, cur = TABS[self.tabs.currentIndex()][0], self.current()
        if tab in COMPARE:
            return tab if tab in FAMILY else "OPT"
        return cur.family if cur is not None else "OPT"

    def selection_changed(self):
        """Every family has its own comparison tab: show the one that fits the selected row"""
        if self.busy:
            return
        cur = self.current()
        if self.tab_for(cur) != self.tabs.currentIndex():
            self.busy = True
            self.tabs.setCurrentIndex(self.tab_for(cur))
            self.busy = False
        self.refresh_view()

    def refresh_view(self):
        if self.busy:
            return
        cur = self.current()
        self.b_export.setEnabled(bool(self.active()))
        self.b_remove.setEnabled(cur is not None)
        self.busy = True
        used = {id(e): c for f in HOME for group in [self.group(f)] for e, (c, *_) in zip(group, self.looks(group))}
        for i, e in enumerate(self.entries):
            c = used.get(id(e)) or e.color
            self.files.item(i, 5).setIcon(strip_icon([c], 28, 14) if c else QIcon())
        self.busy = False
        self.fill_table()
        self.show_note()
        self.sync_menus()
        self.show_quick()
        self.refresh_plot()
        for p in self.panels.values():
            if p.isVisible():
                p.sync()

    def show_note(self):
        cur = self.current()
        notes = [] if cur is None else (cur.result.notes if cur.result else [cur.error])
        text = f"<b>{html.escape(cur.label)}</b>: " + "<br>".join(map(html.escape, notes)) if notes else ""
        self.note.setVisible(bool(text))
        self.note.setText(text)

    def show_quick(self):
        """Fit range of the selected measurement, and settings that change the results"""
        cur, family = self.current(), self.family()
        for w in (self.thick_box, self.box):
            w.setVisible(family == "OPT")
        self.peak_box.setVisible(family != "OPT")
        self.peak_box.setTitle(f"Peaks: {KINDS.get(family, '')}")
        optical = cur is not None and cur.family == "OPT"
        self.busy = True
        for name, pair in self.range.items():
            now = cur.ranges.get(name) if optical else None
            for w, v in zip(pair, now or (0, 0)):
                w.setEnabled(optical and bool(cur.result))
                w.setValue(v)
        self.busy = False
        self.box.setTitle(f"Tauc fit: {pp.shorten(cur.label, 40)}" if optical else "Tauc fit")
        on = f"smoothed over {self.smooth.points} points" + (", also for the calculation" if self.smooth.fit else "") if self.smooth.method else ""
        self.hidden_on.setVisible(bool(on))
        self.hidden_on.setText("On: " + on)

    def fill_table(self):
        """Gaps of all ticked measurements, or peaks of the other spectra; the selected one in bold"""
        family = self.family()
        digits = {"d_eg": ".3f", "i_eg": ".3f", "d_err": ".3f", "i_err": ".3f", "d_r2": ".4f", "i_r2": ".4f"}
        cur, group = self.current(), self.group(family)
        if family != "OPT" and TABS[self.tabs.currentIndex()][0] == "scan":
            group = []                          # only the peaks of the selected spectrum
        if cur is not None and cur.result and cur.family == family and cur not in group:
            group = [cur] + group
        columns = COLUMNS if family == "OPT" else PEAK_COLUMNS[family]
        digits |= {"x": ".2f", "ev": ".4f", "height": ".5g", "fwhm": ".2f", "mev": ".1f"}
        rows = [(e, row) for e in group for row in ([table_row(e.result)] if family == "OPT" else peak_rows(e.result))]
        heads = ["Measurement"] + [a + (f"\n({u})" if u else "") for _, a, u in columns]
        self.table.clear()
        self.table.setColumnCount(len(heads))
        self.table.setHorizontalHeaderLabels(heads)
        self.table.setRowCount(len(rows))
        for r, (e, row) in enumerate(rows):
            for c, v in enumerate([e.label] + row):
                key = columns[c - 1][0] if c else ""
                it = QTableWidgetItem(v or "–" if isinstance(v, str) else "–" if v != v else format(v, digits[key]))
                if key not in ("", "kind", "sign"):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if key in ("d_err", "i_err"):
                    it.setToolTip("Uncertainty of the straight line, including how much the gap moves when the fit range gets shorter.")
                if e is cur and len(group) > 1:
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                self.table.setItem(r, c, it)

    def tab_changed(self, *_):
        if not self.busy:
            self.fill_table()
            self.show_note()
            self.show_quick()
            self.sync_menus()
            self.refresh_plot()

    # ---- plot settings --------------------------------------------------
    def view_key(self):
        """Whose settings the controls show"""
        family = self.family()
        return "abs" if family == "OPT" else family

    def view_changed(self, *_):
        if self.busy:
            return
        key, tab = self.view_key(), TABS[self.tabs.currentIndex()][0]
        now = dict(scale=self.scale.currentData(), x=self.x_axis.currentData())
        if tab in COMPARE and tab != "tauc":
            now |= dict(offset=self.offset.value(), norm=self.norm.isChecked())
        self.views[key] = replace(self.views[key], **now, **({"tags" if tab in COMPARE else "labels": self.tags.isChecked()} if key in FAMILY else dict(y=self.y_axis.currentData())),
                                  **(dict(y=self.y_ir.currentData()) if key == "FTIR" else {}))
        t = self.views["tauc"]
        self.views["tauc"] = replace(t, fit=self.fit_on.isChecked(), labels=self.labels.isChecked(), norm=self.norm.isChecked() if tab == "tauc" else t.norm)
        self.settings.setValue("views", json.dumps({k: {n: getattr(v, n) for n in VIEW_KEYS} for k, v in self.views.items()}))
        self.settings.setValue("show_scan", self.show_scan.currentData())
        self.settings.setValue("show_tauc", self.show_tauc.currentData())
        self.refresh_plot()

    def views_for(self, e):
        """Absorbance instead, if the chosen y axis does not exist for this spectrum"""
        v = self.views
        return v if e.family != "OPT" or pp.shows(e.result, v["abs"]) else {**v, "abs": replace(v["abs"], y="A")}

    def scan_parts(self, e):
        return ["spec"] if e.family != "OPT" else self.show_scan.currentData().split("|")

    def refresh_plot(self, *_):
        if self.busy:
            return
        key, family, shown = TABS[self.tabs.currentIndex()][0], self.family(), self.view_key()
        cur, scan, compare = self.current(), key == "scan", key in COMPARE
        parts = ["spec"] if family != "OPT" else ["abs"] if key == "abs" else (self.show_scan if scan else self.show_tauc).currentData().split("|")
        spectra = family != "OPT" and key != "all"
        has_abs, has_tauc = spectra or key == "all" or "abs" in parts, key != "all" and not spectra and parts != ["abs"]
        v = self.views[shown]
        self.busy = True                      # the changes below are not made by the user
        for w, value in ((self.y_axis, self.views["abs"].y), (self.y_ir, self.views["FTIR"].y), (self.scale, v.scale), (self.x_axis, v.x)):
            w.setCurrentIndex(max(0, w.findData(value)))
        self.offset.setValue(v.offset)
        self.tags.setChecked(v.tags if compare else v.labels)
        self.norm.setChecked(self.views["tauc"].norm if key == "tauc" else v.norm)
        self.busy = False
        self.show_scan.setVisible(scan and not spectra)
        self.show_tauc.setVisible(key == "tauc")
        self.y_axis.setVisible(has_abs and not spectra)
        self.y_ir.setVisible(spectra and family == "FTIR")
        self.scale.setVisible(has_abs)
        self.x_axis.setVisible(has_abs and family not in ("RAMAN", "FTIR"))
        self.tags.setVisible(spectra)
        self.norm.setVisible(compare)
        for w in (self.offset, self.offset_label):
            w.setVisible(compare and key != "tauc")
        for w in (self.fit_on, self.labels):
            w.setVisible(has_tauc)
        self.hint.setVisible(scan and has_tauc and "both" not in parts and cur is not None)
        # one row above the plot when everything fits beside the icons, otherwise two
        first, second = (self.show_scan, self.show_tauc), (self.norm, self.offset_label, self.offset, self.fit_on, self.labels, self.tags)
        axes = (self.y_axis, self.y_ir, self.scale, self.x_axis)
        one = sum(w.sizeHint().width() + 8 for w in (*first, *second, *axes) if not w.isHidden()) < 560
        for w in (*first, *axes, *second) if one else (*axes, *first) if not scan else first:
            self.controls.layout().addWidget(w)
        for w in () if one else second if not scan else (*axes, *second):
            self.controls2.layout().addWidget(w)
        self.plots[key].top.addWidget(self.controls)
        self.plots[key].second.addWidget(self.controls2)
        self.controls.show()
        self.controls2.setVisible(not one)
        plot, good, style = self.plots[key], self.active(), self.colors()
        self.spans = []
        need = NEED.get(self.views["abs"].y, "")
        if not self.entries:
            plot.redraw(None, "Open or drop files here: UV-Vis (absorbance, transmittance), DRS (reflectance),\nphotoluminescence, Raman or FTIR spectra\n\n"
                        + "   ".join(SUPPORTED), logo=True)
        elif scan and cur is None:
            plot.redraw(None, "Select a measurement in the list.")
        elif scan and cur.result and parts == ["abs"] and not pp.shows(cur.result, self.views["abs"]):
            plot.redraw(None, need)
        elif scan:
            places = {}

            def one(f):
                w, h = f.get_size_inches() * 72
                f.suptitle(cur.legend, fontsize=11, color=pp.INK)
                st = replace(pp.SCREEN, **style)
                views = self.views_for(cur)
                for i, part in enumerate(parts, 1):
                    ax = f.add_subplot(1, len(parts), i)
                    pp.draw_part(ax, cur.legend, cur.result, st, views, part, (w / len(parts) - 70, h - 75), cur.mark)
                    if len(parts) > 1:
                        y = views["abs"].y
                        ax.set_title({"F": "Kubelka–Munk", "K": "Absorption coefficient", "raw": KINDS[cur.kind]}.get(y, "Absorbance") if part == "abs" else pp.PARTS[part],
                                     fontsize=10, color=pp.INK)
                    places[part] = ax
            plot.redraw(one, "" if cur.result else cur.error)
            for part, ax in places.items():
                if part in pp.NAMES:
                    self.spans.append(SpanSelector(ax, lambda lo, hi, part=part: QTimer.singleShot(0, lambda: self.set_range(part, lo, hi)), "horizontal",
                                                   minspan=0.02, useblit=True, button=1, props=dict(facecolor="#1F5FA8", alpha=0.18)))
        elif not good:
            plot.redraw(None, "No finished measurements are ticked.\nCheck the Status column.")
        elif compare:
            every = self.group(family)
            group = [e for e in every if key != "abs" or pp.shows(e.result, self.views["abs"])]

            def many(f):
                w, h = f.get_size_inches() * 72
                st, items, looks = replace(pp.SCREEN, **style), self.legend_items(group), self.looks(every)
                looks = [k for e, k in zip(every, looks) if e in group]
                for i, part in enumerate(parts, 1):
                    ax = f.add_subplot(1, len(parts), i)
                    size = w / len(parts) - 70, h - 65
                    if part in ("abs", "spec"):
                        pp.draw_absorbance(ax, items, st, self.views[shown], looks, size)
                    else:
                        pp.draw_tauc(ax, items, st, self.views["tauc"], part, looks, size)
                    if len(parts) > 1:
                        ax.set_title(pp.PARTS[part], fontsize=10, color=pp.INK)
                    if pp.has_legend(ax):
                        pp.legend_inside([ax], *size, st)
                if len(group) == 1:
                    f.suptitle(group[0].legend, fontsize=11, color=pp.INK)
            plot.redraw(many, "" if group else need if every else f"No {KINDS[key] if key != 'PL' else KINDS[key].lower()} spectrum is ticked.\nIf {APP} took a file for another type, "
                        "right-click the file and choose its type." if key in FAMILY else "No absorption spectrum is ticked.")
        else:
            cols = min(3, len(good))
            rows = -(-len(good) // cols)

            def grid(f):
                w, h = f.get_size_inches() * 72
                axs = f.subplots(rows, cols, squeeze=False).ravel()
                for ax, e in zip(axs, good):
                    pp.draw_part(ax, e.legend, e.result, replace(pp.SCREEN_SMALL, **{**style, "axes": {}}), self.views_for(e), "abs", (w / cols - 60, h / rows - 60), e.mark)
                    ax.set_title(pp.shorten(e.legend, 40), fontsize=9, color=pp.INK)
                for ax in axs[len(good):]:
                    ax.set_axis_off()
            plot.redraw(grid, min_height=230 * rows)
        for t in range(self.tabs.count()):                        # tabs without data are gray, but can be opened
            k = TABS[t][0]
            empty = k in COMPARE and bool(self.entries) and not any(HOME[e.family] == k or k == "tauc" and e.family == "OPT" for e in self.entries)
            self.tabs.tabBar().setTabTextColor(t, QColor("#9AA2AC" if empty else "#1E2329"))
        for ax in plot.fig.axes:
            ax.home = ax.get_xlim(), ax.get_ylim()                    # to notice a zoom
        self.sync_origin()
        there = any(getattr(a, "fv_axes", None) for a in plot.fig.axes)
        plot.bar.show_state(there, key != "all" and self.graph.axes.set_by_hand())
        self.a_graph.setEnabled(there)
        self.a_axes.setEnabled(there and key != "all")
        if self.graph.isVisible():
            self.graph.sync()

    # ---- export ---------------------------------------------------------
    def export(self):
        if self.active():
            ExportDialog(self, self.active(), self.current()).exec()

    def saved_style(self):
        """Size, text and lines of the figures, as set in the Export window"""
        d, s = pp.Style(), self.settings
        return pp.Style(**{k: to_number(s.value(f"style/{k}", "")) or getattr(d, k) for k in ("width_mm", "height_mm", "label_pt", "tick_pt", "frame_lw", "line_lw")}, **self.colors())

    def origin_style(self):
        """Every graph opens in Origin with the same format: frame of the axes 80 x 60 mm, names 18 pt, numbers 12 pt, frame 2 pt"""
        return pp.Style(frame=True, **self.colors())

    def sync_origin(self):
        on = self.origin is None and any(ax.axison and ax.lines for ax in self.visible_plot().fig.axes)
        self.b_origin.setEnabled(on)
        self.a_origin.setEnabled(on)

    def origin_job(self):
        """The visible plot in plain numbers, in the range that is visible now"""
        key, st, pages = TABS[self.tabs.currentIndex()][0], self.origin_style(), []
        zoom = [None if (ax.get_xlim(), ax.get_ylim()) == getattr(ax, "home", None) else (ax.get_xlim(), ax.get_ylim()) for ax in self.visible_plot().fig.axes if ax.axison]

        def add(fig, name, sheet, titles):
            n = len(fig.axes)
            pages.append(uo.describe(fig, name, sheet, titles, zoom[:n]))
            del zoom[:n]
        if key == "scan":
            e = self.current()
            entries, name = [e], uo.flat(e.legend)
            for part in self.scan_parts(e):
                add(pp.part_figure(e.legend, e.result, st, self.views_for(e), part, e.mark), name, pp.PARTS[part], [name, f"{name}, indirect"] if part == "both" else [name])
        elif key == "all":
            entries, name = self.active(), "All measurements"
            zoom, st = [], replace(st, axes={})                    # the panels are in another order here
            for i in range(0, len(entries), 12):
                page = entries[i:i + 12]
                figs = [e for e in page]
                add(pp.grid_figure([(pp.shorten(e.legend, 44), e.result, e.mark) for e in figs], st, self.grid_views(figs)), name, f"Plot {i // 12 + 1}", [uo.flat(e.legend) for e in figs])
        else:
            group = self.group(self.family())
            looks = self.looks(group)
            both = [(e, k) for e, k in zip(group, looks) if key != "abs" or pp.shows(e.result, self.views["abs"])]
            entries, looks = [e for e, _ in both], [k for _, k in both]
            items = self.legend_items(entries)
            name = f"{self.tabs.tabText(self.tabs.currentIndex())}, comparison" if len(entries) > 1 else uo.flat(items[0][0])
            for part in self.show_tauc.currentData().split("|") if key == "tauc" else [key]:
                add(pp.compare_figure(items, st, self.views, part, looks), name, pp.PARTS.get(part) or KINDS[part], [uo.flat(items[0][0])])
        return {"name": f"{APP}: {name}", "pages": pages, "sheets": uo.sheets(fx.origin_tables([(e.legend, e.result) for e in entries]))}

    def grid_views(self, entries):
        """One set of views for a page of many spectra: absorbance if the chosen y axis does not exist for one of them"""
        return next((v for e in entries if (v := self.views_for(e)) is not self.views), self.views)

    def show_origin_log(self):
        box = QDialog(self)
        box.setWindowTitle("Last plot in Origin")
        v, t = QVBoxLayout(box), QTextBrowser()
        t.setPlainText(self.origin_log)
        v.addWidget(t)
        b = QPushButton("Copy")
        b.clicked.connect(lambda: QApplication.clipboard().setText(self.origin_log))
        v.addWidget(b, 0, Qt.AlignRight)
        box.resize(760, 460)
        box.exec()

    def open_in_origin(self):
        """Starts a helper that draws the visible plot in Origin. PhotonView can be used in the meantime"""
        if self.origin is not None or not self.b_origin.isEnabled():
            return
        job = Path(tempfile.mkdtemp(prefix="PhotonView_Origin_")) / "plot.json"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        why = None
        try:
            job.write_text(json.dumps(self.origin_job()), encoding="utf-8")
        except (OSError, DataError) as err:
            why = err
        finally:
            QApplication.restoreOverrideCursor()
        if why:
            shutil.rmtree(job.parent, ignore_errors=True)
            QMessageBox.warning(self, APP, f"The plot could not be prepared for Origin:\n\n{why}")
            return
        p = self.origin = QProcess(self)
        p.setProgram(sys.executable)
        p.setArguments([*([] if getattr(sys, "frozen", False) else [str(HERE / "app.py")]), "--origin", str(job)])
        p.finished.connect(lambda *_: self.origin_done(job))
        p.errorOccurred.connect(lambda err: err == QProcess.FailedToStart and self.origin_done(job))
        self.sync_origin()
        self.b_origin.setText("Opening…")
        self.statusBar().showMessage("Opening the plot in Origin. If Origin was closed, this can take half a minute…")
        p.start()

    def origin_done(self, job):
        if self.origin is None:
            return
        self.origin.deleteLater()
        self.origin = None
        self.b_origin.setText("Open in Origin")
        self.sync_origin()
        self.statusBar().clearMessage()
        try:
            out = json.loads(job.with_suffix(".result").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            out = {"ok": False, "error": "The connection to Origin ended before the plot was finished.", "failed": [], "log": "", "graphs": []}
        shutil.rmtree(job.parent, ignore_errors=True)
        failed = "".join(f"\nnot taken: {f}" for f in out["failed"])
        self.origin_log = f"{APP} {VERSION}\n{out['log']}{failed}"
        self.a_origin_log.setEnabled(bool(out["log"]))
        if out["ok"] and not out["failed"]:
            self.statusBar().showMessage(f"Opened in Origin: {', '.join(out['graphs'])}", 15000)
            return
        if out["ok"]:
            text = f"The plot is open in Origin ({', '.join(out['graphs'])}), but Origin did not take {len(out['failed'])} of the settings. Something may look different."
        else:
            text = out["error"]
        box = QMessageBox(QMessageBox.Information if out["ok"] else QMessageBox.Warning, APP, text, parent=self)
        if out["log"]:
            box.setDetailedText(self.origin_log)
        box.exec()

    def exported(self, folder, n, text=None, parent=None):
        self.statusBar().showMessage(f"Saved {n} files in {folder}", 15000)
        box = QMessageBox(QMessageBox.Information, APP, text or f"Saved {n} files in:\n{folder}", parent=parent or self)
        b = box.addButton("Open folder", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is b:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


QSS = """
* { font-size: 10pt; }
QGroupBox { font-weight: 600; border: 1px solid #D3D8DE; border-radius: 6px; margin-top: 10px; padding-top: 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
QPushButton { padding: 5px 12px; border: 1px solid #B9C0C9; border-radius: 5px; background: #FFFFFF; }
QPushButton:hover { background: #EEF3F9; }
QPushButton:focus { border-color: #1F5FA8; }
QPushButton:disabled { color: #8D95A0; background: #F1F3F5; }
QPushButton#primary { background: #1F5FA8; color: white; border-color: #1F5FA8; font-weight: 600; }
QPushButton#primary:hover { background: #184E8C; }
QPushButton#primary:disabled { background: #AFC2D8; border-color: #AFC2D8; }
QHeaderView::section { background: #EEF1F4; border: 0; border-right: 1px solid #D3D8DE;
                       border-bottom: 1px solid #D3D8DE; padding: 4px 6px; font-weight: 600; }
QFrame#strip { background: #1B7F45; }
QFrame#strip QLabel { color: #FFFFFF; font-weight: 600; }
QMenuBar { background: #FFFFFF; border-bottom: 1px solid #D3D8DE; }
QMenuBar::item { padding: 5px 11px; background: transparent; }
QMenuBar::item:selected { background: #E3ECF7; }
QMenu { background: #FFFFFF; border: 1px solid #B9C0C9; padding: 4px 0; }
QMenu::item { padding: 5px 30px 5px 26px; }
QMenu::item:selected { background: #CFE0F3; }
QMenu::item:disabled { color: #8D95A0; }
QMenu::separator { height: 1px; background: #E4E7EB; margin: 4px 8px; }
QPushButton#type { padding: 5px 12px 5px 8px; }
QPushButton#type:checked { border: 2px solid #1B7F45; background: #F1F8F3; color: #14532D; }
QToolButton#cell { border: 1px solid transparent; background: #FFFFFF; }
QToolButton#cell:hover, QToolButton#cell:focus { border-color: #1B7F45; background: #E6F2EA; }
QToolButton#chosen { border: 2px solid #1B7F45; background: #E6F2EA; }
QLabel#hint { color: #5B6470; padding-bottom: 3px; }
QTableWidget { border: 1px solid #D3D8DE; gridline-color: #E4E7EB; }
QFrame#popup { background: #FFFFFF; border: 1px solid #8D95A0; }
QLabel#note { background: #FFF7E3; border: 1px solid #EBD9A6; border-radius: 5px; padding: 6px 8px; color: #4A3A0A; }
"""


def light_palette():
    p = QPalette()
    for role, c in ((QPalette.Window, "#F7F8FA"), (QPalette.Base, "#FFFFFF"), (QPalette.AlternateBase, "#F6F8FA"),
                    (QPalette.Text, "#1E2329"), (QPalette.WindowText, "#1E2329"), (QPalette.ButtonText, "#1E2329"),
                    (QPalette.Button, "#FFFFFF"), (QPalette.Highlight, "#CFE0F3"), (QPalette.HighlightedText, "#1E2329"),
                    (QPalette.ToolTipBase, "#FFFFFF"), (QPalette.ToolTipText, "#1E2329"),
                    (QPalette.PlaceholderText, "#7A828D")):
        p.setColor(role, QColor(c))
    return p


def self_test(folder=None):
    """PhotonView --selftest: does the program start with all its parts? PhotonView --selftest FOLDER: also every kind of file, window and output, with
    the spectra that tests/made_up.py writes into that folder. The program itself contains no spectra. Exit code 0 = all fine."""
    import os
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = QApplication(sys.argv[:1])
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "out"

        def fail(*args):
            raise RuntimeError(args[-1])     # no window to click on during a test
        QMessageBox.warning = QMessageBox.information = QMessageBox.question = fail
        win = Main(QSettings(str(Path(d) / "test.ini"), QSettings.IniFormat))
        win.show()
        app.processEvents()
        assert QSslSocket.supportsSsl(), "no secure connection for the update check"
        for name in ("GUIDE.md", "LICENSE", "THIRD_PARTY_NOTICES.txt", "photonview.ico", MANUAL, "assets/photonview_logo.png"):
            assert (HERE / name).exists(), f"{name} is missing"
        assert not start_screen().pixmap().isNull()
        import uv_send
        if sys.platform == "win32":
            import originpro
            assert originpro.oext and callable(uv_send.installed) and uv_send.installed() in (True, False), "package for Origin"
        if folder is None:
            if sys.stdout:
                print(f"{APP} {VERSION}: started with all its parts")
            return
        names = "Film_A.txt Film_B.txt Film_C.txt Film_T.csv Powder_R.csv Film_A_PL.txt Film_B_PL.txt Film_A_Raman.txt Film_B_Raman.txt Film_A_FTIR.csv Film_B_FTIR.csv"
        win.add_files([Path(folder) / n for n in names.split()], remember=False)
        assert win.entries[0].scan.path.name in win.windowTitle()
        assert [e.kind for e in win.entries] == ["A", "A", "A", "T", "R", "PL", "PL", "RAMAN", "RAMAN", "FTIR", "FTIR"], "types"
        got = [e.result.direct.eg for e in win.entries[:3]] + [e.result.indirect.eg for e in win.entries[3:5]]
        assert all(abs(a - b) < 0.03 for a, b in zip(got, (3.30, 3.55, 3.80, 3.00, 3.20))), f"gaps: {got}"
        assert all(abs(p.x - v) < 1.5 for p, v in zip(win.entries[7].result.peaks, (144, 398, 520.5, 639), strict=True)) and len(win.entries[5].result.peaks) == 2 and len(win.entries[9].result.peaks) == 5, "peaks"
        win.thick.setText("150")
        win.apply_thickness(True)
        assert win.entries[0].result.sign == "α" and abs(win.entries[0].result.direct.eg - got[0]) < 1e-6, "thickness"
        win.set_range("direct", 3.6, 4.6)
        assert win.entries[0].result.direct.manual and abs(win.entries[0].result.direct.eg - 3.3) < 0.03, "fit range"
        for cls in (KindPanel, SmoothPanel):
            win.panel(cls)
        win.open_calculator()
        win.smooth = Smoothing("sg", 9)
        win.recalculate()
        win.open_axes()
        win.marks = {"abs": pp.Mark("both", "x"), "tauc": pp.Mark("both", each=True), "PL": pp.Mark("scatter", "s", "dot"), "RAMAN": pp.Mark("both", "D", "top")}
        for i, row in [(0, r) for r in (0, 4, 5, 7, 9)] + [(i, 0) for i in range(1, win.tabs.count())]:     # the other tabs compare all rows
            win.files.selectRow(row)
            win.tabs.setCurrentIndex(i)
            app.processEvents()
            win.tags.setChecked(True)
            for box in (win.show_scan, win.show_tauc, win.y_axis, win.y_ir, win.scale, win.x_axis):
                for k in range(box.count()) if box.isVisibleTo(win) else ():
                    box.setCurrentIndex(k)
                    if win.b_origin.isEnabled():
                        json.dumps(win.origin_job(), allow_nan=False)
                box.setCurrentIndex(0)
            app.processEvents()
        for p in (*win.panels.values(), win.graph, win.calculator):
            p.close()
        for part in ("both", "abs|direct|indirect"):                       # every plot that can be saved
            win.show_scan.setCurrentIndex(win.show_scan.findData(part))
            box = ExportDialog(win, win.active(), win.current())
        for name in list(pp.PARTS)[1:]:
            pp.part_figure("a", win.entries[0].result, pp.Style(), win.views, name)
        for c in (*box.checks.values(), *box.fmt.values()):
            c.setChecked(True)
        box.dpi.setValue(100)
        box.folder.setText(str(out))
        win.exported = lambda *_: None
        box.go()
        files = [f for f in out.rglob("*") if f.is_file()]
        assert len(files) > 130 and all(f.stat().st_size for f in files), f"only {len(files)} files saved"
        assert {f.suffix for f in files} == {".xlsx", ".txt", ".csv", ".tiff", ".jpg", ".png", ".pdf", ".svg", ".pptx"}
        assert len(load_file(out / "Origin_data.xlsx")) > 5, "reading Excel"
        if sys.stdout:                      # None in a windowed .exe
            print(f"{APP} {VERSION}: self test passed, {len(files)} files")


def main():
    if "--selftest" in sys.argv:
        try:
            i = sys.argv.index("--selftest")
            self_test(*sys.argv[i + 1:i + 2])
        except Exception:                   # a windowed .exe has no console, so keep the reason in a file
            import traceback
            Path("photonview_selftest.log").write_text(traceback.format_exc(), encoding="utf-8")
            sys.exit(1)
        sys.exit(0)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setStyle("Fusion")
    app.setPalette(light_palette())
    app.setStyleSheet(QSS)
    win = Main()
    win.show()
    QTimer.singleShot(3000, win.look_for_update)              # after the window is ready, so that it never delays the start
    if SPLASH is not None:
        SPLASH.finish(win)
    if len(sys.argv) > 1:
        win.add_files(sys.argv[1:])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
