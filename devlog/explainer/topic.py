"""주제 파일 읽기와 문장 검사.

릴스 주제(kind: reel)
- hook: 영상 내내 맨 위에 뜨는 질문 띠. 첫 문장(lines[0].text)과 같아야 한다(첫 1초에 음성으로도 말한다).
- lines: 음성 한 문장 = 자막 한 줄. text는 화면 글, say는 읽을 글(없으면 text). 브랜드만 다르게 읽는다(CutPick → 컷픽).
  마지막 문장은 브랜드를 말한다(행동 유도).
- scenes: 장면. lines(이 장면에서 말하는 문장 번호 목록)로 시간을 잡는다. kind는 title(큰 훅 제목 + 화면 캡처),
  screen(화면 캡처 카드), diagram(블렌더 클레이 도식).
- source: 화면 아래 작은 근거 줄(저장소 문서 경로처럼 사실의 출처).
- caption, hashtags: 올릴 때 쓸 글(사람이 올린다).
- voice_seed: 음성 테이크 번호(없으면 0). 같은 값이면 늘 같은 소리(make.SeededVoice).
카드뉴스 주제(kind: cards): slides(제목·본문·그림), caption, hashtags.
행동 유도(릴스·카드 공통): 프로필 링크에서 바로 써 보게 한다. 릴스는 마지막 문장이 브랜드, 카드는 마지막 장에 프로필 링크.
댓글을 남기면 DM으로 자료를 보낸다는 약속은 쓰지 않는다(2026-12-21: 메타 비즈니스 인증이 없어 앱 검수를 못 받아
자동 DM이 테스터 계정에만 간다. 2026-12-18 결정을 바꿈). keyword(한국어 한 단어)와 dm(사실만, 링크 포함, 300자 안팎)은
DM 자동 응답이 쓸 문안으로 dm.txt에만 남기고, 화면·자막·캡션에는 넣지 않는다(PROMISE).
"""

import re
from pathlib import Path

import yaml

from studio.wording import MAX_HOOK, body_problems, line_problems, repeat_problems

TOPICS = Path(__file__).resolve().parent / "topics"
BRAND = "CutPick"
BRAND_SAY = "컷픽"
MAX_LINE = 22  # 자막 한 줄(두 줄까지 감싼다). 음성으로 3초 안팎
SITE = "https://cutpick.co.kr"
DM_CHARS = (200, 420)  # DM 문안 길이(300자 안팎)
SCENE_KINDS = {"title", "screen", "diagram"}
PROMISE = re.compile(r"DM|디엠|댓글에")  # 댓글 키워드 → DM 자료 약속(보이는 글·읽는 글에 쓰지 않는다)


class TopicError(ValueError):
    pass


def load(path: Path) -> dict:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    data.setdefault("id", Path(path).stem)
    if data.get("kind") == "reel":
        for line in data["lines"]:
            line.setdefault("say", line["text"].replace(BRAND, BRAND_SAY))
    return data


def problems(topic: dict) -> list[str]:
    """문장 규칙(studio.wording)과 구조 규칙 위반 목록. 비어 있어야 만든다."""
    out: list[str] = []
    if topic.get("kind") == "cards":
        for n, slide in enumerate(topic["slides"], 1):
            out += line_problems(slide["title"], f"{n}장 제목")
            out += body_problems(slide.get("body", ""), f"{n}장 본문")
        last = topic["slides"][-1]
        if not any("프로필 링크" in last.get(k, "") for k in ("title", "sub", "body")):
            out.append("마지막 장에 프로필 링크 안내가 없다")
    elif topic.get("kind") == "reel":
        lines = topic["lines"]
        hook = topic["hook"]
        out += line_problems(hook, "훅", max_len=MAX_HOOK)
        if lines[0]["text"] != hook:
            out.append("첫 문장은 훅과 같아야 한다(첫 1초에 훅을 말한다)")
        for n, line in enumerate(lines):
            out += line_problems(line["text"], f"{n}번 문장", max_len=MAX_LINE)
        if len(lines) > 1:
            out += repeat_problems(hook, lines[1]["text"], "훅 다음 문장")
        if BRAND not in lines[-1]["text"]:
            out.append(f"마지막 문장에 {BRAND}가 없다(행동 유도)")
        used = sorted(i for s in topic["scenes"] for i in s["lines"])
        if used != list(range(len(lines))):
            out.append(f"장면이 문장을 빠짐없이 한 번씩 차례로 맡아야 한다: {used}")
        for n, s in enumerate(topic["scenes"]):
            if s["kind"] not in SCENE_KINDS:
                out.append(f"{n}번 장면 종류를 모른다: {s['kind']}")
            if s["lines"] != sorted(s["lines"]):
                out.append(f"{n}번 장면 문장 순서")
    else:
        out.append(f"kind는 reel이나 cards다: {topic.get('kind')}")
    out += body_problems(topic.get("caption", ""), "캡션")
    out += keyword_problems(topic)
    out += promise_problems(topic)
    if f"#{BRAND}" not in topic.get("hashtags", []):
        out.append(f"해시태그에 #{BRAND}가 없다")
    return out


def keyword_problems(topic: dict) -> list[str]:
    """댓글 키워드와 DM 문안 규칙."""
    word, dm = topic.get("keyword", ""), topic.get("dm", "")
    if not word or len(word.split()) != 1:
        return ["댓글 키워드(keyword)는 한 단어여야 한다"]
    out = body_problems(dm, "DM 문안")
    if SITE not in dm:
        out.append(f"DM 문안에 {SITE}가 없다")
    if not DM_CHARS[0] <= len(dm.strip()) <= DM_CHARS[1]:
        out.append(f"DM 문안 길이 {len(dm.strip())}자({DM_CHARS[0]}~{DM_CHARS[1]}자)")
    if "프로필 링크" not in topic.get("caption", ""):
        out.append("캡션에 프로필 링크 안내가 없다")
    return out


def shown_texts(topic: dict) -> dict[str, str]:
    """사람이 보거나 듣는 글: 캡션, 카드 장 글, 릴스 훅·문장(읽는 글 포함)·장면 칩."""
    out = {"캡션": topic.get("caption", ""), "훅": topic.get("hook", "")}
    for n, slide in enumerate(topic.get("slides", []), 1):
        for k in ("badge", "title", "sub", "body"):
            out[f"{n}장 {k}"] = slide.get(k, "")
    for n, line in enumerate(topic.get("lines", [])):
        out[f"{n}번 문장"] = line.get("text", "") + " " + line.get("say", "")
    for n, scene in enumerate(topic.get("scenes", [])):
        for m, chip in enumerate(scene.get("chips", [])):
            out[f"{n}번 장면 칩 {m}"] = chip.get("text", "")
    return out


def promise_problems(topic: dict) -> list[str]:
    """댓글 키워드 → DM 자료 약속이 보이는 글에 있으면 문제(자동 DM은 테스터 계정에만 간다, 2026-12-21)."""
    return [f"{where}에 댓글·DM 약속이 있다(프로필 링크로 안내한다): {text.strip()}"
            for where, text in shown_texts(topic).items() if PROMISE.search(text)]


def dm_text(topic: dict) -> str:
    """사람(또는 DM 자동 응답)이 쓸 댓글 키워드와 보낼 문안."""
    return f"댓글 키워드: {topic['keyword']}\n\n{topic['dm'].strip()}\n"


def caption_text(topic: dict) -> str:
    return topic["caption"].strip() + "\n\n" + " ".join(topic["hashtags"]) + "\n"
