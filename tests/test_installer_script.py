"""The Inno Setup script, read as text: no facts, and the install rules.

Each rule the release depends on is one line in ``installer.iss``; these
tests point at that line so a change to it fails here, not in Sandbox.
"""

import re

import build_installer as bi
from streammedic import release_facts
from test_start_route import ROOT

SCRIPT = ROOT / "packaging" / "installer.iss"
EXE = r"{app}\{#DisplayName}.exe"


def text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def script_lines() -> list[str]:
    """The script's lines without comments, preprocessor lines or blanks."""
    kept = []
    for line in text().splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith((";", "#")):
            kept.append(stripped)
    return kept


def section(name: str) -> list[str]:
    """The lines of one ``[Section]``."""
    found, inside = [], False
    for line in script_lines():
        if line.startswith("["):
            inside = line == f"[{name}]"
        elif inside:
            found.append(line)
    return found


def sections() -> list[str]:
    return [line[1:-1] for line in script_lines() if line.startswith("[")]


def setup() -> dict[str, str]:
    """The ``[Setup]`` directives as name and value."""
    directives = {}
    for line in section("Setup"):
        name, _equals, value = line.partition("=")
        assert name not in directives, f"{name} is set twice"
        directives[name] = value
    return directives


# --- the script holds no facts --------------------------------------------


def test_the_script_holds_no_version_guid_or_names():
    script = text()
    version = bi.read_installer_facts(ROOT).release.version
    guid = release_facts.INSTALLER_ID.strip("{}")
    for fact in (
        version,
        guid,
        guid.lower(),
        release_facts.DISPLAY_NAME,
        release_facts.TASKBAR_ID,
        release_facts.MUTEX_NAME,
    ):
        assert fact not in script, fact


def test_every_definition_is_required_and_used():
    script = text()
    names = [
        argument[2:].partition("=")[0]
        for argument in bi.definitions(
            bi.read_installer_facts(ROOT), ROOT, ROOT / "x"
        )
    ]
    for name in names:
        assert f"#ifndef {name}\n" in script, name
        assert "{#" + name + "}" in script, name
    used = set(re.findall(r"\{#(\w+)\}", script))
    assert used == set(names)


def test_the_identifiers_brace_is_escaped():
    assert setup()["AppId"] == "{{#InstallerId}"


# --- the install rules ----------------------------------------------------


def test_lowest_privileges_and_no_all_users_dialog():
    directives = setup()
    assert directives["PrivilegesRequired"] == "lowest"
    assert directives["PrivilegesRequiredOverridesAllowed"] == ""


def test_one_fixed_per_user_folder_with_no_folder_page():
    directives = setup()
    assert directives["DefaultDirName"] == (
        r"{localappdata}\Programs\{#DisplayName}"
    )
    assert directives["DisableDirPage"] == "yes"
    assert directives["DisableProgramGroupPage"] == "yes"


# Inno Setup 6.7.3 refuses both a Windows older than MinVersion and a
# processor outside ArchitecturesAllowed with this one message
# (InitializeSetup in Projects/Src/Setup.MainFunc.pas, tag is-6_7_3).
REFUSAL_MESSAGE = "WindowsVersionNotSupported"


def test_windows_11_only_with_a_plain_refusal():
    assert setup()["MinVersion"] == "10.0.22000"
    messages = section("Messages")
    assert len(messages) == 1
    name, _equals, sentence = messages[0].partition("=")
    assert name == REFUSAL_MESSAGE
    assert sentence.startswith("This program needs Windows 11.")
    # True for both refusals: an older Windows and another processor.
    assert "older version of Windows" in sentence and "processor" in sentence


def test_x64_compatible_and_64_bit_install_mode():
    directives = setup()
    assert directives["ArchitecturesAllowed"] == "x64compatible"
    assert directives["ArchitecturesInstallIn64BitMode"] == "x64compatible"


def test_install_and_uninstall_wait_for_the_running_program():
    assert setup()["AppMutex"] == "{#MutexName}"


def test_two_shortcuts_with_the_taskbar_identity():
    icons = section("Icons")
    assert len(icons) == 2
    start_menu, desktop = icons
    assert start_menu.startswith(r'Name: "{autoprograms}\{#DisplayName}"')
    assert desktop.startswith(r'Name: "{autodesktop}\{#DisplayName}"')
    for icon in icons:
        assert f'Filename: "{EXE}"' in icon
        assert 'AppUserModelID: "{#TaskbarId}"' in icon
    assert "Tasks:" not in start_menu
    assert desktop.endswith("Tasks: desktopicon")


def test_the_desktop_task_is_checked_by_default():
    tasks = section("Tasks")
    assert len(tasks) == 1
    assert tasks[0].startswith('Name: "desktopicon"')
    assert "Flags" not in tasks[0]


def test_the_old_support_folder_is_deleted_first():
    assert section("InstallDelete") == [
        r'Type: filesandordirs; Name: "{app}\_internal"'
    ]


def test_the_whole_program_folder_is_installed():
    assert section("Files") == [
        r'Source: "{#SourceFolder}\*"; DestDir: "{app}"; '
        "Flags: recursesubdirs createallsubdirs ignoreversion"
    ]


def test_the_uninstall_entry_shows_name_version_and_icon():
    directives = setup()
    assert directives["AppName"] == "{#DisplayName}"
    assert directives["AppVersion"] == "{#ReleaseVersion}"
    assert directives["UninstallDisplayName"] == "{#DisplayName}"
    assert directives["UninstallDisplayIcon"] == EXE


def test_the_last_page_offers_to_start_the_program():
    (run,) = section("Run")
    assert run.startswith(f'Filename: "{EXE}"')
    assert "postinstall" in run
    assert "unchecked" not in run


def test_no_uninstall_delete_section():
    assert "UninstallDelete" not in sections()


def test_the_file_properties_carry_version_and_name_and_no_company():
    directives = setup()
    assert directives["VersionInfoVersion"] == "{#ReleaseVersion}"
    assert directives["VersionInfoProductName"] == "{#DisplayName}"
    assert directives["VersionInfoCompany"] == ""
    assert directives["VersionInfoCopyright"] == ""
    for name in ("AppPublisher", "AppCopyright", "AppContact"):
        assert name not in directives, name


def test_the_setup_file_and_wizard_show_the_programs_logo():
    directives = setup()
    assert directives["SetupIconFile"] == "{#SetupIcon}"
    assert directives["WizardSmallImageFile"] == "{#WizardLogo}"
    assert directives["WizardImageFile"] == "{#WizardPicture}"


def test_the_shortcuts_start_the_program_the_build_makes(tmp_path):
    name = release_facts.DISPLAY_NAME
    program = bi.bp.built_program(tmp_path, name)
    assert program.name == f"{name}.exe"
    assert program.parent == bi.bp.program_folder(tmp_path, name)
