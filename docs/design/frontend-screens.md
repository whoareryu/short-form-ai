# 프론트엔드 화면 브레인스토밍 (이어서 작업용)

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> 상태: 브레인스토밍 결과. 아직 결정 전이다. 2026-12-03 Claude Code 대화를 정리했다.
> 용도: 브라우저(claude.ai) 대화에 이 파일을 붙여 넣고 이어서 논의한다.

## 1. 서비스 요약

사용자가 올린 롱폼 영상(최대 30분, 1080p)을 AI가 분석해 비주인공 얼굴을 블러하고(블러가 켜져 있으면 자동차 번호판도 흐린다. 놓칠 수 있다고 화면에서 안내하고 다운로드 전 확인에서 사용자가 직접 확인한다, `docs/design/worker-plate-blur.md`), 맥락에 따라 숏폼 2~5개(9:16)로 자르고, 분위기에 맞게 자막·스티커·필터를 입혀 주는 서비스다.

- 프론트엔드: Next.js(App Router), TypeScript, Tailwind CSS. Vercel에 올린다. 백엔드와는 HTTP와 `frontend/contracts/` 타입으로만 만나고, 호출은 `frontend/lib/api.ts`를 거친다.
- 백엔드: FastAPI(온프레미스, Cloudflare Tunnel로 노출). 영상은 브라우저가 Cloudflare R2에 presigned URL로 직접 올린다(Vercel·Tunnel을 거치지 않는다).
- 오래 걸리는 처리(5~15분)는 GPU 작업자가 하고, 프론트는 프로젝트 상태를 폴링한다.
- 현재 프론트엔드는 빈 시작 페이지(`frontend/app/page.tsx`) 하나뿐이다.
- 근거 문서: `docs/plans/planA.md`(기획), `docs/design/backend-editing.md`(백엔드 설계).

## 2. 프로젝트 상태 머신 (백엔드 기준)

```
awaiting_upload ─업로드 완료→ uploaded → preprocessing
preprocessing → awaiting_protagonist
awaiting_protagonist ─주인공 선택→ analyzing
analyzing ─┬─ 음성 영상 → awaiting_transcript_review ─자막 확정→ planning
           └─ 무음 영상 → planning
planning → rendering → done
done ─훅 제목·자막 스타일 고침→ rendering ─실패→ done(예전 결과 그대로, rerender_failed_at이 차서 결과 화면에 "숏폼을 다시 만들지 못했어요. 예전 결과는 그대로예요. 다시 시도해 주세요")
(done·failed 제외 모든 상태) → failed
failed ─retry→ 실패한 단계의 상태
```

## 3. 공개 API (prefix `/api/v1/projects`)

| 메서드·경로 | 용도 |
| --- | --- |
| `POST ""` | 프로젝트 생성. 응답에 `upload_url`, `upload_headers` |
| `POST "/{id}/upload-complete"` | 업로드 완료 알림 → 전처리 시작 |
| `POST "/{id}/multipart-upload"`, `.../parts`, `.../complete`, `.../abort` | 100MB가 넘는 원본 나눠 올리기. 시작하면 `{upload_id, part_size, parts[{part_number, size, upload_url}]}`, 실패한 파트는 `parts`로 새 URL을 받아 다시 올린다. `complete`는 파트 ETag를 받아 합치고 `upload-complete`와 같은 결과를 준다 |
| `GET "/{id}"` | 프로젝트 조회(폴링용). `status`, `media_kind`, `persons[{person_id, thumbnail_url}]`, `protagonist_person_ids`, `blur_enabled`, `failure_code`, `failure_reason` |
| `POST "/{id}/protagonist"` | body `{person_ids: [str](0~20개), blur_enabled: bool = true}`. 여러 id = 같은 인물로 합치기 |
| `GET "/{id}/transcript"` | `{segments: [{segment_id, start, end, text}]}` |
| `POST "/{id}/transcript/confirm"` | body `{edits: [{segment_id, text}]}`. 텍스트만 바꾼다 |
| `GET "/{id}/shorts"` | `{shorts: [{short_id, index, title, style, start, end, download_url}]}` |

상태가 맞지 않는 요청은 HTTP 409다. 프로젝트 만들기는 사용자 한도를 넘으면 429이고 `error`로 안내한다: `TooManyActiveProjects` "진행 중인 프로젝트가 많아요. 하나가 끝난 뒤 다시 시도해 주세요", `DailyProjectLimitReached` "오늘 만들 수 있는 수를 다 썼어요. 내일 다시 시도해 주세요". 재시도는 `POST /{id}/retry`(프로젝트마다 3번, 넘으면 429, 남은 횟수는 `retries_left`), 업로드 URL 재발급은 `POST /{id}/upload-url`이다.

클라이언트 계약(백엔드 리뷰 G-5, G-8):

- 상태를 바꾸는 요청(POST)은 응답이 올 때까지 버튼을 잠가 두 번 보내지 않는다. 409가 오면 오류로 보여 주지 않고 `GET "/{id}"`로 다시 읽어 그 상태의 화면으로 옮긴다(다른 창이나 재전송으로 이미 넘어간 경우).
- 자막·숏폼 조회는 준비 전 상태에서도 200과 빈 목록을 준다. 빈 목록을 "결과 없음"으로 읽지 말고 프로젝트 `status`를 먼저 본다. 자막은 `awaiting_transcript_review` 이후, 숏폼은 `done`일 때만 읽는다.

## 4. 화면 후보

### 4.1 핵심 흐름 (프로젝트 하나를 처음부터 끝까지)

| # | 화면 | 대응 상태 | 쓰는 API | 핵심 요소 |
| --- | --- | --- | --- | --- |
| 1 | 업로드 (`/video`, 사진은 `/photo`) | 생성 전 → `awaiting_upload` | `POST ""` → R2 PUT → `upload-complete`. 100MB가 넘으면 `multipart-upload` → 파트 PUT(동시 4개, 파트마다 4번까지 시도) → `multipart-upload/complete`(일시 오류면 2번 더). 취소하면 시작 응답을 기다리던 중이어도 `abort`를 부르고 멈춘다. 올리는 중의 422(`InvalidUpload`)는 파일 문제가 아니라 실패 화면(다시 시도하면 처음부터) | 파일 선택·끌어다 놓기, 30분·1080p 제한 사전 검사, 진행률, 블러 기본값 안내 |
| 2 | 처리 대기 (공용) | `uploaded`, `preprocessing`, `analyzing`, `planning`, `rendering` | `GET "/{id}"` 폴링 | 현재 단계 표시, 예상 5~15분 안내, 창을 닫아도 된다는 안내 |
| 3 | 인물 리스트·주인공 선택 | `awaiting_protagonist` | `POST "/{id}/protagonist"`, `POST "/{id}/persons/merge"`·`"/{id}/persons/split"`·`"/{id}/persons/reset"` | 인물 썸네일 그리드, 여러 명 선택 = 합치기, 블러 켜기/끄기, "주인공이 아닌 얼굴은 모두 블러" 안내. "같은 사람 합치기" 모드 버튼을 켜면 주인공 선택과 따로 2명 이상 골라 "한 사람으로 합치기"를 보내고, 합친 묶음이 있으면 "합친 것 되돌리기"를 보인다. 구성원이 2명 이상인 카드는 구성원 썸네일을 겹쳐 보이고 "N명을 합쳤어요"를 적는다(잘못 합친 낯선 얼굴이 블러 없이 나가는 것을 막으려고 주인공 고를 때도 보인다, 구현 `frontend/components/screens/ProtagonistScreen.tsx`) |
| 4 | 자막 검토·수정 (음성 영상만) | `awaiting_transcript_review` | `GET`·`POST transcript` | 문장별 시간·텍스트 목록, 텍스트만 수정, 원본 영상 함께 보기(문장 클릭 시 해당 시간으로 이동) |
| 5 | 결과: 숏폼 목록 | `done` | `GET "/{id}/shorts"` | 9:16 카드 2~5개, 미리보기 재생, 제목·구간, 개별 다운로드. 길이는 `cuts` 길이의 합, 구간 막대는 컷마다 따로 그리고 컷이 둘 이상이면 글자는 "원본 N구간". 카드 아래 자막 스타일 고르기(풀자막/하이라이트 라디오, 영상 프로젝트만): 다른 값을 고르고 "다시 만들기"를 누르면 `POST "/{id}/shorts/{short_id}/style"`로 그 숏폼만 다시 만든다(훅 제목 고침과 같은 흐름·오류 문구, 구현 `frontend/components/screens/ResultScreen.tsx`). 숏폼 응답에 낱말 시각이 없어 하이라이트는 막지 않는다. 카드 맨 아래 평가 줄 "이 숏폼 어때요?"(D4, `frontend/components/result/ShortFeedbackRow.tsx`, 사진 프로젝트도 보인다): 좋아요는 바로 `PUT "/{id}/shorts/{short_id}/feedback"`, 아쉬워요는 이유 칩(여러 개)·메모(300자, 글자 수 표시)를 펼쳐 "보내기", 눌린 버튼을 다시 누르면 `DELETE`로 취소. 처음 상태는 `GET "/{id}/shorts"`의 `feedback`. 다운로드를 확인하면 숏폼마다 `POST "/{id}/shorts/{short_id}/download"`를 결과를 기다리지 않고 보낸다(실패해도 내려받는다) |
| 6 | 실패 | `failed` | (재시도 API 없음) | `failure_reason` 문구, 실패 단계, 재시도 버튼 |

무음 영상은 3 → 2(처리 대기) → 5로 가고 4를 건너뛴다.

3번 화면의 "다른 사람 떼어 내기" 모드는 한 인물에 다른 사람 얼굴이 섞였을 때 쓴다. 인물을 눌러 펼치면 `members[].tracks`의 트랙 썸네일 격자가 보이고(썸네일이 null이면 "얼굴 사진 없음"으로 두고 고를 수 없다), 한 구성원 안에서 떼어 낼 얼굴을 골라 "새 인물로 떼어 내기"를 누르면 `persons/split`에 `{track_ids}`를 보낸다. 새 인물은 원래 인물 바로 뒤에 "나눠 만든 인물"로 선다. 떼는 쪽과 남는 쪽에 사진 있는 트랙이 하나 이상 있어야 버튼이 켜진다. 나누기가 성공하면 떼어 낸 원래 인물에 걸린 주인공 선택을, 되돌리기(`persons/reset`, 합치기와 나누기를 함께 되돌린다)가 성공하면 주인공 선택 전부를 비운다. 낯선 얼굴이 주인공으로 남아 블러 없이 나가지 않게 하려는 것으로 합치기 규칙과 같다. 트랙 목록이 없는 예전 결과(모든 구성원의 `tracks`가 빈 목록)는 모드 버튼을 숨긴다.

### 4.2 주변 화면

| 화면 | 필요성 | 메모 |
| --- | --- | --- |
| 내 프로젝트 목록 | 중간 | 사용자 계정이 없어 목록 API도 없다. MVP는 localStorage에 프로젝트 id만 저장하는 안 |
| 숏폼 상세·스타일 변경 | 나중 | 기획서 항목이지만 백엔드는 "스타일 재선택 후 재렌더"를 범위에서 뺐다 |
| 404·잘못된 링크 | 낮음 | 없는 프로젝트 id로 들어온 경우 |
| 공통 레이아웃 | 필수 | 헤더, 단계 진행 표시(업로드 → 인물 → 자막 → 결과) |

## 5. 기획서와 백엔드가 어긋나는 부분

1. 인물 나누기: 트랙 단위 데이터가 있는 결과에서만 된다. 트랙 목록이 없는 예전 결과는 나눌 수 없다(409 `TracksUnavailable`).
2. 재시도·업로드 URL 재발급: HTTP 경로가 없어 실패 화면의 재시도, 이어서 업로드하기는 백엔드 작업이 먼저 필요하다.
3. 결과 공유 전 확인: 기획서 12장(개인정보)의 "결과 공유 전 사용자 확인"을 결과 화면에 넣을지, 별도 단계로 둘지 정해야 한다.
4. 원본 미리보기: 자막 검토에서 영상을 같이 보려면 원본(또는 프록시) 읽기 URL이 필요한데 현재 응답에 없다.

## 6. 정해야 할 것 (다음 논의 시작점)

1. 첫 구현 범위를 핵심 흐름 1~6으로 잡을지. (제안: 그렇게 한다)
2. 프로젝트 목록을 localStorage로 만들지, 뺄지.
3. 라우팅 구조
   - A안(제안): `/projects/[id]` 주소 하나에서 `status`에 따라 화면을 바꾼다. 새로고침이나 링크 재방문에도 올바른 화면이 나온다.
   - B안: 단계마다 주소를 둔다(`/projects/[id]/protagonist` 등).
4. 위 결정 뒤 다음 작업: 와이어프레임, 또는 `frontend/contracts/` 타입 정의.

## 7. 소개 화면 (`/`)

> 상태: 승인됨(2026-12-15, 소개 화면 + 버튼 2개). 같은 날 "너무 비어 보인다"는 요청으로 실제 결과물을 채우는 개편 승인. 2026-12-16 "들어오자마자 컷픽인지 알게, 유리 패널과 인트로 영상" 요청으로 히어로에 브랜드 칸·인트로를 더함.

처음 들어온 사람이 5~6초 안에 무엇을 하는 곳인지 실제 결과물로 알게 하고, 두 입구로 보낸다. 로그인 없이 보인다.

- 라우트: `/`는 소개 화면(`components/screens/LandingScreen.tsx`), 긴 영상 업로드는 `/video`로 옮긴다. 사진 홍보 영상은 그대로 `/photo`. 업로드 화면의 입구 카드·로그인 뒤 돌아올 주소·실패/업로드 미완료 화면의 "새 영상 올리기"도 `/video`를 가리킨다. 로고는 그대로 `/`(소개 화면)로 간다.
- 순서: 히어로 → 만드는 순서 4단계 → 실제 결과물 갤러리 → 두 기능 칸 → 꼬리(영상 출처, 가상 상품 표시). 아래에 떠 있는 알약 입구가 따라다닌다.
- 히어로(2026-12-16 "영상 제작·편집 종합"으로 개편, 같은 날 밝은 컬러 화면으로): 큰 제목("영상 제작부터 편집까지, AI가 한 번에", `text-title-hero`, 2026-12-16 사용자 피드백으로 강조색과 옆 장식을 뺐다), 그 아래 왼쪽 설명(긴 영상은 숏폼으로, 사진은 홍보 영상으로)·같은 폭의 버튼 둘("숏폼 편집하기" → `/video` 코발트 주 버튼, "홍보 영상 만들기" → `/photo`)·조건 한 줄("숏폼 편집 · 홍보 영상 제작 · 자막·음악 자동", 회색 점). 오른쪽(좁은 화면은 아래) 유리 카드 안 `components/landing/HeroReel.tsx`: 실제 결과물 9:16 카드 다섯 장을 Y축 원 위에 세운 CSS 3D 캐러셀 배치(돌지 않는다, 크기는 캐러셀 폭 `cqw` 기준). 가운데 카드가 정면이고, 원근을 약하게 두어 나머지는 조금 작고 옅게 어둡게, 뒤로 돈 면은 어둡게 깐 포스터다. 처음 열 때(인트로가 있으면 끝난 뒤) 묶음 전체가 8px 아래에서 한 번 나타난다(0.4초). 패널은 기울지 않는다. 아래 타임라인은 늘 검은 트랙 위 코발트 고른 구간과 멈춰 있는 노란 재생 헤드다.
- 첫 화면 정체성(2026-12-16, 컬러 개편): 첫 화면은 테마와 무관한 밝은 컬러 섹션(`.scene`)이고 섹션마다 주색이 다르다(`docs/design/frontend-visual.md`). 히어로는 흰 → 옅은 회청 바탕에 코발트 빛 번짐 둘(`HeroBackdrop`, 움직이지 않는다)을 깔고, 그 위에 유리 카드(`.glass`) 둘을 둔다. 왼쪽 브랜드 칸은 로고·"CutPick"·"컷픽"·한 줄 설명("AI 영상 제작·편집 서비스")이고, 워드마크는 재생 헤드(밝은 바탕이라 황토색 `brand-text`)가 지나가며 드러난다(0.4초, ease-out). 오른쪽 "미리보기" 카드가 `HeroReel`을 감싼다. 만드는 순서는 청록 안개, 갤러리는 연회색 + 오렌지(마지막 칸은 오렌지 채움), 기능 칸은 영상 편집이 흰 → 코발트 → 남색 + 유리 카드, 영상 제작이 연분홍 + 코랄 원이다. 헤더는 이 화면·업로드 화면과 작업 화면(프로젝트 화면 전부, 로그인, 404)에서 밝은 막대(`AppHeader light`)이고, 관리자와 약관·개인정보 화면만 테마를 따른다. 작업 화면도 같은 날 단계마다 색이 다른 밝은 컬러 섹션이 됐다(`docs/design/frontend-visual.md` 0.4).
- 인트로 영상(`components/landing/IntroPlayer.tsx`): `public/landing/intro.{webm,mp4,jpg}`, 2250x1800(5:4)·4초·무음. 긴 타임라인 → 재생 헤드가 구간 넷을 고름 → 컷 → 9:16 숏폼 넷 → 로고와 워드마크. 코드로 그린 도형과 글자만 쓴다(`devlog/capture/intro/`, Playwright로 캔버스 프레임을 받아 FFmpeg로 묶는다). 화면 전체를 덮는 스플래시(배경 `#0B0F17`, 영상은 잘리지 않게 가운데 최대 크기)로 튼다. 사이트에 새로 들어올 때마다(탭 단위 `sessionStorage` `cutpick.introSeen` 없음, 2026-12-17 사용자 요청) 들어오자마자 틀고(같은 탭에서 다른 화면에 갔다 돌아오면 다시 틀지 않는다), 그동안 뒤 화면 스크롤과 첫 화면 등장 움직임(워드마크, 캐러셀 나타나기)을 멈춰 두었다가 끝나면 스플래시가 0.6초에 사라지며 시작한다. 상태는 `<html data-intro>`("play"/"done")이고 첫 그리기 전에 인라인 스크립트가 정해 깜빡이지 않는다. JS가 없으면 스플래시는 숨는다. 스플래시 오른쪽 아래 "건너뛰기"(Esc도 같다)와 아래 진행 막대가 있고, 떠 있는 동안 초점은 건너뛰기에 머문다. 끝나면 초점이 미리보기 패널의 "인트로 다시 보기"로 가고, 이 단추는 스플래시를 다시 띄워 처음부터 튼다. 움직임 줄이기 설정이면 저절로 틀지 않는다. 자동 재생이 막히면 바로 끝낸다. 화면 읽기 도구에는 영상 대신 한 문장 설명을 둔다.
- 만드는 순서(`components/landing/Steps.tsx`): 01 올리기 → 02 AI 편집(구간 고르기, 9:16 다시 잡기, 얼굴 흐림) → 03 주인공·자막 확인 → 04 받기. 네 칸 모두 같은 카드 틀이고, 미니 화면은 HTML·SVG 정지 그림이다(2026-12-17, 화면 캡처와 `IntroStage` 애니메이션을 대신). 앱의 네 단계와 같은 순서다.
- 갤러리: 결과물 카드 7개(숏폼 5, 홍보 영상 2)와 "영상 올리기" 칸. 카드마다 배지("숏폼" 또는 "홍보 영상"·"AI 음성"), 결과물 전체 길이, 제목, 원작자나 "가상 상품 · AI 예시".
- 기능 칸: 숏폼 만들기(인물 선택 도형 `FaceStage`, 정지 그림)와 사진 홍보 영상(넣은 가상 상품 사진 넉 장 → 나온 홍보 영상, `PhotoReel`). 설명·진행 순서·조건·입구 버튼. 칸과 그림은 스크롤로 움직이지 않는다.
- 알약 입구(`StickyCta`): 히어로 버튼이 화면 위로 사라지면 아래에서 올라오고(0.3초), 다시 보이면 내려간다. 숨은 동안은 `inert`. 앞에 "영상 제작·편집, 지금 시작해 보세요"(넓은 화면만), 버튼은 첫 화면과 같은 "숏폼 편집하기" → `/video`, "홍보 영상 만들기" → `/photo`.
- 재료(이것만 쓴다): 숏폼은 `docs/design/third-party-assets.md` 5-1절을 따르는 CC BY 원본(Wikimedia Commons, 2026-12-16 사용자 결정으로 사람 등장 허용, 모르는 행인이 크게 나오는 장면은 뺌)으로 만든 `worker/out/**/shorts/*.mp4`, 홍보 영상은 devlog 가상 상품 릴스(FLUX 사진, 사람·글자·로고 없음)와 그 사진, 화면 캡처는 `worker/out/screens/auto`(가짜 데이터). 클립마다 프레임을 뽑아 행인·로고를 확인했다. 꼬리에 원본 제목·원작자·링크·라이선스, 원작자가 추천한 것이 아니라는 말, 요청 시 내린다는 말과 "가상 상품, AI(FLUX) 사진" 표시를 둔다. 목록은 `components/landing/media.ts` 한 곳이다(클립 `CLIPS`, 원본 `CREDITS`, 갤러리 순서 `GALLERY`, 첫 화면 다섯 장 `HERO`). 갤러리를 바꿀 때는 이 파일만 고친다.
- 영상 파일: `public/landing/<이름>.{webm,mp4,jpg}`, 360x640·무음·4~9초, VP9 webm과 H.264 mp4, 포스터 jpg. `LoopVideo`가 화면에 보일 때만 재생하고 벗어나면 멈춘다. width/height와 포스터로 자리를 먼저 잡아 레이아웃이 흔들리지 않는다. 장식이라 화면 읽기 도구에는 숨기고 옆 글이 뜻을 전한다.
- 움직임: CSS 키프레임과 transform·opacity만 쓴다(새 의존성 없음). 도형 그림 시간표는 `components/landing/cue.ts`가 서버에서 키프레임 문자열로 만든다. 버튼은 누르면 0.97로 줄고(150ms), 마우스가 있는 기기에서만 hover 색이 바뀐다.
- 움직임 줄이기: `globals.css`가 애니메이션을 끄고, `LoopVideo`는 재생하지 않아 포스터가 정지 화면으로 보인다.
- 실존 브랜드·스톡 사진은 쓰지 않는다. 실존 인물은 위 결과물 숏폼(원본 작가 본인과 그 영상 속 사람)에만 나오고, 그 밖에 사람이 나오는 그림은 도형으로만 그린다.
