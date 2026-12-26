/**
 * identity BC 공개 API(/api/v1/auth) 응답 타입.
 * 백엔드 기준: docs/design/identity-auth.md. 손으로 맞춘다.
 */

export type Provider = "google" | "kakao";

/**
 * GET /auth/me. 로그인하지 않았으면 401 Unauthenticated. name은 제공자가 준 이름, nickname은 서비스에서 쓰는 이름(정하기 전 null).
 * is_admin은 관리자 이메일 목록에 있으면 true(메뉴 표시용, 실제 보호는 서버가 관리자 API마다 한다).
 */
export type Me = { id: string; provider: Provider; name: string | null; nickname: string | null; email: string | null; is_admin: boolean };

/** PUT /auth/me/nickname 요청. 2~12자, 한글·영문·숫자·_. 409 NicknameTaken, 422 InvalidNickname. */
export type SetNicknameRequest = { nickname: string };

/**
 * DELETE /auth/me 요청(탈퇴). 확인 문구가 정확히 "탈퇴"여야 계정·프로젝트·영상을 바로 지운다(되돌릴 수 없음).
 * 성공 204(세션 쿠키 삭제), 확인 문구가 다르면 422, 처리 중 영상 작업이 있으면 409 AccountBusy.
 */
export type DeleteMeRequest = { confirm: "탈퇴" };
