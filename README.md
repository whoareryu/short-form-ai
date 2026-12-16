# CutPick

허브: [루트 CLAUDE.md](CLAUDE.md)

**긴 영상을 올리면 AI가 숏폼 여러 개로 잘라 편집해 주는 서비스.** 서비스 주소는 cutpick.co.kr이다.

사람 편집자가 하던 컷 편집과 자막·효과 작업을 AI가 대신한다.
- **개인정보 가리기**: 주인공으로 고른 사람을 뺀 얼굴과 번호판을 블러한다.
- **맥락에 따라 자르기**: 말이 있는 영상은 음성을 받아쓴 뒤 LLM이 주제 구간을 나눈다. 말이 없는 영상은 장면과 위치가 바뀌는 곳에서 자른다.
- **분위기에 맞게 꾸미기**: 9:16으로 주인공을 따라 크롭하고, 진지한 영상에는 풀자막, 재미있는 영상에는 하이라이트 자막·스티커·필터를 입힌다.

## 사용 흐름

```
업로드 → 전처리 → 인물 목록에서 주인공 선택 ─┬─ 음성 영상: 받아쓰기 → 자막 검토·수정 → 맥락 분석
                                             └─ 무음 영상: 장면·위치 분할
                                                      ↓
                          편집 결정서 → 렌더링 → 숏폼 여러 개 미리보기·다운로드
```

## 구성

| 영역 | 폴더 | 기술 |
| --- | --- | --- |
| 화면 | `frontend/` | Next.js, Vercel |
| 서버 | `backend/` | FastAPI, PostgreSQL(작업 큐 겸용), 온프레미스 PC + Cloudflare Tunnel |
| GPU 작업자 | `worker/` | 얼굴 검출·블러, 받아쓰기, LLM 편집 기획, FFmpeg 렌더. 서버를 HTTP로 폴링 |
| 미디어 저장 | | Cloudflare R2(presigned URL로 직접 올리고 받는다) |

서비스 밖에서 같은 작업자 모듈을 다시 쓰는 생산 도구도 있다.
- `studio/`: 커머스 숏폼 생산(트렌드 수집 → 기획 → 변형 대량 생산)
- `devlog/`: 개발 일지·홍보 릴스를 만들어 인스타그램에 올리고 성과를 보고
- `harness/`: 결과물 판정 검사와 에이전트 가드레일

자세한 구조는 `docs/ARCHITECTURE.md`, 기획은 `docs/plans/planA.md`에 있다.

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
