# 화면 디자인 "편집실" 구현 계획

허브: [루트 CLAUDE.md](../../CLAUDE.md)

> **색 기준 갱신(사용자 결정 2026-12-18):** 아래 계획의 색 값은 지난 기준이다. 지금 기준은 어두운 화면 하나(밝은 화면 전환 없음), 바탕 먹색 `#16171B`, 카드 `#1F2127`, 영상·편집기 틀 `#0E0F12`이다. 강조색은 로고 노랑 `#F2C14E` 하나이고 노랑 위 글자는 먹색이다. 파랑·보라·주황 강조색은 쓰지 않고, 강조색은 주 버튼·선택·진행 표시·재생 헤드에만 쓰며 큰 면적에 칠하지 않는다. 토큰 값과 대비 수치는 `frontend/app/globals.css` 머리 주석이 기준이다.

> **상태(2026-12-27 확인): 구현했고, 뒤의 테마로 대체됨.** 작업 1은 `4b740ef`(토큰·어두운 기본 테마·`Timeline.tsx`·`useMediaDuration.ts`), 작업 3~7은 `608e03a`(모든 화면 다시 칠함, `HeroTimeline.tsx` 포함)로 main에 직접 커밋됐다. 아래 체크박스는 그때 갱신하지 않아 비어 있다. 작업 8(눈으로 확인)의 실행 기록은 찾지 못했다. 그 뒤 색은 #95(코발트, 2026-12-16)로 바뀌었고, 밝은·어두운 전환은 #100(전환 버튼 제거)으로 없어졌으며, 지금 테마는 #154(먹색 바탕·로고 노랑 강조, 2026-12-18 머지)다. 이 계획은 기록으로만 남기고 새로 실행하지 않는다.

> 실행 방법: 작업(Task)을 순서대로 하나씩 끝내고, 단계는 체크박스(`- [ ]`)로 표시한다. 커밋은 사람이 요청할 때만 한다.

**목표:** 승인된 설계 `docs/design/frontend-visual.md`대로 `frontend/` 모든 화면을 "편집실" 한 가지 모양으로 다시 칠한다(어두운 화면 기본, 밝은 화면 전환 유지).

**방식:** 토큰 이름은 그대로 두고 값만 바꾼 뒤(작업 1), 화면들이 함께 쓰는 타임라인 막대와 원본 길이 읽기를 만들고(작업 2), 화면을 묶음별로 바꾼다(작업 3~7). 기능·라우트·`frontend/contracts/`·백엔드는 건드리지 않는다.

**스택:** Next.js App Router, TypeScript, Tailwind v4(`@theme` 토큰). 새 라이브러리 없음.

**설계:** `docs/design/frontend-visual.md` (실행하는 사람은 둘 다 읽는다)

## 전체 제약
- 색 값은 설계 3.1 표를 그대로 옮긴다. 새 토큰은 `accent-text` 하나만 더한다.
- `text-accent`·`border-accent`·`outline-accent`·`decoration-accent`·포커스 테두리는 `accent-text`로 바꾼다. `bg-accent`·`text-accent-ink`·`bg-accent-soft`는 그대로 둔다.
- 모서리: 패널·영상 4px(`rounded-sm`), 버튼·입력 6px(`rounded-md`), 대화상자 8px(`rounded-lg`). `rounded-full`은 얼굴 썸네일, 테마·재생 아이콘 버튼, 상태 점에만 남긴다.
- 그림자는 대화상자 하나(`shadow-modal`)에만 둔다.
- 제목 굵기 700. 고정폭 글꼴은 타임코드·길이·진행률 숫자에만 쓴다.
- 없앨 것: `glass`, `hero-band`, `--glass-*`, `--hero-*`, `--color-glass-line`, `dcPulse`·`dcScan`·`dcBar`와 `animate-pulse-sq`·`animate-scan`·`animate-bar`, 알약 뱃지, hover 떠오르기, 첫 화면 바닥 큰 "CutPick".
- 움직임은 업로드 타임라인 등장 하나(약 1.2초, `transform`·`opacity`만)와 버튼 눌림만. 움직임 줄이기 설정이면 모두 끈다(지금 `globals.css` 규칙 유지).
- 직전 커밋 `9027463`의 접근성 수정(문장 행 포커스 테두리, 진짜 체크박스, 얼굴 타일 `<button aria-pressed>`, 나가기 경고, 닉네임 입력 포커스)을 되돌리지 않는다.

## 검토 때 특히 볼 것
1. 밝은 화면에서 노란 글자·선이 보이지 않는 곳: 강조 글자·선이 모두 `accent-text`인지(작업 1 검사, 작업 8 스크린샷).
2. 처음 방문(저장값 없음) + 기기가 밝은 설정: 어두운 화면으로 열리고, 브라우저 막대 색도 어둡다(작업 1).
3. 결과 화면에서 원본 주소가 만료됐거나(403) 길이를 못 읽음: 구간 막대만 사라지고 "원본 01:20–01:50" 글자는 남는다(작업 2·6).
4. 자막 검토 스크러버를 키보드로 쓸 때: 좌우 화살표 5초 이동, 포커스 테두리 보임, `role="slider"` 값 유지(작업 5).
5. 375px 좁은 화면: 업로드 타임라인의 9:16 프레임 셋이 한 줄로 들어가고 가로 스크롤이 생기지 않는다(작업 3·8).

---

### 작업 1: 토큰과 테마

**파일:**
- 수정: `frontend/app/globals.css`
- 수정: `frontend/app/layout.tsx`
- 수정: `frontend/components/ThemeToggle.tsx`(첫 상태 판단만)

**만드는 것:** 토큰 `--color-accent-text`(유틸리티 `text-accent-text`, `border-accent-text`, `outline-accent-text`, `bg-accent-text`). 다른 작업은 이것만 가정한다.

- [ ] **1단계: 검사 먼저 실행(실패 확인)**
  ```bash
  cd frontend
  grep -c "accent-text" app/globals.css            # 기대: 0 → 지금은 실패
  grep -n "prefers-color-scheme" app/layout.tsx     # 기대: 줄이 나옴 → 지금은 실패
  ```
- [ ] **2단계: `globals.css` 바꾸기**
  - `@theme` 기본값(= 어두운 화면)에 설계 3.1의 어두운 값, `[data-theme="light"]`에 밝은 값을 넣는다. 지금처럼 `[data-theme="dark"]`를 덮어쓰는 방식이 아니라 기본이 어둡고 밝은 화면이 덮어쓴다. 어두운 쪽에 `color-scheme: dark`, 밝은 쪽에 `color-scheme: light`.
  - `danger-soft`는 `danger`의 10% 투명(두 모드 각각), `off`는 어두운 `#5a5e65`, 밝은 `#a9afb7`(내 결정: `line-strong`과 같은 계열).
  - `--radius-card`는 4px로, `--shadow-modal`은 그대로.
  - `@custom-variant dark`는 `[data-theme="dark"]`를 그대로 따른다(처음 스크립트가 늘 값을 넣으므로).
  - 위 "없앨 것"의 유틸리티·변수·키프레임을 지운다. 기본 `:focus-visible` 테두리를 `var(--color-accent-text)`로, `h1, h2` 굵기를 700으로.
  - 파일 위 설명 주석을 "편집실" 기준으로 고친다.
- [ ] **3단계: `layout.tsx` 바꾸기**
  - `THEME_INIT`: 저장값이 `light`/`dark`가 아니면 `"dark"`. `matchMedia`를 쓰지 않는다. 같은 스크립트에서 `<meta name="theme-color">`의 `content`를 `dark → #1b1c1f`, `light → #eceef1`로 맞춘다.
  - `viewport.themeColor`는 미디어 조건 없이 `#1b1c1f` 하나.
- [ ] **4단계: `ThemeToggle.tsx`**
  - 첫 상태는 `dataset.theme === "light" ? "light" : "dark"`. `toggle`에서 `theme-color` 메타도 3단계와 같은 값으로 바꾼다. 모양은 그대로(설계 5장).
- [ ] **5단계: 검사 통과 확인**
  ```bash
  grep -c "accent-text" app/globals.css                                   # 1 이상
  grep -nE "prefers-color-scheme|matchMedia" app/layout.tsx               # 출력 없음
  grep -nE "glass|hero-|dcPulse|dcScan|dcBar|pulse-sq|animate-scan|animate-bar" app/globals.css   # 출력 없음
  npm run typecheck                                                        # 오류 없음
  ```
  컴포넌트에 남은 `glass` 등은 작업 3~7에서 지우므로 이 시점의 화면은 일부 깨져 보여도 된다.

### 작업 2: 공용 타임라인 막대와 원본 길이 읽기

**파일:**
- 만들기: `frontend/components/Timeline.tsx`
- 만들기: `frontend/lib/useMediaDuration.ts`

**만드는 것(다음 작업들이 쓰는 이름):**
```ts
// components/Timeline.tsx
export type TimelineRange = { start: number; end: number; tone: "pick" | "edited" | "plain" | "active" };
export function pctOf(t: number, duration: number): string; // 0~100% 문자열, duration<=0이면 "0%", 범위 밖은 잘라 냄
export function TimelineTrack(props: {
  duration: number;
  ranges: TimelineRange[];
  playhead?: number;        // 없으면 재생 헤드를 그리지 않는다
  className?: string;       // 높이 등은 쓰는 쪽이 정한다
  children?: React.ReactNode; // 슬라이더 등 겹칠 것
}): JSX.Element;
// lib/useMediaDuration.ts
export function useMediaDuration(src: string | null): number | null; // 못 읽으면 null
```
- `TimelineTrack`: `bg-sunken` 트랙, 4px 모서리, `aria-hidden`(뜻은 쓰는 쪽 글자가 전한다). 구간 모양: `pick`/`active` = `bg-accent-soft` + 좌우 2px `border-accent-text`, `edited` = 채움 없이 1px `border-accent-text`, `plain` = `bg-raised`. 재생 헤드 = 2px `bg-accent-text`, 트랙보다 위아래로 조금 길게.
- `useMediaDuration`: `document.createElement("video")`에 `preload="metadata"`, `src`를 넣고 `loadedmetadata`에서 유한한 `duration`이면 저장, `error`면 null. 언마운트 시 `src`를 비워 내려받기를 멈춘다. `src`가 null이면 null.

- [ ] **1단계:** 두 파일을 만든다.
- [ ] **2단계:** `npm run typecheck` 통과. (프런트에 테스트 도구가 없어 `pctOf` 동작은 작업 5·6 화면에서 확인한다: 0초 → 왼쪽 끝, 길이 초과 → 오른쪽 끝.)

### 작업 3: 헤더·업로드·로그인

**파일:** `components/AppHeader.tsx`, `components/Logo.tsx`, `components/AuthMenu.tsx`, `components/screens/UploadScreen.tsx`, `components/screens/LoginScreen.tsx`, `components/upload/LoginRequiredDialog.tsx`, 만들기 `components/upload/HeroTimeline.tsx`

**쓰는 것:** 작업 2의 `TimelineTrack`, `TimelineRange`.

- [ ] **1단계: 헤더** — `surface` 바탕 + 아래 1px `line`. 단계 표시는 "업로드 › 인물 선택 › 자막 검토 › 결과" 글자 줄, 지금 단계는 `fg` 글자 + 2px `accent-text` 밑줄, 지난 단계는 `fg-muted`, 남은 단계는 `fg-subtle`, 실패 단계는 앞에 `danger` 점. `stepperOf`가 undefined면 숨기는 동작(`70dcee1`)은 그대로. 좁은 화면에서 지금처럼 줄이는 방식은 유지.
- [ ] **2단계: `HeroTimeline`** — `export function HeroTimeline(): JSX.Element`. 10분(600초) 트랙, 눈금 00:00·02:30·05:00·07:30·10:00, `pick` 구간 셋(예: 50–130초, 230–295초, 420–515초, 위치는 만드는 사람 몫), 구간마다 9:16 프레임(`bg-media`, 4px) 하나와 가는 연결선. 좁은 화면에서는 프레임 셋을 트랙 아래 한 줄로. 등장: 재생 헤드가 왼쪽→오른쪽 1.2초 한 번 지나가고 구간·프레임이 차례로 `opacity`·`transform`으로 나타난다. CSS 키프레임은 `globals.css`에 이름 `ecSweep`, `ecReveal`로 추가하고, 움직임 줄이기에서는 최종 모습이 보여야 한다(키프레임의 시작 상태가 아니라 끝 상태가 기본 스타일이 되게 `animation-fill-mode: backwards`). 그림 전체 `aria-hidden`, 옆에 한 줄 설명 "고른 구간 하나가 세로 숏폼 하나가 돼요".
- [ ] **3단계: 업로드 화면** — 위쪽 넓은 화면에서 왼쪽 제목·설명, 오른쪽 점선 놓기 패널(`border-dashed border-line-strong`, 끌어 놓는 중엔 `border-accent-text`). 그 아래 `HeroTimeline`. "세 단계" 카드 3개를 타임라인 아래 한 줄 설명으로 줄인다. 자주 묻는 질문은 위아래 1px 선 목록. 바닥 큰 "CutPick" 띠와 `hero-band` 제거. 업로드·검사·로그인 요구 흐름 코드는 건드리지 않는다.
- [ ] **4단계: 로그인 화면** — `bg` 위 가운데 `surface` 패널 하나(1px `line`, 4px). 카카오·구글 버튼 색·모양은 그대로.
- [ ] **5단계: `LoginRequiredDialog`·`AuthMenu`·`Logo`** — 대화상자 규칙(`surface`, 8px, `shadow-modal`), 메뉴는 패널 규칙. 로고는 700 굵기 글자.
- [ ] **6단계: 검사**
  ```bash
  grep -nE "glass|hero-band|rounded-(2xl|3xl|card)|text-accent([^-]|$)|border-accent([^-]|$)" components/AppHeader.tsx components/Logo.tsx components/AuthMenu.tsx components/screens/UploadScreen.tsx components/screens/LoginScreen.tsx components/upload/   # 출력 없음
  npm run typecheck
  ```

### 작업 4: 처리 중·주인공 선택·실패·404·업로드 미완료·불러오는 중

**파일:** `components/StageList.tsx`, `components/screens/ProcessingScreen.tsx`, `components/screens/ProtagonistScreen.tsx`, `components/screens/FailedScreen.tsx`, `components/screens/NotFound.tsx`, `components/screens/UploadIncomplete.tsx`, `components/screens/Loading.tsx`, `components/ProjectView.tsx`, `app/not-found.tsx`(필요하면)

**쓰는 것:** `TimelineTrack`.

- [ ] **1단계: 처리 중** — 목록 위에 4장 단계 트랙: `TimelineTrack duration={4}`, 단계 i의 구간 `[i, i+1]`, 끝난 단계 `pick`, 지금 단계 `active`, 남은 단계 `plain`, 재생 헤드 `current + 0.5`(움직이지 않음). 트랙 아래 단계 이름 넷. 원본 미리보기 스캔 선과 깜박이는 점 제거. 경과 시간은 `font-mono tabular-nums`. 링크 복사 칸은 패널.
- [ ] **2단계: `StageList`** — 상태는 알약 대신 색 점 + 글자(진행 중 = `accent` 점 + "진행 중", 실패 = `danger` 점). 진행 바(`animate-bar`) 제거. 번호 색 `accent-text`.
- [ ] **3단계: 주인공 선택** — 얼굴 타일은 카드 없이 원형 썸네일 + 이름, 선택 시 2px `accent-text` 테두리. `<button type="button" aria-pressed>`와 `alt=""`·`loading="lazy"`는 유지. 오른쪽 요약은 왼쪽 1px 선으로 나눈 인스펙터 패널. 주 버튼은 `bg-accent text-accent-ink` 6px.
- [ ] **4단계: 실패·업로드 미완료·불러오는 중** — 같은 패널 언어. 불러오는 중 자리 표시는 4px 모서리 `bg-raised` 막대.
- [ ] **5단계: 404** — 큰 윤곽 숫자 대신 `font-mono tabular-nums`로 `--:--`. 문구·링크는 그대로.
- [ ] **6단계: 검사**
  ```bash
  grep -rnE "glass|animate-(pulse-sq|scan|bar)|rounded-(2xl|3xl|card)|text-accent([^-]|$)|border-accent([^-]|$)|outline-accent([^-]|$)" components/StageList.tsx components/ProjectView.tsx components/screens/{Processing,Protagonist,Failed,NotFound,UploadIncomplete,Loading}*.tsx   # 출력 없음
  grep -n "aria-pressed" components/screens/ProtagonistScreen.tsx   # 남아 있어야 함
  npm run typecheck
  ```

### 작업 5: 자막 검토

**파일:** `components/screens/TranscriptScreen.tsx`, `components/transcript/TranscriptPlayer.tsx`

**쓰는 것:** `TimelineTrack`, `TimelineRange`, `pctOf`.

- [ ] **1단계: 플레이어** — 모니터 4px 모서리. 스크러버는 `role="slider"`·`tabIndex`·클릭·좌우 화살표 5초(`SEEK_STEP`)·`aria-value*`를 그대로 둔 바깥 `div` 안에 `TimelineTrack`을 넣는다. `ticks` 대신 문장 구간을 받는다: props `ticks: Tick[]`를 `ranges: TimelineRange[]`로 바꾸고, 문장마다 `{start, end, tone}`(지금 문장 `active`, 고친 문장 `edited`, 나머지 `plain`), 재생 헤드 = `currentTime`. 지금 진행 채움(`accent-soft` 왼쪽 채움)은 없앤다(구간 블록과 겹쳐서). 스크러버 포커스 테두리는 기본 `:focus-visible`(`accent-text`). 시간 글자는 `text-accent-text`.
- [ ] **2단계: 문장 목록** — `TranscriptScreen`의 `ticks=` 넘기는 곳을 `ranges=`로. 지금 행 `bg-raised`(지금 `bg-accent-soft`), 번호·시간 `text-accent-text`, 행 포커스 `focus-within:shadow-[inset_0_0_0_2px_var(--color-accent-text)]`. "수정됨" 알약 → `accent-text` 점 + "수정됨" 글자. 필터 두 버튼은 6px 모서리 분할 버튼. "시작 – 끝 시간은 읽기 전용"은 고정폭이 아닌 보통 글꼴. `memo`, `useCallback`, `beforeunload`, `content-visibility`는 그대로.
- [ ] **3단계: 검사**
  ```bash
  grep -nE "rounded-(xl|2xl|full|\[20px\])|text-accent([^-]|$)|--color-accent\)" components/screens/TranscriptScreen.tsx components/transcript/TranscriptPlayer.tsx   # 출력 없음
  grep -nE "beforeunload|memo\(|role=\"slider\"|SEEK_STEP" components/screens/TranscriptScreen.tsx components/transcript/TranscriptPlayer.tsx   # 넷 다 나옴
  npm run typecheck
  ```

### 작업 6: 결과

**파일:** `components/screens/ResultScreen.tsx`, `components/result/ShortCard.tsx`, `components/result/ConfirmDialog.tsx`

**쓰는 것:** `TimelineTrack`, `useMediaDuration`.

- [ ] **1단계: 원본 길이** — `ResultScreen`에서 `const sourceDuration = useMediaDuration(project.source_url)` 한 번 읽고 카드마다 넘긴다.
- [ ] **2단계: `ShortCard`** — props에 `sourceDuration: number | null` 추가. 카드 유리·색 그라데이션(`HUES`) 제거 → `bg-media` 9:16 모니터 4px, 카드는 테두리 없는 칸(목록 전체가 "출력 빈" 패널). 스타일 표시는 알약 대신 점 + 글자(풀자막 = `accent` 점). 길이 `font-mono tabular-nums`. 제목 아래 `sourceDuration`이 있으면 `TimelineTrack duration={sourceDuration} ranges={[{start, end, tone:"pick"}]}`(높이 6px 안팎), null이면 막대 없이 "원본 01:20–01:50" 글자만. 재생 중 진행 막대는 `bg-accent`, 모서리 없음. 다운로드 버튼 6px.
- [ ] **3단계: `ResultScreen`·`ConfirmDialog`** — 패널·대화상자 규칙. 체크박스는 지금 `label` + `peer sr-only` 구조를 유지하고 색만 `accent-text`로(`peer-focus-visible:outline-accent-text`, 체크 표시 테두리 `border-accent-text`).
- [ ] **4단계: 검사**
  ```bash
  grep -nE "glass|HUES|oklch|radial-gradient|rounded-(xl|2xl)|text-accent([^-]|$)|border-accent([^-]|$)|outline-accent([^-]|$)" components/screens/ResultScreen.tsx components/result/   # 출력 없음
  grep -n "useMediaDuration" components/screens/ResultScreen.tsx   # 1줄
  npm run typecheck
  ```

### 작업 7: 남은 대화상자와 전체 정리

**파일:** `components/NicknameDialog.tsx`, 그리고 `frontend/` 전체 검색에서 걸리는 파일

- [ ] **1단계:** `NicknameDialog`를 대화상자 규칙으로. 입력 칸 포커스 테두리 `accent-text`, `name="nickname"`·`spellCheck={false}` 유지.
- [ ] **2단계: 전체 검사**
  ```bash
  cd frontend
  grep -rnE "glass|hero-band|hero-|animate-(pulse-sq|scan|bar)|rounded-(2xl|3xl|card)|\bshadow-(sm|md|lg|xl)\b|hover:-translate|text-accent([^-]|$)|border-accent([^-]|$)|outline-accent([^-]|$)|decoration-accent([^-]|$)|font-(extrabold|black)" app components   # 출력 없음
  npm run typecheck
  ```
  `shadow-modal`은 대화상자 셋에만 남는다: `grep -rln "shadow-modal" components` → 대화상자 파일 셋.

### 작업 8: 눈으로 확인과 마무리

- [ ] **1단계:** `frontend-dev` 스킬대로 로컬 백엔드(8001)와 화면(3000)을 띄우고, 지난번처럼 시험 사용자·세션·프로젝트(업로드 대기, 처리 중, 주인공 선택, 자막 검토, 결과, 실패)를 로컬 DB에 넣는다. 결과 프로젝트는 원본 주소가 실제로 읽히지 않으므로 "막대 숨김" 경우를 확인하고, 막대가 보이는 경우는 개발자 도구에서 `useMediaDuration` 대신 값이 들어갔을 때를 한 번 확인한다(로컬 R2 없으면 그 사실을 기록).
- [ ] **2단계:** 화면마다 어두운·밝은 화면 × 넓은 화면·375px 스크린샷. 위 "검토 때 특히 볼 것" 다섯 가지를 하나씩 확인한다. 저장값을 지운 새 창이 어두운 화면으로 열리는지 본다.
- [ ] **3단계:** 키보드로 확인: 자막 행 포커스 테두리, 스크러버 화살표, 확인 대화상자 체크박스, 얼굴 타일 선택, 고친 문장이 있을 때 새로고침 경고.
- [ ] **4단계:** `web-design-guidelines` 스킬로 바뀐 파일을 다시 점검하고 새로 생긴 문제는 고친다.
- [ ] **5단계:** 시험 데이터와 쿠키를 지운다. `scripts/check.sh` 통과.
- [ ] **6단계:** 결과를 사람에게 보고하고, 요청하면 성격별로 커밋한다(토큰·공용 / 화면별 / 문서).
