from __future__ import annotations

import ast
from typing import Any

from trustgrid.tg_models import RuleValidationResult


def validate_python_rule_syntax(source_code: str) -> tuple[bool, list[str]]:
    errors: list[str] = []
    code = (source_code or "").strip()
    if not code:
        return False, ["Source code is empty."]
    try:
        ast.parse(code)
        return True, []
    except SyntaxError as exc:
        line = getattr(exc, "lineno", "?")
        msg = getattr(exc, "msg", str(exc))
        return False, [f"Syntax error at line {line}: {msg}"]
    except Exception as exc:
        return False, [f"Unable to parse source code: {exc}"]


def validate_rule_interface(source_code: str) -> tuple[bool, list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    code = (source_code or "").strip()
    if not code:
        return False, ["Source code is empty."], []

    try:
        tree = ast.parse(code)
    except Exception as exc:
        return False, [f"AST parse failed: {exc}"], []

    run_rule_node = None
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "run_rule":
            run_rule_node = node
            break

    if run_rule_node is None:
        return False, ["Required function 'run_rule(df, params)' was not found."], []

    arg_names = [a.arg for a in run_rule_node.args.args]
    if len(arg_names) < 2:
        errors.append("Function 'run_rule' must accept at least two parameters: df, params.")
    else:
        if arg_names[0] != "df":
            warnings.append(f"First parameter is '{arg_names[0]}'; expected 'df'.")
        if arg_names[1] != "params":
            warnings.append(f"Second parameter is '{arg_names[1]}'; expected 'params'.")

    return len(errors) == 0, errors, warnings


def build_sample_rule_module(source_code: str) -> dict[str, Any]:
    """Return safe AST-derived metadata about the module without executing it."""
    tree = ast.parse(source_code or "")
    functions: list[dict[str, Any]] = []
    imports: list[str] = []
    assignments: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            functions.append({
                "name": node.name,
                "args": [arg.arg for arg in node.args.args],
                "lineno": getattr(node, "lineno", None),
                "docstring": ast.get_docstring(node) or "",
            })
        elif isinstance(node, ast.Import):
            imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            imports.extend(f"{module}.{alias.name}" if module else alias.name for alias in node.names)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assignments.append(target.id)
    return {
        "functions": functions,
        "imports": imports,
        "assignments": assignments,
        "has_run_rule": any(fn["name"] == "run_rule" for fn in functions),
    }


def validate_rule_code(source_code: str) -> RuleValidationResult:
    syntax_ok, syntax_errors = validate_python_rule_syntax(source_code)
    if not syntax_ok:
        return RuleValidationResult(
            ok=False,
            syntax_ok=False,
            interface_ok=False,
            sample_run_ok=False,
            errors=syntax_errors,
            warnings=[],
        )

    interface_ok, interface_errors, interface_warnings = validate_rule_interface(source_code)
    if not interface_ok:
        return RuleValidationResult(
            ok=False,
            syntax_ok=True,
            interface_ok=False,
            sample_run_ok=False,
            errors=interface_errors,
            warnings=interface_warnings,
        )

    return RuleValidationResult(
        ok=True,
        syntax_ok=True,
        interface_ok=True,
        sample_run_ok=False,
        errors=[],
        warnings=interface_warnings,
    )
