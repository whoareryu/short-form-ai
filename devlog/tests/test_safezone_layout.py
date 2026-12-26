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
    """개발 일지 장면: 첫 장면 훅, 머리 줄은 안전 영역 안, 자막은 자막 띠 안, 무대는 자막 띠 위에서 끝난다."""
    assert sz.problems(_drawn(lambda img: frames._hook(img, text))) == []
    assert sz.problems(_drawn(lambda img: frames._running_head(ImageDraw.Draw(img), text))) == []
    assert sz.problems(_drawn(lambda img: frames._subtitle(ImageDraw.Draw(img), text, [])), caption=True) == []
    assert frames.STAGE_BOTTOM <= sz.CAPTION_BAND[0]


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


def test_explainer_fixed_overlays_and_mascot_stay_in_safe_area():
    """설명 릴스: 훅 띠·진행 탭·근거 줄 시작·마스코트 상자(움직임·여백 포함)가 안전 영역 안, 마스코트는 자막 띠·눈높이 띠 밖."""
    from devlog.explainer import compose

    box = compose.mascot_box(compose.MASCOT_X, compose.MASCOT_TOP, (compose.MASCOT_W, compose.MASCOT_H))
    assert sz.problems(box, eyes=True) == [] and box[1] >= sz.CAPTION_BAND[1]
    pill = compose.pill("사진 다섯 장이면 홍보 영상 돼요 정말로요")
    assert compose.PILL_Y - pill.height / 2 >= sz.SAFE_TOP and pill.width <= sz.SAFE_W
    assert compose.TABS_Y - 25 > compose.PILL_Y + pill.height / 2
    assert compose.SOURCE_LEFT > box[2]


def test_every_explainer_topic_passes_the_guide_check():
    """매일 06:00 설명 릴스가 쓰는 늘 주제(evergreen)와 손으로 만든 릴스 주제가 배치 가이드 검사를 통과한다."""
    from devlog.explainer import daily
    from devlog.explainer.topic import load

    paths = sorted(daily.EVERGREEN.glob("*.yaml")) + sorted((ROOT / "devlog/explainer/topics").glob("reel-*.yaml"))
    assert len(paths) >= 8
    for path in paths:
        assert daily.layout_problems(load(path)) == [], path.name
