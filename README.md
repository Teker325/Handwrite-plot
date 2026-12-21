# Handwrite-plot

A local desktop application (Windows and Linux) that turns DOCX/PDF files into
handwritten pages for a pen plotter. Page format, ruled grid, handwriting style
and G-code are configured in one window; the preview updates instantly; the
output is SVG, G-code, PDF and ZIP.

Handwrite-plot runs as a standalone Electron window. A local Python server is
started inside the app, so no browser tab or address bar is involved.

![Handwrite-plot interface](docs/screenshot.png)

## AI assistance

The project was developed with substantial assistance from an AI coding
assistant. The human maintainer reviewed, edited, tested and is responsible for
the code and releases. See [AI.md](AI.md) for details.

Russian documentation: [README.ru.md](README.ru.md).

## Editions

The repository contains the **GitHub edition**: it ships only **Czizh Pen**,
**Czizh Pen 2** and **Hershey Sans**. The author's private handwriting fonts
(Nikita 4, Nikita 5, Zahar, Zahar 2, Dima) are not committed.

The **personal edition** is assembled locally by `build-personal.ps1`. It seeds
those five fonts (with their variants) into the portable `data/fonts` folder and
produces separate portable and installer files. Personal fonts live in
`personal/fonts`, which is excluded by `.gitignore`.

## Downloads

### Windows (x64)

- `Handwrite-plot-1.0.3-portable.zip` — unpack and run `Handwrite-plot.exe`.
- `Handwrite-plot-1.0.3-setup.exe` — Windows installer.

### Linux (x86_64)

- `Handwrite-plot-1.0.3-linux-x64.tar.gz` — portable Linux archive; unpack and run `./run-handwrite-plot.sh`.
- `Handwrite-plot-1.0.3-x86_64.AppImage` — single-file AppImage (`chmod +x` and run).
- `Handwrite-plot-1.0.3-amd64.deb` — Debian / Ubuntu package (`sudo apt install ./Handwrite-plot-1.0.3-amd64.deb`).

### Source

- `Handwrite-plot-1.0.3-source.zip` — the complete source archive.

On Windows, the installer places the app in `%LOCALAPPDATA%\Programs\Handwrite-plot`,
and portable builds keep `data` in `resources\Handwrite-server\data`. On Linux,
portable `.tar.gz` builds keep `data` inside the unpacked folder, while `.deb`
and `.AppImage` builds store user data in `~/.config/Handwrite-plot/data`.

## Features

- **Documents** — choose a DOCX/PDF, drag and drop it, or paste a file with
  **Ctrl+V** (up to 32 MB).
- **Sheet** — A4, A5, Letter, 203×282 or custom size; orientation, margins,
  frame and printed ruling lines.
- **Ruling** — line count, pitch, x-height, first baseline, automatic pitch and
  an optional blank offset at the top of the first page.
- **Handwriting** — three bundled SVG fonts (Czizh Pen, Czizh Pen 2 and Hershey
  Sans) plus custom font upload; jitter, slant, smart pair spacing, letter/word
  spacing, cursive joins (including lowercase `р` and capital `Р`), glyph
  variants with deterministic per-occurrence shape variation, paragraphs,
  hyphenation and alignment. Custom fonts can be removed from the list, and a
  variants JSON can be uploaded for an individual custom font.
- **Settings presets** — save and load all creation settings (selected font,
  sheet, ruling, handwriting, plotter parameters, export formats, page range) in
  a single JSON file.
- **Line filling** — each line is tracked by fractions of a millimetre so it
  reaches the right margin; the last paragraph line is not stretched. Genuinely
  short lines stay ragged instead of spreading a few letters across the page.
- **Headings** — separate H1/H2+ bold switch and blank lines before/after.
- **Source bold** — optionally ignore bold runs from the DOCX so they do not
  become a double plotter stroke.
- **Plotter** — XY/Z feeds, pen up/down positions, page rotation ±90° for
  all/odd/even/custom pages, return to X0 Y0.
- **Axis inversion** — X and Y can be inverted independently in two modes:
  **Mirror** keeps the drawing inside the sheet (`X = width − x`) and
  **Direction** sends negative coordinates (`X = −x`, `Y = −y`) for a true
  axis-direction change. Direction mode does not need G92.
- **G92 origin (optional)** — makes the current pen position the work origin.
  It only shifts zero; it does not invert an axis. Off by default.
- **Controller axis command** — a firmware command in the G-code header; the
  X/Y formula inversion is disabled while it is set.
- **Preview** — physical 96 dpi scale, manual zoom and fit-to-window.
- **Interface language** — Russian/English switch in the top bar. The source
  HTML stays Russian; the English locale is applied on the client side.
- **English documentation** — this README; Russian version: [README.ru.md](README.ru.md).

### Fonts

The release includes three fonts:

- **Czizh Pen** — handwritten single-line font with Latin, Cyrillic, digits,
  punctuation and glyph variants.
- **Czizh Pen 2** — updated handwritten Czizh Pen font with expanded glyph
  variants.
- **Hershey Sans** — technical single-line font for Latin and digits. It is
  deliberately **Latin-only**; Cyrillic is not added to it.

Custom SVG fonts can be uploaded for other scripts or styles.

Hyphenation has an **auto** mode: Cyrillic words use the Russian pyphen
dictionary and Latin words use the English one, so mixed-language documents are
split correctly.

## Run from source

Requires Python 3.12 x64, Node.js 20+ and npm.

```powershell
pip install -r requirements.txt -r requirements-build.txt
npm.cmd --prefix electron install
.\build.ps1
```

`build.ps1` builds the Python sidecar, the Electron app, the portable ZIP and
the installer (when Inno Setup is installed) on Windows.

On Linux (x86_64):

```bash
python3 -m pip install -r requirements.txt -r requirements-build.txt
npm --prefix electron install
./build-linux.sh
```

`build-linux.sh` builds the Linux Python sidecar, Electron app, portable
`.tar.gz`, `.deb` package, and (when `appimagetool` is present) `.AppImage`.

For a plain local server without Electron:

```powershell
.\run.ps1   # Windows
./run.sh    # Linux
```

The app opens at `http://127.0.0.1:8765`.

## Tests

```powershell
python -m unittest discover -s tests -v
```

The suite covers SVG font parsing, sheet bounds, page transforms, return-to-home,
headings, first-page offset, hyphenation, capital spacing, bold handling, line
filling, Latin font fallback and G-code generation.

## Structure

```
Handwrite-plot/
  server.py              HTTP server, uploads, jobs, downloads
  engine.py              fonts, layout, SVG and G-code
  web/                   interface
  assets/fonts/          bundled single-line SVG fonts
  assets/app.ico         application icon
  vendor/pyphen/         bundled hyphenation dictionaries
  samples/               demo DOCX
  electron/              Electron shell: main.js, preload.js, package.json
  Handwrite-server.spec  PyInstaller spec for the Python sidecar
  packaging/             Inno Setup script
  build.ps1              EXE, portable ZIP and installer build
  tests/                 engine unit tests
```

## Publishing on GitHub

Source files belong in the repository; large portable ZIP and setup EXE belong
in **Releases**. Git does not accept a file over 100 MB; one release asset can
be up to 2 GB.

```powershell
git init
git add .
git status   # data/, release/, dist*/, node_modules/ must not be listed
git commit -m "Handwrite-plot 1.0.2"
git branch -M main
git remote add origin https://github.com/YOUR_NAME/handwrite-plot.git
git push -u origin main
```

Create a release:

```powershell
gh release create v1.0.2 .\Handwrite-plot-1.0.2-portable.zip `
  .\installer\Handwrite-plot-1.0.2-setup.exe `
  .\Handwrite-plot-1.0.2-source.zip `
  --title "Handwrite-plot 1.0.2" --notes "Release 1.0.2"
```

Without Git/GitHub CLI: create a repository on github.com, upload the contents
of the unpacked `Handwrite-plot-1.0.2-source.zip` via **Add file → Upload files**, then
use **Releases → Draft a new release** and attach the ZIP and installer.

## Licenses

- Project code — **AGPL-3.0**, see [LICENSE](LICENSE).
- **PyMuPDF** — AGPL-3.0 or a commercial Artifex license.
- **python-docx** — MIT.
- **lxml** — BSD-3-Clause.
- **pyphen** — GPL/LGPL/MPL tri-license.
- **Electron/Chromium/Node.js** — MIT and BSD-style licenses.
- Fonts in `assets/fonts` — check the origin of each font.

See [THIRD_PARTY.md](THIRD_PARTY.md) for details.
