import importlib.util

from devlog import ROOT

_spec = importlib.util.spec_from_file_location("demo_reel", ROOT / "devlog/scripts/demo_reel.py")
demo_reel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo_reel)


def test_graph_keeps_short_audio_by_default_without_music():
    graph = demo_reel.filter_graph(600.0, 30.0, blur_intro=False, mute_short=False)
    assert "[1:a]" in graph and "[5:a]" not in graph and "amix" not in graph and graph.endswith("[a]")


def test_graph_mute_short_uses_silence_only():
    graph = demo_reel.filter_graph(600.0, 30.0, blur_intro=False, mute_short=True)
    assert "[1:a]" not in graph and "[5:a]" in graph and graph.endswith("[a]")


def test_cues_whoosh_at_both_cuts_and_ding_at_outro():
    assert demo_reel.cues(30.0) == [("pop", 0.0), ("whoosh", 4.0), ("whoosh", 34.0), ("ding", 34.4)]


def test_long_credit_wraps_inside_screen():
    credit = ("원본: LuciannFilm, Free to use 4k drone footage | Wicklow Mountains, Ireland"
              " · youtu.be/PrltbUtix4g · CC BY")
    lines = demo_reel.wrap(credit, 30, demo_reel.W - 120).split("\n")
    assert len(lines) > 1 and " ".join(lines) == credit
    f = demo_reel.font(30)
    assert all(f.getlength(line) <= demo_reel.W - 120 for line in lines)


def test_short_credit_stays_one_line():
    assert demo_reel.wrap("원본: 짧은 출처 · CC BY", 30, demo_reel.W - 120) == "원본: 짧은 출처 · CC BY"


def test_credit_keeps_given_line_breaks():
    """사용 예처럼 줄바꿈을 넣은 출처는 그 줄을 지키고, 긴 줄만 더 나눈다."""
    credit = "원본 영상: 스피드엑셀, 엑셀 고수되기 - 기본 함수 한번에 마스터하기\nyoutu.be/o-cbrGGb0bk · CC BY"
    lines = demo_reel.wrap(credit, 30, demo_reel.W - 120).split("\n")
    assert lines[-1] == "youtu.be/o-cbrGGb0bk · CC BY" and len(lines) >= 2
    f = demo_reel.font(30)
    assert all(f.getlength(line) <= demo_reel.W - 120 for line in lines)
