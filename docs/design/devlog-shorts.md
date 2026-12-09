# 개발 일지 숏츠

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: Claude 결정 (사용자 요청 2026-12-11). 고칠 점은 사용자가 말하면 고친다. 코드는 `devlog/`, 폴더 안내는 `devlog/CLAUDE.md`.

## 1. 왜와 범위
하루의 개발 진행을 세로 숏폼(1080×1920, 20~30초) 한 편으로 자동으로 만든다. 매일 인스타그램 릴스(계정 `@cutpick.devlog`)로 완전 자동 게시한다(사용자 결정 2026-12-10, 게시 전 사람 확인 없음). 배경음악은 넣는다(사용자 요청).

명령: `worker/.venv/bin/python -m devlog.make --date YYYY-MM-DD [--out DIR]`(기본 오늘, 한국 시간). 결과는 `devlog/out/<날짜>/`(git 무시)에 `devlog.mp4`, `script.json`(대본·고른 이미지·곡·경고), `cover.jpg`, `caption.txt`(인스타 캡션 초안).

## 2. 재료
| 재료 | 출처 | 규칙 |
| --- | --- | --- |
| 커밋 | `git log`(그날 0시~24시, 한국 시간) | 제목, 바뀐 파일 수, 바뀐 테스트 파일 수. 제목은 개인정보 거름을 거친다 |
| N일차 | 첫 커밋 날 2026-12-01이 1일차 | |
| 캡처 | `worker/out/screens/`(우리 화면)에서 그날 바뀐 jpg·png | 허용 폴더만(심볼릭 링크를 풀어 밖이면 뺀다). 긴 변 720px 미만(얼굴 썸네일·축소 프레임)과 가로가 세로의 2배 넘는 모음표는 뺀다. 이름 첫 마디가 같은 무리(`endcard-dark-…`, `endcard-light-…`)는 가장 먼저 만든 하나만 |
| 만든 숏츠 프레임 | `worker/out/**/<원본>/shorts/*.mp4`(그날, `artifacts/` 제외) | `sources.SOURCE_CREDITS`에 있는 원본(사람이 나오지 않는 CC BY 영상)만. 원본마다 가장 최근 결과의 첫 편 하나. 옆 EDL의 훅 제목을 설명으로 붙이고, 지나가는 얼굴은 검출해 흐린다(검출기가 없으면 뺀다). 쓴 원본은 캡션에 작가·제목·주소·라이선스와 편집 표시를 붙인다 |

`.env`는 읽지 않는다. 이미지는 허용 폴더와 이 프로그램이 그린 카드만 쓴다.

## 3. 대본 (`claude -p`)
`worker/llm/claude_cli.run_claude`를 그대로 쓴다(내 Claude 로그인, 도구·MCP 없음, 결과 JSON). 규칙은 `docs/design/worker-llm.md`와 같다.
- 재료는 사용자 메시지의 `<devlog_json>` 블록에 데이터로만 넣고 `<`를 이스케이프한다. 모델은 이미지를 볼 수 없어 경로·훅 제목(label)과 크기로 고른다.
- 응답: `hook`(30자 이하, 그날 전체를 아우르는 궁금증형), `scenes` 4~6개(장면마다 `image`(재료 id 또는 숫자 카드 `card:stats`·기록 카드 `card:log`)와 `card`(짧은 제목) 중 하나, `subtitle` 두 줄·44자 이하, `emphasis` 0~2개, `seconds` 3~5), `caption`(캡션 본문).
- 검증: 없는 id, 같은 이미지 두 번, `card`에 카드 id, 자막 세 줄, 자막에 없는 강조 단어, 완성 길이 20~30초 밖이면 형식 오류다. 형식 오류는 한 번만 다시 묻는다.
- 시청자는 개발을 모르는 사람이다. 개발 용어 대신 쓰는 사람이 느끼는 변화로 말하고, 데이터에 없는 사실과 숫자를 지어내지 않는다. 변화를 실제로 보여 주는 이미지만 쓰고, 없으면 글자 카드를 쓴다.

## 4. 화면
- 장면 한 장은 Pillow로 그린 정지 화면이다. 이미지는 지금 숏폼 가로 배치(`docs/design/worker-mac-pipeline.md` 5.1)처럼 훅 띠와 자막 영역 사이(1080×820, y 460~1280)에 통째로 넣고, 위아래는 같은 이미지를 키워 흐리고 어둡게 깐다. 우리가 만든 9:16 숏츠 화면은 그 숏츠의 훅 띠·자막을 빼고 가운데 화면만 쓴다(통째로 두면 작게 줄어 글자가 겹친다).
- 훅 띠·자막·안내 화면은 `worker/render/overlays.py`의 PNG를 그대로 덧씌운다(Pretendard). 한 줄에 안 들어가는 훅 제목은 가운데에 가까운 띄어쓰기에서 미리 나눠 두 줄 길이를 맞춘다.
- 글자 카드는 장면 번호(01, 02 …)와 짧은 제목을 장면마다 다른 바탕색에 그린다. 숫자 카드는 작업 기록·바뀐 파일·바뀐 테스트 수, 기록 카드는 커밋 제목 목록이다.
- 마지막 2초는 마지막 장면을 흐린 위에 "CutPick 개발 일지 / N일차"와 `@cutpick.devlog`.
- FFmpeg는 장면을 0.4초 페이드(`xfade`)로 잇고 30fps, 맥 하드웨어 인코더(`render.compose.video_encoder`), `+faststart`로 만든다. 표지는 첫 장면 그림이다.

## 5. 배경음악
- CC0 곡 4개를 Free Music Archive에서 골랐다(HoliznaCC0 3곡, Komiku 1곡). 곡 페이지의 라이선스 문구와 CC0 링크를 직접 확인했다. 목록·출처·sha256은 `devlog/music/LICENSES.txt`, 받기는 `devlog/scripts/fetch_music.sh`(sha256 확인), 곡 파일은 git 무시.
- 왜 CC0: 출처 표기 의무가 없고, 인스타그램이 등록 음원을 저작권 침해로 막을 수 있어 Content ID 등록 가능성이 낮은 곡을 고른다. 그래도 캡션 끝에 곡과 작가를 밝힌다(CC BY 곡을 넣으면 반드시).
- 날짜로 곡을 돌려 고른다(같은 날은 늘 같은 곡). 곡마다 조용한 도입을 건너뛰는 시작 시각이 있다.
- 대사가 없으니 음악만 적당히: `loudnorm` -16 LUFS(실측 약 -16.8, 최대 -2 dBFS), 시작 0.5초·끝 1.5초 페이드.

## 6. 개인정보 거름
- 이메일, API 키(`sk-`, `ghp_`, `AKIA` 등), JWT, `token=`·서명 URL 값, `Bearer`, 숫자가 섞인 32자 넘는 덩어리(해시·키)를 커밋 제목·숏츠 훅 제목(모델에 넣기 전)과 훅·자막·카드·캡션(모델 응답)에서 빼고 경고를 남긴다(`script.json`의 `warnings`, 표준 오류).
- 이미지는 허용 폴더만 쓴다. 남의 영상 속 사람은 넣지 않는다: 얼굴 확인 결과(`worker/out/faces/`)와 말 영상 숏츠는 재료에서 뺀다. CC 라이선스는 저작권만 허락하고 초상권은 허락하지 않는다(사용자 결정, 2026-12-10). 얼굴 검출은 잘린 얼굴(턱만 보임)을 놓쳐서 흐림만으로 거르지 않는다.

## 7. 알고 두는 것
- 화면 캡처(`worker/out/screens/`)는 넓은 데스크톱 화면을 줄인 것이라 휴대폰에서 글자가 읽히지 않는다. 개발 일지용으로 휴대폰 폭 캡처를 따로 남기면 나아진다.
- 모델은 이미지를 보지 못해 경로로 짐작한다. 장면과 이미지가 어긋날 수 있다(예: 얼굴 흐림 장면에 흐린 얼굴이 잘 안 보이는 프레임).
- 매일 자동 실행은 `devlog/deploy/com.cutpick.devlog.plist`(23:55, `python -m devlog.daily`).

## 8. 인스타그램 자동 게시
- 매일 23:55(launchd) `python -m devlog.daily`: 그날 커밋이 없으면 아무것도 하지 않는다 → `devlog.make`로 영상·캡션을 만든다 → `devlog.publish`로 올린다. 이미 올린 날(`devlog/out/<날짜>/published.json`)은 건너뛴다. 실패하면 0이 아닌 값으로 끝나고 로그(`~/Library/Logs/cutpick-devlog.log`)에 남는다.
- 인증: Instagram API with Instagram Login(`graph.instagram.com`, `v27.0`). 권한 `instagram_business_basic`, `instagram_business_content_publish`. 장기 토큰(60일)은 처음에 `devlog/.env`의 `IG_ACCESS_TOKEN`에서 받아 `devlog/state/instagram-token.json`(git 무시, 0600)에 두고, 7일이 지나면 `refresh_access_token`으로 갱신해 저장한다(발급 24시간 뒤부터 갱신 가능).
- 영상 주소: 이 로그인 방식은 resumable 업로드를 지원하지 않아 `video_url`만 쓴다. `devlog.mp4`를 R2 `devlog/<날짜>.mp4`에 서명 PUT으로 올리고 1시간짜리 서명 GET 주소를 준다. 게시가 끝나거나 실패하면 지운다. 서명은 표준 라이브러리 SigV4(AWS 문서 예시로 검증, boto3 설치 없이).
- 게시 순서: 컨테이너 만들기(`media_type=REELS`, `video_url`, `caption`, `share_to_feed`) → 1분마다 `status_code`를 최대 5번 묻는다(문서 권장, `ERROR`·`EXPIRED`·시간 초과면 멈춘다) → `media_publish`.
- 올리기 전 검사: 캡션에 고정 해시태그가 없으면 올리지 않는다. 남의 영상 출처는 6절 규칙으로 재료 단계에서 거르고 캡션에 붙인다.
- 한도: 24시간에 API 게시 100개, 컨테이너 400개라 하루 한 편은 여유롭다.
- 처음 몇 편은 사람이 앱에서 음원 차단·화질을 확인한다.
- 캡션 해시태그는 `#CutPick #영상편집자동화 #숏폼편집 #모자이크편집 #개발일지`로 고정한다(사용자 결정).
