"""studio.variants·studio.gen.scene: 가짜 FLUX·가짜 FFmpeg·가짜 구성표로 돈다(GPU·claude를 부르지 않는다)."""

import contextlib
import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from studio import variants
from studio.gen import scene
from studio.matrix import sample
from studio.rights import AD_BADGE, AI_BADGE, VIRTUAL_BADGE
from studio.schema import PLANS, Plan, plan_values
from studio.tests.test_schema import PLAN

LIB = variants.load_library()
V2_META = {"prompt_ref": "plan@v2", "attempts": 1, "created_at": "2026-12-17T19:00:00+09:00", "inputs": []}  # 사진 한 장 조건


def nolock():
    return contextlib.nullcontext()


def fake_run(calls):
    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[0] == "ffmpeg":
            if cmd[-1] != "-":  # 소리 크기 재기(효과음 섞기 첫 단계)는 파일을 쓰지 않는다
                Path(cmd[-1]).write_bytes(b"mp4")
        else:  # FLUX: spec의 프롬프트 수만큼 사진
            spec, folder = Path(cmd[2]), Path(cmd[3])
            for n in range(1, len(json.loads(spec.read_text())["prompts"]) + 1):
                Image.new("RGB", (768, 1024), (120, 140, 160)).save(folder / f"shot-{n}.png")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return run


def test_library_is_virtual_and_fits_matrix():
    assert LIB["character"] == []  # 2D 전까지 사람 없는 구성
    rows = sample({k: [x["id"] for x in LIB[k]] for k in ("character", "product", "background")}, 30)
    assert len({variants.row_id(r) for r in rows}) == 30
    assert all("가상" in p["desc"] for p in LIB["product"])


def test_place_box_inside_and_pasted():
    product = Image.new("RGBA", (200, 400), (255, 0, 0, 255))
    bg = Image.new("RGB", (768, 1024), (0, 0, 255))
    for view in range(3):
        img, (x, y, w, h) = scene.place(product, bg, view)
        assert 0.125 <= x and x + w <= 0.875 and y + h <= 1.0  # 9:16 가운데 자르기 안
        cx, cy = round((x + w / 2) * 768), round((y + h / 2) * 1024)
        assert img.getpixel((cx, cy)) == (255, 0, 0)


def test_ground_shadow_sits_under_product_bottom():
    """접지 그림자는 상품 바닥선 아래에, 바닥 폭과 가운데에 맞춰 붙는다(위로 번져 오르지 않는다)."""
    product = Image.new("RGBA", (200, 400), (0, 0, 0, 0))
    product.paste((255, 0, 0, 255), (60, 0, 140, 400))  # 가운데 80px 폭 기둥: 바닥선 y=400, 바닥 x 60~140
    layer = np.asarray(scene.ground_shadow(product.getchannel("A"), 100, 50, (768, 1024)), dtype=float)
    rows, cols = np.flatnonzero(layer.any(axis=1)), np.flatnonzero(layer.any(axis=0))
    floor = 50 + 400
    assert rows[0] >= floor - round(80 * 0.04) - 1  # 바닥선 조금 위부터만
    beside = layer[:floor].copy()
    beside[50:floor, 160:240] = 0  # 상품(x 160~240)에 가려지는 곳은 빼고
    assert beside.sum() < 0.05 * layer[floor:].sum()  # 보이는 그림자는 거의 다 바닥 아래
    assert abs((cols[0] + cols[-1]) / 2 - (100 + 100)) <= 1  # 바닥 가운데
    assert cols[-1] - cols[0] < 80 * 2  # 바닥 폭에 맞춘 크기(상품 그림 폭 200이 아니라)
    assert layer[floor + 1, 200] > layer[floor + 1, 200 - 50] > layer[floor + 1, 200 - 90]  # 가운데가 가장 짙다
    assert scene.ground_shadow(Image.new("L", (10, 10), 0), 0, 0, (20, 20)).getbbox() is None

    bg = Image.new("RGB", (768, 1024), (200, 200, 200))  # 붙인 장면: 바닥 바로 아래만 어두워진다
    img, (x, y, w, h) = scene.place(product, bg, 0)
    gray = np.asarray(img.convert("L"), dtype=float)
    left, width, bottom = round(x * 768), round(w * 768), round((y + h) * 1024)
    assert gray[bottom + 1, left:left + width].mean() < 150
    assert gray[bottom - round(0.1 * h * 1024), left - width] == 200  # 상품 옆 위쪽은 그대로
    assert gray[bottom + 1, left - 2 * width] == 200  # 바닥 폭 밖 멀리도 그대로


def test_disclosure_by_payment():
    # 대가 없는 가상 상품(기본): "AI 생성 · 가상 상품"만, 광고 없음
    ad, virtual, badge, first = variants.disclosure({})
    assert (ad, virtual, badge) == (False, True, f"{AI_BADGE} · {VIRTUAL_BADGE}")
    assert AI_BADGE in first and VIRTUAL_BADGE in first and AD_BADGE not in first
    assert variants.BADGE["text"] == badge
    # 실제 광고주 영상(대가 있음)
    ad, _, badge, first = variants.disclosure({"ad": True, "virtual": False})
    assert ad and badge == f"{AD_BADGE} · {AI_BADGE}" and "AI" in first and AD_BADGE in first
    with pytest.raises(ValueError):
        variants.disclosure({"virtual": False})
    assert not any("ad" in p for p in LIB["product"])  # 가상 상품 후보는 모두 대가 없음


def test_make_variant(tmp_path, monkeypatch):
    root = tmp_path / "root"
    monkeypatch.setattr(variants, "ROOT", root)
    (root / "p").mkdir(parents=True)
    Image.new("RGB", (768, 1024), "white").save(root / "p" / "p-mug.png")
    Image.new("RGBA", (100, 200), (200, 180, 150, 255)).save(root / "p" / "p-mug-cut.png")
    products = {"p-mug": {"photo": "p/p-mug.png", "cut": "p/p-mug-cut.png", "box": [0.3, 0.2, 0.4, 0.6], "sha256": "x"}}
    sb = {"hook_title": "아침에 이 잔 어때요?", "music": "calm", "end_card": {"title": "포근담", "cta": "지금"},
          "scenes": [{"photo": n, "seconds": 2.0, "caption": f"장면 {n}이에요", "caption_at": "bottom", "motion": "zoom_in"}
                     for n in (1, 2, 3, 4)]}
    seen = {}

    def compose(prompt, photos, **kw):
        seen["prompt"], seen["photos"], seen["auth"], seen["style"] = prompt, photos, kw["auth"], kw["style"]
        return json.loads(json.dumps(sb))

    monkeypatch.setattr("llm.compose.compose_storyboard", compose)
    calls = []
    folder = tmp_path / "out" / "p-mug__bg-cafe"
    timing = variants.make_variant({"product": "p-mug", "background": "bg-cafe"}, LIB, products, folder,
                                   run=fake_run(calls), lock=nolock, voice_loader=lambda: None)
    assert seen["auth"] == "login" and len(seen["photos"]) == 4 and "가상 상품" in seen["prompt"]
    assert seen["style"].startswith("문장 규칙")  # 우리 릴스 문장 규칙을 덧붙인다
    # FLUX, 렌더(음성만), 효과음 섞기 두 번(재기, 쓰기). 배경음악 곡은 넣지 않는다
    assert len(calls) == 4 and [c[0] for c in calls][1:] == ["ffmpeg"] * 3
    assert not any(str(a).endswith(".mp3") for c in calls for a in c)
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    assert meta["storyboard"]["end_card"]["cta"] == variants.END_CTA
    assert meta["audio"]["music"] is False and meta["audio"]["voice"] is None  # 음성 모델 없이 만든 편
    assert meta["audio"]["sfx"][0]["name"] == "pop"
    badge = meta["disclosure"]["badges"][0]
    assert badge["start"] == 0.0 and badge["end"] == meta["duration"]
    assert {r["kind"] for r in meta["rights"]} == {"background", "generated", "product_photo"}
    assert not any(r["contains_person"] or r["real_brand"] for r in meta["rights"])
    assert badge["text"] == variants.BADGE["text"] and meta["disclosure"]["ad"] is False
    assert meta["disclosure"]["needs_review"] == []
    made = [r for r in meta["rights"] if r["kind"] != "product_photo"]
    assert [r["prompt_ref"] for r in made] == [f"bg/spec.json#{k}" for k in range(3)] * 2
    assert all(r["model"] == variants.IMAGE_MODEL and r["source"] for r in made)
    lines = (folder / "caption.txt").read_text(encoding="utf-8").splitlines()
    assert lines[0] == variants.VIRTUAL_CAPTION and "광고" not in "".join(lines) and "🎵" not in "".join(lines)
    manifest = json.loads((folder / "variant.json").read_text(encoding="utf-8"))
    assert manifest["characters"] == [] and len(manifest["shots"]) == 3
    assert all((folder / s["image"]).is_file() for s in manifest["shots"])
    assert timing["lock_wait_seconds"] == 0.0
    assert set(timing) >= {"lock_wait_seconds", "flux_seconds", "compose_seconds", "render_seconds", "total_seconds"}


def test_lock_held_for_whole_variant(tmp_path, monkeypatch):
    events = []

    @contextlib.contextmanager
    def lock():
        events.append("잡음")
        yield
        events.append("놓음")

    monkeypatch.setattr(variants, "_make", lambda *a, **kw: events.append("만듦") or {"total_seconds": 1.0})
    variants.make_variant({}, LIB, {}, tmp_path, lock=lock)
    assert events == ["잡음", "만듦", "놓음"]


def test_batch_stops_before_until_and_counts(tmp_path):
    clock = [datetime(2026, 12, 17, 1, 0).astimezone()]
    rows = [{"product": f"p{i}", "background": "b"} for i in range(10)]

    def maker(row, *a, **kw):
        if row["product"] == "p1":
            raise RuntimeError("GPU 잠금을 못 잡음")
        clock[0] += timedelta(minutes=50)
        return {"total_seconds": 3000.0, "lock_wait_seconds": 600.0}

    s = variants.batch(rows, LIB, {}, tmp_path / "b", datetime(2026, 12, 17, 4, 0).astimezone(), now=lambda: clock[0],
                       maker=maker)
    # 01:00 p0(→01:50), p1 실패, 01:50 p2(→02:40), 02:40 p3(→03:30), 03:30에는 50분 걸릴 편을 시작하지 않는다
    assert s["done"] == 3 and s["failed"] == 1 and len(s["pieces"]) == 4
    assert s["lock_wait_seconds"] == 1800.0
    assert json.loads((tmp_path / "b" / "batch.json").read_text())["done"] == 3


def test_throughput():
    assert variants.throughput(20, 6 * 3600 + 600, 600) == 20.0
    assert variants.throughput(0, 100, 0) == 0.0


def test_claude_counter():
    out = '{"type":"system"}\n{"type":"result","total_cost_usd":0.0123}\n'
    c = variants.Claude(lambda *a, **k: subprocess.CompletedProcess(a, 0, out, ""))
    c(["claude"]), c(["claude"])
    assert c.calls == 2 and c.cost == pytest.approx(0.0246)


def test_unrecorded():
    products = {"a": {"photo": "x.png", "sha256": "1"}, "b": {"photo": "y.png", "sha256": "2"}}
    manifest = [{"path": "x.png", "sha256": "1"}, {"path": "y.png", "sha256": "9"}]
    assert variants.unrecorded(products, manifest) == ["y.png"]


def _plan_file(folder: Path, data: dict = PLAN, name: str | None = None) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    pid = name or data["concept"]["id"]
    (folder / f"{pid}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return pid


def _one_variant(tmp_path, monkeypatch, **kw) -> tuple[dict, dict]:
    """가짜 FLUX·FFmpeg·구성표로 한 편을 만들고 (구성표 입력, meta)를 돌려준다."""
    root = tmp_path / "root"
    monkeypatch.setattr(variants, "ROOT", root)
    (root / "p").mkdir(parents=True)
    Image.new("RGB", (768, 1024), "white").save(root / "p" / "p-mug.png")
    Image.new("RGBA", (100, 200), (200, 180, 150, 255)).save(root / "p" / "p-mug-cut.png")
    products = {"p-mug": {"photo": "p/p-mug.png", "cut": "p/p-mug-cut.png", "box": [0.3, 0.2, 0.4, 0.6], "sha256": "x"}}
    sb = {"hook_title": "아침에 이 잔 어때요?", "music": "calm", "end_card": {"title": "포근담", "cta": "지금"},
          "scenes": [{"photo": n, "seconds": 2.0, "caption": f"장면 {n}이에요", "caption_at": "bottom", "motion": "zoom_in"}
                     for n in (1, 2, 3, 4)]}
    seen = {}

    def compose(prompt, photos, **_):
        seen["prompt"] = prompt
        return json.loads(json.dumps(sb))

    monkeypatch.setattr("llm.compose.compose_storyboard", compose)
    folder = tmp_path / "out" / "p-mug__bg-cafe"
    variants.make_variant({"product": "p-mug", "background": "bg-cafe"}, LIB, products, folder, run=fake_run([]),
                          lock=nolock, voice_loader=lambda: None, **kw)
    return seen, json.loads((folder / "meta.json").read_text(encoding="utf-8"))


def test_plan_links_meta_and_feeds_compose(tmp_path, monkeypatch):
    plan = variants.load_plan(_plan_file(tmp_path / "plans"), tmp_path / "plans")
    seen, meta = _one_variant(tmp_path, monkeypatch, plan=plan)
    c = PLAN["concept"]
    assert meta["plan_id"] == c["id"]
    assert meta["tags"] == {"hook": c["hook"], "format": c["format"], "cta": c["cta"]}
    assert all(meta["tags"][k] in plan_values(k) for k in meta["tags"])  # loop_check 분자 조건(나)와 같은 값 범위
    assert c["angle"] in seen["prompt"] and "이 초록색, 진짜 말차야?" in seen["prompt"]  # 훅 대사(beat hook)
    assert "가상 상품" in seen["prompt"]


def test_no_plan_keeps_meta_without_link(tmp_path, monkeypatch):
    seen, meta = _one_variant(tmp_path, monkeypatch)
    assert "plan_id" not in meta and "tags" not in meta
    assert "기획" not in seen["prompt"]


def test_scene_rule_in_compose_prompt(tmp_path, monkeypatch):
    """장면 글은 사진에 보이는 것만(codex 지적: "솔숲 탁자"라는데 화면에 솔숲이 분명하지 않았다). 기획이 있든 없든 넣는다."""
    seen, _ = _one_variant(tmp_path, monkeypatch)
    assert "장면 사진에 실제로 보이는 것만 말한다" in seen["prompt"] and "배경을 사진보다 넓게 설명하지 않는다" in seen["prompt"]
    plan = variants.load_plan(_plan_file(tmp_path / "plans"), tmp_path / "plans")
    seen, _ = _one_variant(tmp_path / "p", monkeypatch, plan=plan)
    assert variants.SCENE_RULE in seen["prompt"]


def test_hook_line_falls_back_to_first_line():
    data = json.loads(json.dumps(PLAN))
    data["script"]["lines"][0]["beat"] = "context"
    assert variants.hook_line(Plan.model_validate(data)) == data["script"]["lines"][0]["text"]


def test_load_plan_rejects_name_mismatch_and_bad_schema(tmp_path):
    _plan_file(tmp_path, name="c-other")
    with pytest.raises(ValueError, match="concept.id"):
        variants.load_plan("c-other", tmp_path)
    bad = json.loads(json.dumps(PLAN))
    bad["concept"]["hook"] = "unclear"  # 태깅 전용 값은 기획에 못 쓴다
    _plan_file(tmp_path, bad)
    with pytest.raises(ValueError):
        variants.load_plan(PLAN["concept"]["id"], tmp_path)
    with pytest.raises(ValueError):
        variants.load_plan("../x", tmp_path)


def test_batch_records_plan_id(tmp_path):
    plan = Plan.model_validate(PLAN)
    got = []
    s = variants.batch([{"product": "p0", "background": "b"}], LIB, {}, tmp_path / "b",
                       datetime(2026, 12, 17, 6, 0).astimezone(), now=lambda: datetime(2026, 12, 17, 1, 0).astimezone(),
                       maker=lambda row, *a, **kw: got.append(kw["plan"]) or {"total_seconds": 1.0},
                       plans={"p0__b": plan})
    assert got == [plan] and s["plan_id"] == PLAN["concept"]["id"]
    assert s["pieces"][0]["plan_id"] == PLAN["concept"]["id"]


def test_run_stops_without_voice_model(tmp_path, monkeypatch, capsys):
    """음성 없이 만든 편은 장면 길이를 음성에 맞추지 못해 20초를 넘었다(20261216-0416 3편, 3A D8)."""
    (tmp_path / "products").mkdir()
    (tmp_path / "products" / "products.json").write_text('{"products": {}}', encoding="utf-8")
    monkeypatch.setattr(variants, "voice_ready", lambda: False)
    monkeypatch.setattr(variants, "batch", lambda *a, **k: pytest.fail("만들면 안 된다"))
    assert variants.main(["run", "--n", "1", "--out", str(tmp_path)]) == 1
    assert "음성 모델" in capsys.readouterr().err


def test_next_plan_picks_least_used_then_id(tmp_path):
    plans, out = tmp_path / "plans", tmp_path / "out"
    for pid in ("c-b", "c-a", "c-c"):
        _plan_file(plans, name=pid)
    (plans / "runs.jsonl").write_text("{}\n", encoding="utf-8")  # 기획이 아닌 파일은 세지 않는다
    assert variants.next_plan(plans, out) == "c-a"  # 배치가 없으면 id 순 첫째
    for name, pid in (("20261217-0100", "c-a"), ("20261218-0100", "c-b"), ("20261219-0100", "c-a"),
                      ("20261220-0100", None)):
        (out / name).mkdir(parents=True)
        (out / name / "batch.json").write_text(json.dumps({"plan_id": pid} if pid else {}), encoding="utf-8")
    (out / "products").mkdir()  # 배치가 아닌 폴더
    assert variants.next_plan(plans, out) == "c-c"
    (out / "20261221-0100").mkdir()
    (out / "20261221-0100" / "batch.json").write_text(json.dumps({"plan_id": "c-c"}), encoding="utf-8")
    assert variants.next_plan(plans, out) == "c-b"  # c-b·c-c 한 번씩, id 순
    assert variants.next_plan(tmp_path / "none", out) is None


def _ready_run(tmp_path, monkeypatch, plans: Path) -> list:
    """rights·음성 확인을 지나게 하고 batch를 가짜로 바꿔 받은 기획을 모은다."""
    (tmp_path / "products").mkdir()
    (tmp_path / "products" / "products.json").write_text('{"products": {}}', encoding="utf-8")
    monkeypatch.setattr(variants, "voice_ready", lambda: True)
    monkeypatch.setattr(variants, "PLANS", plans)
    got = []

    def fake_batch(rows, library, products, dest, until, **kw):
        got.append({"rows": rows, **kw})
        return {"done": 1}

    monkeypatch.setattr(variants, "batch", fake_batch)
    return got


def _cat_plan(folder: Path, pid: str, category: str, name: str = "상품") -> str:
    data = json.loads(json.dumps(PLAN))
    data["concept"]["id"], data["concept"]["product"]["category"] = pid, category
    data["concept"]["format"] = "product_showcase"  # 사진 한 장으로 보여 줄 수 있는 포맷(PLAN은 comparison_test)
    data["meta"] = V2_META
    data["concept"]["product"]["name"] = name
    data["script"]["concept_id"] = data["storyboard"]["concept_id"] = pid
    return _plan_file(folder, data)


def test_run_plan_next_uses_picked_plan(tmp_path, monkeypatch):
    got = _ready_run(tmp_path, monkeypatch, tmp_path / "plans")
    pid = _cat_plan(tmp_path / "plans", "c-beauty", "화장품/미용")
    assert variants.main(["run", "--n", "1", "--out", str(tmp_path), "--plan", "next",
                          "--devlog-out", str(tmp_path / "devlog")]) == 0
    [call] = got
    assert [p.concept.id for p in call["plans"].values()] == [pid]


def test_match_plans_keeps_serum_away_from_knit_brush():
    """2026-12-17 견본: 세럼(화장품/미용)에 니트 보풀 브러시 기획(패션의류)이 붙어 훅과 화면이 어긋났다."""
    knit_data, beauty_data = json.loads(json.dumps(PLAN)), json.loads(json.dumps(PLAN))
    knit_data["concept"]["product"] = {"name": "결고운 니트 정돈 브러시", "category": "패션의류", "asset_ids": []}
    beauty_data["concept"]["product"] = {"name": "모레결 수분 젤크림", "category": "화장품/미용", "asset_ids": []}
    knit_data["concept"]["format"] = beauty_data["concept"]["format"] = "how_to"
    knit_data["meta"] = beauty_data["meta"] = V2_META
    knit, beauty = Plan.model_validate(knit_data), Plan.model_validate(beauty_data)
    matched, skipped = variants.match_plans(LIB, {"c-knit": knit, "c-beauty": beauty})
    assert matched == {"p-serum": ["c-beauty"]}
    assert {s["product"] for s in skipped} == {p["id"] for p in LIB["product"]} - {"p-serum"}
    assert all(s["reason"] for s in skipped)
    matched, skipped = variants.match_plans(LIB, {"c-knit": knit})
    assert "p-serum" not in matched and "p-serum" in {s["product"] for s in skipped}
    no_cat = {"product": [{"id": "p-x"}]}  # 카테고리가 없는 상품은 아무 기획도 붙이지 않는다
    assert variants.match_plans(no_cat, {"c-beauty": beauty}) == ({}, [
        {"product": "p-x", "category": None, "reason": "카테고리가 같고 사진 한 장으로 보여 줄 수 있는 기획이 없다", "plans": ["화장품/미용"]}])


def test_match_plans_prefers_plan_word_within_category():
    def plan(name, category="생활/건강", hook="question", fmt="product_showcase"):
        data = json.loads(json.dumps(PLAN))
        data["concept"]["product"] = {"name": name, "category": category, "asset_ids": []}
        data["concept"]["hook"], data["concept"]["format"] = hook, fmt
        data["meta"] = V2_META
        return Plan.model_validate(data)

    plans = {"c-mug": plan("물결 도자기 머그컵"), "c-tumbler": plan("스테인리스 텀블러"), "c-misc": plan("욕실 수건")}
    matched, _ = variants.match_plans(LIB, plans)
    assert matched["p-mug"] == ["c-mug"] and matched["p-tumbler"] == ["c-tumbler"]
    matched, _ = variants.match_plans(LIB, {"c-misc": plans["c-misc"]})  # 이름이 맞는 기획이 없으면 같은 분류 전부
    assert matched["p-mug"] == ["c-misc"] and matched["p-tumbler"] == ["c-misc"]


def test_match_plans_drops_plans_one_photo_cannot_show():
    """개봉기·하울·나란히 비교처럼 상품 사진 한 장과 배경으로 보여 줄 수 없는 기획은 변형에 붙이지 않는다."""
    def plan(hook, fmt, name="스테인리스 텀블러"):
        data = json.loads(json.dumps(PLAN))
        data["concept"]["product"] = {"name": name, "category": "생활/건강", "asset_ids": []}
        data["concept"]["hook"], data["concept"]["format"] = hook, fmt
        data["meta"] = V2_META
        return Plan.model_validate(data)

    plans = {"c-haul": plan("curiosity_gap", "haul", "스테인리스 텀블러 4종 세트"),
             "c-unbox": plan("unboxing_open", "unboxing", "물결 도자기 머그컵"),
             "c-vs": plan("comparison", "comparison_test"), "c-list": plan("number_list", "review_list"),
             "c-ba": plan("result_first", "before_after"), "c-ok": plan("curiosity_gap", "how_to")}
    matched, skipped = variants.match_plans(LIB, plans)
    assert matched["p-tumbler"] == ["c-ok"] and matched["p-mug"] == ["c-ok"]  # 머그는 개봉기만 이름이 맞아 같은 분류로
    matched, skipped = variants.match_plans(LIB, {k: v for k, v in plans.items() if k != "c-ok"})
    assert "p-tumbler" not in matched and "p-mug" not in matched
    assert {"p-tumbler", "p-mug"} <= {s["product"] for s in skipped}


def test_photo_plan_needs_v2_and_no_words_against_the_photo():
    """QA(2026-12-17): v1 how_to 기획(파우치 세 칸에 케이블·영수증, 불 켠 향초)이 변형에 붙었다. v2 조건으로 만든 기획만,
    기준 사진과 어긋나는 말(상품 plan_avoid)이 없는 것만 쓴다."""
    candle = next(p for p in LIB["product"] if p["id"] == "p-candle")
    assert "unlit" in candle["prompt"] and "불꽃" in candle["plan_avoid"]

    def plan(lines, meta=V2_META, angle="선반 위 향초 하나로 연말 분위기"):
        data = json.loads(json.dumps(PLAN))
        data["concept"].update({"format": "product_showcase", "angle": angle,
                                "product": {"name": "온결담 유리 향초", "category": "가구/인테리어", "asset_ids": []}})
        data["script"]["lines"] = [{"beat": "hook", "text": lines[0], "seconds": 2.0},
                                   *({"beat": "demo", "text": t, "seconds": 3.0} for t in lines[1:-1]),
                                   {"beat": "cta", "text": lines[-1], "seconds": 3.0}]
        if meta:
            data["meta"] = meta
        return Plan.model_validate(data)

    ok = ["연말 선반에 자꾸 보이는 그 향초", "원목 선반 위에 하나만 올려도", "온결담, 검색해 보세요"]
    assert variants.photo_plan(plan(ok), candle)
    assert not variants.photo_plan(plan(ok, meta=None), candle)  # 생성 기록이 없으면 v1로 본다
    assert not variants.photo_plan(plan(ok, meta=V2_META | {"prompt_ref": "plan@v1"}), candle)
    assert not variants.photo_plan(plan([ok[0], "셋째, 불 켜고 조명은 낮추기", ok[-1]]), candle)  # 불 켜지 않은 사진
    assert not variants.photo_plan(plan(ok, angle="촛불이 번지는 테이블"), candle)
    assert variants.photo_plan(plan([ok[0], "셋째, 불 켜고 조명은 낮추기", ok[-1]]), {"id": "p-x"})  # 금지어 없는 상품


def test_run_plan_next_only_category_plans_and_records_skipped(tmp_path, monkeypatch):
    plans = tmp_path / "plans"
    got = _ready_run(tmp_path, monkeypatch, plans)
    _cat_plan(plans, "c-a-knit", "패션의류", "니트 정돈 브러시")  # id 순 첫째이고 한 번도 안 쓰였지만 세럼에 붙으면 안 된다
    _cat_plan(plans, "c-b-beauty", "화장품/미용")
    _cat_plan(plans, "c-c-beauty", "화장품/미용")
    assert variants.main(["run", "--n", "4", "--out", str(tmp_path), "--plan", "next",
                          "--devlog-out", str(tmp_path / "devlog")]) == 0
    [call] = got
    assert {r["product"] for r in call["rows"]} == {"p-serum"} and len(call["rows"]) == 4
    assert sorted(p.concept.id for p in call["plans"].values()) == ["c-b-beauty"] * 2 + ["c-c-beauty"] * 2  # 번갈아
    assert set(call["plans"]) == {variants.row_id(r) for r in call["rows"]}
    assert {s["product"] for s in call["skipped"]} == {"p-mug", "p-candle", "p-tumbler", "p-pouch"}


def test_run_without_category_plan_stops(tmp_path, monkeypatch, capsys):
    plans = tmp_path / "plans"
    got = _ready_run(tmp_path, monkeypatch, plans)
    pid = _cat_plan(plans, "c-knit", "패션의류", "니트 정돈 브러시")
    for plan in ("next", pid):
        assert variants.main(["run", "--n", "2", "--out", str(tmp_path), "--plan", plan,
                              "--devlog-out", str(tmp_path / "devlog")]) == 1
    assert got == [] and "카테고리가 맞는 기획" in capsys.readouterr().err


def test_next_plan_counts_pieces_and_taken(tmp_path):
    plans, out = tmp_path / "plans", tmp_path / "out"
    for pid in ("c-a", "c-b"):
        _plan_file(plans, name=pid)
    (out / "20261222-0100").mkdir(parents=True)
    (out / "20261222-0100" / "batch.json").write_text(json.dumps(
        {"plan_id": "c-a", "pieces": [{"plan_id": "c-a"}, {"plan_id": "c-a"}, {"id": "x"}]}), encoding="utf-8")
    assert variants.plan_uses(out)["c-a"] == 2  # 편별로 세고 배치 plan_id는 겹쳐 세지 않는다
    assert variants.next_plan(plans, out) == "c-b"
    assert variants.next_plan(plans, out, taken=variants.Counter({"c-b": 3})) == "c-a"
    assert variants.next_plan(plans, out, ids=["c-a"]) == "c-a"


def test_run_plan_next_without_plans_stops(tmp_path, monkeypatch, capsys):
    got = _ready_run(tmp_path, monkeypatch, tmp_path / "plans")
    assert variants.main(["run", "--n", "1", "--out", str(tmp_path), "--plan", "next",
                          "--devlog-out", str(tmp_path / "devlog")]) == 1
    assert got == [] and "기획 파일이 없다" in capsys.readouterr().err


def _devlog_out(base: Path, queued=(), failed=(), posted=(), published=(), gate_failed=()) -> Path:
    """가짜 devlog/out: 대기열 항목(meta.json), 실패 항목, posts.json, beforeafter/*/published.json, gate.jsonl."""
    for folder, rid in [*((base / "queue" / f"var-{r}-b", r) for r in queued),
                        *((base / "queue" / "failed" / f"var-{r}-b", r) for r in failed),
                        *((base / "beforeafter" / f"2026-12-2{k}", r) for k, r in enumerate(published))]:
        folder.mkdir(parents=True)
        name = "published.json" if folder.parent.name == "beforeafter" else "meta.json"
        (folder / name).write_text(json.dumps({"source": f"var-{rid}", "short_id": "b", "made_at": "t"}), encoding="utf-8")
        if name == "meta.json":
            (folder / "reel.mp4").write_bytes(b"x")
            (folder / "caption.txt").write_text("c", encoding="utf-8")
    base.mkdir(parents=True, exist_ok=True)
    posts = [{"source": f"var-{r}"} for r in posted] + [{"source": "ba-x"}, {"kind": "devlog"}]
    (base / "posts.json").write_text(json.dumps(posts), encoding="utf-8")
    gate = [{"batch": "b", "row": r, "source": f"var-{r}", "pass": False} for r in gate_failed]
    gate.append({"batch": "b", "row": "p-ok__bg-ok", "source": "var-p-ok__bg-ok", "pass": True})
    (base / "gate.jsonl").write_text("".join(json.dumps(g) + "\n" for g in gate) + "not json\n", encoding="utf-8")
    return base


def test_used_rows_reads_queue_and_posts_like_variantqueue(tmp_path):
    base = _devlog_out(tmp_path, queued=["p-a__bg-a"], failed=["p-f__bg-f"], posted=["p-b__bg-b"],
                       published=["p-c__bg-c"], gate_failed=["p-g__bg-g"])
    for name, meta in [("promo-x-1", '{"source": "promo-x", "short_id": "1", "made_at": "t"}'),
                       ("var-broken-1", "{not json"), ("var-list-1", '["var-l"]'), ("var-nokey-1", '{"source": "var-k"}')]:
        (base / "queue" / name).mkdir()
        for f, text in (("reel.mp4", "x"), ("caption.txt", "c"), ("meta.json", meta)):
            (base / "queue" / name / f).write_text(text, encoding="utf-8")
    (base / "queue" / "var-half-1").mkdir()  # 덜 쓴 항목(meta.json만)
    (base / "queue" / "var-half-1" / "meta.json").write_text('{"source": "var-h", "short_id": "1", "made_at": "t"}',
                                                            encoding="utf-8")
    # 실패해 옮긴 항목은 variantqueue처럼 세지 않는다(다시 만들어 넣을 수 있다)
    # 검사 실패 기록(gate.jsonl pass 거짓)은 센다. 통과 기록만 있는 행은 대기열·게시 기록으로만 판단한다
    assert variants.used_rows(base) == {"p-a__bg-a", "p-b__bg-b", "p-c__bg-c", "p-g__bg-g"}
    assert variants.used_rows(tmp_path / "none") == set()


def test_new_rows_skips_used_and_keeps_order():
    candidates = {k: [x["id"] for x in LIB[k]] for k in ("character", "product", "background")}
    every = sample(candidates, 30, 0)
    assert variants.new_rows(candidates, 2, 0, set()) == every[:2]
    used = {variants.row_id(r) for r in every[:3]}
    assert variants.new_rows(candidates, 2, 0, used) == every[3:5]
    assert variants.new_rows(candidates, 2, 0, {variants.row_id(r) for r in every[:29]}) == every[29:]
    assert variants.new_rows(candidates, 2, 0, {variants.row_id(r) for r in every}) == []


def test_run_passes_only_new_rows(tmp_path, monkeypatch):
    _ready_run(tmp_path, monkeypatch, tmp_path / "plans")
    rows = []
    monkeypatch.setattr(variants, "batch", lambda r, *a, **k: rows.extend(r) or {"done": 1})
    candidates = {k: [x["id"] for x in LIB[k]] for k in ("character", "product", "background")}
    every = sample(candidates, 30, 0)
    base = _devlog_out(tmp_path / "devlog", queued=[variants.row_id(every[0])], posted=[variants.row_id(every[1])],
                       gate_failed=[variants.row_id(every[2])])
    assert variants.main(["run", "--n", "2", "--out", str(tmp_path), "--devlog-out", str(base)]) == 0
    assert rows == every[3:5]


def test_run_without_new_rows_ends_zero_and_makes_nothing(tmp_path, monkeypatch, capsys):
    got = _ready_run(tmp_path, monkeypatch, tmp_path / "plans")
    _cat_plan(tmp_path / "plans", "c-beauty", "화장품/미용")
    candidates = {k: [x["id"] for x in LIB[k]] for k in ("character", "product", "background")}
    base = _devlog_out(tmp_path / "devlog", posted=[variants.row_id(r) for r in sample(candidates, 30, 0)])
    assert variants.main(["run", "--n", "2", "--out", str(tmp_path), "--plan", "next", "--devlog-out", str(base)]) == 0
    assert got == [] and "새 조합 없음" in capsys.readouterr().out


def test_voice_ready_needs_every_file(tmp_path, monkeypatch):
    """폴더를 주면 그 폴더의 선택 엔진 파일이 다 있어야 한다(Qwen은 전용 venv python까지)."""
    from tts import qwen
    from tts.voice import ENGINE, REEL_STYLE, model_files

    monkeypatch.setattr(qwen, "PYTHON", tmp_path / "python")
    assert not variants.voice_ready(tmp_path)
    for name in model_files(REEL_STYLE):  # 릴스 목소리 파일까지
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(b"")
    if ENGINE == "qwen":
        assert not variants.voice_ready(tmp_path)  # 모델만 있고 venv가 없다
        (tmp_path / "python").write_bytes(b"")
    assert variants.voice_ready(tmp_path)


def test_voice_ready_uses_supertonic_when_qwen_missing(tmp_path, monkeypatch):
    """기본 폴더에서 Qwen이 준비되지 않았으면 대체 Supertonic 릴스 목소리 파일로 판단한다."""
    from tts import qwen, voice

    monkeypatch.setattr(voice, "ENGINE", "qwen")
    monkeypatch.setattr(qwen, "MODEL_DIR", tmp_path / "qwen")
    monkeypatch.setattr(voice, "SUPERTONIC_DIR", tmp_path / "supertonic")
    assert not variants.voice_ready()
    for name in voice.model_files("M1", "supertonic"):
        (tmp_path / "supertonic" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "supertonic" / name).write_bytes(b"")
    assert variants.voice_ready()


def test_tag_line_keeps_virtual_and_ai_tags():
    assert variants.TAGS.split()[:2] == ["#가상상품", "#AI생성"]


@pytest.mark.parametrize("path", sorted(PLANS.glob("*.json")), ids=lambda p: p.stem)
def test_committed_plans_pass_schema(path):
    """studio/library/plans/에 커밋한 기획은 모두 스키마를 통과하고 파일 이름이 concept.id다."""
    assert variants.load_plan(path.stem).concept.id == path.stem
