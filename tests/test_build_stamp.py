"""The source fingerprint, the build's stamp and ``--check``.

Each test makes a small invented source tree in a temporary folder, so
no real build runs and the repository is never written.
"""

import subprocess
import sys

import pytest

import build_program as bp
from test_start_route import clean_env


def make_tree(root):
    """A minimal tree with the files a build is made from."""
    package = root / "src" / "pchealth"
    (package / "window").mkdir(parents=True)
    (package / "__init__.py").write_bytes(b"")
    (package / "window" / "app.py").write_bytes(b"NAME = 'tree'\r\n")
    (root / "packaging").mkdir()
    (root / "packaging" / "entry.py").write_bytes(b"import sys\n")
    return root


def make_build(root, stamp):
    """A stand-in built program, with ``stamp`` as its stamp (or none)."""
    program = bp.built_program(root)
    program.parent.mkdir(parents=True)
    program.write_bytes(b"not a real program")
    if stamp is not None:
        bp.stamp_path(root).write_text(stamp, encoding="ascii")


def test_the_same_tree_read_twice_gives_the_same_fingerprint(tmp_path):
    root = make_tree(tmp_path)
    assert bp.source_fingerprint(root) == bp.source_fingerprint(root)
    assert len(bp.source_fingerprint(root)) == 64


def test_one_changed_byte_in_one_file_changes_the_fingerprint(tmp_path):
    first = make_tree(tmp_path / "first")
    second = make_tree(tmp_path / "second")
    assert bp.source_fingerprint(first) == bp.source_fingerprint(second)
    (second / "src" / "pchealth" / "window" / "app.py").write_bytes(
        b"NAME = 'tref'\r\n"
    )
    assert bp.source_fingerprint(first) != bp.source_fingerprint(second)


def test_line_endings_are_hashed_as_they_are_on_disk(tmp_path):
    first = make_tree(tmp_path / "first")
    second = make_tree(tmp_path / "second")
    (second / "src" / "pchealth" / "window" / "app.py").write_bytes(
        b"NAME = 'tree'\n"
    )
    assert bp.source_fingerprint(first) != bp.source_fingerprint(second)


def test_the_entry_file_is_part_of_the_fingerprint(tmp_path):
    root = make_tree(tmp_path)
    before = bp.source_fingerprint(root)
    (root / "packaging" / "entry.py").write_bytes(b"import os\n")
    assert bp.source_fingerprint(root) != before


def test_a_renamed_file_changes_the_fingerprint(tmp_path):
    root = make_tree(tmp_path)
    before = bp.source_fingerprint(root)
    package = root / "src" / "pchealth"
    (package / "window" / "app.py").rename(package / "window" / "main.py")
    assert bp.source_fingerprint(root) != before


def test_a_pycache_folder_and_compiled_files_change_nothing(tmp_path):
    root = make_tree(tmp_path)
    before = bp.source_fingerprint(root)
    cache = root / "src" / "pchealth" / "window" / "__pycache__"
    cache.mkdir()
    (cache / "app.cpython-313.pyc").write_bytes(b"compiled")
    (root / "src" / "pchealth" / "stray.pyc").write_bytes(b"compiled")
    assert bp.source_fingerprint(root) == before


def test_a_build_with_the_current_stamp_checks_as_current(tmp_path, capsys):
    root = make_tree(tmp_path)
    make_build(root, bp.source_fingerprint(root))
    assert bp.check(root) == bp.CHECK_CURRENT == 0
    assert capsys.readouterr().out.count("\n") == 1


def test_a_changed_source_file_makes_the_build_stale(tmp_path, capsys):
    root = make_tree(tmp_path)
    make_build(root, bp.source_fingerprint(root))
    (root / "src" / "pchealth" / "__init__.py").write_bytes(b"#")
    assert bp.check(root) == bp.CHECK_STALE == 1
    assert capsys.readouterr().out == bp.STALE_MESSAGE + "\n"


def test_a_build_without_a_stamp_is_stale(tmp_path, capsys):
    root = make_tree(tmp_path)
    make_build(root, None)
    assert bp.check(root) == bp.CHECK_STALE
    assert capsys.readouterr().out.count("\n") == 1


def test_a_stamp_that_cannot_be_decoded_is_stale(tmp_path, capsys):
    root = make_tree(tmp_path)
    make_build(root, None)
    bp.stamp_path(root).write_bytes(b"\xff\xfe not text")
    assert bp.check(root) == bp.CHECK_STALE
    assert capsys.readouterr().out.count("\n") == 1


def test_a_missing_entry_file_is_stale(tmp_path, capsys):
    root = make_tree(tmp_path)
    make_build(root, bp.source_fingerprint(root))
    (root / "packaging" / "entry.py").unlink()
    assert bp.check(root) == bp.CHECK_STALE
    assert capsys.readouterr().out.count("\n") == 1


def test_the_listing_order_does_not_change_the_fingerprint(
    tmp_path, monkeypatch
):
    root = make_tree(tmp_path)
    listed = bp.Path.rglob

    def listing(reverse):
        def rglob(self, pattern):
            return sorted(listed(self, pattern), reverse=reverse)

        return rglob

    monkeypatch.setattr(bp.Path, "rglob", listing(False))
    forward = bp.source_fingerprint(root)
    monkeypatch.setattr(bp.Path, "rglob", listing(True))
    assert bp.source_fingerprint(root) == forward


def test_no_build_checks_as_missing(tmp_path, capsys):
    root = make_tree(tmp_path)
    assert bp.check(root) == bp.CHECK_NO_BUILD == 2
    assert capsys.readouterr().out.count("\n") == 1


def test_the_check_runs_from_the_command_line_with_no_build(tmp_path):
    # A copy of the script in an invented tree, run in isolated mode as
    # the launcher runs it.
    root = make_tree(tmp_path)
    (root / "build_program.py").write_bytes(
        (bp.ROOT / "build_program.py").read_bytes()
    )
    done = subprocess.run(
        [sys.executable, "-I", str(root / "build_program.py"), "--check"],
        cwd=root,
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == bp.CHECK_NO_BUILD, done.stdout + done.stderr
    assert len(done.stdout.splitlines()) == 1
    assert done.stderr == ""


def test_the_check_path_imports_only_the_standard_library(tmp_path):
    # PyInstaller is blocked, so a check that wrongly builds fails at
    # once instead of running a build; it runs in an invented tree.
    root = make_tree(tmp_path)
    (root / "build_program.py").write_bytes(
        (bp.ROOT / "build_program.py").read_bytes()
    )
    probe = (
        "import sys;sys.argv=['build_program.py','--check'];"
        "sys.modules['PyInstaller']=None;import runpy\n"
        "try:\n"
        "    runpy.run_path('build_program.py', run_name='__main__')\n"
        "except SystemExit:\n"
        "    pass\n"
        "bad=[n for n in ('PySide6','pchealth') if n in sys.modules]\n"
        "print(','.join(bad), file=sys.stderr)"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", probe],
        cwd=root,
        env=clean_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == bp.NO_BUILD_MESSAGE
    assert done.stderr.strip() == ""


@pytest.fixture
def fake_pyinstaller(monkeypatch):
    """Replace PyInstaller's run with one that may make the program."""
    from PyInstaller import __main__ as pyinstaller

    made = {"program": True}

    def run(args):
        root = bp.Path(args[args.index("--distpath") + 1]).parent
        if made["program"]:
            program = bp.built_program(root)
            program.parent.mkdir(parents=True, exist_ok=True)
            program.write_bytes(b"built")

    monkeypatch.setattr(pyinstaller, "run", run)
    return made


def test_a_successful_build_writes_the_current_stamp(
    tmp_path, fake_pyinstaller
):
    root = make_tree(tmp_path)
    assert bp.build(root) == 0
    stamp = bp.stamp_path(root)
    assert stamp.parent == bp.built_program(root).parent
    assert stamp.read_text(encoding="ascii").strip() == (
        bp.source_fingerprint(root)
    )
    assert bp.check(root) == bp.CHECK_CURRENT


def test_a_failed_build_leaves_no_stamp(tmp_path, fake_pyinstaller):
    root = make_tree(tmp_path)
    make_build(root, bp.source_fingerprint(root))
    bp.built_program(root).unlink()
    fake_pyinstaller["program"] = False
    assert bp.build(root) == 1
    assert not bp.stamp_path(root).exists()
