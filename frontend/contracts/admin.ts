/**
 * admin BC API(/api/v1/admin) 응답 타입. 모든 경로가 관리자만 통과한다.
 * 백엔드 기준: docs/design/admin-dashboard.md. 손으로 맞춘다.
 */

/** 관리자가 아닌 계정의 403 오류 이름. 로그인 안내(access_restricted)와 다르다. */
export const ADMIN_ONLY = "admin_only";

/** GET /admin/me. 관리자면 200, 아니면 403 admin_only, 로그인하지 않았으면 401. */
export type AdminMe = { id: string; nickname: string | null };
