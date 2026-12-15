"""음성 길이에 맞춰 장면·끝 카드 길이를 늘린다(docs/design/promo-narration.md). 상한 검사는 부르는 쪽이 한다."""

import copy
import math
from collections.abc import Callable
from typing import Any

VOICE_DELAY = 0.05  # 문구가 뜬 뒤 음성이 시작하는 시간
SCENE_PAD = 0.2  # 장면 seconds ≥ 음성 길이 + SCENE_PAD
END_PAD = 0.5  # 끝 카드 seconds ≥ 끝 카드 음성 + END_PAD
END_CARD_DEFAULT = 2.5


def end_card_line(card: dict[str, Any]) -> str:
    return f"{card['title']}, {card['cta']}" if card.get("cta") else card["title"]


def _ceil_tenth(x: float) -> float:
    return math.ceil(round(x, 6) * 10 - 1e-9) / 10


def fit_storyboard(storyboard: dict[str, Any], seconds: Callable[[str], float]) -> dict[str, Any]:
    out = copy.deepcopy(storyboard)
    for scene in out["scenes"]:
        if scene["caption"].strip():
            scene["seconds"] = max(scene["seconds"], _ceil_tenth(seconds(scene["caption"]) + SCENE_PAD))
    card = out["end_card"]
    card["seconds"] = max(card.get("seconds", END_CARD_DEFAULT),
                          _ceil_tenth(seconds(end_card_line(card)) + END_PAD))
    return out
