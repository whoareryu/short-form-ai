/**
 * identity BC 공개 API(/api/v1/auth) 응답 타입.
 * 백엔드 기준: docs/design/identity-auth.md. 손으로 맞춘다.
 */

export type Provider = "google" | "kakao";

/** GET /auth/me. 로그인하지 않았으면 401 Unauthenticated. name은 제공자가 준 이름, nickname은 서비스에서 쓰는 이름(정하기 전 null). */
export type Me = { id: string; provider: Provider; name: string | null; nickname: string | null; email: string | null };

/** PUT /auth/me/nickname 요청. 2~12자, 한글·영문·숫자·_. 409 NicknameTaken, 422 InvalidNickname. */
export type SetNicknameRequest = { nickname: string };
