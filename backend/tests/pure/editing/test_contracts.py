"""`docs/spec/`의 JSON Schema와 pydantic 모델이 같은 키와 경계값을 쓰는지 확인한다(jsonschema 의존성 없이).

경계값은 pydantic이 만든 JSON Schema(`model_json_schema`)와 스펙의 같은 속성을 키워드별로 비교한다.
"""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from apps.editing.app.dtos import job_results as r
from apps.editing.app.dtos import storyboard as sb
from apps.editing.app.dtos.post import PostDto, PostSectionDto
from apps.editing.app.dtos.edl import Cut, Edl, ReframeKey, StickerCue, SubtitleCue
from tests.pure.editing.test_edl import SAMPLE

SPEC = Path(__file__).resolve().parents[4] / "docs" / "spec"
DRAFT = "https://json-schema.org/draft/2020-12/schema"


def load(name: str) -> dict:
    return json.loads((SPEC / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["edl.schema.json", "job-results.schema.json"])
def test_schema_files_are_draft_2020_12(name):
    assert load(name)["$schema"] == DRAFT


def assert_same_keys(schema: dict, model: type[BaseModel]) -> None:
    required = {n for n, f in model.model_fields.items() if f.is_required()}
    assert set(schema.get("required", [])) == required, model.__name__
    assert set(schema["properties"]) == set(model.model_fields), model.__name__
    assert schema["additionalProperties"] is False, model.__name__


# 비교하는 경계 키워드. enum은 const도 한 값짜리 enum으로 본다
BOUND_KEYS = ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength",
              "minItems", "maxItems")
OBJECT = "객체"  # 객체를 가리키는 $ref는 따로 짝지어 비교한다


def _resolve(node: dict, root: dict) -> dict | None:
    """같은 파일 안의 $ref를 따라간다. 객체나 다른 파일을 가리키면 None."""
    while "$ref" in node:
        ref = node["$ref"]
        if not ref.startswith("#/"):
            return None
        target = root
        for part in ref[2:].split("/"):
            target = target[part]
        if "properties" in target:
            return None
        node = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
    return node


def bounds(node: dict, root: dict) -> dict | str:
    """스키마 조각의 경계값만 모은다. null을 허용하는 anyOf·type 목록은 null이 아닌 쪽을 본다."""
    resolved = _resolve(node, root)
    if resolved is None:
        return OBJECT
    branches = [b for b in resolved.get("anyOf", []) if b.get("type") != "null"]
    if branches:
        assert len(branches) == 1, resolved
        branch = _resolve(branches[0], root)
        if branch is None:
            return OBJECT
        resolved = {**resolved, **branch}
    out: dict = {k: resolved[k] for k in BOUND_KEYS if k in resolved}
    if "const" in resolved:
        out["enum"] = [resolved["const"]]
    elif "enum" in resolved:
        out["enum"] = sorted(resolved["enum"], key=str)
    if "items" in resolved:
        out["items"] = bounds(resolved["items"], root)
    return out


# 스키마와 pydantic 모델이 달라 비교에서 뺀 속성: (파일, $defs 이름 또는 None=루트, 속성) -> 이유.
# 값이 정말 다른 것은 어느 쪽이 맞는지 사람이 정한다(고치지 않고 보고만 했다, 2026-12-14).
BOUND_EXCEPTIONS = {
    ("job-results.schema.json", "person", "thumbnail_name"):
        "maxLength 200은 pydantic 스키마에 없고 검증 함수 validate_artifact_name이 지킨다(아래 시험이 확인)",
    ("job-results.schema.json", "track", "thumbnail_name"):
        "maxLength 200은 pydantic 스키마에 없고 검증 함수 validate_artifact_name이 지킨다(아래 시험이 확인)",
    ("job-results.schema.json", "output", "output_name"):
        "maxLength 200은 pydantic 스키마에 없고 검증 함수 validate_artifact_name이 지킨다(아래 시험이 확인)",
    ("job-results.schema.json", "plan", "shorts"):
        "불일치: 스키마는 minItems 1·maxItems 5 고정, pydantic PlanResult는 제한이 없고 유스케이스가 "
        "설정 max_shorts(기본 5)로 검사한다. 설정을 바꾸면 스키마와 어긋난다",
}

BOUND_PAIRS = [
    ("edl.schema.json", None, Edl), ("edl.schema.json", "cut", Cut), ("edl.schema.json", "subtitle", SubtitleCue),
    ("edl.schema.json", "sticker", StickerCue), ("edl.schema.json", "reframe", ReframeKey),
    ("job-results.schema.json", "preprocess", r.PreprocessResult), ("job-results.schema.json", "person", r.PersonResult),
    ("job-results.schema.json", "track", r.TrackResult),
    ("job-results.schema.json", "analyze", r.AnalyzeResult), ("job-results.schema.json", "segment", r.SegmentResult),
    ("job-results.schema.json", "plan", r.PlanResult), ("job-results.schema.json", "short", r.ShortResult),
    ("job-results.schema.json", "render", r.RenderResult), ("job-results.schema.json", "output", r.OutputResult),
    ("job-results.schema.json", "compose", r.ComposeResult),
    ("job-results.schema.json", "storyboard", sb.Storyboard), ("job-results.schema.json", "scene", sb.Scene),
    ("job-results.schema.json", "end_card_text", sb.EndCardText),
    ("job-results.schema.json", "post", PostDto), ("job-results.schema.json", "post_section", PostSectionDto),
    ("job-results.schema.json", "prompt_note", r.PromptNoteResult),
]


@pytest.mark.parametrize("file, name, model", BOUND_PAIRS, ids=lambda v: getattr(v, "__name__", v))
def test_schema_bounds_match_model(file, name, model):
    root = load(file)
    spec = root if name is None else root["$defs"][name]
    generated = model.model_json_schema()
    diffs = {}
    for prop, node in spec["properties"].items():
        if (file, name, prop) in BOUND_EXCEPTIONS:
            continue
        want, got = bounds(node, root), bounds(generated["properties"][prop], generated)
        if want != got:
            diffs[prop] = {"스키마": want, "pydantic": got}
    assert diffs == {}, f"{file} {name or '(루트)'}"


# 여행일지 영상·브이로그(diary_compose). 스키마는 작업자 PR이 `$defs/diary_compose`·`diary_storyboard`로 넣는다.
# 장면 정의 이름은 diary_storyboard.scenes.items의 $ref를 따라가 찾는다
DIARY_PAIRS = [("diary_compose", r.DiaryComposeResult), ("diary_storyboard", sb.DiaryStoryboard)]


def _diary_scene_def(root: dict) -> dict:
    ref = root["$defs"]["diary_storyboard"]["properties"]["scenes"]["items"]["$ref"]
    assert ref.startswith("#/$defs/"), ref
    return root["$defs"][ref.removeprefix("#/$defs/")]


def _bound_diffs(spec: dict, root: dict, model: type[BaseModel]) -> dict:
    generated = model.model_json_schema()
    return {prop: {"스키마": bounds(node, root), "pydantic": bounds(generated["properties"][prop], generated)}
            for prop, node in spec["properties"].items()
            if bounds(node, root) != bounds(generated["properties"][prop], generated)}


def test_diary_schema_matches_models():
    """diary 결과의 키·경계값이 스키마와 같다. compose 결과의 storyboard는 diary_storyboard를 가리킨다."""
    root = load("job-results.schema.json")
    defs = root["$defs"]
    for name, model in DIARY_PAIRS:
        assert_same_keys(defs[name], model)
        assert _bound_diffs(defs[name], root, model) == {}, name
    scene = _diary_scene_def(root)
    assert_same_keys(scene, sb.DiaryScene)
    assert _bound_diffs(scene, root, sb.DiaryScene) == {}
    assert defs["diary_compose"]["properties"]["storyboard"] == {"$ref": "#/$defs/diary_storyboard"}
    assert defs["diary_compose"]["properties"]["post"] == {"$ref": "#/$defs/post"}
    assert {"$ref": "#/$defs/diary_compose"} in root["oneOf"]
    # 비교가 비어서 통과하지 않게: 알려진 경계값이 보인다
    assert bounds(defs["diary_storyboard"]["properties"]["scenes"], root)["maxItems"] == 20
    assert bounds(scene["properties"]["sound"], root) == {"enum": ["music", "original"]}


def test_bound_comparison_sees_real_values():
    """비교가 비어서 통과하지 않는지: 알려진 경계값이 양쪽에서 보인다."""
    root = load("job-results.schema.json")
    scene = sb.Scene.model_json_schema()
    assert bounds(root["$defs"]["scene"]["properties"]["seconds"], root) == {"minimum": 2, "maximum": 8}
    assert bounds(scene["properties"]["seconds"], scene) == {"minimum": 2, "maximum": 8}
    edl = Edl.model_json_schema()
    assert bounds(edl["properties"]["hook_title"], edl) == {"maxLength": 40}
    assert bounds(edl["properties"]["version"], edl) == {"enum": [1]}
    words = bounds(edl["$defs"]["SubtitleCue"]["properties"]["word_times"], edl)
    assert words == {"maxItems": 250, "items": {"minItems": 2, "maxItems": 2, "items": {"minimum": 0}}}


def test_bound_exceptions_still_exist():
    """뺀 속성이 스키마에 아직 있다(이름이 바뀌면 예외 목록도 고친다)."""
    for file, name, prop in BOUND_EXCEPTIONS:
        assert prop in load(file)["$defs"][name]["properties"]


@pytest.mark.parametrize("model, field", [(r.PersonResult, "thumbnail_name"), (r.TrackResult, "thumbnail_name"),
                                          (r.OutputResult, "output_name")])
def test_artifact_names_are_limited_to_200_chars(model, field):
    base = {"person_id": "p", "short_id": "s", "track_id": "t"}
    keys = set(model.model_fields)
    data = {k: v for k, v in base.items() if k in keys}
    model.model_validate({**data, field: "a" * 200})
    with pytest.raises(ValidationError):
        model.model_validate({**data, field: "a" * 201})


def test_edl_schema_matches_model():
    schema = load("edl.schema.json")
    defs = schema["$defs"]
    assert_same_keys(schema, Edl)
    for name, model in [("cut", Cut), ("subtitle", SubtitleCue), ("sticker", StickerCue), ("reframe", ReframeKey)]:
        assert_same_keys(defs[name], model)
    Edl.model_validate(SAMPLE)
    assert set(schema["required"]) <= set(SAMPLE)


def test_job_results_schema_matches_models():
    defs = load("job-results.schema.json")["$defs"]
    pairs = [
        ("preprocess", r.PreprocessResult), ("person", r.PersonResult), ("track", r.TrackResult),
        ("analyze", r.AnalyzeResult), ("segment", r.SegmentResult),
        ("plan", r.PlanResult), ("short", r.ShortResult),
        ("render", r.RenderResult), ("output", r.OutputResult),
        ("compose", r.ComposeResult), ("storyboard", sb.Storyboard),
        ("scene", sb.Scene), ("end_card_text", sb.EndCardText),
        ("post", PostDto), ("post_section", PostSectionDto), ("prompt_note", r.PromptNoteResult),
    ]
    for name, model in pairs:
        assert_same_keys(defs[name], model)
    assert defs["short"]["properties"]["edl"] == {"$ref": "edl.schema.json"}
    assert defs["short"]["properties"]["post"] == defs["compose"]["properties"]["post"] == {"$ref": "#/$defs/post"}
    # 해시태그 표기 규칙(# 없이, 공백 없이)이 양쪽에서 같다
    tag = PostDto.model_json_schema()["properties"]["hashtags"]["items"]
    assert defs["post"]["properties"]["hashtags"]["items"]["pattern"] == tag["pattern"]


def test_post_is_optional_and_backward_compatible():
    """post는 선택 키다. 옛 작업자 결과(키 없음)도, 형식이 틀린 글도 결과 전체를 거부하지 않는다."""
    short = {"short_id": "s", "title": "t", "style": "highlight", "start": 0, "end": 5, "edl": SAMPLE}
    assert "post" not in load("job-results.schema.json")["$defs"]["short"]["required"]
    assert r.ShortResult.model_validate(short).post is None
    assert r.ShortResult.model_validate({**short, "post": {"title": "x" * 41, "caption": "c", "hashtags": []}}).post is None
    post = {"title": "제목", "caption": "캡션", "hashtags": ["말차"]}
    assert r.ShortResult.model_validate({**short, "post": post}).post.hashtags == ["말차"]


def test_prompt_note_is_optional_and_backward_compatible():
    """plan의 prompt_note는 선택 키다. 옛 작업자 결과(키 없음)도, 형식이 틀린 노트도 결과 전체를 거부하지 않는다."""
    defs = load("job-results.schema.json")["$defs"]
    assert defs["plan"]["properties"]["prompt_note"] == {"$ref": "#/$defs/prompt_note"}
    assert "prompt_note" not in defs["plan"]["required"]
    assert defs["prompt_note"]["properties"]["status"]["enum"] == ["followed", "partial", "unmet"]
    short = {"short_id": "s", "title": "t", "style": "highlight", "start": 0, "end": 5, "edl": SAMPLE}
    assert r.PlanResult.model_validate({"shorts": [short]}).prompt_note is None
    assert r.PlanResult.model_validate({"shorts": [short], "prompt_note": {"status": "x", "note": "n"}}).prompt_note is None
    note = r.PlanResult.model_validate({"shorts": [short], "prompt_note": {"status": "unmet", "note": "없었어요"}})
    assert note.prompt_note.status == "unmet"


def test_render_result_duration_bounds():
    base = {"short_id": "promo-1", "output_name": "shorts/promo-1.mp4"}
    assert r.OutputResult.model_validate(base).duration is None
    assert r.OutputResult.model_validate({**base, "duration": 18.4}).duration == 18.4
    for bad in (0, 60.1):
        with pytest.raises(ValidationError):
            r.OutputResult.model_validate({**base, "duration": bad})
