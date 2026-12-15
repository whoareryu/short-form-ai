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
| 캡처 | `worker/out/screens/auto/`(자동 캡처)와 `worker/out/screens/public/`(사람이 공개해도 된다고 옮긴 수동 캡처)에서 그날 바뀐 jpg·png | 허용 폴더만(심볼릭 링크를 풀어 밖이면 뺀다). 긴 변 720px 미만(얼굴 썸네일·축소 프레임)과 가로가 세로의 2배 넘는 모음표는 뺀다. 이름 첫 마디가 같은 무리(`endcard-dark-…`, `endcard-light-…`)는 가장 먼저 만든 하나만 |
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
- 매일 자동 실행은 systemd `devlog/deploy/cutpick-devlog-daily.timer`(23:55, `python -m devlog.daily`). 2026-12-14까지는 맥 launchd였다.

## 8. 인스타그램 자동 게시
- 2026-12-11부터 매일 19:00(systemd `cutpick-devlog-post.timer`) `python -m devlog.post`가 그날 일지를 `devlog.daily`로 만들고(커밋이 없으면 만들지 않는다) 바로 `devlog.publish`로 올린다. 전후 비교 릴스는 12:00 `--kind beforeafter`가 올린다(종류마다 하루 한 번, `devlog/out/posts.json`). 23:55 `devlog.daily`는 인사이트를 모은다. 이미 올린 폴더(`published.json`)는 건너뛴다. 실패하면 0이 아닌 값으로 끝나고 로그(`journalctl -u cutpick-devlog-post`)에 남는다.
- 인증: Instagram API(통합 로그인 구성, 비즈니스용 Facebook 로그인)의 시스템 사용자 토큰(`graph.facebook.com`, `v27.0`). 새 앱은 Instagram 로그인 방식을 쓸 수 없어 이 방식을 쓴다(2026-12-10 확인). 토큰은 만료되지 않아 갱신하지 않고 `devlog/.env`의 `IG_ACCESS_TOKEN`을 그대로 쓴다. `IG_USER_ID`는 인스타 계정의 숫자 ID(17로 시작)이고 구성 ID와 다르다. 계정은 앱의 Instagram 테스터로 초대·수락해 표준 액세스로 쓴다(앱 검수 불필요).
- 토큰 권한(2026-12-15 다시 발급): `instagram_basic`, `instagram_content_publish`, `instagram_manage_comments`, `instagram_manage_messages`, `instagram_manage_insights`. 처음 토큰(2026-12-10)은 템플릿 그대로라 광고 권한(`ads_management`, `ads_read`)이 있고 `instagram_manage_insights`가 없어 인사이트가 코드 10으로 거절됐다. 광고 계정 자산과 광고 권한은 쓰지 않아 구성에서 뺐다(넣어 두면 발급 때 "새 광고 계정 만들기"만 고를 수 있다).
- 토큰 발급 절차(이 토큰은 비즈니스 설정의 시스템 사용자 목록에 나오지 않고, 기존 토큰에 권한을 더할 수도 없어 새로 받는다):
  1. 앱 대시보드 → 이용 사례 → Instagram 맞춤 설정 → 권한 및 기능에서 필요한 권한이 추가돼 있는지 본다.
  2. 비즈니스용 Facebook 로그인 → 구성 → "Instagram API(통합 로그인)" 수정: 자산은 Instagram 계정(필수)만, 권한은 위 목록. 토큰 유형은 시스템 사용자, 만료 안 함.
  3. 인스타 계정이 CutPick 비즈니스 포트폴리오에 자산으로 있어야 발급 창의 계정 목록에 나온다(비즈니스 설정 → 계정 → Instagram 계정, 2026-12-15 추가).
  4. 이용 사례 맞춤 설정 → API setup with Unified login → 2. 액세스 토큰 생성 → cutpick.devlog 옆 "토큰 생성".
  5. 운영 PC에서 `read -rs`로 받아 `devlog/.env`의 `IG_ACCESS_TOKEN`을 바꾸고(화면·셸 기록에 남기지 않는다), `devlog/scripts/check_insights.py`로 확인한다.
- 영상 주소: 이 로그인 방식은 resumable 업로드를 지원하지 않아 `video_url`만 쓴다. `devlog.mp4`를 R2 `devlog/<날짜>.mp4`에 서명 PUT으로 올리고 1시간짜리 서명 GET 주소를 준다. 게시가 끝나거나 실패하면 지운다. 서명은 표준 라이브러리 SigV4(AWS 문서 예시로 검증, boto3 설치 없이).
- 게시 순서: 컨테이너 만들기(`media_type=REELS`, `video_url`, `caption`, `share_to_feed`) → 1분마다 `status_code`를 최대 5번 묻는다(문서 권장, `ERROR`·`EXPIRED`·시간 초과면 멈춘다) → `media_publish`.
- 올리기 전 검사: 캡션에 고정 해시태그 `#CutPick #개발일지`가 없으면 올리지 않는다(9절). 남의 영상 출처는 6절 규칙으로 재료 단계에서 거르고 캡션에 붙인다.
- 한도: 24시간에 API 게시 100개, 컨테이너 400개라 하루 한 편은 여유롭다.
- 처음 몇 편은 사람이 앱에서 음원 차단·화질을 확인한다.
- 캡션 해시태그는 9절대로 고정 2개 + 돌려 쓰는 묶음 3개다(2026-12-10까지는 `#CutPick #영상편집자동화 #숏폼편집 #모자이크편집 #개발일지` 고정).

## 9. 해시태그 돌려 쓰기 (사용자 승인 2026-12-10)
- 왜: 노출이 적은 해시태그를 바꾸고 싶다(사용자 요청). 인스타그램 API는 해시태그별·출처별 노출을 주지 않는다(게시물 인사이트 문서 확인 2026-12-10: 릴스는 `views`, `reach` 등만, `impressions`는 2024-07-02 이후 게시물에 없음, 해시태그 검색은 Public Content Access 승인이 필요하고 노출 수를 주지 않음). 그래서 해시태그 묶음을 번갈아 쓰고 게시물 조회수를 묶음별로 비교한다(사용자 선택). 조회수는 영상 내용 영향이 커서 대략적 추세로 본다.
- 고정: `#CutPick #개발일지`. 돌려 쓰는 묶음(3개씩, Claude 제안·사용자 승인):
  - A `#영상편집자동화 #숏폼편집 #모자이크편집`, B `#숏폼 #릴스 #영상편집`, C `#유튜브쇼츠 #쇼츠편집 #자동편집`(처음 쓰는 묶음)
  - D `#AI영상편집 #AI툴 #생산성`, E `#1인개발 #사이드프로젝트 #인디해커`, F `#크리에이터 #유튜버 #편집자`(교체용, 이 순서)
- 고르기: `make`가 그날 쓸 묶음을 고른다. 쓰고 있는 묶음 가운데 게시 기록이 가장 적은 것, 같으면 앞 순서. 고른 묶음은 `devlog/out/<날짜>/hashtags.json`(`{"set": "B", "tags": "..."}`)에 남긴다. 캡션은 고정 2개 + 묶음 3개.
- 성과 모으기: `daily`가 만들기 전에 게시한 지 3일이 지났고(인사이트 지연 최대 48시간) 아직 `insights.json`이 없는 날마다 `GET /{media_id}/insights?metric=views,reach`를 불러 `devlog/out/<날짜>/insights.json`에 둔다. 손으로 올린 날(`published.json`에 `media_id`가 없는 날)과 `hashtags.json`이 없는 날은 뺀다.
- 교체: 쓰고 있는 묶음이 모두 측정 3번 이상이면 평균 `views`를 비교해, 꼴찌 평균이 1등의 80%보다 낮으면 꼴찌를 빼고 교체용 첫 묶음을 넣는다. 한 번 돌 때 최대 하나만 바꾼다. 상태는 `devlog/out/hashtag-sets.json`(`active`, `waiting`, `retired`와 바꾼 날짜·까닭)에 두고, 없으면 위 처음 값으로 시작한다. 교체용이 다 떨어지면 바꾸지 않는다.
- 실패: 설정·권한·네트워크 문제로 인사이트를 못 읽으면 경고만 남기고 만들기·게시는 그대로 한다.
- 권한: 인사이트는 `instagram_manage_insights`가 필요하다(2026-12-15 확인, 없으면 코드 10). 사람이 `devlog/scripts/check_insights.py`(토큰을 출력하지 않음)로 확인하고, 없으면 8절 토큰 발급 절차로 권한을 넣어 새로 받는다.
