"""planA 11장 합격 기준의 지표 계산(얼굴 블러, 인물 군집, STT, 분위기, 숏폼 분할, 성능). 설계 docs/design/eval-harness.md.

기준값(THRESHOLDS)은 planA 11장 표 그대로다. 바꾸지 않는다. 표에 없는 매칭 규칙(MATCH 아래 상수)은 지표를 계산하려고
정한 것이라 사람이 확정한다. 흐림 범위는 render가 쓰는 worker/faces/timeline.py를 그대로 불러 같은 상자로 본다.
"""

import sys
import unicodedata
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WORKER = ROOT / "worker"
if str(WORKER) not in sys.path:
    sys.path.insert(0, str(WORKER))

from faces.timeline import blur_tracks, box_at  # noqa: E402

# planA 11장 기준값
THRESHOLDS = {
    "blur_rate": 0.95,  # 40px 이상 비주인공 얼굴이 블러된 프레임 비율 ≥
    "protagonist_overblur": 0.05,  # 주인공이 잘못 블러된 프레임 비율 ≤
    "exposed_run": 3,  # 블러 없이 연속 노출된 프레임 수 ≤ (3프레임 넘게 노출 없음)
    "cluster_purity": 0.90,  # ≥
    "protagonist_one_cluster": 0.8,  # 주인공이 한 군집인 영상 비율 ≥ (10개 중 8개)
    "persons_ratio": 1.5,  # 인물 수 / 실제 인원 ≤ (영상마다)
    "cer_clean": 0.10,  # ≤
    "cer_noisy": 0.20,  # ≤
    "invented_sentences": 0,  # 무음 구간에 지어낸 문장 수 ≤
    "sync_seconds": 0.2,  # 자막 시작·끝 어긋남 ≤ (±200ms)
    "mood_match": 0.80,  # ≥
    "cut_on_sentence": 1.0,  # 문장 경계에 맞는 컷 비율 ≥ (100%)
    "understandable": 0.70,  # "혼자 봐도 이해된다" 3/5점 이상인 숏폼 비율 ≥
    "total_seconds": 900,  # 10분 1080p 영상 전체 처리 시간 ≤ (15분)
}
MIN_FACE_PX = 40  # "40px 이상" 얼굴: 상자 짧은 변(화소)
UNDERSTAND_SCORE = 3  # "3/5점 이상"

# 매칭 규칙(planA에 없음, 사람이 확정)
COVER = 0.5  # 라벨 얼굴 상자 넓이의 이 비율 이상이 흐림 상자 안이면 블러된 것
MATCH_IOU = 0.5  # 라벨 얼굴과 트랙 상자를 같은 얼굴로 보는 IoU
SILENCE_SHARE = 0.5  # 받아쓴 문장 길이의 이 비율 넘게 사람이 표시한 무음 구간이면 지어낸 문장
BOUNDARY_EPS = 1e-3  # 컷 시각과 문장 시각이 이 초 안이면 같은 경계
NEXT_FRAME = 1.5  # 1fps 라벨에서 이 초 안의 다음 라벨 프레임을 바로 다음 프레임으로 본다
PERF_SECONDS = (540, 660)  # "10분 영상": 원본 길이 9~11분
PERF_SHORT_SIDE = 1080  # "1080p": 원본 짧은 변(세로 영상 포함)

Box = tuple[float, float, float, float]  # x, y, w, h (화면 비율 0~1)


# --- 상자 ---

def _inter(a: Box, b: Box) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def iou(a: Box, b: Box) -> float:
    i = _inter(a, b)
    union = a[2] * a[3] + b[2] * b[3] - i
    return i / union if union > 0 else 0.0


def covered(face: Box, boxes: list[Box]) -> bool:
    """흐림 상자 중 하나가 라벨 얼굴 넓이의 COVER 이상을 덮는가."""
    area = face[2] * face[3]
    return area > 0 and any(_inter(face, b) >= COVER * area for b in boxes)


def face_px(face: Box, width: int, height: int) -> float:
    return min(face[2] * width, face[3] * height)


# --- 얼굴 블러 ---

def blur_stats(label: dict, faces_doc: dict, width: int, height: int) -> dict:
    """라벨 faces 절 하나와 파이프라인 analysis/faces.json으로 블러 수를 센다.

    흐림 상자는 render와 같다: 주인공(label protagonist_person_ids)이 아닌 트랙을 blur_tracks로 고르고 box_at으로
    t초의 상자(앞뒤 유지, 키운 것)를 얻는다."""
    tracks = blur_tracks(faces_doc, label.get("protagonist_person_ids", []))
    prot = set(label.get("protagonists", []))
    out = {"faces": 0, "blurred": 0, "prot_frames": 0, "prot_overblur": 0, "max_exposed_run": 0}
    runs: dict[str, int] = {}
    last_t = None
    for frame in sorted(label["frames"], key=lambda f: f["t"]):
        t = frame["t"]
        if last_t is not None and t - last_t > NEXT_FRAME:
            runs = {}
        last_t = t
        boxes = [b for bs in tracks if (b := box_at(bs, t)) is not None]
        exposed_now = set()
        prot_seen = prot_blurred = False
        for f in frame["faces"]:
            box = tuple(f["box"])
            hit = covered(box, boxes)
            if f["id"] in prot:
                prot_seen = True
                prot_blurred |= hit
            elif face_px(box, width, height) >= MIN_FACE_PX:
                out["faces"] += 1
                out["blurred"] += hit
                if not hit:
                    exposed_now.add(f["id"])
        runs = {i: runs.get(i, 0) + 1 for i in exposed_now}
        out["max_exposed_run"] = max([out["max_exposed_run"], *runs.values()])
        out["prot_frames"] += prot_seen
        out["prot_overblur"] += prot_seen and prot_blurred
    return out


# --- 인물 군집 ---

def match_tracks(label: dict, faces_doc: dict) -> list[tuple[str, str | None]]:
    """라벨 얼굴마다 (사람 id, 맞은 트랙의 person_id). t에 가장 가까운 표본(표본 간격 절반 안)과 IoU가 MATCH_IOU 이상인
    트랙 중 IoU가 가장 큰 것. 맞는 트랙이 없는 얼굴은 빠진다."""
    half = 0.5 / faces_doc.get("sample_fps", 5) + 1e-6
    out = []
    for frame in label["frames"]:
        t = frame["t"]
        for f in frame["faces"]:
            best, best_iou = None, MATCH_IOU
            for tr in faces_doc.get("tracks", []):
                near = [b for b in tr["boxes"] if abs(b[0] - t) <= half]
                for b in near:
                    if (v := iou(tuple(f["box"]), tuple(b[1:]))) >= best_iou:
                        best, best_iou = tr, v
            if best is not None:
                out.append((f["id"], best.get("person_id")))
    return out


def cluster_stats(label: dict, faces_doc: dict) -> dict:
    """군집 순도(맞은 얼굴 수 기준), 주인공마다 군집이 하나인지, 인물 수와 실제 인원."""
    pairs = [(who, pid) for who, pid in match_tracks(label, faces_doc) if pid is not None]
    by_person: dict[str, Counter] = {}
    for who, pid in pairs:
        by_person.setdefault(pid, Counter())[who] += 1
    pure = sum(c.most_common(1)[0][1] for c in by_person.values())
    prot = label.get("protagonists", [])
    one = bool(prot) and all(len({pid for who, pid in pairs if who == p}) == 1 for p in prot)
    people = {f["id"] for frame in label["frames"] for f in frame["faces"]}
    persons = {t["person_id"] for t in faces_doc.get("tracks", []) if t.get("person_id") is not None}
    return {"matched": len(pairs), "pure": pure, "has_protagonist": bool(prot), "protagonist_one": one,
            "persons": len(persons), "people": len(people)}


# --- STT ---

def normalize_text(text: str) -> str:
    """CER 비교용: NFC, 공백·문장부호(유니코드 P*) 제거."""
    return "".join(c for c in unicodedata.normalize("NFC", text)
                   if not c.isspace() and not unicodedata.category(c).startswith("P"))


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def cer_counts(ref: str, hyp: str) -> tuple[int, int]:
    """(편집 거리, 정답 글자 수). 여러 클립을 합칠 때는 두 수를 각각 더해 나눈다."""
    r, h = normalize_text(ref), normalize_text(hyp)
    return edit_distance(r, h), len(r)


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def invented(segments: list[dict], silences: list[list[float]]) -> list[dict]:
    """받아쓴 문장 중 길이의 SILENCE_SHARE 넘게 사람이 표시한 무음 구간에 걸친 것."""
    out = []
    for s in segments:
        length = s["end"] - s["start"]
        quiet = sum(_overlap(s["start"], s["end"], a, b) for a, b in silences)
        if length > 0 and quiet > SILENCE_SHARE * length:
            out.append(s)
    return out


def sync_offsets(sentences: list[dict], segments: list[dict]) -> list[float | None]:
    """정답 문장마다 가장 많이 겹치는 받아쓴 문장과의 시작·끝 어긋남 중 큰 값(초, 밀리초 반올림). 겹치는 것이 없으면 None."""
    out = []
    for r in sentences:
        best = max(segments, key=lambda s: _overlap(r["start"], r["end"], s["start"], s["end"]), default=None)
        if best is None or _overlap(r["start"], r["end"], best["start"], best["end"]) <= 0:
            out.append(None)
        else:
            # 밀리초로 반올림한다(1.2 - 1.0 = 0.20000000000000018처럼 딱 200ms가 넘어가지 않게)
            out.append(round(max(abs(r["start"] - best["start"]), abs(r["end"] - best["end"])), 3))
    return out


# --- 분위기·숏폼 분할 ---

def report_mood(report: dict) -> str | None:
    """runner.local report.json의 숏폼 style로 분위기를 읽는다(plan의 STYLE_BY_MOOD). 자막이 있는 숏폼이 없으면
    (무음 경로라 분위기를 판정하지 않음) None."""
    spoken = [s for s in report.get("shorts", []) if s.get("subtitle_count", 0) > 0]
    if not spoken:
        return None
    return {"full_subtitle": "serious", "highlight": "fun"}.get(spoken[0].get("style"))


def cut_on_sentence(cuts: list[dict], segments: list[dict]) -> list[bool]:
    """컷마다 시작이 어떤 문장의 시작, 끝이 어떤 문장의 끝과 BOUNDARY_EPS 안에서 같은지."""
    starts = [s["start"] for s in segments]
    ends = [s["end"] for s in segments]
    return [any(abs(c["start"] - v) <= BOUNDARY_EPS for v in starts) and any(abs(c["end"] - v) <= BOUNDARY_EPS for v in ends)
            for c in cuts]


# --- 성능 ---

def perf_target(label: dict) -> bool:
    """planA 11장 성능 기준의 "10분 1080p 영상"인가(라벨 맨 위 duration·width·height, 후보 도구가 ffprobe로 채운 값)."""
    duration, w, h = label.get("duration"), label.get("width"), label.get("height")
    return bool(duration and w and h) and PERF_SECONDS[0] <= duration <= PERF_SECONDS[1] and min(w, h) == PERF_SHORT_SIDE

def max_vram(log_text: str) -> float | None:
    """nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 500 출력의 최댓값(MiB). 줄에 GPU가 여럿이면
    쉼표로 나뉜 값 모두를 본다."""
    values = []
    for line in log_text.splitlines():
        for part in line.replace("MiB", "").split(","):
            try:
                values.append(float(part))
            except ValueError:
                continue
    return max(values) if values else None
