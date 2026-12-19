"""구성표 검사(llm/compose.py)의 경계값이 계약 스키마(docs/spec/job-results.schema.json)와 같은지 본다.

작업자는 백엔드를 import하지 않으므로 스키마 파일을 직접 읽고, pydantic이 만든 JSON Schema와 키워드별로 비교한다.
"""

import json
from pathlib import Path

import pytest

from llm import caption, compose, diary

SPEC = Path(__file__).resolve().parents[2] / "docs" / "spec" / "job-results.schema.json"
BOUND_KEYS = ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength",
              "minItems", "maxItems")
OBJECT = "객체"


def _resolve(node: dict, root: dict) -> dict | None:
    while "$ref" in node:
        ref = node["$ref"]
        if not ref.startswith("#/"):
            return None
        target = root
        for part in ref[2:].split("/"):
            target = target[part]
        if "properties" in target:
            return None  # 객체는 따로 짝지어 비교한다
        node = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
    return node


def bounds(node: dict, root: dict) -> dict | str:
    resolved = _resolve(node, root)
    if resolved is None:
        return OBJECT
    out: dict = {k: resolved[k] for k in BOUND_KEYS if k in resolved}
    if "const" in resolved:
        out["enum"] = [resolved["const"]]
    elif "enum" in resolved:
        out["enum"] = sorted(resolved["enum"], key=str)
    if "items" in resolved:
        out["items"] = bounds(resolved["items"], root)
    return out


@pytest.mark.parametrize("name, model", [("storyboard", compose.Storyboard), ("scene", compose.Scene),
                                         ("end_card_text", compose.EndCardText),
                                         ("travel_storyboard", compose.TravelStoryboard)])
def test_storyboard_bounds_match_contract_schema(name, model):
    root = json.loads(SPEC.read_text(encoding="utf-8"))
    spec = root["$defs"][name]
    generated = model.model_json_schema()
    assert set(generated["properties"]) == set(spec["properties"]), name
    diffs = {}
    for prop, node in spec["properties"].items():
        want, got = bounds(node, root), bounds(generated["properties"][prop], generated)
        if want != got:
            diffs[prop] = {"스키마": want, "작업자": got}
    assert diffs == {}, name


def test_bound_comparison_sees_real_values():
    """비교가 비어서 통과하지 않는지: 알려진 값이 보인다."""
    scene = compose.Scene.model_json_schema()
    assert bounds(scene["properties"]["seconds"], scene) == {"minimum": 2, "maximum": 8}
    board = compose.Storyboard.model_json_schema()
    assert bounds(board["properties"]["scenes"], board) == {"minItems": 3, "maxItems": 8, "items": OBJECT}
    travel = compose.TravelStoryboard.model_json_schema()
    assert bounds(travel["properties"]["scenes"], travel) == {"minItems": 3, "maxItems": 20, "items": OBJECT}


def test_travel_total_seconds_match_contract_text():
    """합계 상한(15~60초)은 스키마 키워드가 아니라 설명에 있다. 작업자 상수와 같은지 본다."""
    root = json.loads(SPEC.read_text(encoding="utf-8"))
    assert f"{compose.MIN_TOTAL_SECONDS}~{compose.TRAVEL_MAX_TOTAL_SECONDS}초" in root["$defs"]["travel_storyboard"]["description"]


def _nullable(node: dict) -> dict:
    """스키마의 type 목록(["string", "null"])에서 null을 뺀다(작업자 TravelPost는 body를 늘 채운다)."""
    types = node.get("type")
    if isinstance(types, list):
        node = {**node, "type": next(t for t in types if t != "null")}
    return node


def test_travel_post_model_matches_contract_schema():
    """여행 글(llm/caption.py TravelPost)의 body·sections 경계가 계약 $defs/post·post_section과 같다."""
    root = json.loads(SPEC.read_text(encoding="utf-8"))
    spec = root["$defs"]["post"]
    generated = caption.TravelPost.model_json_schema()
    assert set(generated["properties"]) == set(spec["properties"])
    assert bounds(_nullable(spec["properties"]["body"]), root) == bounds(generated["properties"]["body"], generated)
    sections = generated["properties"]["sections"]["anyOf"][0]
    assert bounds(_nullable(spec["properties"]["sections"]), root) == {**bounds(sections, generated), "items": OBJECT}
    section = generated["$defs"]["PostSection"]
    for prop, node in root["$defs"]["post_section"]["properties"].items():
        assert bounds(node, root) == bounds(section["properties"][prop], generated), prop


def test_post_model_matches_contract_schema():
    """작업자 글(llm/caption.py Post)의 키·경계·해시태그 패턴이 계약 $defs/post와 같다(body·sections는 쓰지 않는다)."""
    root = json.loads(SPEC.read_text(encoding="utf-8"))
    spec = root["$defs"]["post"]
    generated = caption.Post.model_json_schema()
    assert set(generated["properties"]) <= set(spec["properties"])
    assert set(spec["required"]) <= set(generated["properties"])
    diffs = {}
    for prop in generated["properties"]:
        want, got = bounds(spec["properties"][prop], root), bounds(generated["properties"][prop], generated)
        if want != got:
            diffs[prop] = {"스키마": want, "작업자": got}
    assert diffs == {}
    assert spec["properties"]["hashtags"]["items"]["pattern"] == caption.HASHTAG_PATTERN


def conforms_to_post_schema(post: dict, root: dict) -> list[str]:
    """jsonschema 없이 $defs/post의 키·길이·패턴·공백만 금지를 직접 본다(작업자 venv에 jsonschema가 없다)."""
    import re

    spec = root["$defs"]["post"]
    out = [f"없는 키 {k}" for k in spec["required"] if k not in post]
    out += [f"정의되지 않은 키 {k}" for k in post if k not in spec["properties"]]
    for key in ("title", "caption"):
        node, value = spec["properties"][key], post.get(key, "")
        if not (node["minLength"] <= len(value) <= node["maxLength"]) or not value.strip():
            out.append(f"{key} 길이·공백")
    tags, node = post.get("hashtags", []), spec["properties"]["hashtags"]
    if len(tags) > node["maxItems"]:
        out.append("해시태그 수")
    item = node["items"]
    out += [f"해시태그 {t!r}" for t in tags
            if not (item["minLength"] <= len(t) <= item["maxLength"]) or not re.match(item["pattern"], t)]
    return out


@pytest.mark.parametrize("raw", [
    {"title": "사표 던진 날이에요", "caption": "그날 일을 들어 보세요.", "hashtags": ["#퇴사", "회사생활", "퇴사"]},
    {"title": "가" * 40, "caption": "나" * 300, "hashtags": [f"태그{i}" for i in range(10)]},
])
def test_worker_post_output_conforms_to_contract_schema(raw):
    root = json.loads(SPEC.read_text(encoding="utf-8"))
    post = caption.check_post(raw, [])
    assert conforms_to_post_schema(post, root) == []


def _enum_of(node: dict) -> list:
    """enum이나 anyOf[enum, null]의 값 목록(null 가지 제외)."""
    for branch in node.get("anyOf", [node]):
        if "enum" in branch:
            return sorted(branch["enum"])
    return []


@pytest.mark.parametrize("name, model", [("diary_storyboard", diary.DiaryStoryboard), ("diary_scene", diary.DiaryScene)])
def test_diary_storyboard_bounds_match_contract_schema(name, model):
    """영상 여행일지·브이로그 구성표(llm/diary.py)의 키·필수 키·경계가 계약 $defs와 같다."""
    root = json.loads(SPEC.read_text(encoding="utf-8"))
    spec = root["$defs"][name]
    generated = model.model_json_schema()
    assert set(generated["properties"]) == set(spec["properties"]), name
    assert set(generated.get("required", [])) == set(spec["required"]), name
    diffs = {}
    for prop, node in spec["properties"].items():
        want, got = bounds(node, root), bounds(generated["properties"][prop], generated)
        if want != got or _enum_of(node) != _enum_of(generated["properties"][prop]):
            diffs[prop] = {"스키마": want, "작업자": got}
    assert diffs == {}, name


def test_diary_bound_comparison_sees_real_values():
    root = json.loads(SPEC.read_text(encoding="utf-8"))
    scene = root["$defs"]["diary_scene"]["properties"]
    assert _enum_of(scene["motion"]) == sorted(diary.MOTIONS)
    assert "motion" not in root["$defs"]["diary_scene"]["required"]  # 클립 장면은 키를 뺄 수 있다
    board = diary.DiaryStoryboard.model_json_schema()
    assert bounds(board["properties"]["scenes"], board) == {"minItems": 3, "maxItems": 20, "items": OBJECT}


def test_diary_compose_result_shape_and_seconds_text():
    """diary_compose 결과는 storyboard·post·llm_cost_usd이고 최상위 oneOf에 있다. 길이 규칙(설명)은 작업자 상수와 같다."""
    root = json.loads(SPEC.read_text(encoding="utf-8"))
    result = root["$defs"]["diary_compose"]
    assert result["properties"] == {"storyboard": {"$ref": "#/$defs/diary_storyboard"}, "post": {"$ref": "#/$defs/post"},
                                    "llm_cost_usd": {"$ref": "#/$defs/llm_cost_usd"}}
    assert result["required"] == ["storyboard"] and result["additionalProperties"] is False
    assert {"$ref": "#/$defs/diary_compose"} in root["oneOf"]
    assert root["$defs"]["diary_storyboard"]["properties"]["scenes"]["items"] == {"$ref": "#/$defs/diary_scene"}
    text = root["$defs"]["diary_storyboard"]["description"]
    assert f"{diary.MIN_SCENE_SECONDS:g}~{diary.MAX_SCENE_SECONDS:g}초" in text
    assert f"{diary.MIN_TOTAL_SECONDS:g}~{diary.MAX_TOTAL_SECONDS:g}초" in text
