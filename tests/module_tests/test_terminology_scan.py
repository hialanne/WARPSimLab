"""Source scan: user-facing modules contain no Husband/Wife/Second Person display text.

Internal report-data keys may keep the old names because renderers map them to display labels;
they are listed explicitly below. Docstrings and identifiers are not user-facing and are skipped.
"""

import ast
from pathlib import Path
import re

SOURCE_ROOT = Path(__file__).resolve().parents[2] / "src" / "warpsimlab"

# Report-data keys that are translated at render time (tax_report.PERSON_LABELS, summary_report.KEY_DISPLAY_LABELS).
ALLOWED_INTERNAL_KEYS = {
    "Husband Age", "Wife Age", "Husband Required RMD", "Wife Required RMD", "Husband QCD", "Wife QCD",
    "Husband First RMD Year", "Wife First RMD Year", "Husband Lifetime Required RMD", "Wife Lifetime Required RMD",
    "Husband Lifetime QCD", "Wife Lifetime QCD", "Second Person Enabled",
    "Husband RMD Starting Age", "Wife RMD Starting Age",
}

OLD_DISPLAY_TERMS = re.compile(r"\b(Husband|Wife|HUSBAND|WIFE)\b|Second Person|second person")
LOWERCASE_PROSE = re.compile(r"\b(husband|wife)('s)?\b")


def _user_facing_modules():
    modules = []
    for folder in ("gui", "outputDialogs", "reports"):
        modules.extend(sorted((SOURCE_ROOT / folder).rglob("*.py")))
    modules.extend(sorted((SOURCE_ROOT / "sim").glob("run_sim_*report*.py")))
    return modules


def _docstring_nodes(tree):
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docstrings.add(id(first.value))
    return docstrings


def _string_constants(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = _docstring_nodes(tree)
    constants = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            constants.append((node.lineno, node.value))
    return constants


def test_scan_covers_the_modules_changed_by_the_terminology_update():
    names = set()
    for path in _user_facing_modules():
        names.add(path.name)
    for expected in ("gui_ageLongevity.py", "gui_specialIncome.py", "gui_roth.py", "gui_annotations.py",
                     "gui_scenarioSliders.py", "summaryOverview.py", "tax_report.py", "year_by_year_report.py",
                     "run_sim_year_by_year_report.py", "run_sim_summary_report.py"):
        assert expected in names


def test_user_facing_strings_contain_no_old_person_terminology():
    violations = []
    for path in _user_facing_modules():
        for line, text in _string_constants(path):
            if text in ALLOWED_INTERNAL_KEYS:
                continue
            has_old_term = OLD_DISPLAY_TERMS.search(text) is not None
            # Lowercase internal keys ("husband") are allowed; prose with spaces is user-facing.
            has_prose = " " in text.strip() and LOWERCASE_PROSE.search(text) is not None
            if has_old_term or has_prose:
                violations.append(f"{path.relative_to(SOURCE_ROOT)}:{line}: {text!r}")
    assert violations == []


def test_every_allowed_internal_key_has_a_render_time_display_label():
    from src.warpsimlab.reports import summary_report, tax_report

    translated = set(tax_report.PERSON_LABELS) | set(summary_report.KEY_DISPLAY_LABELS)
    assert ALLOWED_INTERNAL_KEYS - translated == set()
    assert tax_report.PERSON_LABELS["Husband RMD Starting Age"] == "Your RMD Starting Age"
    assert tax_report.PERSON_LABELS["Wife RMD Starting Age"] == "Spouse's RMD Starting Age"
