# Releasing PC Health Check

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
     the tests, builds the installer, and keeps the installer, its checksum
     file and the program folder as artifacts.
   - The second job makes the draft release and attaches the installer and its
     `.sha256` file to it.

   If a job fails, its message says why. The usual reasons are a tag that does
   not match the version, a tag on a commit that is not on `main`, or a test
   that fails. Nothing is published in any of these cases. To try again after
   fixing the cause, delete the tag and push it again:

   ```
   git push --delete origin v<version>
   git tag -d v<version>
   ```

5. Before you publish, do the check in the next section.
6. Open the draft on the Releases page, read it, and press Publish release.

## The check before publishing

Do all three parts. If any part does not match, do not publish.

1. **Write down the commit and the digest.** On the run's summary page, find
   the lines "Commit" and "SHA-256". The commit must be the one you meant to
   release (`git rev-parse v<version>` on your PC shows the tag's commit).
2. **Scan the built program folder on your PC.** On the run page, download the
   artifact named `program-folder` and unpack it into a new, empty folder.
   Run the leak scanner over that folder (from the scanner's own folder):

   ```
   python -m leakguard scan --tree "<the new folder>"
   ```

   It must report nothing. This looks for your name, your home folder and other
   personal details that must never be inside a published program.
3. **Compare the digest of the draft's installer.** Download the installer from
   the draft release into a new folder and run:

   ```
   Get-FileHash -Algorithm SHA256 "<the downloaded installer>"
   ```

   The code it prints must be the same as the SHA-256 in the run summary, the
   same as the code in the draft's notes, and the same as the code inside the
   draft's `.sha256` file. All four must agree.

## If the release is already published

The workflow refuses to touch a tag whose release has been published. If you
re-run a failed or old run for such a tag, the second job stops with a message
saying the release is already published, and nothing is changed. This is on
purpose: a published installer is never replaced. To fix a problem in a
published version, raise the version in `pyproject.toml` and make a new release.

## Two optional GitHub settings

Both are set once, in the repository's Settings on GitHub. Menu names can
differ a little from what is written here; GitHub's own help pages for "rulesets"
and "immutable releases" are the final word.

1. **Tag protection.** Make a tag ruleset for tags that match `v*` and restrict
   who may delete or move them. This stops a release tag from being moved to
   another commit after the fact.
2. **Immutable releases.** Turn this on under the repository's release
   settings, before you publish your first release (it applies only to
   releases published afterwards). Once a release is published, its files and
   its tag can no longer be changed or deleted, even by you.

## What the workflow never does

- It never publishes a release.
- It never uses any secret of yours. The only credential is the temporary one
  GitHub gives each run, and only the second job may write with it.
- It never attaches the program folder to the release; only the installer and
  its `.sha256` file go there.
