"""disclosure_check: 통과 사례와 위반 사례(배지 빠짐, 일부 구간 빠짐, 캡션 첫 줄 빠짐, 메타 빠짐, 노란 화면,
대가 있음인데 "광고" 없음, 가상 상품인데 "가상 상품" 없음). 실제 FFmpeg."""

import json
import subprocess
from pathlib import Path

import pytest

from harness.checks import disclosure_check as dc
from studio.variants import AD_CAPTION_FIRST, BADGE, VIRTUAL_CAPTION, badge_png

SECONDS = 3.0


def make(folder: Path, *, badge_until: float | None = SECONDS, color: str = "0x5a7d9a", caption: str = VIRTUAL_CAPTION,
         ad: bool = False, text: str = BADGE["text"], ai: bool = True) -> Path:
    folder.mkdir(parents=True)
    spec = {**BADGE, "text": text}
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=1080x1920:d={SECONDS}:r=30"]
    if badge_until is None:
        cmd += ["-vf", "format=yuv420p"]
    else:
        cmd += ["-i", str(badge_png(folder / "badge.png", spec)), "-filter_complex",
                f"[0][1]overlay=enable='between(t,0,{badge_until})',format=yuv420p"]
    subprocess.run(cmd + ["-c:v", "libx264", "-preset", "ultrafast", "-b:v", "8M", str(folder / "video.mp4")], check=True)
    meta = {"disclosure": {"ai": ai, "ad": ad, "badges": [{**spec, "start": 0.0, "end": SECONDS}]}}
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (folder / "caption.txt").write_text(caption + "\n\n소개 글\n", encoding="utf-8")
    return folder


def run(tmp_path: Path, folder: Path) -> dict:
    (tmp_path / "w").mkdir(exist_ok=True)
    return dc.check_variant(folder, tmp_path / "w")


def test_pass(tmp_path):
    r = run(tmp_path, make(tmp_path / "ok"))
    assert r["ok"], r["problems"]
    assert r["samples"] >= SECONDS * dc.SAMPLE_FPS


AD = {"ad": True, "text": "광고 · AI 생성 · 가상 상품", "caption": AD_CAPTION_FIRST}  # 실제 광고주 영상(대가 있음)


def test_ad_pass(tmp_path):
    r = run(tmp_path, make(tmp_path / "ad", **AD))
    assert r["ok"], r["problems"]


def test_white_background_pass(tmp_path):
    r = run(tmp_path, make(tmp_path / "white", color="white"))
    assert r["ok"], r["problems"]


@pytest.mark.parametrize("kw, expect", [
    ({"badge_until": None}, "화소"),  # 배지 빠짐
    ({"badge_until": 1.5}, "화소"),  # 뒤쪽 구간 빠짐
    ({"color": "0xF2C14E", "badge_until": None}, "화소"),  # 노란 화면이 글자 화소를 흉내 내도 어두운 바탕이 없다
    ({"caption": "가상 브랜드 소개\n" + VIRTUAL_CAPTION}, "캡션 첫 줄"),  # 표시가 둘째 줄로 밀림
    ({"ai": False}, "메타: disclosure.ai"),
    # 가상 상품(대가 없음)인데 "가상 상품"·"AI 생성"이 빠짐
    ({"text": "AI 생성"}, "배지에 '가상 상품' 없음"),
    ({"text": "가상 상품"}, "배지에 'AI 생성' 없음"),
    ({"caption": "※ AI 생성 영상 예시예요."}, "캡션 첫 줄에 '가상 상품' 없음"),
    ({"caption": "※ AI로 만든 가상 상품 예시예요."}, "캡션 첫 줄에 'AI 생성' 없음"),
    ({"text": "광고 · AI 생성 · 가상 상품"}, "대가 없는 편인데 배지에 '광고'"),
    # 대가 있음(ad 참)인데 "광고" 없음
    ({**AD, "text": "AI 생성 · 가상 상품"}, "배지에 '광고' 없음"),
    ({**AD, "caption": VIRTUAL_CAPTION}, "캡션 첫 줄에 '광고' 없음"),
    ({**AD, "badge_until": 1.5}, "화소"),
])
def test_violations_fail(tmp_path, kw, expect):
    r = run(tmp_path, make(tmp_path / "bad", **kw))
    assert not r["ok"]
    assert any(expect in p for p in r["problems"]), r["problems"]


def test_meta_span_short_fails(tmp_path):
    folder = make(tmp_path / "span")
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    meta["disclosure"]["badges"][0]["end"] = 1.0
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    r = run(tmp_path, folder)
    assert any("구간" in p for p in r["problems"])


def test_batch_ratio_and_cli(tmp_path):
    batch = tmp_path / "batch"
    make(batch / "a")
    make(batch / "b", badge_until=None)
    (batch / "batch.json").write_text("{}", encoding="utf-8")
    out = tmp_path / "r.json"
    assert dc.main([str(batch), "--json", str(out)]) == 1
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["n"] == 2
    assert result["metrics"]["disclosure_present"]["value"] == 0.5
    assert dc.main([str(batch / "a")]) == 0
