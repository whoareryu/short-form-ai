# CutPick

허브: [루트 CLAUDE.md](CLAUDE.md)

**영상이나 사진을 올리면 AI가 세로 숏폼 영상과 함께 올릴 글까지 만들어 주는 서비스.** 서비스 주소는 cutpick.co.kr이다.

첫 화면 위쪽 메뉴의 카테고리에서 고른다(목록은 `frontend/components/landing/categories.ts`, 화면 설계는 `docs/design/frontend-screens.md` 7장).

| 카테고리 | 주소 | 올리는 것 | 받는 영상 | 받는 글 |
| --- | --- | --- | --- | --- |
| 숏폼·릴스 | `/video` | 긴 영상 하나 | 9:16 숏폼 여러 편 | 숏폼마다 제목·캡션·해시태그 |
| 마케팅 영상 | `/photo` | 사진 1~5장과 무엇을 홍보할지 설명 | 15~30초 홍보 영상(장면 문구, AI 음성, 배경음악) | 제목·캡션·해시태그 |
| 여행일지 | `/travel` | 여행 사진 3~20장과 메모(짧은 영상 클립을 섞을 수 있다) | 찍은 순서대로 이은 15~60초 영상(배경음악, AI 음성 없음) | 함께 올릴 글과 날짜별 여행 일기 |
| 브이로그 | `/vlog` | 사진과 짧은 영상 클립 3~20개(클립 1개 이상) | 찍은 순서대로 이은 15~60초 영상(말소리 장면은 원래 소리, 배경음악) | 함께 올릴 글과 일기 |

결과 화면에서 영상을 미리 보고 내려받으며, 글 카드에서 글을 보고 복사하고 고친다. 글 형식은 `docs/spec/editing-worker-contract.md`에 있다.

## 숏폼·릴스: 긴 영상 → 숏폼

사람 편집자가 하던 컷 편집과 자막·효과 작업을 AI가 대신한다.
- **개인정보 가리기**: 주인공으로 고른 사람을 뺀 얼굴과 번호판을 블러한다.
- **맥락에 따라 자르기**: 말이 있는 영상은 음성을 받아쓴 뒤 LLM이 주제 구간을 나눈다. 말이 없는 영상은 장면과 위치가 바뀌는 곳에서 자른다.
- **분위기에 맞게 꾸미기**: 9:16으로 주인공을 따라 크롭하고, 진지한 영상에는 풀자막, 재미있는 영상에는 하이라이트 자막·스티커·필터를 입힌다.

```
업로드 → 전처리 → 인물 목록에서 주인공 선택 ─┬─ 음성 영상: 받아쓰기 → 자막 검토·수정 → 맥락 분석
                                             └─ 무음 영상: 장면·위치 분할
                                                      ↓
                    편집 결정서 → 렌더링 → 숏폼 여러 개와 글 미리보기·다운로드
```

## 마케팅 영상: 사진 → 홍보 영상

사진과 설명을 주면 Claude가 장면 구성표(훅 문구 → 사진 장면과 장점 문구 → 가게 이름·행동 유도 카드)를 쓰고 작업자가 FFmpeg로 렌더한다. 문구는 설명과 사진에 있는 것만 쓴다. 결과 화면에서 훅 문구를 고치면 그 영상만 다시 만든다. 설계는 `docs/design/promo-video.md`, 음성은 `docs/design/promo-narration.md`.

## 여행일지: 사진 → 여행 영상과 일기

마케팅 영상과 같은 엔진(`compose → promo_render`)을 쓴다. 사진은 촬영 시각순으로 잇고, 장소는 EXIF 위치를 오프라인으로 도시 이름까지만 바꿔 쓴다(좌표는 어디에도 남기지 않고, 위치 표시는 끌 수 있다). 주인공을 뺀 얼굴·번호판 흐림은 기본으로 켜지고, 결과 사진과 영상에는 EXIF를 남기지 않는다. 설계는 `docs/design/travel-diary.md`.

## 브이로그·영상 여행일지: 사진과 클립 → 영상과 일기

사진과 짧은 영상 클립 3~20개(클립 1개 이상, 클립 하나 3분·합계 10분까지)를 올리면 촬영 시각순으로 이어 15~60초 세로 영상과 일기 글을 만든다. 여행일지(`/travel`)에도 클립을 섞을 수 있다. 위치는 도시 이름까지만 쓰고 브이로그에서는 기본으로 꺼져 있다. 주인공 외 얼굴·번호판은 흐리고, 배경음악을 깔고, 말소리가 있는 장면만 원래 소리를 함께 살린다. 설계는 `docs/design/video-diary.md`.

## 구성

| 영역 | 폴더 | 기술 |
| --- | --- | --- |
| 화면 | `frontend/` | Next.js, Vercel |
| 서버 | `backend/` | FastAPI, PostgreSQL(작업 큐 겸용), 온프레미스 PC + Cloudflare Tunnel |
| GPU 작업자 | `worker/` | 얼굴 검출·블러, 받아쓰기, LLM 편집 기획, FFmpeg 렌더. 서버를 HTTP로 폴링 |
| 미디어 저장 | | Cloudflare R2(presigned URL로 직접 올리고 받는다) |

서비스 밖에서 같은 작업자 모듈을 다시 쓰는 생산 도구도 있다.
- `studio/`: 커머스 숏폼 생산(트렌드 수집 → 기획 → 변형 대량 생산)
- `devlog/`: 개발 일지·전후 비교·가상 상품 홍보 인스타그램 릴스를 만들고, 게시 전 교차검증을 거쳐 올린 뒤 인사이트를 보고
- `harness/`: 결과물 판정 검사와 에이전트 가드레일

자세한 구조는 `docs/ARCHITECTURE.md`, 기획은 `docs/plans/planA.md`에 있다.

<!-- progress:start -->
## 진행 현황

2026-12-01에 시작해 2026-12-28 기준 28일째, 머지된 PR 220개.

최근 7일(2026-12-22 ~ 2026-12-28) 머지된 PR 29개:

- [#234](https://github.com/whoareryu/short-form-ai/pull/234) feat\(reels\): 릴스 자막 배치 가이드\(안전 영역\) 적용
- [#233](https://github.com/whoareryu/short-form-ai/pull/233) feat\(frontend\): 내 작업 목록에 종류와 결과 수 표시
- [#232](https://github.com/whoareryu/short-form-ai/pull/232) feat\(frontend\): 디자인 개편 PR-B 첫 화면\(전체 화면 히어로, 용도 카드, 쇼케이스, 밝은 기능 구간, 질문\)
- [#231](https://github.com/whoareryu/short-form-ai/pull/231) feat\(backend\): 작업 목록 응답에 종류\(kind\)와 결과 수\(shorts\_count\)
- [#230](https://github.com/whoareryu/short-form-ai/pull/230) feat\(frontend\): 디자인 개편 PR-C 카테고리 네 화면\(큰 카드, 이름 통일, 결과 예시\)
- [#229](https://github.com/whoareryu/short-form-ai/pull/229) feat\(frontend\): 내 작업 목록 화면\(/projects\)과 닉네임 메뉴 \[내 작업\]
- [#228](https://github.com/whoareryu/short-form-ai/pull/228) feat\(frontend\): 디자인 개편 PR-A 기반\(밝은 노랑, 한글 제목체, 헤더·푸터, 로고 인트로\)
- [#227](https://github.com/whoareryu/short-form-ai/pull/227) docs\(plans\): 사이트 디자인 개편 계획\(승인 대기\)
- [#226](https://github.com/whoareryu/short-form-ai/pull/226) feat: 관리자 닉네임 메뉴에 대시보드 링크, 비관리자에게 관리자 화면 숨김
- [#225](https://github.com/whoareryu/short-form-ai/pull/225) fix\(devlog\): 인스타 인사이트가 계정의 실제 게시물을 모으도록
- [#224](https://github.com/whoareryu/short-form-ai/pull/224) chore\(admin\): 기획 현황·에이전트 맵 데이터를 12-27 상태로 갱신
- [#223](https://github.com/whoareryu/short-form-ai/pull/223) docs: 실제 상태와 어긋난 계획·검증·운영 준비 문서 바로잡기
- [#222](https://github.com/whoareryu/short-form-ai/pull/222) feat\(studio\): 기획 생성이 주간 보고 제안\(suggest\)을 읽음
- [#220](https://github.com/whoareryu/short-form-ai/pull/220) docs: 탈퇴 때 AI 개선 자료가 지워지는지 코드로 확인한 기록
- [#219](https://github.com/whoareryu/short-form-ai/pull/219) feat: 숏폼 편집 규칙을 릴스 기준으로 보강하고 첫 화면 카드 교체
- 그 밖에 14개

이 영역은 `harness/tools/update_readme_progress.py`가 매주 채운다(`.github/workflows/readme-weekly.yml`).
<!-- progress:end -->

## 개발

Claude Code는 이 폴더(루트)에서 실행한다. 하위 폴더에서 실행하면 `.claude/settings.json`의 `.env` 차단이 적용되지 않는다.

1. 준비: `scripts/setup.sh`
2. `backend/.env`와 `frontend/.env.local`의 값을 프로젝트에 맞게 바꾼다.
3. 정의와 계획: `docs/`에 쓰고 사람이 승인한다.
4. DB: PostgreSQL을 켜고 개발 DB와 테스트 DB(이름이 `_test`로 끝남)를 만든다. DB 없이도 기본 화면과 기본 검사는 동작한다.
5. BC 만들기: `backend/apps/_template`을 복사해 이름을 바꾸고 라우터를 `backend/main.py`에 등록한다.
6. 마이그레이션: `backend/`에서 `.venv/bin/alembic revision --autogenerate -m "설명"`, 내용을 확인한 뒤 `.venv/bin/alembic upgrade head`
7. 실행: `scripts/dev.sh`
8. 검사: `scripts/check.sh`
