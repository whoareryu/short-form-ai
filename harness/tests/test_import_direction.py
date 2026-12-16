"""의존 방향: harness(검사·도구)는 studio·devlog를 불러도 되지만, studio·devlog(제품 코드)는 harness를 부르지 않는다.
studio는 devlog도 부르지 않는다(둘 다 worker 모듈은 불러도 된다). worker는 studio·devlog·harness 어느 것도 부르지 않는다.

함수 안에서 늦게 부르는 import도 같이 잡는다(ast로 파일 전체를 본다). 테스트 코드도 포함한다.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN = {"studio": ("harness", "devlog"), "devlog": ("harness",), "worker": ("studio", "devlog", "harness")}  # 폴더 -> 부르면 안 되는 최상위 패키지
PRODUCT = tuple(FORBIDDEN)


def forbidden_imports(path: Path, forbidden: tuple[str, ...]) -> list[str]:
    """파일 안에서 forbidden 패키지를 부르는 곳들 "줄: 모듈"."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        else:
            continue
        found += [f"{node.lineno}: {n}" for n in names if any(n == f or n.startswith(f + ".") for f in forbidden)]
    return found


def product_files(root: Path = ROOT, top: str | None = None) -> list[Path]:
    """studio·devlog·worker(top을 주면 그 폴더만)의 파이썬 파일(숨김 폴더 .venv 등은 뺀다)."""
    out = []
    for t in (top,) if top else PRODUCT:
        base = root / t
        out += sorted(f for f in base.rglob("*.py") if not any(p.startswith(".") for p in f.relative_to(base).parts))
    return out


def violations(root: Path = ROOT) -> dict[str, list[str]]:
    return {str(f.relative_to(root)): hits for top, bad in FORBIDDEN.items() for f in product_files(root, top)
            if (hits := forbidden_imports(f, bad))}


def test_studio_and_devlog_do_not_import_harness_and_studio_does_not_import_devlog():
    assert all(product_files(top=t) for t in PRODUCT), "studio·devlog·worker 파이썬 파일을 못 찾았다"
    assert violations() == {}


def test_catches_top_level_late_and_dotted_imports(tmp_path):
    (tmp_path / "studio" / "gen").mkdir(parents=True)
    (tmp_path / "devlog" / "tests").mkdir(parents=True)
    (tmp_path / "studio" / "gen" / "bad.py").write_text(
        "import harness.checks.rights_check\n"
        "def f():\n"
        "    from harness.checks.variant_check import load_birefnet\n"
        "    return load_birefnet\n", encoding="utf-8")
    (tmp_path / "devlog" / "tests" / "test_bad.py").write_text("import os, harness\n", encoding="utf-8")
    assert violations(tmp_path) == {
        "studio/gen/bad.py": ["1: harness.checks.rights_check", "3: harness.checks.variant_check"],
        "devlog/tests/test_bad.py": ["1: harness"]}


def test_catches_studio_importing_devlog_but_not_devlog_importing_studio(tmp_path):
    (tmp_path / "studio" / "tests").mkdir(parents=True)
    (tmp_path / "devlog").mkdir()
    (tmp_path / "studio" / "bad.py").write_text(
        "from devlog import music\n"
        "def f():\n"
        "    from devlog.promoreel import _pill\n"
        "    return _pill\n", encoding="utf-8")
    (tmp_path / "studio" / "tests" / "test_bad.py").write_text("import devlog.music\n", encoding="utf-8")
    (tmp_path / "devlog" / "ok.py").write_text("from studio.rights import AI_BADGE\n", encoding="utf-8")
    assert violations(tmp_path) == {"studio/bad.py": ["1: devlog", "3: devlog.promoreel"],
                                    "studio/tests/test_bad.py": ["1: devlog.music"]}


def test_ignores_similar_names_relative_imports_and_hidden_folders(tmp_path):
    (tmp_path / "studio" / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / "devlog").mkdir()
    (tmp_path / "studio" / "ok.py").write_text(
        "import harnessed\nfrom harness_like import x\nfrom . import harness\nfrom studio.rights import asset_report\n"
        "import devlogger\nfrom . import devlog\n",
        encoding="utf-8")
    (tmp_path / "studio" / ".venv" / "lib" / "dep.py").write_text("import harness\nimport devlog\n", encoding="utf-8")
    assert violations(tmp_path) == {}
