"""인스타 릴스 자막 배치 가이드(1080×1920, 사용자 지시 2026-12-27). 우리 릴스 생성기가 글자·이미지 자리를 여기서 가져온다.

원본 그림은 devlog/assets/reels-safe-zone-guide.png, 설명은 docs/design/reels-safe-zone.md. 상자는 모두 (x0, y0, x1, y1)이고
x1·y1은 끝(그 화소는 포함하지 않는다). 바탕(화면 가득한 사진·영상·단색)은 어디든 깔 수 있고, 그 위에 얹는 글자·로고·
출처 표기·넣는 이미지는 SAFE 안에만, 두 비우기 상자와 겹치지 않게 둔다.
"""

W, H = 1080, 1920

SAFE = (152, 210, 928, 1600)  # 빨간 테두리: 모든 글자·이미지는 이 안에만
CLEAR_BOTTOM = (0, 1600, W, H)  # 비우기(채널명·설명글)
CLEAR_BUTTONS = (928, 895, W, H)  # 비우기(오른쪽 버튼 줄)
CLEAR = (CLEAR_BOTTOM, CLEAR_BUTTONS)
EYE_BAND = (200, 620, 880, 720)  # 눈높이(얼굴의 눈 위치): 인물 영상이면 눈이 여기 오게 자르고 글자를 두지 않는다
CAPTION_BAND = (980, 1120)  # 자막(위에서 980~1120px), 가로는 SAFE 안
CAPTION_BOX = (SAFE[0], CAPTION_BAND[0], SAFE[2], CAPTION_BAND[1])
IMAGE_TOP = (287, 225, 791, 415)  # 이미지 자리(선택) 위
IMAGE_BOTTOM = (287, 1155, 791, 1480)  # 이미지 자리(선택) 아래

SAFE_LEFT, SAFE_TOP, SAFE_RIGHT, SAFE_BOTTOM = SAFE
SAFE_W = SAFE_RIGHT - SAFE_LEFT  # 776
CAPTION_CENTER = sum(CAPTION_BAND) / 2  # 1050
CAPTION_H = CAPTION_BAND[1] - CAPTION_BAND[0]  # 140


def _overlaps(a: tuple, b: tuple) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _inside(box: tuple, outer: tuple) -> bool:
    return outer[0] <= box[0] and outer[1] <= box[1] and box[2] <= outer[2] and box[3] <= outer[3]


def problems(box: tuple, caption: bool = False, eyes: bool = False) -> list[str]:
    """글자·이미지 상자 하나가 가이드를 어긴 곳. caption이면 자막 띠 안인지도, eyes(인물 영상)면 눈높이 띠와도 본다."""
    out = []
    if not _inside(box, SAFE):
        out.append(f"안전 영역 밖 {tuple(round(v) for v in box)}")
    if _overlaps(box, CLEAR_BOTTOM):
        out.append("아래 비우기(채널명·설명글)와 겹침")
    if _overlaps(box, CLEAR_BUTTONS):
        out.append("오른쪽 버튼 줄과 겹침")
    if caption and not _inside(box, CAPTION_BOX):
        out.append(f"자막 띠 {CAPTION_BAND} 밖")
    if eyes and _overlaps(box, EYE_BAND):
        out.append("눈높이 띠와 겹침")
    return out
