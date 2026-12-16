"""의존 방향: harness(검사·도구)는 studio·devlog를 불러도 되지만, studio·devlog(제품 코드)는 harness를 부르지 않는다.

함수 안에서 늦게 부르는 import도 같이 잡는다(ast로 파일 전체를 본다). 테스트 코드도 포함한다.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ("studio", "devlog")
FORBIDDEN = "harness"


def harness_imports(path: Path) -> list[str]:
    """파일 안에서 harness를 부르는 곳들 "줄: 모듈"."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        else:
            continue
        found += [f"{node.lineno}: {n}" for n in names if n == FORBIDDEN or n.startswith(FORBIDDEN + ".")]
    return found


def product_files(root: Path = ROOT) -> list[Path]:
    """studio·devlog의 파이썬 파일(숨김 폴더 .venv 등은 뺀다)."""
    out = []
    for top in PRODUCT:
        base = root / top
        out += sorted(f for f in base.rglob("*.py") if not any(p.startswith(".") for p in f.relative_to(base).parts))
    return out


def violations(root: Path = ROOT) -> dict[str, list[str]]:
    return {str(f.relative_to(root)): hits for f in product_files(root) if (hits := harness_imports(f))}


def test_studio_and_devlog_do_not_import_harness():
    assert product_files(), "studio·devlog 파이썬 파일을 못 찾았다"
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


def test_ignores_similar_names_relative_imports_and_hidden_folders(tmp_path):
    (tmp_path / "studio" / ".venv" / "lib").mkdir(parents=True)
    (tmp_path / "devlog").mkdir()
    (tmp_path / "studio" / "ok.py").write_text(
        "import harnessed\nfrom harness_like import x\nfrom . import harness\nfrom studio.rights import asset_report\n",
        encoding="utf-8")
    (tmp_path / "studio" / ".venv" / "lib" / "dep.py").write_text("import harness\n", encoding="utf-8")
    assert violations(tmp_path) == {}
