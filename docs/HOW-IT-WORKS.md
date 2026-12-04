# How StreamMedic works

What each check looks at, how events are counted, what the window shows by default,
and the pieces the program is made of. For what it never does, see
[PRIVACY.md](PRIVACY.md). For building and testing it, see
[DEVELOPING.md](DEVELOPING.md).

## What it checks

Four checks, each read-only and run as a normal user:

| Check | What it looks at | Looks back |
|---|---|---|
| Crashes | Blue screens, unexpected shutdowns, application crashes and hangs (System and Application event logs) | 30 days |
| Services that keep stopping | Windows services that crashed, failed to start, or reported an error and stopped, repeatedly (System event log) | 30 days |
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

What the services check says. Windows records three kinds of service stop, and
the kind is decided from the event number in one place
(`src/streammedic/rules/services.py`, `record_kind`): it crashed (7031, 7034, "terminated
unexpectedly"), it did not start (7000, and 7009 for a timeout), or it reported
an error and stopped (7023 with a Windows error, 7024 with a code of the
service's own). A finding's level counts all of one service's incidents
together, whatever their kinds: a Warning at 3 and a Problem at 8 in 30 days.
Its words say which kinds Windows recorded: "keeps crashing", "keeps failing to
start", "keeps reporting an error and stopping", or "keeps stopping" with a
count of each kind when they are mixed. The step "reinstall that software" is
not offered for a service on the fixed list of Windows services.

The exemption table. A record that is known to be harmless is not an incident:
it is not counted, not shown and does not change the light. The table has one
home, `src/streammedic/serviceexemptions.py`; each row is one Windows service
(spelled as in the fixed list in `servicenames.py`), event 7023 and one Windows
error code. The code is read only from a whole, uncut value written as Windows
writes it (`%%50`); the HRESULT form of a Win32 error (`%%2147942450`, that is
0x80070032) is read as that Win32 code (50); anything else is never exempt.
Event 7024 is never exempt, because its code belongs to the service. Today
there is one row: Downloaded Maps Manager, code 50 ("The request is not
supported"), seen two minutes after each boot on a PC without the Maps app and
on a clean Windows Sandbox. A row is added only with a real record as its
evidence, written in a comment above it; `tests/test_false_alarms.py` fails for
a row without an evidence comment, for a service that is not on the list of
Windows services and for any event other than 7023.

Crashed programs in Windows' own folders. The crashes collector says whether
a program ran from the Windows folder, System32 or SysWOW64 (an exact folder
comparison made inside PowerShell; the path never leaves it). Only a name on
the fixed list of Windows components (`cleanmgr.exe` is) is described as part
of Windows ("The Windows component cleanmgr.exe keeps crashing"). The folder
shows where a program ran, not who made it, so any other program there, unless
its name is a tool's (`cmd.exe`, for example, which other programs start), is
described as a program that runs from a Windows folder, which may be part of
Windows or a helper installed by a device's maker: "The program <name>, which
runs from a Windows folder, keeps crashing" with hiding off, and "A program
that runs from a Windows folder keeps crashing" with hiding on unless its name
is on the fixed list of programs.

Every query reads a limited number of entries (see "Limits"). Critical System
events and application events are read separately, so a busy Application log
cannot push a blue screen out of view. When a query reaches its limit, the check
adds a note that it may have missed some entries.

How figures are rounded. A warning or a problem is decided on the exact whole
numbers Windows gives (bytes, kilobytes), never on a shown figure. Every shown
figure is rounded once, from the exact value, to the precision it is shown at,
with whole numbers only, and a tie rounds up. With "Hide personal details" off,
free space is shown to the nearest tenth (`9.5% free`, `18.5 GB`); with it on,
and for memory in use, to the nearest whole number (`9% free`, `about 18 GB`).
Each form is right for its own precision and is not made from the other, so a
drive with 9.46% free shows `9.5%` with hiding off and `9%` with it on, and
18.46 GB free shows `18.5 GB` and `about 18 GB`. When the exact free space is
under a level's edge (5% or 10%) but the shown figure equals that edge, the line
says so: `has just under 5% free` with hiding on, `has just under 5.0% free` with
it off. Every other line reads as above, so one figure is never shown at two
levels.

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
.venv\Scripts\python -m streammedic --text --show-all
```

A grouped finding is judged by its most recent event and keeps its 30-day
wording, so with "Hide personal details" on, a recent group can count older
members too. The time of the scan is read once when it starts and is kept in
memory only; it is not stored. The program itself writes no file; Windows
PowerShell, which it uses to read, may update a cache of its own (see
[The PowerShell cache](PRIVACY.md#the-powershell-cache)).

## How it is built

The program is the package `streammedic` (under `src`). Reading Windows, judging
what was read, choosing the text to show and drawing the window are separate pieces, so
each can be tested and replaced alone.

```mermaid
flowchart TD
    cli["__main__.py"] --> containment["containment.py"]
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
    rules --> figures["figures.py"]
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
- Each collector names, beside its command, the Windows modules that command
  uses (`MODULES`). Every command turns PowerShell's module auto-loading off
  and imports only those modules, each by its full path in the modules folder
  of PowerShell's own home (`$PSHOME\Modules`). No module folder is searched
  for a command, so a module installed elsewhere cannot stand in for a Windows
  command, and PowerShell does not first analyse every installed module (on a
  machine with many large modules that took over 20 seconds in each process
  and passed the 30-second limit). A command whose module is not on its list
  fails with "command not found" and the check says it could not be done;
  a listed module that is not on the PC fails its import, and the check says
  so with a reason of its own ("PowerShell could not find a Windows module
  this check needs").
  `tests/test_module_lists.py` checks each list against the commands its
  script really uses. Windows' own Storage manifest builds the path of a file
  it loads from the `windir` setting, so the child's `windir` and
  `SystemRoot` are set from the Windows folder that Windows reports, never
  taken from the parent; the same test fails for any environment variable a
  listed module's manifest reads that the child would inherit.
- `children.py` starts each PowerShell process and owns it until it is
  confirmed ended, with a limit on how much output is read. `containment.py`
  puts the program in a Windows job object at start, so its children end with
  it.
- `rules/` turn records into findings (severity, what was found, what it means,
  what to do). They are pure functions with named thresholds.
  `programkind.py` tells the crashes rule what sort of program crashed and
  holds the fixed list of program names that may be shown; `servicenames.py`
  holds the fixed list of service display names that may be shown.
  `figures.py` is the one place a figure is rounded for display.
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

- `running.py` makes a named Windows mutex (a marker that only exists while a
  program runs) for the whole life of the program. The installer and the
  uninstaller look for it and ask for the program to be closed first.
  `release_facts.py` holds the program's name and identifiers, written once for
  the program, the build and the installer.

Text read from Windows logs is shown as plain text only. It is never run and
never used to build a command.

## Limits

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
  findings do not name the model, program or service (see
  [PRIVACY.md](PRIVACY.md)).
- Open work and cases that have not been checked yet are listed in
  [TODO.md](../TODO.md).
