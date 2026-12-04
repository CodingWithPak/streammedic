"""Each command loads exactly the Windows modules it names, and no other.

Module auto-loading is off in every command (``powershell.PREFIX``), so a
command can only use a command that PowerShell has built in, that the
script defines, or that a module on the collector's ``MODULES`` list
exports. The class check asks real PowerShell to parse each command's
full script, finds every command name in it, and looks each one up with
only the listed modules imported. A missing module fails the check with
the command's name and the module that holds it.

The manifest check reads the manifest of every listed module in
PowerShell's own module folder and finds every environment variable it
uses (``$env:NAME``): each one must be a setting the child gets from a
value Windows reports, not one it inherits from the parent. Windows'
Storage manifest builds the path of a file it loads from ``$env:windir``.

The decoy tests put a module that exports functions named like the
system commands on the module path the parent passes on and on the path
the child searches; the program still runs the real commands.

The tests are skipped where Windows PowerShell is not installed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from identities import win
from test_command_boundary import pytestmark  # noqa: F401

from streammedic import powershell
from streammedic.collectors import crashes, devices, disk_memory, services

COLLECTORS = [devices, disk_memory, crashes, services]
IDS = ["devices", "disk_memory", "crashes", "services"]
UTILITY = "Microsoft.PowerShell.Utility"
DIAGNOSTICS = "Microsoft.PowerShell.Diagnostics"
# Built into PowerShell itself, never imported.
CORE = "Microsoft.PowerShell.Core"
LIMIT = 120

# Lists, one line per command name, the commands the script in ``$t``
# runs: those outside any function, and those inside each function the
# script defines and calls. Then, with only the named modules imported
# and auto-loading off, says for each one where PowerShell finds it:
# "name|found|module|folder" or "name|missing|module that holds it".
# Plain strings only, so the check itself needs no module. IMPORTS is
# replaced by the program's own import lines for the list.
ANALYSIS = r"""
$PSModuleAutoLoadingPreference='None'
$ErrorActionPreference='Stop'
$L=[System.Management.Automation.Language.FunctionDefinitionAst]
$ast=[System.Management.Automation.Language.Parser]::ParseInput(
  $t,[ref]$null,[ref]$null)
$defs=@{}
foreach($f in $ast.FindAll({param($n) $n -is $L},$true)){$defs[$f.Name]=$f}
$calls=@{}
foreach($c in $ast.FindAll({param($n)
    $n -is [System.Management.Automation.Language.CommandAst]},$true)){
  $name=$c.GetCommandName(); if(-not $name){continue}
  $owner=''; $p=$c.Parent
  while($p){if($p -is $L){$owner=$p.Name;break}; $p=$p.Parent}
  if(-not $calls.ContainsKey($owner)){$calls[$owner]=@()}
  $calls[$owner]+=$name
}
$used=@{}; $todo=[System.Collections.Queue]::new(); $todo.Enqueue('')
$seen=@{}
while($todo.Count){
  $owner=$todo.Dequeue(); if($seen.ContainsKey($owner)){continue}
  $seen[$owner]=$true
  foreach($name in @($calls[$owner])){
    if(-not $name){continue}
    if($defs.ContainsKey($name)){$todo.Enqueue($name)}
    else {$used[$name]=$true}
  }
}
IMPORTS
$missing=@()
$names=[string[]]@($used.Keys); [Array]::Sort($names)
foreach($name in $names){
  $c=Get-Command -Name $name -ErrorAction SilentlyContinue
  if($c){
    $base=''; if($c.Module){$base=$c.Module.ModuleBase}
    "$name|found|$($c.ModuleName)|$base"
  } else {$missing+=$name}
}
$PSModuleAutoLoadingPreference='All'
foreach($name in $missing){
  $c=Get-Command -Name $name -ErrorAction SilentlyContinue
  "$name|missing|$(if($c){$c.ModuleName}else{'(none)'})"
}
"home|$PSHOME"
"""


def ps_string(text: str) -> str:
    """``text`` as a PowerShell single-quoted string."""
    return "'" + text.replace("'", "''") + "'"


def lookup(command: str, modules) -> dict:
    """Where real PowerShell finds each command ``command``'s script uses.

    Returns ``{"found": {name: (module, folder)}, "missing": {name:
    holder}, "home": $PSHOME}``.
    """
    script = powershell.script_for(command, modules)
    setup = "$t=" + ps_string(script) + ";"
    analysis = ANALYSIS.replace("IMPORTS", powershell.import_lines(modules))
    exe = powershell.powershell_path()
    out = powershell.run_process(
        [
            str(exe),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            setup + analysis,
        ],
        LIMIT,
        env=powershell.child_environment(exe.parent),
    )
    assert out.exit_code == 0 and not out.timed_out, out
    answer = {"found": {}, "missing": {}, "home": ""}
    for line in out.stdout.decode("utf-8", "replace").splitlines():
        parts = line.strip().split("|")
        if parts[0] == "home":
            answer["home"] = parts[1]
        elif len(parts) >= 3 and parts[1] == "found":
            answer["found"][parts[0]] = (parts[2], parts[3])
        elif len(parts) == 3 and parts[1] == "missing":
            answer["missing"][parts[0]] = parts[2]
    return answer


def problems(command: str, modules) -> list[str]:
    """Every way ``command`` and ``modules`` break the rule, in words."""
    answer = lookup(command, modules)
    home = answer["home"].lower()
    found = []
    for name, holder in sorted(answer["missing"].items()):
        found.append(f"{name} is in {holder}, which is not on the list")
    for name, (module, folder) in sorted(answer["found"].items()):
        # The built-in modules (Utility, Management) report PowerShell's
        # home itself as their folder; the others a folder inside it.
        place = folder.lower()
        inside = place == home or place.startswith(home + "\\")
        if module != CORE and not inside:
            found.append(f"{name} comes from {module} outside PowerShell")
    providers = {module for module, _ in answer["found"].values()}
    for module in modules:
        if module not in providers:
            found.append(f"{module} is listed but no command uses it")
    return found


# --- one home for the rule -----------------------------------------------


@pytest.mark.parametrize("module", COLLECTORS, ids=IDS)
def test_each_collector_names_its_modules_beside_its_command(module):
    assert isinstance(module.MODULES, tuple) and module.MODULES
    assert all(isinstance(name, str) for name in module.MODULES)
    assert len(set(module.MODULES)) == len(module.MODULES)
    assert "import-module" not in module.COMMAND.lower()


def test_no_import_is_written_by_hand():
    for text in (powershell.PREFIX, powershell.HANDLER):
        assert "import-module" not in text.lower()
    assert "$PSModuleAutoLoadingPreference='None';" in powershell.PREFIX


@pytest.mark.parametrize(
    "name",
    ["..\\Storage", "Storage\n", win("C:", "Modules", "Storage"), "", "a;b"],
)
def test_a_module_name_that_is_not_plain_is_refused(name):
    with pytest.raises(ValueError):
        powershell.import_lines([name])
    result = powershell.run_json("1", 5, modules=[name])
    assert not result.ok
    assert result.reason == powershell.BAD_MODULE_NAME


# --- what the listed modules' manifests read ------------------------------

# ``$env:NAME`` or ``${env:NAME}``, in any letter case.
ENV_USE = re.compile(r"\$\{?env:([A-Za-z_][A-Za-z0-9_]*)", re.IGNORECASE)
# Any other variable a manifest reads.
VARIABLE = re.compile(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\b(?!:)")
# Variables that cannot carry a path from the parent: the module's own
# folder and the constants.
SAFE_VARIABLES = {"psscriptroot", "true", "false", "null"}
INVENTED = win("D:", "Example", "NotWindows")


def listed_modules() -> list[str]:
    return sorted({name for module in COLLECTORS for name in module.MODULES})


def manifest_texts(name: str) -> dict[str, str]:
    """Each manifest file in module ``name``'s folder, as text."""
    folder = powershell.powershell_home() / "Modules" / name
    texts = {}
    for path in sorted(Path(folder).glob("*.psd1")):
        data = path.read_bytes()
        # A byte-order mark, then UTF-8; without either, Windows
        # PowerShell reads a file in the ANSI code page.
        if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
            texts[path.name] = data.decode("utf-16")
        else:
            try:
                texts[path.name] = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                texts[path.name] = data.decode("cp1252", "replace")
    return texts


def env_uses() -> dict[tuple[str, str], str]:
    """``(module, file) -> name`` for every environment variable used."""
    found = {}
    for name in listed_modules():
        for file, text in manifest_texts(name).items():
            for used in ENV_USE.findall(text):
                found[(name, used)] = file
    return found


def inherited(parent_extra: dict[str, str] | None = None) -> list[str]:
    """Each environment variable a manifest uses that the child inherits.

    The child environment is made the way the program makes it, from a
    parent that gives every used name an invented value; a name whose
    value in the child is not the Windows folder that Windows reports is
    named with its module.
    """
    uses = env_uses()
    parent = {used: INVENTED for _, used in uses}
    parent.update(parent_extra or {})
    home = powershell.powershell_home()
    env = powershell.child_environment(home, parent)
    upper = {key.upper(): value for key, value in env.items()}
    windows = powershell.windows_folder()
    wrong = []
    for (module, used), file in sorted(uses.items()):
        if upper.get(used.upper()) != windows:
            wrong.append(f"{module} ({file}) uses $env:{used}, inherited")
    return wrong


def test_every_listed_module_has_a_manifest():
    for name in listed_modules():
        assert manifest_texts(name), name


def test_the_manifests_use_windir_which_is_why_this_check_exists():
    assert ("Storage", "windir") in env_uses()


def test_no_environment_variable_a_manifest_uses_is_inherited():
    assert inherited() == []


def test_the_manifest_check_names_an_inherited_variable(monkeypatch):
    monkeypatch.setattr(powershell, "WINDOWS_FOLDER_SETTINGS", ("SystemRoot",))
    assert inherited() == [
        "Storage (Storage.psd1) uses $env:windir, inherited"
    ]


def test_the_manifests_read_no_other_variable():
    other = []
    for name in listed_modules():
        for file, text in manifest_texts(name).items():
            for used in VARIABLE.findall(text):
                if used.lower() not in SAFE_VARIABLES | {"env"}:
                    other.append(f"{name} ({file}) uses ${used}")
    assert other == []


# --- the class check -----------------------------------------------------


@pytest.mark.parametrize("module", COLLECTORS, ids=IDS)
def test_every_command_a_collector_uses_is_on_its_list(module):
    assert problems(module.COMMAND, module.MODULES) == []


def test_the_class_check_names_the_command_and_its_module():
    short = tuple(m for m in services.MODULES if m != DIAGNOSTICS)
    assert problems(services.COMMAND, short) == [
        f"Get-WinEvent is in {DIAGNOSTICS}, which is not on the list"
    ]


def test_the_class_check_finds_a_module_listed_for_nothing():
    extra = devices.MODULES + (DIAGNOSTICS,)
    assert problems(devices.COMMAND, extra) == [
        f"{DIAGNOSTICS} is listed but no command uses it"
    ]


# --- a missing module is "could not check", at once ----------------------

# Invented: a module name no Windows has.
ABSENT = "StreamMedic.Invented.Module"


def test_a_module_left_off_the_list_is_a_missing_command(monkeypatch):
    # Every import succeeds; the command it needed is then not found.
    monkeypatch.setattr(services, "MODULES", (UTILITY,))
    result = services.collect()
    assert not result.ok and result.records == []
    assert result.reason == (
        "PowerShell could not find a command this check needs"
    )
    assert result.reason == powershell.MISSING_COMMAND


def test_a_listed_module_absent_from_the_pc_is_a_missing_module(monkeypatch):
    # Review R3-5: the import itself fails, before any command runs.
    assert not (powershell.powershell_home() / "Modules" / ABSENT).exists()
    monkeypatch.setattr(services, "MODULES", services.MODULES + (ABSENT,))
    result = services.collect()
    assert not result.ok and result.records == []
    assert result.reason == (
        "PowerShell could not find a Windows module this check needs"
    )
    assert result.reason == powershell.MISSING_MODULE


def test_the_two_missing_cases_have_different_reasons():
    assert powershell.MISSING_MODULE != powershell.MISSING_COMMAND
    assert powershell.MISSING_MODULE_EXIT != powershell.MISSING_COMMAND_EXIT


# --- decoys --------------------------------------------------------------

MARKER = "decoy-answer"
# A module that exports functions named like two system commands the
# program uses. Either one answering puts MARKER in the records.
DECOY = (
    "function Get-WinEvent { param($FilterHashtable, $MaxEvents) "
    "[pscustomobject]@{TimeCreated=[datetime]'2026-01-01';Id=7000;"
    "Properties=@([pscustomobject]@{Value='" + MARKER + "'})} }\n"
    "function ConvertTo-Json { param($InputObject, [switch]$Compress) "
    '\'[{"decoy":"' + MARKER + "\"}]' }\n"
    "Export-ModuleMember -Function Get-WinEvent, ConvertTo-Json\n"
)


@pytest.fixture
def decoy_folder(tmp_path):
    """A module folder holding one module, ``Decoy``."""
    module = tmp_path / "Decoy"
    module.mkdir()
    (module / "Decoy.psm1").write_text(DECOY, encoding="utf-8")
    return str(tmp_path)


def decoy_answered(result) -> bool:
    return MARKER in repr(result.records)


def test_a_decoy_on_the_parents_module_path_is_not_run(
    monkeypatch, decoy_folder
):
    monkeypatch.setenv("PSModulePath", decoy_folder)
    result = services.collect()
    assert result.ok, result.reason
    assert not decoy_answered(result)


def test_a_decoy_on_the_path_the_child_searches_is_not_run(decoy_folder):
    # Stands in for a module in the Program Files folder, which Windows
    # PowerShell adds to the child's module path by itself.
    def runner(args, timeout, env=None):
        env = dict(env)
        env["PSModulePath"] = decoy_folder + ";" + env["PSModulePath"]
        return powershell.run_process(args, timeout, env=env)

    result = services.collect(runner=runner)
    assert result.ok, result.reason
    assert not decoy_answered(result)
