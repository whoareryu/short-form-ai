# 소개 화면 결과물 원본 찾기와 숏폼 만들기 기록

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 작성일: 2026-12-16 · 대상: 소개 화면(`/`) 결과물 갤러리를 자연 풍경 숏폼에서 사람·말이 있는 장르 숏폼으로 바꾸기 · 규칙은 `docs/design/third-party-assets.md` 5-1절 · 이 문서에는 실제로 실행한 것과 그 결과만 적었다.

## 1. 결정 (2026-12-16, 사용자)
- 처음 지시: 장르 4개(브이로그·여행·스포츠, 게임 플레이, 요리·음식, 팟캐스트·인터뷰·강연), YouTube CC BY, 채널 주인 본인이 나오는 영상만.
- 같은 날 바뀐 지시: YouTube(`yt-dlp`)는 쓰지 않는다. 공식 다운로드를 주는 무료 영상 사이트에서 공식 API나 사이트 다운로드로만 받는다. 강연과 게임은 빼고 브이로그·여행·스포츠와 요리·음식을 중심으로 한다. 사이트 라이선스가 허용하는 범위에서 사람 등장을 허용하고, 모르는 행인이 크게 나오는 장면은 뺀다.

## 2. 첫 시도: YouTube CC BY 후보 (쓰지 않음)
- 공식 YouTube Data API만 썼다(스크래핑 없음). `search.list`(`videoLicense=creativeCommon`, `regionCode=KR`, `relevanceLanguage=ko`, `videoDuration=medium`) 뒤 `videos.list`로 `status.license`를 다시 확인했다. 검색어 15개, 결과 375행, 할당은 `studio.trends`의 `Quota`로 기록했다.
- 걸러 낸 것: 연예인 채널(예: SEVENTEEN), 방송사·라디오 클립, 유료 광고 표시(힙으뜸 `ffcjy_ghi0U` "SK텔레콤의 유료 광고"), 다른 사람이 주인공인 인터뷰.
- 남은 후보(모두 `creativeCommon`):
  - 연우 `RZ4yQ-1-GrY`(부산 혼자 여행)
  - 비치러너 `0wo9cmrBLME`(오호리 공원 러닝)
  - 자요뱅_ 자취요리뱅뱅뱅 `DCyEvlGV00o`·`rntfsStUf5w`
  - Didi의 한국문화 Podcast `g2h4cHrfLcE`
  - KAIST `MF6P30aAA4o`(강연)
- 쓰지 않은 이유: 이 PC에 `yt-dlp`가 없고, 새 패키지 설치를 하지 않기로 했으며, 그 뒤 사용자가 YouTube 받기를 빼기로 정했다.
- 강연을 뺀 이유(사용자 결정): 강연은 화면 변화가 적고 앞뒤 맥락이 길어 숏폼 몇 초로 관심을 끌기 어렵다. KAIST 강연은 기관 채널이라 채널 주인과 강연자가 다른 문제도 있었다.
- 게임을 뺀 이유: CC BY 표기가 있어도 게임 화면의 권리는 게임사에 있다. 마인크래프트(Mojang) 공식 사용 지침 원문(minecraft.net, help.minecraft.net)은 두 번 모두 응답하지 않아 직접 읽지 못했다. 검색 요약으로는 제작자가 자기 영상으로 광고 수익을 내는 것만 허용하고 홍보·마케팅 쓰임은 제한한다. 남의 플레이 영상을 우리 서비스 소개에 쓰는 것을 허용한다는 근거는 찾지 못했다.

## 3. 사이트 고르기
- 라이선스 원문은 2026-12-16에 직접 읽었고 요약은 `docs/design/third-party-assets.md` 5-1절 표에 있다.
  - Pexels: `pexels.com/license`
  - Pixabay: `pixabay.com/service/license-summary`
  - Wikimedia Commons: "Photographs of identifiable people", CC BY 3.0 법률 문구
- Pexels·Pixabay 공식 API는 키가 필요해 쓰지 않았다. 키를 넣으면 쓸 수 있다(7절).
- Wikimedia Commons는 키 없는 공식 MediaWiki API로 찾고, `upload.wikimedia.org`의 원본이나 Commons가 만든 변환본을 받았다.
- 찾기: `generator=search`(`filetype:video`), `prop=imageinfo`(라이선스·크기·길이). 검색어 22개(cooking, recipe, vlog, travel, surfing, running, street food, food tour, skiing 등) 중 18개가 응답해 600행을 받았다(4개는 429).
  - 연속 호출에 429가 나서 2초 간격으로 다시 했다. 파이썬 `httpx`로 받을 때는 계속 429가 났고, `curl`로는 받혔다.
- 걸러 낸 것: 유명인 이름을 단 재업로드(Martha Stewart, Dr. Oz 등), 정치인·연예인 직캠, 방송 클립, CC BY-SA(결과물에 같은 라이선스를 붙여야 함).
- Commons 파일 설명에 `{{LicenseReview}}` 틀이 비어 있으면 아직 아무도 검토하지 않았다는 뜻이다. 이번에 쓴 세 원본(서핑·스키·시안)이 그렇다.
  - 그래서 원본 YouTube 영상을 YouTube Data API `videos.list`로 다시 불러 `status.license=creativeCommon`과 채널 이름이 Commons의 작가와 같은지 확인했다.
  - 받기는 Commons에서만 했다.

## 4. 고른 원본과 결과물

| 원본 이름 | Commons 파일(작가) | 원본 YouTube·확인 | 라이선스 | 받은 파일 |
| --- | --- | --- | --- | --- |
| `sport-surf` | SURFING IN CHINA EP 01 - Shuangyue Bay, Huizhou (Salty Cheeks) | `XtcLpKQrfS8`, `creativeCommon` | CC BY 3.0 | 원본 297MB, sha1 Commons와 같음 |
| `sport-ski` | Krvavec Ski Resort Review- Slovenia's Hidden Ski Gem Revealed! (Ride With R) | `EAvIIyhpOCc`, `creativeCommon` | CC BY 4.0 | 원본 123MB, sha1 같음 |
| `food-xian` | Xi'an Street Food Tour - 20 Must-Try Dishes from the Muslim Quarter Under $5! (Nomad Journal) | `2GjAX6XoJjw`, `creativeCommon` | CC BY 3.0 | 원본 133MB, sha1 같음 |

- 숏폼은 실제 파이프라인 `runner.local`(preprocess → analyze → plan → render)로 만들었다.
  - 코드는 이 브랜치 worktree의 `worker/`이고, 모델·음악·스티커는 개발 저장소 것을 링크했다.
  - LLM 라우팅은 기본값이다(split·scenes는 `claude -p` API 키 sonnet, 나머지는 로컬 Ollama).
- 실행 환경:
  - `systemd-run --user --scope -p MemoryMax=17G -p MemorySwapMax=0` 안에서 `env -i HOME PATH PYTHONDONTWRITEBYTECODE=1 LD_LIBRARY_PATH=<venv nvidia cublas·cudnn·cu13>`로 실행했다.
  - 영상 한 편 동안 `runner.gpu_lock`으로 `/tmp/cutpick-gpu.lock`을 잡았다가 놓았다.
  - 키는 작업자 `load_env_file`로 프로세스 안에서만 읽었다.
- 비용: `claude -p` 응답의 `total_cost_usd`를 모았다.

| 원본 | 판정 | 숏폼(훅 제목) | 비용(USD) | 결과 |
| --- | --- | --- | --- | --- |
| `food-xian` | speech | 4편: "1위는 절대 놓치면 안 됩니다", "입에서 녹는 중국식 버거?", "새벽 6시부터 줄 서는 이유", "만두 속에 국물이 들어있다고?" | 0.0285 | 2·4편 씀 |
| `sport-surf` | speech | 3편: "바다에 둘러싸였는데 왜 두려워할까?", "엄마가 서핑을 싫어했던 이유", "평생 소속감을 찾아 헤맸다" | 0.0245 | 3편 씀(2편은 만들었다가 뺌, 6절) |
| `sport-ski` | speech | 2편: "슬로베니아 기준으로 큰 산이라고?", "제일 좋아하는 건 정상에서 끝까지" | 0.0168 | 둘 다 씀 |
| `sport-mtb` Mountain biking Downhill(Mountain Biking TV, CC BY 3.0, Commons 검토 2015-06-05) | silent | 1편, 훅 없음, 장면 모음 104초 | 0.0130 | 안 씀(훅·자막이 없어 매력이 약함) |
| `food-squid` Thai Basil Squid Stir Fry(Phan Rodighiero, CC BY 3.0) | speech | 1편, 훅 없음, 장면 모음 96초 | 0.0119 | 안 씀(같은 이유) |
| `travel-bled` Travel vlog Bled & Bohinj(Travel Optician, CC BY 3.0, `YouTubeReview` 2020-02-13) | silent | 2편, 훅 없음 | 0.0113 | 안 씀(같은 이유) |
| `food-yakiniku` Yakiniku Beef Restaurant(Japan Travel Rec, CC BY 3.0, Commons 1080p 변환본) | speech | 2편, 훅 없음 | 0.0142 | 안 씀(같은 이유) |

- 합계 0.1202달러(7편 실행). 쓴 세 원본만 합하면 0.0698달러다.
- 눈 확인: 숏폼마다 2~2.5초 간격 프레임을 모아 봤다.
  - 서핑: 채널 주인 본인과 어머니(원본 속 가족, 차 안)가 나온다. 바다 장면은 멀리 서퍼만 보인다.
  - 스키: 스노보더 뒷모습이 나오고 다른 스키어는 작게만 보인다.
  - 시안: 노점 요리사는 손과 몸통만 나오고 얼굴은 화면 밖이다. 뒤쪽 손님은 작게 보인다.
  - 모르는 행인이 크게 나오는 장면은 없었다.
- 알려진 흠: 받아쓰기 오류가 결과물에 그대로 남았다(시안 버거 편 "Nown as the Chinese burger", 원어는 "Known"). 원본 화면에 박힌 글자(가게 이름 카드, 고도 표시)는 그대로 보인다.

## 5. 웹용 파일
- git 밖 `/home/whoareryu/projects/short-form/frontend-assets/showcase/`에 편마다 네 파일을 두었다.
  - `short-<이름>.mp4`: 전체본, 540x960 H.264 CRF 33, AAC 48k. 크기 0.83~1.79MB.
  - `short-<이름>-preview.{mp4,webm}`: 8초 무음 360x640. 크기 0.13~0.34MB.
  - `short-<이름>.jpg`: 포스터.
  - 출처와 사람 등장 기록은 `credits.json`에 있다.
- 소개 화면에는 미리보기 세 파일을 `frontend/public/landing/short-<이름>.{mp4,webm,jpg}`로 넣었다. 이름은 `surf-belong`, `ski-run`, `ski-mountain`, `xian-burger`, `xian-dumpling`이다(처음 넣은 `surf-mom`은 6절에 따라 뺐다).
- `frontend/components/landing/media.ts`의 `CLIPS`·`CREDITS`·`GALLERY`·`HERO`를 바꿨다. `CREDITS`에는 `license`를 더했다.
- `LandingScreen.tsx` 꼬리 출처 문구는 세 가지를 바꿨다.
  - "사람이 나오지 않는 장면만"을 "모르는 행인이 크게 나오는 장면은 뺐어요"로 바꿨다.
  - "원작자가 추천한 것은 아니다", "요청하면 바로 내린다"는 말을 더했다.
  - 라이선스 표기를 편마다 `CC BY 3.0`·`CC BY 4.0`으로 적는다.
- 2026-12-17: 2배 화면에서 흐려 보여 미리보기를 540x960으로 다시 뽑았다(숏폼 5편은 전체본 `short-<이름>.mp4`에서 프레임 비교로 찾은 같은 8초 구간, 라떼 2편은 `devlog/out/queue/promo-20261214-f21df404-1/reel.mp4` 1080x1920의 0~7초·10~18초). webm(VP9 2패스)·mp4(H.264, 무음, faststart)·포스터(1초 지점)이고 파일당 0.34~0.59MB, 원본 대비 SSIM mp4 0.977~0.996, webm 0.962~0.991이다. 같은 날 만드는 순서 칸이 벡터 미니 화면으로 바뀌어 `short-flowers-light.*`(꽃 원본, 소개 화면에서 더 쓰지 않음)를 지우고 `media.ts`의 `CLIPS.light`·`CREDITS.flowers`와 꼬리 출처 줄을 뺐다.
- 2026-12-18(사용자 요청): 숏폼 5편 미리보기의 아래 받아쓰기 자막을 영어에서 한국어로 바꿨다.
  - 이전 실행의 EDL(`worker/out/showcase/<원본>/artifacts/edl/short-N.json`)에서 컷·훅 제목·색감·스티커는 그대로 두고, 미리보기 구간에 걸친 문장만 입말 한국어로 옮겼다. 문장 시각은 영어 낱말 시각에 맞췄고, 조각 나누기는 `plan.subtitles.chunk_sentence`(한 줄 16자, 두 줄)를 그대로 썼다. 두 줄 조각은 두 줄 길이가 비슷하도록 줄바꿈 자리만 옮겼다.
  - `render_short`(하이라이트 자막, Pretendard ExtraBold)로 `worker/samples/showcase/<원본>.webm`에서 전체본을 다시 그리고, 전에 쓴 구간(서핑 0초, 스키 3·5초, 시안 4·8초부터 8초)을 540x960 무음으로 뽑았다. mp4는 H.264 2패스로 이전 비트레이트를 목표로, webm은 VP9 2패스 550k, 포스터는 1초 지점이다. 크기는 이전과 비슷하다(mp4 0.34~0.59MB, webm 0.52~0.55MB).
  - 고유명사는 소리대로 적었다: Krvavec 크르바베츠, 肉夹馍 로우자모, 樊记 판지, 灌汤包子 관탕바오즈. 영어 받아쓰기 오류("Nown")는 번역하면서 없어졌다.
  - 확인: 편마다 0.5초 간격 프레임 시트로 자막이 잘리거나 넘치지 않는지 봤고, 자막 영역을 RapidOCR(`devlog/ocrcheck.rapidocr_read`)로 mp4·webm 160장을 읽어 영문 낱말이 없음을 확인했다(같은 검사가 이전 파일에서는 "favorite things"를 읽었다). 원본 화면에 박힌 고도 표시(예: "1,450 METERS")는 그대로다.
  - CC BY: 번역 자막을 넣은 것은 "편집됨"에 들어간다. CC BY 3.0은 번역을 2차 저작물(Adaptation)로 보고 쓰임을 밝히라 하고(3(b)·4(b)), CC BY 4.0은 바꿨으면 바꿨다고 표시하라 한다(3(a)(1)(B)). 지금 꼬리 문구("CC BY 영상으로 CutPick이 만든 결과물을 잘라 쓴 것")가 바꿨다는 표시이고, 번역까지 밝히려면 `SiteFooter.tsx` 문구에 "한국어 번역 자막"을 더한다.
- 더 쓰지 않게 된 옛 클립(`short-wicklow-*`, `short-camping-*`, `short-flowers-lantana`)은 지웠다. `short-flowers-light`는 만드는 순서 칸(`Steps.tsx`)이 계속 썼다가 2026-12-17에 지웠다(위 줄).

## 6. 뺀 편 (2026-12-16, 사용자 결정)
- "엄마가 서핑을 싫어했던 이유"(`surf-mom`, `sport-surf` 2편)를 소개 화면에서 뺐다. 원작자가 아닌 가족(원작자 어머니)의 얼굴이 차 안에서 크게 나온다. 원작자 본인은 스스로 CC BY로 공개했지만 어머니의 동의는 확인할 수 없다.
- `media.ts`의 `CLIPS`·`GALLERY`에서 지우고 `frontend/public/landing/short-surf-mom.*`을 지웠다. 첫 화면 다섯 장(`HERO`)에는 원래 없었다. 갤러리는 숏폼 5편과 홍보 영상 2편, 끝의 "영상 올리기" 칸이다.
- git 밖 `frontend-assets/showcase/`에서도 이 편의 파일을 지우고 `credits.json`에 뺀 까닭을 적었다.

## 7. 남은 일
- Pexels·Pixabay를 쓰려면 사용자가 키를 만들어 `studio/.env`에 `PEXELS_API_KEY=`·`PIXABAY_API_KEY=`로 넣어야 한다. 아직 이 키를 읽는 코드는 없다.
- Commons 검토가 비어 있는 세 원본은 Commons 검토자가 다르게 판정하면 다시 확인한다.
