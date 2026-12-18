"""설명 릴스·카드뉴스 생성기(devlog/explainer). 블렌더가 없는 곳에서는 블렌더 렌더 테스트만 건너뛴다."""

import json
import re
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from devlog.explainer import blender, cards, compose, judge, timeline
from devlog.explainer.topic import SITE, TOPICS, caption_text, dm_text, keyword_problems, load, problems


def reel_topic(**kw) -> dict:
    topic = {"id": "t", "kind": "reel", "hook": "이 3가지, 직접 하지 마세요",
             "lines": [{"text": "이 3가지, 직접 하지 마세요"}, {"text": "하나, 긴 영상은 숏폼이 돼요"},
                       {"text": "프로필 링크에서 CutPick 써 보세요"}],
             "scenes": [{"kind": "title", "lines": [0], "image": "x.png"},
                        {"kind": "diagram", "lines": [1, 2], "camera": [{"at": "start", "loc": [0, -20, 1], "look": [0, 0, 0]}],
                         "nodes": [{"id": "a", "pos": [0, 0, 0], "at": [1, 0.2], "label": "숏폼"}]}],
             "progress": [{"label": "숏폼", "at": 1}],
             "caption": "긴 영상을 숏폼으로 잘라 줘요.", "hashtags": ["#CutPick"]}
    topic.update(kw)
    for line in topic["lines"]:
        line.setdefault("say", line["text"].replace("CutPick", "컷픽"))
    return topic


def test_topic_files_pass_rules():
    files = sorted(TOPICS.glob("*.yaml"))
    assert {f.stem.split("-")[0] for f in files} == {"reel", "cards"}
    for f in files:
        assert problems(load(f)) == [], f.name


def test_reel_topics_have_number_hook_progress_and_profile_cta():
    """레퍼런스 기준(docs/design/reels-reference.md): 숫자가 든 훅, 진행 표시, 프로필 링크 CTA."""
    for f in sorted(TOPICS.glob("reel-*.yaml")):
        t = load(f)
        assert re.search(r"[0-9]|한 |두 |세 |네 |다섯", t["hook"]), f.name  # 읽는 대로 쓴 수사도 숫자다
        assert t.get("progress"), f.name
        assert "프로필 링크" in t["lines"][-1]["text"], f.name


def test_topics_have_comment_keyword_and_dm():
    """끝 행동 유도는 댓글 키워드 → DM 자료와 프로필 링크를 함께(사용자 결정 2026-12-18)."""
    words = {}
    for f in sorted(TOPICS.glob("*.yaml")):
        t = load(f)
        words[f.stem] = t["keyword"]
        assert SITE in t["dm"] and dm_text(t).startswith(f"댓글 키워드: {t['keyword']}\n"), f.name
        if t["kind"] == "reel":
            assert "댓글" in t["lines"][-2]["text"] and "프로필 링크" in t["lines"][-1]["text"], f.name
    reels = [w for k, w in words.items() if k.startswith("reel-")]
    assert len(set(reels)) == len(reels)  # 릴스마다 다른 키워드


def test_keyword_problems_catch_missing_parts():
    t = {"keyword": "구조", "dm": "짧아요", "caption": "프로필 링크로 오세요."}
    found = " ".join(keyword_problems(t))
    assert SITE in found and "길이" in found and "캡션" in found
    assert keyword_problems({"keyword": "두 단어"}) == ["댓글 키워드(keyword)는 한 단어여야 한다"]


def test_problems_catch_rule_breaks():
    bad = reel_topic(lines=[{"text": "다른 문장이에요", "say": "다른 문장이에요"}, {"text": "하나, 숏폼이 돼요", "say": "x"},
                            {"text": "끝 화면 문구", "say": "x"}], hashtags=["#숏폼"])
    found = " ".join(problems(bad))
    assert "훅과 같아야" in found and "CutPick" in found and "서술어" in found


def test_load_fills_say_with_brand_reading(tmp_path):
    path = tmp_path / "t.yaml"
    path.write_text("kind: reel\nhook: 훅이에요\nlines:\n  - text: CutPick 써 보세요\nscenes: []\n", encoding="utf-8")
    assert load(path)["lines"][0]["say"] == "컷픽 써 보세요"


def test_timeline_plan_and_limit():
    tl = timeline.plan(reel_topic(), lambda s: 1.5)
    lines = tl["lines"]
    assert lines[0]["start"] == timeline.LEAD
    assert lines[1]["start"] == pytest.approx(timeline.LEAD + 1.5 + timeline.GAP)
    assert lines[1]["shown_to"] == lines[2]["start"]
    assert tl["scenes"][0]["from"] == 0 and tl["scenes"][1]["from"] == lines[1]["start"]
    assert tl["scenes"][-1]["to"] == tl["total"] == pytest.approx(lines[-1]["end"] + timeline.TAIL, abs=0.01)
    with pytest.raises(timeline.TooLong):
        timeline.plan(reel_topic(), lambda s: 7.0)


def test_voice_track_places_lines(tmp_path):
    tl = timeline.plan(reel_topic(), lambda s: 0.5)

    def synth(text, dest):
        with wave.open(str(dest), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes((np.ones(8000) * 1000).astype("<i2").tobytes())
        return dest

    out = timeline.voice_track(tl, synth, tmp_path)
    with wave.open(str(out)) as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        assert w.getnframes() == round(tl["total"] * 16000)
    start = int(tl["lines"][1]["start"] * 16000)
    assert pcm[start + 10] == 1000 and pcm[start - 100] == 0


def test_spec_for_uses_scene_relative_seconds():
    topic = reel_topic()
    tl = timeline.plan(topic, lambda s: 1.0)
    spec = blender.spec_for(topic["scenes"][1], tl["scenes"][1], tl["lines"])
    assert spec["nodes"][0]["t"] == pytest.approx(0.2)
    assert "label" not in spec["nodes"][0]
    assert spec["frames"] == int(np.ceil((tl["scenes"][1]["to"] - tl["scenes"][1]["from"]) * blender.FPS)) + 1


def fake_diagram(folder: Path, frames: int) -> Path:
    folder.mkdir()
    Image.new("RGBA", (compose.W, compose.H), (255, 255, 255, 0)).save(folder / "00000.png")
    (folder / "anchors.json").write_text(json.dumps({"fps": 30, "frames": frames,
                                                     "nodes": {"a": [[540, 900, 1.0]] * frames}}))
    return folder


def test_reel_frames_and_encode(tmp_path):
    shot = tmp_path / "shot.png"
    Image.new("RGB", (780, 1688), (250, 250, 250)).save(shot)
    topic = reel_topic()
    topic["scenes"][0]["image"] = str(shot)
    tl = timeline.plan(topic, lambda s: 0.4)
    reel = compose.Reel(topic, tl, {1: fake_diagram(tmp_path / "d", 200)}, tmp_path)
    first = reel.frame(0.0)
    assert first.size == (compose.W, compose.H)
    assert first.getpixel((540, compose.TITLE_Y)) != compose.BG  # 첫 프레임에 큰 훅 제목
    t = compose.TITLE_HOLD + compose.MOVE + 0.1
    edge = (round(540 - compose.pill(topic["hook"]).width / 2 + 16), compose.PILL_Y)
    assert reel.frame(t).getpixel(edge)[0] > 245  # 훅 띠(흰 바탕)
    assert reel.frame(t, overlays=False).getpixel(edge) == compose.BG
    voice = tmp_path / "v.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=300:duration={tl['total']}",
                    "-ar", "48000", str(voice)], check=True)
    out = compose.encode(reel, compose.loudnorm(voice, tmp_path / "n.wav"), tmp_path / "r.mp4")
    p = judge.probe(out)
    assert (p["width"], p["height"], p["fps"]) == (1080, 1920, 30)
    assert abs(p["seconds"] - tl["total"]) < 0.1


def test_ocr_timeline_skips_first_line_under_big_hook():
    tl = timeline.plan(reel_topic(), lambda s: 1.0)
    items = judge.ocr_timeline({"hook": "훅", "big_hook": True, "timeline": tl})
    assert items[0] == {"from": 0.0, "to": tl["total"], "text": "훅"}
    assert [i["text"] for i in items[1:]] == [line["text"] for line in tl["lines"][1:]]


def test_card_layout_size_and_progress(tmp_path):
    slide = {"title": "긴 영상이 숏폼이 돼요", "sub": "부제예요", "body": "본문이에요."}
    im = cards.layout(slide, 2, 8, Image.new("RGB", (400, 300), (255, 255, 255)))
    assert im.size == (1080, 1440)
    y = cards.CH - 70
    filled = [im.getpixel((x, y)) == cards.ACCENT for x in range(cards.CW - 80 - 8 * 46 - 7 * 8, cards.CW - 80)]
    assert any(filled) and not all(filled)  # 진행 막대: 3/8칸만 채운다


def test_caption_text_has_tags():
    assert caption_text(reel_topic()).endswith("#CutPick\n")


@pytest.mark.skipif(blender.find_blender() is None, reason="블렌더가 없다(CI)")
def test_blender_render_small(tmp_path):
    spec = {"fps": 30, "frames": 2, "size": [108, 192], "samples": 2,
            "camera": [{"t": 0, "loc": [0, -20, 0], "look": [0, 0, 0], "lens": 50}],
            "nodes": [{"id": "a", "shape": "ball", "pos": [0, 0, 0], "size": 1.0, "color": "#F4F1EA", "t": 0}],
            "links": [], "packets": []}
    out = blender.render(spec, tmp_path)
    assert (out / "00001.png").is_file()
    anchors = json.loads((out / "anchors.json").read_text())
    x, y, _ = anchors["nodes"]["a"][1]
    assert abs(x - 54) < 2 and abs(y - 96) < 2


def test_card_planner_reuses_made_reel_timeline(tmp_path, monkeypatch):
    """카드는 만든 릴스의 시간표를 그대로 쓴다(음성 길이가 실행마다 달라 새로 재면 도식을 다시 그린다)."""
    made, preview = tmp_path / "r1", tmp_path / "r2"
    made.mkdir(), preview.mkdir()
    (made / "meta.json").write_text(json.dumps({"topic": "reel-x", "timeline": {"total": 9.0}}), encoding="utf-8")
    (made / "reel.mp4").write_bytes(b"")
    (preview / "meta.json").write_text(json.dumps({"topic": "reel-y", "timeline": {"total": 1.0}}), encoding="utf-8")
    plan_for = cards.planner(tmp_path)
    assert plan_for({"id": "reel-x"}) == {"total": 9.0}
    import devlog.explainer.make as make_mod

    class FakeVoice:
        seconds = staticmethod(lambda say: 1.0)

    monkeypatch.setattr(make_mod, "load_voice", lambda: (FakeVoice(), {}))
    fresh = plan_for(reel_topic(id="reel-y"))  # 미리보기 폴더(reel.mp4 없음)는 쓰지 않고 음성으로 잰다
    assert fresh["total"] != 1.0 and len(fresh["lines"]) == 3


def test_seeded_voice_repeats_same_take():
    """Supertonic처럼 np.random 잡음을 쓰는 합성기도 같은 문장·같은 voice_seed면 같은 길이, 시드가 다르면 다른 테이크."""
    from devlog.explainer.make import SeededVoice

    class NoisyVoice:
        def __init__(self):
            self._cache = {}

        def seconds(self, text):
            return 1.0 + float(np.random.rand())

    raw = NoisyVoice()
    first = SeededVoice(raw, 0).seconds("프로필 링크에서 CutPick 써 보세요")
    np.random.rand(5)  # 사이에 다른 무작위 호출이 있어도
    assert SeededVoice(raw, 0).seconds("프로필 링크에서 CutPick 써 보세요") == first
    assert SeededVoice(raw, 1).seconds("프로필 링크에서 CutPick 써 보세요") != first
