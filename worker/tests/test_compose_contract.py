"""구성표 검사(llm/compose.py)의 경계값이 계약 스키마(docs/spec/job-results.schema.json)와 같은지 본다.

작업자는 백엔드를 import하지 않으므로 스키마 파일을 직접 읽고, pydantic이 만든 JSON Schema와 키워드별로 비교한다.
"""

import json
from pathlib import Path

import pytest

from llm import compose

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
                                         ("end_card_text", compose.EndCardText)])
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
