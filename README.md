# StreamMedic

StreamMedic looks at your Windows 11 PC and tells you in plain English whether anything is wrong and what to do about it. It only reads. The program itself changes no setting and writes no file, and it sends nothing over the network. It reads through Windows PowerShell, which may update a cache of its own ([details](docs/PRIVACY.md#the-powershell-cache)).

[Download](https://github.com/CodingWithPak/streammedic/releases/latest) · [What it checks](#what-it-checks) · [Privacy](docs/PRIVACY.md)

<img src="docs/images/window-hidden.png" width="450" alt="The StreamMedic window: a red light, the sentence 'Five things need attention.', a list of findings, and one finding open with its steps.">

The picture shows invented findings for a made-up PC.

## What you get

StreamMedic is built for people who stream. With "Hide personal details" on, which is how the window opens, it is safe to show on a stream or in a screenshot ([how that works](docs/PRIVACY.md#hide-personal-details)). This version checks the PC itself. A check for OBS, the streaming program, is planned and is not in this version.

- One light, red, yellow or green, with one sentence that says what it means.
- Under it, what each of four checks found, worst first.
- For each finding, what it means and numbered steps to take.
- A switch, "Hide personal details", that is on every time the window opens.
- A text mode that prints the same result as text, for people who want it. It needs
  somewhere to send the text; see [Text mode](#text-mode).
- No account, no settings and no saved files. Closing the window ends the program.

## What it checks

| Check | What it looks at |
|---|---|
| Crashes | Blue screens, unexpected shutdowns, and programs that crashed or stopped responding, in the last 30 days |
| Services that keep stopping | Windows services that crashed, failed to start, or reported an error and stopped, again and again, in the last 30 days |
| Devices with driver problems | Devices that Windows reports as not working |
| Disk and memory | Disk health, free space on each drive, memory in use, and low-memory events |

A check that cannot be done says so and says why. It never reports "nothing wrong" for
something it could not read. The details are in [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md).

## Install

### Download and run

This needs Windows 11, 64-bit. It needs no Python and no terminal. The installer is about
22 MB, and the installed program takes about 70 MB.

1. Open <https://github.com/CodingWithPak/streammedic/releases/latest> and download
   `StreamMedic-Setup-<version>.exe`, where `<version>` is the version number shown
   on that page.

   Your browser may warn that the file is not commonly downloaded and ask whether to keep
   it. If it does, choose "Keep". This step has not been tried here, so the words on your
   browser may differ.

   To check the download (optional), also download the `.sha256` file beside it. In
   PowerShell, in the folder that holds both files, run
   `Get-FileHash .\StreamMedic-Setup-*.exe -Algorithm SHA256` and compare the
   result with the text in the `.sha256` file. Capital and small letters count as the same.
2. Open the downloaded file. Windows shows a blue box titled "Windows protected your PC".
   Choose "More info".

   ![The blue box "Windows protected your PC", with a "More info" link and a "Don't run" button.](docs/images/smartscreen-1.png)

3. The box now names the file and says "Publisher: Unknown publisher". Choose "Run anyway".

   ![The same box after "More info", with the buttons "Run anyway" and "Don't run".](docs/images/smartscreen-2.png)

4. The installer asks one question: whether to put an icon on the Desktop. It is ticked.
   Choose "Next", then "Install".

   ![The installer's page "Select Additional Tasks", with "Create a desktop shortcut" ticked.](docs/images/installer-tasks.png)

   ![The installer's page "Ready to Install", listing the Desktop shortcut.](docs/images/installer-ready.png)

5. The last page offers to start StreamMedic. Choose "Finish". The program is now in the
   Start menu, and on the Desktop if you left that box ticked.

   ![The installer's last page, with "Launch StreamMedic" ticked.](docs/images/installer-finished.png)

The installer installs for your user account only, into your own programs folder. It
never asks for administrator rights.

If StreamMedic is open while you run the installer, for example to update it, the
installer asks you to close it first:

![A message saying Setup has detected that StreamMedic is currently running, with OK and Cancel.](docs/images/installer-close-program.png)

Close the program, then choose "OK". To update, run the newer installer. If an update is
cancelled halfway, run the installer again.

**Why Windows warns you.** The installer is not signed. Signing a program costs money or
needs the publisher's legal name, and this project has not done either yet. Windows shows
this box for programs it does not recognise. It does not mean the file was found to be
harmful. To be sure the file is the one that was released, compare its checksum as
described in step 1.

**If Windows says Smart App Control blocked it.** That PC has a stricter setting, and this
version cannot run there yet. Windows gives no way past it for an unsigned program.

### From source

For developers. This needs Windows 11, Python 3.13 or newer, and Git. Run these in a new
shell:

```
git clone https://github.com/CodingWithPak/streammedic.git
cd streammedic
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

Nothing is installed outside `.venv`. Then start the window, or print the result as text:

```
.venv\Scripts\python -m streammedic
.venv\Scripts\python -m streammedic --text
```

Building the program folder and the installer, running the tests and making a release are
in [docs/DEVELOPING.md](docs/DEVELOPING.md).

## First minute

1. Start StreamMedic from the Desktop icon or the Start menu. The window opens and
   scans at once.
2. Read the top. The light and the sentence say the same thing. Green means no check found
   a problem. Yellow means at least one warning. Red means at least one problem. If no
   check could run, there is no light and the sentence says "Nothing could be checked."
3. Open a finding to read what it means and the steps to take: click it, or press Tab to it
   and then Enter or Space.
4. "Hide personal details" is on every time the window opens. While it is on, the window
   names no program, service, device or disk that is not on a fixed list the program carries,
   so a screenshot or a shared screen does not show what is on your PC. Switch it off on a
   private screen to see the real names. Nothing is scanned again when you switch it.

   ![The same window with "Hide personal details" off, showing real names: a program file, a service and a device.](docs/images/window-names-shown.png)

5. The window shows what happened in the last 7 days, and anything that is true right now,
   such as a full drive. Older findings are left out of the list but still count toward the
   light, and the sentence says what is hidden. "Show all results" shows them. "Scan again"
   runs a new scan.

The window pictures in this file come from invented records, so they show findings your PC
may not have.

## Text mode

The text mode prints the same result as the window, as plain text. In the source
checkout, the commands are in [From source](#from-source).

The installed program is a windowed program, so it has no terminal of its own, and its
text needs somewhere to go. Send it to a file. In PowerShell, from the installed
folder, run:

```
cd "$env:LOCALAPPDATA\Programs\StreamMedic"
$run = Start-Process -FilePath ".\StreamMedic.exe" -ArgumentList "--text" -RedirectStandardOutput "$env:TEMP\streammedic.log" -Wait -NoNewWindow -PassThru
$run.ExitCode
```

Then open `streammedic.log` in your temporary folder. The exit code is 0 when the text
was written. Without a place to send the text, the installed program exits with code 3,
prints nothing and does not scan. Do not start it with `& ".\StreamMedic.exe" --text >
file` in PowerShell: with a windowed Python program, PowerShell did not wait for it and the
file stayed empty.

What was tried. From a source checkout, `python -m streammedic --text > file` wrote the text
and exited with code 0. The installed program was run in Windows Sandbox with its output
redirected to a file (exit code 0) and without (exit code 3). The `Start-Process` lines
above were run on the installed program in Windows Sandbox, as written: they printed 0
and the log held the report.

## Remove it

Open Settings, then Apps, then Installed apps. Find "StreamMedic", choose the three
dots beside it, and choose Uninstall.

![Windows Settings, Installed apps: the StreamMedic entry with its version and size.](docs/images/installed-apps.png)

This removes the program folder, the Start menu entry, the Desktop icon and the entry in
"Installed apps". In Windows Sandbox, nothing named for the program remained under the
user's `AppData` folder afterwards. The program keeps no settings and no data, so there is
nothing else to delete. If the program is open, the uninstaller asks you to close it first.

## What it never does

- The program itself changes no setting and writes no file. Every command it runs is fixed
  in the code and only reads. It reads through Windows PowerShell, which may update its own
  module cache in your user profile, as it does for any program that uses it.
  [Details](docs/PRIVACY.md#the-powershell-cache)
- It sends nothing over a network. A network log taken during an install, a scan, closing
  the program and an uninstall showed no connection opened by the installer or the program.
  Windows itself contacted Microsoft about the downloaded file, which is Windows, not this
  program. [Details](docs/PRIVACY.md#the-installer)
- It needs no administrator rights and never asks for a password.
- The program itself stores nothing: no settings file, no history, no saved report.
- Closing the window ends the scan and every process the program started. This holds
  without exception only where Windows lets the program put itself in a job object. Where
  it does not, which can happen on a managed PC, a PowerShell process that is still being
  started when the waits run out could outlive the window.
  [Details](docs/PRIVACY.md#what-it-never-does)
- With "Hide personal details" on, every word on screen comes from the program's own
  sentences and fixed lists. [Details](docs/PRIVACY.md#hide-personal-details)

## Known limits

- This is the first release. It has been run on two real Windows 11 PCs, in a clean
  Windows Sandbox, and on GitHub's Windows build machines. On other hardware or setups it may
  report something that is not a real problem, or miss something. If that happens, please
  [open an issue](https://github.com/CodingWithPak/streammedic/issues). It has not been run
  under a standard (non-administrator) Windows account.
- It is for Windows 11 only. The installer is set to stop on an older Windows and install
  nothing; that stop has not been tried on an older Windows.
- The installer is not signed. Windows shows a warning, and a PC with Smart App Control
  turned on blocks it.
- The fixed lists of service and program names are in English. A name that is not on a list
  is not shown while personal details are hidden.
- The window is light only. There is no saved report and no copy button.
- Events are read from the last 30 days only.
- It does not yet check OBS or any streaming software, despite the name.

Open work and cases not yet checked are in [TODO.md](TODO.md).

## How it is built

The program is Python, with PySide6 for the window. Reading Windows, judging what was read,
choosing the words and drawing the window are separate pieces, so each can be tested and
replaced alone. The window and the text mode are two views of one report. The build and
the installer package the same code.

```mermaid
flowchart LR
    windows(("Windows")) --> collectors["collectors: ask Windows<br/>one fixed question each"]
    collectors --> rules["rules: turn records<br/>into findings"]
    rules --> model["model: findings and<br/>the report's light"]
    model --> window["window view"]
    model --> text["text view"]
    window -.-> build["build_program.py:<br/>program folder"]
    text -.-> build
    build --> installer["build_installer.py:<br/>installer"]
```

Workflows in `.github/workflows` run the tests on each change, and build the installer and
make a draft release from a version tag, on GitHub's own machines. The steps of a release
are in [docs/RELEASING.md](docs/RELEASING.md).

## Documentation

- [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md): what each check looks at, how events are
  counted, recent and older results, and the pieces of the code.
- [docs/PRIVACY.md](docs/PRIVACY.md): what the program never does, how "Hide personal
  details" works, and what the installer does.
- [docs/DEVELOPING.md](docs/DEVELOPING.md): running from source, building, testing and
  making the window pictures.
- [docs/RELEASING.md](docs/RELEASING.md): putting out a new version.
- [TODO.md](TODO.md): what is done, what is not checked yet, and what may come next.

## Licence

The code is released under the MIT licence; see [LICENSE](LICENSE). The program folder also
holds the licences of the packages it contains, including PySide6 and Qt under the LGPL, in
`THIRD-PARTY-NOTICES.txt`.
