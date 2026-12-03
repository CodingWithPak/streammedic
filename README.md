# PC Health Check

A small Windows desktop tool that reads the PC's own logs and status, then says
in plain English whether something is wrong and what to do about it. It shows
one verdict (a red, yellow or green light with a sentence) and, under it, what
each check found.

![The PC Health Check window with six findings and one open](docs/screenshot.png)

The picture is made from invented records by `tools/make_readme_screenshot.py`;
it shows no real PC.

## What it checks

Four checks, each read-only and run as a normal user:

| Check | What it looks at | Looks back |
|---|---|---|
| Crashes | Blue screens, unexpected shutdowns, application crashes and hangs (System and Application event logs) | 30 days |
| Services that keep stopping | Windows services that failed repeatedly (System event log) | 30 days |
| Devices with driver problems | Present devices whose status is not "working" | now |
| Disk and memory | Disk health, free space per drive, memory in use, low-memory events | now, and 30 days for events |

A check that cannot be done says that it could not be checked and why. A query
that Windows refuses (for example "access denied") is never read as "nothing
found": the check says Windows refused access. A check with nothing wrong shows
one "all good" line, and it claims only what it could read: a disk whose health
Windows reports as unknown is named as "could not be read", not as healthy, and
a fixed drive that reports no size (a locked BitLocker drive, for example) gets
the note `The free space of drive D: could not be read.` and the line no longer
says drives have room. Crashes says "No crashes" only when none were recorded;
a few below the warning level give `At least one crash or freeze was recorded in the last 30 days, below the warning level.`
Devices says `No device driver problems found.`; a device the user disabled
raises no warning. The Devices check also reads Windows' numeric problem code
(0 to 57; anything else is ignored), so two devices with different problem
codes are separate findings.

How events are counted. Windows can describe one incident with records of
different kinds (Kernel-Power 41, EventLog 6008, a blue-screen record) a few
minutes apart; those count once, as a blue screen when one of them is. Records
of the same kind are separate incidents however close together, so a PC that
resets three times during start-up has three unexpected shutdowns. A service
that times out logs 7009 and then 7000 for one failed start; a 7009 and a 7000
for the same service within 60 seconds count as one failure.

Every query reads a limited number of entries (see "Limits"). Critical System
events and application events are read separately, so a busy Application log
cannot push a blue screen out of view. When a query reaches its limit, the check
adds a note that it may have missed some entries.

## What it never does

- It changes nothing on the PC. Every command it runs is fixed in the code and
  only reads.
- It sends nothing over a network. The only file it looks for is Windows
  PowerShell, under the system folder that Windows itself reports
  (`GetSystemDirectoryW`); no environment variable, such as `SystemRoot`, is
  used to find it, so a variable pointing at a link or a share is never
  followed. Paths found in event records (a UNC path, that is two back slashes,
  a server and a share, or any other) are used as text only and never looked
  up. `Create Desktop Shortcut.bat` runs before Python and still starts
  PowerShell through `%SystemRoot%`.
- It needs no administrator rights and never asks for a password.
- It stores nothing: no settings file, no history, no saved report.
- Nothing keeps running after the window closes. Closing the window, even during
  a scan, hides it at once, ends the scan, ends every PowerShell process the
  tool started and confirms each has ended before the program exits. If a
  PowerShell process is still being created at that moment, the program waits
  for it (up to 10 seconds) and ends it as soon as it exists. Beyond those
  waits, the program puts itself in a Windows job object when it starts (window
  and text mode alike), so Windows itself ends every process the tool started
  when the tool exits, however it exits. If Windows does not allow the job (for
  example inside another job that forbids it), the tool still runs and the
  waits remain the guard.

## Set up

Requires Python 3.12 or newer on Windows 11. Run these two commands once, from
the repository root:

```
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

The second command installs the project itself (editable) with its one runtime
dependency, PySide6 (the window toolkit), and the development tools (pytest,
flake8, black).

## Start

Double-click `PC Health Check.bat` in the repository root. It starts the built
program (see "Build the program") when it exists and was built from the current
source, and otherwise the window with the project's own environment, so an
out-of-date build is not started while the source can start. When the
environment is missing or cannot run, it starts the built program, older or
not: an older program is better than none. Either way no console window stays
open. If there is no built program and the environment is not set up, it
prints the two commands above and waits for a key.
It runs Python in isolated mode (`-I`), so a file called `pchealth.py` in the
folder it is started from is never run in its place.

Or, from the repository root, in a terminal:

```
.venv\Scripts\python -m pchealth
```

The window opens at once and scans while it shows a small pencil loop (drawn
still if Windows is set to show no animations). When the scan ends it shows the
verdict, then the checks and what was found, worst first. Select a finding
(click, or Tab to it and press Enter or Space) to open what it means and the
numbered steps. "Scan again" runs a new scan.

To print the result as plain text instead of opening a window:

```
.venv\Scripts\python -m pchealth --text
```

It prints a verdict line, then each check. The verdict line uses the same words
as the window, for example `Verdict: Yellow. One thing needs attention. 4 of 4
checks ran.`; when no check could run it says `Verdict: no light. Nothing could
be checked.` It exits with code 0 whenever the scan ran, whatever the light. Press Ctrl+C to cancel. A short usage message:

```
.venv\Scripts\python -m pchealth --help
```

## Recent results and "Show all results"

By default the tool shows what happened in the last 7 days before the scan,
plus anything that is true right now (a full drive, a device problem, a disk
that is not healthy). Older findings from the 30-day look-back are left out of
the list, but not out of the light: the light still describes the whole PC, and
the sentence says what is hidden and how serious it is, for example
`Nothing new in the last 7 days. One older problem is hidden.` A check whose
findings are all older says so in its own line; a check with some older
findings lists the recent ones and adds a line such as
`One older warning is hidden.`

The window has a second switch in the footer, "Show all results". It is off
when the window opens, "Scan again" leaves it as it is, and switching it shows
the same scan again without scanning again. In text mode the same choice is an
option; when anything is hidden, the output ends with
`Use --show-all to see older results.`

```
.venv\Scripts\python -m pchealth --text --show-all
```

A grouped finding is judged by its most recent event and keeps its 30-day
wording, so with "Hide personal details" on, a recent group can count older
members too. The time of the scan is read once when it starts and is not
stored; nothing is written anywhere.

## Build the program

Pinned to the taskbar, a tool that runs inside `pythonw.exe` shows the Python
logo and the name "Python", because Windows takes both from the program file.
So the tool can be built into its own program file. After the set-up above,
double-click `Build Program.bat` (or run `.venv\Scripts\python build_program.py`
from the repository root). It uses PyInstaller, which is in the `dev` extra,
and writes `dist\PC Health Check\PC Health Check.exe` as a windowed program
(no console) in one folder, with the project's icon and the product name and
file description "PC Health Check". The `build` and `dist` folders are ignored
by Git. The program starts exactly as `python -I -m pchealth` does, with the
same job object that ends every process the tool started when it exits.

Run `PC Health Check.bat` or `Create Desktop Shortcut.bat` afterwards and both
use the built program. The text mode stays with Python:
`.venv\Scripts\python -m pchealth --text`.

Each build writes `source-fingerprint.txt` beside the program: one SHA-256 over
the files in `src\pchealth` and `packaging\entry.py`. A failed build leaves no
stamp. `.venv\Scripts\python build_program.py --check` prints one line and
exits 0 when the build matches the source, 1 when it is out of date or has no
stamp, and 2 when there is no build; the launcher uses it, and a test fails
with `Run "Build Program.bat".` while an out-of-date build is in `dist`. The
desktop shortcut starts the built program directly, so rebuild after a change.

A freshly built program is unsigned, so antivirus software or Windows
SmartScreen can flag it. If that happens, the tool is still the one built from
this repository's source; the build can be repeated at any time. A test that
runs a real build is skipped unless `PCHEALTH_RUN_BUILD_TEST` is set.

## Desktop shortcut

Double-click `Create Desktop Shortcut.bat` once. It puts `PC Health Check.lnk`
on your Desktop (it asks Windows where the Desktop is, so a Desktop moved by
OneDrive works too). The shortcut shows the logo and starts the built program
(`dist\PC Health Check\PC Health Check.exe`) when it exists. When the program
has not been built, the script says so, says how to build it, and points the
shortcut at the project's own windowless Python in isolated mode instead. The
shortcut also carries the taskbar identifier the window sets, so a pinned
shortcut keeps the logo. Running the script again replaces the shortcut
instead of making a second one. If neither the built program nor the
environment exists, it prints the two set-up commands and makes nothing.

To remove the shortcut, delete `PC Health Check.lnk` from the Desktop. The
script changes no setting and writes nothing else: if the Desktop folder does
not exist, it makes no folder, writes nothing and ends with an error. It starts
Windows PowerShell by its full path under the Windows folder, so a program of
the same name in the current folder is never run.

The logo is drawn by code: `python -m pchealth.assets` rebuilds the icon and
its two previews in `src/pchealth/assets`.

## Hide personal details

The window has a switch, "Hide personal details", which is on every time the
window opens. Text mode behaves the same way unless asked otherwise:

```
.venv\Scripts\python -m pchealth --text --show-identifying
```

With the switch on, every character the tool shows (in the window and in text
mode, in findings and in "could not check" lines) comes from the tool's own
code: its sentences, its fixed lists, and numbers and dates it reads and
formats itself. Nothing typed by a person or an installer is copied to the
screen. Switching it off or on shows the same scan again without scanning
again; switching it on replaces everything on screen.

What hidden mode shows:

- A service only by a name from a fixed list of known service display names
  (the services that ship with Windows, plus a short list of common products
  such as `Steam Client Service`). The whole display name must equal a list
  entry, case and outer spaces ignored; the list's spelling is shown. Any
  other service is "a service", and several are counted: `In the last 30 days
  these services failed: Windows Audio, 4 times; 2 other services, 8 times in
  all.`
- A program only by a file name from a fixed list of known programs
  (`svchost.exe`, `python.exe`, `ffmpeg.exe`, `chrome.exe` and so on);
  otherwise "a program". A folder is never shown. "Windows component" is
  claimed only when the event's path shows the file ran from the Windows
  folder or its `System32` or `SysWOW64` folder; that check runs inside the
  fixed PowerShell command and only its yes or no leaves it. A component's
  name from any other folder is an ordinary program. With the switch off,
  program names are shown in lower case (the letters A to Z only), because
  the crashes query counts `Editor.exe` and `editor.exe` as one program. A
  crash or freeze whose event holds an empty path is still counted, as "a
  program", with the switch on or off.
- A device by its kind and a maker from a fixed list: `A MediaTek Bluetooth
  adapter has a driver problem`. The kind comes from the Windows device class
  and the bus; the maker from the `Manufacturer` field, matched with whole
  words against the list, which prints its own spelling (`Intel Corporation -
  Robin's lab` gives `Intel`). The problem code is shown only when it is one
  Windows can give (1 to 57).
- A disk by its kind and a maker from the same list (`A Samsung disk is not
  healthy`), never its model, serial number or label, with a health word of
  the tool's own.
- A drive by its letter only when Windows gives exactly one letter A to Z;
  otherwise "a drive". Free space as a rounded figure: `Drive C: has 4% free
  (about 19 GB).`
- A check that could not run: `The reason is not shown while personal details
  are hidden.` No PowerShell or error text is shown.

What it discloses on purpose: which checks found something, counts, dates,
drive letters, rounded sizes and percentages, problem codes, and the names
from the fixed lists. Together these can still say something about a PC (for
example that it has a MediaTek Bluetooth adapter and runs Steam). The order of
the findings is fixed by the tool and does not follow the order of the
records Windows returned, and findings that read the same are grouped.

How this is checked. Each finding holds its own text, built from the lists,
and apart from it the findings with the real names. The report a view gets
with the switch on is a separate kind of report that holds no real name at
all; a report with real names cannot be shown with the switch on. The promise
holds for the two ways the program is started, the window and text mode.
Code that rebuilds a report from findings already converted with names can
still print them. Generated
tests feed hostile names (account names, addresses, serial numbers, paths,
markup, control characters, look-alike letters, very long text, list entries
next to other text, `Steam Steam Steam`) through all four checks and check
that the hidden report is exactly the one the same records give with clean,
invented names; that swapping one unknown name for another changes nothing;
and that shuffling the records changes nothing.

Known limits:

- When a crash event's path is only a file name, with no folder (such as
  `svchost.exe`), the program's class comes from that name alone, so a
  program named like a Windows component counts as one. A crash event whose
  path is empty is counted as a program with no name, shown as "A program"
  with the switch on and off.
- A person who gives a service exactly the display name of a listed one (or
  names a program file exactly like a listed one) is shown under that name.
- Hidden mode names less than before: a service, program, disk or drive not
  in the lists is not named at all. Switch the hiding off on a private screen
  to see the real names.

With the switch off, the real names are shown as Windows gives them, except
that program names are in lower case.

## How it is built

The program is the package `pchealth` (under `src`). Reading Windows, judging
what was read, choosing the text to show and drawing the window are separate pieces, so
each can be tested and replaced alone.

```mermaid
flowchart TD
    launcher["PC Health Check.bat"] --> cli["__main__.py"]
    cli --> containment["containment.py"]
    cli --> children["children.py"]
    cli --> window["window/"]
    cli --> textview["textview.py"]
    window --> scan["scan.py"]
    window --> children
    textview --> scan
    window --> verdict["verdict.py"]
    textview --> verdict
    scan --> collectors["collectors/"]
    collectors --> powershell["powershell.py"]
    collectors --> lookback["lookback.py"]
    powershell --> children
    children --> windows(("Windows"))
    scan --> children
    scan --> devicekind["devicekind.py"]
    devicekind --> devicemaker["devicemaker.py"]
    scan --> rules["rules/"]
    rules --> devicetext["devicetext.py"]
    devicetext --> devicekind
    devicetext --> devicemaker
    rules --> programkind["programkind.py"]
    rules --> servicenames["servicenames.py"]
    rules --> lookback
    rules --> verdict
    rules --> model["model.py"]
    verdict --> model
    scan --> model
    textview --> model
```

`window/` is the window: `app.py` builds it from `findings.py` (the list of
checks), `switch.py`, `verdictlight.py`, `workingmark.py` (the pencil loop) and
`worker.py` (the scan thread), all drawn with `theme.py`.

- `collectors/` ask Windows one fixed question each and return plain records.
  `powershell.py` runs one fixed, read-only command with a time limit; every
  error stops the command, so it returns parsed JSON or a reason it could not
  be done, never an empty answer for a refused query. `lookback.py` holds the
  30-day look-back that the queries and the sentences share.
- `children.py` starts each PowerShell process and owns it until it is
  confirmed ended, with a limit on how much output is read. `containment.py`
  puts the program in a Windows job object at start, so its children end with
  it.
- `rules/` turn records into findings (severity, what was found, what it means,
  what to do). They are pure functions with named thresholds.
  `programkind.py` tells the crashes rule what sort of program crashed and
  holds the fixed list of program names that may be shown; `servicenames.py`
  holds the fixed list of service display names that may be shown.
- `devicekind.py` gives a device's kind from fixed class and bus tables and,
  with the switch on, replaces each device record with one that holds only
  table values. `devicemaker.py` matches the `Manufacturer` field against
  the fixed list of makers. `devicetext.py` turns maker and kind into words
  ("a MediaTek Bluetooth adapter") and lists every text they can make.
- `model.py` holds the shapes: findings, check results and the report with its
  overall light (red if any finding is bad, yellow if any is a warning, green
  otherwise). A view is handed the raw `Report` and converts it itself with
  `Report.shown`, on every call: with the switch on, into text made only of
  the tool's own words; with it off, into text with the real names. No
  prepared text is passed to a view.
- `scan.py` runs the collectors, then the rules, and returns one report.
- `verdict.py` holds the verdict words (sentence, line, light) that both views
  use. `textview.py` prints a report as plain text. `window/` shows it, running
  the scan on a worker thread so the window stays responsive.

Text read from Windows logs is shown as plain text only. It is never run and
never used to build a command.

## Run the tests

From the repository root, after setting up:

```
.venv\Scripts\python -m pytest
.venv\Scripts\flake8 .
.venv\Scripts\black --check .
```

The tests run Qt without a screen and never show a window. Their test data is
written by hand; no output from a real machine is stored in the repository.

## Limits and known debt

- Events are read from the last 30 days only.
- Entry limits per query: 200 critical System events and 500 application
  events (crashes), 200 service events, 200 devices with a problem, 64 disks,
  64 drives and 200 low-memory events. A query that reaches its limit adds a
  note to its check. PowerShell output above 4 MiB is not read; the check says
  it could not be done.
- The thresholds for warning and bad are starting choices and may need tuning
  after real use.
- Windows 11 only.
- Light theme only; the window ignores the system's dark mode.
- There is no saved report and no copy button.
- With the switch on, only names from the fixed lists are shown, so most
  findings do not name the model, program or service (see above).
- Two known defects in the crashes query, open work and unverified cases are
  listed in [TODO.md](TODO.md).

## Licence

MIT. See [LICENSE](LICENSE).
