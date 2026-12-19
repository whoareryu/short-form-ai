# 커머스 3A 게시: 변형 영상을 12:00 자리에 올리기

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 초안(2026-12-16). 사용자 승인 전이라 구현하지 않았다. 계획 원본은 `docs/plans/commerce-ax-roadmap.md` 5장 3A 줄과 8장. 결정할 것은 9장 표에 추천과 근거를 붙여 모았다.

## 1. 요약과 범위
한 줄 요약: 2B 밤 배치가 만든 변형 영상 가운데 **게시 전 검사를 모두 통과한 편만** 기획 연결(`plan_id`·`tags`)을 붙여 지금의 12:00 대기열에 넣고, 기존 `devlog.post --kind beforeafter`가 하루 한 편 올린다. 새 게시 경로는 만들지 않는다.

범위
- 변형 편 → 게시 전 검사 → 대기열 넣기(새 명령 하나), 게시 직전 재확인(검사 기록과 파일 sha256 대조), 3A 판정 검사(`posts.json` ↔ 검사 기록).
- 변형 캡션이 게시 규칙(고정 해시태그)을 지키게 하는 작은 수정, 변형 `meta.json`에 기획 연결을 넣는 수정.

하지 않는 것
- 하루 게시 수를 늘리지 않는다(로드맵 8장, 스팸 판정 위험). 새 타이머·새 계정·어필리에이트 계정(Q2)은 만들지 않는다.
- 인스타는 **Instagram Graph API로만** 올린다(지금 `devlog/publish.py`). 스크래핑·`yt-dlp`·남의 영상 내려받기는 쓰지 않는다(원칙 3).
- 실존 인물 얼굴을 바꾸거나 넣지 않는다(원칙 1). 변형은 2D 전까지 캐릭터 슬롯이 비어 있고 사람이 나오면 안 된다(`unknown_faces` = 0).
- 실제 광고주 영상(`ad` 참)은 3A에서 올리지 않는다. 광고 문구는 공정위 원문 확인 전 임시(`studio/rights.py` `NEEDS_REVIEW`)라서다.
- 성과 연결 보고(3B)는 이미 있다. 3A는 그 입력(`meta.json`의 `plan_id`·`tags`)만 채운다.

## 2. 지금 상태(코드로 확인한 것)
| 항목 | 사실 | 위치 |
| --- | --- | --- |
| 12:00 게시 | `devlog.post --kind beforeafter`가 대기열에서 하루 한 편. 그날 이미 올렸으면(`posts.json` 또는 `published.json`·`publishing.json` 표시) 아무것도 안 한다. 기록의 `kind`는 `beforeafter`, 종류는 `source` 앞머리로 가른다 | `devlog/post.py`, `devlog/deploy/cutpick-devlog-beforeafter.timer`(12:00 Asia/Seoul) |
| 대기열 | `devlog/out/queue/<source>-<short_id>/`에 `reel.mp4`·`caption.txt`·`meta.json`(필수 키 `source`·`short_id`·`made_at`, 마지막에 원자적으로 씀). 고르기는 만든 시각 순, 직전과 다른 `source` 먼저, 원본당 한 편. 게시 실패 2번이면 `queue/failed/`, 결과 모름(`publishing.json`)은 사람 확인 | `devlog/reelqueue.py` |
| 게시 | R2 서명 주소(1시간) → 컨테이너(`REELS`) → 상태 확인(1분 간격 5번) → `media_publish`. 게시 요청 직전 `publishing.json`을 남겨 다시 올리지 않는다. 캡션에 `#CutPick #개발일지`(`devlog/hashtags.py` `CORE`)가 없으면 `PublishError` | `devlog/publish.py` `check_caption`·`publish` |
| 기획 연결 기록 | 대기열 `meta.json`에 `plan_id`·`tags`가 있으면 `posts.json` 기록에 옮긴다(마무리 경로 포함) | `devlog/post.py` `LINK_KEYS`·`_link` |
| 분모 규칙 | `insights_coverage` 분모에서 `kind` `devlog`, 원본 `ba-`·`promo-`는 빼되 `plan_id`가 있으면 넣는다. 새 앞머리는 기본으로 분모에 든다 | `docs/design/devlog-insights-report.md` 8.3, `harness/checks/loop_check.py` `OLD_PREFIXES` |
| 가상 상품 릴스 | `promo-<slug>` 앞머리로 같은 대기열에 넣는다. 23:55 `devlog.daily`가 대기열 항목이 `MIN_QUEUE`(2)보다 적으면 한 편 만든다 | `devlog/promoreel.py` `PREFIX`·`top_up` |
| 변형 생산물 | `studio/data/variants/<배치>/<행 id>/`(git 밖)에 `video.mp4`·`meta.json`(구성표·`disclosure`·`rights`·시간)·`caption.txt`·`variant.json`(2C 목록)·`product.png`. 게시하지 않는다 | `studio/variants.py` |
| 변형 표시 | 배지 `AI 생성 · 가상 상품` 영상 내내, 캡션 첫 줄 `※ AI 생성 영상 · 가상 상품 예시예요. 지어낸 브랜드이고 실제로 팔지 않아요.`, 태그 줄 `#가상상품 #AI생성 #CutPick`. `ad` 참이면 `광고`를 더한다 | `studio/variants.py` `disclosure`·`caption`, `studio/rights.py` |
| 내리기 | `devlog.unpublish --delete MEDIA_ID --yes`(`DELETE /<IG_MEDIA_ID>`, 토큰에 `instagram_manage_contents` 필요). 지운 뒤 `posts.json`·`published.json`에 `removed_at` | `devlog/unpublish.py` |
| 의존 방향 | `devlog`는 `harness`를, `studio`는 `harness`·`devlog`를 import하지 못한다. `harness`는 둘 다 부를 수 있다 | `harness/tests/test_import_direction.py` |

이 설계가 막는 빈칸(코드로 확인)
1. **변형 캡션은 지금 그대로면 게시에서 막힌다.** 태그 줄 `#가상상품 #AI생성 #CutPick`에 `#개발일지`가 없어 `check_caption`이 실패하고, 두 번 실패하면 `queue/failed/`로 간다.
2. **변형 `meta.json`에 `plan_id`·`tags`가 없다.** `studio/variants.py`는 기획을 읽지 않고, 저장소와 개발 체크아웃 모두 `studio/library/plans/`가 없다(1C 기획 20건이 어디 있는지 확인 필요).
3. **게시 직전 확인이 없다.** 대기열에 들어간 파일이 검사한 파일과 같은지 `post.py`는 보지 않는다. 지금 게시 전 판정은 캡션 고정 해시태그 하나다.
4. **게시 멈춤 스위치가 없다.** 지금 멈추는 길은 `systemctl --user stop cutpick-devlog-beforeafter.timer`(12:00 전체)뿐이다.
5. 변형을 `promoreel` 이름(`promo-`)으로 넣으면 `plan_id`가 빠진 편은 조용히 분모에서 빠진다(커버리지가 높게 나오는 쪽으로 틀린다).
6. 최근 새 배지 3편(`studio/data/variants/20261216-0416/`)은 길이 20.5~24.5초다(`docs/review-verification/commerce-ax.md` 2B 8-1). `promo_check`의 `total_seconds` 기준 20.0초를 넘는다. 변형에 `promo_check`는 아직 돌린 적이 없다.

## 3. 흐름
```
[01:00~07:00 studio.variants run --plan <id>]   변형 편 폴더(git 밖), meta에 plan_id·tags
        │
[07:00 뒤, 새 명령 devlog.variantqueue]          편마다 게시 전 검사(4장, 하위 프로세스로 harness 검사 실행)
        ├─ 실패 → 대기열에 넣지 않는다. devlog/out/gate.jsonl에 까닭 기록
        └─ 통과 → reelqueue.add(source="var-<행 id>", short_id="<배치>")
                   + 항목 폴더에 gate.json(검사 결과, video·caption sha256)
        │
[12:00 devlog.post --kind beforeafter]          그대로 하루 한 편. 게시 직전 var- 항목은 gate.json 재확인(4.3)
        │                                      R2 → Graph API 컨테이너 → media_publish
[posts.json]  {"date", "kind": "beforeafter", "media_id", "source": "var-…", "plan_id", "tags"}
        │
[09:00 insights_report → 월요일 주간 보고]       3B(이미 있음): 태그별 표, 다음 기획 제안, loop_check
```
- 대기열 넣기를 `devlog` 쪽 새 명령(`devlog/variantqueue.py`)에 두는 까닭: 대기열 쓰기(`reelqueue.add`)가 `devlog`에 있고, `studio`는 `devlog`를 import하지 못한다. 검사는 `harness`에 있고 `devlog`는 `harness`를 import하지 못하므로 `worker/.venv/bin/python -m harness.checks.<검사> --json`을 **하위 프로세스로** 부르고 JSON 결과만 읽는다(import 규칙을 지킨다). 다른 길은 9장 D1.
- `meta.json` 연결: 변형 편 meta의 `plan_id`(기획 `concept.id`)와 `tags`(`{"hook","format","cta"}`)를 대기열 meta에 그대로 옮긴다. 둘 중 하나라도 없거나 기획 파일이 없으면 검사 실패로 넣지 않는다(4장 7번).
- 앞머리: `var-`(새 앞머리, 9장 D3). 분모 규칙 8.3은 고치지 않아도 된다. 새 앞머리는 기본으로 분모에 들기 때문이다.
- `short_id`는 배치 이름(예 `20261230-0100`). 같은 행 id를 다른 배치에서 다시 만들어도 `posted_sources`가 원본(`var-<행 id>`)당 한 편만 올린다. 같은 상품·배경 조합을 두 번 올리지 않는다는 뜻이다.

## 4. 게시 전 검사
### 4.1 항목(기존 판정 재사용 우선, 기준값은 각 검사 파일의 `THRESHOLDS` 그대로)
| # | 항목 | 쓰는 판정 | 통과 |
| --- | --- | --- | --- |
| 1 | 표시(AI·가상 상품·광고) | `harness/checks/disclosure_check.py`(메타·캡션 첫 줄·배지 화소 전 구간) | `disclosure_present` = 1.0 |
| 2 | 권리 | `harness/checks/rights_check.py <편 폴더>`(편별 `rights` 칸, 기준 사진은 `studio/rights.json`) | `rights_manifest` = 1.0 |
| 3 | 제품·얼굴 | `harness/checks/variant_check.py <편>/variant.json` | `product_fidelity` ≥ 0.90, `unknown_faces` = 0(캐릭터 있으면 `face_consistency` ≥ 0.90) |
| 4 | 완성 영상 품질 | `harness/checks/promo_check.py <편>/video.mp4 <편>/meta.json`(로드맵 2주차 공통 줄) | `line_match`·`hook_voiced`·`max_gap`·`sync_offset`·`total_seconds` 모두(meta.json의 `storyboard` 키를 읽는다. 변형 편으로 실제로 돌려 본 적은 없다) |
| 5 | 게시 규칙 | `devlog/publish.py` `check_caption`(고정 해시태그) | 통과 |
| 6 | 대가 없음 | meta `disclosure.ad`가 거짓, `product.virtual` 참, `rights`의 `real_brand` 모두 거짓 | 3A는 가상 상품 예시만 올린다 |
| 7 | 기획 연결 | `plan_id` 파일이 `studio/library/plans/<id>.json`에 있고, `tags`의 hook·format·cta가 `studio.schema.plan_values` 안 | `loop_check`의 분자 조건(가)(나)와 같은 규칙. 같은 함수를 쓰도록 `loop_check`에서 함수로 꺼내 둘이 같이 쓴다 |

- 사람이 보는 체크리스트(손·글자 깨짐, 제품이 물리적으로 말이 되는가, 과장 표현)는 기계로 못 잰다(로드맵 7장). 2B 기록에 "크기·원근이 어색한 편이 있다"가 있어 첫 묶음은 사람이 한 번 본다(9장 D6).
- 검사 순서는 싼 것부터(6·7·5·1·2 → 4 → 3). 하나라도 실패하면 뒤는 돌리지 않는다. `variant_check`는 BiRefNet(CPU, 최대 6.8GB)·DINOv2를 쓰니 2B와 같은 `systemd-run --user --scope -p MemoryMax=17G` 안에서 돈다.
- 한 묶음 검사를 한 명령으로 돌리는 진입점을 `harness/checks/prepost_check.py`로 둘지(위 7개를 차례로 부르고 결과 하나) 9장 D2.

### 4.2 실패하면
- 대기열에 넣지 않는다. 변형 폴더는 그대로 두고 지우지 않는다(다시 볼 수 있게).
- `devlog/out/gate.jsonl`에 한 줄 추가: `{"at", "batch", "row", "source", "pass": false, "failed": ["disclosure_present", ...], "metrics": {...}, "video_sha256", "caption_sha256"}`. 통과도 같은 파일에 `"pass": true`로 남긴다(검사 기록 = 이 파일).
- 실패가 있으면 `scripts/notify.sh`(없으면 건너뜀)로 한 줄 알린다. 개발 일지·12:00 게시는 막지 않는다.

### 4.3 게시 직전 재확인(두 번째 문)
`devlog/post.py`가 `var-` 항목을 고르면 올리기 전에 항목 폴더의 `gate.json`을 읽어 `pass` 참이고 `video_sha256`·`caption_sha256`이 지금 `reel.mp4`·`caption.txt`와 같은지 본다. 다르거나 없으면 올리지 않고 `queue/failed/`로 옮긴 뒤 알린다. 검사 뒤 파일이 바뀌거나 손으로 넣은 항목이 올라가는 일을 막는다. 검사를 다시 돌리지 않고 해시만 비교하므로 `devlog`가 `harness`를 import하지 않는다.

### 4.4 codex 교차검증(세 번째 문, 2026-12-17 사용자 결정)
- 4.3 재확인을 통과한 뒤 올리기 직전에 codex 판정을 받는다(모든 종류 공통, `docs/design/devlog-shorts.md` 10절). 4.3을 약화하지 않고 그 뒤에 더한다.
- 변형은 codex가 지적해도 다시 만들지 않고 바로 `queue/failed/`로 옮기고 알린다. 다시 만들면 영상·캡션 sha256이 `gate.json`과 달라져 4.1 검사를 다시 거쳐야 하기 때문이다. 판정은 `devlog/out/codex.jsonl`.

## 5. 표시 자동 삽입
| 자리 | 넣는 곳 | 문구(초안) |
| --- | --- | --- |
| 영상 위 배지(영상 내내, 왼쪽 위) | 이미 `studio/variants.py`가 렌더 때 넣는다 | `AI 생성 · 가상 상품`(대가 없음). `ad` 참이면 `광고 · AI 생성 · 가상 상품`(3A에서는 올리지 않음) |
| 영상 위 오른쪽 위 | 기존 렌더(`worker/render/promo.py`) | `AI 음성`(음성이 있을 때) |
| 캡션 첫 줄 | 이미 `studio/variants.py` `caption` | `※ AI 생성 영상 · 가상 상품 예시예요. 지어낸 브랜드이고 실제로 팔지 않아요.` |
| 캡션 태그 줄 | `studio/variants.py` `TAGS` 상수를 고친다(9장 D4) | `#가상상품 #AI생성 #CutPick #개발일지` |
| 캡션 끝 | 이미 있음 | 곡 출처 줄은 2026-12-17에 뺐다(배경음악을 넣지 않는다) |

- 대기열 넣기 단계는 캡션을 고치지 않는다. 캡션 sha256을 검사 기록에 묶었기 때문이다. 문구는 생산 단계 한곳(`studio/variants.py`)에만 둔다.
- `TAGS`를 고치면 `harness/tests/test_studio_devlog_sync.py`에 "변형 태그 줄에 `devlog.hashtags.CORE`가 들어 있다"를 더해 한쪽만 바뀌면 실패하게 한다.
- 광고 문구(`AD_CAPTION` 등)가 법적으로 충분한지는 사람이 공정위 지침 원문을 확인해 정한다(실제 광고주 영상을 만들 때, 사용자 결정 2026-12-16). 3A는 대가 없는 편만 올리므로 이번에는 정하지 않아도 된다.

## 6. 하루 한도와 기존 대기열의 관계
- **대체다, 추가가 아니다.** 변형은 기존 12:00 자리를 함께 쓴다. 하루 게시는 지금처럼 12:00 한 편 + 19:00 개발 일지 한 편, 최대 두 편이다. 로드맵 3A의 "하루 추가 1편 이하"는 변형이 하루 1편을 넘지 않고, 하루 전체 게시 수가 늘지 않는다는 뜻으로 읽었다(9장 D5).
- 순서: 지금 `reelqueue.pick`은 만든 시각 순이라 대기열에 `ba-`·`promo-`가 먼저 있으면 변형이 밀린다. `posts_published` ≥ 7을 3주차 7일(12-30 ~ 01-05) 안에 채우려면 하루도 빠지면 안 되므로, 3A 기간에는 `var-` 항목을 먼저 고르게 `pick`에 우선순위를 한 줄 더한다(9장 D5). 운영 대기열에 지금 무엇이 있는지는 확인하지 못했다(운영 폴더는 보지 않았다, 확인 필요).
- 가상 상품 릴스와의 관계: 23:55 `top_up`은 대기열이 2편 미만일 때만 `promo-`를 만든다. 변형이 2편 이상 쌓여 있으면 저절로 만들지 않아 GPU를 아낀다. 코드 변경은 없다.
- 앞머리와 분모: `var-`로 쓰면 8.3 제외 2를 고치지 않아도 되고, `plan_id`가 빠진 편이 분모에 남아 커버리지가 떨어지므로 빠짐이 드러난다. `promo-`를 재사용하면 `plan_id`가 붙은 편은 분모에 들어가지만 빠진 편은 조용히 빠진다. 그래서 `promo-`를 쓰려면 8.3과 `loop_check.OLD_PREFIXES`를 먼저 고쳐야 한다(`docs/review-verification/commerce-ax.md` 3B 4절 남은 일과 같은 말).
- 주간 보고의 형식별 줄은 `kind`로 묶어 변형이 `beforeafter` 이름으로 섞인다(`devlog/insights_report.py` `NAMES`). 게시물 목록에는 `source`가 같이 나와 구분은 된다. 3A에서는 고치지 않는다.

## 7. 통과 조건(기계 검사)
검사 `harness/checks/post_check.py`(이름 안, 9장 D7). `worker/.venv/bin/python -m harness.checks.post_check [--base devlog/out] [--since 3A 시작일] [--date YYYY-MM-DD] [--json OUT]`. 기준값은 파일 안 `THRESHOLDS` 한곳.

| 지표 | 정의 | 기준 | 로드맵 연결 |
| --- | --- | --- | --- |
| `posts_published` | `posts.json`에서 `source`가 `var-`로 시작하고 `--since` 이후이며 `removed_at`이 없는 기록 수 | ≥ 7 | 3A 줄 그대로 |
| `posts_ungated`(이름 안) | 위 기록 가운데 `gate.jsonl`에 같은 `source`의 `pass` 참 기록이 없거나, 게시 폴더 `beforeafter/<날짜>/reel.mp4`·`caption.txt` sha256이 그 기록과 다른 수. 내린 기록도 센다(올라간 적이 있으므로) | = 0 | "게시 전 검사 미통과 편 게시 0" |
| `daily_extra`(이름 안) | 날짜마다 `var-` 기록 수의 최댓값, 그리고 날짜마다 `kind` `beforeafter` 기록 수의 최댓값 | 둘 다 ≤ 1 | "하루 추가 1편 이하" |

- 위반 사례 테스트(`harness/tests/test_post_check.py`, 가짜 `posts.json`·`gate.jsonl`·게시 폴더): 검사 기록 없는 게시, `pass` 거짓 기록만 있는 게시, 게시 뒤 영상 sha256이 다름, 같은 날 변형 두 편, 6편뿐이면 모두 실패. 정상 7편은 통과.
- `insights_coverage`(3B)는 3A 게시가 올라가고 다음 날 09:00 스냅숏 뒤에 값이 나온다. 3A 판정에는 넣지 않고 3B 기록에서 다시 잰다.
- 실제 판정 결과는 `docs/review-verification/commerce-ax.md`에 실제로 돌린 것만 적는다.

## 8. 작업 순서(PR 나누기)
서로 파일이 겹치지 않게 나눴다. 모두 `scripts/check.sh` 통과.
1. **PR-1 studio: 기획 연결과 태그 줄** — `studio/variants.py run --plan <id>`(편 meta에 `plan_id`·`tags`, 기획의 `angle`과 훅 대사를 `describe`에 넣어 구성표가 기획 훅을 따르게), `TAGS`에 `#개발일지`, `harness/tests/test_studio_devlog_sync.py`에 태그 대조. 길이 20초 초과 원인 확인(2장 6번). 검증: `studio/tests`, 실제 3편 배치와 `disclosure_check`·`rights_check`.
2. **PR-2 harness: 게시 전 검사와 3A 판정** — `loop_check`의 기획 연결 판정을 함수로 꺼냄, `prepost_check.py`(D2 결정에 따라), `post_check.py`와 위반 사례 테스트. 검증: `harness/tests`.
3. **PR-3 devlog: 대기열 넣기와 게시 직전 재확인** — `devlog/variantqueue.py`(하위 프로세스로 검사, `gate.jsonl`, `gate.json`, 실패 알림), `post.py`의 `var-` 재확인, `reelqueue.pick`의 `var-` 우선(D5), `docs/devlog-CLAUDE.md` 명령·규칙 줄. 검증: `devlog/tests`(가짜 검사 실행기로 통과·실패·sha 불일치), 실제 배치 하나를 `--dry-run`으로 넣어 보기.
4. **운영 연결(사람 확인)** — 단위 `studio/deploy/cutpick-studio-variants.service`·`.timer`(매일 01:00 Asia/Seoul, GPU 금지 23:40~00:30을 피한다). `Type=oneshot`에 `ExecStart` 두 줄: `studio.variants run --n 2 --plan next --until 07:00`(배치마다 가장 적게 쓰인 기획, D10. 이미 대기열·게시 기록에 있거나 `gate.jsonl`에 검사 실패로 남은 `var-<행 id>` 조합은 뽑지 않고, 남은 조합이 없으면 "새 조합 없음"으로 0을 내 알림이 가지 않는다) → `devlog.variantqueue --no-scope`(앞 줄이 실패하면 돌지 않는다, 실패는 `cutpick-notify@`가 알린다). 메모리 한도는 단위의 `MemoryMax=17G`·`MemorySwapMax=0`이 맡는다(system 서비스에는 user bus가 없어 `systemd-run --user --scope`를 쓰지 않는다). GPU 잠금은 두 명령이 편마다 그대로 잡는다. `Persistent`는 두지 않는다(낮에 따라 돌면 `--until 07:00`이 다음 날 07:00이 된다). 운영 타이머·배포는 사람이 승인한다. 사람이 할 일(운영 폴더 `~/srv/short-form`에서, `scripts/deploy.sh`로 이 코드와 1C 기획 파일이 배포된 뒤):
   - 양: 게시는 하루 1편이고 밤마다 2편(1편은 검사 실패 대비)을 만든다. 조합 30개(상품 5 × 배경 6) / 2 = 약 15밤이면 조합이 다 쓰이고, 그 뒤는 대기열에 쌓인 편으로 01-05까지 채운다.
   - 다시 검사하지 않기: `variantqueue`는 같은 배치의 같은 편이 `devlog/out/gate.jsonl`에 판정(통과·실패)으로 있으면 건너뛴다. 알림은 새로 실패한 편에만 간다. 사람이 다시 검사하거나 그 조합을 다시 만들게 하려면 `gate.jsonl`에서 그 편 줄을 지운다(새 인자는 두지 않는다).
   - 알아 둘 것: `PAUSE-var`를 둔 채 다음 01:00을 넘기면 첫 배치의 조합이 대기열에 들어가지 않았으므로 같은 조합을 다시 만든다(GPU 시간만 쓰고 해는 없다). 만들다 실패한 행(`batch.json` `ok: false`)은 대기열·검사 기록에 없으므로 다음 밤에 다시 시도된다. `--n`이 남은 조합보다 크면 남은 만큼만 만든다. `scripts/deploy.sh`는 변형 배치를 기다리지 않는다(자동 배포 시간 제한 90분보다 길고, 작업자와 GPU 잠금으로 번갈아 쓴다).
   1. 준비(운영에는 `studio/data/variants/`가 없다): `run`은 `studio/data/variants/products/products.json`을 읽고, 상품마다 그 안의 `photo`(`p-<상품>.png`, 흰 배경 기준 사진)와 `cut`(`p-<상품>-cut.png`, 잘라 낸 제품)을 쓰며, `photo`의 sha256이 `studio/rights.json`(git) 기록과 같아야 시작한다. 운영에서 `prepare`를 새로 돌리면 FLUX 사진이 달라져 기록과 어긋날 수 있으므로 개발 폴더 것을 그대로 옮긴다. `mkdir -p ~/srv/short-form/studio/data/variants && cp -a ~/projects/short-form/studio/data/variants/products ~/srv/short-form/studio/data/variants/`(`products.json`과 상품 5개의 `.png`·`-cut.png` 10장, `spec.json`은 있어도 된다). 확인(운영 폴더에서, 두 줄 모두 `[]`여야 한다): `worker/.venv/bin/python -c "import json; from pathlib import Path; from studio.variants import unrecorded; p=json.load(open('studio/data/variants/products/products.json'))['products']; print('rights.json과 다른 기준 사진:', unrecorded(p)); print('없는 파일:', [f for v in p.values() for f in (v['photo'], v['cut']) if not Path(f).is_file()])"`. 음성 모델(`worker/assets/models/supertonic/`)이 없으면 `run`이 시작하지 않으니 같이 본다.
   2. 멈춤 먼저: `touch devlog/out/queue/PAUSE-var`. 첫 밤에는 배치만 만들고 `variantqueue`는 아무것도 넣지 않는다(D11).
   3. 설치: `sudo cp studio/deploy/cutpick-studio-variants.{service,timer} /etc/systemd/system/` → `sudo systemctl daemon-reload` → `sudo systemctl enable --now cutpick-studio-variants.timer`. 로그 `journalctl -u cutpick-studio-variants`.
   4. 첫 묶음 확인(D6, 첫 배치 뒤 낮에): 한 장 모음을 만드는 명령은 따로 없어 ffmpeg로 만든다. `B=$(dirname "$(ls studio/data/variants/*/batch.json | tail -1)")/; mkdir -p /tmp/cutpick-sheet; for d in "$B"*/; do ffmpeg -loglevel error -y -ss 6 -i "$d/video.mp4" -frames:v 1 -vf scale=216:-1 "/tmp/cutpick-sheet/$(basename "$d").png"; done; ffmpeg -loglevel error -y -pattern_type glob -i '/tmp/cutpick-sheet/*.png' -vf tile=6x5 -frames:v 1 /tmp/cutpick-sheet.jpg`(편마다 6초 프레임, 30편까지 한 장). 이 모음과 영상 1편(`$B<행 id>/video.mp4`, 소리와 함께)을 본다. 손·글자 깨짐, 제품 크기·원근, 과장 표현.
   5. 넣기: `PAUSE-var`가 있으면 `variantqueue`는 `--dry-run`이어도 판정 없이 끝나므로 먼저 지운다(대기열에 아직 `var-`가 없어 바로 올라가는 것은 없다). 다음 01:00 전에 `rm devlog/out/queue/PAUSE-var` → `worker/.venv/bin/python -m devlog.variantqueue --dry-run`(판정만) → `worker/.venv/bin/python -m devlog.variantqueue`(실제로 넣는다). 손으로 돌릴 때는 서비스와 같은 `LD_LIBRARY_PATH`를 주고, 메모리 한도는 기본값(`systemd-run --user --scope`)이 건다. 확인에서 문제가 나오면 `PAUSE-var`를 다시 만들고 타이머를 멈춘다(`sudo systemctl disable --now cutpick-studio-variants.timer`).
   6. 3A 시작일 기록: 첫 `var-` 게시일(`devlog/out/posts.json`의 첫 `var-` 기록 날짜)을 `docs/review-verification/commerce-ax.md` 3A 절에 적고, 판정은 그 날짜로 `worker/.venv/bin/python -m harness.checks.post_check --since <시작일>`.
5. **기록** — 7일 뒤 `post_check` 결과와 시간(AX 6장)을 `docs/review-verification/commerce-ax.md` 3A 절에.

PR-1과 PR-2는 병렬, PR-3은 둘 뒤(검사 이름·`meta.json` 키를 쓴다).

## 9. 사람이 정할 것
| # | 질문 | 추천 | 근거 |
| --- | --- | --- | --- |
| D1 | 대기열 넣기와 검사를 어디서 부르나 | `devlog/variantqueue.py`가 `harness.checks.*`를 하위 프로세스로 부르고 JSON만 읽는다 | `reelqueue.add`가 devlog에 있다. import 방향 규칙(`studio`→`devlog`·`harness` 금지, `devlog`→`harness` 금지)을 지키는 가장 짧은 길. 다른 안: `harness/tools/`에 두면 import는 자유롭지만 운영 게시 경로가 "검사·도구" 폴더에 들어간다 |
| D2 | 게시 전 검사를 한 진입점으로 묶나 | 묶는다: `harness/checks/prepost_check.py` 하나가 4.1의 7개를 차례로 부르고 결과 하나를 낸다 | 대기열 넣기는 하위 프로세스 한 번만 부르면 되고, 사람이 손으로 같은 판정을 다시 돌릴 때도 같은 명령을 쓴다. 기준값은 각 검사 파일 그대로라 새 기준이 생기지 않는다 |
| D3 | 대기열 앞머리 | 새 앞머리 `var-` | 8.3을 고칠 필요가 없고, `plan_id` 빠짐이 커버리지 하락으로 드러난다. `promo-`를 재사용하면 8.3·`OLD_PREFIXES`를 먼저 고쳐야 하고, 빠진 편은 조용히 분모에서 빠진다 |
| D4 | 고정 해시태그 규칙과 변형 캡션 | 규칙은 그대로 두고 변형 `TAGS`에 `#개발일지`를 더한다 | 지금 그대로면 모든 변형 게시가 `check_caption`에서 실패한다. 같은 계정(@cutpick.devlog(현재 @cutpick.ai), Q3)이라 고정 태그를 지키는 쪽이 규칙을 넓히는 것보다 작다 |
| D5 | 12:00 자리 몫과 순서 | 변형은 12:00 자리를 대체(하루 게시 수 그대로), 3A 기간에는 `var-`를 먼저 고른다 | 로드맵 8장 "하루 게시 수는 늘리지 않는다". 3주차 7일에 7편을 채우려면 매일 올라가야 하는데 만든 시각 순이면 기존 항목에 밀릴 수 있다. 다른 안: 3A 시작을 앞당겨 순서 변경 없이 7일 이상 확보 |
| D6 | 첫 게시 전 사람 확인 | 첫 묶음(대기열에 처음 넣는 편들)은 한 장 모음(6초 프레임)과 영상 1편을 사람이 본 뒤 자동으로 돌린다. 그 뒤는 사람 확인 없음 | 게시 자동은 사용자 결정(2026-12-10)이지만, 2B 기록에 크기·원근 어색함이 있고 체크리스트 항목은 기계로 못 잰다. 가상 상품 릴스도 "첫 편은 사용자에게 먼저 보인다"를 따랐다(`docs/design/promo-video.md`) |
| D7 | 새 지표 이름 | `posts_ungated` = 0, `daily_extra` ≤ 1을 로드맵 5장 3A 줄에 더한다(`posts_published`는 그대로) | 로드맵이 지표 이름의 원본이라 새 이름은 거기에 먼저 적어야 한다. 3A 줄의 두 조건 문장을 이름 붙은 지표로 바꾸는 것뿐이다 |
| D8 | `promo_check`를 게시 전 검사에 넣나 | 넣는다(`total_seconds` 20초 포함) | 로드맵 2주차 공통 줄이 완성 영상 품질로 정했다. 다만 최근 새 배지 3편이 20.5~24.5초라 지금이면 막힌다. PR-1에서 길이 원인을 먼저 본다. 다른 안: 3A만 길이 기준을 빼는 것은 기준 완화라 추천하지 않는다 |
| D9 | `posts_published`를 세는 기간 | 3A 첫 게시일부터 로드맵 끝(2027-01-05)까지, 3A 구현이 끝나는 대로 바로 시작 | 12-30~01-05 7일만 세면 하루 실패로 기준을 못 넘는다. 하루 1편 상한은 그대로라 기간을 넓혀도 게시 빈도는 같다 |
| D10 | 기획(`plan_id`) 출처 | 1C로 만든 기획 파일을 `studio/library/plans/`에 커밋하고, 밤 배치마다 기획 하나를 골라 그 기획의 태그를 편 meta에 적는다 | 지금 저장소에 기획 파일이 없어 `plan_id`를 넣을 수 없다. 태그를 편 meta에 적는 것은 3B 설계 8.1 규칙(변형마다 태그는 meta 값)이다. 한계: 구성표는 여전히 `compose_storyboard`가 쓰므로 영상이 기획 훅을 얼마나 따랐는지는 사람이 몇 편 본다 |
| D11 | 멈춤 스위치 | 새 파일 표시 `devlog/out/queue/PAUSE-var`가 있으면 `variantqueue`는 넣지 않고 `post.py`는 `var-` 항목을 고르지 않는다(다른 항목은 그대로) | 지금 멈추는 길은 12:00 타이머 전체 정지뿐이다. 파일 하나 만들기·지우기는 sudo·재시작·배포 없이 되돌릴 수 있다 |

## 10. 위험과 되돌리기
| 위험 | 막는 것 | 되돌리기 |
| --- | --- | --- |
| 표시·권리·품질 미달 편이 올라감 | 4.1 검사 7개 + 4.3 해시 재확인 + `post_check` `posts_ungated` = 0 | 아래 "잘못 올라간 편 내리기" |
| 같은 편이 두 번 올라감 | `publishing.json`·`published.json` 표시, 원본당 한 편(`posted_sources`), 하루 한 편 | `devlog.unpublish --list`로 중복 후보 확인 → 내리기 |
| 캡션 고정 태그 빠짐으로 게시 실패가 쌓임 | D4, 4.1 5번이 대기열 전에 잡는다 | 실패 항목은 `queue/failed/`에 남는다. 고친 편을 다시 넣는다 |
| 변형이 12:00 자리를 다 차지해 전후 비교·가상 상품 릴스가 안 나감 | 3A 기간에만 `var-` 우선(D5) | 기간이 끝나면 우선순위 줄을 되돌린다(만든 시각 순으로) |
| 스팸 판정·도달 하락 | 하루 게시 수 그대로, 변형 하루 1편 이하 | 멈춤 스위치(D11). 09:00 보고에서 도달이 급히 떨어지면 사람이 판단 |
| 토큰에 삭제 권한이 없어 못 내림 | 3A 시작 전 `devlog.unpublish --list`가 되는지 사람이 한 번 확인(`instagram_manage_contents`, 지금 토큰에 있는지 확인 필요) | 권한이 없으면 인스타 앱에서 손으로 지우고 `posts.json`에 `removed_at`을 손으로 적는다 |

잘못 올라간 편 내리기(사람이 실행)
1. 멈춤: `touch devlog/out/queue/PAUSE-var`(D11 구현 뒤). 더 급하면 `systemctl --user stop cutpick-devlog-beforeafter.timer`(12:00 전체).
2. 찾기: `posts.json`에서 그 날짜의 `media_id` 확인, 또는 `worker/.venv/bin/python -m devlog.unpublish --list`.
3. 확인 출력: `... -m devlog.unpublish --delete <MEDIA_ID>`(`--yes` 없이 무엇을 지울지만 본다).
4. 내리기: `... -m devlog.unpublish --delete <MEDIA_ID> --yes`. `posts.json`·`published.json`에 `removed_at`이 남고, `posts_published`·`insights_coverage`에서 빠진다(`posts_ungated`는 계속 센다).
5. 원인 기록: `gate.jsonl`의 그 편 줄과 함께 검증 기록에 적고, 같은 원인의 대기열 항목을 `queue/failed/`로 옮긴다.
6. 다시 시작: 원인을 고친 뒤 `PAUSE-var`를 지운다(또는 타이머 `start`).

운영 단위(8장 4항): 변형 생산·넣기만 멈추려면 `sudo systemctl disable --now cutpick-studio-variants.timer`. 이미 대기열에 든 `var-`는 `PAUSE-var`로 막는다. 단위를 지우려면 `/etc/systemd/system/cutpick-studio-variants.{service,timer}`를 지우고 `sudo systemctl daemon-reload`. 배치가 실패하면 `cutpick-notify@`가 알리고 그날은 넣지 않는다(다음 01:00에 다시 돈다).

운영 대기열·타이머 조작과 실제 게시는 사람이 승인한 뒤에 한다. 이 문서 작성 중에는 운영 폴더(`~/srv/short-form`), `.env`, 인스타·R2 API를 보지 않았다.

## 11. 확인 못 한 것
- 1C 기획 20건(`plan_check` 표본)이 어디 있는지. 저장소·개발 체크아웃 모두 `studio/library/plans/`가 없다.
- 운영 12:00 대기열에 지금 남은 항목(`ba-`·`promo-`) 수.
- 운영 토큰에 `instagram_manage_contents`(삭제) 권한이 있는지.
- 변형 편에 `promo_check`를 돌린 결과(코드는 meta.json의 `storyboard` 키를 읽지만 변형으로 실제로 돌린 적은 없다).
- 인스타 릴스 캡션 길이·해시태그 개수 제한(이번 설계는 기존 캡션 길이를 바꾸지 않아 따로 재지 않았다).
- 최근 3편이 20초를 넘은 원인(2B 기록에도 "원인은 따로 보지 않았다").
