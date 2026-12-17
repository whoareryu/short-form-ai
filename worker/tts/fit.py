"""음성 길이에 맞춰 훅·장면·끝 카드 길이를 정한다(docs/design/promo-curiosity.md 4.2). 상한 검사는 부르는 쪽이 한다."""

import copy
import math
from collections.abc import Callable
from typing import Any

VOICE_DELAY = 0.05  # 문구가 뜬 뒤 음성이 시작하는 시간
SCENE_PAD = 0.2  # 장면·훅 seconds = 음성 길이 + SCENE_PAD
END_PAD = 0.5  # 끝 카드 seconds ≥ 끝 카드 음성 + END_PAD
END_CARD_DEFAULT = 2.5
HOOK_DEFAULT = 1.5  # 구성표에 hook_seconds가 없을 때(옛 구성표, 음성 없음)
SCENE_MIN = 1.5  # 맞춘 장면 길이 하한(문구가 비었거나 아주 짧을 때)
HOOK_MIN = 1.2


def end_card_line(card: dict[str, Any]) -> str:
    """끝 카드 음성 문장. 제목과 행동 문구가 둘 다 있으면 두 문장으로 읽는다(쉼표로 이으면 한 줄에 두 생각이 된다,
    2026-12-17 codex 지적). 화면 글(end_card_png)은 칸별로 그대로 그린다."""
    if not card.get("cta"):
        return card["title"]
    parts = [t for t in (card["title"].strip(), card["cta"].strip()) if t]  # 비어 있는 칸은 읽지 않는다
    return " ".join(t if t[-1:] in ".?!" else f"{t}." for t in parts)


def _ceil_tenth(x: float) -> float:
    return math.ceil(round(x, 6) * 10 - 1e-9) / 10


def fit_storyboard(storyboard: dict[str, Any], seconds: Callable[[str], float], *,
                   extend_only: bool = False) -> dict[str, Any]:
    """음성에 맞춰 장면을 늘리고 줄이며(Claude가 쓴 seconds는 무시) 훅 길이 hook_seconds를 채운다.

    extend_only는 늘리기만 하고 hook_seconds를 넣지 않는다(장면 하한 2초·전체 15초·hook_seconds 없는 지금 계약에 맞춰
    compose가 쓴다, 계획 2단계 전까지)."""
    out = copy.deepcopy(storyboard)
    for scene in out["scenes"]:
        fitted = _ceil_tenth(seconds(scene["caption"]) + SCENE_PAD) if scene["caption"].strip() else 0.0
        scene["seconds"] = max(scene["seconds"], fitted) if extend_only else max(SCENE_MIN, fitted)
    card = out["end_card"]
    end = _ceil_tenth(seconds(end_card_line(card)) + END_PAD)
    card["seconds"] = max(card.get("seconds", END_CARD_DEFAULT) if extend_only else END_CARD_DEFAULT, end)
    if not extend_only:
        out["hook_seconds"] = max(HOOK_MIN, _ceil_tenth(seconds(out["hook_title"]) + SCENE_PAD))
    return out
