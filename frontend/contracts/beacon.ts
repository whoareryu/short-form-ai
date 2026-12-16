/**
 * 화면 방문 비콘(POST /api/v1/beacon). 로그인 없이 받고 응답은 204(본문 없음).
 * 백엔드 기준: docs/design/admin-dashboard.md 4.1~4.2. 손으로 맞춘다.
 */
export type BeaconBody = {
  /** 쿼리를 뺀 경로. `/`로 시작하는 256자 이하. */
  path: string;
  /** 들어온 사이트의 호스트(도메인만). 같은 사이트거나 없으면 null. */
  referrer_host: string | null;
};
