/**
 * editing BC 공개 API(/api/v1/projects) 요청·응답 타입.
 * 백엔드 기준: backend/apps/editing/adapter/inbound/api/schemas/project_schemas.py. 손으로 맞춘다.
 */

export type ProjectStatus =
  | "awaiting_upload"
  | "uploaded"
  | "preprocessing"
  | "awaiting_protagonist"
  | "analyzing"
  | "awaiting_transcript_review"
  | "planning"
  | "rendering"
  | "done"
  | "failed";

/**
 * travel: 여행일지(사진 3~20장). 진행·결과는 사진 홍보(photo)와 같은 단계(compose → promo_render)를 거친다.
 * travel_video: 여행일지에 영상 클립이 하나 이상 섞였다. vlog: 브이로그. 둘은 diary_compose → diary_render를 거친다.
 */
export type ProjectKind = "video" | "photo" | "travel" | "travel_video" | "vlog";
export type MediaKind = "speech" | "silent";
export type SubtitleStyle = "full_subtitle" | "highlight";
/**
 * source_too_long은 다시 시도할 수 없다(retries_left 0). 영상을 60분 이하로 다시 올려야 한다.
 * clips_too_long도 다시 시도할 수 없다. 클립 하나 3분, 합계 10분 이하로 다시 올려야 한다.
 */
export type FailureCode = "job_failed" | "lease_expired" | "worker_unavailable" | "source_too_long" | "clips_too_long";
export type JobKind = "preprocess" | "analyze" | "plan" | "render" | "compose" | "promo_render" | "diary_compose" | "diary_render";

// tracks: 지금 트랙(나눠 간 트랙 제외). 또렷한 얼굴이 없는 트랙은 thumbnail_url이 null. 트랙 목록이 없는 예전 결과는 빈 목록이고 나눌 수 없다
export type PersonTrack = { track_id: string; thumbnail_url: string | null };
// split_from: 사용자가 나눠 만든 인물이면 떼어 낸 인물 id
export type PersonMember = { person_id: string; thumbnail_url: string; tracks: PersonTrack[]; split_from: string | null };
// members: 합친 묶음의 원래 인물(대표 포함, 목록 순서). 합치지 않은 인물은 자기 자신만
export type Person = { person_id: string; thumbnail_url: string; members: PersonMember[] };

export type Project = {
  id: string;
  kind: ProjectKind;
  prompt: string | null; // 사진 프로젝트의 프롬프트, 여행일지·브이로그의 메모, 영상 프로젝트의 숏폼 지시 문장(없으면 null)
  /** 숏폼 구성(plan)이 지시 문장을 얼마나 따랐는지. 지시가 없거나 옛 작업자·형식 오류면 null */
  prompt_note: PromptNote | null;
  show_place: boolean; // 여행일지·브이로그에서 도시 이름을 쓸지. 다른 종류는 false
  filename: string;
  content_type: string;
  size_bytes: number;
  status: ProjectStatus;
  media_kind: MediaKind | null;
  persons: Person[];
  protagonist_person_ids: string[];
  blur_enabled: boolean;
  reframe_enabled: boolean; // 가로 영상을 주인공 얼굴을 따라 9:16으로 꽉 차게 자르기(기본 켬)
  failure_code: FailureCode | null;
  failed_stage: JobKind | null;
  failure_reason: string | null;
  retries_left: number; // 사용자가 더 할 수 있는 다시 시도 횟수. 0이면 영상을 다시 올려야 한다
  /** 훅 제목·자막 스타일 고침(재렌더)이 실패한 시각. status는 done이고 결과는 고치기 전 그대로다. 다시 고치면 null */
  rerender_failed_at: string | null;
  source_url: string | null; // 원본 presigned GET. 업로드 전과 사진 프로젝트는 null
  training_consent: boolean; // 내 영상과 평가를 CutPick AI 개선에 쓰는 데 동의(기본 끔)
  training_consent_at: string | null; // 마지막으로 동의한 시각. 동의한 적이 없으면 null(철회해도 남는다)
  training_consent_withdrawn_at: string | null; // 철회한 시각. 다시 동의하면 null
  created_at: string;
  updated_at: string;
};

/**
 * GET /projects?limit=1~50(기본 20)&offset=0~100000 목록 항목. 최근 만든 순. 자세한 값(종류·결과)은 GET /projects/{id}로 받는다.
 * filename은 영상 프로젝트면 원본 이름, 사진·여행일지·브이로그면 첫 입력의 이름이다.
 */
/** kind: 프로젝트 종류(상세와 같은 값). shorts_count: 내려받을 수 있는 결과 영상 수(렌더 전이면 0). */
export type ProjectSummary = {
  id: string;
  filename: string;
  kind: ProjectKind;
  shorts_count: number;
  status: ProjectStatus;
  failure_code: FailureCode | null;
  created_at: string;
  updated_at: string;
};
/** next_offset: 다음 쪽을 받을 offset. 없으면 null. */
export type ProjectList = { projects: ProjectSummary[]; next_offset: number | null };

/** followed: 지시대로 골랐다. partial: 일부만 따랐다(규칙과 부딪힘, 맞는 장면 부족). unmet: 맞는 장면이 없어 평소대로 골랐다. note는 1~200자 */
export type PromptNoteStatus = "followed" | "partial" | "unmet";
export type PromptNote = { status: PromptNoteStatus; note: string };

export type CreateProjectRequest = { filename: string; content_type: string; size_bytes: number };
/**
 * 영상 프로젝트 만들기. training_consent는 선택이고 기본 false다.
 * prompt는 숏폼 지시 문장(선택, 500자 이하). 앞뒤 공백을 떼고 비면 null로 저장한다. 지시가 없으면 키를 보내지 않는다.
 */
export type CreateVideoProjectRequest = CreateProjectRequest & { training_consent?: boolean; prompt?: string };
export type SetTrainingConsentRequest = { consent: boolean };
export type CreatedProject = { project: Project; upload_url: string; upload_headers: Record<string, string> };

/**
 * 큰 원본 영상 나눠 올리기(R2 멀티파트). 파트 n은 파일의 (n-1)*part_size바이트부터 size바이트다.
 * upload_url에 헤더 없이 PUT하고 응답의 ETag 헤더를 모아 complete로 보낸다. URL 만료는 upload_url과 같다(30분).
 */
export type PartUpload = { part_number: number; size: number; upload_url: string };
export type MultipartUpload = { upload_id: string; part_size: number; parts: PartUpload[] };
/** 고른 파트의 URL을 다시 받는다(만료됐거나 다시 올릴 때). 없는 번호면 422 InvalidUpload. */
export type SignPartsRequest = { upload_id: string; part_numbers: number[] };
export type PartUrls = { parts: PartUpload[] };
/** 파트 1~N을 순서대로 모두 보낸다. 빠지거나 순서가 다르면 422 InvalidUpload. 성공하면 upload-complete와 같은 Project. */
export type CompleteMultipartRequest = { upload_id: string; parts: { part_number: number; etag: string }[] };
export type AbortMultipartRequest = { upload_id: string };

/** 사진 1~5장(jpeg·png·webp, 장당 15MB)과 프롬프트 1~500자. 어기면 422. */
export type CreatePhotoProjectRequest = { prompt: string; photos: CreateProjectRequest[] };
/** uploads는 요청한 사진 순서대로. name은 저장 이름(inputs/1.jpg). 모두 올린 뒤 upload-complete를 부른다. */
export type CreatedPhotoProject = {
  project: Project;
  uploads: { name: string; upload_url: string; upload_headers: Record<string, string> }[];
};
/**
 * 여행일지(POST /travel): 사진 3~20장(jpeg·png·webp, 장당 15MB)과 메모(prompt). 응답은 CreatedPhotoProject와 같다.
 * show_place: 사진 위치를 도시 이름으로 보여 주기(좌표는 저장하지 않는다). blur: 주인공 말고 얼굴·번호판 흐리기(blur_enabled로 남는다).
 */
export type CreateTravelProjectRequest = CreatePhotoProjectRequest & { show_place: boolean; blur: boolean };
/**
 * 여행일지 영상(style travel)·브이로그(style vlog), POST /diary. items는 사진(jpeg·png·webp, 15MB)과 클립(mp4·mov, 2GiB)
 * 3~20개이고 클립이 1개 이상, 합계 4GiB 이하. 메모는 travel 1~500자, vlog 0~500자. 응답은 CreatedPhotoProject와 같다(uploads는 items 순서).
 * show_place를 생략하면 travel은 켜고 vlog는 끈다. 클립 길이(1개 3분, 합계 10분)는 작업자가 보고 넘으면 clips_too_long으로 실패한다.
 */
export type CreateDiaryProjectRequest = {
  style: "travel" | "vlog";
  prompt: string;
  items: CreateProjectRequest[];
  show_place?: boolean | null;
  blur?: boolean;
};
/** 업로드 전인 사진·여행일지·브이로그 프로젝트의 입력 일부(이름 inputs/{n}.{ext}, 1~20개, 중복 없이)에 새 업로드 URL을 받는다. */
export type InputUploadUrlsRequest = { names: string[] };
/** uploads는 요청한 이름 순서대로. */
export type InputUploadUrls = { uploads: CreatedPhotoProject["uploads"] };

/** person_ids 여러 개 = 같은 인물로 합친다. 빈 목록 = 주인공 없음. */
export type SelectProtagonistRequest = { person_ids: string[]; blur_enabled: boolean; reframe_enabled: boolean };
/** 인물 선택 단계에서 같은 사람인데 갈린 인물 2~20명을 한 인물로 합친다. 대표는 목록 앞쪽 인물. 펼친 수가 20을 넘으면 422 TooManyMergedPersons. */
export type MergePersonsRequest = { person_ids: string[] };
/** 인물 선택 단계에서 한 인물(구성원)의 트랙 일부를 떼어 새 인물로 만든다. 떼는 쪽·남는 쪽 모두 썸네일 트랙이 있어야 한다(422 InvalidValue). 트랙 목록이 없는 예전 결과는 409 TracksUnavailable. */
export type SplitPersonRequest = { track_ids: string[] };

export type TranscriptSegment = { segment_id: string; start: number; end: number; text: string };
/** 준비 전 상태에서도 200 + 빈 목록이다. status(awaiting_transcript_review 이후)를 먼저 보고 읽는다. */
export type Transcript = { segments: TranscriptSegment[] };
/** 텍스트만 바꾼다. 빈 문자열 = 그 문장의 자막을 지운다. */
export type ConfirmTranscriptRequest = {
  edits: { segment_id: string; text: string }[];
  /** 마지막 안내 화면(선택). 빈 값은 보내지 않거나 null이다. 채널 30자, 링크 200자 http/https만. */
  end_card?: { channel_name: string | null; video_url: string | null } | null;
};

export type Cut = { start: number; end: number };

export type Short = {
  short_id: string;
  index: number;
  title: string;
  style: SubtitleStyle;
  start: number; // 원본 기준 초
  end: number;
  /** 숏폼 맨 위에 떠 있는 훅 제목(EDL 값). 없으면 null */
  hook_title: string | null;
  download_url: string | null;
  /** 원본 기준 컷(시간순, 겹치지 않음). 몽타주는 여럿이다. 길이는 컷 길이의 합. 없으면 start~end 하나로 본다 */
  cuts?: Cut[];
  /** 내 평가. 없으면 null */
  feedback: ShortFeedback | null;
  /** 함께 내는 글. 작업자가 만들지 않았으면 null */
  post: Post | null;
};
export type PostSection = { heading: string; text: string };
/**
 * 숏폼 글. 제목 1~40자, 캡션 1~300자, 해시태그 10개 이하·각 1~30자이고 # 없이 담는다(보여 줄 때 붙인다, 공백·#·제어 문자 금지, 합성 이모지는 된다).
 * body(1~3000자)·sections(1~10개, 소제목 1~40자, 글 1~1000자)는 긴 글에만 있고 없으면 null.
 * 고치기는 PUT /api/v1/projects/{id}/shorts/{short_id}/post에 같은 형식을 보낸다(통째로 바꾸고 다시 렌더하지 않는다).
 * 결과 영상이 없으면 409, 없는 short_id나 규칙 위반은 422. 응답은 저장한 Post.
 */
export type Post = {
  title: string;
  caption: string;
  hashtags: string[];
  body?: string | null;
  sections?: PostSection[] | null;
};
/** 앞뒤 공백을 뗀 1~40자. 같은 값이면 아무것도 하지 않고 done 그대로, 다르면 그 숏폼만 다시 만들어 rendering이 된다. */
export type EditHookTitleRequest = { hook_title: string };
/** 영상 프로젝트만(사진은 409). 같은 값이면 done 그대로, 다르면 그 숏폼만 다시 만들어 rendering이 된다. highlight는 자막에 낱말 시각이 있을 때만 낱말을 칠하고, 없으면 풀자막과 같게 보인다. */
export type EditSubtitleStyleRequest = { style: SubtitleStyle };
export type FeedbackRating = "good" | "bad";
export type FeedbackReason = "bad_cut" | "bad_subtitle" | "bad_blur" | "bad_framing" | "boring" | "other";
/**
 * 숏폼 평가(PUT, 다시 보내면 덮어쓴다). 이유는 아쉬워요(bad)일 때만(좋아요에 이유가 있으면 422), 중복 없이.
 * 메모는 300자 이하, 앞뒤 공백을 떼고 비면 null. 결과 영상이 없으면 409, 없는 short_id면 422. 사진 프로젝트도 받는다.
 */
export type SubmitShortFeedbackRequest = { rating: FeedbackRating; reasons?: FeedbackReason[]; note?: string | null };
export type ShortFeedback = { rating: FeedbackRating; reasons: FeedbackReason[]; note: string | null; updated_at: string };
/** 준비 전 상태에서도 200 + 빈 목록이다. status가 done일 때만 읽는다. */
export type Shorts = { shorts: Short[] };

/**
 * 모든 오류 응답 본문. 검증 오류(422 ValidationError)는 detail이 배열이다. 재시도 초과(429 RetryLimitExceeded)는 detail이 사용자에게 보여 줄 문구다.
 * 프로젝트 만들기(POST ""·"/photo"·"/travel"·"/diary")의 429는 error가 TooManyActiveProjects(작업자가 처리 중인 프로젝트 3개. 업로드·사용자 선택 대기는 세지 않음) 또는 DailyProjectLimitReached(24시간 10개)이고 화면이 문구를 만든다.
 */
export type ErrorBody = { error: string; detail: unknown };
