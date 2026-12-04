# To do

Where the project stands and what is left, so work can be picked up later. Each item says
why it is open.

## State

- The first release is built and checked, and is not published. It is a Windows installer
  (`StreamMedic-Setup-<version>.exe`, about 22 MB; about 70 MB installed) for Windows 11,
  64-bit. It installs for the current user, needs no administrator rights, and is not
  signed.
- The tool has four checks, a window, a text mode, a program folder (`build_program.py`)
  and the installer (`build_installer.py`). The version is typed in `pyproject.toml` only.
- With "Hide personal details" on, every text is built from the tool's own sentences, fixed
  lists, and numbers and dates it formats. The choice is set in one place
  (`scan.build_report`) and kept on the report.
- `python -m pytest` passes; `flake8` and `black` are clean.
- Checked in Windows Sandbox on 2026-12-03, on the release candidate: install, a full scan,
  close, and uninstall. The installer and the uninstaller refuse to continue while the
  program is open. Uninstalling removes the program folder, both shortcuts and the entry in
  "Installed apps", and nothing named for the program remains under the user's `AppData`
  folder. No network connection was opened by the installer, the program or its child
  processes (sampled once a second).
- The code was reviewed by a model from another vendor in fifteen rounds before the
  release work. No finding ranked "should" or above is open.
- The README, with pictures, is written for people who are not developers. A test fails
  when the README or a file under `docs/` names a file that does not exist, or a picture
  that is missing.

## Before the first public release

- **Push the repository** to `github.com/CodingWithPak/streammedic`. The links to its
  Releases page, and the clone command in the README, cannot be tested until it exists.
- **The workflows have not run on GitHub.** `.github/workflows` holds the checks and the
  release workflow; both were written and tested as files only.
- **The release process is in [docs/RELEASING.md](docs/RELEASING.md).** The workflow makes
  a draft and stops; publishing is a button the owner presses.

## Not yet verified

The program has run on one real PC and in Windows Sandbox. That leaves unknown:

- **A second real PC**, and a clean machine with no Python installed other than Sandbox.
- **A standard (non-administrator) Windows account.** The checks have always been run
  without elevation on the one real PC, and Sandbox's account is an administrator.
- **A PC with Smart App Control turned on.** Windows blocks an unsigned installer there
  with no way past; the README says so, and this has not been seen on a PC.
- **The browser's own download warning** ("Keep"). It was not tried; the README describes it
  in one sentence and has no picture.
- **An older Windows.** The installer is set to stop with a message on anything older than
  Windows 11; that stop has not been tried.
- **How antivirus programs react** to the unsigned installer on a PC that has never seen it.
- `Manufacturer` strings from other machines against the maker list.
- A domain-joined PC.
- A real "access denied" or missing event log (covered by stubs run through real PowerShell
  only).
- A PC where the tool's process is already inside a job object that forbids nesting. There
  the waits are the only guard, and a PowerShell process still being created when both
  waits run out could outlive the window (stated in
  [docs/PRIVACY.md](docs/PRIVACY.md#what-it-never-does)).
- A device that really reports a problem code, seen in the window (covered by stubs and by
  the real command on absent devices).

## Signing: a decision for later

The installer is not signed, so Windows shows "Windows protected your PC" with "Unknown
publisher", and Smart App Control blocks it outright. Signing is not part of the first release. What is
known, from a web search on 2026-12-03 that was not confirmed at a primary source for every
point:

- A certificate issued to a person puts that person's legal name in the signature as the
  publisher. Microsoft's Artifact Signing (about $10 a month, open to individuals in the
  United States) and Certum's open-source certificate both do this, and Microsoft does not
  allow a custom name.
- SignPath Foundation signs open-source projects free, under its own name. It asks for an
  OSI-approved licence, a project that is already released, a build on GitHub Actions from
  the public repository, a code signing policy page and a manual approval of each release.
  How long approval takes is not known.
- The Microsoft Store avoids the warnings but needs a Store package.
- No route gives instant reputation. A signature removes "unsigned means blocked" under
  Smart App Control; the SmartScreen warning fades only as a file is downloaded by many
  people.
- The release design (public repository, build on GitHub Actions, draft release) already
  matches what SignPath asks for, so releasing unsigned and then applying is a path.

## Known limits (by design)

- **A file name containing a soft hyphen, or another character that cannot be seen, is a
  different file name** and is counted apart from the name without it. The crashes command
  makes one normalised value from an event's path (ASCII space and tab trimmed, A to Z in
  lower case) and compares it exactly. Do not add special cases to that rule; the class
  check `tests/test_crash_path_class.py` holds it.
- **PowerShell searches no module folder for a command (ticket 51).** Every command turns
  module auto-loading off and imports the Windows modules its collector lists, by full path
  from `$PSHOME\Modules`; `tests/test_module_lists.py` holds the lists to the commands. The
  child's module path is still the PowerShell home's modules folder only (taken on
  2026-12-03, once declined), and Windows PowerShell still adds the Program Files modules
  folder to it, but nothing in a command looks there. What remains: a Windows module may
  itself load another module inside PowerShell's home (Storage loads CimCmdlets, which the
  disk check lists anyway); the class check sees the commands a script names, not those a
  module calls inside, so the real-run tests are what catch such a gap. The module cache
  stays at the default place, so Windows PowerShell may update that cache in the user's
  profile when it runs. Pointing it at `NUL` was measured and made the scan about
  2.7 seconds slower (median of three runs, 3.3 s against 6.0 s), and is not done.
- **Program names are shown in lower case** when names are shown, for the same reason.
- **The date of an unexpected shutdown** is the date Windows recorded it, which is the next
  start; the line says "recorded on".
- **The promise about hiding** is kept at the program's two entry points, the window and
  text mode (stated in [docs/PRIVACY.md](docs/PRIVACY.md)). Code that rebuilds a report from findings already
  converted with names can still print them.
- **Free space has two forms**: "3% free (about 30 GB)" with hiding on and "3.0% free
  (30 GB of 1000 GB)" with it off. Each form is rounded once from the exact value, half
  up, to the precision it shows: 9.46% reads "9%" with hiding on and "9.5%" with it off
  (rule in [docs/HOW-IT-WORKS.md](docs/HOW-IT-WORKS.md)).
- **A drive just under a level's edge shows the edge figure**: one byte under 5% free reads
  "5% free" at the problem level, and a drive at exactly 5% reads "5% free" at the warning
  level. The level is decided on the exact value. Open question: say "just under 5% free".
- **Service exemptions are few and need evidence.** The table in
  `src/streammedic/serviceexemptions.py` has one row (Downloaded Maps Manager, event 7023,
  code 50). Other harmless self-reported stops still count toward a Warning at 3 and a
  Problem at 8 until a row is added with a real record as its evidence.
- **The exemption table and the service list match English display names only.** On a
  Windows shown in another language, Downloaded Maps Manager has another name and is not
  exempt, and its records count as before (review R3-4, declined).
- **The Maps exemption has no date and no other condition.** Every 7023 with code 50 from
  Downloaded Maps Manager is exempt, whenever it happened. The record carries the display
  name, not the service's fixed name, so matching the fixed name needs a new query; the Maps
  app is retired, which is why the service reports "not supported" (review R3-4, declined).
- **A clean Windows Sandbox shows one Services warning**: `luafv` fails to start three
  times (a driver Sandbox blocks, 7000 with `%%1275`); it is a true record, and 7000 is
  never exempt.

## Declined

- **A service whose display name is only digits.**

## Small things seen and left

- Step numbers sit slightly above their step text.
- With names shown, a lower-case program name can start a sentence ("garage-racer.exe
  crashed ...").

## Shape: where a change would touch several places

From the shape checks of 2026-11-25 and 2026-12-03 (the second is the final clean-up
before the hand-over). The program's own code is in good shape; none of what is left is a
fault today.

Done:

- The hiding choice is set in one place (`scan.build_report`).
- Event numbers are held by `tests/test_command_numbers.py`, the one matching rule by
  `tests/test_one_matching_rule.py`, the checks list by `scan.CHECKS`, and each view's own
  words and order by `tests/shape_test.py`.
- The services builder in `tests/builders.py` is held to the real command by
  `tests/test_services_builder.py`, as the crashes builder is.
- The release-facts guard (`tests/test_release_facts.py`) reads every Python file in the
  repository that is not a test, found by walking, so `build_installer.py` and
  `install_smoke.py` are covered. The workflows may type the program's name only exactly
  as `release_facts` spells it, and the release title is held to it.
- The Python version is checked in every job of both workflows, and the supported version
  (`requires-python`, the README, `docs/DEVELOPING.md`) is Python 3.13, the version the
  workflows test with. A test fails when `requires-python` and the workflows disagree on
  the minor version.

Later:

- **What each command returns is described three times**: in the command, in the rules and
  in `tests/builders.py`. The builders still not held to their commands are devices,
  disks, volumes and memory.
- **The switches that turn on the slow tests** (shape check 2026-12-03, card 3). Nothing
  fails if a switch is renamed and CI quietly skips the test.
- **Where the installer puts things, restated by the smoke check** (card 5). Only the real
  install on the runner holds it.
- **One reader for the release facts** (card 1, second step). `buildtools/facts.py`,
  `build_installer.py` and `install_smoke.py` each open `release_facts.py` and pick out
  their own values; merge them into one function in `buildtools/facts.py`. The workflows'
  repeated set-up steps (card 2, second step) can share a set-up the same way.

## Improvements

- **Services: a sentence for a driver that Windows blocked from loading** (review R3-7,
  follow-up). A failed start with code 1275 (`%%1275`, as `luafv` gives on a clean
  Windows Sandbox) today gets the general failed-to-start advice. A code-specific sentence
  would say that Windows blocked the driver, and what that usually means.
- **An OBS check.** The owner's stated next feature (2026-12-03). Read OBS's own log
  files for dropped frames and encoder overload; show the check only when OBS is
  installed. It must come with a record maker in the hiding proof, which
  `tests/test_hidden_closed.py` enforces for any new check.
- **Wider lists.** With hiding on, a service or program that is not in the fixed lists
  (237 services, 75 programs) is shown as "a service" or "a program". Add entries as real
  use shows gaps. Entries must be names that ship with Windows or with widely used
  products, never a name from one person's PC.
- **Advice.** The steps are fixed text chosen by the kind of finding. More specific cases
  can be added in `src/streammedic/rules`, each with tests.
- **Thresholds and the 30-day window** are starting choices. Tune them after real use.
- **Dark theme.** The window is light only.
- **Copy or save the report.** Not present by design in the first version; if added, the
  saved text must follow the hiding switch, and saving is a decision about the "nothing
  written" ground rule.
- **Windows 10.** The first release's installer refuses it. Supporting it needs a Windows 10
  machine to test on.
- **Updates.** An upgrade is made by running a newer installer. There is no automatic
  update, and no staged replacement with rollback: if an upgrade is cancelled halfway, the
  installer is run again. An older installer over a newer install is not refused.
- **Winget and the Microsoft Store** are not used.

## Ground rules to keep

- Read only. No network. The program itself writes no file and changes no setting during
  a scan; Windows PowerShell, which it starts to read, may update its own module cache
  (stated in [docs/PRIVACY.md](docs/PRIVACY.md#the-powershell-cache)). No administrator
  rights.
- Every PowerShell command is a fixed constant; nothing is interpolated into it.
- PowerShell starts with an environment made for it (`powershell.child_environment`): the
  parent's module path and module cache setting are never passed on, and `windir` and
  `SystemRoot` are set from the Windows folder Windows reports
  (`GetSystemWindowsDirectoryW`), whatever the parent's spelling. Every environment
  variable a listed module's manifest reads must be one of those (review R3-1; the manifest
  check in `tests/test_module_lists.py`).
- Module auto-loading stays off. A command's modules are named in its collector's
  `MODULES` list and imported in one place (`powershell.import_lines`); no command text
  imports a module by hand.
- With hiding on, nothing from a record's text fields is copied to output. New text shown in
  that mode comes from a fixed list or a sentence in the code, and the closed-set and paired
  tests in `tests/test_hidden_closed.py` are extended to cover it.
- The hiding choice is set once, in `scan.build_report`; no other function takes it as a
  second value (`tests/test_hiding_one_owner.py`).
- The views place words and decide nothing. Sentences and severity words live in the core
  (`verdict`, `messages`); the order of checks and findings and which rows stay open live
  in `listing`. `tests/shape_test.py` holds this; a new window module is added to its
  `VIEWS`.
- Closing the window ends every process the tool started, except in the gap recorded under
  "Not yet verified": where Windows refuses the job object, the waits are the only guard.
