"""라벨 폴더와 파이프라인 산출물 폴더로 planA 11장 지표 표(마크다운)를 낸다. 설계 docs/design/eval-harness.md.

    worker/.venv/bin/python -m harness.tools.evalkit.evaluate <라벨 폴더> <산출물 폴더>

- 라벨: <라벨 폴더>/<클립>.json. 절(faces, stt, mood, split)마다 "confirmed": true이고 "reviewed": true(절과 그 안
  얼굴 프레임·문장 모두)인 것만 쓴다. 확정 안 된 절은 제외 목록에 남는다. 검수 안 된 절(AI 초안)은 경고를 내고 뺀다:
  초안이 그대로 정답이 되어 평가가 부풀지 않게 하려는 것이다.
- 검수한 mood·split인데 report.json(runner.local 산출물)이 없으면 그 지표의 실패로 센다(분위기는 불일치, 분할은
  그 클립의 컷 하나를 실패로). 빼면 실패가 숨는다.
- 산출물: <산출물 폴더>/<클립>/ = python -m runner.local의 --out 폴더(report.json, artifacts/analysis/faces.json·stt.json,
  artifacts/edl/<short_id>.json). 선택으로 vram.log(nvidia-smi 기록).
- 끝 코드: 판정한 기준이 하나라도 실패면 1, 판정한 기준이 하나도 없으면(모두 자료 없음) 2, 아니면 0.
  자료가 없는 기준은 "자료 없음"이고 실패로 세지 않는다.
"""

import argparse
import json
import sys
from pathlib import Path

from harness.tools.evalkit.metrics import (THRESHOLDS, UNDERSTAND_SCORE, blur_stats, cer_counts, cluster_stats,
                                           cut_on_sentence, invented, max_vram, perf_target, report_mood,
                                           sync_offsets)

SECTIONS = ("faces", "stt", "mood", "split")
ITEMS = {"faces": "frames", "stt": "sentences"}  # 절 안에서 항목마다 "reviewed"가 붙는 목록
STAGES = ("preprocess", "analyze", "plan", "render")


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _segments(out: Path) -> list[dict]:
    return _json(out / "artifacts" / "analysis" / "stt.json")["segments"]


def load(labels_dir: Path, outputs_dir: Path) -> tuple[dict[str, dict], list[str]]:
    """{클립: 라벨(확정된 절만)}, 제외 사유 목록."""
    labels, skipped, unreviewed = {}, [], []
    for path in sorted(labels_dir.glob("*.json")):
        clip, label = path.stem, _json(path)
        if not (outputs_dir / clip).is_dir():
            skipped.append(f"{clip}: 산출물 폴더 없음")
            continue
        for name in SECTIONS:
            if name not in label:
                continue
            if label[name].get("confirmed") is not True:
                skipped.append(f"{clip}.{name}: 확정 안 됨")
                del label[name]
            elif not reviewed(name, label[name]):
                skipped.append(f"{clip}.{name}: 검수 안 됨(AI 초안)")
                unreviewed.append(f"{clip}.{name}")
                del label[name]
        if problem := _unfilled(label):
            raise ValueError(f"{path}: {problem}")
        labels[clip] = label
    if unreviewed:
        print(f"경고: 검수하지 않은 AI 초안 라벨이 섞여 있어 정답에서 뺐다: {', '.join(unreviewed)}", file=sys.stderr)
    return labels, skipped


def reviewed(name: str, section: dict) -> bool:
    """절과 그 안 항목이 모두 "reviewed": true인지. 표시가 없으면 검수 안 된 것으로 본다."""
    items = (section.get(ITEMS[name]) or []) if name in ITEMS else []
    return section.get("reviewed") is True and all(i.get("reviewed") is True for i in items)


def _unfilled(label: dict) -> str | None:
    """확정된 절에 사람이 채워야 할 값이 비었으면 그 설명."""
    if "faces" in label and not (label.get("width") and label.get("height")):
        return "faces를 쓰려면 width·height(원본 화소)가 필요하다"
    if "stt" in label and label["stt"].get("audio") not in ("clean", "noisy"):
        return "stt.audio는 clean 또는 noisy"
    if "mood" in label and label["mood"].get("value") not in ("serious", "fun"):
        return "mood.value는 serious 또는 fun"
    return None


def _row(group: str, metric: str, value, shown: str, rule: str, ok: bool | None, n: str) -> dict:
    return {"group": group, "metric": metric, "value": value, "shown": shown, "rule": rule, "pass": ok, "n": n}


def _ratio_row(group, metric, num, den, rule, cmp, n_label):
    if den == 0:
        return _row(group, metric, None, "-", rule, None, n_label)
    v = num / den
    return _row(group, metric, v, f"{v:.1%}", rule, cmp(v), n_label)


def evaluate(labels: dict[str, dict], outputs_dir: Path) -> tuple[list[dict], list[dict]]:
    """(기준 행 목록, 클립별 성능 행 목록)."""
    T = THRESHOLDS
    rows = []

    # 얼굴 블러·인물 군집
    blur = {"faces": 0, "blurred": 0, "prot_frames": 0, "prot_overblur": 0, "max_exposed_run": 0}
    clu = {"matched": 0, "pure": 0, "prot_videos": 0, "prot_one": 0, "ratio_bad": [], "videos": 0}
    for clip, label in labels.items():
        if "faces" not in label:
            continue
        doc = _json(outputs_dir / clip / "artifacts" / "analysis" / "faces.json")
        b = blur_stats(label["faces"], doc, label["width"], label["height"])
        for k in ("faces", "blurred", "prot_frames", "prot_overblur"):
            blur[k] += b[k]
        blur["max_exposed_run"] = max(blur["max_exposed_run"], b["max_exposed_run"])
        c = cluster_stats(label["faces"], doc)
        clu["videos"] += 1
        clu["matched"] += c["matched"]
        clu["pure"] += c["pure"]
        clu["prot_videos"] += c["has_protagonist"]
        clu["prot_one"] += c["protagonist_one"]
        if c["people"] and c["persons"] / c["people"] > T["persons_ratio"]:
            clu["ratio_bad"].append(f"{clip}({c['persons']}/{c['people']})")
    rows.append(_ratio_row("얼굴 블러", "40px 이상 비주인공 얼굴 블러 비율", blur["blurred"], blur["faces"],
                           f"≥ {T['blur_rate']:.0%}", lambda v: v >= T["blur_rate"], f"얼굴 {blur['faces']}"))
    rows.append(_ratio_row("얼굴 블러", "주인공 오블러 프레임 비율", blur["prot_overblur"], blur["prot_frames"],
                           f"≤ {T['protagonist_overblur']:.0%}", lambda v: v <= T["protagonist_overblur"],
                           f"프레임 {blur['prot_frames']}"))
    if blur["faces"]:
        run = blur["max_exposed_run"]
        rows.append(_row("얼굴 블러", "블러 없이 연속 노출된 최대 프레임 수", run, str(run), f"≤ {T['exposed_run']}",
                         run <= T["exposed_run"], f"얼굴 {blur['faces']}"))
    else:
        rows.append(_row("얼굴 블러", "블러 없이 연속 노출된 최대 프레임 수", None, "-", f"≤ {T['exposed_run']}", None, "0"))
    rows.append(_ratio_row("인물 군집", "군집 순도", clu["pure"], clu["matched"], f"≥ {T['cluster_purity']:.0%}",
                           lambda v: v >= T["cluster_purity"], f"얼굴 {clu['matched']}"))
    row = _ratio_row("인물 군집", "주인공이 한 군집인 영상 비율", clu["prot_one"], clu["prot_videos"],
                     f"≥ {T['protagonist_one_cluster']:.0%} (10개 중 8개)", lambda v: v >= T["protagonist_one_cluster"],
                     f"영상 {clu['prot_videos']}")
    if clu["prot_videos"]:
        row["shown"] = f"{clu['prot_one']}/{clu['prot_videos']}"
    rows.append(row)
    rows.append(_row("인물 군집", "인물 수/실제 인원이 넘친 영상", len(clu["ratio_bad"]),
                     ", ".join(clu["ratio_bad"]) or "없음", f"영상마다 ≤ {T['persons_ratio']}",
                     not clu["ratio_bad"] if clu["videos"] else None, f"영상 {clu['videos']}"))

    # STT
    cer = {"clean": [0, 0, 0], "noisy": [0, 0, 0]}  # 편집 거리, 정답 글자 수, 클립 수
    fake, offsets, stt_clips = [], [], 0
    for clip, label in labels.items():
        if "stt" not in label:
            continue
        stt, segs = label["stt"], _segments(outputs_dir / clip)
        stt_clips += 1
        e, n = cer_counts(" ".join(s["text"] for s in stt["sentences"]), " ".join(s["text"] for s in segs))
        acc = cer[stt["audio"]]
        acc[0], acc[1], acc[2] = acc[0] + e, acc[1] + n, acc[2] + 1
        fake += [f"{clip} {s['start']:.1f}s" for s in invented(segs, stt.get("silences", []))]
        offsets += sync_offsets(stt["sentences"], segs)
    for kind, name in (("clean", "깨끗한"), ("noisy", "시끄러운")):
        e, n, k = cer[kind]
        rows.append(_ratio_row("STT", f"CER({name} 클립)", e, n, f"≤ {T['cer_' + kind]:.0%}",
                               lambda v, kind=kind: v <= T["cer_" + kind], f"클립 {k}"))
    rows.append(_row("STT", "무음 구간에 지어낸 문장 수", len(fake), ", ".join(fake[:5]) or "0",
                     f"≤ {T['invented_sentences']}", len(fake) <= T["invented_sentences"] if stt_clips else None,
                     f"클립 {stt_clips}"))
    if offsets:
        missing = sum(o is None for o in offsets)
        worst = max((o for o in offsets if o is not None), default=0.0)
        shown = f"최대 {worst * 1000:.0f}ms" + (f", 짝 없음 {missing}" if missing else "")
        rows.append(_row("STT", "자막 싱크(문장 시작·끝 어긋남)", worst, shown, f"± {T['sync_seconds'] * 1000:.0f}ms",
                         missing == 0 and worst <= T["sync_seconds"], f"문장 {len(offsets)}"))
    else:
        rows.append(_row("STT", "자막 싱크(문장 시작·끝 어긋남)", None, "-", f"± {T['sync_seconds'] * 1000:.0f}ms", None, "0"))

    # 분위기
    moods, no_report = [], []
    for clip, label in labels.items():
        if "mood" not in label:
            continue
        report = outputs_dir / clip / "report.json"
        if not report.is_file():
            no_report.append(clip)
        moods.append((label["mood"]["value"], report_mood(_json(report)) if report.is_file() else None))
    rows.append(_ratio_row("분위기", "일치율(판정 없음은 불일치)", sum(a == b for a, b in moods), len(moods),
                           f"≥ {T['mood_match']:.0%}", lambda v: v >= T["mood_match"],
                           f"영상 {len(moods)}" + (f", 산출물 없음 {', '.join(no_report)}" if no_report else "")))

    # 숏폼 분할
    cut_ok, scores, no_report = [], [], []
    for clip, label in labels.items():
        if "split" not in label:
            continue
        out = outputs_dir / clip
        scores += [s for s in label["split"].get("scores", {}).values() if s is not None]
        if not (out / "report.json").is_file():  # 산출물 없음: 컷을 볼 수 없으니 실패 하나로 센다
            no_report.append(clip)
            cut_ok.append(False)
            continue
        segs = _segments(out)
        for short in _json(out / "report.json")["shorts"]:
            if short.get("subtitle_count", 0) == 0:  # 무음 경로 숏폼은 문장이 없다
                continue
            edl = _json(out / "artifacts" / "edl" / f"{short['short_id']}.json")
            cut_ok += cut_on_sentence(edl["cuts"], segs)
    rows.append(_ratio_row("숏폼 분할", "문장 경계에 맞는 컷 비율", sum(cut_ok), len(cut_ok),
                           f"≥ {T['cut_on_sentence']:.0%}", lambda v: v >= T["cut_on_sentence"],
                           f"컷 {len(cut_ok)}" + (f", 산출물 없음 {', '.join(no_report)}" if no_report else "")))
    rows.append(_ratio_row("숏폼 분할", f"\"혼자 봐도 이해된다\" {UNDERSTAND_SCORE}/5점 이상 비율(사람 점수)",
                           sum(s >= UNDERSTAND_SCORE for s in scores), len(scores), f"≥ {T['understandable']:.0%}",
                           lambda v: v >= T["understandable"], f"숏폼 {len(scores)}"))

    # 성능: 단계별 시간은 report.json이 있는 라벨 클립 모두, 판정은 "10분 1080p" 클립만(metrics.perf_target)
    perf = []
    for clip, label in labels.items():
        report = outputs_dir / clip / "report.json"
        if not report.is_file():
            continue
        sec = _json(report).get("stage_seconds", {})
        log = outputs_dir / clip / "vram.log"
        perf.append({"clip": clip, **{k: sec.get(k) for k in STAGES}, "total": sum(sec.values()),
                     "vram": max_vram(log.read_text(encoding="utf-8")) if log.is_file() else None,
                     "target": perf_target(label)})
    target = [p for p in perf if p["target"]]
    metric = "10분 1080p 영상 전체 처리 시간(단계 합, 가장 긴 클립)"
    if target:
        worst = max(target, key=lambda p: p["total"])
        rows.append(_row("성능", metric, worst["total"], f"{worst['total']:.0f}초({worst['clip']})",
                         f"≤ {T['total_seconds']}초", worst["total"] <= T["total_seconds"], f"클립 {len(target)}"))
    else:
        rows.append(_row("성능", metric, None, "-", f"≤ {T['total_seconds']}초", None, "0"))
    vrams = [p["vram"] for p in target if p["vram"] is not None]
    rows.append(_row("성능", "10분 1080p 영상 최대 VRAM", max(vrams) if vrams else None,
                     f"{max(vrams):.0f}MiB" if vrams else "-", "기록", None, f"클립 {len(vrams)}"))
    return rows, perf


def markdown(rows: list[dict], perf: list[dict], skipped: list[str]) -> str:
    mark = {True: "통과", False: "실패", None: "자료 없음"}
    lines = ["| 항목 | 지표 | 값 | 기준 | 판정 | 표본 |", "| --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        verdict = "기록" if r["rule"] == "기록" and r["value"] is not None else mark[r["pass"]]
        lines.append(f"| {r['group']} | {r['metric']} | {r['shown']} | {r['rule']} | {verdict} | {r['n']} |")
    if perf:
        lines += ["", "단계별 시간(초)", "", "| 클립 | " + " | ".join(STAGES) + " | 합 | 최대 VRAM(MiB) | 10분 1080p |",
                  "| --- |" + " --- |" * (len(STAGES) + 3)]
        for p in perf:
            cells = ["-" if p[k] is None else f"{p[k]:.1f}" for k in STAGES]
            vram = "-" if p["vram"] is None else f"{p['vram']:.0f}"
            lines.append(f"| {p['clip']} | " + " | ".join(cells) + f" | {p['total']:.1f} | {vram} | {'예' if p['target'] else '아니오'} |")
    if skipped:
        lines += ["", "제외: " + "; ".join(skipped)]
    if not any(r["pass"] is not None for r in rows):
        lines += ["", "판정된 기준 없음"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m harness.tools.evalkit.evaluate",
                                 description="planA 11장 합격 기준 지표 표를 낸다.")
    ap.add_argument("labels", type=Path, help="라벨 폴더(<클립>.json)")
    ap.add_argument("outputs", type=Path, help="산출물 폴더(<클립>/ = runner.local --out)")
    args = ap.parse_args(argv)
    labels, skipped = load(args.labels, args.outputs)
    rows, perf = evaluate(labels, args.outputs)
    print(markdown(rows, perf, skipped))
    if not any(r["pass"] is not None for r in rows):
        return 2  # 모두 자료 없음: 빈 평가를 통과로 보지 않는다
    return 1 if any(r["pass"] is False for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
