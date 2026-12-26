"""devlog 릴스 화면 글자가 인스타 릴스 자막 배치 가이드(worker render.safezone) 안에 드는가(PNG 한 장씩, 영상 렌더 없음)."""

import importlib.util
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from devlog import frames
from render import safezone as sz

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("demo_reel_safezone", ROOT / "devlog/scripts/demo_reel.py")
demo_reel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo_reel)

HOOKS = ["같은 사람이 둘로 나뉘던 문제, 오늘 고쳤어요",
         "얼굴이 조금만 돌아가도 다른 사람으로 봤던 인물 묶기를 오늘 처음부터 다시 고쳐 썼어요"]
CREDIT = "원본: Some Creator, \"A Long Drone Flight Over The Wicklow Mountains\" https://youtu.be/xxxxxxxxxxx · CC BY 3.0 · 편집됨\n음악: HoliznaCC0, Projector Screen · CC0"


def _drawn(paint) -> tuple:
    img = Image.new("RGBA", (frames.W, frames.H), (0, 0, 0, 0))
    paint(img)
    return img.getchannel("A").getbbox()


def _alpha(path: Path) -> tuple:
    with Image.open(path) as img:
        return img.getchannel("A").getbbox()


@pytest.mark.parametrize("text", HOOKS)
def test_devlog_scene_text_stays_in_safe_area(text):
    """개발 일지 장면: 첫 장면 훅, 머리 줄, 자막(자막 띠로는 아직 안 옮김, 안전 영역 안), 계정 줄."""
    assert sz.problems(_drawn(lambda img: frames._hook(img, text))) == []
    assert sz.problems(_drawn(lambda img: frames._running_head(ImageDraw.Draw(img), text))) == []
    assert sz.problems(_drawn(lambda img: frames._subtitle(ImageDraw.Draw(img), text, []))) == []


def test_devlog_account_line_left_bottom_clear_zone():
    img = Image.new("RGB", (frames.W, frames.H), frames.PAPER)
    frames._foot(ImageDraw.Draw(img))
    text = Image.eval(img.crop((0, 0, frames.W, frames.FOOT_TOP)).convert("L"), lambda v: 255 if v < 200 else 0)
    box = text.getbbox()
    assert box is not None and sz.problems(box) == []
    dark = img.crop((0, frames.FOOT_TOP, frames.W, frames.H)).convert("L")
    assert dark.getextrema()[0] == dark.getextrema()[1]  # 바닥 띠(아래 비우기)에는 글자가 없다


@pytest.mark.parametrize("text", ["바르셀로나 거리 풍경이에요", "드론으로 찍은 아일랜드 위클로 산맥 12분짜리 원본이에요"])
def test_demo_title_and_intro_overlays_stay_in_safe_area(tmp_path, text):
    demo_reel.title_overlay(text, tmp_path / "title.png")
    assert sz.problems(_alpha(tmp_path / "title.png")) == []
    demo_reel.intro_overlay(text, tmp_path / "intro.png", 754.0)
    assert sz.problems(_alpha(tmp_path / "intro.png")) == []


def test_demo_outro_card_text_logo_and_credit_stay_in_safe_area(tmp_path):
    """끝 카드: 로고·제목·계정·CC BY 출처(영상 끝에 두는 결정은 그대로)가 모두 안전 영역 안."""
    demo_reel.outro_card(tmp_path / "last.png", CREDIT, tmp_path / "outro.png")
    with Image.open(tmp_path / "outro.png") as img:
        diff = Image.eval(img.convert("L"), lambda v: 255 if abs(v - 22) > 20 else 0)  # 잉크 바탕과 다른 화소
    assert sz.problems(diff.getbbox()) == []
