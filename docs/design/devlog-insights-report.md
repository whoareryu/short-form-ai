# 인스타 인사이트 자동 보고

허브: [루트 CLAUDE.md](../../CLAUDE.md)

상태: 설계 승인 대기(2026-12-15, 구현과 같은 PR). 코드는 `devlog/insights_report.py`, 실행 설정은 `devlog/deploy/cutpick-devlog-report.{service,timer}`. 기존 인사이트 모으기는 `docs/design/devlog-shorts.md` 9절, 형식별 보고는 `docs/design/devlog-growth.md` 8절.

## 0. 열린 질문(사용자가 고른다)
| # | 질문 | 추천 | 까닭 |
| --- | --- | --- | --- |
| 1 | 보고 시각 | **매일 09:00**(한국 시간), 월요일 같은 시각에 주간 보고 | 아침에 전날 하루가 끝난 숫자를 본다. 12:00·19:00 게시 전이라 그날 게시물이 섞이지 않는다 |
| 2 | 슬랙 글 모양 | **`text` 하나(mrkdwn)** | Block Kit은 블록마다 3000자 제한·구조가 따로 있어 코드가 늘고, 요약 4줄+게시물 목록이면 글 하나로 충분하다. 표는 파일에 둔다 |
| 3 | 지표 권한 | **먼저 `devlog/scripts/check_insights.py`로 확인**, 안 되면 `instagram_manage_insights`를 넣어 토큰을 새로 받는다(2026-12-15 처음 토큰에 없어 다시 발급, 절차는 `docs/design/devlog-shorts.md` 8절) | Meta 문서(IG Media insights)는 게시물 인사이트에 `instagram_basic`, `instagram_manage_insights`를 요구한다. 권한이 없으면 보고서 칸이 "권한 없음"으로 나온다 |
| 4 | 기존 3일 뒤 `insights.json`과 합칠지 | **지금은 따로 둔다**, 4주 뒤(2027-01 초) 해시태그 교체를 스냅숏 값으로 바꿀지 정한다 | 교체 규칙(`hashtags.rotate`)이 "게시 3일 뒤 값"에 맞춰져 있어 바꾸면 비교 기준이 흔들린다 |
| 5 | 내린 게시물 | **표에 "내림"으로 남기고 부르지 않는다**, 합계·평균에서 뺀다 | 지운 미디어는 API가 오류를 준다. 언제 무엇을 내렸는지는 남아야 숫자를 읽을 수 있다 |
| 6 | 주간 범위 | **월요일 보고 = 지난 월~일에 올린 게시물의 지금 누적값** | 게시물마다 나이가 다르지만, 주마다 같은 방식이라 형식끼리 비교하기에는 충분하다 |

## 1. 왜
사용자가 인스타 앱에 들어가 게시물마다 숫자를 옮겨 적지 않아도 매일 아침 슬랙과 파일로 성과를 본다. 기존 `devlog.report`는 게시 3일 뒤 한 번 모은 값만 보여 줘 "어제 무엇이 늘었나"를 알 수 없다.

## 2. 흐름
```
매일 09:00 cutpick-devlog-report.timer → python -m devlog.insights_report
  토큰 확인(GET /me, 실패하면 끝내고 systemd OnFailure가 scripts/notify.sh로 알림)
  → posts.json에서 최근 14일 devlog·beforeafter 게시물(removed_at 있으면 "내림", 부르지 않음)
  → 게시물마다 GET /{media_id}/insights, 계정 팔로워 수·프로필 방문
  → 스냅숏 devlog/out/insights/<날짜>.json
  → 전날 스냅숏 대비 증가분 → devlog/out/reports/daily-<날짜>.md
  → 월요일이면 weekly-<YYYY-Www>.md
  → 슬랙 Incoming Webhook(SLACK_REPORT_WEBHOOK, 없으면 경고만)
```
- 지난 날짜(`--date`가 오늘이 아님)는 API를 부르지 않고 남은 스냅숏으로 보고서를 다시 쓴다. 지금 값을 지난 날 값으로 남기지 않기 위해서다.
- `--offline`은 API 대신 3일 뒤 모아 둔 `insights.json`만 쓰고 스냅숏을 남기지 않는다(보고서 모양 확인용). `--dry-run`은 슬랙에 보내지 않고 출력한다. `--base`는 기록 폴더(기본 `devlog/out`).

## 3. 지표
- 게시물: `views, reach, likes, comments, saved, shares, ig_reels_avg_watch_time, reels_skip_rate`를 한 번에 부른다. Meta 문서(v27.0 IG Media insights, 2026-12-15 확인)에서 모두 REELS 지원이다. 하나라도 거절되면 기존 `publish.METRICS`, 그다음 `views,reach`로 줄인다(기존 `fetch_insights`와 같은 방식, 그 함수는 고치지 않았다).
- 릴스에 없는 것: `profile_visits`, `follows`(FEED·STORY만), `impressions`. 그래서 게시물별 프로필 방문·팔로우는 보고하지 않는다.
- 계정: 팔로워 수 `GET /{ig_user_id}?fields=followers_count`, 어제 프로필 방문 `GET /{ig_user_id}/insights?metric=profile_views&period=day&metric_type=total_value`. 계정 지표 문서 페이지는 확인 때 열리지 않아(404) 요청 모양은 기억에 기댄 것이다. 받지 못하면 칸을 "권한 없음"(403, 오류 코드 10, 200~299) 또는 "못 받음(상태 코드)"으로 두고 실패하지 않는다.
- 증가분: 개수 지표(조회·도달·좋아요·댓글·저장·공유)만 뺀다. 평균 시청 시간은 지금 값만 보인다. 전날 스냅숏에 없던 게시물은 0부터 센다. 전날 스냅숏이 없으면 증가분 대신 누적을 보인다.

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

## 7. 안 한 것
- Block Kit, 그래프 이미지, LLM 요약.
- 기존 `fetch_insights`·`hashtags.collect`·`devlog.report` 변경.
