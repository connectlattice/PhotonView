# SPDX-License-Identifier: GPL-3.0-only
"""Makes ../PhotonView_Manual.pdf from manual.tex, with fresh pictures of the made-up spectra in tests/made_up.py.
Needs XeLaTeX (TeX Live). Run it on Linux:  python manual/make_manual.py   (--pictures or --text: only one of the two)"""
import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
os.environ.update(QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR="2")
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.chdir(HERE)
os.makedirs("img", exist_ok=True)


def pictures():
    import app as A
    import made_up
    from PySide6.QtCore import QPoint, QRect, QSettings

    qt = A.QApplication([])
    qt.setStyle("Fusion")
    qt.setPalette(A.light_palette())
    qt.setStyleSheet(A.QSS)
    D = Path(tempfile.mkdtemp())
    files = made_up.write(D)
    w = A.Main(QSettings(str(D / "s.ini"), QSettings.IniFormat))
    w.resize(1400, 820)
    w.show()
    real = w.show_title

    def title():                                                    # no folder of this computer in the pictures
        real()
        w.strip.set_text(w.windowTitle().replace(str(D), r"C:\Data"))
    w.show_title = title

    def go():
        for _ in range(6):
            qt.processEvents()
        w.refresh_plot()
        w.show_title()
        qt.processEvents()

    def shot(name, x, part=None):
        go()
        (x.grab(part) if part else x.grab()).save(f"img/{name}.png")

    def place(x):
        return QRect(x.mapTo(w, QPoint(0, 0)), x.size())

    def tab(name, row=None):
        if row is not None:
            w.files.selectRow(row)
        w.tabs.setCurrentIndex([k for k, _ in A.TABS].index(name))
        go()
    w.add_files(files, remember=False)
    tab("scan", 0)
    go()
    row = place(w.files.viewport())
    spots = [(row.x() + 11, row.y() + 72), (row.x() + 128, row.y() + 72), (place(w.thick_box).center().x(), place(w.thick_box).y() + 6), (place(w.box).center().x(), place(w.box).y() + 6),
             (place(w.tabs).x() + 480, place(w.tabs).y() + 12), (place(w.plots["scan"].bar).x() + 236, place(w.plots["scan"].bar).center().y()), (place(w.note).right() - 24, place(w.note).center().y()),
             (place(w.table).x() + 420, place(w.table).bottom() - 30), (place(w.b_origin).x() - 16, place(w.b_origin).center().y())]
    if not w.note.isVisible():                                      # a file with a note shows more
        tab("scan", 3)
        spots[6] = place(w.note).right() - 24, place(w.note).center().y()
        spots[7] = place(w.table).x() + 420, place(w.table).bottom() - 30
    marks = ",".join(f"{n}/{x / w.width():.4f}/{y / w.height():.4f}" for n, (x, y) in enumerate(spots, 1))
    Path("img/marks.tex").write_text(rf"\def\marks{{{marks}}}" + "\n")
    shot("main", w)
    tab("scan", 0)
    shot("scan", w.tabs)
    w.y_axis.setCurrentIndex(w.y_axis.findData("F"))
    tab("scan", 4)
    shot("drs", w.tabs)
    w.y_axis.setCurrentIndex(0)
    w.thick.setText("200")
    w.apply_thickness(True)
    for i in (3, 4):
        w.entries[i].use = False
    w.pal.setCurrentIndex(w.pal.findText("Nature (NPG)"))
    w.palette_chosen(w.pal.currentIndex())
    tab("tauc", 0)
    shot("compare", w.tabs)
    w.open_graph()
    w.graph.put(plot="both", symbol="s", each=True, size=5)
    shot("graph", w.graph)
    w.graph.choose_symbol()
    qt.processEvents()
    shot("symbols", w.graph.findChild(A.SymbolPopup))
    w.graph.findChild(A.SymbolPopup).close()
    shot("marks", w.tabs)
    w.graph.reset()
    w.open_axes()
    shot("axes", w.graph)
    w.graph.close()
    for name, key, row in (("pl", "PL", 5), ("raman", "RAMAN", 7)):
        tab(key, row)
        shot(name, w.tabs)
    tab("scan", 9)
    shot("ftir", w.tabs)
    tab("tauc", 0)
    d = A.ExportDialog(w, w.active(), w.current())
    d.folder.setText(r"C:\Data\Results")
    d.show()
    shot("export", d)
    d.close()

    # ---- pictures of the README
    from PIL import Image

    for name, source, width in (("tauc", "compare", 1300), ("raman", "raman", 1100), ("pl", "pl", 1100)):
        im = Image.open(f"img/{source}.png").convert("RGB")
        im.resize((width, round(im.height * width / im.width)), Image.LANCZOS).quantize(255, dither=Image.Dither.NONE).save(ROOT / "assets" / f"{name}.png")


def pdf():
    d = datetime.date.today()
    Path("img/version.tex").write_text(rf"\def\ver{{{version}}}\def\when{{{d:%B %Y}}}" + "\n")
    for _ in range(3):                                          # contents and references need several runs
        out = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "manual.tex"], capture_output=True, text=True, errors="replace")
        if out.returncode:
            sys.exit(out.stdout[-3000:])
    shutil.move("manual.pdf", ROOT / "PhotonView_Manual.pdf")
    for x in ("aux", "log", "out", "toc"):
        Path(f"manual.{x}").unlink(missing_ok=True)


version = re.search(r'^VERSION = "(.+)"', (ROOT / "app.py").read_text(encoding="utf-8"), re.M)[1]
if "--text" not in sys.argv:
    pictures()
if "--pictures" not in sys.argv:
    pdf()
