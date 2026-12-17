import json
from datetime import date
from pathlib import Path

from PIL import Image

from devlog import hashtags
from devlog import make as make_mod
from devlog.make import caption
from devlog.script import MIN_SCENES, Scene, Script
from devlog.sources import Materials, Picture

TAGS = "#CutPick #개발일지 #숏폼 #릴스 #영상편집"  # 묶음 B


def _materials() -> Materials:
    pics = [Picture("i1", Path("/x/a.jpg"), "worker/out/screens/hook.jpg", (864, 467)),
            Picture("i2", Path("/x/b.jpg"), "만든 숏츠 프레임", (1080, 1920), credit="작가 A, 캠핑 · youtu.be/aaa · CC BY"),
            Picture("i3", Path("/x/c.jpg"), "만든 숏츠 프레임", (1080, 1920), credit="작가 B, 도시 · youtu.be/bbb · CC BY")]
    return Materials(date(2026, 12, 10), 10, [], pics)


def _script(images: list[str | None]) -> Script:
    images = images + [None] * (MIN_SCENES - len(images))
    scenes = [Scene(image=i, card=None if i else "카드", subtitle="자막이에요", seconds=4) for i in images]
    return Script(hook="훅이에요", scenes=scenes, caption="본문이에요.")


def test_caption_uses_chosen_set():
    text = caption(_script(["i1", None, None]), _materials(), TAGS)
    assert TAGS in text
    assert "#영상편집자동화" not in text


def test_caption_credits_only_used_sources():
    text = caption(_script(["i2", "i1", None]), _materials(), TAGS)
    assert "작가 A, 캠핑 · youtu.be/aaa · CC BY" in text
    assert "작가 B" not in text
    assert "CutPick으로 편집" in text


def test_caption_without_sources_has_no_source_line():
    text = caption(_script(["i1", None, None]), _materials(), TAGS)
    assert "원본 영상" not in text


def _stub_heavy(monkeypatch, tmp_path):
    jpg = tmp_path / "still.jpg"
    Image.new("RGB", (8, 8)).save(jpg)
    m = _materials()
    m.commits = ["c"]
    monkeypatch.setattr(make_mod, "gather", lambda root, day, work, run: m)
    monkeypatch.setattr(make_mod, "write_script", lambda m, run, voiced, notes: _script([None, None, None]))
    monkeypatch.setattr(make_mod, "picture_for", lambda *a: Image.new("RGB", (8, 8)))
    monkeypatch.setattr(make_mod.frames, "scene_still", lambda *a, **k: jpg)
    monkeypatch.setattr(make_mod.frames, "end_still", lambda *a: jpg)
    monkeypatch.setattr(make_mod.video, "build_command", lambda *a: ["ffmpeg"])


def _tag_lines(out):
    return [l for l in (out / "caption.txt").read_text(encoding="utf-8").splitlines() if l.startswith("#CutPick")]


def test_make_records_set_and_reuses_it_on_rerun(monkeypatch, tmp_path):
    _stub_heavy(monkeypatch, tmp_path)
    base = tmp_path / "out"
    out = base / "2026-12-11"
    make_mod.make(date(2026, 12, 11), out, run=lambda *a, **k: None, voice_loader=lambda: None,
                  finish=lambda *a, **k: None)
    first = _tag_lines(out)
    chosen = json.loads((out / "hashtags.json").read_text(encoding="utf-8"))
    assert first == [hashtags.tag_line(chosen["set"])] and chosen["tags"] == first[0]
    # 다른 날 게시 기록이 쌓여 같은 날 다시 골랐다면 달라질 상황에서도 그대로
    other = base / "2026-12-09"
    other.mkdir()
    (other / "hashtags.json").write_text(json.dumps({"set": chosen["set"], "tags": ""}))
    (other / "published.json").write_text(json.dumps({"media_id": "M0"}))
    make_mod.make(date(2026, 12, 11), out, run=lambda *a, **k: None, voice_loader=lambda: None,
                  finish=lambda *a, **k: None)
    assert _tag_lines(out) == first
    assert json.loads((out / "hashtags.json").read_text(encoding="utf-8")) == chosen
    assert not (out / "hashtag-sets.json").exists()  # 상태 파일은 out이 아니라 out.parent 기준


def test_picture_for_draws_explain_card():
    from devlog.make import picture_for
    from devlog.script import Explain
    ex = Explain.model_validate({"kind": "steps", "title": "흐름", "items": ["올리기", "받기"]})
    from devlog.frames import FG_H, FG_W
    img = picture_for("card:explain", None, 2, None, ex)
    assert img.size == (FG_W, FG_H)


class FakeVoice:
    """글자 수 / 10초짜리 음성."""

    def seconds(self, text):
        return len(text) / 10

    def synth(self, text, dest):
        dest.write_bytes(b"wav")
        return dest


def test_caption_has_no_music_line():
    assert "🎵" not in caption(_script(["i1"]), _materials(), TAGS) and "음악" not in caption(_script(["i1"]), _materials(), TAGS)


def test_fit_durations_reads_hook_first_and_only_extends():
    script = _script([None, None, None])
    script.hook = "가" * 20  # 2초
    script.scenes[1].subtitle = "나" * 50  # 5초: 장면 4초보다 길다
    durations, plan = make_mod.fit_durations(script, FakeVoice().seconds)
    assert plan[0] == ("가" * 20, make_mod.VOICE_LEAD)
    # 첫 장면 자막은 훅 음성과 간격 뒤에 읽는다
    assert plan[1][1] == round(make_mod.VOICE_LEAD + 2.0 + make_mod.VOICE_GAP, 3)
    assert durations[1] >= 0.4 + make_mod.VOICE_LEAD + 5.0 + make_mod.VOICE_PAD + 0.4 - 1e-9
    assert durations[2] == 4  # 짧은 자막 장면은 대본 길이 그대로
    starts = make_mod.video.starts(durations + [2.4], 0.4)
    for (text, at), begin in zip(plan[2:], starts[1:]):
        assert at == round(begin + 0.4 + make_mod.VOICE_LEAD, 3)  # 전환이 끝난 뒤 읽는다


def test_fit_durations_without_voice_keeps_script_lengths():
    assert make_mod.fit_durations(_script([None] * 4), None) == ([4, 4, 4, 4], [])


def test_make_with_voice_records_lines_and_sfx(monkeypatch, tmp_path):
    _stub_heavy(monkeypatch, tmp_path)
    locks = []

    class Lock:
        def __enter__(self):
            locks.append("in")

        def __exit__(self, *a):
            locks.append("out")

    finished = []
    out = tmp_path / "out" / "2026-12-11"
    make_mod.make(date(2026, 12, 11), out, run=lambda *a, **k: None, voice_loader=FakeVoice, lock=Lock,
                  finish=lambda *a, **k: finished.append(a))
    record = json.loads((out / "script.json").read_text(encoding="utf-8"))
    assert locks == ["in", "out"]  # 음성·렌더는 GPU 잠금 안에서
    assert record["voice"]["style"] == make_mod.REEL_STYLE and record["voice"]["lines"][0]["text"] == "훅이에요"
    assert [c["name"] for c in record["sfx"]][0] == "pop" and record["sfx"][-1]["name"] == "ding"
    assert "music" not in record
    (raw, mp4, cues, total, has_voice), = finished
    assert mp4 == out / "devlog.mp4" and has_voice
