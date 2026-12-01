# frontend

허브: [루트 CLAUDE.md](../CLAUDE.md)

## 폴더
- `app/`: 화면과 라우팅 진입점
- `components/`: 재사용 UI 조각
- `contracts/`: 백엔드와 주고받는 HTTP 요청·응답 타입
- `lib/`: HTTP 호출과 공용 함수
- `public/`: 정적 파일
- `tests/`: 프런트엔드 테스트(실행 도구 미정, `scripts/check.sh`는 타입만 검사)

## 규칙
- 백엔드와는 HTTP와 `contracts/` 타입으로만 만난다. `backend/` 코드를 import하지 않는다.
- `contracts/`는 손으로 맞춘다. 백엔드 형식과 어긋나도 자동으로 잡히지 않는다.
- 스택은 Next.js(App Router), TypeScript, Tailwind CSS다. 백엔드 호출은 `lib/api.ts`를 거친다.
