/** /admin/plan 기획·기능 현황의 정적 데이터. 기획서(docs/plans/)와 머지된 PR·코드 경로로 확인한 것만 적었다.
 *  상태가 기록으로 확인되지 않으면 "확인 필요"로 둔다. 새 기능이 머지되면 손으로 더한다.
 *  갱신할 때는 PLAN_RECORDED_AT과 PLAN_BASIS(마지막으로 반영한 main 커밋)를 함께 바꾼다. 화면 머리에 그대로 보인다. */

export const PLAN_RECORDED_AT = "2026-12-27";
export const PLAN_BASIS = "main d7d6ee2(#196)까지 머지된 PR과 운영 PC systemd 타이머";

/** docs/plans/planA.md 1장 */
export const ONE_LINER =
  "사용자가 올린 롱폼 영상을 AI가 분석해 개인정보를 가리고, 맥락에 따라 여러 개의 숏폼으로 자르고, 분위기에 맞게 자막·스티커·필터를 입혀 주는 서비스.";

export type StepStatus = "done" | "partial" | "plan" | "unknown";
export const STEP_LABEL: Record<StepStatus, string> = { done: "완료", partial: "일부", plan: "계획", unknown: "확인 필요" };

export type Track = { name: string; doc: string; period: string; steps: { code: string; name: string; status: StepStatus; note: string }[] };

export const TRACKS: Track[] = [
  {
    name: "기획서 남은 작업",
    doc: "docs/plans/planA.md 8·9장",
    period: "2026-12-08 ~",
    steps: [
      { code: "1", name: "GPU PC 준비", status: "done", note: "RTX 5060 Ti WSL, 작업자 운영 중" },
      { code: "2", name: "render v0", status: "done", note: "렌더 처리기" },
      { code: "3", name: "preprocess 인물 리스트", status: "done", note: "인물 선택 화면까지" },
      { code: "4", name: "analyze 받아쓰기", status: "done", note: "자막 검토 → 렌더까지" },
      { code: "5", name: "얼굴 블러", status: "partial", note: "구현 완료, 11장 1차 측정은 라벨 대기" },
      { code: "6", name: "번호판·리프레이밍·하이라이트 자막", status: "done", note: "번호판 자동 흐림 #126" },
      { code: "7", name: "무음 영상 분할", status: "done", note: "화소 차이 방식으로 대체, F1 미측정" },
      { code: "8", name: "품질 측정", status: "partial", note: "10분 영상 성능만 통과, CER 등 남음" },
    ],
  },
  {
    name: "디벨롭: 측정·학습 루프와 고객 기능",
    doc: "docs/plans/develop-2026-12.md",
    period: "2026-12-17 ~",
    steps: [
      { code: "D1", name: "평가 하네스", status: "done", note: "#110, 라벨 검수 #120" },
      { code: "D2", name: "VFR 원본 정규화", status: "done", note: "#115" },
      { code: "D3", name: "자막 스타일 바꾸기", status: "done", note: "#109 · #111" },
      { code: "D4", name: "고객 피드백 수집", status: "done", note: "#112 · #113" },
      { code: "D5", name: "인물 합치기·나누기", status: "done", note: "#116 · #117 · #121 · #123" },
      { code: "D6", name: "분석 결과 재사용", status: "done", note: "#114" },
      { code: "D7", name: "피드백을 프롬프트 예시로", status: "plan", note: "피드백이 쌓인 뒤" },
      { code: "+", name: "여행일지(사진)", status: "done", note: "#138 · #139 · #140" },
      { code: "+", name: "영상 여행일지·브이로그", status: "done", note: "#149 · #151 · #153" },
      { code: "+", name: "지시 문장 숏폼 1단계", status: "done", note: "#152 · #155 · #157, 2·3단계는 계획" },
    ],
  },
  {
    name: "커머스 숏폼 AX 3주",
    doc: "docs/plans/commerce-ax-roadmap.md",
    period: "2026-12-16 ~ 2027-01-05",
    steps: [
      { code: "1A", name: "트렌드 수집", status: "unknown", note: "구현 #34, 수량 기준 통과 기록 확인 필요" },
      { code: "1B", name: "분류·태깅", status: "done", note: "#35 · #44, 정답 60편 통과" },
      { code: "1C", name: "기획 스키마·생성", status: "done", note: "#35 · #87 기획 20건" },
      { code: "1D", name: "권리·표시 규칙", status: "done", note: "#34 · #56" },
      { code: "1E", name: "로컬 영상 생성 측정", status: "done", note: "#43, 기준 미달로 still_motion 위주" },
      { code: "2A", name: "샷 분해·교체 행렬", status: "done", note: "#51, F1 0.978" },
      { code: "2B", name: "변형 밤 배치", status: "done", note: "#53 · #90" },
      { code: "2C", name: "품질 지표", status: "done", note: "#52" },
      { code: "2D", name: "캐릭터·시리즈", status: "plan", note: "구현 흔적 없음" },
      { code: "3A", name: "변형 게시", status: "unknown", note: "구현 #80 · #81 · #82, 게시 7편 기준 확인 필요" },
      { code: "3B", name: "성과 연결", status: "unknown", note: "구현 #49, 실제 주간 보고 기준 확인 필요" },
      { code: "3C", name: "포트폴리오 대시보드", status: "plan", note: "studio/dashboard.py 없음" },
    ],
  },
];

export const AREAS = ["화면", "백엔드", "작업자", "devlog", "studio"] as const;
export type Area = (typeof AREAS)[number];
export type FeatureStatus = "live" | "dev" | "off" | "plan" | "unknown";
export const FEATURE_LABEL: Record<FeatureStatus, string> = { live: "운영 중", dev: "개발 중", off: "꺼 둠", plan: "계획", unknown: "확인 필요" };

export type Feature = { name: string; areas: Area[]; status: FeatureStatus; routes: string[]; evidence: string; note?: string };

const P = "/projects/[id]";

export const FEATURES: Feature[] = [
  // 고객 화면 흐름
  { name: "긴 영상 숏폼 업로드(30분, 큰 파일 나눠 올리기)", areas: ["화면", "백엔드"], status: "live", routes: ["/video"], evidence: "#119 · frontend/app/video" },
  { name: "처리 진행 화면", areas: ["화면", "백엔드"], status: "live", routes: [P], evidence: "#11 · ProcessingScreen.tsx" },
  { name: "인물(주인공) 선택", areas: ["화면", "백엔드", "작업자"], status: "live", routes: [P], evidence: "ProtagonistScreen.tsx · handlers/preprocess.py" },
  { name: "같은 인물 합치기·되돌리기", areas: ["화면", "백엔드"], status: "live", routes: [P], evidence: "#116 · #117" },
  { name: "잘못 묶인 얼굴 떼어 내기", areas: ["화면", "백엔드", "작업자"], status: "live", routes: [P], evidence: "#121 · #123 · #125" },
  { name: "자막 검토(음성 영상)", areas: ["화면", "백엔드", "작업자"], status: "live", routes: [P], evidence: "TranscriptScreen.tsx · handlers/analyze.py" },
  { name: "결과 보기·다운로드", areas: ["화면", "백엔드"], status: "live", routes: [P], evidence: "#24 · ResultScreen.tsx" },
  { name: "훅 제목 고치기(그 숏폼만 재렌더)", areas: ["화면", "백엔드", "작업자"], status: "live", routes: [P], evidence: "#18 · ResultScreen.tsx" },
  { name: "자막 스타일 바꾸기", areas: ["화면", "백엔드"], status: "live", routes: [P], evidence: "#109 · #111" },
  { name: "숏폼 평가·다운로드 기록", areas: ["화면", "백엔드"], status: "live", routes: [P], evidence: "#112 · #113" },
  { name: "AI 개선 학습 동의(기본 꺼짐)", areas: ["화면", "백엔드"], status: "live", routes: ["/video", P], evidence: "#124" },
  { name: "함께 올릴 글(제목·캡션·해시태그)", areas: ["화면", "백엔드", "작업자"], status: "live", routes: [P], evidence: "#133 · #134 · #135" },
  { name: "지시 문장으로 숏폼 1단계", areas: ["화면", "백엔드", "작업자"], status: "live", routes: ["/video", P], evidence: "#152 · #155 · #157" },
  { name: "지시 문장으로 숏폼 2·3단계", areas: ["화면", "백엔드", "작업자"], status: "plan", routes: ["/video"], evidence: "docs/design/prompt-shorts.md" },
  { name: "사진 홍보 영상", areas: ["화면", "백엔드", "작업자"], status: "live", routes: ["/photo"], evidence: "#50 · handlers/promo_render.py" },
  { name: "여행일지(사진)", areas: ["화면", "백엔드", "작업자"], status: "live", routes: ["/travel"], evidence: "#138 · #139 · #140" },
  { name: "영상 여행일지·브이로그", areas: ["화면", "백엔드", "작업자"], status: "live", routes: ["/vlog", "/travel"], evidence: "#149 · #151 · #153" },
  { name: "카테고리 메뉴와 첫 화면", areas: ["화면"], status: "live", routes: ["/", "/c/[slug]"], evidence: "#132 · #154 · #215 · #219", note: "#219 결과물 카드 교체" },
  { name: "구글·카카오 로그인과 닉네임", areas: ["화면", "백엔드"], status: "live", routes: ["/login"], evidence: "#189 · #214 · backend/apps/identity", note: "#189 PKCE·Origin 검사, #214 만 14세 확인" },
  { name: "회원 탈퇴와 기한 지난 프로젝트 파기", areas: ["화면", "백엔드"], status: "live", routes: ["헤더 메뉴"], evidence: "#211 · WithdrawDialog.tsx" },
  { name: "개인정보처리방침·이용약관", areas: ["화면"], status: "live", routes: ["/privacy", "/terms"], evidence: "#63 · #184 · #214", note: "#214 개정 처리방침 12-28 시행" },
  { name: "화면 CSP 보안 머리말", areas: ["화면"], status: "dev", routes: ["전체"], evidence: "#216 · frontend/next.config.ts", note: "Report-Only로 운영 중, 12-28 강제 예정" },
  // 작업자 처리
  { name: "얼굴 흐림(GPU 검출)", areas: ["작업자"], status: "live", routes: ["/video"], evidence: "#6 · #8 · worker/faces" },
  { name: "훅 제목·한 줄 자막 편집 규칙(릴스 기준)", areas: ["작업자"], status: "live", routes: ["/video"], evidence: "#219 · worker/llm/tasks.py · worker/plan/subtitles.py" },
  { name: "모르는 얼굴 큰 구간 버리기", areas: ["작업자"], status: "live", routes: ["-"], evidence: "#219 · CUTPICK_BLOCK_STRANGER_FACE", note: "첫 화면 카드 재생성 전용, 고객 작업은 권고만" },
  { name: "번호판 자동 흐림(기본 켬)", areas: ["작업자"], status: "live", routes: ["/video"], evidence: "#126" },
  { name: "주인공을 따라가는 9:16 리프레이밍", areas: ["작업자"], status: "live", routes: ["/video"], evidence: "worker/faces/reframe.py" },
  { name: "받아쓰기(faster-whisper GPU)", areas: ["작업자"], status: "live", routes: ["/video"], evidence: "handlers/analyze.py" },
  { name: "무음 영상 장면 고르기", areas: ["작업자"], status: "live", routes: ["/video"], evidence: "worker/plan/silent.py" },
  { name: "스티커·색감 프리셋", areas: ["작업자"], status: "live", routes: ["/video"], evidence: "worker/render/luts.py" },
  { name: "가변 프레임레이트 원본 정규화", areas: ["작업자"], status: "live", routes: ["/video"], evidence: "#115" },
  { name: "같은 원본 분석 결과 재사용", areas: ["작업자"], status: "live", routes: ["/video"], evidence: "#114" },
  { name: "AI 음성 Qwen3-TTS", areas: ["작업자"], status: "live", routes: ["/photo"], evidence: "#168 · #170" },
  { name: "배경음악 8곡 돌려 쓰기", areas: ["작업자"], status: "live", routes: ["/photo", "/travel", "/vlog"], evidence: "#165" },
  { name: "작업 단계별 로컬 LLM·API 혼합", areas: ["작업자"], status: "live", routes: ["-"], evidence: "#31" },
  { name: "평가 하네스와 라벨 검수", areas: ["작업자"], status: "live", routes: ["-"], evidence: "#110 · #120", note: "harness/, worker venv" },
  { name: "피드백을 구간 고르기 예시로", areas: ["작업자"], status: "plan", routes: ["-"], evidence: "develop-2026-12.md D7" },
  // 운영·관리자
  { name: "관리자: 고객·인사이트·LLM 비용", areas: ["화면", "백엔드"], status: "live", routes: ["/admin"], evidence: "#58 · #60 · #62" },
  { name: "관리자: 방문·접근 감지", areas: ["화면", "백엔드"], status: "live", routes: ["/admin/visits", "/admin/security"], evidence: "#73 · #75 · #77" },
  { name: "관리자: 감지 슬랙 알림(15분 타이머)", areas: ["백엔드"], status: "unknown", routes: ["-"], evidence: "#77 · backend/deploy/cutpick-admin-alerts.timer", note: "운영 PC에 타이머가 설치돼 있지 않음" },
  { name: "관리자: 리소스·에이전트 맵·기획 현황", areas: ["화면", "백엔드"], status: "live", routes: ["/admin/resources", "/admin/agents", "/admin/plan"], evidence: "#217 · #218" },
  { name: "인스타 댓글·DM 자동 응답", areas: ["백엔드"], status: "live", routes: ["-"], evidence: "#150 · #173" },
  { name: "DB 백업 암호화·R2 30일 정리·주간 복원 검사", areas: ["백엔드"], status: "live", routes: ["-"], evidence: "#212", note: "12-26 운영 적용, 백업 04:30·복원 검사 일요일 05:30" },
  { name: "백엔드 컨테이너 비root 실행", areas: ["백엔드"], status: "live", routes: ["-"], evidence: "#190" },
  { name: "자동 머지·자동 배포", areas: ["백엔드"], status: "live", routes: ["-"], evidence: "#45 · #213", note: "Watchtower 없이 deploy.sh가 백엔드 이미지 갱신(12-26 운영 정리)" },
  // devlog
  { name: "개발 일지 릴스 자동 게시(19:00)", areas: ["devlog"], status: "off", routes: ["-"], evidence: "devlog/post.py", note: "게시 타이머를 일부러 꺼 둠(cutpick-devlog-post.timer)" },
  { name: "전후 비교 릴스(12:00)", areas: ["devlog"], status: "off", routes: ["-"], evidence: "#131 · #164 · #174", note: "게시 타이머를 일부러 꺼 둠(cutpick-devlog-beforeafter.timer)" },
  { name: "매일 설명 릴스 만들기(게시는 사람)", areas: ["devlog"], status: "live", routes: ["-"], evidence: "#162" },
  { name: "카드뉴스 4:5와 캐러셀 게시", areas: ["devlog"], status: "live", routes: ["-"], evidence: "#158 · #167" },
  { name: "마스코트 싹둑이", areas: ["devlog"], status: "live", routes: ["-"], evidence: "#160 · #161" },
  { name: "인스타 인사이트 매일·주간 보고", areas: ["devlog"], status: "live", routes: ["-"], evidence: "#30 · #49" },
  { name: "중복 릴스 찾기·내리기", areas: ["devlog"], status: "live", routes: ["-"], evidence: "#20" },
  // studio
  { name: "트렌드 수집", areas: ["studio"], status: "unknown", routes: ["-"], evidence: "#34", note: "로드맵 1A 수량 기준 기록 확인 필요" },
  { name: "바이럴 요소 분류·태깅", areas: ["studio"], status: "live", routes: ["-"], evidence: "#35 · #44" },
  { name: "기획 스키마·생성", areas: ["studio"], status: "live", routes: ["-"], evidence: "#35 · #87" },
  { name: "권리·표시 규칙", areas: ["studio"], status: "live", routes: ["-"], evidence: "#34 · #56" },
  { name: "샷 분해·교체 행렬", areas: ["studio"], status: "live", routes: ["-"], evidence: "#51" },
  { name: "변형 밤 배치(01:00)", areas: ["studio"], status: "live", routes: ["-"], evidence: "#53 · #90" },
  { name: "변형 품질 지표", areas: ["studio"], status: "live", routes: ["-"], evidence: "#52" },
  { name: "변형 게시 대기열·게시 전 검사", areas: ["studio", "devlog"], status: "unknown", routes: ["-"], evidence: "#80 · #81 · #82", note: "실제 게시 수 확인 필요" },
  { name: "캐릭터·시리즈", areas: ["studio"], status: "plan", routes: ["-"], evidence: "commerce-ax-roadmap.md 2D" },
  { name: "포트폴리오 지표 대시보드", areas: ["studio"], status: "plan", routes: ["-"], evidence: "commerce-ax-roadmap.md 3C" },
];
