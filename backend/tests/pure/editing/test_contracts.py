"""`docs/spec/`의 JSON Schema와 pydantic 모델이 같은 키를 쓰는지 확인한다(jsonschema 의존성 없이)."""

import json
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from apps.editing.app.dtos import job_results as r
from apps.editing.app.dtos import storyboard as sb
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
        ("preprocess", r.PreprocessResult), ("person", r.PersonResult),
        ("analyze", r.AnalyzeResult), ("segment", r.SegmentResult),
        ("plan", r.PlanResult), ("short", r.ShortResult),
        ("render", r.RenderResult), ("output", r.OutputResult),
        ("compose", r.ComposeResult), ("storyboard", sb.Storyboard),
        ("scene", sb.Scene), ("end_card_text", sb.EndCardText),
    ]
    for name, model in pairs:
        assert_same_keys(defs[name], model)
    assert defs["short"]["properties"]["edl"] == {"$ref": "edl.schema.json"}


def test_render_result_duration_bounds():
    base = {"short_id": "promo-1", "output_name": "shorts/promo-1.mp4"}
    assert r.OutputResult.model_validate(base).duration is None
    assert r.OutputResult.model_validate({**base, "duration": 18.4}).duration == 18.4
    for bad in (0, 60.1):
        with pytest.raises(ValidationError):
            r.OutputResult.model_validate({**base, "duration": bad})
