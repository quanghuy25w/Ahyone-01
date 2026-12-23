"""Static import isolation test ensuring eval_oracle/ never imports agent/, tools/, or eval/."""

import ast
from pathlib import Path


FORBIDDEN_ROOTS = {"agent", "tools", "eval"}


def scan_forbidden_imports(source: str, filename: str = "<memory>") -> list[str]:
    """Detect static and dynamic imports targeting agent/, tools/, or eval/."""
    tree = ast.parse(source, filename=filename)
    violations: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root in FORBIDDEN_ROOTS:
                    violations.append(f"{filename}:{node.lineno} import '{alias.name}'")
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                # Relative imports inside eval_oracle stay inside eval_oracle unless level escapes root
                if node.level > 1:
                    violations.append(f"{filename}:{node.lineno} deep relative import level={node.level}")
            elif node.module:
                root = node.module.split(".", 1)[0]
                if root in FORBIDDEN_ROOTS:
                    violations.append(f"{filename}:{node.lineno} from '{node.module}'")
        elif isinstance(node, ast.Call):
            func_name = ""
            if isinstance(node.func, ast.Name):
                func_name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                func_name = node.func.attr
            if func_name in {"__import__", "import_module"}:
                if not node.args:
                    violations.append(f"{filename}:{node.lineno} dynamic call '{func_name}()'")
                    continue
                first_arg = node.args[0]
                if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                    root = first_arg.value.lstrip(".").split(".", 1)[0]
                    if root in FORBIDDEN_ROOTS:
                        violations.append(
                            f"{filename}:{node.lineno} dynamic {func_name}('{first_arg.value}')"
                        )
                else:
                    violations.append(
                        f"{filename}:{node.lineno} non-literal dynamic {func_name}(...)"
                    )

    return violations


def test_eval_oracle_has_no_forbidden_imports():
    oracle_dir = Path(__file__).resolve().parent.parent / "eval_oracle"
    assert oracle_dir.is_dir(), "eval_oracle/ directory must exist"
    py_files = sorted(oracle_dir.rglob("*.py"))
    assert py_files, "eval_oracle/ must contain Python modules"

    violations: list[str] = []
    for path in py_files:
        violations.extend(scan_forbidden_imports(path.read_text(encoding="utf-8"), path.name))

    assert not violations, f"Oracle isolation violated: {violations}"


def test_scanner_catches_dynamic_import_bypasses():
    assert scan_forbidden_imports("__import__('tools.paths')")
    assert scan_forbidden_imports("import importlib\nimportlib.import_module('agent.policy')")
    assert scan_forbidden_imports("import importlib\nname = 'eval'\nimportlib.import_module(name)")
    assert not scan_forbidden_imports("import hashlib\nimport importlib\nimportlib.import_module('json')")
