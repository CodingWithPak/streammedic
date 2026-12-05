# Releasing StreamMedic

These are the owner's steps for putting out a new version. The installer is
built on GitHub's own machine, never on your PC, so it holds nothing from your
PC. The workflow makes a draft release and stops. Nothing goes public until you
press the Publish button yourself.

## Words used here

- **Tag**: a label on one commit. A release tag is the letter `v` and the
  version, for example `v` and then the three numbers.
- **Workflow run**: GitHub doing a list of jobs by itself. You see it on the
  repository's Actions page.
- **Draft**: a release only you can see. It is not public until you publish it.
- **SHA-256 digest**: a long code worked out from the contents of a file. If
  one byte of the file changes, the code changes. Two copies of a file with the
  same code are the same file.
- **Artifact**: a file or folder a workflow run keeps so you can download it.

## Before the first release

Do this once, before the first tag is pushed.

1. **Protect the release tags.** On GitHub, open the repository's Settings, then Rules,
   then Rulesets, and make a tag ruleset that applies to tags matching `v*`. Turn on
   "Restrict updates" and "Restrict deletions". Leave the bypass list empty. Set the
   ruleset to Active. Menu names can differ a little from what is written here; GitHub's
   help page for "rulesets" is the final word. This is a required step, not an option:
   the workflow compares the tag with the built commit at one moment, and only the
   ruleset stops the tag from being moved before or after that moment. It also means a
   tag cannot be deleted. Step 4 of the next section says what to do when a tag is wrong.

## Making a release

1. Set the new version in `pyproject.toml` (the `version` line, three numbers
   with dots between them). Merge that change into `main` through a pull request. Wait
   until the checks on `main` are green.
2. On your PC, make sure your copy of `main` is the one you mean to release:

   ```
   git checkout main
   git pull
   ```

3. Put the tag on that commit and push the tag. The tag must be `v` followed by
   exactly the version in `pyproject.toml`. Where the commands below show
   `<version>`, type the three numbers in its place and leave out the angle
   brackets:

   ```
   git tag v<version>
   git push origin v<version>
   ```

4. Open the repository's Actions page and open the run named Release. It has
   two jobs.
   - The first job checks the tag, checks that its commit is on `main`, runs
     the tests, builds the installer, installs it on GitHub's machine, starts
     the installed program, uninstalls it and checks that nothing is left. It
     then keeps the installer, its checksum file and the installed program
     folder as artifacts. Their names end with the run attempt, for example
     `installer-attempt-1`, so a second attempt of the same run never replaces
     what the first one kept.
   - The second job checks that the tag still points at the commit that was
     built, and makes the draft release with the installer and its `.sha256`
     file attached. It downloads the installer from the artifact of the same
     attempt, by the name the first job reported. The draft's notes say which
     commit and which run attempt the installer came from. That is the attempt
     of the first job, the one that built the files. If you chose Re-run
     failed jobs, the second job may run as a later attempt, but the notes
     still name the attempt of the build.

   If a job fails, its message says why. The usual reasons are a tag that does
   not match the version, a tag on a commit that is not on `main`, or a test
   that fails, or the install check on GitHub's machine failing. Nothing is
   published in any of these cases. If the cause was not the tag itself, fix
   it and choose Re-run all jobs on the run's page. If the tag itself is wrong,
   the tag ruleset does not let you delete or move it. Either make a new
   release under the next version number and leave the wrong tag unused, or,
   as the repository's owner, set the ruleset to Disabled, delete the tag
   and push it again as below, and set the ruleset to Active again at once:

   ```
   git push --delete origin v<version>
   git tag -d v<version>
   ```

5. Before you publish, do the check in the next section.
6. Open the draft on the Releases page, read it, and press Publish release.

## Who can download the run's files

The files a workflow run produces (the artifacts) can be downloaded by any
signed-in GitHub user once the repository is public, before you have scanned
them. This is accepted. They are built on GitHub's machine from the public
source, so they hold nothing that the public source does not hold. Your scan
is a confirmation of that. The gate against publishing something private is
the leak scan that runs on every commit and push.

## The check before publishing

Do all four parts. If any part does not match, do not publish.

1. **Write down the commit and the digest.** On the run's summary page, find
   the lines "Commit" and "SHA-256". The draft's notes name the same commit
   and the run attempt. The commit must be the one you meant to release, and
   the tag must point at it. Ask GitHub, not your own copy of the tag, because
   your copy can be old and for an annotated tag the plain answer is the tag
   object, not the commit:

   ```
   git ls-remote --tags origin "v<version>" "v<version>^{}"
   ```

   If the tag is annotated, the line that ends in `^{}` shows the commit. If
   the tag is a plain one, there is only one line and it shows the commit. The
   other way is to fetch the tag and ask Git for the commit under it:

   ```
   git fetch --force origin tag v<version>
   git rev-parse "v<version>^{commit}"
   ```

   Either way, the commit must be the one on the run's summary page. Do this
   check again just before you press Publish.
2. **Download the two things to check.** On the run page, download the
   artifact named `program-folder-attempt-<N>`, where `<N>` is the run attempt
   named in the draft's notes (the attempt of the build, which can be lower
   than the number shown for the run's latest attempt). Unpack it into a new,
   empty folder. It is the folder the installer put on GitHub's machine, so it
   is what the installer puts on a PC. Then download the installer and its
   `.sha256` file from the draft release into a second new, empty folder, with
   nothing else in it.
3. **Run the check.** Open PowerShell in your copy of the repository and run
   the check with the project's own Python. Put the leak scanner's folder on
   the search path first, so the check can find the scanner:

   ```
   $env:PYTHONPATH = "<the leak scanner's folder>"
   .venv\Scripts\python publish_check.py "<the program folder>" "<the setup folder>"
   ```

   The check runs the leak scanner (`leakguard scan --tree`) over both
   folders. The scanner looks for your name, your home folder and other
   personal details that must never be inside a published program. For each
   file with findings, the check prints the file, how many findings it has,
   the kind of each finding, and its verdict: "accepted" or "NOT ACCEPTED",
   with the reason. It never prints the text a finding matched. It also
   compares the setup file with its `.sha256` file and prints the setup
   file's SHA-256 digest. Its last line is either "Nothing left to judge" or
   the number of findings that need your judgment.

   Some findings are expected on every release, and the check accepts only
   these two kinds, and only after it has proven each one again on the files
   in front of it:

   - **The uninstall log**, `unins000.dat` at the top of the program folder.
     The installer writes it on the PC it installs on, so in the artifact it
     names the home folder of GitHub's own build account, `runneradmin`. The
     check reads the file itself and lists every account name in it. It
     accepts the file's findings only when all of them are home-folder paths
     and `runneradmin` is the only account named. Any other name, anything
     after `Users\` that is not a plain account name (such as a control
     character), or any other kind of finding in that file, is not accepted.
   - **Qt's own files**, under `_internal\PySide6` or `_internal\shiboken6`.
     They carry paths from the machines Qt was built on, and Qt's built-in
     lists of place names and languages can hold a word that is also on your
     personal list. The check accepts a file's findings only when the file is
     byte for byte the same as the file in the PySide6 or shiboken6 package
     installed in the project's environment (the same SHA-256 digest), and
     that package is at the version pinned in the `requirements` folder. A
     different digest, a file the package does not have, or another version
     is not accepted, and the check says which.

   Everything else is not accepted: a finding in any other file (above all in
   the program file or under `_internal\streammedic`), any finding in the
   setup file's folder, a file the scanner stopped searching early, and any
   line of the scanner's report the check cannot read. On the first release
   the scanner reported 111 findings: 100 in the uninstall log and 11 in six
   Qt files. All were accepted.

   The folders being checked must not be able to tell the scanner what to
   ignore. The scanner reads a settings file (.leakguard.toml) and a list
   of accepted findings (`.leakguard-baseline`) from the folder it scans, and
   either one can hide a real finding. So before scanning, the check looks
   through both folders. If it finds a file whose name starts with
   `.leakguard` (in any letter case, in any subfolder), a `.git` folder
   (which the scanner does not look inside) or a link to another folder, it
   does not scan that folder: it names each item as NOT ACCEPTED and ends
   with findings that need your judgment. Neither file belongs in a release.
   Download the files again into a new, empty folder and run the check
   again. The check also runs the scanner with an empty home folder of its
   own, so your scanner's own settings file is left out of this check; your
   personal list is still used.

   If the check says it cannot run the leak scanner, the scanner's folder is
   not on the search path. Set it as above and run the check again.
4. **Read the result.** All three of these must hold before you publish:
   - The last line is "Nothing left to judge".
   - The setup file's SHA-256 digest the check printed is the same as the
     SHA-256 in the run summary and the same as the code in the draft's notes.
     The check has already compared it with the draft's `.sha256` file.
   - You ran the check on the files of the attempt named in the draft's notes.

   If the last line says that findings need your judgment, do not publish.
   Look at each line marked "NOT ACCEPTED". For a finding in a file, run the
   scanner on its own over that folder to see the masked text and the file
   (from the scanner's own folder):

   ```
   python -m leakguard scan --tree "<the folder>"
   ```

   Find out where the finding comes from and fix it in the source. A finding
   in the program file or under `_internal\streammedic` is always real. Then
   make a new release under the next version number. Never change the check's
   rules to make a release pass.

## If a release already exists for the tag

The workflow only ever creates a draft. If any release for the tag already
exists, draft or published, the second job stops with a message saying so, and
nothing is changed. This is on purpose: the workflow never replaces files on a
release.

1. If the release is a draft, open the Releases page, delete the draft, and
   run the workflow again (on the run's page, choose Re-run all jobs).
2. If the release is already published, it is never replaced. To fix a problem
   in a published version, raise the version in `pyproject.toml` and make a
   new release.

If the second job says the tag now points at another commit than the one that
was built, nothing was created. Check what the tag should be. Then replace the
tag as step 4 above describes (which needs the ruleset set to Disabled for that
moment), or make a release under the next version number, so that a new run
builds the right commit.

## One optional GitHub setting

**Immutable releases.** Turn this on in the repository's Settings, under the
release settings, before you publish your first release (it applies only to
releases published afterwards). Once a release is published, its files and its
tag can no longer be changed or deleted, even by you. Menu names can differ a
little from what is written here; GitHub's own help page for "immutable
releases" is the final word.

## What the workflow never does

- It never publishes a release.
- It never uses any secret of yours. The only credential is the temporary one
  GitHub gives each run, and only the second job may write with it.
- It never replaces or edits a release that exists.
- It never attaches the program folder to the release; only the installer and
  its `.sha256` file go there.
