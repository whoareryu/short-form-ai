"""스타 토폴로지 검사 테스트: 옵시디언 그래프 기준 위반 사례에서 실제로 실패하는지 본다."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "harness" / "checks" / "check_star.py"
HUB_LINK = "[허브](../CLAUDE.md)"


def vault(tmp_path: Path, docs: dict[str, str], filters: list[str] | None = None) -> Path:
    """허브 CLAUDE.md와 주어진 문서로 작은 git 저장소를 만든다."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "CLAUDE.md").write_text("# 허브\n\n[문서](docs/a.md)\n", encoding="utf-8")
    for rel, text in docs.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    if filters is not None:
        (tmp_path / ".obsidian").mkdir()
        (tmp_path / ".obsidian" / "app.json").write_text(json.dumps({"userIgnoreFilters": filters}), encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    return tmp_path


def run(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPT), str(root)], capture_output=True, text=True)


def good(extra: str = "") -> str:
    return f"# 문서\n\n{HUB_LINK}\n\n본문 `docs/b.md`{extra}\n"


def test_star_passes(tmp_path):
    res = run(vault(tmp_path, {"docs/a.md": good(" PR #38) 참고")}))
    assert res.returncode == 0, res.stdout
    assert "노드 2개" in res.stdout


@pytest.mark.parametrize("text, reason", [
    (f"# 문서\n\n{HUB_LINK} [다른](b.md)\n", "허브 링크 하나만"),
    ("# 문서\n\n본문\n", "허브 링크 하나만"),
    (f"# 문서\n\n{HUB_LINK}\n\n[[b]]\n", "위키링크"),
    (good(" #54가 먼저"), "태그 사용"),
    (f"---\ntags: x\n---\n{good()}", "frontmatter"),
    (f"# 문서\n\n{HUB_LINK}\n\n[다른][r]\n\n[r]: b.md\n", "허브 링크 하나만"),
])
def test_violations_fail(tmp_path, text, reason):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "b.md").write_text(good(), encoding="utf-8")
    res = run(vault(tmp_path, {"docs/a.md": text}))
    assert res.returncode == 1
    assert reason in res.stdout


def test_symlink_doc_must_be_filtered(tmp_path):
    root = vault(tmp_path, {"docs/a.md": good()})
    (root / "pkg").mkdir()
    (root / "pkg" / "CLAUDE.md").symlink_to("../docs/a.md")
    res = run(root)
    assert res.returncode == 1 and "심볼릭 링크" in res.stdout
    vault(root, {}, filters=["pkg/CLAUDE.md"])
    assert run(root).returncode == 0


def test_real_doc_cannot_hide_behind_filter(tmp_path):
    root = vault(tmp_path, {"docs/a.md": good(), "docs/bad.md": "# 링크 없음\n"}, filters=["docs/bad.md"])
    res = run(root)
    assert res.returncode == 1 and "docs/bad.md: 실제 문서를 옵시디언 제외 필터로 숨김" in res.stdout


def test_real_doc_cannot_hide_in_filtered_folder(tmp_path):
    root = vault(tmp_path, {"docs/a.md": good(), "data/x/bad.md": "# 링크 없음\n"}, filters=["/(^|\\/)x\\//"])
    res = run(root)
    assert res.returncode == 1 and "data/x/bad.md" in res.stdout


def test_hub_must_be_real_file(tmp_path):
    root = vault(tmp_path, {"AGENTS.md": "# 허브\n\n[문서](docs/a.md)\n", "docs/a.md": good()})
    (root / "CLAUDE.md").unlink()
    (root / "CLAUDE.md").symlink_to("AGENTS.md")
    res = run(vault(root, {}, filters=["CLAUDE.md"]))
    assert res.returncode == 1 and "허브가 그래프 노드가 아님" in res.stdout
