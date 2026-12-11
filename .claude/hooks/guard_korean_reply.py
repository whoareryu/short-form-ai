"""Stop: 이번 차례에 사용자에게 보인 글이 영어 위주면 끝내지 않고 한국어로 다시 쓰게 한다(루트 CLAUDE.md "안내는 한국어로").

코드 블록, 인라인 코드, 주소, 경로는 세지 않는다. 한글이 영문자의 절반보다 적으면 영어 위주로 본다.
"""

import json
import re
import sys

MIN_LATIN = 40  # 이보다 영문자가 적은 짧은 글은 보지 않는다


def turn_texts(path: str) -> list[str]:
    """마지막 사용자 입력 뒤 내가 쓴 글 블록들."""
    texts: list[str] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            m = d.get("message") or {}
            c = m.get("content")
            if d.get("type") == "user":
                if isinstance(c, str) or (isinstance(c, list) and any(b.get("type") == "text" for b in c)):
                    texts = []  # 사람이 새로 말했다
            elif d.get("type") == "assistant" and isinstance(c, list):
                texts += [b.get("text", "") for b in c if b.get("type") == "text"]
    return texts


def mostly_english(text: str) -> bool:
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`[^`]*`", " ", text)
    text = re.sub(r"\]\([^)]*\)", "]", text)
    text = re.sub(r"https?://\S+|\S+/\S+", " ", text)
    hangul = len(re.findall(r"[가-힣]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return latin >= MIN_LATIN and hangul * 2 < latin


def main() -> None:
    data = json.load(sys.stdin)
    if data.get("stop_hook_active"):
        return  # 이미 한 번 돌려보냈다. 끝없이 막지 않는다
    path = data.get("transcript_path")
    if not path:
        return
    bad = [t for t in turn_texts(path) if mostly_english(t)]
    if bad:
        print(json.dumps({"decision": "block", "reason": (
            "사용자에게 보인 글이 영어로 나갔다(루트 CLAUDE.md '안내는 한국어로'). "
            "방금 한 안내를 한국어로 다시 써서 보낸다. 코드·명령·경로·식별자만 원래 표기로 둔다. "
            f"영어로 나간 글 시작: {bad[-1][:80]!r}")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
