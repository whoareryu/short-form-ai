"""기획 스키마·분류 체계·프롬프트 라이브러리 테스트."""

import copy
import json

import pytest
from pydantic import ValidationError

from studio.schema import PROMPTS, Plan, SeriesBible, load_prompt, taxonomy, taxonomy_values

# 로드맵 2장 값 그대로(값을 바꾸면 taxonomy_version을 올리고 이 표도 고친다)
ROADMAP_V4 = {
    "hook": ["question", "reversal", "pain_point", "result_first", "number_list", "comparison", "pov", "sensory_asmr",
             "unboxing_open", "skit_line", "trend_sound", "iconic_scene", "curiosity_gap", "social_proof", "unclear"],
    "format": ["unboxing", "before_after", "how_to", "review_list", "comparison_test", "skit", "pov", "asmr", "haul",
               "character_episode", "ugc_testimonial", "product_showcase", "trailer_teaser", "story_recap", "show_clip", "news_report",
               "info_explainer", "music"],
    "beat": ["hook", "context", "problem", "product_reveal", "demo", "proof", "twist", "result", "cta"],
    "pace": ["slow", "medium", "fast"],
    "voice": ["none", "narration_ai", "narration_human", "dialogue", "text_only"],
    "cta": ["none", "search", "profile_link", "comment", "follow", "purchase_link", "watch"],
}

PLAN = {
    "concept": {
        "id": "c-20261217-50000004-01", "taxonomy_version": 4,
        "brand": {"kind": "virtual", "name": "소소말차"},
        "product": {"name": "말차 라떼 스틱", "category": "차", "asset_ids": ["p-001"]},
        "target": "20~30대 직장인, 아침 커피 대신", "angle": "커피 대신 말차로 바꾸면 아침이 덜 쓴다",
        "hook": "question", "format": "comparison_test", "cta": "search",
        "evidence": ["yt:VIDEO_ID_1", "yt:VIDEO_ID_2", "naver:50000004:말차"],
        "disclosure": {"ai": True, "ad": False, "affiliate": False},
    },
    "script": {
        "concept_id": "c-20261217-50000004-01", "prompt_ref": "plan@v1",
        "lines": [{"beat": "hook", "text": "이 초록색, 진짜 말차야?", "seconds": 1.8},
                  {"beat": "demo", "text": "우유 위로 초록 폼이 한 겹 더", "seconds": 2.4},
                  {"beat": "cta", "text": "소소말차, 검색해 보세요", "seconds": 2.0}],
    },
    "storyboard": {
        "concept_id": "c-20261217-50000004-01", "reference_id": "ref-own-003",
        "shots": [
            {"n": 1, "beat": "hook", "seconds": 1.8, "camera": "push_in",
             "subject": {"character": "ch-mina", "product": "p-001", "background": "bg-office-desk"},
             "render": "i2v", "prompt_ref": "shot-i2v@v1"},
            {"n": 2, "beat": "demo", "seconds": 2.4, "camera": "static",
             "subject": {"character": None, "product": "p-001", "background": "bg-kitchen-morning"},
             "render": "still_motion", "prompt_ref": "shot-still@v3"},
        ],
    },
}

CHARACTER = {
    "id": "ch-mina", "kind": "ai_virtual", "consent": None, "real_person_likeness": False,
    "disclosure": {"badge": "AI 캐릭터", "caption_first_line": True},
    "name": "미나", "age_look": "20대 후반", "role": "아침이 늘 바쁜 회사원",
    "personality": ["덤벙대지만 솔직함", "말끝을 올림"],
    "look": {"hair": "short black bob", "outfit": "beige cardigan", "palette": ["#E8DCC8", "#2F5D50"]},
    "reference_images": ["studio/library/characters/ch-mina/ref-1.png"],
    "face_embedding": "studio/library/characters/ch-mina/sface.npy",
    "voice": "supertonic:F1@1.15", "never": ["실존 인물 닮게", "의료·효능 주장", "다른 브랜드 언급"],
}
SERIES = {
    "id": "s-morning-rescue", "title": "미나의 아침 구조대", "account": "@cutpick.devlog", "characters": ["ch-mina"],
    "world": "매 화 아침 문제 하나를 제품 하나로 푼다", "rules": ["한 화 20초 이하"],
    "episodes": [{"n": 1, "concept_id": "c-20261217-50000004-01", "cliffhanger": "내일은 지각 직전"}],
}


def plan(**changes) -> dict:
    """PLAN 사본에 '구역.칸' 키로 값을 바꾼다."""
    data = copy.deepcopy(PLAN)
    for key, value in changes.items():
        part, field = key.split("__")
        data[part][field] = value
    return data


def test_taxonomy_matches_roadmap_and_every_value_is_explained():
    t = taxonomy()
    assert t["taxonomy_version"] == 4
    for dim, values in ROADMAP_V4.items():
        assert taxonomy_values(dim) == values
        for v in t["dimensions"][dim]["values"].values():
            assert v["label"] and v["definition"] and v["example"]


def test_roadmap_example_plan_is_valid():
    p = Plan.model_validate(PLAN)
    assert p.concept.brand.kind == "virtual"
    assert p.meta is None


@pytest.mark.parametrize("changes", [
    {"concept__hook": "clickbait"},  # 분류 체계 밖
    {"concept__hook": "unclear"},  # 태깅 전용 값
    {"concept__format": "vlog"},
    {"concept__cta": "subscribe"},
    {"concept__evidence": ["yt:A", "yt:B"]},  # 근거 2개
    {"concept__evidence": ["yt:A", "yt:A", "yt:B"]},  # 서로 다른 근거 2개
    {"concept__evidence": ["yt:A", "yt:B", "https://youtube.com/x"]},  # 근거 ID 형식
    {"concept__disclosure": {"ai": False, "ad": False, "affiliate": False}},  # AI 표시 끔
    {"concept__taxonomy_version": 1},  # 옛 분류 체계
    {"concept__brand": {"kind": "real", "name": "어떤회사"}},
    {"concept__extra": "x"},  # 모르는 칸
    {"script__concept_id": "c-other"},
    {"script__prompt_ref": "plan-v1"},
    {"script__lines": [{"beat": "intro", "text": "안녕", "seconds": 1.0}, {"beat": "cta", "text": "끝", "seconds": 1.0}]},
])
def test_plan_rejects_rule_breaks(changes):
    with pytest.raises(ValidationError):
        Plan.model_validate(plan(**changes))


def test_storyboard_shots_numbered_in_order():
    data = plan()
    data["storyboard"]["shots"][1]["n"] = 3
    with pytest.raises(ValidationError):
        Plan.model_validate(data)


def test_series_bible_for_devlog_allows_only_ai_virtual_characters():
    SeriesBible.model_validate({"characters": [CHARACTER], "series": [SERIES]})
    person = CHARACTER | {"id": "ch-real", "kind": "consented_person",
                          "consent": {"document": "rights/ch-real.pdf", "scope": "인스타 릴스", "expires": "2027-12-31"}}
    SeriesBible.model_validate({"characters": [person]})  # 동의받은 사람은 바이블에는 둘 수 있다
    with pytest.raises(ValidationError, match="AI 가상 캐릭터"):
        SeriesBible.model_validate({"characters": [person], "series": [SERIES | {"characters": ["ch-real"]}]})


@pytest.mark.parametrize("bad", [
    {"real_person_likeness": True},  # 실존 인물 닮음
    {"disclosure": {"badge": "", "caption_first_line": True}},  # AI 캐릭터 표시 없음
    {"disclosure": {"badge": "AI 캐릭터", "caption_first_line": False}},
    {"kind": "consented_person"},  # 동의서 없음
    {"consent": {"document": "x", "scope": "y", "expires": "z"}},  # 가상 캐릭터에 동의서
    {"never": []},
])
def test_character_constraints(bad):
    with pytest.raises(ValidationError):
        SeriesBible.model_validate({"characters": [CHARACTER | bad]})


def test_series_character_must_be_in_bible():
    with pytest.raises(ValidationError, match="바이블에 없다"):
        SeriesBible.model_validate({"characters": [CHARACTER], "series": [SERIES | {"characters": ["ch-nobody"]}]})


def test_prompt_library_files_load_and_names_match():
    refs = sorted(p.stem for p in PROMPTS.glob("*.json"))
    assert {"tag-trend@v1", "tag-trend@v2", "plan@v1"} <= set(refs)
    for ref in refs:
        p = load_prompt(ref)
        assert p.ref == ref
        assert all(f"${v}" in p.text for v in p.variables)


def test_prompt_file_name_must_match_content(tmp_path):
    (tmp_path / "plan@v2.json").write_text(json.dumps(
        {"id": "plan", "version": 1, "text": "x", "variables": [], "model": "sonnet", "passed_metrics": {}}))
    with pytest.raises(ValueError, match="다르다"):
        load_prompt("plan@v2", tmp_path)
