import importlib.util

from devlog import ROOT

_spec = importlib.util.spec_from_file_location("demo_reel", ROOT / "devlog/scripts/demo_reel.py")
demo_reel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo_reel)


def test_graph_mixes_short_audio_by_default():
    graph = demo_reel.filter_graph(600.0, 30.0, music_volume=0.35, blur_intro=False, mute_short=False)
    assert "[1:a]" in graph and "amix=inputs=2" in graph and graph.endswith("[a]")


def test_graph_mute_short_uses_only_music():
    graph = demo_reel.filter_graph(600.0, 30.0, music_volume=0.35, blur_intro=False, mute_short=True)
    assert "[1:a]" not in graph and "amix" not in graph and "[5:a]" in graph and graph.endswith("[a]")
