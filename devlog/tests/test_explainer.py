"""설명 릴스·카드뉴스 생성기(devlog/explainer). 블렌더가 없는 곳에서는 블렌더 렌더 테스트만 건너뛴다."""

import json
import re
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from devlog.explainer import blender, cards, compose, judge, timeline
from devlog.explainer.topic import (SITE, TOPICS, caption_text, dm_text, keyword_problems, load, problems,
                                    promise_problems)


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


def test_topics_have_keyword_and_dm_for_auto_reply():
    """keyword·dm은 DM 자동 응답 문안으로 dm.txt에만 남는다. 끝 행동 유도는 프로필 링크(2026-12-21)."""
    words = {}
    for f in sorted(TOPICS.glob("*.yaml")):
        t = load(f)
        words[f.stem] = t["keyword"]
        assert SITE in t["dm"] and dm_text(t).startswith(f"댓글 키워드: {t['keyword']}\n"), f.name
        assert "프로필 링크" in t["caption"], f.name
        if t["kind"] == "reel":
            assert "프로필 링크" in t["lines"][-1]["text"], f.name
        else:
            last = t["slides"][-1]
            assert "프로필 링크" in last["title"] + last["sub"] + last["body"], f.name
    reels = [w for k, w in words.items() if k.startswith("reel-")]
    assert len(set(reels)) == len(reels)  # 릴스마다 다른 키워드


def test_keyword_problems_catch_missing_parts():
    t = {"keyword": "구조", "dm": "짧아요", "caption": "링크로 오세요."}
    found = " ".join(keyword_problems(t))
    assert SITE in found and "길이" in found and "캡션에 프로필 링크" in found
    assert keyword_problems({"keyword": "두 단어"}) == ["댓글 키워드(keyword)는 한 단어여야 한다"]


def test_no_comment_dm_promise_in_generated_caption_and_last_slide():
    """자동 DM은 메타 앱 검수 전이라 테스터 계정에만 간다(2026-12-21). 만든 캡션·끝 장·자막에 DM 약속을 넣지 않는다."""
    for f in sorted(TOPICS.glob("*.yaml")) + sorted((TOPICS / "evergreen").glob("*.yaml")):
        t = load(f)
        assert promise_problems(t) == [], f.name
        assert "DM" not in caption_text(t) and "댓글에" not in caption_text(t), f.name
        if t["kind"] == "cards":
            last = t["slides"][-1]
            assert not re.search(r"DM|댓글", " ".join(last.get(k, "") for k in ("badge", "title", "sub", "body"))), f.name
    bad_card = load(TOPICS / "cards-01-what.yaml")
    bad_card["slides"][-1].update(title="댓글에 '기능' 남겨 주세요", sub="정리한 자료를 DM으로 보내 드려요")
    bad_card["caption"] += "댓글에 '기능'이라고 남기면 정리한 자료를 DM으로 보내 드려요.\n"
    found = " ".join(problems(bad_card))
    assert "8장 title" in found and "8장 sub" in found and "캡션에 댓글·DM 약속" in found
    bad_reel = reel_topic(lines=[{"text": "이 3가지, 직접 하지 마세요"}, {"text": "댓글에 '기능' 남기면 자료 드려요"},
                                 {"text": "프로필 링크에서 CutPick 써 보세요"}])
    assert any("1번 문장" in p for p in promise_problems(bad_reel))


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
    assert im.size == (1080, 1350)
    y = cards.CH - 70
    filled = [im.getpixel((x, y)) == cards.ACCENT for x in range(cards.CW - 80 - 8 * 46 - 7 * 8, cards.CW - 80)]
    assert any(filled) and not all(filled)  # 진행 막대: 3/8칸만 채운다


def test_card_layout_refuses_overflow():
    with pytest.raises(ValueError, match="넘친다"):
        cards.layout({"title": "제목", "body": "아주 긴 본문이에요. " * 30}, 0, 8, None)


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


def _page(path: Path) -> Path:
    """어두운 바탕에 글줄 묶음(두 줄 문단: 줄 사이 12화소, 문단 사이 60화소)이 있는 가짜 화면 캡처(폭 520)."""
    im = Image.new("RGB", (520, 900), (24, 26, 30))
    d = ImageDraw.Draw(im)
    y = 40
    while y < 860:
        for _ in range(2):
            for x in range(30, 480, 14):
                d.rectangle((x, y, x + 8, y + 22), fill=(230, 230, 230))
            y += 22 + 12
        y += 60
    im.save(path)
    return path


def test_card_crop_snaps_to_gap_between_paragraphs(tmp_path):
    """요청한 아래 끝이 글줄·문단 안이면 문단 사이 빈 줄로 올린다. 글줄이 끝에 반쯤 걸리지 않는다."""
    path = str(_page(tmp_path / "page.png"))
    quiet = compose.quiet_rows(path, 520)
    top, bottom, edges = compose.crop_box(path, 520, 0, 180)  # 180은 둘째 문단 첫 줄(168~190) 한가운데
    assert edges == {"top": "end", "bottom": "gap"} and 96 <= bottom < 168  # 문단 사이(96~168)
    assert quiet[bottom - 3:bottom + 3].all()
    assert not compose.cut_ok(quiet, 520, 180) and not compose.cut_ok(quiet, 520, 68)  # 글줄, 문단 안 줄 사이(62~74)
    _, _, scrolling = compose.crop_box(path, 520, 50, 300, snap=False)
    assert scrolling == {"top": "fade", "bottom": "fade"}  # 훑는 카드는 끝을 흐린다


def test_fade_edges_hides_cut_row():
    im = Image.new("RGBA", (100, 300), (20, 20, 20, 255))
    ImageDraw.Draw(im).rectangle((10, 280, 90, 299), fill=(255, 255, 255, 255))  # 끝에 걸린 글줄
    compose.fade_edges(im, top=False, bottom=True)
    assert im.getpixel((50, 299))[:3] == (20, 20, 20)  # 끝 줄은 바탕색만


def test_diagram_edges_flags_cut_label():
    still = Image.new("RGB", (200, 400), (150, 150, 150))
    ImageDraw.Draw(still).rectangle((40, 290, 120, 320), fill=(30, 30, 30))  # 이름표 칩
    assert cards.diagram_edges([still], (0, 100, 200, 300))["bottom"] == "cut"  # 칩 가운데를 자름
    ok = cards.diagram_edges([still], (0, 100, 200, 340))
    assert ok == {"top": "clear", "bottom": "clear", "left": "end", "right": "end"}
    moved = Image.new("RGB", (200, 400), (150, 150, 150))
    ImageDraw.Draw(moved).rectangle((40, 330, 120, 345), fill=(30, 30, 30))  # 카메라가 움직인 프레임
    assert cards.diagram_edges([still, moved], (0, 100, 200, 340))["bottom"] == "cut"
    assert cards.diagram_edges([still], (40, 100, 200, 340))["left"] == "cut"  # 그림 끝이 아니어도 칩이 걸치면
    assert cards.diagram_edges([moved], None)["bottom"] == "end"


def test_cards_ocr_scores_each_part(tmp_path):
    slides = [{"title": "영상을 올려요", "sub": "30분 이하", "body": "갤러리에서 골라 올리면 돼요."}]
    good = judge.cards_ocr(tmp_path, slides, read=lambda p: ["영상을 올려요", "30분 이하", "갤러리에서 골라", "올리면 돼요."])
    assert good["passed"] and len(good["parts"]) == 3
    bad = judge.cards_ocr(tmp_path, slides, read=lambda p: ["영상을 올려요", "This page couldn't load"])
    assert not bad["passed"] and any("오류" in i for i in bad["issues"]) and any("일치" in i for i in bad["issues"])


def fake_sprite(w=140, h=200) -> Image.Image:
    return Image.new("RGBA", (w, h), (242, 193, 78, 255))


def test_busy_pixels_counts_only_things_inside_box():
    frame = Image.new("RGB", (300, 300), compose.BG)
    assert compose.busy_pixels(frame, (100, 100, 200, 200), compose.BG) == 0
    ImageDraw.Draw(frame).rectangle((190, 150, 220, 160), fill=(255, 255, 255))  # 상자 오른쪽 끝에 걸친 글
    assert compose.busy_pixels(frame, (100, 100, 200, 200), compose.BG) == 10 * 11
    assert compose.busy_pixels(frame, (0, 0, 100, 100), compose.BG) == 0


def test_mascot_box_covers_bob_and_margin():
    x0, y0, x1, y1 = compose.mascot_box(44, 1436, (140, 200))
    assert (x0, x1) == (44 - compose.MASCOT_MARGIN, 44 + 140 + compose.MASCOT_MARGIN)
    assert y0 == 1436 - compose.BOB - compose.MASCOT_MARGIN and y1 == 1436 + 200 + compose.MASCOT_MARGIN
    tops = [1436 - compose.bob(k / 30) for k in range(150)]
    assert min(tops) == 1436 - compose.BOB and max(tops) == 1436  # 숨쉬듯 위로만 BOB화소


def test_reel_mascot_drawn_and_overlap_judged(tmp_path):
    shot = tmp_path / "shot.png"
    Image.new("RGB", (780, 900), (250, 250, 250)).save(shot)
    topic = reel_topic()
    topic["scenes"][0]["image"] = str(shot)
    tl = timeline.plan(topic, lambda s: 0.4)
    dirs = {1: fake_diagram(tmp_path / "d", 200)}
    reel = compose.Reel(topic, tl, dirs, tmp_path, fake_sprite())  # 화면 카드는 구석 위에서 끝난다
    im = reel.frame(1.0)
    assert im.getpixel((compose.MASCOT_X + 70, compose.MASCOT_TOP + 150)) == (242, 193, 78)  # 왼쪽 아래 구석
    frames = round(tl["total"] * 30)
    for k in range(frames):
        reel.frame(k / 30)
    ok = judge.mascot_check(reel.mascot_log, frames)
    assert ok["passed"], ok
    assert not judge.mascot_check(reel.mascot_log, frames + 10)["passed"]  # 모든 프레임을 보지 않았다
    assert not judge.mascot_check(None)["passed"]  # 마스코트를 얹지 않았다

    topic["scenes"][1]["chips"] = [{"text": "구석까지 온 이름표", "x": 200, "y": compose.MASCOT_TOP + 40}]
    bad = compose.Reel(topic, tl, dirs, tmp_path, fake_sprite())
    for k in range(frames):
        bad.frame(k / 30)
    result = judge.mascot_check(bad.mascot_log, frames)
    assert not result["passed"] and "겹친다" in result["issues"][0]


def test_card_mascot_corner_and_fit(tmp_path):
    sprite = fake_sprite(150, 213)
    slide = {"title": "긴 영상이 숏폼이 돼요", "sub": "부제예요", "body": "본문이에요."}
    log: list = []
    im = cards.layout(slide, 0, 8, Image.new("RGB", (300, 600), (255, 255, 255)), sprite, "full", 0.0, log)
    x, y = cards.mascot_at(sprite.size)
    assert im.getpixel((x + 75, y + 100)) == (242, 193, 78) and log == [0]  # 좁은 그림은 구석에 닿지 않는다
    box = compose.mascot_box(x, y, sprite.size)
    assert box[3] <= cards.TOP and box[2] <= cards.CW  # 상자는 위 시연 영역 안(아래 글·계정 줄과 떨어짐)

    wide = Image.new("RGB", (1080, 560), (255, 255, 255))  # 영역 가득 차는 넓은 그림
    log = []
    cards.layout(slide, 0, 8, wide, sprite, "full", 0.0, log)
    assert log[0] > 0
    fit = cards.choose_fit([wide], box)
    assert fit in ("short", "narrow")
    log = []
    cards.layout(slide, 0, 8, wide, sprite, fit, 0.0, log)
    assert log == [0]


def test_cards_mascot_judge():
    good = {"1": {"fit": "full", "box": [1, 2, 3, 4], "frames": 1, "busy_frames": 0, "busy_max": 0}}
    assert judge.cards_mascot(good, 1)["passed"]
    assert not judge.cards_mascot(good, 2)["passed"]  # 2장 기록이 없다
    bad = {"1": {**good["1"], "frames": 151, "busy_frames": 3, "busy_max": 40}}
    assert not judge.cards_mascot(bad, 1)["passed"]
    unseen = {"1": {**good["1"], "frames": 0}}
    assert not judge.cards_mascot(unseen, 1)["passed"]  # 본 프레임이 없으면 통과로 새지 않는다


def test_card_captions_have_core_tags():
    """카드뉴스는 Claude가 API로 올리므로 게시 검사(publish.check_caption)의 고정 태그가 캡션에 있어야 한다."""
    from devlog.hashtags import CORE

    for f in sorted(TOPICS.glob("cards-*.yaml")):
        assert CORE in caption_text(load(f)), f.name
