# To do

Where the project stands and what is left, so work can be picked up later. Newest state
first. Each item says why it is open.

## State

- The tool works: four checks, a window, a text mode and a built program
  (`build_program.py`).
- With "Hide personal details" on, every text is built from the tool's own sentences,
  fixed lists, and numbers and dates it formats. The choice is set in one place
  (`scan.build_report`) and kept on the report.
- `python -m pytest` passes; `flake8` and `black` are clean.
- The code was reviewed by a model from another vendor in fifteen rounds. No finding ranked
  "should" or above is open. The follow-ups of the earlier rounds are done.

## Known limits (by design)

- **A file name containing a soft hyphen, or another character that cannot be seen, is a
  different file name** and is counted apart from the name without it. The crashes command
  makes one normalised value from an event's path (ASCII space and tab trimmed, A to Z in
  lower case) and compares it exactly. Do not add special cases to that rule; the class
  check `tests/test_crash_path_class.py` holds it.
- **PowerShell's module search is limited, not closed.** The child gets a module path of
  the PowerShell home's modules folder only (taken on 2026-12-03, once declined); Windows
  PowerShell itself adds the Program Files modules folder, which Windows reports. Its module
  cache stays at the default place: pointing it at `NUL` was measured and made the scan
  about 2.7 seconds slower (median of three runs, 3.3 s against 6.0 s).
- **Program names are shown in lower case** when names are shown, for the same reason.
- **The date of an unexpected shutdown** is the date Windows recorded it, which is the next
  start; the line says "recorded on".
- **The promise about hiding** is kept at the program's two entry points, the window and
  text mode (stated in the README). Code that rebuilds a report from findings already
  converted with names can still print them.

## Declined

- **A service whose display name is only digits.**

## Before this goes public

The steps of a release (the checks, the review, who decides) are kept with the project's
working notes, outside the repository. What a reader of the code needs to know:

- **It has run on one PC only.** See "Not yet verified". If it is published before a second
  machine is found, the README has to say so plainly, near the top.
- **The built program is unsigned** and about 120 MB. Antivirus software or Windows
  SmartScreen may warn about it; the README says what to do.
- **There is no continuous integration.** "Works from a fresh clone" was checked by hand on
  2026-11-25, on the same PC the code was written on; nothing checks it again when the
  code changes.

## Not yet verified

The program has run on one PC. No second or clean machine has been available. That leaves
unknown:

- How antivirus and SmartScreen react to the unsigned built program on a PC that has never
  seen it.
- The built program on a machine with no Python installed.
- `Manufacturer` strings from other machines against the maker list.
- A domain-joined PC.
- A real "access denied" or missing event log (covered by stubs run through real PowerShell
  only).
- A PC where the tool's process is already inside a job object that forbids nesting.
- A device that really reports a problem code, seen in the window (covered by stubs and by
  the real command on absent devices).

## Small things seen and left

- Step numbers sit slightly above their step text.
- Free space reads "3% free (about 30 GB)" with hiding on and "3.0% free (30 GB of 1000
  GB)" with it off.
- With names shown, a lower-case program name can start a sentence ("garage-racer.exe
  crashed ...").

## Shape: where a change would touch several places

From the shape check of 2026-11-25, with its numbers. Number 1 (the hiding choice set in two
places) and number 6 (each view's own words and order) were done. None of the rest is a fault
today.

- **2. What each command returns is described three times**: in the command, in the rules
  and in `tests/builders.py`. Nothing checks the services builder against the real services
  command (the crashes builder is checked).
- **3. Each check's event numbers** are written in its command and again in its rules.
- **4. The two fixed name lists** (`servicenames.py`, `programkind.py`) each have their own
  copy of one matching rule.
- **5. The list of checks is copied by hand in the tests.** A fifth check would sit outside
  the hiding proof while those tests still pass. Do this one first if a check is added.

## Improvements

- **Wider lists.** With hiding on, a service or program that is not in the fixed lists
  (237 services, 75 programs) is shown as "a service" or "a program". Add entries as real
  use shows gaps. Entries must be names that ship with Windows or with widely used
  products, never a name from one person's PC.
- **Advice.** The steps are fixed text chosen by the kind of finding. More specific cases
  can be added in `src/pchealth/rules`, each with tests.
- **Thresholds and the 30-day window** are starting choices. Tune them after real use.
- **Dark theme.** The window is light only.
- **Copy or save the report.** Not present by design in the first version; if added, the
  saved text must follow the hiding switch, and saving is a decision about the "nothing
  written" ground rule.
- **Continuous integration** that runs the tests and linters on a Windows runner.
- **Size of the built program**: exclude unused Qt modules in `build_program.py`.
- **A signed build**, which would end the SmartScreen warning.

## Ground rules to keep

- Read only. No network. Nothing written during a scan. No administrator rights.
- Every PowerShell command is a fixed constant; nothing is interpolated into it.
- PowerShell starts with an environment made for it (`powershell.child_environment`): the
  parent's module path and module cache setting are never passed on.
- With hiding on, nothing from a record's text fields is copied to output. New text shown in
  that mode comes from a fixed list or a sentence in the code, and the closed-set and paired
  tests in `tests/test_hidden_closed.py` are extended to cover it.
- The hiding choice is set once, in `scan.build_report`; no other function takes it as a
  second value (`tests/test_hiding_one_owner.py`).
- The views place words and decide nothing. Sentences and severity words live in the core
  (`verdict`, `messages`); the order of checks and findings and which rows stay open live
  in `listing`. `tests/shape_test.py` holds this; a new window module is added to its
  `VIEWS`.
- Closing the window ends every process the tool started.
