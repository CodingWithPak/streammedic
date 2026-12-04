"""The third-party notices, made from a staged folder and invented
packages, so no build is needed."""

from importlib import metadata

import pytest

import build_program as bp
from archives import make_program_file
from buildtools import facts, notices
from test_start_route import ROOT

LGPL_TITLE = "GNU LESSER GENERAL PUBLIC LICENSE"
GPL_TITLE = "GNU GENERAL PUBLIC LICENSE"


def invented_distribution(site, name, files, licence_text=None):
    """An installed distribution with the given files, made on disk.

    ``files`` maps a path (relative to ``site``) to its text. With
    ``licence_text`` the distribution also installs a LICENSE file.
    """
    info = site / f"{name}-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n"
        "License-Expression: MIT\n"
    )
    recorded = [f"{info.name}/METADATA,,", f"{info.name}/RECORD,,"]
    if licence_text is not None:
        (info / "licenses").mkdir()
        (info / "licenses" / "LICENSE").write_text(licence_text)
        recorded.append(f"{info.name}/licenses/LICENSE,,")
    for relative, text in files.items():
        path = site / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        recorded.append(f"{relative},,")
    (info / "RECORD").write_text("\n".join(recorded) + "\n")
    return metadata.PathDistribution(info)


@pytest.fixture
def folder(tmp_path):
    """A staged program folder whose packed archive holds two modules."""
    staged = tmp_path / "PC Health Check"
    (staged / "_internal").mkdir(parents=True)
    make_program_file(
        staged / "PC Health Check.exe",
        {"inventedpkg": "X = 1\n", "otherpkg.core": "Y = 2\n"},
    )
    return staged


def write(folder, distributions):
    return notices.write_notices(
        ROOT,
        folder,
        folder / "PC Health Check.exe",
        "PC Health Check",
        "7.3.5",
        distributions,
    )


def test_a_bundled_package_without_a_licence_stops_with_its_name(
    tmp_path, folder
):
    site = tmp_path / "site"
    bare = invented_distribution(site, "inventedpkg", {"inventedpkg.py": ""})
    with pytest.raises(notices.NoticeError) as stopped:
        write(folder, [bare])
    assert "inventedpkg" in str(stopped.value)
    assert not (folder / notices.NOTICES_NAME).exists()


def test_the_build_stops_naming_the_package(tmp_path, folder, monkeypatch):
    site = tmp_path / "site"
    bare = invented_distribution(site, "inventedpkg", {"inventedpkg.py": ""})
    monkeypatch.setattr(notices.metadata, "distributions", lambda: [bare])
    with pytest.raises(bp.BuildError) as stopped:
        bp.finish_program(
            ROOT, folder / "PC Health Check.exe", facts.read_facts(ROOT)
        )
    assert str(stopped.value).startswith("The build stopped:")
    assert "inventedpkg" in str(stopped.value)


def test_only_packages_in_the_folder_are_named_with_their_texts(
    tmp_path, folder
):
    site = tmp_path / "site"
    bundled = invented_distribution(
        site, "otherpkg", {"otherpkg/core.py": ""}, licence_text="Other terms"
    )
    # Installed for the tests, never bundled: not named, so its missing
    # licence does not matter.
    tool = invented_distribution(site, "invented-test-tool", {"tool.py": ""})
    found = write(folder, [bundled, tool])
    assert [c.name for c in found] == ["otherpkg"]
    text = (folder / notices.NOTICES_NAME).read_text(encoding="utf-8")
    assert "otherpkg 1.0 - licence: MIT" in text
    assert "invented-test-tool" not in text
    copied = folder / notices.LICENSES_FOLDER / "otherpkg" / "LICENSE"
    assert copied.read_text() == "Other terms"


def test_a_file_shared_by_several_packages_proves_nothing(tmp_path, folder):
    site = tmp_path / "site"
    shared = {"shared/__init__.py": ""}
    first = invented_distribution(
        site / "a", "firstpkg", shared, licence_text="A"
    )
    second = invented_distribution(
        site / "b", "secondpkg", shared, licence_text="B"
    )
    files = {"shared/__init__.py"}
    found = notices.bundled_distributions([first, second], files, {"shared"})
    assert found == []


def test_python_and_the_bootloader_are_always_covered(tmp_path, folder):
    write(folder, [])
    text = (folder / notices.NOTICES_NAME).read_text(encoding="utf-8")
    assert "Python" in text and "PyInstaller bootloader" in text
    licences = folder / notices.LICENSES_FOLDER
    assert (licences / "Python" / "LICENSE.txt").is_file()
    assert any((licences / "PyInstaller").iterdir())


def test_qt_packages_bring_the_full_lgpl_and_gpl_texts(tmp_path, folder):
    site = tmp_path / "site"
    pyside = invented_distribution(
        site,
        "PySide6_Invented",
        {"PySide6/Qt6Core.dll": "binary"},
        licence_text="Qt reference",
    )
    (folder / "_internal" / "PySide6").mkdir()
    (folder / "_internal" / "PySide6" / "Qt6Core.dll").write_text("binary")
    write(folder, [pyside])
    text = (folder / notices.NOTICES_NAME).read_text(encoding="utf-8")
    assert notices.QT_SOURCE in text
    assert "separate files" in text and "replace them" in text
    assert "_internal\\PySide6\\Qt6Core.dll" in text
    qt = folder / notices.LICENSES_FOLDER / "Qt"
    assert LGPL_TITLE in (qt / "LGPL-3.0.txt").read_text(encoding="utf-8")
    assert GPL_TITLE in (qt / "GPL-3.0.txt").read_text(encoding="utf-8")


def test_the_kept_licence_texts_are_the_full_version_3_texts():
    lgpl, gpl = (
        (ROOT / path).read_text(encoding="utf-8")
        for path in notices.QT_LICENSE_TEXTS
    )
    assert lgpl.lstrip().startswith(LGPL_TITLE)
    assert "Version 3, 29 June 2007" in lgpl
    assert "6. Revised Versions of the GNU Lesser General" in lgpl
    assert gpl.lstrip().startswith(GPL_TITLE)
    assert "Version 3, 29 June 2007" in gpl
    assert "END OF TERMS AND CONDITIONS" in gpl


# --- the project's own licence (review R1-9) ---------------------------


def test_the_projects_licence_is_copied_beside_the_notices(folder):
    write(folder, [])
    shipped = folder / notices.PROJECT_LICENSE
    assert shipped.read_bytes() == (ROOT / "LICENSE").read_bytes()
    assert (folder / notices.NOTICES_NAME).is_file()
    text = (folder / notices.NOTICES_NAME).read_text(encoding="utf-8")
    assert notices.PROJECT_LICENSE in text.split("Packages")[0]


def test_a_missing_licence_stops_the_build_with_a_sentence(tmp_path, folder):
    bare_root = tmp_path / "repository"
    bare_root.mkdir()
    with pytest.raises(notices.NoticeError) as stopped:
        notices.write_notices(
            bare_root,
            folder,
            folder / "PC Health Check.exe",
            "PC Health Check",
            "7.3.5",
            [],
        )
    assert str(stopped.value) == notices.LICENSE_MISSING
    assert not (folder / notices.NOTICES_NAME).exists()
    assert not (folder / notices.PROJECT_LICENSE).exists()
