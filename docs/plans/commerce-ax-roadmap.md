# 커머스 숏폼 AX 로드맵 (3주)

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 승인됨 (2026-12-15, Q1·Q2·Q4~Q8 추천안, Q3은 @cutpick.devlog(현재 @cutpick.ai)에 함께). 기간 2026-12-16 ~ 2027-01-05(3주).

## 0. 목표와 원칙

최종 목표: CutPick을 만들면서 "AX 팀과 협업한 제작 자동화 과제 발굴 및 적용"을 보여 준다. 포트폴리오와 실제 운영 둘 다를 노린다(사용자 결정 2026-12-15).

작업 방식(사용자 선호)
- 단계마다 통과 조건을 **기계가 재는 지표**(`harness/checks/`의 검사, 이름·기준값 고정)로 먼저 정한다. 기준값은 검사 파일 안 `THRESHOLDS` 한곳에 둔다(`promo_check.py`와 같은 방식). 지표 이름은 이 문서가 원본이라 바꾸지 않는다.
- 묶음마다 서브에이전트 하나, 브랜치 하나, PR 하나로 병렬 진행한다. 묶음끼리 파일이 겹치지 않게 나눴다. 사람 확인은 PR 승인 한 번.
- AX 증거: 과제마다 **자동화 전 수작업 시간 vs 자동화 후 시간**을 잰다(6장). 수작업 시간은 사람이 한 번 실제로 해 보고 잰 값, 자동 시간은 실행 시간 + 사람 검토 시간이다. 추정값은 쓰지 않는다.

지켜야 할 원칙(위반은 검사로 막고, 막을 수 없는 것은 사람 확인 항목에 둔다)
1. 변형 영상의 인물은 **AI 가상 캐릭터나 서면 동의받은 사람만**. 실존 인물 얼굴 바꾸기 금지. 검사: `unknown_faces` = 0.
2. 레퍼런스 영상은 **권리가 있는 것만**(자체 제작, CC, 허락). 구성·리듬(샷 길이, 비트, 카메라 움직임)만 참고하고 화면을 복제하지 않는다. 검사: `rights_manifest` = 1.0.
3. 플랫폼 스크래핑 금지. **공식 API만**(YouTube Data API, NAVER API HUB 쇼핑인사이트, Instagram Graph API). 남의 영상은 내려받지 않는다.
4. 어필리에이트·광고 표시(공정위 「추천·보증 등에 관한 표시·광고 심사지침」)를 **자동 삽입**: 영상 내내 "광고" 표시, 캡션 첫 줄에 경제적 이해관계 문구. 정확한 문구는 지침 원문을 사람이 확인해 고정한다(확인 필요).
5. 생성 콘텐츠에 **AI 표시**(영상 내내 배지 + 캡션). 지금 devlog 가상 상품 릴스의 `BADGE`·`DISCLOSURE` 규칙을 그대로 넓힌다.
6. 실존 브랜드 사칭 금지. 가상 브랜드는 지금처럼 지어낸 이름, 실존 브랜드는 서면 허락과 그 브랜드가 준 자산만.
7. GPU는 운영 작업자와 공유한다. 생성 작업은 `/tmp/cutpick-gpu.lock`(`CUTPICK_GPU_LOCK`)을 잡고, 한가한 시간(기본 01:00~07:00)에만 대량으로 돈다. 못 잡으면 건너뛴다(`devlog.promoreel`과 같은 규칙).

## 1. 역량 ↔ 지금 자산 ↔ 빈칸

| # | 역량 | 지금 자산(코드 기준) | 빈칸 |
| --- | --- | --- | --- |
| 1 | 커머스 데이터·숏폼 트렌드로 바이럴 포인트(훅·포맷·구성) 발굴 | 우리 계정 성과만 있다: `devlog/insights_report.py`(조회·도달·좋아요·저장·공유·시청 시간 스냅숏, 주간 형식별 비교), `devlog/hashtags.py`(묶음 교체). 외부 트렌드 수집은 없다 | YouTube Data API 수집, NAVER API HUB 쇼핑인사이트 수집, 바이럴 요소 분류 체계(2장), LLM 태깅과 정답 세트 |
| 2 | 콘셉트·스크립트·스토리보드 기획을 데이터로 축적 | `worker/llm/compose.py`의 `Storyboard`(훅·장면·끝 카드·음악, pydantic strict), `devlog/promoreel.py`의 `Concept`(브랜드·상품·프롬프트·샷). 만든 뒤 버려지고 쌓이지 않는다 | 기획 스키마(concept/script/storyboard, 3장)와 저장소, 근거(트렌드 ID) 연결, 성과 연결 |
| 3 | 스토리텔링 AI 채널의 캐릭터 세계관 시리즈 | 없다. devlog 규칙은 생성 사진에 사람·손을 금지한다 | 캐릭터 바이블·시리즈 스키마, 얼굴 일관성 검사(`worker/faces`의 YuNet·SFace 재사용), devlog 규칙 개정(Q3: @cutpick.ai에 함께 올리므로 AI 가상 캐릭터만 예외) |
| 4 | AI 영상 제작·레퍼런스 기반 변형 대량 생산·표준화 | FLUX.1-schnell NF4 사진(`devlog/imagegen/gen.py`, RTX 5060 Ti 16GB), Wan2.2-TI2V-5B 받아 둠(`~/.cache/huggingface`, 측정 전, 측정 스크립트 `/tmp/claude-1000/s/765868460726/scratchpad/wan/i2v.py`), 사진 → 홍보 영상 렌더(`worker/render/promo.py`, TTS `worker/tts/`, 음악 `worker/render/music.py`), 장면 나누기(`worker/plan/silent.py` 화소 차이), 검사 `harness/checks/promo_check.py`, GPU 잠금 | 샷 분해·교체 행렬·제품 합성, 영상 클립 장면, 제품 일치도·얼굴 일관성 검사, 버전 관리 프롬프트 라이브러리, 품질 체크리스트 |
| 5 | 어필리에이트·인하우스 계정 운영과 성과 분석 → 다음 기획 | 인하우스 = @cutpick.ai 자동 게시(`devlog/publish.py`, 대기열 `devlog/reelqueue.py`, 12:00·19:00), 매일 09:00 인사이트 보고·월요일 주간 보고(슬랙) | 어필리에이트 계정(Q2), 판매·전환 측정(Q1), 기획 태그 ↔ 성과 연결, 다음 기획 제안 규칙 |

## 2. 바이럴 요소 분류 체계

값은 닫힌 목록이다. 태깅과 기획은 이 목록 값만 쓴다(검사 `tag_schema_valid`). 1주차 정답 세트를 만들며 값을 고치고 버전(`taxonomy_version`)을 올린다. v2(2026-12-15, 사용자 승인): 정답 60편 중 약 25편이 커머스 밖 영상(영화 요약·예고편·뉴스·예능·음원)이라 맞는 값이 없었고, 영화 홍보 영상도 만들 계획이라 hook 3개·format 6개·cta 1개를 더했다. v3(같은 날, 사용자 승인): 메타데이터로 첫 장면을 알 수 없는 영상(60편 중 23편)에서 hook을 찍게 되어 hook `unclear`(판단 불가)를 더했다. 태깅 전용(`tag_only`)이라 기획 hook에는 쓰지 않는다. v4(같은 날, 사용자 승인): 상품 하나를 광고처럼 보여 주는 영상에 맞는 format이 없어(라벨 작업자 3명이 세 번 모두 보고) format `product_showcase`(단일 상품 소개)를 더했다. 정의는 `studio/library/taxonomy.json`.

```json
{
  "taxonomy_version": 4,
  "hook": ["question", "reversal", "pain_point", "result_first", "number_list",
           "comparison", "pov", "sensory_asmr", "unboxing_open", "skit_line", "trend_sound",
           "iconic_scene", "curiosity_gap", "social_proof", "unclear"],
  "format": ["unboxing", "before_after", "how_to", "review_list", "comparison_test",
             "skit", "pov", "asmr", "haul", "character_episode", "ugc_testimonial", "product_showcase",
             "trailer_teaser", "story_recap", "show_clip", "news_report", "info_explainer", "music"],
  "beat": ["hook", "context", "problem", "product_reveal", "demo", "proof",
           "twist", "result", "cta"],
  "pace": ["slow", "medium", "fast"],
  "voice": ["none", "narration_ai", "narration_human", "dialogue", "text_only"],
  "cta": ["none", "search", "profile_link", "comment", "follow", "purchase_link", "watch"]
}
```
- 훅: 첫 2초에 무엇으로 붙잡는가. 예) `question` "이거 진짜 말차야?", `result_first` 결과 화면부터, `pain_point` "아침마다 이거 때문에…".
- 구성 비트: 영상을 시간 구간으로 나눈 순서(`[{beat, start, end}]`). 예) `hook → problem → product_reveal → demo → result → cta`.
- 한계: 남의 영상은 내려받지 않으므로 외부 트렌드는 **메타데이터**(제목·설명·태그·길이·조회·좋아요·댓글·게시 시각·채널 구독자)로만 태깅한다. 구성 비트는 권리 있는 레퍼런스(자체·CC)에서만 뽑는다.

트렌드 항목 한 건(수집 + 태깅):
```json
{"source": "youtube", "id": "VIDEO_ID", "fetched_at": "2026-12-16T01:00:00+09:00",
 "title": "...", "duration_s": 34, "views": 120000, "likes": 5300, "comments": 210,
 "channel_subs": 18000, "published_at": "2026-12-10", "category": "26",
 "tags": {"hook": "question", "format": "comparison_test", "cta": "comment"},
 "tagger": "claude@prompt:tag-trend@v2"}
```
- `views_per_sub`(구독자 대비 조회수)는 YouTube 개발자 정책 III.E.4.h(API 데이터로 새·파생 지표 만들기 제한)에 걸릴 수 있어 정책상 뺐다. 순위는 API 원래 값 `views`(같으면 `published_at` 최신)로 매긴다.

## 3. 기획 데이터 스키마(초안)

원본은 pydantic(strict, `extra="forbid"`, `worker/llm/compose.py`와 같은 방식). 저장은 가장 단순한 길: 기획 하나 = JSON 파일 하나(`studio/library/plans/<id>.json`, git에 커밋). 외부 API 원자료는 git 밖(`studio/data/`, Q6). DB·백엔드 BC는 3주 안에는 만들지 않는다(서비스 기능으로 열 때 `new-bc` 절차로).

```json
{
  "concept": {
    "id": "c-20261217-matcha-01", "taxonomy_version": 4,
    "brand": {"kind": "virtual", "name": "소소말차"},
    "product": {"name": "말차 라떼 스틱", "category": "차", "asset_ids": ["p-001"]},
    "target": "20~30대 직장인, 아침 커피 대신",
    "angle": "커피 대신 말차로 바꾸면 아침이 덜 쓴다",
    "hook": "question", "format": "comparison_test", "cta": "search",
    "evidence": ["yt:VIDEO_ID_1", "yt:VIDEO_ID_2", "naver:50000004:말차"],
    "disclosure": {"ai": true, "ad": false, "affiliate": false}
  },
  "script": {
    "concept_id": "c-20261217-matcha-01", "prompt_ref": "script@v2",
    "lines": [
      {"beat": "hook", "text": "이 초록색, 진짜 말차야?", "seconds": 1.8},
      {"beat": "demo", "text": "우유 위로 초록 폼이 한 겹 더", "seconds": 2.4},
      {"beat": "cta", "text": "소소말차, 검색해 보세요", "seconds": 2.0}
    ]
  },
  "storyboard": {
    "concept_id": "c-20261217-matcha-01", "reference_id": "ref-own-003",
    "shots": [
      {"n": 1, "beat": "hook", "seconds": 1.8, "camera": "push_in",
       "subject": {"character": "ch-mina", "product": "p-001", "background": "bg-office-desk"},
       "render": "i2v", "prompt_ref": "shot-i2v@v1"},
      {"n": 2, "beat": "demo", "seconds": 2.4, "camera": "static",
       "subject": {"character": null, "product": "p-001", "background": "bg-kitchen-morning"},
       "render": "still_motion", "prompt_ref": "shot-still@v3"}
    ]
  }
}
```

캐릭터 바이블과 시리즈:
```json
{
  "character": {
    "id": "ch-mina", "kind": "ai_virtual", "consent": null,
    "name": "미나", "age_look": "20대 후반", "role": "아침이 늘 바쁜 회사원",
    "personality": ["덤벙대지만 솔직함", "말끝을 올림"],
    "look": {"hair": "short black bob", "outfit": "beige cardigan", "palette": ["#E8DCC8", "#2F5D50"]},
    "reference_images": ["studio/library/characters/ch-mina/ref-1.png"],
    "face_embedding": "studio/library/characters/ch-mina/sface.npy",
    "voice": "supertonic:F1@1.15",
    "never": ["실존 인물 닮게", "의료·효능 주장", "다른 브랜드 언급"]
  },
  "series": {
    "id": "s-morning-rescue", "title": "미나의 아침 구조대", "characters": ["ch-mina"],
    "world": "매 화 아침 문제 하나를 제품 하나로 푼다",
    "rules": ["한 화 20초 이하", "첫 2초 문제 상황", "끝은 다음 화 예고 한 줄"],
    "episodes": [{"n": 1, "concept_id": "c-20261217-matcha-01", "cliffhanger": "내일은 지각 직전"}]
  }
}
```
- 캐릭터 `kind`는 `ai_virtual` 또는 `consented_person`(이때 `consent`에 동의서 위치·범위·기한 필수). 검사 `series_continuity`가 에피소드·샷의 캐릭터 ID가 바이블에 있는지, `never` 위반 단어가 대사에 없는지 본다.

## 4. 변형 대량 생산 파이프라인(초안)

```
레퍼런스(권리 기록 필수) ─> 샷 분해 ─> 샷 표 ─> 교체 행렬 ─> 샷 생성 ─> 조립·렌더 ─> 검사 ─> 대기열
 ref-*.mp4 + rights.json    화소 차이 컷      길이·비트·카메라   캐릭터×제품×배경   FLUX 스틸/합성      worker render.promo   harness     devlog/reelqueue
                            (worker/plan/     슬롯(인물·제품·    에서 N개 표본      Wan i2v(GPU 잠금)   + TTS·음악           지표 전부
                             silent.py 재사용) 배경) LLM 라벨
```
1. **레퍼런스**: 자체 촬영 또는 CC(`devlog/sources.py`의 `SOURCE_CREDITS` 같은 방식으로 출처·라이선스 기록). 권리 기록이 없으면 다음 단계로 가지 않는다.
2. **샷 분해**: 컷 시각, 샷 길이, 카메라 움직임, 비트 위치만 뽑는다. 화면 내용은 가져오지 않는다.
3. **교체 행렬**: 슬롯마다 후보(캐릭터 ≤ 3, 제품 ≤ 5, 배경 ≤ 6). 전체 곱 대신 각 값이 고르게 나오도록 N개를 뽑는다(같은 조합 중복 없음).
4. **샷 생성**
   - 제품: 생성하지 않고 **실제 제품 사진을 잘라 합성**한다(배경 제거 → FLUX 배경 위). 제품 모양·로고가 바뀌지 않게 하는 가장 단순한 길이다.
   - 캐릭터: 바이블 기준 이미지로 시작 프레임을 만들고 Wan i2v로 움직인다(시작 프레임의 얼굴이 이어진다). 얼굴 일관성은 생성 후 SFace로 거른다.
   - 움직임이 필요 없는 샷은 지금 홍보 영상처럼 정지 사진 + 확대·이동(`still_motion`).
5. **조립·렌더**: `worker/render/promo.py`와 TTS·음악을 그대로 쓴다. 영상 클립 장면은 지금 렌더가 받지 못하므로 선택 인자를 더한다(worker 변경, promo-curiosity 5단계 머지 뒤, 7장).
6. **검사 → 대기열**: 5장 지표를 모두 통과한 편만 `devlog/reelqueue` 방식 대기열에 넣는다.

로컬 도구 한계와 유료 전환 조건
| 한계(예상, 측정으로 확인) | 대응 |
| --- | --- |
| Wan2.2-TI2V-5B는 16GB에서 텍스트 인코더를 내렸다 올려야 하고, 클립 하나가 몇 분 걸릴 수 있다 | 1주차 측정(`i2v_seconds_per_clip`, `i2v_peak_vram_gib`). 느리면 클립 길이 2~3초·해상도 낮춤·영상당 i2v 샷 ≤ 2 |
| 손·사람 동작, 글자, 같은 캐릭터를 여러 배경에 넣기 | 손·글자 샷은 만들지 않는다(체크리스트). 캐릭터는 i2v 시작 프레임 방식 + 거르기 |
| FLUX.1-schnell은 참조 이미지 조건이 없다 | 제품은 합성, 캐릭터는 거르기. 참조 조건 모델(Kontext 등)은 라이선스 확인 전에는 쓰지 않는다 |

유료 API(Veo·Kling·Runway 등)는 아래 중 하나일 때만, 사람이 정한 예산(Q5) 안에서:
- 로컬이 2주차 지표 `product_fidelity` 또는 `face_consistency`를 같은 입력 3회 시도로도 못 넘는다.
- `variant_throughput`이 목표의 절반 아래다.
- 비교 방법: 같은 레퍼런스 5샷을 로컬과 후보 API로 만들어 **같은 검사 지표 + 초당 비용 + 약관(상업 이용·생성물 권리)** 표로 비교하고 사람이 고른다. 가격·약관은 비교 시점에 각 공식 페이지에서 확인한다.

## 5. 3주 단계

공통: 새 코드는 새 폴더 `studio/`(Q4, `devlog/`처럼 `worker/.venv`로 돌고 worker 모듈을 import해 재사용, worker 파일은 따로 PR). GPU 생성은 `devlog/imagegen/.venv`를 같이 쓴다. 검사는 `harness/checks/`에 두고 `harness/tests/`에 위반 사례로 실제 실패하는 테스트를 넣는다. 테스트는 가짜 API·가짜 claude·가짜 생성기로 돌고, 실제 생성물 지표는 `docs/review-verification/commerce-ax.md`에 실제로 돌린 것만 적는다. 모든 PR은 `scripts/check.sh` 통과.

### 1주차(12-16 ~ 12-22): 데이터·분류·기획 스키마, 로컬 생성 측정
| 묶음 | 만들 것 | 통과 지표(이름 = 기준) | 검증 방법 |
| --- | --- | --- | --- |
| 1A 트렌드 수집 | `studio/trends.py`: YouTube `videos.list`(mostPopular, KR)·`search.list`(최근 30일, 짧은 영상) → 상세 `videos.list`. NAVER API HUB 쇼핑인사이트(분야별 트렌드 `POST https://naverapihub.apigw.ntruss.com/shopping/v1/categories`, 헤더 `X-NCP-APIGW-API-KEY-ID`·`X-NCP-APIGW-API-KEY`, 주 단위 12개월. 출처 https://api.ncloud-docs.com/docs/naver-api-hub-shopping-insight-categories). `studio/data/*.jsonl`(git 밖) | `trend_items` ≥ 500(중복 없는 영상, 범주 ≥ 5), `quota_units_per_day` ≤ 8000(기본 할당 10000 안), `shopping_series` ≥ 10 | `harness/checks/trend_check.py`가 jsonl 개수·중복·필드를 센다. 할당 사용량은 호출 기록으로 센다 |
| 1B 분류·태깅 | 2장 분류 체계 `studio/library/taxonomy.json`, 태깅 `claude -p`(프롬프트 `tag-trend@v2`, v1은 기록용) | `tag_schema_valid` = 1.0, `tag_agreement_hook` ≥ 0.70, `tag_agreement_format` ≥ 0.80(정답 60편 대비 일치율, Cohen κ도 기록. 정답은 페르소나 3명 다수결 `studio/library/labels/gold-v4.csv`, 2026-12-15 통과: hook 0.80·format 0.87, 기록 `docs/review-verification/studio-tag-gold.md`) | `harness/checks/tag_check.py <정답.jsonl> <태깅.jsonl>` |
| 1C 기획 스키마·생성 | 3장 pydantic 모델 `studio/schema.py`, 기획 생성 `studio/plan.py`(트렌드 상위 태그 + 쇼핑 키워드 → concept·script·storyboard) | `plan_schema_pass_first` ≥ 0.90, `plan_schema_pass` = 1.0(한 번 다시 묻기 뒤), `plan_grounded` = 1.0(근거 ID ≥ 3, 분류 체계 값만). 표본 20건 | `harness/checks/plan_check.py <폴더>` |
| 1D 권리·표시 규칙 | `studio/rights.json`(자산별 출처·라이선스·동의), 표시 문구 상수 | `rights_manifest` = 1.0 | `harness/checks/rights_check.py`(기록 없는 자산이 있으면 실패, 위반 사례 테스트) |
| 1E 로컬 생성 측정 | Wan i2v 측정 스크립트를 `studio/gen/`로 옮겨 GPU 잠금 추가, 5초 720p·3초 480p 측정 | 측정값 기록: `i2v_seconds_per_clip`, `i2v_peak_vram_gib` ≤ 15.0. 채택 기준(안): 3초 클립 ≤ 300초면 로컬 i2v 채택, 아니면 `still_motion` 위주 | 한가한 시간에 실제 실행, 결과는 검증 기록 |

NAVER 보류(사용자 결정 2026-12-15): 당분간 YouTube만 모은다(`studio.trends --youtube`). 쇼핑 분야 추세는 보조 신호라 1주차 진행에 지장이 없다. 키를 받으면 `--naver`로 더한다.

사람이 할 일: YouTube Data API 키, NAVER API HUB 인증 정보(네이버 클라우드 플랫폼 콘솔 → All Services → Application Services → NAVER API HUB → Application 등록 → API 관리 → 인증 정보)를 `studio/.env`(git 무시)의 `NAVER_API_HUB_KEY_ID`·`NAVER_API_HUB_KEY`에(YouTube는 `YOUTUBE_API_KEY`). NAVER API HUB 요금·무료 호출 한도는 확인하지 못했다(확인 필요, 키 발급 때 콘솔에서 확인), 정답 라벨 60편(사용자 결정 2026-12-15로 서브에이전트 페르소나 3명이 붙였다. 그래서 수작업 기준 시간은 재지 못했다), 수작업 기획서 1건 작성 시간 재기, Wan 측정 실행 승인.

### 2주차(12-23 ~ 12-29): 변형 생산·캐릭터·품질 검사
| 묶음 | 만들 것 | 통과 지표(이름 = 기준) | 검증 방법 |
| --- | --- | --- | --- |
| 2A 샷 분해·행렬 | `studio/shots.py`(컷은 `worker/plan/silent.py` 화소 차이 재사용, 슬롯 라벨은 `claude -p` 이미지), `studio/matrix.py` | `shot_split_f1` ≥ 0.85(레퍼런스 3편 사람 표시 컷, ±0.2초. 사용자 결정 2026-12-15로 페르소나 3명 다수결 `studio/library/shots/`, 2026-12-15 통과: 0.9778), `matrix_unique` = 1.0 | `harness/checks/shot_check.py`, 기록 `docs/review-verification/commerce-ax.md` 2A |
| 2B 생성·조립 | `studio/gen/`(배경 FLUX, 제품 합성, i2v), `studio/variants.py`(밤 배치, GPU 잠금), worker `render.promo` 클립 장면 선택 인자(별도 worker PR) | `variant_throughput` ≥ 20편/6시간(잠금 대기 시간은 따로 기록), `disclosure_present` = 1.0(AI 배지·광고 표시가 전 구간 + 캡션 첫 줄. 대가 없는 가상 상품 예시는 "광고" 없이 "AI 생성 · 가상 상품", 실제 광고주 영상(`ad` 참)만 "광고"를 더한다. 공정위 원문 확인은 실제 광고주 영상을 만들 때, 사용자 결정 2026-12-16) | 실제 밤 배치 1회, `harness/checks/disclosure_check.py`(메타·캡션·배지 영역 화소 비교) |
| 2C 품질 지표 | `harness/checks/variant_check.py`: 제품 일치도, 얼굴 일관성, 모르는 얼굴 | `product_fidelity`: 샷의 제품 영역과 기준 제품 사진의 DINOv2 코사인 ≥ τ인 샷 비율 ≥ 0.90. τ는 보정 세트(같은 제품 다른 사진 vs 같은 범주 다른 제품)의 동일 오류율 지점으로 2주차 첫날 정해 `THRESHOLDS`에 고정. CLIP-I는 보조 기록만. 샷은 제품 마스크(BiRefNet) 안 Lab 색 히스토그램 거리 ≤ 색 문턱도 함께 넘어야 통과한다(DINOv2가 색만 다른 제품을 가르지 못해 더함, 사용자 결정 2026-12-15). 색 문턱도 같은 보정 세트의 동일 오류율 지점 / `face_consistency`: 캐릭터 기준 얼굴과 SFace 코사인 ≥ 0.363(`worker/faces/tracks.py` 같은 사람 기준) 프레임 비율 ≥ 0.90 / `unknown_faces` = 0 / 흰색·반투명 상품 기준은 보류(사용자 결정 2026-12-16): 실제 상품 사진이 생길 때까지 지금 τ·색 문턱(무리 구분 없음)을 그대로 쓴다. 다시 잴 조건: 실제 상품(직접 찍은 사진, 흰·반투명 용기 포함)과 그 i2v·합성 샷으로 보정 세트를 다시 만들 수 있을 때, 또는 흰·반투명 상품 편이 `product_fidelity` 0.90에 막힐 때 | 위반 사례(다른 제품, 다른 얼굴)로 실패 확인 |
| 2D 캐릭터·시리즈 | 캐릭터 2명 바이블, 시리즈 1개 5화 기획. devlog 규칙 문서 개정(`docs/devlog-CLAUDE.md`, `devlog/CLAUDE.md` 규칙 절): 생성 이미지의 "사람 없음" 규칙에 AI로 만든 가상 캐릭터만 예외, 실존 인물 닮음 금지, 영상 내내 "AI 캐릭터" 표시, 캡션 첫 줄 안내. 개정은 이 단계 구현 PR에서 하고 이 로드맵 PR에서는 하지 않는다 | `series_continuity` = 1.0, 시리즈 5화가 2C 지표 통과 | `plan_check.py`에 시리즈 검사 추가 |
| 공통 | 완성 영상 품질 | promo_check 재사용: `line_match`, `hook_voiced`, `max_gap`, `sync_offset`, `total_seconds`(기준값·5편 통과율 규칙은 `docs/design/promo-curiosity.md` 3장 그대로) | `worker/.venv/bin/python -m harness.checks.promo_check` |

지표 근거: DINO 자기지도 특징은 같은 범주 안 개체 차이를 CLIP보다 잘 가른다(DreamBooth 논문이 개체 충실도에 DINO, 보조로 CLIP-I를 쓴 방식). 절대 기준값은 모델·자르기에 따라 달라 보정 세트로 정한다.

사람이 할 일: DINOv2·CLIP·배경 제거 모델 받기 승인(라이선스 확인 뒤 `docs/design/third-party-assets.md`에 기록), 레퍼런스 영상 3편(자체 촬영 권장) 컷 표시, 제품 사진(직접 산 제품 직접 촬영 또는 가상 상품), 완성 5편 시청 판정, 유료 비교가 필요하면 예산 결정.

### 3주차(12-30 ~ 2027-01-05): 운영·성과 루프·포트폴리오
| 묶음 | 만들 것 | 통과 지표(이름 = 기준) | 검증 방법 |
| --- | --- | --- | --- |
| 3A 게시 | 변형 대기열을 인하우스(@cutpick.ai) 12:00 자리에 연결(지금 `promo-` 앞머리 방식), 표시 자동 삽입 | `posts_published` ≥ 7 / `posts_ungated` = 0(게시 전 검사 `pass` 참 기록이 없거나 게시 파일 sha256이 그 기록과 다른 변형 게시 수) / `daily_extra` ≤ 1(날짜마다 변형 게시 수와 12:00 자리 게시 수의 최댓값) | `harness/checks/post_check.py`: `posts.json`과 검사 기록(`gate.jsonl`) 대조 |
| 3B 성과 연결 | 게시물 ↔ 기획 ID ↔ 태그 연결, `insights_report` 주간 보고에 태그별 성과와 다음 기획 제안(숫자 규칙, LLM 안 씀) 추가 | `insights_coverage` ≥ 0.95, `loop_report` = 참(주간 보고에 태그별 표와 제안이 자동으로 나옴), `suggestion_hit`은 기록(n ≥ 6이면 ≥ 0.5, 미만이면 판정 보류로 적는다) | `harness/checks/loop_check.py`, 실제 월요일 보고 |
| 3C 포트폴리오 | 사례 문서(`docs/review-verification/commerce-ax.md`), 지표 대시보드(정적 HTML, `studio/dashboard.py`), AX 과제 목록과 절감 시간(6장) | `ax_tasks_measured` = 6장 과제 수(모두 수작업·자동 분 기록), `portfolio_artifacts` = 3 | 파일 존재·필드 검사 |

사람이 할 일: 판매·전환 측정 결정(Q1)과 필요한 가입, 어필리에이트 계정 결정(Q2), 포트폴리오 공개 범위 확인.

## 6. AX 과제 목록(측정 항목)

| 과제 | 자동화 전(사람이 1회 재기) | 자동화 후 | 담당 묶음 |
| --- | --- | --- | --- |
| 트렌드 리서치(쇼츠 60편 훅·포맷 정리) | 정답 라벨 작업 시간 | 수집+태깅 실행 + 검토 | 1A·1B |
| 쇼핑 키워드 조사(10개 분야) | 데이터랩 화면에서 옮겨 적기 | API 수집 실행 | 1A |
| 기획서 1건(콘셉트·스크립트·스토리보드) | 손으로 1건 | 생성 + 검토 | 1C |
| 캐릭터 바이블 + 시리즈 5화 기획 | 손으로 1화 × 5 | 생성 + 검토 | 2D |
| 변형 영상 1편 제작 | 편집 도구로 1편 | 배치 처리량에서 편당 시간 + 검토 | 2B |
| 품질·표시 검수 1편 | 체크리스트 눈 확인 | 검사 실행 | 2C·1D |
| 성과 정리·다음 기획 제안 | 앱에서 옮겨 적고 판단 | 주간 보고 자동 | 3B |

## 7. 표준화 산출물
- **프롬프트 라이브러리**: `studio/library/prompts/<이름>@v<N>.json`(`{id, version, text, variables, model, passed_metrics}`). 바꾸면 새 버전 파일, 옛 파일은 지우지 않는다. 기획·샷이 `prompt_ref`로 버전을 가리켜 성과와 프롬프트를 이을 수 있다. md가 아니라 JSON인 까닭: 문서 그래프 규칙 밖에 둔다.
- **워크플로우**: 4장 파이프라인의 명령 순서를 `studio/README` 대신 이 문서와 `studio/` 폴더 문서(만들 때 `docs/studio-CLAUDE.md` + 심볼릭 링크)에.
- **품질 체크리스트**(검사로 못 재는 것만 사람이): 손·글자 깨짐, 제품이 물리적으로 말이 되는가, 캐릭터 말투가 바이블과 맞는가, 과장 표현. 나머지는 검사 지표.
- **검사 도구**: `trend_check`, `tag_check`, `plan_check`, `rights_check`, `shot_check`, `variant_check`, `disclosure_check`, `loop_check`, `prepost_check`, `post_check` + 기존 `promo_check`. 이름·기준값은 이 문서 5장.

## 8. 계정 운영과 성과 루프
- 인하우스 = 지금 @cutpick.ai. 개발 일지(19:00)·전후 비교와 가상 상품(12:00)은 그대로 두고, 변형 영상과 AI 캐릭터 시리즈(Q3 결정)는 12:00 대기열에 섞는다. 하루 게시 수는 늘리지 않는다(스팸 판정 위험).
- 어필리에이트 = 열린 질문(Q2). 정해지기 전까지 코드는 표시 삽입(`ad`, `affiliate` 플래그)까지만 만든다.
- 루프: 게시 → 09:00 스냅숏 → 월요일 주간 보고에 태그(훅·포맷·CTA)별 조회 중앙값·저장·공유 → 상위 태그 조합을 다음 주 기획 입력으로(`plan.py`가 읽는다) → 다음 주 `suggestion_hit`. 표본이 작아(3주 약 20편) 통계적 결론은 내지 않고 판정 보류를 그대로 적는다.

## 9. 진행 중인 일과의 순서·의존
| 진행 중인 일 | 관계 | 순서 |
| --- | --- | --- |
| 홍보 영상 개편(`docs/plans/promo-curiosity.md`, 1-1단계 PR #33) | 변형 렌더가 `worker/render/promo.py`·`worker/tts/fit.py`·음악을 그대로 쓰고, 같은 파일을 개편이 크게 바꾼다 | 1주차는 겹치지 않는다. 2B의 worker 클립 장면 인자는 개편 5단계(하드 컷·박자) 머지 뒤. 그 전에는 `still_motion`만으로 2주차 지표를 잰다 |
| LLM 혼합 라우팅(PR #31, 승인·머지됨 2026-12-15) | 태깅·기획·슬롯 라벨이 `claude -p`(`worker/llm/claude_cli.py`)를 쓴다 | 내부 도구라 지금 기본(내 로그인)으로 시작하고, 라우팅이 머지되면 그 기본값을 따른다. `worker/llm/`은 이 로드맵에서 고치지 않는다 |
| split 보정 실험(진행 중) | 긴 영상 숏폼 분할 쪽. 샷 분해는 `worker/plan/silent.py`를 import만 한다 | 독립. `worker/plan/`은 고치지 않는다 |
| 운영 준비 P0~P2(`docs/plans/ops-readiness-2026-12.md`) | GPU·작업자 공유, 알림, 개인정보 | 운영 P0가 먼저. 생성 배치는 GPU 잠금 + 한가한 시간이라 운영 작업을 밀지 않는다. 백엔드·화면은 3주 동안 바꾸지 않아 겹치지 않는다 |
| 인사이트 보고(PR #30, 머지됨 ca113c1) | 3B가 주간 보고를 넓힌다 | 의존 없음. 3B는 `devlog/insights_report.py` 위에서 바로 시작한다 |

## 10. 위험과 대응
| 위험 | 대응 |
| --- | --- |
| 메타데이터만으로는 훅·구성을 정확히 모른다 | 외부 트렌드는 훅·포맷·CTA만, 구성 비트는 권리 있는 레퍼런스에서만. `tag_agreement`가 기준 아래면 그 태그 칸은 쓰지 않는다 |
| YouTube 할당·약관(API 데이터 보관 기한) | 하루 8000 단위 상한, 원자료 git 밖, 보관 기한 규칙은 YouTube API 개발자 정책을 사람이 확인(Q6) |
| 쇼핑인사이트는 상대값(0~100)이라 판매량이 아니다 | 관심 추세로만 쓰고 판매 지표로 쓰지 않는다(Q1) |
| GPU 경합으로 운영 작업 지연 | 잠금, 한가한 시간, 프로세스 끝나면 VRAM 반환(지금 `gen.py` 방식) |
| 생성물 결함(손, 글자, 제품 변형) | 제품 합성, 손·글자 샷 금지, 지표 미통과 편은 대기열에 못 들어감 |
| 법·플랫폼(광고 표시, AI 표시, 초상권) | 원칙 1~6을 검사로, 문구는 사람이 원문 확인 |
| 3주 안에 다 못함 | 줄이는 순서: 캐릭터 시리즈(2D) → i2v(정지 사진만) → 어필리에이트. 1A~1C·2C·3B·3C는 지킨다(AX 증거의 핵심) |

## 11. 열린 질문(추천안 포함)
| # | 질문 | 추천 |
| --- | --- | --- |
| Q1 | 판매·전환을 무엇으로 재나 | 3주 안에는 인하우스 프록시: 인스타 저장·공유·프로필 방문 + UTM 붙인 링크로 cutpick.co.kr 방문·가입 수. 판매는 쿠팡 파트너스(가입·승인은 사람) 승인이 나면 그 보고서로 더한다 |
| Q2 | 어필리에이트 계정 | 실제 제휴 브랜드가 생기기 전에는 만들지 않는다. 만들면 새 계정 1개, 직접 산 제품을 직접 촬영한 사진만, 표시 자동 삽입 |
| Q3 | 캐릭터 시리즈를 어디에 올리나 | 결정(2026-12-15, 추천과 다름): @cutpick.devlog(현재 @cutpick.ai)에 함께 올린다. 그래서 devlog "사람 없음" 규칙을 AI 가상 캐릭터에 한해 예외로 두는 개정이 필요하다(2D 묶음에서) |
| Q4 | 코드 위치 | 새 폴더 `studio/`(devlog처럼 worker 재사용). 서비스 기능으로 열 때만 백엔드 BC |
| Q5 | 유료 API 예산 | 3주 동안 기본 0원. 4장 전환 조건이 걸리면 비교 시험 1회 상한을 사람이 정한다 |
| Q6 | 외부 데이터 보관 | 원자료는 git 밖, 정책상 기한(확인 필요) 지나면 지우거나 다시 받는다. 태그·집계만 오래 둔다 |
| Q7 | 정답 라벨 | 서브에이전트 페르소나 3명 다수결, 셋 다 다르면 심판 페르소나(사용자 결정 2026-12-15, 처음 계획은 사람 60편). 한계는 `docs/review-verification/studio-tag-gold.md` 4장 |
| Q8 | 한가한 시간 | 01:00~07:00(23:55 devlog 만들기와 09:00 보고 사이) |

## 12. 이 계획이 끝났다고 보는 조건
5장 지표가 모두 기준을 넘고(판정 보류로 적은 `suggestion_hit` 제외), 실제로 돌린 값과 6장 시간표가 `docs/review-verification/commerce-ax.md`에 있으며, 3C 산출물 3종이 있다.
