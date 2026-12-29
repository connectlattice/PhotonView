<p align="center"><img src="assets/photonview_logo.png" width="112" alt="PhotonView logo"></p>
<h1 align="center">PhotonView</h1>
<p align="center"><b>From optical spectrum to finished figure.</b><br>
UV-Vis, DRS, photoluminescence, Raman and FTIR, with direct and indirect band gaps.</p>
<p align="center"><a href="https://github.com/connectlattice/PhotonView/releases">Download</a> · <a href="PhotonView_Manual.pdf">User manual (PDF)</a> · <a href="GUIDE.md">User guide</a> · <a href="https://connectlattice.net/">Website</a> · <a href="https://github.com/connectlattice/PhotonView/issues">Report a problem</a></p>

![Direct and indirect Tauc plots in PhotonView](assets/tauc.png)

> **Early version.** Check important results independently before you publish them.

## What you can do

- **Open** UV-Vis, diffuse reflectance (DRS), photoluminescence, Raman and FTIR spectra, as text or Excel, with one or many spectra per file
- **Tauc plots:** direct and indirect gap side by side or in one plot, with an automatic fit range that you can change by dragging over the curve
- **Film thickness** (optional): absorption coefficient α in cm⁻¹
- **Baseline** correction for films that scatter or have a background, Kubelka–Munk for reflectance
- **PL, Raman, FTIR:** peak positions, intensities and FWHM
- **Compare** many samples with normalization and offset
- **Set every graph as you like:** line, scatter or line + symbol with the symbols of Origin, 23 color palettes, among them Nature (NPG), and exact axis ranges, all in one window
- **Open in Origin:** the visible plot as an editable graph in Origin 2021 or later, always in the same format (80 × 60 mm, Arial 18 and 12 pt), with its data in a workbook
- **Export** figures as TIFF, JPG or PNG up to 1000 dpi, PDF, SVG or PowerPoint, and clean data for Origin

All pictures show made-up curves, not measurements. The program contains no data.

| Raman | Photoluminescence |
|---|---|
| ![Raman spectra in PhotonView](assets/raman.png) | ![PL spectra in PhotonView](assets/pl.png) |

## Install

Download the file ending in `_Setup.exe` from the [releases](https://github.com/connectlattice/PhotonView/releases) and run it. The one ending in `_Portable.exe` runs without installing. Windows may show a warning, because the program is not signed: choose *More info*, then *Run anyway*. The [manual](PhotonView_Manual.pdf) explains every step with pictures.

## Run from the source

Install [Python](https://www.python.org/downloads/) 3.10 or newer and tick *Add python.exe to PATH*. Then double-click `run_windows.bat`. `build_windows_exe.bat` makes the Windows program, and the installer if [Inno Setup](https://jrsoftware.org/isinfo.php) is installed.

On any system: `python -m pip install -r requirements.txt`, then `python app.py`. Tests: `python -m unittest discover -s tests`.

How each value is calculated is described in the [user guide](GUIDE.md#calculations).

## License

PhotonView is free software under the [GNU General Public License, version 3](LICENSE). Copyright (C) 2026 Shahbaz Afzal and the PhotonView contributors. It includes other open source software, see [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).
