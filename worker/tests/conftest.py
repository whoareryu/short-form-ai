"""작업자 테스트 공용 픽스처. 합성 영상은 ffmpeg lavfi로 짧고 작게 만든다."""

import os
import subprocess
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def gpu_lock_path(tmp_path, monkeypatch):
    """테스트가 실제 /tmp/cutpick-gpu.lock(운영 작업자·devlog가 쓰는 잠금)을 잡지 않게 한다."""
    path = tmp_path / "gpu.lock"
    monkeypatch.setenv("CUTPICK_GPU_LOCK", str(path))
    return path


@pytest.fixture(autouse=True)
def analysis_cache_dir(tmp_path, monkeypatch):
    """테스트가 실제 분석 캐시(~/.cache/cutpick/analysis)를 읽거나 쓰지 않게 한다."""
    path = tmp_path / "analysis-cache"
    monkeypatch.setenv("CUTPICK_ANALYSIS_CACHE_DIR", str(path))
    monkeypatch.delenv("CUTPICK_ANALYSIS_CACHE_MB", raising=False)
    monkeypatch.delenv("CUTPICK_ANALYSIS_CACHE_DAYS", raising=False)
    return path


@pytest.fixture(autouse=True)
def music_recent(tmp_path, monkeypatch):
    """테스트가 실제 배경음악 기록(~/.cache/cutpick/music-recent.json)을 쓰지 않게 한다."""
    import render.music

    path = tmp_path / "music-recent.json"
    monkeypatch.setattr(render.music, "RECENT_FILE", path)
    return path


@pytest.fixture(autouse=True)
def stranger_face_block_off(monkeypatch):
    """얼굴 막기(카드 재생성 전용)는 기본값인 꺼짐으로 돈다. 막기 테스트는 `block_stranger_faces`로 켠다."""
    monkeypatch.delenv("CUTPICK_BLOCK_STRANGER_FACE", raising=False)


@pytest.fixture
def block_stranger_faces(monkeypatch):
    monkeypatch.setenv("CUTPICK_BLOCK_STRANGER_FACE", "1")


@pytest.fixture(autouse=True)
def llm_route(monkeypatch):
    """가짜 claude 실행기 테스트가 실제 로컬 Ollama를 부르지 않게 모든 작업을 claude로 보낸다.

    작업자 단계의 claude는 API 키로만 돌아 가짜 키를 둔다. 라우팅·로컬 호출·키 없음은 test_llm_local.py가 본다."""
    monkeypatch.setenv("CUTPICK_LLM_ROUTE", "claude")
    if os.environ.get("CUTPICK_LLM_LIVE") != "1":  # 실제 호출 검사(test_llm_live.py)는 worker/.env의 키를 쓴다
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")


@pytest.fixture(autouse=True)
def llm_cost():
    """앞 테스트가 쌓은 claude 비용이 글 만들기 작업 예산(llm.caption)을 건드리지 않게 비운다."""
    from llm.claude_cli import take_llm_cost
    take_llm_cost()


@pytest.fixture
def make_video(tmp_path):
    counter = {"n": 0}

    def make(seconds: float, *, audio: str | None = "tone", size: str = "640x360", rotate: int = 0,
             dir: Path | None = None) -> Path:
        """audio: "tone"(소리), "silence"(무음 트랙), None(오디오 없음). rotate: 회전 메타데이터(도)."""
        counter["n"] += 1
        out = (dir or tmp_path) / f"v{counter['n']}.mp4"
        cmd = ["ffmpeg", "-v", "error", "-y"]
        cmd += ["-f", "lavfi", "-i", f"testsrc2=size={size}:rate=10:duration={seconds}"]
        if audio == "tone":
            cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
        elif audio == "silence":
            cmd += ["-f", "lavfi", "-i", f"anullsrc=r=44100:cl=mono:d={seconds}"]
        cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-threads", "2"]
        if audio:
            cmd += ["-c:a", "aac", "-shortest"]
        subprocess.run(cmd + [str(out)], check=True, capture_output=True)
        if rotate:  # 화소는 그대로 두고 회전 메타데이터만 단다(휴대폰 영상처럼)
            rotated = out.with_name(out.stem + "-rot.mp4")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", str(rotate), "-i", str(out),
                            "-c", "copy", str(rotated)], check=True, capture_output=True)
            return rotated
        return out

    return make


@pytest.fixture
def lead_silence_video(tmp_path):
    """앞 3초 무음 뒤 3초 소리(총 6초, 160x90). 앞부분 무음 처리를 확인하는 합성 영상."""
    out = tmp_path / "lead-silence.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10:duration=6",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=3", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=3", "-filter_complex", "[1][2]concat=n=2:v=0:a=1[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-threads", "2", str(out)], check=True, capture_output=True)
    return out
