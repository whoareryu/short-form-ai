const pad = (n: number, w = 2) => String(Math.floor(n)).padStart(w, "0");

/** 초 → "8:42"(분은 자리 맞춤 없음). 결과 카드 길이·등장 시간 등. */
export function clock(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  return `${Math.floor(s / 60)}:${pad(s % 60)}`;
}

/** 초 → "08:42". 경과 시간, 원본 길이 칩. */
export function clock2(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  return `${pad(s / 60)}:${pad(s % 60)}`;
}

/** 초 → "02:14.0" (0.1초). 자막 검토 타임코드. */
export function timecode(sec: number): string {
  const t = Math.max(0, Math.round(sec * 10) / 10);
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return `${pad(m)}:${s.toFixed(1).padStart(4, "0")}`;
}

/** 초 → "11분 24초". */
export function minutesKo(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  const m = Math.floor(s / 60);
  return m > 0 ? `${m}분 ${s % 60}초` : `${s % 60}초`;
}

/** 바이트 → "412MB" / "1.2GB". */
export function bytes(n: number): string {
  if (n >= 1024 ** 3) return `${(n / 1024 ** 3).toFixed(1)}GB`;
  return `${Math.max(1, Math.round(n / 1024 ** 2))}MB`;
}

/** 프로젝트 UUID → 헤더 칩용 짧은 번호 "A7F3K2". */
export function shortId(id: string): string {
  return id.replace(/-/g, "").slice(0, 6).toUpperCase();
}
