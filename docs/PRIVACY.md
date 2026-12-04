# Privacy: what StreamMedic never does

The promises the program keeps, and how each is kept and checked. The short version is
in the [README](../README.md#what-it-never-does).

## What it never does

- The program itself changes no setting and writes no file. Every command it
  runs is fixed in the code and only reads. One thing is not the program's own
  doing: see "The PowerShell cache" below.
- It sends nothing over a network. The only file it looks for is Windows
  PowerShell, under the system folder that Windows itself reports
  (`GetSystemDirectoryW`); no environment variable, such as `SystemRoot`, is
  used to find it, so a variable pointing at a link or a share is never
  followed. Paths found in event records (a UNC path, that is two back slashes,
  a server and a share, or any other) are used as text only and never looked
  up.
- It needs no administrator rights and never asks for a password.
- The program itself stores nothing: no settings file, no history, no saved
  report.
- Closing the window, even during a scan, hides it at once, ends the scan, ends
  every PowerShell process the tool started and confirms each has ended before
  the program exits. If a PowerShell process is still being created at that
  moment, the program waits for it (up to 10 seconds) and ends it as soon as it
  exists. Beyond those waits, the program puts itself in a Windows job object
  when it starts (window and text mode alike), so Windows itself ends every
  process the tool started when the tool exits, however it exits. This holds
  only when Windows allows the job. If it does not (for example inside another
  job that forbids it, as on some managed PCs), the tool still runs and the
  waits are the only guard. Then a PowerShell process that is still being
  created when both waits have run out could outlive the window. This has not
  been seen, and it has not been tried on a PC that refuses the job object.

## The PowerShell cache

The program starts Windows PowerShell (`powershell.exe`) to read event logs and
device status. Windows PowerShell keeps a cache of its own, the module analysis
cache, in the user's profile (`%LOCALAPPDATA%\Microsoft\Windows\PowerShell`),
and may update it whenever it runs, as it does for any program that uses it. The
program does not write that file and does not choose what goes into it. The
promises above say "the program itself" for this reason: they do not cover
what Windows PowerShell does for itself.

Each command also turns PowerShell's module auto-loading off and imports
only the Windows modules it names, by their full path in PowerShell's own
folder. PowerShell then searches no other module for a command, and no
module from outside Windows' own folder is loaded. Whether PowerShell still
updates its cache is its own doing; the program does not rely on it either
way.

The program could tell PowerShell to use no cache, by setting the child
process's `PSModuleAnalysisCachePath` to `NUL`. That was measured: a scan took
about 2.7 seconds longer (median of three runs, 3.3 seconds against 6.0
seconds). The program does not do it.

## Hide personal details

The window has a switch, "Hide personal details", which is on every time the
window opens. Text mode behaves the same way unless asked otherwise:

```
.venv\Scripts\python -m streammedic --text --show-identifying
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
  other service is "a service", and several are counted: `In the last 30 days,
  Windows Audio crashed 4 times; 2 other services crashed 8 times in all.`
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

## The installer

The installer and the uninstaller make the same promises as the program.

- **No administrator rights.** The installer installs for the current user only, into
  that user's own programs folder (`%LOCALAPPDATA%\Programs\StreamMedic`). It never
  asks Windows for administrator rights.
- **No network connection.** In Windows Sandbox, a network log was sampled once a second
  during an install, a full scan, closing the program and an uninstall. It showed no
  connection opened by the installer, the program or the programs the program started.
  Windows' own SmartScreen did contact Microsoft about the downloaded file; that is
  Windows, not this program. Sampling once a second can miss a very short connection.
- **Nothing left behind.** After an uninstall in Windows Sandbox, the program folder, both
  shortcuts and the entry in "Installed apps" were gone, and nothing named for the program
  remained under the user's `AppData` folder.
- **Not running during a change.** While the program is open, the installer and the
  uninstaller stop and ask for it to be closed first, so files are never replaced under a
  running copy.

These were checked in Windows Sandbox on 2026-12-03, on the release candidate. They have
not been checked on a second real PC.

