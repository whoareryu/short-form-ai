"""끝-끝 대조(설계 commerce-3a-posting 3장·4.3·7장): devlog.variantqueue로 넣고 devlog.post로 올린 결과를
post_check가 검사 기록과 맞다고 보는지(posts_ungated 0). devlog 테스트는 harness를 import하지 못해 여기 둔다."""

import hashlib
import json
from contextlib import nullcontext
from datetime import date, datetime

from devlog import codexgate, post, variantqueue
from devlog.sources import KST
from harness.checks import post_check

CAPTION = "※ AI 생성 영상 · 가상 상품 예시예요.\r\n\n#가상상품 #AI생성 #CutPick #개발일지\n".encode()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checker(folder):
    return {"pass": True, "failed": [], "metrics": {}, "skipped": [],
            "video_sha256": sha((folder / "video.mp4").read_bytes()),
            "caption_sha256": sha((folder / "caption.txt").read_bytes())}


def sender(folder, video):
    (folder / "published.json").write_text(json.dumps({"media_id": f"m-{folder.name}"}))
    return f"m-{folder.name}"


def test_enqueue_then_post_is_gated(tmp_path):
    base, batch = tmp_path / "out", tmp_path / "variants" / "20261217-0100"
    for row in ("r1", "r2"):
        d = batch / row
        d.mkdir(parents=True)
        (d / "video.mp4").write_bytes(row.encode())
        (d / "caption.txt").write_bytes(CAPTION)
        (d / "meta.json").write_text(json.dumps({"plan_id": "c-a", "tags": {"hook": "question"}}))
    assert variantqueue.run(base, batch, checker, lock=nullcontext, notify=lambda t, b: None,
                            now=lambda: datetime(2026, 12, 17, 7, 10, tzinfo=KST)) == 0
    for day in ("2026-12-17", "2026-12-18"):
        assert post.run(date.fromisoformat(day), base, sender, kind="beforeafter", notify=lambda t, b: None,
                        review=lambda *a: codexgate.Verdict(True, [])) == 0  # 실제 codex는 부르지 않는다
    records = json.loads((base / "posts.json").read_text(encoding="utf-8"))
    assert [r["source"] for r in records] == ["var-r1", "var-r2"]
    assert all(r["plan_id"] == "c-a" for r in records)
    result = post_check.check(base, since="2026-12-17", today="2026-12-18")
    assert result["metrics"]["posts_ungated"]["value"] == 0
    assert result["metrics"]["posts_ungated"]["n"] == 2
    assert result["metrics"]["daily_extra"]["value"] == 1
