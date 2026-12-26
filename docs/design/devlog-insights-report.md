# 인스타 인사이트 자동 보고

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 승인됨(2026-12-15, PR #30 머지). 코드는 `devlog/insights_report.py`, 실행 설정은 `devlog/deploy/cutpick-devlog-report.{service,timer}`. 기존 인사이트 모으기는 `docs/design/devlog-shorts.md` 9절, 형식별 보고는 `docs/design/devlog-growth.md` 8절.

## 0. 열린 질문(사용자가 고른다)
| # | 질문 | 추천 | 까닭 |
| --- | --- | --- | --- |
| 1 | 보고 시각 | **매일 09:00**(한국 시간), 월요일 같은 시각에 주간 보고 | 아침에 전날 하루가 끝난 숫자를 본다. 12:00·19:00 게시 전이라 그날 게시물이 섞이지 않는다 |
| 2 | 슬랙 글 모양 | **`text` 하나(mrkdwn)** | Block Kit은 블록마다 3000자 제한·구조가 따로 있어 코드가 늘고, 요약 4줄+게시물 목록이면 글 하나로 충분하다. 표는 파일에 둔다 |
| 3 | 지표 권한 | **먼저 `devlog/scripts/check_insights.py`로 확인**, 안 되면 `instagram_manage_insights`를 넣어 토큰을 새로 받는다(2026-12-15 처음 토큰에 없어 다시 발급, 절차는 `docs/design/devlog-shorts.md` 8절) | Meta 문서(IG Media insights)는 게시물 인사이트에 `instagram_basic`, `instagram_manage_insights`를 요구한다. 권한이 없으면 보고서 칸이 "권한 없음"으로 나온다 |
| 4 | 기존 3일 뒤 `insights.json`과 합칠지 | **지금은 따로 둔다**, 4주 뒤(2027-01 초) 해시태그 교체를 스냅숏 값으로 바꿀지 정한다 | 교체 규칙(`hashtags.rotate`)이 "게시 3일 뒤 값"에 맞춰져 있어 바꾸면 비교 기준이 흔들린다 |
| 5 | 내린 게시물 | **표에 "내림"으로 남기고 부르지 않는다**, 합계·평균에서 뺀다. "내림"은 처음 내림이 된 보고에만 보이고, 직전 스냅숏에서 이미 내림이면 표에서 뺀다(2026-12-26) | 지운 미디어는 API가 오류를 준다. 언제 무엇을 내렸는지는 남아야 숫자를 읽을 수 있다 |
| 6 | 주간 범위 | **월요일 보고 = 지난 월~일에 올린 게시물의 지금 누적값** | 게시물마다 나이가 다르지만, 주마다 같은 방식이라 형식끼리 비교하기에는 충분하다 |

## 1. 왜
사용자가 인스타 앱에 들어가 게시물마다 숫자를 옮겨 적지 않아도 매일 아침 슬랙과 파일로 성과를 본다. 기존 `devlog.report`는 게시 3일 뒤 한 번 모은 값만 보여 줘 "어제 무엇이 늘었나"를 알 수 없다.

## 2. 흐름
```
매일 09:00 cutpick-devlog-report.timer → python -m devlog.insights_report
  토큰 확인(GET /me, 실패하면 끝내고 systemd OnFailure가 scripts/notify.sh로 알림)
  → 계정 미디어 목록 GET /{ig_user_id}/media(최근 14일, 새 것부터 쪽 넘김) + posts.json 최근 14일 devlog·beforeafter
     (기록에 있으면 기록의 형식, 없으면 미디어 종류: REELS → 릴스, CAROUSEL_ALBUM → 카드뉴스, 나머지 → 사진·영상)
     (removed_at 있으면 "내림", 부르지 않음. 목록을 받았고 기록이 목록에 없으면 이번에 없어진 것)
  → 게시물마다 GET /{media_id}/insights, 계정 팔로워 수·프로필 방문
  → 스냅숏 devlog/out/insights/<날짜>.json, 없어진 게시물은 posts.json·published.json에 removed_at(--dry-run은 안 남김)
  → 직전 스냅숏(14일 안 가장 늦은 것) 대비 증가분 → devlog/out/reports/daily-<날짜>.md
  → 월요일이면 weekly-<YYYY-Www>.md
  → 슬랙 Incoming Webhook(SLACK_REPORT_WEBHOOK, 없으면 경고만)
```
- 2026-12-26 고침: 계정이 12-18에 바뀌고 옛 게시물을 내린 뒤 보고가 posts.json의 옛 게시물만 보았다. 사용자가 아이폰으로 올린 릴스와 Claude가 API로 올린 카드뉴스는 posts.json에 없어 빠졌다. 그래서 계정 미디어 목록을 기준으로 합친다. 목록 읽기가 실패하면 경고하고 posts.json만 본다.
- 지난 날짜(`--date`가 오늘이 아님)는 API를 부르지 않고 남은 스냅숏으로 보고서를 다시 쓴다. 지금 값을 지난 날 값으로 남기지 않기 위해서다.
- `--offline`은 API 대신 3일 뒤 모아 둔 `insights.json`만 쓰고 스냅숏을 남기지 않는다(보고서 모양 확인용). `--dry-run`은 슬랙에 보내지 않고 출력한다. `--base`는 기록 폴더(기본 `devlog/out`).

## 3. 지표
- 게시물(릴스): `views, reach, likes, comments, saved, shares, ig_reels_avg_watch_time, reels_skip_rate`를 한 번에 부른다. 카드뉴스·사진·영상은 릴스 시청 지표를 빼고 `views, reach, likes, comments, saved, shares`부터, 안 되면 `views,reach`. Meta 문서(v27.0 IG Media insights, 2026-12-15 확인)에서 모두 REELS 지원이다. 하나라도 거절되면 기존 `publish.METRICS`, 그다음 `views,reach`로 줄인다(기존 `fetch_insights`와 같은 방식, 그 함수는 고치지 않았다).
- 릴스에 없는 것: `profile_visits`, `follows`(FEED·STORY만), `impressions`. 그래서 게시물별 프로필 방문·팔로우는 보고하지 않는다.
- 계정: 팔로워 수 `GET /{ig_user_id}?fields=followers_count`, 어제 프로필 방문 `GET /{ig_user_id}/insights?metric=profile_views&period=day&metric_type=total_value`. 계정 지표 문서 페이지는 확인 때 열리지 않아(404) 요청 모양은 기억에 기댄 것이다. 받지 못하면 칸을 "권한 없음"(403, 오류 코드 10, 200~299) 또는 "못 받음(상태 코드)"으로 두고 실패하지 않는다.
- 증가분: 개수 지표(조회·도달·좋아요·댓글·저장·공유)만 뺀다. 평균 시청 시간은 지금 값만 보인다. 기준 스냅숏에 없던 게시물은 0부터 센다. 기준은 전날 스냅숏이고, PC가 꺼져 하루 이상 비면 14일 안 가장 늦은 스냅숏이다(이때 요약에 "MM-DD 이후"를 붙인다). 기준이 없으면 증가분 대신 누적을 보인다. 기준은 있는데 값을 받은 게시물이 없으면 "값을 받은 게시물이 없어 증가분이 없다(기준 스냅숏 날짜)"로 적는다(2026-12-26까지는 이 경우에도 "전날 스냅숏이 없어"라고 잘못 적었다. 스냅숏은 매일 저장되고 있었고 게시물이 모두 내림이라 증가분이 비었던 것이다).

## 4. 보고 내용
- 일일: 요약 4줄(가장 많이 늘어난 게시물, 형식별 어제 증가 합계, 목표 조회수 2000 대비 최근 7일 평균과 넘은 편 수 — `report.GOAL` 재사용, 계정 팔로워·프로필 방문), 게시물별 표(누적 (+어제 증가)), 해시태그 묶음별 3일 뒤 평균 조회(측정이 있을 때만, 교체 판단과 같은 값).
- 주간(월요일 또는 `--weekly`): 지난 7일에 올린 게시물의 형식별 평균(조회·도달·좋아요·저장·공유·시청), 형식·게시 시각별 평균 조회, 다음 주 제안 1~2줄. 제안은 숫자 규칙으로만 만든다(LLM 안 씀): 두 형식이 각 2편 이상이고 평균 조회가 1.5배 넘게 차이 나면 나은 형식 비중을 늘려 보자고, 아니면 비율 유지. 그리고 가장 나은 형식 평균이 목표 2000의 몇 %인지.
- 지금은 형식과 게시 시각이 묶여 있어(전후 비교 12시, 개발 일지 19시) 시각 효과와 형식 효과를 나눌 수 없다. 표는 둘을 함께 보인다.

## 5. 출력
- 파일: `devlog/out/reports/daily-YYYY-MM-DD.md`, `weekly-YYYY-Www.md`(`devlog/out/`은 git 무시).
- 슬랙: `{"text": ...}` 하나를 4000자 안으로. 넘으면 게시물 줄을 뒤에서부터 덜고 "…외 N편"을 붙인다. 주소는 `devlog/.env`의 `SLACK_REPORT_WEBHOOK`(운영 실패 알림 `CUTPICK_ALERT_URL`과 분리). 없으면 파일만 만들고 경고한다.
- 비밀: 토큰·웹후크 주소는 출력·오류 글에 넣지 않는다. 그래프 API 오류는 상태 코드와 "권한 없음"만, 슬랙 오류는 상태 코드나 예외 종류만 적는다.

## 6. 실패
- 토큰 확인 실패, 슬랙 보내기 실패는 0이 아닌 값으로 끝나고 systemd `OnFailure=cutpick-notify@%n.service`가 `scripts/notify.sh`로 알린다(다른 devlog 단위와 같다). 보고서 파일은 슬랙 전에 쓴다.
- 게시물 하나·계정 지표 하나의 실패는 그 칸에 까닭을 적고 계속한다.
- 없어진 게시물: 계정 미디어 목록을 성공적으로 받았고 posts.json 기록이 그 목록에 없을 때만 `unpublish.mark_removed`로 removed_at을 남긴다. 400 code=100 "does not exist"는 권한 부족일 때도 나오므로 그 오류만으로는 내림으로 보지 않는다. 목록에 있는 게시물이 이 오류를 내면 칸을 "못 받음(400)"으로 둔다. 목록 읽기가 실패하면(오류 응답, 200인데 JSON이 아니거나 모양이 다름) 경고하고 기록만으로 보고하며 removed_at은 남기지 않는다. `--dry-run`은 스냅숏만 쓰고 posts.json·published.json은 바꾸지 않는다.
- 23:55 `devlog.daily` 인사이트 모으기(`hashtags.collect`·`report.collect_beforeafter`)는 removed_at이 있는 게시물을 부르지 않는다. 이 오류(`publish.MediaGone`, `publish.is_gone`으로 같은 code=100의 지표 이름 오류와 구분)를 받으면 목록과 대조할 수 없으므로 기록 없이 그날만 건너뛰고 로그 한 줄을 남긴다. 실제로 내린 게시물은 다음 09:00 보고가 목록과 대조해 removed_at을 남기고, 그 뒤로는 23:55에도 부르지 않는다.

## 7. 안 한 것
- Block Kit, 그래프 이미지, LLM 요약.
- 기존 `fetch_insights`·`hashtags.collect`·`devlog.report`의 지표 변경(2026-12-26에 내린 게시물 건너뛰기와 `MediaGone`만 더했다).

## 8. 성과 연결(로드맵 3B)
상태: 승인됨(2026-12-15, 로드맵 3B). 계획은 `docs/plans/commerce-ax-roadmap.md` 5장 3B 줄과 8장. 코드는 `devlog/post.py`(기록), `devlog/insights_report.py`(주간 보고), 검사 `harness/checks/loop_check.py`.

### 8.1 연결 방식
- 대기열 항목 `meta.json`에 선택 키 두 개를 둔다: `plan_id`(기획 `concept.id`, 파일 `studio/library/plans/<plan_id>.json`)와 `tags`(`{"hook", "format", "cta"}`, 분류 체계 값). 넣는 쪽은 기획에서 영상을 만드는 단계(3A)다. 변형마다 훅이 기획과 다를 수 있어 태그는 기획 파일이 아니라 그 영상의 `meta.json` 값을 쓴다.
- `devlog.post`가 게시할 때 두 키가 있으면 `posts.json` 기록에 그대로 옮긴다(대기열에서 이미 올라간 항목을 마무리하는 경로도 같다). 없으면 기록 모양은 지금과 같다.
- 보고는 `posts.json` → 스냅숏 게시물 항목에 `plan_id`·`tags`를 같이 남긴다. 그래서 지난 스냅숏으로 다시 쓴 보고서도 그때 태그를 쓴다.
- "연결된 게시물" = `plan_id`가 있고 `tags`에 hook·format·cta 세 값이 모두 있는 게시물. 기획 파일이 실제로 있는지, 값이 분류 체계 안인지는 검사(8.4)가 본다.

### 8.2 주간 보고에 더한 것
- `## 태그별 성과(기획 연결 게시물)`: 지난 7일에 올린 연결 게시물을 축(hook·format·cta)과 값마다 묶어 편 수, 조회 중앙값, 평균 저장, 평균 공유. 표 위에 "이번 주 받은 게시물 N편 중 연결 M편"을 적는다. 연결 게시물이 없어도 절과 머리줄은 나오고 "연결된 게시물이 없다"고 적는다.
- `## 다음 기획 제안(태그, 숫자 규칙)`: 축마다 편 수가 2 이상인 값 중 조회 중앙값이 가장 높은 값을, 그 중앙값이 이번 주 연결 게시물 전체 조회 중앙값(기준선)보다 높을 때만 제안한다(같으면 편 수가 많은 값). 아니면 그 축은 "보류"와 까닭을 적는다. LLM은 쓰지 않는다.
- 기계가 읽을 값: `devlog/out/reports/weekly-<YYYY-Www>.json`(`week`, `start`, `end`, `posts`(받은 게시물 수), `linked`(게시물별 `media_id`·`date`·`plan_id`·`tags`·`views`·`saved`·`shares`), `baseline_views`, `suggest`(축별 값 또는 null)). 기획 생성이 이 파일을 읽어 다음 주 입력으로 쓰는 일은 3B 뒤에 따로 넣었다(8.7).
- 슬랙 주간 글에 "기획 제안" 한 줄을 더한다.

### 8.3 커버리지 분모 규칙(숫자를 보기 전에 정함)
`insights_coverage` = 분자 / 분모. 분모는 아래 제외 규칙에 걸리지 않은 게시물 전부다. 제외 여부는 `plan_id` 유무로 정하지 않는다(그러면 늘 1.0이 된다).
- 제외 1 — 연결 전 게시: 날짜가 연결 시작일 `LINK_START` = 2026-12-16 앞인 게시물. 그때는 기록할 길이 없었다. 지금 있는 7편(2026-12-12 ~ 12-15, 내린 3편 포함)이 모두 여기에 든다.
- 제외 2 — 기획에서 나오지 않는 기존 생산 경로: `kind`가 `devlog`(그날 커밋으로 만든 개발 일지), 원본이 `ba-`로 시작하는 전후 비교(CutPick 데모), 원본이 `promo-`로 시작하는 가상 상품 릴스(`devlog.promoreel`이 자체 구상으로 만들고 분류 체계 태그·기획 파일이 없다). 다만 이 경로라도 `plan_id`가 붙어 있으면 분모에 넣는다. 3A가 새 앞머리를 만들면 기본으로 분모에 들어간다(빠뜨리면 낮게 나오는 쪽으로 틀린다).
- 제외 3 — 내린 게시물(`removed_at`). 주간 보고 합계와 같은 규칙(0장 5번)이다.
- 판정 미룸 — 검사 날짜(기본 오늘, 한국 시간) 당일이나 그 뒤 게시물. 09:00 스냅숏이 다음 날 생기기 때문이다. 어제 이전 게시물은 모두 분모에 든다(스냅숏 타이머가 멈추면 커버리지가 떨어져 드러난다).
- 분자 = 분모 중 (가) `plan_id`의 기획 파일이 있고 (나) `tags`의 hook·format·cta가 모두 분류 체계의 기획용 값(`studio.schema.plan_values`)이며 (다) 게시일 뒤에 찍힌 스냅숏(`devlog/out/insights/*.json`) 중 하나에 조회수가 있는 게시물.
- 분모가 0이면 값을 내지 않고 실패로 둔다("대상 없음"). 통과로 치지 않는다. 제외한 수는 까닭별로 결과 JSON에 함께 남긴다.

### 8.4 검사 `harness/checks/loop_check.py`
`worker/.venv/bin/python -m harness.checks.loop_check [--base devlog/out] [--plans studio/library/plans] [--date YYYY-MM-DD] [--json OUT]`. 기준값은 파일 안 `THRESHOLDS` 한곳.
- `insights_coverage` ≥ 0.95(8.3).
- `loop_report` = 참: 가장 최근 `weekly-*.md`에 두 절(8.2)이 있고, 같은 이름의 `.json`이 읽히며 필요한 키가 있다. 주간 보고 파일이 없으면 거짓.
- `suggestion_hit`: 이웃한 두 주(W의 `end` 다음 날이 W+1의 `start`)마다, W+1 연결 게시물 중 W의 제안 값(축 하나라도)과 태그가 같은 게시물을 "따른 편"으로 세고, 그중 조회가 W의 기준선 이상이면 맞음. 값 = 맞음 / 따른 편, n = 따른 편(모든 주를 더함). n ≥ 6이면 0.5 이상이어야 통과, n < 6이면 "판정 보류"로 적고 통과·실패에 넣지 않는다. 조회는 다음 월요일 보고 때의 누적값이라 두 주 모두 게시 뒤 1~7일 값이다.
- 하나라도 실패하면 종료 코드 1. 위반 사례(기획 파일 없음, 분류 체계 밖 값, 스냅숏 없음, 절 빠진 보고, 제안을 따른 편이 기준선 아래)로 실패하는 테스트는 `harness/tests/test_loop_check.py`.

### 8.5 한계
- 표본이 작다(3주 약 20편). 중앙값·제안은 방향만 보이고 통계적 결론은 내지 않는다.
- 게시 시각·요일, 계정 성장이 함께 섞인다. `suggestion_hit`의 기준선은 지난주 값이라 계정이 커지면 맞음이 늘어나는 쪽으로 치우친다.

### 8.6 안 한 것
- `studio.plan`이 `weekly-*.json`의 `suggest`를 읽는 연결(로드맵 8장 "plan.py가 읽는다")은 3A·기획 쪽 변경이라 따로 했다(8.7).
- 대기열 `meta.json`에 `plan_id`·`tags`를 실제로 넣는 쪽(3A).

### 8.7 기획 생성이 제안을 읽는다(2026-12-27)
- `worker/.venv/bin/python -m studio.plan <tagged.jsonl> --keyword ... --weekly devlog/out/reports`. 폴더면 이름순 마지막 `weekly-*.json`(가장 최근 주), 파일이면 그 파일의 `suggest`만 읽는다. 기획용 값(`studio.schema.plan_values`)이 아닌 값과 null은 버린다.
- hook·format 제안: 기획의 hook·format은 트렌드 조합이 정하고 코드가 검증하므로(`assemble`) 모델에게 넘기지 않는다. 대신 제안 값과 맞는 조합(맞는 축이 많은 순)을 조합 순환 앞에 한 번 더 넣어 그 조합 기획의 몫을 늘린다. 나머지 조합도 순환에 남긴다(표본이 작아 탐색을 남긴다, 8.5). 다만 순환이 맞는 조합 수만큼 길어지므로 `--count`가 순환 길이보다 작으면 맨 뒤 조합은 그 실행에서 기획이 나오지 않을 수 있다.
- cta 제안: 모델이 고르는 칸이라 brief에 `suggest: {"cta": 값}`을 넣고 사용자 프롬프트에 "기획에 어울리면 그 값을 쓴다" 한 줄을 더한다. 강제하지 않는다. 시스템 프롬프트(`plan@v2`)는 그대로다.
- `--weekly`가 없거나, 경로·보고가 없거나, JSON이 깨졌거나(경고 로그), 쓸 수 있는 제안이 없으면 조합 순서·brief·프롬프트가 인자 없이 돌린 것과 바이트까지 같다(`studio/tests/test_plan.py`).
- 깨진 가장 최근 보고 대신 그 앞 주로 내려가지 않는다(지난 제안을 이번 주 것처럼 쓰지 않는다). 보고가 몇 주 묵었는지는 보지 않는다.
