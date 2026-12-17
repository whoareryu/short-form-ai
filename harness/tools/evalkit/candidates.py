"""파이프라인 산출물로 라벨 "후보"를 만든다. 정답이 아니다: 사람이 검수 화면(review)에서 고치고 저장해 절마다
"confirmed": true, "reviewed": true가 되어야 평가에 쓰인다. 절·얼굴 프레임·문장마다 "reviewed": false가 붙어 나온다.

    worker/.venv/bin/python -m harness.tools.evalkit.candidates <산출물 폴더> <라벨 폴더> [--force]

<산출물 폴더>/<클립>/(runner.local --out)마다 <라벨 폴더>/<클립>.json을 만든다. 이미 있으면 건너뛴다(--force면 덮어씀).
- width·height·duration: report.json의 원본 영상을 ffprobe로 읽는다. 파일이 없으면 null(사람이 채운다).
- faces.frames: 0초부터 1초 간격, analysis/faces.json 트랙의 가장 가까운 표본(간격 절반 안) 상자(화면 안으로 자름). id는 person_id,
  null이면 "?트랙id". 검출기가 놓친 얼굴은 후보에 없다. 사람이 더하지 않으면 블러 비율이 실제보다 좋게 나온다.
- stt.sentences: analysis/stt.json 문장(시각·글자 그대로), silences: 문장 사이 1초 이상 빈 곳. audio는 null.
- mood.value와 split.scores는 비워 둔다(모델 답을 미리 넣으면 사람이 그대로 넘기기 쉽다). split.shorts는 숏폼 구간 참고값.
"""

import argparse
import json
import sys
from pathlib import Path

from harness.tools.evalkit.metrics import WORKER  # noqa: F401  (worker를 sys.path에 넣는다)
from media.probe import probe  # noqa: E402

GAP = 1.0  # 이 초 이상 빈 곳을 무음 후보로


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def face_frames(doc: dict, duration: float) -> list[dict]:
    half = 0.5 / doc.get("sample_fps", 5) + 1e-6
    frames = []
    for t in range(int(duration) + 1):
        faces = []
        for tr in doc.get("tracks", []):
            near = [b for b in tr["boxes"] if abs(b[0] - t) <= half]
            if near:
                b = min(near, key=lambda b: abs(b[0] - t))
                box = in_frame(b[1:])
                if box[2] > 0 and box[3] > 0:  # 화면 밖 상자는 뺀다
                    faces.append({"id": tr.get("person_id") or f"?{tr['track_id']}", "box": box})
        frames.append({"t": float(t), "faces": faces})
    return frames


def in_frame(box) -> list[float]:
    """검출 상자를 화면(0~1) 안으로 자른다. 검출기는 화면 밖으로 조금 나간 상자를 낸다."""
    x0, y0 = max(0.0, box[0]), max(0.0, box[1])
    x1, y1 = min(1.0, box[0] + box[2]), min(1.0, box[1] + box[3])
    x0, y0 = round(x0, 4), round(y0, 4)
    return [x0, y0, round(max(0.0, x1 - x0), 4), round(max(0.0, y1 - y0), 4)]


def silence_gaps(segments: list[dict], duration: float | None) -> list[list[float]]:
    edges = [0.0] + [v for s in segments for v in (s["start"], s["end"])] + [duration if duration is not None else 0.0]
    gaps = [[edges[i], edges[i + 1]] for i in range(0, len(edges) - 1, 2)]
    return [[round(a, 3), round(b, 3)] for a, b in gaps if b - a >= GAP]


def candidate(out: Path, video: Path | None = None) -> dict:
    """video를 주면 그 파일을, 아니면 report.json의 원본을 읽는다."""
    report = _json(out / "report.json") or {}
    video = video or (Path(report["video"]) if report.get("video") else None)
    info = probe(video) if video and video.is_file() else None
    faces = _json(out / "artifacts" / "analysis" / "faces.json")
    stt = _json(out / "artifacts" / "analysis" / "stt.json")
    duration = info.duration if info else None
    label = {"source": "파이프라인 산출물로 만든 후보(정답 아님). 고치지 않고 confirmed만 바꾸면 만점이 나온다: STT 문장은 "
                       "듣고 직접 고치고, 무음 구간과 놓친 얼굴은 사람이 표시한 뒤 검수 화면에서 그 절만 검수 완료로 저장",
             "width": info.width if info else None, "height": info.height if info else None, "duration": duration}
    if faces is not None:
        last = max((b[0] for tr in faces.get("tracks", []) for b in tr["boxes"]), default=0.0)
        label["faces"] = {"confirmed": False, "reviewed": False, "protagonists": [], "protagonist_person_ids": [],
                          "frames": [{**f, "reviewed": False}
                                     for f in face_frames(faces, duration if duration is not None else last)]}
    if stt is not None:
        segs = stt["segments"]
        label["stt"] = {"confirmed": False, "reviewed": False, "audio": None,
                        "sentences": [{"start": s["start"], "end": s["end"], "text": s["text"], "reviewed": False}
                                      for s in segs],
                        "silences": silence_gaps(segs, duration)}
    label["mood"] = {"confirmed": False, "reviewed": False, "value": None}
    label["split"] = {"confirmed": False, "reviewed": False,
                      "scores": {s["short_id"]: None for s in report.get("shorts", [])},
                      # 검수 화면에서 숏폼 구간을 재생하려는 참고값(정답 아님)
                      "shorts": [{k: s.get(k) for k in ("short_id", "title", "start", "end")}
                                 for s in report.get("shorts", [])]}
    return label


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m harness.tools.evalkit.candidates",
                                 description="산출물로 라벨 후보를 만든다(정답 아님).")
    ap.add_argument("outputs", type=Path, help="산출물 폴더(<클립>/ = runner.local --out)")
    ap.add_argument("labels", type=Path, help="라벨 폴더(<클립>.json을 쓴다)")
    ap.add_argument("--force", action="store_true", help="있는 라벨도 덮어쓴다")
    args = ap.parse_args(argv)
    args.labels.mkdir(parents=True, exist_ok=True)
    for out in sorted(p for p in args.outputs.iterdir() if p.is_dir()):
        path = args.labels / f"{out.name}.json"
        if path.exists() and not args.force:
            print(f"건너뜀(있음): {path}")
            continue
        path.write_text(json.dumps(candidate(out), ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"후보: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
