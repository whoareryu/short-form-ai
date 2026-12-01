"""의존 방향 검사. 규칙은 backend/CLAUDE.md와 backend/apps/CLAUDE.md를 따른다."""

import ast
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
TOP_PACKAGES = {"apps", "core", "tests", "alembic", "scripts"}
DB_LIBRARIES = ("sqlalchemy", "alembic", "psycopg")
WEB_LIBRARIES = ("fastapi", "starlette")
DB_MANAGER = "core.matrix.grid_oracle_database_manager"
SETTINGS_FILE = ("core", "matrix", "grid_keymaker_secret_manager.py")
REQUIRED = (
    "app/ports/input",
    "app/ports/output",
    "adapter/inbound/mappers",
    "adapter/outbound/orm_mappers",
)


def imported_modules(tree: ast.AST, package: tuple[str, ...]) -> list[str]:
    modules = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else ()
            prefix = ".".join((*base, node.module) if node.module else base)
            modules += [f"{prefix}.{alias.name}" for alias in node.names]
    return modules


def inside(module: str, *packages: str) -> bool:
    return any(module == p or module.startswith(p + ".") for p in packages)


def stdlib(module: str) -> bool:
    return module.split(".")[0] in sys.stdlib_module_names


def import_allowed(parts: tuple[str, ...], module: str) -> bool:
    if inside(module, "main", "backend", "tests"):
        return False
    if inside(module, "pydantic_settings", "dotenv") and parts != SETTINGS_FILE:
        return False
    if parts[0] == "core":
        return not inside(module, "apps")
    if inside(module, f"{DB_MANAGER}.get_session"):
        return False  # commit 시점이 정해진 SessionDep만 쓴다
    if len(parts) < 4:
        return False  # 계층 밖 __init__.py는 import하지 않는다

    bc, layer = f"apps.{parts[1]}", parts[2]
    domain, app = f"{bc}.domain", f"{bc}.app"
    inbound, outbound = f"{bc}.adapter.inbound", f"{bc}.adapter.outbound"
    dependencies = f"{bc}.dependencies"

    if inside(module, f"{DB_MANAGER}.Base") and parts[2:5] != ("adapter", "outbound", "orms"):
        return False
    if layer == "domain":
        return stdlib(module) or inside(module, domain)
    if layer == "app":
        if parts[3] == "ports" and inside(module, f"{app}.use_cases"):
            return False
        return stdlib(module) or inside(module, domain, app, "pydantic")
    if layer == "dependencies":
        return not inside(module, "apps") or inside(module, domain, app, outbound, dependencies)
    if parts[3] == "inbound":
        if inside(module, "apps"):
            return inside(
                module, inbound, dependencies, f"{app}.ports.input", f"{app}.dtos", f"{domain}.errors"
            )
        return not inside(module, "core", *DB_LIBRARIES)
    if parts[3] == "outbound":
        if inside(module, "apps"):
            return inside(module, outbound, domain, f"{app}.ports.output", f"{app}.dtos")
        return not inside(module, *WEB_LIBRARIES)
    return False


def place_allowed(parts: tuple[str, ...]) -> bool:
    if parts[0] == "core" or parts[-1] == "__init__.py" and len(parts) <= 3:
        return True
    if len(parts) < 4 or parts[2] not in {"domain", "app", "adapter", "dependencies"}:
        return False
    if parts[2] == "adapter":
        return parts[3] in {"inbound", "outbound", "__init__.py"}
    return True


def reads_environment(tree: ast.AST) -> bool:
    names = {"environ", "getenv"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in names:
            if isinstance(node.value, ast.Name) and node.value.id == "os":
                return True
        if isinstance(node, ast.ImportFrom) and node.module == "os":
            if names & {alias.name for alias in node.names}:
                return True
    return False


def find_violations(root: Path) -> list[str]:
    found = []
    for top in ("core", "apps"):
        for path in sorted((root / top).rglob("*.py")):
            parts = path.relative_to(root).parts
            name = "/".join(parts)
            tree = ast.parse(path.read_text(encoding="utf-8"))
            folders = [folder for folder in path.parents if root in folder.parents]
            if any(not (folder / "__init__.py").exists() for folder in folders):
                found.append(f"{name} → __init__.py가 없는 폴더")
            if not place_allowed(parts):
                found.append(f"{name} → 정해진 계층 밖의 파일")
                continue
            if reads_environment(tree) and parts != SETTINGS_FILE:
                found.append(f"{name} → 환경 변수 직접 읽기")
            found += [
                f"{name} → {module}"
                for module in imported_modules(tree, parts[:-1])
                if not import_allowed(parts, module)
            ]
    return found


def missing_folders(root: Path) -> list[str]:
    return [
        f"{bc.name}/{folder}"
        for bc in sorted((root / "apps").iterdir())
        if bc.is_dir() and bc.name != "__pycache__"
        for folder in REQUIRED
        if not (bc / folder / "__init__.py").exists()
    ]


def test_layers_follow_dependency_rules():
    assert (BACKEND / "apps" / "_template").is_dir()
    assert find_violations(BACKEND) == []


def test_entry_points_do_not_read_environment():
    paths = [BACKEND / "main.py", BACKEND / "alembic" / "env.py", *BACKEND.glob("scripts/**/*.py")]
    trees = {p.name: ast.parse(p.read_text(encoding="utf-8")) for p in paths}
    assert [name for name, tree in trees.items() if reads_environment(tree)] == []


def test_every_bc_has_required_ports_and_mappers():
    assert missing_folders(BACKEND) == []


def test_no_unknown_top_level_code():
    folders = {p for p in BACKEND.iterdir() if p.is_dir() and not p.name.startswith(".")}
    code = {p.name for p in folders if p.name != "venv" and any(p.rglob("*.py"))}
    assert code <= TOP_PACKAGES
    assert {p.name for p in BACKEND.glob("*.py")} == {"main.py"}


BAD = {
    "core/a.py": "import apps.one.domain",
    "core/b.py": "import main",
    "core/c.py": "import os\nos.environ['X']",
    "core/d.py": "from dotenv import load_dotenv",
    "apps/shared.py": "",
    "apps/one/__init__.py": "import httpx",
    "apps/one/service.py": "",
    "apps/one/services/__init__.py": "",
    "apps/one/services/a.py": "",
    "apps/one/adapter/a.py": "",
    "apps/one/domain/a.py": "from ..app import dtos",
    "apps/one/domain/b.py": "from core.matrix import x",
    "apps/one/domain/c.py": "import pydantic",
    "apps/one/domain/d.py": "import psycopg",
    "apps/one/domain/e.py": "from os import getenv",
    "apps/one/domain/f.py": "from backend.apps.one.domain import x",
    "apps/one/app/use_cases/a.py": "import sqlalchemy.orm",
    "apps/one/app/use_cases/b.py": "from apps.one import adapter",
    "apps/one/app/use_cases/c.py": "import httpx",
    "apps/one/app/use_cases/d.py": "import fastapi",
    "apps/one/app/use_cases/e.py": "from apps.one.dependencies import x",
    "apps/one/app/use_cases/f.py": "from core.matrix import x",
    "apps/one/app/ports/a.py": "from apps.one.app.use_cases import x",
    "apps/one/adapter/outbound/a.py": "from apps.one.dependencies import x",
    "apps/one/adapter/outbound/b.py": "from apps.one.adapter.inbound import x",
    "apps/one/adapter/outbound/c.py": "from fastapi import HTTPException",
    "apps/one/adapter/outbound/d.py": "from apps.one.app.use_cases import x",
    "apps/one/adapter/outbound/repositories/a.py": f"from {DB_MANAGER} import Base",
    "apps/one/adapter/inbound/a.py": "from apps.one.adapter.outbound import x",
    "apps/one/adapter/inbound/b.py": "from core.matrix import x",
    "apps/one/adapter/inbound/c.py": "from sqlalchemy import text",
    "apps/one/adapter/inbound/d.py": "from apps.one.app.use_cases import x",
    "apps/one/adapter/inbound/e.py": "from apps.one.domain.entities import x",
    "apps/one/adapter/inbound/f.py": "from apps.one.app.ports.output import x",
    "apps/one/adapter/inbound/g.py": "from starlette import x\nfrom apps.two.app.dtos import y",
    "apps/one/dependencies/a.py": "from apps.two.app import x",
    "apps/one/dependencies/c.py": f"from {DB_MANAGER} import get_session",
    "apps/one/dependencies/b.py": "from apps.one.adapter.inbound import x",
}
GOOD = {
    "core/ok.py": "import sqlalchemy\nimport os\nos.path",
    "core/matrix/grid_keymaker_secret_manager.py": "import os\nimport pydantic_settings\nos.environ",
    "apps/one/domain/ok.py": "from dataclasses import dataclass\nfrom apps.one.domain.errors import x",
    "apps/one/app/use_cases/ok.py": "import pydantic\nfrom ...domain.entities import x\nfrom ..ports.output import y",
    "apps/one/adapter/outbound/ok.py": "import httpx\nimport sqlalchemy\nfrom apps.one.domain import x\nfrom core.matrix import y",
    "apps/one/adapter/outbound/orms/ok.py": f"from {DB_MANAGER} import Base",
    "apps/one/adapter/inbound/ok.py": "import fastapi\nfrom apps.one.dependencies import x\nfrom apps.one.app.ports.input import y\nfrom apps.one.domain.errors import z",
    "apps/one/dependencies/ok.py": f"import fastapi\nfrom apps.one.adapter.outbound import x\nfrom apps.one.app.use_cases import y\nfrom apps.one.domain import z\nfrom {DB_MANAGER} import SessionDep",
}


def test_checker_detects_violations(tmp_path):
    for name, code in {**BAD, **GOOD}.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        for folder in path.parent.relative_to(tmp_path).parents:
            (tmp_path / folder / "__init__.py").touch()
        (path.parent / "__init__.py").touch()
        path.write_text(code, encoding="utf-8")
    assert {v.split(" → ")[0] for v in find_violations(tmp_path)} == set(BAD)


def test_checker_detects_missing_folders(tmp_path):
    (tmp_path / "apps/one/domain").mkdir(parents=True)
    (tmp_path / "apps/one/domain/a.py").write_text("")
    assert set(missing_folders(tmp_path)) == {
        "one/app/ports/input",
        "one/app/ports/output",
        "one/adapter/inbound/mappers",
        "one/adapter/outbound/orm_mappers",
    }
    # 말단에 있어도 중간 폴더에 없으면 잡아야 한다
    (tmp_path / "apps/one/domain/__init__.py").touch()
    assert "apps/one/domain/a.py → __init__.py가 없는 폴더" in find_violations(tmp_path)
