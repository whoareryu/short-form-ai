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
| 1 | 업로드 (`/video`, 사진은 `/photo`) | 생성 전 → `awaiting_upload` | `POST ""` → R2 PUT → `upload-complete`. 100MB가 넘으면 `multipart-upload` → 파트 PUT(동시 4개, 파트마다 4번까지 시도) → `multipart-upload/complete`(일시 오류면 2번 더). 취소하면 시작 응답을 기다리던 중이어도 `abort`를 부르고 멈춘다. 올리는 중의 422(`InvalidUpload`)는 파일 문제가 아니라 실패 화면(다시 시도하면 처음부터) | 파일 선택·끌어다 놓기, 30분·1080p 제한 사전 검사, 진행률, 블러 기본값 안내. 영상은 왼쪽 단 동의 체크 위에 "이렇게 만들어 줘(선택)" 칸(500자, `n/500`, 예시 칩 4개는 비었으면 넣고 아니면 ", "로 이어 붙임, 초안은 `sessionStorage` `cutpick.video.prompt`). 비어 있지 않을 때만 `prompt` 키를 보내고, 업로드 중·실패 화면(같은 프로젝트로 다시 시도)에서는 잠근다. 처리 대기·결과 화면은 "요청"과 `prompt_note`(따름·일부만·못 따름, 일부만·못 따름은 강조색 테두리)를 보인다(`frontend/components/VideoPromptNote.tsx`, 설계 `docs/design/prompt-shorts.md`) |
| 2 | 처리 대기 (공용) | `uploaded`, `preprocessing`, `analyzing`, `planning`, `rendering` | `GET "/{id}"` 폴링 | 현재 단계 표시, 예상 5~15분 안내, 창을 닫아도 된다는 안내 |
| 3 | 인물 리스트·주인공 선택 | `awaiting_protagonist` | `POST "/{id}/protagonist"`, `POST "/{id}/persons/merge"`·`"/{id}/persons/split"`·`"/{id}/persons/reset"` | 인물 썸네일 그리드, 여러 명 선택 = 합치기, 블러 켜기/끄기, "주인공이 아닌 얼굴은 모두 블러" 안내. "같은 사람 합치기" 모드 버튼을 켜면 주인공 선택과 따로 2명 이상 골라 "한 사람으로 합치기"를 보내고, 합친 묶음이 있으면 "합친 것 되돌리기"를 보인다. 구성원이 2명 이상인 카드는 구성원 썸네일을 겹쳐 보이고 "N명을 합쳤어요"를 적는다(잘못 합친 낯선 얼굴이 블러 없이 나가는 것을 막으려고 주인공 고를 때도 보인다, 구현 `frontend/components/screens/ProtagonistScreen.tsx`) |
| 4 | 자막 검토·수정 (음성 영상만) | `awaiting_transcript_review` | `GET`·`POST transcript` | 문장별 시간·텍스트 목록, 텍스트만 수정, 원본 영상 함께 보기(문장 클릭 시 해당 시간으로 이동) |
| 5 | 결과: 숏폼 목록 | `done` | `GET "/{id}/shorts"` | 9:16 카드 2~5개, 미리보기 재생, 제목·구간, 개별 다운로드. 길이는 `cuts` 길이의 합, 구간 막대는 컷마다 따로 그리고 컷이 둘 이상이면 글자는 "원본 N구간". 카드 아래 자막 스타일 고르기(풀자막/하이라이트 라디오, 영상 프로젝트만): 다른 값을 고르고 "다시 만들기"를 누르면 `POST "/{id}/shorts/{short_id}/style"`로 그 숏폼만 다시 만든다(훅 제목 고침과 같은 흐름·오류 문구, 구현 `frontend/components/screens/ResultScreen.tsx`). 숏폼 응답에 낱말 시각이 없어 하이라이트는 막지 않는다. 평가 줄 위에 글 카드 "함께 올릴 글"(`frontend/components/result/PostCard.tsx`, 사진 프로젝트도 보인다): `GET "/{id}/shorts"`의 `post`로 제목·캡션·해시태그(화면에서 `#`을 붙인다)를 보이고, "캡션 복사"는 캡션·빈 줄·`#태그`들을 한 번에 복사해 `role="status"`로 알린다. "고치기"는 그 자리 편집(제목 40자·캡션 300자·해시태그 10개×30자, 글자 수는 서버처럼 코드 포인트로 세서 표시, 공백만이면 막는다). 해시태그는 띄어쓰기·쉼표로 나누고 사용자가 붙인 `#`은 떼고 겹치면 하나만 둔다. 저장은 `PUT "/{id}/shorts/{short_id}/post"`에 받은 `body`·`sections`를 그대로 실은 글 전체를 보내고 영상은 다시 만들지 않는다(409·422·그 밖 오류는 한국어 문구, Esc는 취소, 닫으면 초점이 "고치기"로 돌아간다). `post`가 null이면(옛 결과, 글 만들기 실패) "이번 결과에는 글이 없어요" 한 줄만 두고 가짜 글을 만들지 않는다. 카드 맨 아래 평가 줄 "이 숏폼 어때요?"(D4, `frontend/components/result/ShortFeedbackRow.tsx`, 사진 프로젝트도 보인다): 좋아요는 바로 `PUT "/{id}/shorts/{short_id}/feedback"`, 아쉬워요는 이유 칩(여러 개)·메모(300자, 글자 수 표시)를 펼쳐 "보내기", 눌린 버튼을 다시 누르면 `DELETE`로 취소. 처음 상태는 `GET "/{id}/shorts"`의 `feedback`. 다운로드를 확인하면 숏폼마다 `POST "/{id}/shorts/{short_id}/download"`를 결과를 기다리지 않고 보낸다(실패해도 내려받는다) |
| 6 | 실패 | `failed` | (재시도 API 없음) | `failure_reason` 문구, 실패 단계, 재시도 버튼 |

무음 영상은 3 → 2(처리 대기) → 5로 가고 4를 건너뛴다.

3번 화면의 "다른 사람 떼어 내기" 모드는 한 인물에 다른 사람 얼굴이 섞였을 때 쓴다. 인물을 눌러 펼치면 `members[].tracks`의 트랙 썸네일 격자가 보이고(썸네일이 null이면 "얼굴 사진 없음"으로 두고 고를 수 없다), 한 구성원 안에서 떼어 낼 얼굴을 골라 "새 인물로 떼어 내기"를 누르면 `persons/split`에 `{track_ids}`를 보낸다. 새 인물은 원래 인물 바로 뒤에 "나눠 만든 인물"로 선다. 떼는 쪽과 남는 쪽에 사진 있는 트랙이 하나 이상 있어야 버튼이 켜진다. 나누기가 성공하면 떼어 낸 원래 인물에 걸린 주인공 선택을, 되돌리기(`persons/reset`, 합치기와 나누기를 함께 되돌린다)가 성공하면 주인공 선택 전부를 비운다. 낯선 얼굴이 주인공으로 남아 블러 없이 나가지 않게 하려는 것으로 합치기 규칙과 같다. 트랙 목록이 없는 예전 결과(모든 구성원의 `tracks`가 빈 목록)는 모드 버튼을 숨긴다.

### 4.2 주변 화면

| 화면 | 필요성 | 메모 |
| --- | --- | --- |
| 내 작업 목록(`/projects`) | 만듦(2026-12-27) | 아래 4.3 |
| 숏폼 상세·스타일 변경 | 나중 | 기획서 항목이지만 백엔드는 "스타일 재선택 후 재렌더"를 범위에서 뺐다 |
| 404·잘못된 링크 | 낮음 | 없는 프로젝트 id로 들어온 경우 |
| 공통 레이아웃 | 필수 | 헤더, 단계 진행 표시(업로드 → 인물 → 자막 → 결과) |

### 4.3 내 작업 (`/projects`, 2026-12-27)
처리에 5~15분이 걸려 사용자가 창을 닫았다가 돌아올 곳이다(계획 `docs/plans/site-redesign-2026-12.md` 4.2의 PR-D). 구현은 `frontend/app/projects/page.tsx`와 `frontend/components/screens/ProjectsScreen.tsx`.

- 데이터: `GET /api/v1/projects?limit=20&offset=N`(최근 만든 순). 항목은 `id`·`filename`·`kind`·`shorts_count`·`status`·`failure_code`·`created_at`·`updated_at`이고 다음 쪽 offset은 `next_offset`(없으면 null). 타입은 `frontend/contracts/editing.ts`의 `ProjectSummary`·`ProjectList`. 한 줄에 종류(헤더 카테고리 이름, 여행일지 두 종류는 하나로)·결과 수(1편 이상일 때)·만든 시각을 보인다(`kind`·`shorts_count`는 2026-12-27 백엔드에 추가).
- 한 줄: 원본 이름(사진·여행일지·브이로그는 첫 입력 이름, 길면 말줄임), 만든 시각(한국 시간), 상태 뱃지. 누르면 `/projects/[id]`.
- 상태 말: `uploaded`·`preprocessing`·`analyzing`·`planning`·`rendering`은 "처리 중 · 대기/준비/분석/구성/만들기"(노랑 테두리, 점이 깜박임), `awaiting_protagonist` "인물을 골라 주세요"·`awaiting_transcript_review` "자막을 확인해 주세요"(사용자 차례라 노랑 칠), `done` "완료", `failed` "실패"(danger), `awaiting_upload` "올리기 안 끝남".
- 다시 불러오기: 처리 중 항목이 하나라도 있으면 읽기가 끝날 때마다 15초 뒤 다시 읽는다(펼친 쪽 수만큼 처음부터). 탭이 숨겨지면 잡지 않고, 다시 보이면 바로 읽는다. 처리 중이 없으면 부르지 않는다.
- 빈 목록: "아직 만든 게 없어요" + "숏폼 만들기" 단추(`/video`). 목록이 있으면 제목 옆 "새로 만들기" 단추(`/video`), 다음 쪽이 있으면 "더 보기" 단추.
- 로그인 안 함(`/auth/me` 401): `/login?next=/projects`로 보낸다.
- 들어오는 길: 닉네임 메뉴의 "내 작업"(`frontend/components/AuthMenu.tsx`, 순서는 관리자면 대시보드 → 내 작업 → 닉네임 바꾸기 → 로그아웃 → 구분선 → 탈퇴하기). 작업 화면(`/projects/[id]`, 업로드 미완료 화면 제외)은 헤더 아래 작은 "내 작업으로" 링크로 돌아온다.
- 모양: 먹색 바탕 + 공통 헤더(`contained`)·꼬리, 줄마다 `.panel` 카드. 제목체(`font-display`)는 화면 제목 "내 작업"에만 쓴다.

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

## 7. 첫 화면 (`/`)과 카테고리 화면 (`/c/<slug>`)

> 상태: 2026-12-15 소개 화면 승인, 2026-12-16 인트로 영상 추가. 2026-12-18 사용자 요청("AI 영상 플랫폼처럼 위쪽 메뉴에 카테고리, 카테고리마다 영상과 글")으로 카테고리 중심으로 개편했다. 카테고리는 사용자가 정한 넷이다.

### 7.1 카테고리

목록·글·예시 영상은 `frontend/components/landing/categories.ts` 한 곳에 있다. 메뉴 순서도 이 파일 순서다.

| 카테고리 | 주소 | 상태 | 올리는 것 | 받는 영상 | 받는 글 | 이어지는 흐름 |
| --- | --- | --- | --- | --- | --- | --- |
| 숏폼·릴스 | `/c/shorts` | 지금 만들 수 있음 | 긴 영상 하나 | 9:16 숏폼 2~5편 | 숏폼마다 첫 화면 제목(훅 제목)과 자막 | `/video`(4.1절) |
| 마케팅 영상 | `/c/marketing` | 지금 만들 수 있음 | 사진 1~5장과 설명 | 15~30초 홍보 영상 | 장면 문구와 AI 음성으로 읽는 글 | `/photo` |
| 브이로그 | `/c/vlog` | 지금 만들 수 있음(실제 예시 영상은 아직 없어 구성 그림) | 하루 동안 찍은 짧은 영상 3~20개(클립 1개 이상, 사진 섞어도 됨)와 메모(선택), 위치 보여 주기(기본 끔)·얼굴 흐리기(기본 켬) | 찍은 순서대로 이은 15~60초 브이로그(배경음악, 말소리 장면은 원래 소리) | 시간대별 일기와 함께 올릴 글 | `/vlog`(`DiaryScreen` mode vlog, 진행은 구성 → 만들기, 다운로드 전 확인 창을 거친다) |
| 여행일지 | `/c/travel` | 지금 만들 수 있음(실제 예시 영상은 아직 없어 구성 그림) | 여행 사진·짧은 영상 3~20개와 메모, 위치를 도시 이름으로 보여 주기·얼굴 흐리기 켜기/끄기(기본 켬) | 찍은 순서대로 이은 15~60초 영상(배경음악, AI 음성 없음, 클립의 말소리 장면은 원래 소리) | 날짜별 여행 일기(결과 글 카드에서 펼쳐 보고 복사)와 함께 올릴 글 | `/travel`(`DiaryScreen` mode travel. 사진만이면 `POST /projects/travel`, 클립이 섞이면 `POST /projects/diary`. 다운로드 전 확인 창을 거친다) |

- 게시용 캡션 같은 따로 받는 글은 아직 없다. 숏폼과 마케팅 영상의 "받는 글"은 지금 엔진이 실제로 내는 글만 적는다.
- `/video`·`/photo` 흐름과 주소는 그대로다(`/photo`는 `PhotoPromoScreen`). `/travel`·`/vlog`는 `DiaryScreen`이다(7.7절). 카테고리 화면은 그 앞에 서는 소개이고 버튼이 기존 흐름으로 보낸다.
- 다른 주소(`/c/없는값`)는 404다(`dynamicParams = false`, 넷은 빌드 때 만든다).

### 7.2 위쪽 메뉴

- 2026-12-27(개편 PR-A): 단계 표시가 없는 모든 헤더(첫 화면, 카테고리 화면, 약관, 개인정보, 로그인, 404)는 로고 옆에 카테고리 넷(숏폼·릴스 → `/video`, 마케팅 영상 → `/photo`, 브이로그 → `/vlog`, 여행일지 → `/travel`)을 둔다(`components/header/SiteNav.tsx`). 1024px 이상은 마우스를 올리거나 포커스하면 아래로 판이 펼쳐진다(설명 한 줄, 올리는 것, 결과 미리보기, 바로 만들기, 예시와 만드는 순서 보기 → `/c/<slug>`). Esc는 판을 닫고 초점을 이름에 둔다. 지금 보는 카테고리는 노랑 밑줄과 `aria-current="page"`다.
- 오른쪽은 계정 메뉴(`AuthMenu`, 관리자면 [대시보드])와 로그인하지 않았을 때만 보이는 "무료로 시작" 단추(→ `/video`, `/login`·`/video`에서는 숨김).
- 1024px 미만은 [메뉴] 단추가 화면 전체를 덮는 메뉴를 연다(카테고리 넷과 미리보기, 로그인 전이면 [무료로 시작]·[로그인]). 열린 동안 뒤 스크롤을 막고 Tab은 판 안에서 돌며, Esc·닫기·링크로 닫히고 초점은 [메뉴]로 돌아온다.
- 업로드·작업 화면은 넓은 화면 가운데에 단계 표시를 두고 카테고리 메뉴는 두지 않는다(1024px 미만에는 [메뉴] 단추가 있다). 관리자 화면은 `nav={false}`로 메뉴를 끈다. 로고는 늘 `/`로 간다.

### 7.3 첫 화면 (`/`, `components/screens/LandingScreen.tsx`)

순서(2026-12-27 개편 PR-B, 계획 `docs/plans/site-redesign-2026-12.md` 3.3·4.2): 로고 인트로 → 히어로(`HomeHero`) → 용도 카드 줄(`UseCards`) → 큰 쇼케이스(`Showcase`) → 기능 탭 + 좌우 교차(`FeatureRows`, 유일한 밝은 구간) → 결과물 갤러리(`ResultStrip`) → 자주 묻는 질문(`HomeFaq`) → 꼬리(영상 출처, 큰 한 줄과 사이트 지도). 포인트 문구 부품(`components/ui/Mark.tsx`)은 구간당 한 곳 이하다.

- 히어로: `night` 바탕, 화면 높이 전체(헤더 64px 뺀 값)를 쓰고 상자 속 상자가 없다. `h1`은 제목체 `text-display-hero` "긴 영상, 볼 만한 구간만 / 숏폼으로 잘라 드려요"(「숏폼으로」는 자막 강조 박스 `Caption`). 바로 아래 올리기 칸: 끌어다 놓기 모양 + [숏폼 만들기]. 로그인했으면 `/video`, 로그인 전이면 `/login?next=/video`로 간다. 파일을 칸에 놓아도 같은 곳으로 가며, 실제 업로드는 `/video`가 하므로 놓기 전 칸 안에서 "거기서 이 영상을 한 번 더 골라 주세요"라고 알린다(파일은 넘기지 않는다). 1024px 이상은 둘레에 실제 결과물 조각 여덟 개(`public/landing/` 포스터, 앞쪽 둘은 반복 영상)가 떠 있고 스크롤하면 깊이만큼 살짝 떠오른다(`--sy`, 움직임 줄이기면 멈춤). 좁은 화면은 올리기 칸 아래 조각 다섯 장 한 줄. 예전 단계 진행 바·01~04 번호 버튼·슬라이드는 없앴다.
- 용도 카드 줄: 숏폼·릴스 / 마케팅 영상 / 브이로그 / 여행일지 큰 카드 넷(3:4, 표지가 없는 둘은 구성 그림 `PlannedStage`). 1024px 이상은 한 줄 넷, 좁으면 옆으로 넘긴다. 카드 전체가 `/c/<slug>` 링크다.
- 큰 쇼케이스: 가운데 실제 결과 숏폼 하나를 크게(반복 영상), 양옆은 작게(포스터). 가운데 아래에 입력창 모양 카드("이 영상, 숏폼으로 만들어 줘" + [만들기])가 걸치고, 카드 전체가 `/video` 링크다(실제 지시 문장은 `/video`의 선택 칸). 제목 한 곳에 손그림 밑줄 `Scribble`.
- 기능 탭 + 좌우 교차: `.light`(종이색) 구간. 위쪽 이름 탭(숏폼 / 마케팅 / 브이로그 / 여행)은 아래 줄로 가는 링크이고 화면 가운데 들어온 줄의 탭이 `aria-current`다(넓은 화면에서 헤더 아래 붙어 따라온다). 줄마다 먹색 시연 카드(숏폼: 원본 24:12 → 고른 구간 → 9:16 결과, 마케팅: 사진 넉 장 → 홍보 영상, 브이로그·여행일지: 구성 그림)와 이름·제목·설명·올리는 것/받는 것·버튼 둘(만들기 → 기존 흐름, 자세히 보기 → `/c/<slug>`)을 좌우 번갈아 둔다. 제목 한 곳에 형광펜 `Highlight`. 노랑은 버튼·형광펜 칠로만 쓴다.
- 결과물 갤러리: 실제 결과물 일곱 장(`GalleryCard`, 카드 아래 원본 출처 유지) + 마지막 칸 "다음은 내 영상 차례"(→ `/video`)로 여덟 칸. 1024px 이상 한 줄 넷, 그보다 좁으면 한 줄 둘이라 끊기는 줄이 없다.
- 자주 묻는 질문: 두 칸 `<details>` 목록(키보드로 열고 닫음). 답은 이미 공개한 사실만 쓴다: 무료로 써 볼 수 있음(헤더 "무료로 시작"), 올리기 한도(MP4·MOV·WEBM, 30분·1080p 이하), 처리 시간(보통 5~15분), 얼굴·번호판 흐림, 영상 14일 뒤 자동 삭제와 탈퇴 시 바로 삭제(개인정보처리방침 3·5절), AI 개선 동의(기본 꺼짐), 예시 영상 출처. 올린 영상·결과물의 저작권 귀속은 약관에 정한 문구가 없어 쓰지 않았다.
- 예전 첫 화면 부품 `HeroFrame`(슬라이드 영상 틀)과 `HowScroll`(스크롤 문장, "원본 34:12" 예시)은 지웠다. 마케팅 넓은 배너와 만드는 순서 번호 목록은 기능 교차 구간이 대신한다. 편집기 창(`HeroDeck`)·만드는 순서(`Steps`)는 `/c/shorts`, 사진 → 홍보 영상 그림(`PhotoReel`)은 `/c/marketing`에 그대로 있다.

### 7.4 카테고리 화면 (`/c/<slug>`, `components/screens/CategoryScreen.tsx`)

- 첫 칸: "02 / 04 ── 이름" 줄, 제목, 설명, 올리는 것/받는 영상/받는 글 표. 만들 수 있으면 주 버튼("숏폼 편집하기" → `/video`, "홍보 영상 만들기" → `/photo`, "여행일지 만들기" → `/travel`, "브이로그 만들기" → `/vlog`). 준비 중이면 올리기 단추를 두지 않고 "지금은 준비 중이라 올릴 수 없어요" 상자와 "숏폼·릴스로 먼저 만들기"(→ `/c/shorts`)만 둔다. 오른쪽 그림은 숏폼 `HeroDeck`, 마케팅 영상 `PhotoReel`, 여행일지·브이로그와 준비 중 `PlannedStage`.
- 숏폼·릴스만 그 아래 만드는 순서(`Steps`).
- 예시: 만들 수 있으면 그 카테고리 결과물(아직 없으면 예시 칸을 두지 않는다). 준비 중이면 "숏폼으로 먼저 만든 예시"라는 제목과 "<이름> 결과물이 아니에요"를 적고 지금 숏폼 편집으로 만든 결과물을 보인다.
- 꼬리는 첫 화면과 같다(`components/landing/SiteFooter.tsx`). 예시 영상이 있는 카테고리만 영상 출처를 함께 둔다.
- 2026-12-27(개편 PR-C): 제목은 한글 제목체(`font-display text-display-section`)이고, 마지막 줄 하나에만 형광펜(`Highlight`)을 칠한다.

### 7.4.1 업로드 네 화면(`/video`, `/photo`, `/vlog`, `/travel`, 개편 PR-C 2026-12-27)

- 위쪽 "무엇을 만들까요?"는 큰 카드 넷이다(`components/upload/EntryCards.tsx`). 이름과 순서는 위쪽 메뉴와 같은 `categories.ts`를 따른다: 숏폼·릴스(→ `/video`) / 마케팅 영상(→ `/photo`) / 브이로그(→ `/vlog`) / 여행일지(→ `/travel`). 카드 위는 어두운 그림 판(숏폼은 실제 결과물 표지 셋, 마케팅 영상은 넣은 사진 넉 장 → 홍보 영상 표지, 브이로그·여행일지는 구성 그림 `PlannedStage`), 아래는 이름과 "무엇 → 무엇" 한 줄. 지금 화면의 카드는 노랑 테두리·"지금 여기"·`aria-current="page"`다. 768px 미만은 옆으로 넘기는 한 줄이고 지금 화면의 카드가 보이게 줄만 옮겨 둔다. 예전 이름 "영상 편집"·"영상 제작"은 쓰지 않는다.
- 왼쪽 큰 제목은 한글 제목체, 포인트 문구는 화면마다 한 곳: 숏폼·릴스 "숏폼·릴스, AI에게 맡기세요"(형광펜 `Highlight`), 마케팅 영상 "마케팅 영상, 사진 몇 장이면 돼요"(자막 박스 `Caption`), 브이로그 "하루 찍은 조각을 브이로그와 일기로"(손그림 밑줄 `Scribble`), 여행일지 "여행 사진·영상으로 영상과 일기를 함께"(손그림 동그라미). 설명·올릴 수 있는 범위·입력 칸과 오른쪽 올리기 영역(파일 선택, 끌어다 놓기, 검사, 올리기 진행)은 그대로다.
- 올리기 영역 아래 "이렇게 나와요"(`components/upload/ResultExamples.tsx`): 숏폼은 실제 결과물 표지 셋(제목·길이), 마케팅 영상은 넣은 사진 넉 장 → 홍보 영상 표지 둘("가상 상품 사진으로 만든 AI 예시"), 브이로그·여행일지는 실제 예시가 없어 구성 그림과 그렇다는 한 줄. 그림은 모두 늦게 불러오고(`loading="lazy"`) 영상은 틀지 않는다. "예시 더 보기"·"자세히 보기"는 `/c/<slug>`로 간다. 결과물 표지를 보이는 `/video`·`/photo`는 꼬리에 영상 출처(`credits`)를 둔다.
- 진행 단계 표시(업로드 → 인물 선택 → 자막 검토 → 결과, 사진·일지는 올리기 → 구성 → 만들기 → 완료)는 헤더(PR-A)의 것을 그대로 쓴다. 지금 단계는 노랑 밑줄과 점으로 이미 공통 기준을 따른다.
- 밝은 구간은 두지 않는다(밝은 구간은 첫 화면 기능 설명 구간 하나뿐).

### 7.5 로고 인트로(2026-12-27, 예전 인트로 영상을 대신한다)

`components/landing/LogoIntro.tsx`: 첫 화면에서만, 탭 단위 `sessionStorage` `cutpick.logoIntro`가 없을 때 한 번 CutPick 로고를 1.35초 보여 주고 사라진다(가장 어두운 바탕 위 로고 두 조각이 위아래에서 들어와 어긋나게 잘리고 이름이 드러남). 첫 그리기 전에 인라인 스크립트가 `<html data-logo-intro="play">`를 정하고 1.4초 뒤나 누르기·키 입력에 바로 `"done"`으로 내린다(React 번들에 기대지 않는다). 판은 장식이라 화면 읽기 도구에는 숨기고, 뒤의 첫 화면은 그대로 그려진다. 스크롤은 떠 있는 동안만 막는다. 움직임 줄이기 설정이면 띄우지 않는다. 예전 7초 소개 영상(`IntroPlayer`, `public/landing/intro.*`)과 "인트로 다시 보기"는 지웠다.

### 꼬리(모든 공개 화면, 2026-12-27)

`components/landing/SiteFooter.tsx`: 가장 어두운 바탕에 큰 한 줄(제목체), 사이트 지도 세 칸(서비스 넷, 회사·문의 메일, 이용 약관·개인정보처리방침), 로고·설명·저작권 줄. 첫 화면·카테고리 화면·업로드 네 화면(`/video`, `/photo`, `/vlog`, `/travel`)·약관·개인정보·로그인·404에 붙는다. 관리자 화면과 프로젝트 작업 화면에는 두지 않는다. 예시 영상을 보이는 화면은 `credits`로 맨 위에 영상 출처를 둔다.

### 7.6 재료와 움직임

- 재료(이것만 쓴다): 숏폼은 `docs/design/third-party-assets.md` 5-1절을 따르는 CC BY 원본으로 만든 결과물, 홍보 영상은 devlog 가상 상품 릴스(FLUX 사진)와 그 사진. 클립 목록은 `components/landing/media.ts`(`CLIPS`, 원본 `CREDITS`, 편집기 창 다섯 장 `HERO`), 카테고리마다 보일 클립은 `categories.ts`에서 고른다. 꼬리에 원본 제목·원작자·링크·라이선스, 원작자가 추천한 것이 아니라는 말, 요청 시 내린다는 말과 가상 상품 표시를 둔다.
- 브이로그·여행일지 예시 영상은 아직 없다. 가짜 결과물, 가짜 후기, 가짜 수치를 두지 않고, 구성 그림(`PlannedStage`, 일기 종이는 글 줄만 긋는다)으로 둔다.
- 영상 파일: `public/landing/<이름>.{webm,mp4,jpg}`, 540x960·무음. `LoopVideo`·`GalleryCard`가 화면에 보일 때(마우스 기기의 갤러리 카드는 올렸을 때)만 재생한다. 포스터와 width/height로 자리를 먼저 잡는다. 장식이라 화면 읽기 도구에는 숨기고 옆 글이 뜻을 전한다.
- 움직임: CSS 키프레임과 transform·opacity만 쓴다(새 의존성 없음). 3D는 `Tilt`(카드 기울기, 편집기 창의 비스듬한 자세)와 카드가 일어서는 등장(`Reveal`)이다. 움직임 줄이기 설정이면 `globals.css`가 애니메이션을 끄고 영상은 포스터로 멈춘다.
- 색(사용자 결정 2026-12-18): 어두운 화면 하나. 바탕 먹색 `#16171B`, 카드 `#1F2127`, 영상 틀 `#0E0F12`, 강조색은 로고 노랑 `#F2C14E` 하나(노랑 위 글자는 먹색). 파랑·보라·주황 강조색은 쓰지 않고, 강조색은 주 버튼·선택·진행 표시·재생 헤드에만 쓰며 큰 면적에 칠하지 않는다. 값은 `frontend/app/globals.css`가 기준이다.
- 실존 브랜드·스톡 사진은 쓰지 않는다. 실존 인물은 위 결과물 숏폼(원본 작가 본인과 그 영상 속 사람)에만 나온다.

### 7.7 영상 여행일지·브이로그 (③, 설계 2026-12-18)

자세한 설계는 `docs/design/video-diary.md`. 화면 구현(2026-12-18)에 맞춰 7.1~7.4의 표와 문구를 고쳤다.
- 새 `DiaryScreen`(mode travel|vlog): 사진·클립(mp4·mov)을 섞어 3~20개(클립 1개 이상), 클립 미리보기·길이, 위치 토글(travel 켬, vlog 끔), 흐리기 토글(켬), 클립별 진행률과 실패 항목만 다시 올리기. 상한은 클립 3분·2 GiB, 합계 10분·4 GiB, HEIC는 거절하고 "높은 호환성" 설정을 안내한다.
- `/travel`은 DiaryScreen mode travel이 된다. 사진만이면 지금처럼 `createTravelProject`, 클립이 섞이면 `createDiaryProject`. 새 `/vlog`(mode vlog). `PhotoPromoScreen`은 `/photo` 전용으로 남는다.
- `categories.ts`: 브이로그를 "지금 만들 수 있음"(href `/vlog`, "브이로그 만들기")으로, 여행일지 올리는 것을 "여행 사진·짧은 영상 3~20개와 짧은 메모"로.
- 처리방침에 영상 클립 정보, 촬영 시각, 도시 이름(좌표 없음), 말소리 장면에 다른 사람 목소리가 남을 수 있다는 안내를 더한다.

## 8. 보안 머리말과 CSP (2026-12-21)

`frontend/next.config.ts`가 모든 응답에 `X-Frame-Options`·`X-Content-Type-Options`·`Referrer-Policy`·`Permissions-Policy`와 전체 CSP를 붙인다. CSP는 `Content-Security-Policy-Report-Only`로 붙여 위반을 지켜봤고(운영 주요 화면 위반 0건, 2026-12-27 확인), **2026-12-28 `Content-Security-Policy`로 강제 적용됨**. 머리말 이름은 `next.config.ts`의 `CSP_HEADER` 상수 하나로 정한다. 위반 보고를 받는 곳은 없어 막힌 요청은 브라우저 콘솔에만 남는다.

- 정책: `default-src 'self'`, `script-src 'self' 'unsafe-inline'`, `style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net`, `font-src 'self' https://cdn.jsdelivr.net`, `img-src 'self' blob: data: https://*.r2.cloudflarestorage.com`, `media-src 'self' blob: https://*.r2.cloudflarestorage.com`, `connect-src 'self' <NEXT_PUBLIC_API_BASE 출처> https://*.r2.cloudflarestorage.com`, `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`, `frame-ancestors 'none'`.
- `script-src 'unsafe-inline'` 결정(2026-12-21): 처음엔 hash 방식이었지만 Next가 페이지마다 넣는 인라인 스크립트 셋(Turbopack 청크 목록, `self.__next_f` 시작, RSC 데이터)은 빌드·페이지·요청마다 내용이 달라 hash로 미리 적을 수 없었다. nonce(`proxy.ts`)는 모든 화면을 동적 렌더링으로 만들어 정적 생성·CDN 캐시를 잃으므로 인라인을 허용했다. 세션 쿠키는 HttpOnly라 인라인 스크립트가 읽을 수 없고, 외부 스크립트·`object`·`base`·`frame`·연결 출처 제한은 그대로 남는다. 우리 인라인 스크립트는 첫 화면 로고 인트로 `INIT`(`frontend/components/landing/LogoIntro.tsx`) 하나다(2026-12-27 영상 인트로 `introInit.ts`를 대체).
- 반영: 위 `script-src` 결정은 #216(2026-12-26 머지, `560c74c`)으로 `frontend/next.config.ts`에 들어갔다. hash 계산을 지웠고, 머리말은 아직 `Content-Security-Policy-Report-Only`다. PR 기록: 로컬 운영 빌드 15개 페이지에서 위반 0건.
- `style-src 'unsafe-inline'`은 React `style` 속성(진행 막대 폭, 등장 지연 변수 등)이 많아 남긴다. 구글·카카오 로그인은 폼이 아니라 백엔드 주소로 이동이라 `form-action`에 넣지 않는다.
