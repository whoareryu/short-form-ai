"""변형 영상 밤 배치(로드맵 2B, 지표 `variant_throughput`): 교체 행렬(2A)의 행마다 FLUX 배경에 가상 상품 사진을
붙인 장면 사진을 만들고, 사진 홍보 영상 렌더(worker/render/promo.py, still_motion)로 한 편씩 만든다.

    worker/.venv/bin/python -m studio.variants prepare [--library studio/library/variants.json] [--out DIR]
    worker/.venv/bin/python -m studio.variants run --n 30 [--seed 0] [--plan ID|next] [--start-at 01:00] [--until 07:00] [--out DIR]
        [--devlog-out devlog/out]

- prepare: 가상 상품 기준 사진(흰 배경)을 FLUX로 만들고 BiRefNet(2C)으로 잘라 둔다(<out>/products/). 기준 사진은
  studio/rights.json에 적은 뒤에 run을 돌린다(적지 않았으면 run이 멈춘다).
- run: 후보(캐릭터는 2D 전까지 없음)로 studio.matrix 행 N개를 뽑아 한 편씩 만든다. 편마다 GPU 잠금
  (runner.gpu_lock.gpu_lock_wait)을 잡고 끝나면 놓는다(운영 작업자가 편 사이에 끼어든다).
  --until 시각까지 끝내지 못할 편은 시작하지 않는다(가장 오래 걸린 편 기준). 장면 구성표는 claude -p(구독 로그인,
  devlog 가상 상품 릴스와 같은 compose_storyboard, 문장 규칙 studio/wording.py)가 쓰고 호출 수·비용을 남긴다. 음성
  모델(기본 Qwen worker/assets/models/qwen3-tts와 전용 venv, 없으면 Supertonic, tts.voice.available_engine)이 없으면 시작하지 않는다: 음성이
  없으면 장면 길이를 음성에 맞추지 못해 20초를 넘는다(3A D8). 배경음악은 넣지 않고 효과음만 작게 섞어 −14 LUFS로
  맞춘다(worker render.sfx, 2026-12-17 사용자 결정).
- --plan ID: 기획(studio/library/plans/<ID>.json, 1C)을 읽어 기획의 angle과 훅 대사를 구성표 입력에 넣고, 편 meta.json에
  plan_id(concept.id)와 tags(기획의 hook·format·cta)를 적는다(3B 성과 연결, docs/design/commerce-3a-posting.md).
  --plan next는 편마다 그 상품과 카테고리(상품 category = 기획 concept.product.category)가 같은 기획 가운데 지금까지
  배치(<out>/*/batch.json의 편별 plan_id, 예전 배치는 배치의 plan_id)에 가장 적게 쓰인 것을 고른다(같으면 id 순 첫째,
  3A D10). --plan ID도 카테고리가 같은 상품에만 붙인다. 맞는 기획이 없는 상품은 뽑지 않고 로그와 batch.json
  skipped_products에 남긴다(2026-12-17: 세럼에 니트 브러시 기획이 붙어 훅과 화면이 어긋났다). 기획이 하나도 없거나
  맞는 상품이 하나도 없으면 시작하지 않는다.
- 이미 devlog 대기열(queue/, failed 제외)이나 게시 기록(posts.json, beforeafter/*/published.json)에 var-<행 id>가 있는
  행, 게시 전 검사 기록(gate.jsonl)에 실패로 남은 행은 뽑지 않는다(같은 실패를 밤마다 되풀이하지 않는다). 남은 조합이
  없으면 "새 조합 없음"으로 0을 낸다.
- 결과: <out>/<배치>/<행 id>/video.mp4, meta.json(구성표·표시·권리·시간), caption.txt, variant.json(2C variant_check
  목록), batch.json(편별 시간, 잠금 대기, variant_throughput). 결과 폴더는 git 밖이고 게시하지 않는다.
- 표시(harness/checks/disclosure_check.py, `disclosure_present`): 영상 내내 왼쪽 위 배지와 캡션 첫 줄. 대가 없는 가상
  상품 예시(상품의 `ad` 기본 거짓)는 "AI 생성 · 가상 상품"만, 실제 광고주 영상(`ad` 참)만 "광고"를 더한다(2026-12-16,
  사용자). 광고 문구는 실제 광고주 영상을 만들 때 공정위 지침 원문을 사람이 확인한다(rights.NEEDS_REVIEW).
- 권리: 편마다 만든 사진은 meta.json의 rights 칸에 sha256·생성 모델·프롬프트 참조(bg/spec.json#번호)와 함께 적는다
  (harness/checks/rights_check.py가 편 폴더도 본다).
"""

import argparse
import contextlib
import hashlib
import json
import logging
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image

from studio import ROOT
from studio.gen import scene
from studio.matrix import sample
from studio.plan import ONE_PHOTO_SINCE, one_photo
from studio.rights import AD_BADGE, AD_CAPTION, AI_BADGE, NEEDS_REVIEW, VIRTUAL_BADGE, load_manifest
from studio.schema import PLANS, Plan

from studio.wording import audio_meta, compose_reel, cut_times
from render import sfx  # noqa: E402
from render.reelstyle import MARGIN, TAG_SIZE, TAG_TOP, tag_png  # noqa: E402
from render.promo import build_promo_command, narration_plan, promo_overlays, scene_frame, total_seconds  # noqa: E402
from tts.voice import available_engine, load_reel_voice  # noqa: E402

log = logging.getLogger(__name__)

LIBRARY = ROOT / "studio" / "library" / "variants.json"
OUT = ROOT / "studio" / "data" / "variants"  # git 무시
DEVLOG_OUT = ROOT / "devlog" / "out"  # 대기열·게시 기록(devlog/reelqueue.py). devlog는 import하지 않고 파일만 읽는다
VAR = "var-"  # 변형 대기열 앞머리(devlog/reelqueue.py VAR와 같다)
QUEUE_FILES = ("reel.mp4", "caption.txt", "meta.json")  # 다 쓴 대기열 항목(devlog/reelqueue.py _FILES와 같다)
QUEUE_KEYS = ("source", "short_id", "made_at")  # 대기열 meta 필수 키(devlog/reelqueue.py _KEYS와 같다)
PRODUCT_SEED = 20261216
BADGE_PLACE = {"top": TAG_TOP, "left": MARGIN, "size": TAG_SIZE}  # 왼쪽 꼬리표 열 맨 위("AI 음성"은 바로 아래)
VIRTUAL_CAPTION = f"※ {AI_BADGE} 영상 · {VIRTUAL_BADGE} 예시예요. 지어낸 브랜드이고 실제로 팔지 않아요."
AD_CAPTION_FIRST = f"{AD_CAPTION} AI로 만든 장면이 들어 있습니다."  # 실제 광고주 영상. 공정위 원문 확인 전 임시
TAGS = "#가상상품 #AI생성 #CutPick #개발일지"  # devlog 게시 고정 해시태그(devlog/hashtags.py CORE)를 포함한다(3A D4)
IMAGE_MODEL = "FLUX.1-schnell(devlog/imagegen/gen.py)"
DEFAULT_ESTIMATE = 15 * 60.0  # 첫 편 전에는 한 편을 15분으로 어림한다
END_CTA = "실제로 팔지 않는 가상 상품이에요"  # devlog 가상 상품 릴스와 같은 끝 문구
YELLOW = (0xF2, 0xC1, 0x4E)  # 배지 글자 색(devlog/frames.py와 같다)


def disclosure(product: dict) -> tuple[bool, bool, str, str]:
    """(ad, virtual, 배지 문구, 캡션 첫 줄). 상품의 ad(대가 있음)는 기본 거짓, virtual(지어낸 상품)은 기본 참."""
    ad, virtual = bool(product.get("ad", False)), bool(product.get("virtual", True))
    if not (ad or virtual):
        raise ValueError(f"{product.get('id')}: 대가 없는 실제 상품의 표시는 아직 정하지 않았다")
    text = " · ".join([AD_BADGE] * ad + [AI_BADGE] + [VIRTUAL_BADGE] * virtual)
    return ad, virtual, text, AD_CAPTION_FIRST if ad else VIRTUAL_CAPTION


BADGE = {"text": disclosure({})[2], **BADGE_PLACE}  # 대가 없는 가상 상품(기본)


def _pill(text: str, top: int, dest: Path, left: int | None = None, size: int = 30) -> Path:
    """반투명 잉크 꼬리표에 노란 한 줄(worker render.reelstyle.tag_png, devlog/promoreel.py와 같다). left가 없으면 가운데."""
    return tag_png(text, dest, top, left=left, size=size, fg=YELLOW)


def badge_png(dest: Path, spec: dict = BADGE) -> Path:
    """영상 내내 띄우는 표시 배지 PNG(1080×1920). disclosure_check가 같은 함수로 다시 그려 화소를 비교한다."""
    return _pill(spec["text"], spec["top"], dest, left=spec["left"], size=spec["size"])


def load_library(path: Path = LIBRARY) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rel(path: Path) -> str:
    path = Path(os.path.abspath(path))  # 링크(studio/data)를 따라가지 않는다
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)


def prepare(library: dict, out: Path, run=subprocess.run, lock=scene.gpu_lock, matte_loader=scene.load_matte) -> dict:
    """가상 상품 기준 사진과 잘라 낸 제품. <out>/products/products.json을 돌려준다."""
    folder = out / "products"
    products = library["product"]
    photos, wait, gen = scene.flux([p["prompt"] + scene.PRODUCT_STYLE for p in products], PRODUCT_SEED, folder, run, lock)
    matte = matte_loader()
    result = {}
    for p, photo in zip(products, photos):
        ref = photo.rename(folder / f"{p['id']}.png")
        cut, box = scene.cut(ref, matte)
        cut.save(folder / f"{p['id']}-cut.png")
        result[p["id"]] = {"photo": _rel(ref), "cut": _rel(folder / f"{p['id']}-cut.png"), "box": [round(v, 4) for v in box],
                           "sha256": _sha256(ref)}
    del matte
    record = {"products": result, "lock_wait_seconds": round(wait, 1), "flux_seconds": round(gen, 1)}
    (folder / "products.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return record


def unrecorded(products: dict, manifest: list[dict] | None = None) -> list[str]:
    """rights.json에 sha256까지 같게 적히지 않은 기준 사진."""
    records = {r.get("path"): r for r in (load_manifest() if manifest is None else manifest)}
    return [p["photo"] for p in products.values() if records.get(p["photo"], {}).get("sha256") != p["sha256"]]


def row_id(row: dict) -> str:
    return "__".join(row[k] for k in ("character", "product", "background") if k in row)


def row_seed(rid: str) -> int:
    return int(hashlib.sha256(rid.encode()).hexdigest()[:8], 16)


class Claude:
    """claude -p 실행기를 감싸 호출 수와 봉투의 total_cost_usd(구독 로그인이면 참고값)를 센다."""

    def __init__(self, run=subprocess.run):
        self.run, self.calls, self.cost = run, 0, 0.0

    def __call__(self, *args, **kwargs):
        proc = self.run(*args, **kwargs)
        self.calls += 1
        for line in reversed((proc.stdout or "").splitlines()):
            try:
                env = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(env, dict) and env.get("type") == "result":
                self.cost += float(env.get("total_cost_usd") or 0)
                break
        return proc


def load_plan(plan_id: str, folder: Path = PLANS) -> Plan:
    """기획 파일 하나(1C). 스키마(studio.schema.Plan)를 통과하고 파일 이름과 concept.id가 같아야 한다."""
    if "/" in plan_id:
        raise ValueError(f"기획 id가 이상하다: {plan_id!r}")
    plan = Plan.model_validate(json.loads((folder / f"{plan_id}.json").read_text(encoding="utf-8")))
    if plan.concept.id != plan_id:
        raise ValueError(f"기획 파일 이름({plan_id})과 concept.id({plan.concept.id})가 다르다")
    return plan


def plan_uses(out: Path = OUT) -> Counter:
    """배치(<out>/<배치>/batch.json)마다 쓰인 기획 수. 편별 plan_id가 있으면 편마다, 없으면(예전 배치) 배치 plan_id 한 번."""
    used = Counter()
    for path in out.glob("*/batch.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            pieces = [p.get("plan_id") for p in data.get("pieces", []) if isinstance(p, dict) and p.get("plan_id")]
            used.update(pieces or [data.get("plan_id")])
        except (OSError, ValueError, AttributeError):
            continue
    return used


def next_plan(folder: Path = PLANS, out: Path = OUT, ids: list[str] | None = None, taken: Counter | None = None) -> str | None:
    """--plan next(3A D10): 가장 적게 쓰인 기획 id(배치 기록 + taken), 같으면 id 순 첫째. ids가 있으면 그 안에서만. 없으면 None."""
    used = plan_uses(out) + (taken or Counter())
    pool = sorted(p.stem for p in folder.glob("*.json")) if ids is None else sorted(ids)
    return min(pool, key=lambda pid: used[pid], default=None)


def plan_category(plan: Plan) -> str:
    return plan.concept.product.category


def photo_plan(plan: Plan, product: dict) -> bool:
    """변형(상품 사진 한 장 합성)에 쓸 수 있는 기획: 사진 한 장 조건이 있는 프롬프트(plan@v2 이상)로 만들었고, 훅·포맷이
    한 장으로 보여 줄 수 있고(studio.plan.NOT_ONE_PHOTO), 각도·대사·상품 이름에 기준 사진과 어긋나는 말(상품
    plan_avoid, 예: 불 켜지 않은 향초에 "불꽃")이 없다(2026-12-17 QA: v1 how_to 기획의 사용 과정·불 켠 향초)."""
    ref = plan.meta.prompt_ref if plan.meta else ""
    if not ref.startswith("plan@v") or int(ref.removeprefix("plan@v")) < ONE_PHOTO_SINCE:
        return False
    c = plan.concept
    if not one_photo(c.hook, c.format):
        return False
    text = " ".join([c.angle, c.product.name, *(line.text for line in plan.script.lines)])
    return not any(word in text for word in product.get("plan_avoid", []))


def match_plans(library: dict, plans: dict[str, Plan]) -> tuple[dict[str, list[str]], list[dict]]:
    """(상품 id → 카테고리가 같은 기획 id들, 맞는 기획이 없어 건너뛸 상품 기록). 상품에 category가 없으면 건너뛴다.
    변형에 쓸 수 없는 기획(photo_plan이 거짓)은 붙이지 않는다.
    같은 카테고리 안에서 기획 상품 이름에 상품의 plan_word(예: 텀블러)가 든 기획이 있으면 그것만 고른다(머그 기획이
    텀블러에 붙지 않게). 없으면 카테고리가 같은 기획 전부."""
    matched, skipped = {}, []
    for p in library["product"]:
        ids = [pid for pid, plan in plans.items() if p.get("category") and plan_category(plan) == p["category"]
               and photo_plan(plan, p)]  # 개봉기·하울·비교, v1 기획, 기준 사진과 어긋나는 기획은 쓰지 않는다
        named = [pid for pid in ids if p.get("plan_word") and p["plan_word"] in plans[pid].concept.product.name]
        ids = named or ids
        if ids:
            matched[p["id"]] = ids
        else:
            skipped.append({"product": p["id"], "category": p.get("category"),
                            "reason": "카테고리가 같고 사진 한 장으로 보여 줄 수 있는 기획이 없다", "plans": sorted({plan_category(x) for x in plans.values()})})
    return matched, skipped


def used_rows(base: Path = DEVLOG_OUT) -> set[str]:
    """대기열(queue/*/meta.json, failed는 빼고)이나 게시 기록(posts.json, beforeafter/*/published.json)에 이미 있는 변형
    행 id(devlog.variantqueue가 건너뛰는 원본, reelqueue.queued_sources | posted_sources)와 게시 전 검사 기록
    (gate.jsonl)에 실패로 남은 행 id. 읽지 못하는 gate.jsonl 줄은 건너뛴다(variantqueue.judged와 같다)."""
    posts = base / "posts.json"
    sources = [r.get("source") for r in json.loads(posts.read_text(encoding="utf-8"))] if posts.is_file() else []
    for path in (base / "beforeafter").glob("*/published.json"):
        sources.append(json.loads(path.read_text(encoding="utf-8")).get("source"))
    for item in (base / "queue").glob("*/"):  # reelqueue.queued_sources: 다 쓴 항목, 깨진 meta는 건너뛴다
        if item.name == "failed" or not all((item / f).exists() for f in QUEUE_FILES):
            continue
        try:
            meta = json.loads((item / "meta.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(meta, dict) and all(k in meta for k in QUEUE_KEYS):
            sources.append(meta["source"])
    gate = base / "gate.jsonl"
    for text in gate.read_text(encoding="utf-8").splitlines() if gate.is_file() else []:
        try:
            line = json.loads(text)
        except ValueError:
            continue
        if isinstance(line, dict) and line.get("pass") is not True:
            sources.append(line.get("source"))
    return {s.removeprefix(VAR) for s in sources if isinstance(s, str) and s.startswith(VAR)}


def new_rows(candidates: dict[str, list[str]], n: int, seed: int, used: set[str]) -> list[dict]:
    """교체 행렬 전체 순서에서 used에 없는 행 앞 n개."""
    total = math.prod(len(v) for v in candidates.values() if v)
    return [r for r in sample(candidates, total, seed) if row_id(r) not in used][:n]


def plan_link(plan: Plan) -> dict:
    """편 meta.json에 넣는 기획 연결(3B): plan_id와 기획의 훅·포맷·CTA 태그."""
    c = plan.concept
    return {"plan_id": c.id, "tags": {"hook": c.hook, "format": c.format, "cta": c.cta}}


def hook_line(plan: Plan) -> str:
    """기획 대본의 훅 대사(beat hook인 첫 줄, 없으면 첫 줄)."""
    return next((line.text for line in plan.script.lines if line.beat == "hook"), plan.script.lines[0].text)


SCENE_RULE = "장면 글은 그 장면 사진에 실제로 보이는 것만 말한다. 배경을 사진보다 넓게 설명하지 않는다."  # codex 지적(2026-12-17)


def describe(product: dict, background: dict, plan: Plan | None = None) -> str:
    text = f"{product['desc']} 배경은 {background['ko']}. 실제로 팔지 않는 가상 상품이다. {SCENE_RULE}"
    if plan:
        text += (f" 기획 각도: {plan.concept.angle} 훅 문구는 이 대사를 따른다: {hook_line(plan)}"
                 f" 기획의 상품({plan.concept.product.name})과 이 상품이 다르면 이름·종류·개수는 이 상품에 맞게 바꾸고"
                 " 화면에 나오는 이 상품만 말한다.")
    return text


def voice_ready(folder: Path | None = None) -> bool:
    """릴스 목소리를 실제로 쓸 수 있는지. 선택 엔진(Qwen은 전용 venv까지)이 없으면 대체할 Supertonic까지 본다(folder를
    주면 그 폴더의 선택 엔진만). 불러오지는 않는다(불러오면 GPU 잠금 밖에서 CUDA를 쓴다)."""
    return available_engine("reel", folder) is not None


def caption(product: dict, background: dict) -> str:
    ad, _, _, first = disclosure(product)
    return "\n".join([first, "", f"{product['brand']} '{product['name']}' · {background['ko']}",
                      "가상 브랜드·가상 상품으로 만든 변형 영상 예시예요.", "", "#광고 " * ad + TAGS]) + "\n"


def make_variant(row: dict, library: dict, products: dict, folder: Path, *, lock=scene.gpu_lock, **kw) -> dict:
    """한 편. 시간 기록(dict)을 돌려준다. 실패하면 예외. FLUX, 음성(Qwen·Supertonic이 CUDA를 쓴다), 렌더(NVENC)가 모두
    GPU를 쓰므로 편 하나 내내 잠금을 잡고 끝나면 놓는다(편 사이에 운영 작업자가 끼어든다)."""
    asked = time.monotonic()
    with lock():
        waited = time.monotonic() - asked
        timing = _make(row, library, products, folder, **kw)
    timing["lock_wait_seconds"] = round(waited, 1)
    return timing


def _make(row: dict, library: dict, products: dict, folder: Path, *, run=subprocess.run, llm=None,
          voice_loader=load_reel_voice, plan: Plan | None = None) -> dict:
    t0 = time.monotonic()
    product = next(p for p in library["product"] if p["id"] == row["product"])
    background = next(b for b in library["background"] if b["id"] == row["background"])
    rid = row_id(row)
    ad, virtual, badge_text, first = disclosure(product)
    badge = {"text": badge_text, **BADGE_PLACE}
    seed = row_seed(rid)
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    prompts = [f"{background['prompt']}, {view}{scene.BACKGROUND_STYLE}" for view in scene.VIEWS]
    bgs, _, gen = scene.flux(prompts, seed, folder / "bg", run, contextlib.nullcontext)
    ref = products[row["product"]]
    with Image.open(ROOT / ref["cut"]) as cut:
        cut.load()
        shots = []
        for k, bg in enumerate(bgs):
            with Image.open(bg) as b:
                img, box = scene.place(cut, b, k)
            path = folder / f"scene-{k + 1}.png"
            img.save(path)
            shots.append({"image": path.name, "box": box})
    photos = [folder / s["image"] for s in shots] + [ROOT / ref["photo"]]  # 마지막은 흰 배경 기준 사진
    t_compose = time.monotonic()
    voice = voice_loader()
    storyboard = compose_reel(describe(product, background, plan), photos, run=llm or run, voice=voice,
                              end_cta=END_CTA)
    compose_s = time.monotonic() - t_compose
    total = total_seconds(storyboard)
    video = folder / "video.mp4"
    with tempfile.TemporaryDirectory(prefix="cutpick-variant-") as tmp:
        work = Path(tmp)
        frames = [scene_frame(p, work / f"frame-{n}.png") for n, p in enumerate(photos, 1)]
        overlays = promo_overlays(storyboard, work, voice.seconds if voice else None,
                                  frames[storyboard["scenes"][0]["photo"] - 1])
        overlays.append((badge_png(work / "badge.png", badge), 0.0, total))
        narration = [(voice.synth(text, work / f"voice-{k}.wav"), start)
                     for k, (text, _, start, _) in enumerate(narration_plan(storyboard))] if voice else []
        cmd = build_promo_command(storyboard, frames, overlays, None, work / "voice.mp4", narration)
        got = time.monotonic()
        run(cmd, check=True, capture_output=True)
        cuts, end_at, _ = cut_times(storyboard)
        sfx.finish(work / "voice.mp4", video, sfx.cues(cuts, end_at, total), total, bool(narration), run=run)
        rendered = time.monotonic()
    timing = {"flux_seconds": round(gen, 1), "compose_seconds": round(compose_s, 1), "render_seconds": round(rendered - got, 1),
              "total_seconds": round(time.monotonic() - t0, 1)}
    made = [{"path": _rel(p), "kind": "background", "source": f"{IMAGE_MODEL} 배경, seed {seed + k + 1}",
             "prompt_ref": f"bg/spec.json#{k}"} for k, p in enumerate(bgs)]
    made += [{"path": _rel(folder / s["image"]), "kind": "generated",
              "source": f"bg/shot-{k + 1}.png에 기준 사진({ref['photo']})을 잘라 붙인 합성(studio/gen/scene.place)",
              "prompt_ref": f"bg/spec.json#{k}"} for k, s in enumerate(shots)]
    meta = {"id": rid, "row": row, "product": product, "background": background, "storyboard": storyboard,
            "duration": round(total, 2), "voice": bool(voice), "audio": audio_meta(storyboard, bool(voice)),
            "disclosure": {"ai": True, "ad": ad, "virtual": virtual, "badges": [{**badge, "start": 0.0, "end": round(total, 2)}],
                           "caption_first_line": first, "needs_review": list(NEEDS_REVIEW) if ad else []},
            "rights": [{**m, "sha256": _sha256(ROOT / m["path"]), "license": "ai_generated", "model": IMAGE_MODEL,
                        "contains_person": False, "real_brand": False} for m in made]
                      + [{"path": ref["photo"], "sha256": ref["sha256"], "license": "ai_generated", "kind": "product_photo",
                          "source": "studio/rights.json 기록", "contains_person": False, "real_brand": False}],
            "timing": timing, "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            **(plan_link(plan) if plan else {})}
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (folder / "caption.txt").write_text(caption(product, background), encoding="utf-8")
    shutil.copy(ROOT / ref["photo"], folder / "product.png")
    manifest = {"product": {"image": "product.png", "box": ref["box"]}, "shots": shots, "video": "video.mp4",
                "characters": []}  # 2C variant_check 목록. 캐릭터 없음 = 사람이 나오면 안 된다
    (folder / "variant.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return timing


def throughput(done: int, wall: float, lock_wait: float) -> float:
    """6시간에 만드는 편 수로 환산(잠금 대기는 뺀다)."""
    busy = wall - lock_wait
    return round(done * 6 * 3600 / busy, 2) if done and busy > 0 else 0.0


def batch(rows: list[dict], library: dict, products: dict, dest: Path, until: datetime, *, now=None,
          maker=make_variant, plans: dict[str, Plan] | None = None, skipped: list[dict] | None = None, **kw) -> dict:
    """rows를 한 편씩 만든다. plans는 행 id → 기획(편마다 다를 수 있다), skipped는 기획이 맞지 않아 뺀 상품 기록."""
    plans = plans or {}
    now = now or (lambda: datetime.now().astimezone())
    llm = Claude(kw.pop("run", subprocess.run))
    dest.mkdir(parents=True, exist_ok=True)
    started, t0 = now(), time.monotonic()
    pieces = []
    for row in rows:
        rid = row_id(row)
        longest = max((p["total_seconds"] for p in pieces if p["ok"]), default=DEFAULT_ESTIMATE)
        if now() + timedelta(seconds=longest) > until:
            log.info("%s: %s까지 끝내지 못할 것 같아 멈춘다(어림 %.0f초)", rid, until.strftime("%H:%M"), longest)
            break
        plan = plans.get(rid)
        link = {"plan_id": plan.concept.id} if plan else {}
        try:
            timing = maker(row, library, products, dest / rid, run=llm.run, llm=llm, **({"plan": plan} if plan else {}), **kw)
        except Exception as e:  # 한 편이 실패해도(GPU 잠금 시간 초과 포함) 다음 편으로 간다
            log.error("%s 실패: %s", rid, e)
            pieces.append({"id": rid, "ok": False, "error": str(e)[:500], **link})
            continue
        pieces.append({"id": rid, "ok": True, **link, **timing})
        log.info("%s 완성 %s", rid, timing)
    wall = time.monotonic() - t0
    done = sum(p["ok"] for p in pieces)
    wait = sum(p.get("lock_wait_seconds", 0.0) for p in pieces)
    ids = {p["plan_id"] for p in pieces if p.get("plan_id")}  # 한 기획만 썼으면 배치에도 적는다(예전 batch.json과 같다)
    summary = {"started_at": started.isoformat(timespec="seconds"), "ended_at": now().isoformat(timespec="seconds"),
               "until": until.isoformat(timespec="seconds"), "planned": len(rows), "done": done,
               "failed": sum(not p["ok"] for p in pieces), "wall_seconds": round(wall, 1), "lock_wait_seconds": round(wait, 1),
               "variant_throughput": throughput(done, wall, wait), "claude_calls": llm.calls,
               "claude_cost_usd": round(llm.cost, 4), **({"plan_id": next(iter(ids))} if len(ids) == 1 else {}),
               **({"skipped_products": skipped} if skipped else {}), "pieces": pieces}
    (dest / "batch.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return summary


def _at(hhmm: str, after: datetime) -> datetime:
    """after 뒤 처음 오는 hh:mm."""
    h, m = map(int, hhmm.split(":"))
    t = after.replace(hour=h, minute=m, second=0, microsecond=0)
    return t if t > after else t + timedelta(days=1)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    parser = argparse.ArgumentParser(description="변형 영상 밤 배치")
    parser.add_argument("cmd", choices=["prepare", "run"])
    parser.add_argument("--library", type=Path, default=LIBRARY)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--n", type=int, default=30)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--start-at", default="")
    parser.add_argument("--until", default="07:00")
    parser.add_argument("--devlog-out", type=Path, default=DEVLOG_OUT, help="이미 넣거나 올린 행을 읽을 devlog 결과 폴더")
    parser.add_argument("--plan", default="", help="기획 id(studio/library/plans/<id>.json), next면 가장 적게 쓰인 기획")
    args = parser.parse_args(argv)
    library = load_library(args.library)
    if args.cmd == "prepare":
        print(json.dumps(prepare(library, args.out), ensure_ascii=False, indent=1))
        return 0
    products = json.loads((args.out / "products" / "products.json").read_text(encoding="utf-8"))["products"]
    missing = unrecorded(products)
    if missing:
        print(f"rights.json에 없는 기준 사진(아무것도 만들지 않았다): {missing}", file=sys.stderr)
        return 1
    if not voice_ready():
        print("음성 모델이 없다(worker/scripts/fetch_qwen_tts.sh, 대체 Supertonic은 fetch_tts.sh). 음성 없이 만들면 길이가 20초를 넘는다"
              "(아무것도 만들지 않았다)", file=sys.stderr)
        return 1
    candidates = {k: [x["id"] for x in library[k]] for k in ("character", "product", "background")}
    matched, skipped = {}, []
    if args.plan:
        pool = sorted(p.stem for p in PLANS.glob("*.json")) if args.plan == "next" else [args.plan]
        if not pool:
            print(f"기획 파일이 없다({_rel(PLANS)}/*.json, 아무것도 만들지 않았다)", file=sys.stderr)
            return 1
        matched, skipped = match_plans(library, {pid: load_plan(pid, PLANS) for pid in pool})
        for s in skipped:
            log.warning("%s(%s): %s, 이 상품은 건너뛴다", s["product"], s["category"], s["reason"])
        if not matched:
            print(f"카테고리가 맞는 기획과 상품이 없다(기획 {skipped[0]['plans'] if skipped else []}, 아무것도 만들지 않았다)",
                  file=sys.stderr)
            return 1
        candidates["product"] = [p for p in candidates["product"] if p in matched]
    rows = new_rows(candidates, args.n, args.seed, used_rows(args.devlog_out))
    if not rows:
        print("새 조합 없음: 모든 행이 대기열이나 게시 기록에 있다(아무것도 만들지 않았다)")
        return 0
    plans, taken = {}, Counter()
    for row in rows if args.plan else []:
        pid = next_plan(PLANS, args.out, matched[row["product"]], taken)
        taken[pid] += 1
        plans[row_id(row)] = load_plan(pid, PLANS)
    if args.start_at:
        start = _at(args.start_at, datetime.now().astimezone())
        log.info("%s까지 기다린다", start.isoformat(timespec="minutes"))
        while datetime.now().astimezone() < start:
            time.sleep(20)
    now = datetime.now().astimezone()
    summary = batch(rows, library, products, args.out / f"{now:%Y%m%d-%H%M}", _at(args.until, now),
                    plans=plans, skipped=skipped)
    print(json.dumps({k: v for k, v in summary.items() if k != "pieces"}, ensure_ascii=False, indent=1))
    return 0 if summary["done"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
