"""마지막 안내 화면 문구(docs/design/worker-mac-pipeline.md 5.2)."""

MAX_END_CARD = 100  # EDL end_card 최대 길이


def end_card_text(channel_name: str | None, video_url: str | None) -> str:
    if channel_name:
        text = f"{channel_name}에서 전체 영상 보기"
    elif video_url:
        text = video_url.removeprefix("https://").removeprefix("http://").removeprefix("www.")
    else:
        text = "전체 영상이 궁금하다면"
    return text if len(text) <= MAX_END_CARD else text[:MAX_END_CARD - 1] + "…"
