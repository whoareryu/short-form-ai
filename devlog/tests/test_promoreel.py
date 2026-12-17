import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from devlog import promoreel, reelqueue
from devlog.hashtags import CORE
from devlog.sources import KST
from llm.claude_cli import LlmOutputError
from render.promo import total_seconds
from render.reelstyle import MARGIN, TAG_TOP

NOW = datetime(2026, 12, 15, 23, 55, tzinfo=KST)


def concept(**over):
    base = {"brand": "달무리", "product": "유자 캐모마일 블렌드",
            "prompt": "달무리의 유자 캐모마일 블렌드를 소개해 주세요. 잠들기 전 따뜻한 한 잔, 차분한 분위기.",
            "shots": ["a glass teapot of yuzu chamomile tea on a linen table",
                      "close-up of dried chamomile flowers and yuzu peel",
                      "a cup of tea beside a window at night"],
            "caption": "하루 끝에 어울리는 따뜻한 차예요."}
    return {**base, **over}


def storyboard(photos=3):
    return {"hook_title": "오늘 밤, 이 차 한 잔 어때요?",
            "scenes": [{"photo": n, "motion": "zoom_in", "caption": "", "caption_at": "bottom", "seconds": 4.0}
                       for n in range(1, photos + 1)],
            "end_card": {"title": "달무리", "cta": "지금 확인해 보세요", "seconds": 2.5}, "music": "calm"}


class FakeRun:
    """claude만 가짜 답을 주고 ffmpeg 같은 나머지 명령은 실제로 돌린다."""

    def __init__(self, *answers):
        self.answers, self.claude = list(answers), []

    def __call__(self, command, **kwargs):
        if command[0] != "claude":
            return subprocess.run(command, **kwargs)
        self.claude.append((command, kwargs))
        text = json.dumps(self.answers.pop(0), ensure_ascii=False)
        out = json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": text})
        return subprocess.CompletedProcess(command, 0, stdout=out, stderr="")


def fake_photos(c, folder: Path, run) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    colors = [(200, 160, 90), (90, 140, 110), (60, 70, 120), (150, 90, 120)]
    paths = []
    for n in range(1, len(c.shots) + 1):
        path = folder / f"shot-{n}.png"
        Image.new("RGB", (768, 1024), colors[n - 1]).save(path)
        paths.append(path)
    return paths


@pytest.fixture(autouse=True)
def login(monkeypatch):
    monkeypatch.delenv("CUTPICK_LLM_AUTH", raising=False)


def test_concept_asks_again_once_and_skips_recent_brand():
    run = FakeRun(concept(brand="달무리"), concept(brand="솔바람"))
    c = promoreel.concept("차", ["달무리"], run)
    assert c.brand == "솔바람"
    sent = run.claude[0][1]["input"]
    assert '"category": "차"' in sent and "달무리" in sent


def test_concept_rejects_bad_answer_twice():
    with pytest.raises(LlmOutputError):
        promoreel.concept("차", [], FakeRun(concept(shots=["only one shot here"]), concept(brand="가")))


def test_caption_marks_fictional_brand_first_and_keeps_core_tags():
    c = promoreel.Concept.model_validate(concept())
    text = promoreel.caption(c, 3, "calm")
    lines = text.splitlines()
    assert lines[0] == promoreel.DISCLOSURE
    assert CORE in text and "#가상상품" in text
    assert "Projector Screen" in text and "CC0" in text
    assert "사진 3장" in text


@pytest.fixture(autouse=True)
def gpu_lock_file(tmp_path, monkeypatch):
    path = tmp_path / "gpu.lock"
    monkeypatch.setenv("CUTPICK_GPU_LOCK", str(path))
    return path


def _held_elsewhere(path: Path) -> subprocess.Popen:
    """다른 프로세스가 GPU 잠금을 잡고 있게 한다."""
    code = ("import fcntl, sys, time; f = open(sys.argv[1], 'a'); fcntl.flock(f, fcntl.LOCK_EX); "
            "print('ok', flush=True); time.sleep(60)")
    holder = subprocess.Popen([sys.executable, "-c", code, str(path)], stdout=subprocess.PIPE, text=True)
    assert holder.stdout.readline().strip() == "ok"
    return holder


def test_make_photos_holds_gpu_lock_while_imagegen_runs(tmp_path, gpu_lock_file):
    c = promoreel.Concept.model_validate(concept())

    def run(command, **kwargs):
        probe = subprocess.run([sys.executable, "-c", "import fcntl, sys; f = open(sys.argv[1], 'a'); "
                                "fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)", str(gpu_lock_file)])
        assert probe.returncode != 0  # 사진을 만드는 동안 다른 프로세스는 잡지 못한다
        for n in range(1, 4):
            Image.new("RGB", (8, 8)).save(Path(command[3]) / f"shot-{n}.png")
        return subprocess.CompletedProcess(command, 0)

    promoreel.make_photos(c, tmp_path / "photos", run)
    with promoreel.gpu_lock(wait=0):  # 끝나면 놓는다
        pass


def test_make_photos_gives_up_when_gpu_is_busy(tmp_path, gpu_lock_file):
    c = promoreel.Concept.model_validate(concept())
    holder = _held_elsewhere(gpu_lock_file)
    try:
        waits = []
        with pytest.raises(promoreel.GpuBusy):
            promoreel.make_photos(c, tmp_path / "photos", lambda *a, **kw: pytest.fail("사진을 만들면 안 된다"),
                                  lock=lambda: promoreel.gpu_lock(wait=0.3, every=0.05, sleep=lambda s: (
                                      waits.append(s), time.sleep(s))))
        assert len(waits) >= 2  # 짧게 반복해 기다렸다
    finally:
        holder.kill()
        holder.wait()


def test_top_up_skips_promo_reel_when_gpu_is_busy(tmp_path, monkeypatch, capsys):
    def busy(base, **kw):
        raise promoreel.GpuBusy("GPU 잠금을 잡지 못했다")

    monkeypatch.setattr(promoreel, "make_one", busy)
    assert promoreel.top_up(tmp_path) is None
    assert "가상 상품 릴스 건너뜀: GPU 잠금을 잡지 못했다" in capsys.readouterr().err


def test_make_photos_runs_imagegen_without_worker_cuda_path(tmp_path, monkeypatch):
    monkeypatch.setenv("LD_LIBRARY_PATH", "/worker/nvidia/cublas/lib")
    c = promoreel.Concept.model_validate(concept())
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        spec = json.loads(Path(command[2]).read_text())
        assert spec["seed"] == promoreel.seed("달무리")
        assert all(p.endswith(promoreel.SHOT_STYLE) for p in spec["prompts"])
        for n in range(1, len(spec["prompts"]) + 1):
            Image.new("RGB", (8, 8)).save(Path(command[3]) / f"shot-{n}.png")
        return subprocess.CompletedProcess(command, 0)

    photos = promoreel.make_photos(c, tmp_path / "photos", run)
    assert [p.name for p in photos] == ["shot-1.png", "shot-2.png", "shot-3.png"]
    command, kwargs = calls[0]
    assert command[:2] == [str(promoreel.IMAGEGEN_PY), str(promoreel.IMAGEGEN)]
    assert "LD_LIBRARY_PATH" not in kwargs["env"] and kwargs["check"] is True


def test_make_photos_fails_when_a_shot_is_missing(tmp_path):
    c = promoreel.Concept.model_validate(concept())
    with pytest.raises(RuntimeError, match="shot-1.png"):
        promoreel.make_photos(c, tmp_path / "photos", lambda command, **kw: subprocess.CompletedProcess(command, 0))


def test_make_one_puts_a_marked_reel_in_the_noon_queue(tmp_path):
    base = tmp_path / "out"
    run = FakeRun(concept(), storyboard())
    folder = promoreel.make_one(base, NOW, run, fake_photos, voice_loader=lambda: None)
    # 구성표도 구독 로그인 claude로 물었다(--bare 없음, 로컬 Ollama로 가지 않음)
    assert len(run.claude) == 2 and all("--bare" not in cmd for cmd, _ in run.claude)

    assert reelqueue.items(base) == [folder]
    meta = reelqueue.read_meta(folder)
    assert meta["source"].startswith("promo-20261215-") and meta["kind"] == "promo"
    assert meta["brand"] == "달무리" and meta["category"] == promoreel.CATEGORIES[0]
    assert (folder / "caption.txt").read_text(encoding="utf-8").startswith(promoreel.DISCLOSURE)
    assert meta["storyboard"]["end_card"]["cta"] == promoreel.END_CTA
    assert (folder / "cover.jpg").is_file() and len(list((folder / "photos").glob("*.png"))) == 3
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                            "-of", "json", str(folder / "reel.mp4")], check=True, capture_output=True, text=True)
    info = json.loads(probe.stdout)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1080, 1920)
    assert abs(float(info["format"]["duration"]) - total_seconds(meta["storyboard"])) < 0.2  # 훅 1.5 + 장면 4×3 + 끝 카드 2.5
    assert not (base / "promo-work").exists() or not any((base / "promo-work").iterdir())

    # 다음 편은 다음 범주로, 이번 브랜드를 피하라고 넘긴다
    run2 = FakeRun(concept(brand="솔바람"), storyboard())
    promoreel.make_one(base, NOW, run2, fake_photos, voice_loader=lambda: None)
    sent = run2.claude[0][1]["input"]
    assert promoreel.CATEGORIES[1] in sent and "달무리" in sent


def test_marked_frames_show_badge(tmp_path):
    base = tmp_path / "out"
    folder = promoreel.make_one(base, NOW, FakeRun(concept(), storyboard()), fake_photos, voice_loader=lambda: None)
    frame = tmp_path / "f.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "5", "-i", str(folder / "reel.mp4"), "-frames:v", "1",
                    str(frame)], check=True)
    with Image.open(frame) as img:
        left_badge = img.convert("RGB").crop((MARGIN, TAG_TOP + 10, MARGIN + 260, TAG_TOP + 40))
        # 단색 사진 위에 노란 글자가 있으면 빨강 채널이 큰 화소가 생긴다
        assert left_badge.getchannel("R").getextrema()[1] > 220


def test_top_up_skips_when_queue_is_full(tmp_path, monkeypatch):
    monkeypatch.setattr(reelqueue, "items", lambda base: [Path("a"), Path("b")])
    monkeypatch.setattr(promoreel, "make_one", lambda base, **kw: pytest.fail("만들면 안 된다"))
    assert promoreel.top_up(tmp_path) is None


def test_top_up_only_warns_on_failure(tmp_path, monkeypatch, capsys):
    def boom(base, **kw):
        raise RuntimeError("GPU 없음")
    monkeypatch.setattr(promoreel, "make_one", boom)
    assert promoreel.top_up(tmp_path) is None
    assert "가상 상품 릴스 건너뜀: GPU 없음" in capsys.readouterr().err
