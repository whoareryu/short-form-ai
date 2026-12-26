# planA: AI 숏폼 자동 편집 서비스 기획서

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 상태: 개인 프로젝트(2026-12-08 결정, 처음에는 5인 팀 기획이었다). 혼자 진행하고 `main` 하나로 작업한다.
> 웹·백엔드·로그인·배포, 작업자의 맥북 경로(전처리·얼굴 블러·받아쓰기·plan·렌더·무음 영상), 사진 홍보 영상은 구현됐다(2026-12-11 표 갱신). 남은 일은 8·9장. 새 기능은 `docs/CLAUDE.md` 규칙대로 설계를 정한 뒤 구현한다.

---

## 1. 한 줄 정의

사용자가 올린 롱폼 영상을 AI가 분석해 **개인정보를 가리고**, **맥락에 따라 여러 개의 숏폼으로 자르고**, **분위기에 맞게 자막·스티커·필터를 입혀** 주는 서비스. 사람 편집자가 하던 컷 편집과 자막·효과 작업을 AI가 대신한다.

## 2. 전제와 해석

| # | 요청 표현 | 이 문서의 해석 |
| --- | --- | --- |
| 1 | "STT로 음성 인식" | 음성이 담긴 영상은 **STT**(Speech-to-Text, 음성→텍스트)로 대사를 텍스트로 먼저 추출한 뒤 맥락을 분석한다. |
| 2 | "백엔드는 Cloudflare, 온프레미스" | FastAPI 서버는 **내 장비(온프레미스, 2026-12-14부터 WSL 데스크탑, 그 전에는 Mac)** 에서 돌리고 **Cloudflare Tunnel**로 외부에 노출한다. 영상 파일은 **Cloudflare R2**에 둔다. Cloudflare Workers에서는 FFmpeg·PyTorch를 돌릴 수 없어서 Workers에 백엔드를 올리는 안은 뺐다. |
| 3 | 블러는 무음 영상 흐름에서 언급 | 비주인공 얼굴·번호판 블러를 **음성 영상에도 공통 단계로** 둔다. 사용자가 켜고 끌 수 있다. |
| 4 | "모델 학습 후 가져와 사용" | 대부분은 사전학습 모델을 그대로 쓴다. 파인튜닝은 번호판 검출 정도다. **학습뿐 아니라 추론에도 GPU가 필요하다.** 그래서 서비스 운영 중에도 GPU 장비가 켜져 있어야 한다(7장). |
| 5 | 혼자 진행 | 브랜치를 나누지 않고 `main`에서 작업한다. 푸시하면 CI·배포가 돈다(10장). |

## 3. 사용자 흐름

```
업로드 ─> 전처리 ─> 인물 리스트 ─> 주인공 선택 ─┬─ 무음 영상: 장면·위치 분할
                                               └─ 음성 영상: STT → 자막 검토·수정 → 맥락 분석
                                                         │
                         편집 결정서(EDL) 생성 <─────────┘
                                │
                         렌더링(블러·9:16·자막·스티커·필터) ─> 숏폼 여러 개 미리보기·다운로드
```

1. **업로드**: 브라우저가 R2에 직접 올린다(presigned URL, 큰 파일은 멀티파트). Vercel이나 Tunnel을 거치지 않는다. 요청 크기 제한 때문이다(7장).
2. **전처리**
   - 메타데이터를 읽는다(ffprobe).
   - 휴대폰 영상을 정규화한다. 가변 프레임레이트는 고정으로 바꾸고, 회전 메타데이터를 적용하고, HDR은 SDR로 톤매핑한다.
   - 분석용 저해상도 프록시를 만든다.
   - 오디오 트랙 유무와 음성 구간 비율(VAD)로 **음성 영상인지 무음 영상인지 판정**한다.
3. **인물 리스트**: 얼굴을 검출하고 추적한 뒤, 트랙 단위로 임베딩을 군집화한다. 인물마다 대표 썸네일을 보여준다. 사용자는 잘못 묶인 인물을 합치거나 나눌 수 있다.
4. **주인공 선택**: 사용자가 고른다. 주인공이 아닌 모든 얼굴은 블러 대상이 된다. **확실하지 않으면 블러한다.**
5. **분기**
   - **무음 영상**: 샷 경계를 찾고, 샷마다 이미지 임베딩을 계산한다. 인접 구간끼리 비슷하지 않으면 위치가 바뀐 것으로 보고 자른다. 숏폼 하나의 길이는 15~60초로 제한한다.
   - **음성 영상**: STT로 단어 타임스탬프가 달린 텍스트를 뽑는다. **사용자가 텍스트를 검토·수정한다.** 그다음 LLM이 주제 구간을 나누고 분위기를 판정한다.
6. **편집 스타일 결정** (숏폼 하나당 한 번 정하고, 사용자가 바꿀 수 있다)
   - **진지·무거움·알아듣기 어려움** → 풀자막 템플릿
   - **재미** → 하이라이트 구간에만 효과 자막 + 맥락 스티커 + 화면 필터(LUT)
7. **렌더링**: 블러 → 9:16 리프레이밍(주인공을 따라가는 크롭, 사람이 없으면 중앙 크롭) → 자막·스티커·필터 합성 → 인코딩.
8. **결과**: 숏폼 여러 개를 미리보고 다운로드한다.

## 4. MVP와 확장 범위

| 구분 | 포함 |
| --- | --- |
| **MVP (반드시)** | 업로드·전처리 / 얼굴 검출·추적·트랙 단위 군집 / 주인공 선택 / 비주인공 얼굴 블러 / 번호판 블러(사전학습 또는 zero-shot 모델) / 무음: 장면·위치 분할 / 음성: STT·자막 수정·LLM 구간 분할(숏폼 2~5개) / 분위기 판정(진지/재미) / 자막 템플릿 2종(풀자막, 하이라이트) / 주인공 중심 9:16 크롭 / 렌더·다운로드 |
| **준MVP (MVP가 끝까지 돈 뒤 결정)** | 고정 스티커 라이브러리(30~50개, 태그 포함) / LUT 필터 프리셋 3~5개 / 웃음·박수 소리 감지(분위기 판정 보조) |
| **확장 (여유 있을 때)** | 한국 번호판 파인튜닝 / 정밀 단어 정렬(WhisperX) / 화자 분리 / GPS 메타데이터 활용 / 애니메이션 자막 효과 / 다인물 리프레이밍 / 자막 타이밍 편집 UI |

입력 제한(MVP): **최대 30분, 1080p**. 2026-12-17 사용자 결정으로 10분에서 올렸다. 원본은 5GiB까지 받고, 100MB가 넘는 파일은 화면이 나눠 올린다(R2 멀티파트, `docs/design/backend-editing.md`).

## 5. 시스템 구조

```
[Vercel: Next.js UI]
      │ HTTPS (CORS)
      ▼
[Cloudflare Tunnel: api.<도메인>] ──> [온프레미스: FastAPI API 서버] ── [PostgreSQL]
      ▲                                       │  (jobs 테이블 = 작업 큐)
      │ HTTPS 폴링(서비스 토큰)                 │
[GPU 작업자: GPU PC]      ─────────────────────┘
      │
      └── presigned URL로 읽기·쓰기 ──> [Cloudflare R2: 원본·프록시·분석 JSON·결과 영상·모델 가중치]
                                         ▲
브라우저 ── presigned 업로드/다운로드 ────┘
```

- **API 서버는 가볍게 둔다.** 작업 생성, 상태 조회, presigned URL 발급만 한다. 오래 걸리는 처리를 API 요청 안에서 기다리지 않는다. Cloudflare 응답 타임아웃이 약 100초이기 때문이다. 상태는 폴링으로 확인한다.
- **큐는 Redis 없이 Postgres `jobs` 테이블로 만든다** (`SELECT … FOR UPDATE SKIP LOCKED`). 작업 상태가 이미 DB에 있으니 기준이 하나로 모이고, 관리할 서비스도 하나 준다. 처리량이 늘면 Redis를 붙인다.
- **GPU 작업자는 DB와 큐에 직접 붙지 않는다.** Tunnel을 거쳐 API를 호출한다: `POST /internal/jobs/claim`으로 작업을 받고, 성공은 `POST /internal/jobs/{id}/complete`, 실패는 `POST /internal/jobs/{id}/fail`로 알린다(자세한 형식은 `docs/spec/editing-worker-contract.md`). 미디어는 presigned URL로 주고받는다. 그래서 GPU PC가 집에 있어도 포트를 열거나 VPN을 깔 필요가 없다.
- **분석 결과는 캐시한다.** 각 AI 단계의 결과를 `영상 해시 → 결과 JSON`으로 R2에 저장한다. 이러면 GPU PC가 꺼져 있어도 맥북에서 그 뒤 단계(EDL 생성, 렌더)를 돌려 볼 수 있다.

### 5.1 핵심 계약

계약 파일의 원본은 JSON Schema로 `docs/spec/` 아래에 둔다. 백엔드 pydantic, `frontend/contracts/`, 작업자는 이 스키마에 손으로 맞춘다. 바꿀 때는 스키마, 백엔드 모델, `frontend/contracts/`, 작업자를 한 커밋에서 함께 바꾸고 계약 테스트(`backend/tests/pure/editing/test_contracts.py`)를 통과시킨다.

1. **작업 상태**
   `awaiting_upload → uploaded → preprocessing → awaiting_protagonist → analyzing → awaiting_transcript_review(음성만) → planning → rendering → done | failed`
   상태 전이는 도메인 엔티티 메서드로만 일어난다.
2. **분석 결과**
   - 인물 트랙: track_id, person_id, 프레임 구간, 프레임별 bbox, 대표 썸네일 키
   - 번호판 트랙
   - 샷·장면 경계
   - STT 세그먼트: 문장 id, 시작·끝, 단어 타임스탬프
   - (선택) 오디오 이벤트: 웃음·박수 점수
3. **편집 결정서 (EDL, JSON)**: 숏폼마다 다음을 적는다.
   - 구간 목록(문장 id 기준)
   - `style: full_subtitle | highlight`
   - 자막 큐, 스티커 큐(라이브러리 태그), 필터(LUT 프리셋 id)
   - 블러 대상 track_id 목록
   - 리프레이밍 키프레임

   AI 파트는 EDL을 **만들기만** 하고, 렌더러는 EDL을 **읽기만** 한다. 이 경계가 있어서 AI 파트와 렌더러를 따로 만들고 따로 시험할 수 있다.

### 5.2 저장소 배치 (현재 템플릿 규칙 기준)

| 위치 | 내용 |
| --- | --- |
| `backend/apps/editing` | `_template`을 복사해 만든다. 업로드·presigned URL 발급·영상 자산 키, 작업 상태 머신, jobs 큐, EDL 저장, 작업자용 내부 API. 업로드 완료가 곧 첫 작업 생성이라 하나의 BC로 시작하고, 업로드를 따로 쓰는 두 번째 사용처가 생기면 `media` BC로 나눈다. |
| `ports/output` | 저장소 포트(presign, 구현은 `adapter/outbound/storage/`에 boto3로), 작업 큐 포트(구현은 repository) |
| `backend/alembic/versions/` | 테이블 마이그레이션 |
| `worker/` (새 최상위 폴더) | GPU 작업자: 비전·오디오·언어 파이프라인과 렌더러. 의존성 파일, Dockerfile, `CLAUDE.md`를 따로 둔다. 백엔드와는 HTTP와 R2로만 만난다. |
| `loop/` | 모델 지표 실험(번호판 F1, 장면 경계 F1, STT CER 등). 사람이 `program/`과 `evals/`를 먼저 쓴다. 한 번에 실험 하나만 돌린다. |
| `docs/spec/` | 위 계약 3종의 JSON Schema |

- `backend/` 아래에는 `apps`, `core`, `tests`, `alembic`, `scripts` 외의 최상위 폴더를 만들 수 없다(아키텍처 테스트가 막는다). 그래서 작업자는 `worker/`로 분리한다. torch와 FFmpeg을 API 이미지에서 빼서 이미지 크기를 줄이는 효과도 있다.
- BC끼리는 import하지 않고 ID로만 참조한다. 환경 변수는 `backend/core/matrix/grid_keymaker_secret_manager.py`에서만 읽는다.
- `scripts/check.sh`는 작업자 테스트도 돌린다.

## 6. 기술 선택 (1안)

| 영역 | 1안 | 메모 |
| --- | --- | --- |
| 얼굴 검출·임베딩 | InsightFace(SCRFD + ArcFace) | **사전학습 가중치는 비상업 연구용 라이선스다.** 학생 데모는 괜찮지만 상용화할 때는 바꿔야 한다. 블러 단계는 원본 해상도(또는 타일)에서 검출해야 작은 얼굴을 놓치지 않는다. |
| 추적 | ByteTrack, 또는 IoU 추적 + bbox 보간 | 단순한 쪽부터 쓴다 |
| 인물 군집 | 트랙별 평균 임베딩 + 병합 군집(코사인 임계값) | 프레임 단위가 아니라 트랙 단위로 묶어야 샷이 바뀌어도 같은 사람으로 이어진다. UI에서 합치기·나누기를 지원한다. |
| 번호판 | 차량 검출(YOLOX-s, opencv_zoo, Apache 2.0) 안에서 번호판 검출(RT-DETRv2 R18, Open Images로 학습, Apache 2.0). 사용자 승인으로 2026-12-17에 넣었다(`docs/design/worker-plate-blur.md`) | YOLO 계열 공개 가중치는 GPL·AGPL 파생이라 쓰지 않았다. 한국 번호판 파인튜닝은 확장 범위다. 데이터셋 라이선스와 신청 기간을 먼저 확인한다. |
| 블러 안정화 | bbox 20~30% 확대, 트랙을 놓친 뒤에도 약 5프레임 유지, 구간 사이 보간 | 블러가 깜빡이며 얼굴이 드러나는 일을 막는다 |
| 장면·위치 분할 | PySceneDetect(샷 경계) + CLIP/SigLIP 샷 임베딩 유사도 | 4주 압축안에서는 PySceneDetect만 쓴다 |
| STT | faster-whisper `large-v3-turbo` + Silero VAD | VAD 필터가 없으면 무음·음악 구간에 없는 말을 지어낸다. 한국어 단어 타임스탬프는 거칠어서 정밀 정렬은 확장 범위다. |
| 맥락·분위기 | LLM API(구조화 출력) + (준MVP) 웃음·박수 소리 점수(YAMNet/PANNs) | LLM은 시간값이 아니라 **문장 id**를 돌려주게 한다. 시간을 지어내지 못하게 하고, 컷이 문장 경계에 맞게 한다. 영상당 비용 상한을 둔다. |
| 렌더링 | OpenCV 프레임 파이프(블러) → FFmpeg(크롭·ASS 자막·LUT·오버레이), NVENC 인코딩 | 한글 폰트(Pretendard 또는 Noto Sans KR)를 함께 넣고 libass `fontsdir`로 지정한다 |
| 스티커 | 라이선스가 확인된 고정 라이브러리 30~50개(OpenMoji, Noto Emoji 등)에 태그를 붙인다 | LLM은 태그 목록 안에서만 고른다 |
| 리프레이밍 | 주인공 bbox 중심 크롭 + 이동평균(또는 칼만) 스무딩 + 데드존 | 사람이 없으면 중앙 크롭 또는 배경 블러 레터박스 |

**처리 시간 추정** (10분 1080p30, RTX 3060~4070급 GPU 한 장. 벤치마크 전 추정치다)
- 단계별: 얼굴 검출 1~2분, 번호판 1~2분, STT 약 1분, 블러 렌더 60초 숏폼 1개당 약 1분
- 전체: **5~15분**
- VRAM: 모델을 한 번에 하나씩 올리면(GPU 동시 실행 1) 8~12GB 안에 들어간다. 여러 모델을 동시에 올리면 메모리가 부족해질 수 있다.

## 7. 인프라와 DB

### 7.1 배포 구성 (숫자는 각 서비스 문서에서 다시 확인할 것)

- **Vercel**은 UI만 서비스한다. 함수 요청 본문 한도가 약 4.5MB라 영상이 Vercel을 거치면 안 된다. 브라우저가 `api.<도메인>`(Tunnel)을 직접 호출하므로 FastAPI에 CORS를 설정한다.
- **Cloudflare Tunnel**
  - 고정 주소가 필요하므로 이름 있는 터널을 쓴다. 그러려면 Cloudflare에 연결된 도메인이 하나 필요하다.
  - Free·Pro 플랜은 요청 본문 약 100MB, 응답 타임아웃 약 100초다. 그래서 영상 업로드·다운로드는 R2 presigned URL로만 한다.
- **R2**
  - 업로드는 presigned PUT, 큰 파일은 presigned 멀티파트를 쓴다. 버킷 CORS에 PUT을 허용하고 `ETag` 헤더를 노출해야 한다.
  - presigned URL은 커스텀 도메인이 아니라 `<account>.r2.cloudflarestorage.com` 엔드포인트에서만 동작한다.
  - 무료 저장 용량은 약 10GB/월이다. 원본과 프록시는 N일 뒤 지우는 수명주기 규칙을 건다(원본 보관 기간은 개인정보 측면에서도 정해야 한다).
- **GPU 단일 장비 대비**
  - 작업자를 Docker 이미지와 모델 레지스트리로 묶는다.
  - 필요해지면 클라우드 GPU(RunPod·Modal 등)에서도 같은 이미지가 뜨는지 확인한다.
  - CPU 대체 경로도 둔다: whisper small int8, 저해상도 2~5fps 검출.

### 7.2 DB (결정: A, 운영 중)

| 안 | 장점 | 단점 |
| --- | --- | --- |
| **A. PostgreSQL 자체 호스팅 (온프레미스 Docker)** | 템플릿(SQLAlchemy·psycopg·alembic)과 그대로 맞다. 무료이고 API와 같은 장비라 지연이 가장 낮다. jobs 큐(`SKIP LOCKED`, `LISTEN/NOTIFY`)를 제약 없이 쓸 수 있다. | 백업과 복구를 직접 한다 |
| B. Supabase | 관리형 Postgres, 대시보드, 서울 리전 | 무료 약 500MB, 일주일쯤 쓰지 않으면 일시정지된다. 트랜잭션 풀러를 쓰면 `LISTEN/NOTIFY`가 동작하지 않는다. |
| C. Neon | 서버리스 Postgres, DB 브랜치 기능 | 무료 약 0.5GB, 쓰지 않으면 0으로 줄어 콜드스타트가 생긴다. 풀러 제약은 B와 같다. |
| D. Cloudflare D1 | Cloudflare 통합 | SQLite 계열이라 SQLAlchemy·psycopg·alembic을 쓸 수 없다. 템플릿과 맞지 않아 **비추천** |

- **추천: A로 시작한다.** 필요하면 `pg_dump`로 B나 C로 옮긴다. 다만 API가 온프레미스에 있는 동안에는 관리형 DB로 옮겨도 "서버가 꺼지면 서비스가 멈추는" 문제는 해결되지 않는다.
- 미디어는 DB가 아니라 R2에 두고, DB에는 키만 저장한다.
- A로 정해 Docker Postgres로 운영 중이다(2026-12-14 맥에서 WSL PC로 옮김). 백업은 매일 04:30 `pg_dump`로 로컬 `~/Backups/cutpick-db/`에 14개까지 남기고 R2 `backups/db/`에도 올린다(`backend/scripts/backup_db.sh`, systemd `backend/deploy/cutpick-db-backup.timer`).

## 8. 작업 영역과 진행 상황

| 영역 | 상태 | 내용 |
| --- | --- | --- |
| 웹 화면 | 완료 | 업로드, 인물 선택, 자막 검토, 결과 화면, 로그인·닉네임(`docs/design/frontend-screens.md`, `docs/design/identity-auth.md`) |
| 백엔드 | 완료 | `editing`·`identity` BC, DB, R2, jobs 큐, 작업자 내부 API, 운영 배포(Cloudflare Tunnel, Watchtower) |
| 작업자 뼈대 | 완료 | 폴링 루프, `plan` 처리기(LLM 구간 분할·분위기 판정), GPU PC 실행 안내(`docs/design/worker-runner.md`) |
| 전처리 | 완료(맥북 경로) | 음성/무음 판정, 얼굴 검출·추적·군집·인물 리스트·썸네일(YuNet·SFace, CPU) (`preprocess` 처리기, `docs/design/worker-face-blur.md`) |
| 분석 | 일부 완료 | mlx-whisper(맥)·faster-whisper(리눅스 GPU·CPU) 받아쓰기와 가짜 문장 거르기, 얼굴 블러 대상 트랙, 리프레이밍 키프레임(`worker/faces/reframe.py`) 됨. GPU PC(RTX 5060 Ti)에서 faster-whisper CUDA 받아쓰기 실행 확인(604초 영상 19.26초, `docs/review-verification/worker-gpu-pc.md`). 일치 CER 재측정은 남음. 번호판은 preprocess가 얼굴 표본 프레임에서 함께 찾아 `analysis/faces.json`의 `plates`에 넣고 render가 흐림이 켜져 있으면 가린다(`docs/design/worker-plate-blur.md`). 한국 번호판 라벨 200장 재현율은 아직 재지 않음 (`analyze` 처리기) |
| 무음 영상 구간 | 완료(다른 방식) | PySceneDetect 대신 화소 차이로 장면을 나누고 Claude가 장면 프레임을 보고 고른다(`worker/plan/silent.py`). 위치 분할 F1은 재지 않음 |
| 렌더 | 완료 | 중앙 9:16 크롭(가로 원본은 흐린 배경 위), 주인공을 따라가는 리프레이밍(sendcmd 크롭, `docs/review-verification/worker-reframe.md`), 훅 제목, 자막, 안내 화면, 얼굴 블러 합성, 인코딩 됨. GPU PC에서 `video_encoder()`가 `h264_nvenc`를 고르고 10분 영상 렌더에 썼다(`docs/review-verification/server-wsl-prep.md`, `docs/review-verification/worker-gpu-pc.md`) (`render` 처리기). 실행 기록은 `docs/review-verification/worker-mac-pipeline.md` |
| 스타일 자산 | 완료 | 자막 템플릿 2종(풀자막, 말하는 낱말 하이라이트) 됨(`docs/review-verification/worker-style-assets.md`). 스티커 8개(Fluent Emoji, 그림은 `worker/scripts/fetch_stickers.sh`로 받아 `worker/assets/stickers/`)와 색감 프리셋 3개(`worker/render/luts.py`, warm·cool·vivid) 중 분위기가 재미일 때 `plan` 처리기가 스티커와 warm을 EDL `stickers`·`filter`에 넣고 렌더(`worker/runner/handlers/render.py`)가 입힌다(`docs/design/worker-style-assets.md`) |
| 사진 홍보 영상 | 완료(기획서 밖) | 사진 1~5장과 설명으로 AI 음성·음악이 든 홍보 영상(`docs/design/promo-video.md`) |
| GPU PC 실행 | 완료(측정 일부 남음) | 리눅스 GPU·CPU requirements, faster-whisper 받아쓰기, NVENC 분기, 가중치 받기 스크립트 됨(`docs/design/worker-linux-gpu.md`). 2026-12-14 RTX 5060 Ti WSL에 설치, CUDA·NVENC 확인, 6~10분 영상 3개 전체 2분 12초~4분 4초(15분 기준 통과), 얼굴 검출 GPU 전환(`docs/review-verification/worker-gpu-pc.md`). 일치 CER 재측정과 CPU 줄 확인은 남음. 작업자 Docker 이미지는 만들지 않음(systemd+venv) |
| 외부 모델·자산 목록 | 완료 | `docs/design/third-party-assets.md`(모델 레지스트리를 겸함, 해시는 받기 스크립트가 원본) |

- 블러는 분석 단계가 "누구를 블러할지"(트랙)를 정하고, 렌더 단계가 "실제로 블러를 입힌다".
- GPU를 쓰는 작업(학습, 실험, 작업자)은 한 번에 하나만 돌린다.
- 다음 단계(측정·학습 루프와 고객용 기능)는 `docs/plans/develop-2026-12.md`.

## 9. 남은 작업 순서

단계마다 **검증** 칸이 종료 조건이다. 검증 결과는 `docs/review-verification/`에 실제로 실행한 내용만 적는다.

| 순서 | 작업 | 검증 |
| --- | --- | --- |
| 1 | GPU PC 준비: SSH 접속, 작업자 실행(`docs/design/worker-runner.md` 6장), 샘플 영상 3종(말하는 영상, 번호판이 나오는 무음 영상, 여러 인물이 나오는 영상, 각 1~2분) | 맥북에서 `ssh gpu`, 작업자가 운영 API에서 204를 받음 |
| 2 | 손으로 쓴 EDL로 컷만 렌더하는 `render` v0 | 샘플 영상에서 숏폼 1개 생성 |
| 3 | `preprocess`: 정규화, 음성 판정, 얼굴 검출·추적·군집 → 인물 리스트 | 실제 업로드가 인물 선택 화면까지 감 |
| 4 | `analyze`: STT(+VAD) | 음성 영상이 자막 검토 → plan → render까지 끝남(블러 없음) |
| 5 | 블러: 얼굴 블러 대상 트랙 + 렌더 합성, 블러 안정화 | 11장 얼굴 블러 기준 1차 측정 |
| 6 | 번호판, 리프레이밍, 하이라이트 자막 템플릿 | 두 템플릿 모두 렌더됨 |
| 7 | 무음 영상: 장면·위치 분할 | 무음 영상이 업로드부터 다운로드까지 끝남 |
| 8 | 품질: 합격 기준 측정, 10분 영상 성능 측정, CPU 대체 경로 | 11장 측정 결과 기록 |

### 범위를 줄일 때

- 번호판 파인튜닝은 하지 않는다.
- 위치 분할은 PySceneDetect만 쓴다.
- 스티커는 5~10개로 줄이거나 뺀다.
- 자막 수정은 텍스트만 고친다.
- 리프레이밍은 중심 크롭에 스무딩만 넣는다.
- 웃음 소리 감지는 뺀다.

## 10. 작업 규칙

- **브랜치**: `main` 하나에서 작업한다. 푸시하면 CI(`scripts/check.sh`)가 돌고, 운영 PC(WSL)의 `cutpick-autodeploy.timer`가 5분마다 `scripts/deploy.sh`로 그 커밋의 GHCR 백엔드 이미지(`:<SHA>`)를 받아 자동 배포하고(Watchtower는 2026-12-21에 뺐다), 화면은 Vercel이 바로 배포한다. 그래서 푸시 전에 `scripts/check.sh`를 통과시킨다.
- **운영 설정**: `backend/.env`만 바꾸면 자동 배포는 반영하지 않는다(새 커밋이 있을 때만 다시 띄운다). `docker compose -f docker-compose.prod.yml up -d`로 다시 만든다.
- **모델 가중치**
  - git에 넣지 않는다. R2 `models/`에 버전별로 둔다.
  - 이름·버전·sha256을 모델 레지스트리 파일로 관리한다.

## 11. 합격 기준 (제안, 평가 세트를 만들 때 확정)

| 항목 | 평가 세트 | 기준 |
| --- | --- | --- |
| 얼굴 블러 | 30초 클립 10개, 1fps 라벨 | 40px 이상 비주인공 얼굴이 95% 이상의 프레임에서 블러됨 / 주인공이 잘못 블러된 프레임 5% 이하 / 블러 없이 3프레임 넘게 노출되는 경우 없음 |
| 인물 군집 | 2~6명이 나오는 영상 10개 | 군집 순도 90% 이상 / 10개 중 8개 이상에서 주인공이 한 군집으로 묶임 / 인물 리스트가 실제 인원의 1.5배 이하 |
| 번호판 | 라벨링한 프레임 200장 | 재현율 90% 이상(IoU 0.3) |
| 위치 분할 | 여행 영상 5개(사람이 경계 표시) | 경계 F1 0.7 이상(±2초) |
| STT | 한국어 클립 10개(깨끗한 것과 시끄러운 것 절반씩) | CER 깨끗한 클립 10% 이하, 시끄러운 클립 20% 이하 / 무음 구간에 지어낸 문장 없음 / 자막 싱크 ±200ms |
| 분위기 판정 | 영상 20개(직접 진지/재미 라벨) | 일치율 80% 이상 |
| 숏폼 분할 | 영상 10개 | 컷이 100% 문장 경계에 맞음(규칙 검사) / 숏폼의 70% 이상이 "혼자 봐도 이해된다" 3/5점 이상 |
| 성능 | 10분 1080p 영상 | 전체 15분 이내 / 최대 VRAM 기록 |

모델 지표 개선 실험은 `loop/` 절차를 따른다. 평가 데이터는 git이 아니라 R2에 둔다.

## 12. 위험과 대응

| 위험 | 대응 |
| --- | --- |
| GPU 장비 1대 의존(꺼지거나 인터넷이 끊기면 서비스 중단) | 분석 결과 캐시, Docker 이미지와 모델 레지스트리, 클라우드 GPU 대체 확인, CPU 대체 경로, 시연 영상 미리 처리 |
| 긴 영상 처리 시간 | 입력 30분·1080p 제한, 프록시로 분석하고 선택된 클립만 원본 해상도로 렌더, NVDEC·NVENC |
| 개인정보 | 원본 보관 기간 정하기(R2 수명주기), 블러는 확실하지 않으면 블러, 결과 공유 전 사용자 확인 |
| 라이선스 | InsightFace 비상업 라이선스, 번호판 데이터셋 이용 조건, 스티커·폰트·LUT 라이선스를 쓰기 전에 목록으로 정리 |
| LLM 비용과 품질 | 영상당 비용 상한, 문장 id 기반 출력, 사용자가 스타일 변경 가능 |
| 혼자 진행해 범위가 큼 | MVP 먼저, 9장 순서대로 한 단계씩 끝까지, "범위를 줄일 때" 규칙 적용 |

## 13. 정할 것

정해진 것: DB는 A(Mac Docker Postgres), 도메인은 `cutpick.co.kr`(2026-12-10 `whoareryu.cloud`에서 옮김), LLM은 Claude(`claude -p`, 호출당 비용 상한), API 서버(Mac)와 GPU PC는 다른 장비.

1. LLM 월 예산.
2. 음성 영상에서도 블러를 기본으로 켤지(지금 화면 기본값은 켬).
3. 원본 영상 보관 기간(지금 R2 수명주기 14일).
