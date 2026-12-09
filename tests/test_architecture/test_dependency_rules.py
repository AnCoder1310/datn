"""Static checks for the role-based module boundaries (docs/architecture/DEPENDENCY_RULES.md)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "backend" / "app"
MODULES = APP / "modules"
ROLES = ("admin", "advisor", "customer")


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


def _files(root: Path):
    return sorted(p for p in root.rglob("*.py") if "__pycache__" not in p.parts)


@pytest.mark.parametrize("role", ROLES)
def test_role_module_never_imports_another_role(role):
    others = [f"backend.app.modules.{other}" for other in ROLES if other != role]
    violations = [
        (path.relative_to(APP).as_posix(), module)
        for path in _files(MODULES / role)
        for module in _imports(path)
        if any(module == other or module.startswith(other + ".") for other in others)
    ]
    assert violations == []


def test_shared_module_never_imports_a_role_module():
    violations = [
        (path.relative_to(APP).as_posix(), module)
        for path in _files(MODULES / "shared")
        for module in _imports(path)
        if any(module.startswith(f"backend.app.modules.{role}") for role in ROLES)
    ]
    assert violations == []


def test_core_depends_on_nothing_above_it():
    violations = [
        (path.relative_to(APP).as_posix(), module)
        for path in _files(APP / "core")
        for module in _imports(path)
        if module.startswith(("backend.app.modules", "backend.app.api"))
    ]
    assert violations == []


def test_modules_do_not_depend_on_the_http_api_package():
    """``api`` is the composition/compatibility layer; modules must not reach back into it."""
    violations = [
        (path.relative_to(APP).as_posix(), module)
        for path in _files(MODULES)
        for module in _imports(path)
        if module.startswith("backend.app.api")
    ]
    assert violations == []


def test_no_import_cycles_between_backend_packages():
    """Module-level imports between backend.app files must form a DAG (function-level lazy imports excluded)."""
    graph: dict[str, set[str]] = {}
    for path in _files(APP):
        name = "backend.app." + ".".join(path.relative_to(APP).with_suffix("").parts)
        name = name.removesuffix(".__init__")
        tree = ast.parse(path.read_text(encoding="utf-8"))
        deps = set()
        for node in tree.body:  # top level only: lazy imports inside functions are allowed to break cycles
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("backend.app"):
                # ``from pkg import submodule`` depends on the submodule, not on the package's other exports.
                for alias in node.names:
                    submodule = f"{node.module}.{alias.name}"
                    deps.add(submodule if (APP / Path(*submodule.split(".")[2:])).with_suffix(".py").exists()
                             or (APP / Path(*submodule.split(".")[2:]) / "__init__.py").exists() else node.module)
            elif isinstance(node, ast.Import):
                deps.update(alias.name for alias in node.names if alias.name.startswith("backend.app"))
        graph[name] = deps
    graph = {name: {dep for dep in deps if dep in graph and dep != name} for name, deps in graph.items()}

    cycles, state = [], {}

    def visit(node, stack):
        state[node] = "active"
        for dep in sorted(graph[node]):
            if state.get(dep) == "active":
                cycles.append(stack[stack.index(dep):] + [dep])
            elif dep not in state:
                visit(dep, stack + [dep])
        state[node] = "done"

    for node in sorted(graph):
        if node not in state:
            visit(node, [node])
    assert cycles == [], "\n".join(" -> ".join(c) for c in cycles)


def test_role_routers_keep_data_access_out_of_new_modules():
    """New role routers must not open database connections directly; that belongs to repositories/services.

    ``known_debt`` lists handlers that still did so when they were moved out of the former monolithic
    ``api/sales_copilot.py``; the list may only shrink.
    """
    known_debt = {
        "modules/admin/router.py",
        "modules/admin/showroom_router.py",
        "modules/admin/account_router.py",
        "modules/advisor/router.py",
        "modules/customer/router.py",
        "modules/customer/services.py",
        "modules/admin/services.py",
    }
    offenders = set()
    for path in _files(MODULES):
        text = path.read_text(encoding="utf-8")
        if ".engine." in text or "engine.begin()" in text or "engine.connect()" in text:
            offenders.add(path.relative_to(APP).as_posix())
    assert offenders <= known_debt, f"new direct data access in routers: {sorted(offenders - known_debt)}"
