"""Hold a project's shape in its tests.

Copy this one file into the project's tests folder and fill in the settings
below. It runs under pytest and as ``python shape_test.py``, and uses only
the Python standard library. Three rules:

1. Core imports no view. A core module (the part that decides) never imports
   a view module (the part that shows) or a forbidden name such as a window
   toolkit, at module level or inside a function, absolute or relative.
2. Words have one home. A sentence of at least MIN_WORDS words is written in
   one source file only; a second view reuses it instead of retyping it.
3. A view writes no sentence. A view module shows words the core wrote; a
   sentence typed in a view fails, except docstrings, raise messages,
   assert messages and logging arguments.

Empty or wrong settings fail with a message that says what to fix, so the
test never passes by checking nothing.
"""

from __future__ import annotations

import ast
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

# ---------------------------------------------------------------- settings
# The folder that holds the project's packages, relative to this file or
# absolute. Example: "../src".
SOURCE_ROOT = "../src"
# Dotted names of the modules or packages that decide. Example:
# ("myapp.rules", "myapp.model").
CORE = (
    "streammedic.children",
    "streammedic.collectors",
    "streammedic.containment",
    "streammedic.devicekind",
    "streammedic.devicemaker",
    "streammedic.devicetext",
    "streammedic.figures",
    "streammedic.listing",
    "streammedic.listmatch",
    "streammedic.lookback",
    "streammedic.messages",
    "streammedic.model",
    "streammedic.numberwords",
    "streammedic.powershell",
    "streammedic.programkind",
    "streammedic.release_facts",
    "streammedic.rules",
    "streammedic.running",
    "streammedic.scan",
    "streammedic.serviceexemptions",
    "streammedic.servicenames",
    "streammedic.textlimit",
    "streammedic.verdict",
)
# Dotted names of the modules or packages that show. Example:
# ("myapp.window", "myapp.textview").
# The window is named module by module so its theme can be left out: the
# theme holds colours, sizes, face names and the Qt style sheet, none of
# them words a user reads. tests/test_shape_settings.py fails when a
# module under src/streammedic is in none of CORE, VIEWS or its own list of
# modules that are neither.
VIEWS = (
    "streammedic.__main__",
    "streammedic.textview",
    "streammedic.window.app",
    "streammedic.window.findings",
    "streammedic.window.switch",
    "streammedic.window.verdictlight",
    "streammedic.window.worker",
    "streammedic.window.workingmark",
)
# Top-level names a core module may never import. Example: ("tkinter",).
# A name covers its submodules, so "streammedic.window" also keeps the theme
# and the window package itself out of the core.
FORBIDDEN_IN_CORE = (
    "PySide6",
    "streammedic.__main__",
    "streammedic.textview",
    "streammedic.window",
)
# The least number of words that makes a string a sentence.
MIN_WORDS = 4
# Sentences allowed in more than one file, each with the reason. Example:
# (("Press any key to go on", "The same prompt on purpose."),)
IGNORE_SENTENCES = ()
# Rule 3 (a view writes no sentence) is on. Switch it off only for a program
# with a core and a single view whose plan says the view words its own
# messages: set False and give that as the reason.
VIEW_SENTENCES = True
VIEW_SENTENCES_OFF_REASON = ""
# ------------------------------------------------------------ end settings

THIS_FILE = Path(__file__).resolve()
HERE = THIS_FILE.parent
PLACEHOLDER = "{}"
TOKEN = re.compile(r"\{\}|\w+")
# A format field in an ordinary string: {}, {0}, {count}, {n:>3}, {x!r}.
FORMAT_FIELD = re.compile(r"\{[\w.\[\]]*(?:![rsa])?(?::[^{}]*)?\}")
IMPORT_FUNCTIONS = {"import_module", "__import__"}
LOG_METHODS = {
    "debug",
    "info",
    "warning",
    "error",
    "exception",
    "critical",
    "fatal",
    "warn",
    "log",
}
LOGGER_NAMES = {"log", "logger", "_log", "_logger"}
TUPLE_SETTINGS = (
    ("CORE", "core"),
    ("VIEWS", "views"),
    ("FORBIDDEN_IN_CORE", "forbidden"),
    ("IGNORE_SENTENCES", "ignore"),
)


@dataclass(frozen=True)
class Settings:
    """The settings as written; settings_problems says if they are usable."""

    source_root: Path | None
    core: tuple[str, ...]
    views: tuple[str, ...]
    forbidden: tuple[str, ...]
    min_words: int
    ignore: tuple[tuple[str, str], ...] = ()
    view_sentences: bool = True
    view_sentences_off_reason: str = ""


@dataclass(frozen=True)
class SourceFile:
    """One parsed Python file: its path for reports, module name and tree."""

    label: str
    module: str
    is_package: bool
    tree: ast.Module


def current_settings() -> Settings:
    """Build Settings from the block at the top of this file.

    Values are kept as written, so a bare string where a tuple belongs is
    reported instead of being split into letters.
    """
    root = HERE / SOURCE_ROOT if SOURCE_ROOT else None
    return Settings(
        source_root=root,
        core=CORE,
        views=VIEWS,
        forbidden=FORBIDDEN_IN_CORE,
        min_words=MIN_WORDS,
        ignore=IGNORE_SENTENCES,
        view_sentences=VIEW_SENTENCES,
        view_sentences_off_reason=VIEW_SENTENCES_OFF_REASON,
    )


# ---------------------------------------------------------------- reading


def python_files(root: Path) -> list[Path]:
    """Every .py file under `root`, skipping caches, hidden folders and
    this file itself, wherever SOURCE_ROOT points."""
    found = []
    for path in sorted(root.rglob("*.py")):
        parts = path.relative_to(root).parts[:-1]
        hidden = any(p.startswith(".") or p == "__pycache__" for p in parts)
        if not hidden and path.resolve() != THIS_FILE:
            found.append(path)
    return found


def entry_named(folder: Path, name: str, want_dir: bool) -> Path | None:
    """The entry in `folder` named `name`, the exact spelling first, then
    one that differs only in case. None when there is neither."""
    if not folder.is_dir():
        return None
    entries = [e for e in folder.iterdir() if e.is_dir() == want_dir]
    for entry in entries:
        if entry.name == name:
            return entry
    for entry in entries:
        if entry.name.casefold() == name.casefold():
            return entry
    return None


def find_module(root: Path, dotted: str) -> tuple[str, list[Path]] | None:
    """Find module or package `dotted` under `root`, ignoring case.

    Returns its spelling on disk and its files, or None when it is absent.
    """
    folder, spelled = root, []
    *packages, last = dotted.split(".")
    for part in packages:
        folder = entry_named(folder, part, want_dir=True)
        if folder is None:
            return None
        spelled.append(folder.name)
    files, name = [], None
    module = entry_named(folder, last + ".py", want_dir=False)
    if module is not None:
        files.append(module)
        name = module.stem
    package = entry_named(folder, last, want_dir=True)
    if package is not None and python_files(package):
        files += python_files(package)
        name = package.name
    if not files:
        return None
    return ".".join([*spelled, name]), files


def module_files(root: Path, dotted: str) -> list[Path]:
    """The files that make up module or package `dotted` under `root`."""
    found = find_module(root, dotted)
    return found[1] if found else []


def parse_file(root: Path, path: Path) -> SourceFile:
    """Parse `path`; raise ValueError with a readable message on failure.

    The bytes go to the parser, so a byte order mark or a coding line is
    read the way Python reads it.
    """
    relative = path.relative_to(root)
    label = relative.as_posix()
    try:
        tree = ast.parse(path.read_bytes(), filename=label)
    except (SyntaxError, UnicodeDecodeError, ValueError) as error:
        raise ValueError(
            f"{label} cannot be read as Python ({error}). "
            "Fix the file or move it out of SOURCE_ROOT."
        ) from error
    parts = list(relative.with_suffix("").parts)
    is_package = parts[-1] == "__init__"
    if is_package:
        parts.pop()
    return SourceFile(label, ".".join(parts), is_package, tree)


def parse_all(root: Path, paths: list[Path]):
    """Parse each path; return (parsed files, problems)."""
    parsed, problems = [], []
    for path in paths:
        try:
            parsed.append(parse_file(root, path))
        except ValueError as error:
            problems.append(str(error))
    return parsed, problems


# --------------------------------------------------------------- settings


def overlaps(first: str, second: str) -> bool:
    """True when one dotted name is the other or a part of it."""
    return (
        first == second
        or first.startswith(second + ".")
        or second.startswith(first + ".")
    )


def form_problems(settings: Settings) -> list[str]:
    """Say which tuple settings were written as a bare string."""
    problems = []
    for name, field in TUPLE_SETTINGS:
        value = getattr(settings, field)
        if isinstance(value, str):
            example = (value, "the reason") if field == "ignore" else value
            problems.append(
                f"shape_test: {name} is a bare string, which is read letter "
                f"by letter. Write it as a tuple, with the comma: "
                f"{(example,)!r}."
            )
    return problems


def module_problems(settings: Settings) -> list[str]:
    """Say which core or view names are missing or spelled differently."""
    problems = []
    for kind, names in (("core", settings.core), ("view", settings.views)):
        for name in names:
            found = find_module(settings.source_root, name)
            if found is None:
                problems.append(
                    f"shape_test: {kind} module {name!r} is not found under "
                    "the source root. Use its dotted name, such as "
                    "'myapp.rules'."
                )
            elif found[0] != name:
                problems.append(
                    f"shape_test: {kind} module {name!r} is spelled "
                    f"{found[0]!r} on disk. Use that spelling."
                )
    return problems


def settings_problems(settings: Settings) -> list[str]:
    """Say what is wrong with the settings; an empty list means usable."""
    problems = form_problems(settings)
    if problems:
        return problems
    if settings.source_root is None or not settings.core:
        return [
            "shape_test: fill in the settings at the top of shape_test.py: "
            "SOURCE_ROOT, CORE, and VIEWS or FORBIDDEN_IN_CORE."
        ]
    if not settings.views and not settings.forbidden:
        return [
            "shape_test: fill in VIEWS or FORBIDDEN_IN_CORE; with neither, "
            "rule 1 has nothing to check."
        ]
    if not isinstance(settings.min_words, int) or settings.min_words < 2:
        return ["shape_test: MIN_WORDS must be a whole number of 2 or more."]
    root = settings.source_root
    if not root.is_dir():
        return [
            f"shape_test: the source root {root.name!r} is not a folder. "
            "Set SOURCE_ROOT relative to shape_test.py."
        ]
    if not python_files(root):
        return [
            f"shape_test: the source root {root.name!r} has no Python files. "
            "Point SOURCE_ROOT at the folder that holds the packages."
        ]
    problems = module_problems(settings)
    for core in settings.core:
        for view in settings.views:
            if overlaps(core, view):
                problems.append(
                    f"shape_test: {core!r} and {view!r} are both core and "
                    "view. Name each module on one side only."
                )
    return problems


# ----------------------------------------------------------------- rule 1


def resolve_relative(source: SourceFile, level: int, name: str | None) -> str:
    """Turn a relative import into an absolute dotted name."""
    package = source.module.split(".")
    if not source.is_package:
        package = package[:-1]
    keep = len(package) - (level - 1)
    parts = package[: max(keep, 0)]
    if name:
        parts.append(name)
    return ".".join(parts)


def literal_import_name(node: ast.Call, source: SourceFile) -> str | None:
    """The module a call like import_module('x') loads, when it is literal."""
    func = node.func
    called = func.attr if isinstance(func, ast.Attribute) else None
    if isinstance(func, ast.Name):
        called = func.id
    if called not in IMPORT_FUNCTIONS or not node.args:
        return None
    first = node.args[0]
    if not isinstance(first, ast.Constant) or not isinstance(first.value, str):
        return None
    name = first.value
    level = len(name) - len(name.lstrip("."))
    if level:
        return resolve_relative(source, level, name[level:] or None)
    return name


def imported_names(source: SourceFile):
    """Yield (line, dotted name) for every import the file makes."""
    for node in ast.walk(source.tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = resolve_relative(source, node.level, node.module)
            yield node.lineno, base
            for alias in node.names:
                if alias.name != "*":
                    yield node.lineno, f"{base}.{alias.name}".lstrip(".")
        elif isinstance(node, ast.Call):
            name = literal_import_name(node, source)
            if name:
                yield node.lineno, name


def core_import_problems(settings: Settings) -> list[str]:
    """Rule 1: list every core import of a view or forbidden name."""
    problems = settings_problems(settings)
    if problems:
        return problems
    root = settings.source_root
    paths = sorted(
        {path for name in settings.core for path in module_files(root, name)}
    )
    sources, problems = parse_all(root, paths)
    targets = [("view", name) for name in settings.views]
    targets += [("forbidden name", name) for name in settings.forbidden]
    for source in sources:
        seen = set()
        for line, name in imported_names(source):
            for kind, target in targets:
                hit = name == target or name.startswith(target + ".")
                if hit and (line, target) not in seen:
                    seen.add((line, target))
                    problems.append(
                        f"{source.label}:{line}: core module imports "
                        f"{kind} {target!r} (as {name!r})"
                    )
    return problems


# ----------------------------------------------------------------- rule 2


def docstring_nodes(tree: ast.Module) -> set[int]:
    """The ids of every docstring constant in the tree."""
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, owners) and node.body:
            first = node.body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
            ):
                found.add(id(first.value))
    return found


def fstring_text(node: ast.JoinedStr) -> str:
    """An f-string's text with every field shown as one placeholder."""
    pieces = []
    for value in node.values:
        if isinstance(value, ast.Constant):
            pieces.append(str(value.value))
        else:
            pieces.append(f" {PLACEHOLDER} ")
    return "".join(pieces)


def is_logging_call(node: ast.Call) -> bool:
    """True when the receiver is plainly a logger.

    That is the logging module itself (logging.warning(...)), or a name or
    attribute called log, logger, _log or _logger in any case, calling one
    of LOG_METHODS. st.error(...) and QMessageBox.warning(...) show words
    to a user, so they are not logging calls.
    """
    func = node.func
    if not isinstance(func, ast.Attribute):
        return False
    owner = func.value
    if isinstance(owner, ast.Name) and owner.id == "logging":
        return True
    if isinstance(owner, ast.Name):
        last = owner.id
    elif isinstance(owner, ast.Attribute):
        last = owner.attr
    else:
        return False
    return last.lower() in LOGGER_NAMES and func.attr in LOG_METHODS


def message_nodes(tree: ast.Module) -> set[int]:
    """Ids of every node inside a raise, an assert or a logging call's
    arguments: text a user does not read in normal use."""
    found = set()
    for node in ast.walk(tree):
        parts = []
        if isinstance(node, ast.Raise):
            parts = [node.exc, node.cause]
        elif isinstance(node, ast.Assert):
            parts = [node.test, node.msg]
        elif isinstance(node, ast.Call) and is_logging_call(node):
            parts = [*node.args, *(word.value for word in node.keywords)]
        for part in parts:
            if part is not None:
                found.update(id(inner) for inner in ast.walk(part))
    return found


def string_literals(tree: ast.Module, skip_messages: bool = False):
    """Yield (line, text) for every string literal except docstrings.

    With `skip_messages`, also leave out raise, assert and logging text.
    """
    skip = docstring_nodes(tree)
    if skip_messages:
        skip |= message_nodes(tree)
    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        if isinstance(node, ast.JoinedStr):
            skip.update(id(inner) for inner in ast.walk(node))
            yield node.lineno, fstring_text(node)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.lineno, node.value


def fold(text: str) -> tuple[str, int]:
    """Fold case, spacing and punctuation; return (key, number of words).

    A format field such as {count} or {n:>3} becomes one placeholder, the
    same as an f-string field.
    """
    text = FORMAT_FIELD.sub(f" {PLACEHOLDER} ", text)
    tokens = TOKEN.findall(text.casefold())
    words = sum(1 for token in tokens if any(c.isalpha() for c in token))
    return " ".join(tokens), words


def ignore_problems(settings: Settings) -> list[str]:
    """Say which ignore entries are not a (sentence, reason) pair."""
    problems = []
    for entry in settings.ignore:
        if (
            isinstance(entry, str)
            or len(entry) != 2
            or not all(isinstance(part, str) for part in entry)
            or not entry[1].strip()
        ):
            problems.append(
                f"shape_test: ignore entry {entry!r} needs a sentence and a "
                "reason: ('the sentence', 'why it may repeat')."
            )
    return problems


def sentence_problems(settings: Settings) -> list[str]:
    """Rule 2: list every sentence found in two or more files."""
    problems = settings_problems(settings) or ignore_problems(settings)
    if problems:
        return problems
    root = settings.source_root
    sources, problems = parse_all(root, python_files(root))
    ignored = {fold(sentence)[0]: sentence for sentence, _ in settings.ignore}
    places = defaultdict(list)
    for source in sources:
        for line, text in string_literals(source.tree):
            key, words = fold(text)
            if words >= settings.min_words:
                places[key].append((source.label, line, text))
    for key, sentence in ignored.items():
        if key not in places:
            problems.append(
                f"shape_test: ignore entry {sentence!r} matches no sentence "
                "in the source. Remove it."
            )
    for key, found in places.items():
        if key in ignored or len({label for label, _, _ in found}) < 2:
            continue
        where = ", ".join(f"{label}:{line}" for label, line, _ in found)
        problems.append(f"sentence {found[0][2]!r} is written in: {where}")
    return problems


# ----------------------------------------------------------------- rule 3


def in_views(source: SourceFile, views: tuple[str, ...]) -> bool:
    """True when the file is one of the view modules or inside one."""
    return any(
        source.module == view or source.module.startswith(view + ".")
        for view in views
    )


def view_sentence_problems(settings: Settings) -> list[str]:
    """Rule 3: list every sentence typed in a view module."""
    problems = settings_problems(settings) or ignore_problems(settings)
    if problems:
        return problems
    if not settings.view_sentences:
        if not settings.view_sentences_off_reason.strip():
            return [
                "shape_test: VIEW_SENTENCES is off; give the reason in "
                "VIEW_SENTENCES_OFF_REASON, or switch it back on."
            ]
        return []
    if not settings.views:
        return [
            "shape_test: VIEWS is empty, so rule 3 has nothing to check. "
            "Name the view modules in VIEWS, or set VIEW_SENTENCES = False "
            "and give the reason in VIEW_SENTENCES_OFF_REASON."
        ]
    root = settings.source_root
    sources, problems = parse_all(root, python_files(root))
    ignored = {fold(sentence)[0] for sentence, _ in settings.ignore}
    for source in sources:
        if not in_views(source, settings.views):
            continue
        for line, text in string_literals(source.tree, skip_messages=True):
            key, words = fold(text)
            if words >= settings.min_words and key not in ignored:
                problems.append(
                    f"{source.label}:{line}: view writes sentence {text!r}"
                )
    return problems


# ---------------------------------------------------------------- running


def test_core_imports_no_view():
    """Rule 1 on this project's settings."""
    problems = core_import_problems(current_settings())
    assert not problems, "\n".join(problems)


def test_words_have_one_home():
    """Rule 2 on this project's settings."""
    problems = sentence_problems(current_settings())
    assert not problems, "\n".join(problems)


def test_views_write_no_sentence():
    """Rule 3 on this project's settings."""
    problems = view_sentence_problems(current_settings())
    assert not problems, "\n".join(problems)


def main() -> int:
    """Run the three rules, print what they find, return the exit code."""
    settings = current_settings()
    failed = False
    for title, rule in (
        ("Rule 1, core imports no view", core_import_problems),
        ("Rule 2, words have one home", sentence_problems),
        ("Rule 3, a view writes no sentence", view_sentence_problems),
    ):
        problems = rule(settings)
        failed = failed or bool(problems)
        print(f"{title}: {'FAIL' if problems else 'pass'}")
        for problem in problems:
            print(f"  {problem}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
