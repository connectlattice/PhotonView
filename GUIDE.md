# PhotonView user guide

The PDF manual in the menu *Help* has the same topics with pictures.

Desktop program for optical spectra: UV-Vis-NIR (absorbance, transmittance), diffuse reflectance (DRS), photoluminescence (PL), Raman and FTIR. For absorption and reflectance it draws the Tauc plots and reads the direct and the indirect band gap. For PL, Raman and FTIR it finds the peaks.

## Use

1. **Open files…**, the **Import** menu, or drop files or a folder on the window. A file with several spectra gives one row per spectrum.
2. **Check the column Type:** A (absorbance), T (transmittance), R (reflectance, DRS), F(R), PL, Raman or FTIR. An orange type was not written in the file and is a guess. Right-click the row to change it.
3. **Film thickness** is optional. Type it on the left and apply it to the selected or to all measurements, or double-click the column *Thickness*. With it you get the absorption coefficient α in cm⁻¹ and (αhν)²; without it (Ahν)². The gap is the same in both cases.
4. **Look at the tabs:** Scan (the selected row), Absorbance, Tauc plot, PL, Raman and FTIR (all ticked rows of that type together), and All. All types can be open at the same time.
5. **Check the fit.** The dashed line must follow the straight part of the edge. If it does not, drag over the straight part in the Tauc plot of the *Scan* tab, or type the range on the left.
6. **Export…** Only ticked rows are saved.

## Fit range and baseline

- **Automatic:** PhotonView takes the longest straight part of the steepest edge. Every measurement has its own range.
- **By hand:** drag over the curve in the *Scan* tab. The results table then shows *(set)* beside the range. *Automatic range* undoes it, *Same range for all* copies it to all measurements.
- **Baseline: none** reads the gap where the line meets zero. This is the usual way for samples that do not absorb below the edge.
- **Baseline: constant** subtracts the lowest absorbance just below the edge first. Use it for films that scatter or reflect, or when the spectrum has an offset. It helps to compare a series of samples.
- **Baseline: line** draws a second line through the flat part below the edge and reads the gap where both lines cross. It is often used for the indirect plot of powders.

Use the same baseline and, if possible, a similar fit range for all samples that you compare, and say in a publication how you chose them.

## Open in Origin

**Open in Origin** draws the visible plot in Origin 2021 or later on the same computer: a graph that you can edit, and a workbook with all numbers. Origin starts by itself if it is closed. Every graph has the same format: the frame of the axes is 80 × 60 mm, the axis titles have 18 pt and the numbers 12 pt. If a graph looks wrong, see *Help → Details of the last plot in Origin…*

## DRS and the Kubelka–Munk function

- Open the reflectance as it was measured, in percent or as a fraction. PhotonView calculates F(R) = (1−R)² / 2R.
- Choose **Kubelka–Munk F(R)** above the absorbance plot to see it. The Tauc plots of reflectance always use F(R).
- R must be the diffuse reflectance against a white standard such as BaSO₄ or PTFE. F(R) has no unit and does not need a thickness.
- If the spectrometer already saved F(R), choose the type *Kubelka–Munk F(R)*.

## PL, Raman and FTIR

- **Peaks** are found automatically. Position, intensity and FWHM are in the table, for PL also in eV and meV. **Smallest peak** on the left says how small a peak may be, in percent of the highest one.
- The FWHM is read from the curve at half of the height above the surroundings. No function is fitted, so overlapping peaks are not separated.
- **PL** can be drawn against wavelength or energy. The intensity stays as measured: it is not multiplied by λ²/hc, which would move broad peaks a little on the energy axis.
- **Raman** spectra need the Raman shift in cm⁻¹. *Tools → Calculator* converts between shift and wavelength for your laser.
- **FTIR** runs from high to low wavenumbers and can be shown as measured, as absorbance or as transmittance. The bands are read from the data as measured. In transmittance, strong bands look wider than in absorbance, so compare widths only between spectra of the same kind.
- **Normalize** and **Offset** put several spectra above each other.

## Direct or indirect

Every edge gives a number in both plots. PhotonView cannot tell which transition your material has, and a high R² does not prove it either. Take this from the band structure or the literature, and report only the gap that applies.

## Plots

- **Scan** shows absorbance, direct and indirect plot side by side, only some of them, or both Tauc plots in one frame with two y axes.
- **y axis of the absorbance plot:** absorbance, Kubelka–Munk function (needs reflectance), absorption coefficient (needs the thickness), or the data as measured. **x axis:** wavelength or energy. **Scale:** linear or log.
- **Normalize** divides absorbance curves by their highest value. In the Tauc plot it gives all straight lines the same height.
- **Gap values** writes the gap into the plot or the legend.
- **Graph properties** (the icon behind the magnifier, or Ctrl+G) has three tabs. *Lines and symbols:* line, scatter or line + symbol, for all curves or for one file. *Colors:* palette, or the colors of a single plot. *Axes:* title, range, increment and ticks. In a title, `H_{2}O` gives a subscript and `cm^{-1}` a superscript.
- **Smoothing** changes only the drawn curve, unless you tick *Calculate gaps and peaks with the smoothed data too*.

## Files

- Text files (.txt, .csv, .asc, .dat, …) and Excel files, with one or many spectra: two columns, one wavelength column with many samples, or pairs of columns. Decimal commas are fine.
- Known layouts: PerkinElmer .asc, Shimadzu, Agilent Cary (.csv), JASCO and Ocean Insight text, Horiba LabSpec, Renishaw and B&W Tek text for Raman, Bruker .dpt for FTIR.
- The first column can be wavelength (nm, µm), photon energy (eV) or wavenumber (cm⁻¹).
- Percent or fraction is recognized for transmittance and reflectance.
- If a file has no header, write the type into its name, for example `film_PL.txt`, `film_Raman.txt` or `film_DRS.txt`. Then PhotonView does not need to guess.
- Binary files of the spectrometer (.spc, .sp, .dsw, .spd, .jws, .wdf, .l6s, .spa and others) cannot be read. Save them as text first.

## Calculations

- **Energy:** hν = 1239.842 eV·nm / λ
- **Absorbance:** from transmittance A = log(1/T). Light that is reflected or scattered counts as absorbed then, which often gives a background below the edge.
- **Absorption coefficient:** α = ln(10) · A / d, with the film thickness d
- **Reflectance:** the Tauc plots use the Kubelka–Munk function F(R) = (1−R)² / 2R. It is made for diffuse reflectance of thick powders and rough samples, not for mirror-like films. The absorbance plot shows log(1/R).
- **Direct gap** (allowed): (αhν)² against hν. **Indirect gap** (allowed): (αhν)^½ against hν. The gap is where the straight line meets zero, or the baseline.
- **Automatic range:** every part of the edge between 5 % and 97 % of its height is tried. Its slope counts minus three times the uncertainty of the slope, so noise does not look like a steep edge. Of all parts that reach 90 % of the best one, the longest is used.
- **±** is the standard error of the crossing point, or how much the gap moves when the range gets one fifth shorter on either side, whichever is larger. It does not contain the error of the method itself, which is often 0.05 eV or more.

## Problems

- **Origin is not found:** start Origin once with a right-click and *Run as administrator*, close it and try again.
- **The fit sits on the wrong edge:** a substrate such as glass has its own edge, and it can be steeper than that of the film. Drag over the edge of the film.
- **“The edge goes on to the end of the data”:** the spectrometer did not reach far enough into the UV. The real gap can be larger.
- **No gap was found:** the spectrum has no clear step. If you see one, drag over it.
