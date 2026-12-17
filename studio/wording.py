"""우리 계정 릴스(개발 일지, 가상 상품 홍보, 커머스 변형)의 문장 규칙과 기계 검사.

프롬프트에 넣는 규칙 글(COPY_RULES)과, 모델 응답에서 기계로 거를 수 있는 것(길이, 번역투·과장 표현, 서술어로 끝나지
않는 명사 나열 제목, 한 줄 두 생각)을 한곳에 둔다. devlog도 이 파일을 부른다(파일 이름은 표준 copy 모듈과 겹치지 않게 wording)(studio는 devlog를 부르지 않는다).
"""

import re

MAX_HOOK = 20  # 첫 화면 훅·첫 문장(음성으로 1.5~3초)
MAX_COMMAS = 1  # 한 줄에 쉼표 하나까지(한 줄에 한 생각)
# 번역투: 영어 문장을 옮긴 듯한 표현
TRANSLATIONESE = ("하는 것의", "것의 ", "를 통해", "을 통해", "에 있어서", "에 있어 ", "을 위한 ", "를 위한 ", "당신",
                  "되어지", "하는 중입니다", "가지고 있어요", "할 수가 있")
# 과장된 광고 문구
HYPE = ("완벽한", "최고의", "역대급", "놀라운", "혁신적", "인생템", "필수템", "꿀템", "대박", "스르르", "힐링",
        "감성 가득", "특별한 경험", "새로운 경험", "선사", "만끽", "단 하나뿐", "강력 추천")
# 서술어 끝(입말 문장으로 끝났는지). 마지막 한글 글자로 본다
ENDINGS = set("요다까죠네게어아야지래걸데나니라자군고봐줘해돼와워세")
# 훅과 첫 문장이 같은 말을 되풀이하는지: 낱말마다 조사를 떼고 앞 두 글자 열쇠(첫 글자는 받침을 떼고 둘째 글자는
# 첫 자음만: 합칠·합치면·합쳐 → 같다)를 만든다. 겹친 열쇠가 REPEAT_MIN개 이상이고 그 안에 훅의 서술어(마지막 낱말)가
# 있으면 같은 말을 다시 한 것으로 본다(서술어가 다르면 새 정보를 말한 것)
REPEAT_MIN = 2
JOSA_END = ("에서는", "에서", "으로", "에게", "한테", "까지", "부터", "처럼", "보다", "이랑", "랑", "은", "는", "이", "가",
            "을", "를", "에", "로", "도", "만", "의", "와", "과")
AUX_WORDS = {"수", "있어요", "있어", "없어요", "돼요", "해요", "줘요", "줘", "돼", "거예요", "거", "것", "이제", "더",
             "다", "또", "잘", "바로"}
COPY_RULES = (
    "문장 규칙(제목·자막·음성 대본·캡션 모두):\n"
    "- 실제 한국 크리에이터가 카메라 앞에서 말하듯 쓴다. 해요체 입말, 짧은 문장.\n"
    "- 첫 문장(훅)은 15자 안팎으로 짧고 세게. 결과·숫자·반전을 먼저 말해 2초 안에 멈추게 한다.\n"
    "- 한 줄에 한 생각. 쉼표로 두 생각을 잇지 않는다.\n"
    "- 제목도 서술어로 끝나는 문장으로 쓴다. 명사로 끝내거나 명사를 쉼표로 늘어놓지 않는다.\n"
    "- 번역투 금지: '~하는 것의', '~를 통해', '~에 있어', '~을 위한', '당신'.\n"
    "- 과장 광고 문구 금지: '완벽한', '최고의', '역대급', '놀라운', '힐링', '스르르', '특별한 경험'.\n"
    "- 같은 말을 되풀이하지 않는다. 분위기만 있는 문장보다 무엇이 어떻게 되는지를 쓴다.\n"
    "- 훅 바로 다음 문장(첫 자막·첫 장면 문구)은 훅을 다른 말로 다시 하지 않는다. 훅이 말한 결과의 다음 정보"
    "(어떻게, 언제, 무엇이 달라지는지)를 말한다.\n"
    "좋은 예:\n"
    "  - 사진 네 장이 광고가 됐어요\n"
    "  - 말 없는 영상도 이제 잘라 줘요\n"
    "  - 아이폰 영상 색, 이제 안 바래요\n"
    "  - 흑임자 라테, 크림부터 다르게 올렸어요\n"
    "나쁜 예(왜 나쁜지):\n"
    "  - 오늘 CutPick 문을 열면 달라진 것 (명사로 끝남, 번역투)\n"
    "  - 고소함이 스르르, 흑임자 크림 라테 (명사 나열, 과장 의성어)\n"
    "  - 조용한 오후, 무화과 타르트 한 조각 (명사 나열, 분위기만 있음)\n"
    "  - 조용한 오후를 좋아하는 당신께 (번역투 '당신')\n"
    "  - 오늘 CutPick, 뭐가 달라졌게요? (매번 같은 틀, 어색한 말끝)\n"
)


SCENE_RULES = "장면 규칙: 같은 사진을 이어지는 두 장면에 쓰지 않는다. 둘째 장면은 첫 장면과 다른 사진으로 시작한다.\n"


def _last_hangul(text: str) -> str | None:
    found = re.findall(r"[가-힣]", text)
    return found[-1] if found else None


def line_problems(text: str, where: str, *, sentence: bool = True, max_len: int | None = None) -> list[str]:
    """한 줄(제목·자막·음성 문장)의 문제. sentence면 서술어로 끝나야 한다."""
    flat = " ".join(text.split())
    out = []
    if max_len is not None and len(flat) > max_len:
        out.append(f"{where}: {max_len}자를 넘는다({len(flat)}자): {flat}")
    out += [f"{where}: 번역투 '{w.strip()}': {flat}" for w in TRANSLATIONESE if w in flat]
    out += [f"{where}: 과장 문구 '{w}': {flat}" for w in HYPE if w in flat]
    if flat.count(",") > MAX_COMMAS:
        out.append(f"{where}: 쉼표가 {flat.count(',')}개다(한 줄에 한 생각): {flat}")
    last = _last_hangul(flat)
    if sentence and last is not None and last not in ENDINGS:
        out.append(f"{where}: 서술어로 끝나지 않는다(명사로 끝나는 제목·나열): {flat}")
    return out


def _open(ch: str) -> str:
    """받침을 뗀 글자(칠 → 치)."""
    code = ord(ch) - 0xAC00
    return chr(0xAC00 + code - code % 28)


def _keys(text: str) -> list[str]:
    """낱말마다 조사를 떼고 만든 열쇠(앞 글자 받침 뗌 + 둘째 글자 첫 자음). 한 글자 낱말과 보조 말은 뺀다."""
    keys = []
    for word in re.findall(r"[가-힣]+", text):
        if word in AUX_WORDS:
            continue
        stem = next((word[:-len(j)] for j in JOSA_END if word.endswith(j) and len(word) > len(j)), word)
        if len(stem) >= 2:
            keys.append(_open(stem[0]) + chr(0x1100 + (ord(stem[1]) - 0xAC00) // 588))
    return keys


def repeat_problems(hook: str, first: str, where: str) -> list[str]:
    """훅 바로 다음 문장이 훅의 낱말을 겹쳐 쓰면서 서술어까지 같으면(같은 말 되풀이) 문제. 서술어가 다르면 새 정보다."""
    a, b = _keys(hook), _keys(first)
    common = set(a) & set(b)
    if a and len(common) >= REPEAT_MIN and a[-1] in common:
        return [f"{where}: 훅과 같은 말을 되풀이한다(같은 낱말 {len(common)}개, 서술어도 같다). 훅 다음 정보를 말한다: "
                f"{' '.join(first.split())}"]
    return []


def body_problems(text: str, where: str) -> list[str]:
    """캡션 본문처럼 여러 문장인 글: 번역투·과장 문구만 본다."""
    return ([f"{where}: 번역투 '{w.strip()}'" for w in TRANSLATIONESE if w in text]
            + [f"{where}: 과장 문구 '{w}'" for w in HYPE if w in text])


def storyboard_problems(storyboard: dict) -> list[str]:
    """사진 홍보 구성표(worker llm.compose)의 훅·장면 문구와 장면 사진 순서. 끝 카드 제목은 브랜드 이름이라 보지 않는다.
    훅은 첫 장면 사진 위에 뜨므로, 같은 사진이 이어지면 첫 몇 초가 한 장면으로 멈춰 보인다."""
    out = line_problems(storyboard["hook_title"], "훅", max_len=MAX_HOOK)
    scenes = storyboard["scenes"]
    for n, scene in enumerate(scenes, 1):
        if scene["caption"].strip():
            out += line_problems(scene["caption"], f"{n}번째 장면 문구")
        if n > 1 and scene["photo"] == scenes[n - 2]["photo"]:
            out.append(f"{n - 1}번째와 {n}번째 장면이 같은 사진({scene['photo']}번)이다. 이어지는 장면은 다른 사진을 쓴다")
    first = next((s["caption"] for s in scenes if s["caption"].strip()), "")
    return out + repeat_problems(storyboard["hook_title"], first, "첫 장면 문구")


def feedback(issues: list[str]) -> str:
    """고칠 점 목록을 프롬프트에 덧붙일 글로."""
    return "지난 결과에서 고칠 점(꼭 반영한다):\n" + "\n".join(f"- {i}" for i in issues)


def compose_reel(prompt: str, photos: list, *, run, voice, end_cta: str, notes: list[str] | None = None) -> dict:
    """우리 계정 릴스용 장면 구성표: worker compose(구독 로그인)에 문장 규칙과 고칠 점을 덧붙이고, 끝 문구를 바꾼 뒤
    음성에 맞춘다. 문장 검사(storyboard_problems)를 어기면 그 이유를 고칠 점에 더해 한 번 다시 묻는다."""
    from llm.claude_cli import LlmOutputError
    from llm.compose import compose_storyboard
    from tts.fit import fit_storyboard

    issues = list(notes or [])
    for attempt in range(2):
        style = COPY_RULES + SCENE_RULES + (f"\n{feedback(issues)}" if issues else "")
        storyboard = compose_storyboard(prompt, photos, run=run, voice_seconds=voice.seconds if voice else None,
                                        auth="login", style=style)  # 내 계정 콘텐츠라 구독 로그인
        storyboard["end_card"]["cta"] = end_cta
        problems = storyboard_problems(storyboard)
        if not problems:
            break
        issues = [*(notes or []), *problems]
    else:
        raise LlmOutputError("문장 규칙 위반: " + "; ".join(problems))
    if voice:  # 바꾼 끝 카드 문장까지 음성에 다시 맞춘다(훅 길이·장면 줄이기 포함)
        storyboard = fit_storyboard(storyboard, voice.seconds)
    return storyboard


def cut_times(storyboard: dict) -> tuple[list[float], float, float]:
    """사진 홍보 렌더(render.promo)의 (장면 전환 가운데 시각들, 끝 카드 시작, 전체 길이). 효과음 자리."""
    from render.promo import FADE, _end_card_seconds, _lengths

    lengths = _lengths(storyboard)
    total = sum(lengths)
    cuts, at = [], 0.0
    for length in lengths[:-1]:
        at += length
        cuts.append(round(at + FADE / 2, 3))
    return cuts, round(total - _end_card_seconds(storyboard), 3), total


def reel_audio(cue_list: list[tuple[str, float]], voiced: bool = True) -> dict:
    """대기열·편 meta의 새 소리 방식 표시(배경음악 없음, 릴스 목소리, 효과음 자리, 목표 크기). 이 표시가 없는 편은
    게시 전 교차검증(devlog codexgate.music_free)이 예전 방식(배경음악이 있을 수 있음)으로 본다."""
    from render import sfx
    from tts.voice import REEL_SPEED, REEL_STYLE

    return {"music": False, "voice": {"style": REEL_STYLE, "speed": REEL_SPEED} if voiced else None,
            "sfx": [{"name": n, "at": round(a, 3)} for n, a in cue_list], "loudness": sfx.LOUDNESS}


def audio_meta(storyboard: dict, voiced: bool = True) -> dict:
    """사진 홍보 렌더(가상 상품·변형)의 소리 표시: 효과음 자리는 cut_times로 계산한다."""
    from render import sfx

    cuts, end_at, total = cut_times(storyboard)
    return reel_audio(sfx.cues(cuts, end_at, total), voiced)
