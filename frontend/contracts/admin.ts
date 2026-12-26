/**
 * admin BC API(/api/v1/admin) 응답 타입. 모든 경로가 관리자만 통과한다.
 * 백엔드 기준: docs/design/admin-dashboard.md. 손으로 맞춘다.
 */

/** 관리자가 아닌 계정의 403 오류 이름. 로그인 안내(access_restricted)와 다르다. */
export const ADMIN_ONLY = "admin_only";

/** GET /admin/me. 관리자면 200, 아니면 403 admin_only, 로그인하지 않았으면 401. */
export type AdminMe = { id: string; nickname: string | null };

/** 사용자 한 명의 집계(설계 2.2). 숏폼은 완료 프로젝트만, 세션은 만료 전만 센다. */
export type CustomerStats = {
  projects: number;
  video_projects: number;
  photo_projects: number;
  done: number;
  failed: number;
  shorts: number;
  uploaded_bytes: number;
  live_sessions: number;
};

/** 가입자. 이메일은 서버가 가린 값만 온다. 이름은 오지 않는다. */
export type Customer = {
  id: string;
  nickname: string | null;
  email_masked: string | null;
  provider: string;
  created_at: string;
  last_login_at: string;
  /** 프로젝트 최근 갱신, 없으면 최근 로그인 */
  last_active_at: string;
  stats: CustomerStats;
};

/** GET /admin/users?cursor=. 최근 활동 내림차순 50명씩. */
export type CustomerPage = { items: Customer[]; next_cursor: string | null };

/** 상세의 프로젝트. 파일 이름·자막·요청문은 오지 않는다. */
export type CustomerProject = {
  id: string;
  kind: string;
  status: string;
  failed_stage: string | null;
  created_at: string;
};

/** GET /admin/users/{id} */
export type CustomerDetail = { customer: Customer; projects: CustomerProject[] };

/** POST /admin/users/{id}/email 본문(사유 선택, 1~100자)과 응답. 부를 때마다 감사 로그에 남는다. */
export type RevealEmailRequest = { reason?: string };
export type RevealedEmail = { email: string | null };

export type InsightRange = "today" | "7d" | "30d";

export type DailyCount = { day: string; signups: number; video_projects: number; photo_projects: number };

/** 작업 종류별 통계. 시간은 초, 표본이 없으면 null. */
export type JobStageStats = {
  kind: string;
  jobs: number;
  succeeded: number;
  failed: number;
  pending: number;
  retried: number;
  wait_p50: number | null;
  wait_p90: number | null;
  run_p50: number | null;
  run_p90: number | null;
};

/** GET /admin/insights?range=. 날짜는 한국 날짜, 활성 사용자는 기간과 상관없이 최근 7일. */
export type Insights = {
  range: InsightRange;
  since: string;
  signups: number;
  active_users_7d: number;
  completion_rate: number | null;
  totals: {
    projects: number;
    video_projects: number;
    photo_projects: number;
    done: number;
    failed: number;
    uploaded_bytes: number;
  };
  daily: DailyCount[];
  failures: { failed_stage: string | null; failure_code: string | null; count: number }[];
  retries: { retry_count: number; projects: number }[];
  jobs: JobStageStats[];
};

export type WeeklyReport = {
  week: string;
  start: string;
  end: string;
  posts: number;
  linked: number;
  baseline_views: number | null;
  suggest: Record<string, string | null>;
};

/** GET /admin/insights/weekly-reports. connected=false면 서버에 보고 폴더가 붙어 있지 않다. */
export type WeeklyReports = { connected: boolean; reports: WeeklyReport[] };

export type LlmCostRow = {
  day: string; // 한국 날짜
  kind: string; // 작업 종류
  cost_usd: number;
  jobs: number;
  unreported_jobs: number; // 비용을 알리지 않은 옛 작업자의 성공 작업 수
};

/** GET /admin/llm-costs. 작업자가 complete로 알린 claude 비용(봉투 total_cost_usd) 합. 청구서와 다를 수 있다. */
export type LlmCosts = { range: InsightRange; since: string; total_usd: number; rows: LlmCostRow[] };

/** GET /admin/visits?range=. 날짜는 한국 날짜. visits는 화면 방문(비콘), api_requests는 API 요청 수. */
export type Visits = {
  range: InsightRange;
  since: string;
  days: { day: string; visits: number; api_requests: number }[];
  /** 최대 20개 */
  top_paths: { path: string; count: number }[];
  /** 최대 10개 */
  top_referrers: { host: string; count: number }[];
  /** 모르면 country가 "??" */
  countries: { country: string; count: number }[];
};

export type SecurityLevel = "high" | "warning" | "info";

/** 감지 규칙(설계 5장). 문턱값은 서버 코드 한곳에 있고 condition 글로 그대로 온다. */
export type SecurityRule = { id: string; name: string; level: SecurityLevel; condition: string };

/** 같은 규칙·같은 ip_hash의 겹치는 창을 하나로 묶은 감지. ip_hash가 null이면 서버에 IP 키가 없어 상세를 볼 수 없다. */
export type SecurityFinding = {
  rule: string;
  level: SecurityLevel;
  ip_hash: string | null;
  ip_prefix: string | null;
  country: string | null;
  first_at: string;
  last_at: string;
  count: number;
  sample_paths: string[];
  ua: string | null;
};

/** GET /admin/security?hours= (1~168) */
export type Security = {
  hours: number;
  since: string;
  counts: Record<SecurityLevel, number>;
  rules: SecurityRule[];
  findings: SecurityFinding[];
  /** 읽는 줄 수 상한(최근 20만 줄)을 넘어 오래된 쪽을 버리고 판정했으면 true */
  truncated: boolean;
};

export type AccessLogRow = {
  at: string;
  method: string;
  path: string;
  status: number;
  event: string | null;
  ua: string | null;
  country: string | null;
  source: "api" | "beacon";
};

/** GET /admin/security/ip/{ip_hash}. 그 해시의 최근 요청 100건. */
export type IpRequests = { ip_hash: string; rows: AccessLogRow[] };

/** GET /api/v1/admin/resources 항목 하나. data가 null이면 error에 이유("측정 중: ..."이면 잠시 뒤 다시 열면 나온다). */
export type ResourceSection<T> = { data: T | null; error: string | null };

export type ByteUsage = { used_bytes: number; total_bytes: number; percent: number };

export type ServerResource = {
  scope: "container" | "host";
  scope_note: string;
  cpu_percent: number;
  cpu_cores: number;
  load_avg_1m: number | null;
  memory: ByteUsage;
  /** label: root(docker 데이터·DB 볼륨이 놓인 디스크), backups(마이그레이션 직전 DB 백업) */
  disks: { label: string; path: string; usage: ByteUsage }[];
  boot_time: string;
  uptime_seconds: number;
};

export type WorkerResource = {
  /** busy: 리스가 남은 작업 처리 중, recent: alive_window_seconds 안에 흔적, unknown: 흔적 없음 */
  state: "busy" | "recent" | "unknown";
  last_seen_at: string | null;
  activity: {
    last_claimed_at: string | null;
    last_heartbeat_at: string | null;
    last_finished_at: string | null;
    running_jobs: number;
    live_leases: number;
    worker_ids: string[];
  };
  alive_window_seconds: number;
  /** 작업자 계약에 GPU 지표가 없어 늘 null. 이유는 gpu_reason */
  gpu: null;
  gpu_reason: string;
};

export type QueueResource = {
  /** queued·running·succeeded·failed 수 */
  counts: Record<string, number>;
  oldest_queued_at: string | null;
  oldest_wait_seconds: number | null;
};

export type StorageResource = {
  objects: number;
  bytes: number;
  top_prefixes: { prefix: string; objects: number; bytes: number }[];
  /** 목록 상한에 걸려 일부만 셌다 */
  truncated: boolean;
  /** 실제로 센 시각(5분 캐시) */
  measured_at: string;
  free_limit_bytes: number;
  free_limit_percent: number;
};

export type LlmResource = {
  month_since: string;
  month_usd: number;
  today_usd: number;
  month_jobs: number;
  month_unreported_jobs: number;
  /** 설정 LLM_MONTHLY_BUDGET_USD. 없으면 null */
  monthly_limit_usd: number | null;
  month_percent: number | null;
};

/** 그래프 API 사용량 머리말 값(%) */
export type GraphUsageMetrics = {
  type: string | null;
  call_count: number | null;
  total_cputime: number | null;
  total_time: number | null;
  estimated_time_to_regain_access: number | null;
};

export type InstagramResource = {
  usage: { app: GraphUsageMetrics | null; business: GraphUsageMetrics[]; measured_at: string } | null;
  usage_error: string | null;
  token_issued: string | null;
  token_age_days: number | null;
  token_days_left: number | null;
  token_life_days: number;
  token_note: string | null;
};

export type IpCount = { ip_hash: string | null; ip_prefix: string | null; requests: number };

export type IpTrafficResource = {
  top_1h: IpCount[];
  top_24h: IpCount[];
  request_limit: { rule: string; requests: number; window_seconds: number };
  rules: SecurityRule[];
  cloudflare_rate_limit: string;
};

export type FixedLimit = { service: string; item: string; limit: number; unit: string; source: string };

export type Resources = {
  generated_at: string;
  server: ResourceSection<ServerResource>;
  worker: ResourceSection<WorkerResource>;
  queue: ResourceSection<QueueResource>;
  storage: ResourceSection<StorageResource>;
  llm: ResourceSection<LlmResource>;
  instagram: ResourceSection<InstagramResource>;
  ip_traffic: ResourceSection<IpTrafficResource>;
  fixed_limits: FixedLimit[];
};
