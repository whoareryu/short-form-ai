"""설명 릴스·카드뉴스 생성기(서비스 기능·이용 방법·구조·데이터 흐름).

주제 파일(`devlog/explainer/topics/*.yaml`) 하나가 릴스 한 편이나 카드뉴스 한 묶음이다. 주제만 바꾸면 같은 길로 만든다:
주제 → 문장 검사(`topic`) → 음성·시간표(`timeline`) → 장면(블렌더 클레이 도식 `blender_scene.py`, 화면 캡처) →
합성(`compose`) → 판정(`judge`: 음성·자막 맞춤은 `harness.checks.explainer_check`, 화면 글 OCR, codex 교차검증).
게시는 하지 않는다(사람이 직접 올린다).
"""
