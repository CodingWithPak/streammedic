# Developing StreamMedic

Running the program from source, building the program folder and the installer, running
the tests and the checks, and the limits of the project. For how the program works, see
[HOW-IT-WORKS.md](HOW-IT-WORKS.md). For putting out a release, see
[RELEASING.md](RELEASING.md).

## Requirements

- Windows 11
- Python 3.13 or newer. The pinned packages (see "Pinned packages") were made with
  Python 3.13, and the project's own checks run on 3.13.6.
- Git
- For the installer only: Inno Setup 6

## Set up

Run these two commands once, from the repository root, in a new shell:

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

The second command installs the project itself (editable) with its one runtime
dependency, PySide6 (the window toolkit), and the development tools (pytest, flake8,
black, PyInstaller and PyYAML). Nothing is installed outside `.venv`.

### Pinned packages

`requirements/dev.txt` and `requirements/build.txt` list every package with an exact
version and a hash, so a build uses the same files every time. They are made from
`pyproject.toml`. The release workflow and the checks on GitHub install them like this,
with Python 3.13.6:

```
.venv\Scripts\python -m pip install --require-hashes -r requirements\dev.txt
.venv\Scripts\python -m pip install --no-deps --no-build-isolation -e .
```

## Start

From the repository root:

```
.venv\Scripts\python -m streammedic
```

The window opens at once and scans while it shows a small pencil loop (drawn still if
Windows is set to show no animations). When the scan ends it shows the verdict, then the
checks and what was found, worst first. Select a finding (click, or Tab to it and press
Enter or Space) to open what it means and the numbered steps. "Scan again" runs a new
scan.

To print the result as plain text instead of opening a window:

```
.venv\Scripts\python -m streammedic --text
```

It prints a verdict line, then each check. The verdict line uses the same words as the
window, for example `Verdict: Yellow. One thing needs attention. 4 of 4 checks ran.`;
when no check could run it says `Verdict: no light. Nothing could be checked.` It exits
with code 0 whenever the scan ran, whatever the light. Press Ctrl+C to cancel.

Two options belong to text mode only. `--show-all` also shows results older than 7 days
(see "Recent results" in [HOW-IT-WORKS.md](HOW-IT-WORKS.md)). `--show-identifying` shows
names, paths and addresses that are hidden by default (see [PRIVACY.md](PRIVACY.md)):

```
.venv\Scripts\python -m streammedic --text --show-all
.venv\Scripts\python -m streammedic --text --show-identifying
```

A short usage message:

```
.venv\Scripts\python -m streammedic --help
```

## Build the program

Pinned to the taskbar, a tool that runs inside `pythonw.exe` shows the Python logo and the
name "Python", because Windows takes both from the program file. So the tool is built into
its own program file. After the set-up above, run this from the repository root:

```
.venv\Scripts\python build_program.py
```

It uses PyInstaller and writes `dist\StreamMedic\StreamMedic.exe` as a windowed
program (no console) in one folder, with the project's icon and the product name and file
description "StreamMedic". The `build` and `dist` folders are ignored by Git.
`--dist` and `--work` choose other output and work folders.

Each build removes its own old output first, leaves out the Qt modules the program does
not use, writes the third-party notices and licence texts into the folder, and scans every
file for the building user's home-folder path, refusing the build if one holds it. The
program starts exactly as `python -I -m streammedic` does, with the same job object that ends
every process the tool started when it exits.

A test that runs a real build is skipped unless `STREAMMEDIC_RUN_BUILD_TEST` is set.

The logo is drawn by code: `.venv\Scripts\python -m streammedic.assets` rebuilds the icon,
its two previews and the installer's large picture in `src/streammedic/assets`.

## Build the installer

The installer packs the program folder into one file that installs for the current user.
It needs Inno Setup 6 (its compiler is `ISCC.exe`). From the repository root:

```
.venv\Scripts\python build_installer.py
```

It finds the compiler first, builds the program afresh, compiles `packaging\installer.iss`
and writes `dist\installer\StreamMedic-Setup-<version>.exe` and, beside it, a
`.sha256` file holding the file's checksum and its name. `--dist` and `--work` choose
other folders.

The version is typed in one place only, the `version` line of `pyproject.toml`. The
installer's name, the file properties and the entry in "Installed apps" are all made from
it. Names and identifiers are in `src/streammedic/release_facts.py`. A test fails if either is
written anywhere else.

Running the installer installs the program on the PC it runs on. Try it in a throwaway
Windows, such as Windows Sandbox, not on a working PC. A test that builds and compiles an
installer, and reads its file properties, icon and checksum without running it, is skipped
unless `STREAMMEDIC_RUN_INSTALLER_TEST` is set.

Making a release (tag, workflow, the check before publishing) is in
[RELEASING.md](RELEASING.md).

## Run the tests

From the repository root, after setting up:

```
.venv\Scripts\python -m pytest
.venv\Scripts\python -m flake8 .
.venv\Scripts\python -m black --check .
```

The tests run Qt without a screen and never show a window. Their test data is written by
hand; no output from a real machine is stored in the repository.

One test reads the documentation (`tests/test_documentation_paths.py`). It fails when
`README.md`, `TODO.md` or a file under `docs/` links to a file, a picture or a heading that
does not exist, writes a path that is not in the repository, or names a file the project
deleted.

## Make the window pictures

The pictures of the window in the README are made from invented records of a made-up home
PC, never from a scan:

```
.venv\Scripts\python tools\make_readme_screenshot.py
```

It runs the program's real rules and its real window without a screen, with no PowerShell
started, and writes `docs\images\window-hidden.png` ("Hide personal details" on, as the
window opens) and `docs\images\window-names-shown.png` (off). Run it again whenever the
window changes. Look at each picture before committing it. The pictures of the installer
and of Windows's own warning in `docs\images` were taken inside Windows Sandbox.

## Limits and known debt

- Events are read from the last 30 days only; see [HOW-IT-WORKS.md](HOW-IT-WORKS.md) for
  the entry limits of each query.
- The thresholds for warning and bad are starting choices and may need tuning after real
  use.
- Windows 11 only. Light theme only.
- There is no saved report and no copy button.
- The program is not signed, so Windows shows a warning on the first run of the
  installer, and a PC with Smart App Control turned on blocks it.
- The first release has been run on two real Windows 11 PCs, in a clean Windows Sandbox, and on
  GitHub's Windows build machines. On other hardware it may report a false problem or miss
  one. It has not been run under a standard (non-administrator) Windows account.
- Open work and cases that have not been checked yet are in [TODO.md](../TODO.md).
