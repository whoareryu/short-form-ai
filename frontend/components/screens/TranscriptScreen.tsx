"use client";

import { memo, useCallback, useEffect, useRef, useState } from "react";
import type { ScreenProps } from "@/components/screens/types";
import { TranscriptPlayer } from "@/components/transcript/TranscriptPlayer";
import { WorkScene } from "@/components/WorkScene";
import type { TranscriptSegment } from "@/contracts/editing";
import { ApiError } from "@/lib/api";
import { confirmTranscript, getProject, getTranscript } from "@/lib/editing";
import { timecode } from "@/lib/format";

const no = (i: number) => String(i + 1).padStart(2, "0");

/** 4. 자막 검토(4a, 4b): 문장을 누르면 그 장면으로 이동, 텍스트만 고친다. 수정 여부 = 지금 텍스트 ≠ 불러온 원본. */
export function TranscriptScreen({ project, onChange }: ScreenProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [segments, setSegments] = useState<TranscriptSegment[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [texts, setTexts] = useState<Record<string, string>>({});
  const [filter, setFilter] = useState<"all" | "mod">("all");
  const [currentTime, setCurrentTime] = useState(0);
  const [mediaDuration, setMediaDuration] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(false);
  const [invalidInput, setInvalidInput] = useState(false);
  const [endCardOpen, setEndCardOpen] = useState(false);
  const [channelName, setChannelName] = useState("");
  const [videoUrl, setVideoUrl] = useState("");

  const load = useCallback(async () => {
    setLoadError(false);
    try {
      const t = await getTranscript(project.id);
      setSegments(t.segments);
      setTexts(Object.fromEntries(t.segments.map((s) => [s.segment_id, s.text])));
    } catch {
      setLoadError(true);
    }
  }, [project.id]);

  useEffect(() => {
    load();
  }, [load]);

  const all = segments ?? [];
  const textOf = (s: TranscriptSegment) => texts[s.segment_id] ?? s.text;
  const isEdited = (s: TranscriptSegment) => textOf(s) !== s.text;
  const edited = all.filter(isEdited);
  const activeIdx = all.findIndex((s) => currentTime >= s.start && currentTime < s.end);
  const duration = mediaDuration || (all.length ? all[all.length - 1].end : 0);
  const visible = all.map((s, i) => ({ s, i })).filter(({ s }) => filter === "all" || isEdited(s));
  const dirty = edited.length > 0;

  // 고친 문장이 있는데 창을 닫거나 새로고침하면 브라우저가 한 번 묻는다
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  // 문장 행은 memo로 감싸 다른 행을 고칠 때 다시 그리지 않는다. 그래서 넘기는 함수는 바뀌지 않아야 한다.
  const seekTo = useCallback((t: number) => {
    if (videoRef.current) videoRef.current.currentTime = t;
    setCurrentTime(t);
  }, []);
  const setText = useCallback((id: string, text: string) => setTexts((t) => ({ ...t, [id]: text })), []);

  // 원본 주소는 서명 주소라 1시간 뒤 만료된다. 영상을 못 읽으면 프로젝트를 다시 읽어 새 주소로 바꾼다. 같은 주소로는 한 번만 시도한다.
  const retriedSrc = useRef<string | null>(null);
  const refreshSource = async () => {
    if (retriedSrc.current === project.source_url) return;
    retriedSrc.current = project.source_url;
    try {
      const fresh = await getProject(project.id);
      if (fresh.source_url !== project.source_url) onChange(fresh);
    } catch {}
  };

  const confirm = async () => {
    setSaving(true);
    setSaveError(false);
    setInvalidInput(false);
    try {
      onChange(
        await confirmTranscript(project.id, {
          edits: edited.map((s) => ({ segment_id: s.segment_id, text: textOf(s) })),
          end_card:
            channelName.trim() || videoUrl.trim()
              ? { channel_name: channelName.trim() || null, video_url: videoUrl.trim() || null }
              : null,
        }),
      );
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        try {
          onChange(await getProject(project.id));
          return;
        } catch {}
      }
      if (e instanceof ApiError && e.status === 422) {
        setInvalidInput(true);
        setEndCardOpen(true);
      } else setSaveError(true);
    } finally {
      setSaving(false);
    }
  };

  return (
    <WorkScene
      tone="orange"
      className="flex flex-col pb-4 lg:grid lg:flex-none lg:h-[max(640px,calc(100dvh-73px))] lg:grid-cols-[minmax(0,1fr)_480px] lg:grid-rows-[minmax(0,1fr)] lg:gap-6 lg:p-6"
    >
      <div className="flex min-w-0 flex-col gap-5 px-5 py-6 md:px-10 md:py-8 lg:overflow-auto lg:px-4 lg:py-2">
        <div className="flex flex-col gap-2">
          <h1 className="mega m-0 text-[clamp(36px,4.2vw,56px)] leading-[1.04] text-ink">
            자막 <span className="text-orange-ink">검토</span>
          </h1>
          <span className="text-[15px] text-fg-muted">문장을 누르면 그 장면으로 이동해요. 잘못 들린 단어만 고쳐 주세요.</span>
        </div>
        <TranscriptPlayer
          videoRef={videoRef}
          src={project.source_url}
          currentTime={currentTime}
          duration={duration}
          playing={playing}
          caption={activeIdx >= 0 ? textOf(all[activeIdx]) || null : null}
          ranges={all.map((s, i) => ({
            start: s.start,
            end: s.end,
            tone: i === activeIdx ? "active" : isEdited(s) ? "edited" : "plain",
          }))}
          onTime={setCurrentTime}
          onDuration={setMediaDuration}
          onPlaying={setPlaying}
          onError={refreshSource}
        />
      </div>

      <div className="glass mx-3 flex min-h-0 flex-col overflow-hidden rounded-[12px] md:mx-6 lg:mx-0">
        {segments === null ? (
          <>
            <div className="border-b border-line p-5 text-[12px] text-fg-subtle">
              {loadError ? "불러오지 못함" : "불러오는 중…"}
            </div>
            {loadError ? (
              <div className="p-5">
                <div role="alert" className="flex items-start gap-3 rounded-md border border-danger bg-white/80 px-4 py-3.5">
                  <span aria-hidden="true" className="font-bold text-danger">!</span>
                  <div className="flex flex-1 flex-col gap-1">
                    <span className="text-sm font-semibold">자막을 불러오지 못했어요</span>
                    <span className="text-[13px] text-fg-muted">네트워크 연결을 확인한 뒤 다시 시도해 주세요.</span>
                  </div>
                  <button type="button" onClick={load} className="text-[13px] font-semibold underline underline-offset-[3px]">
                    다시 시도
                  </button>
                </div>
              </div>
            ) : (
              <div aria-busy="true" className="flex flex-col gap-[18px] p-5">
                {["90%", "70%", "80%"].map((w) => (
                  <div key={w} className="flex flex-col gap-2">
                    <div className="h-2.5 w-[140px] rounded-sm bg-raised" />
                    <div className="h-3.5 rounded-sm bg-raised" style={{ width: w }} />
                  </div>
                ))}
              </div>
            )}
          </>
        ) : (
          <>
            <div className="flex flex-col gap-3 border-b border-line px-5 pb-4 pt-6">
              <div className="flex items-center justify-between">
                <div className="flex items-baseline gap-2.5">
                  <strong className="text-base">문장 {all.length}개</strong>
                  <span className="text-[13px] font-semibold text-accent-text">수정 {edited.length}</span>
                </div>
                <div role="group" aria-label="문장 필터" className="flex rounded-md border border-line-strong p-0.5">
                  {(["all", "mod"] as const).map((f) => (
                    <button
                      key={f}
                      type="button"
                      aria-pressed={filter === f}
                      onClick={() => setFilter(f)}
                      className={`rounded-sm px-3 py-1.5 text-[13px] font-semibold ${filter === f ? "bg-ink text-white" : "text-fg-subtle hover:text-fg"}`}
                    >
                      {f === "all" ? "전체" : "수정됨"}
                    </button>
                  ))}
                </div>
              </div>
              <span className="text-[12px] text-fg-subtle">시작 – 끝 시간은 읽기 전용</span>
            </div>

            <div className="min-h-0 flex-1 overflow-auto">
              {visible.map(({ s, i }) => (
                <SegmentRow
                  key={s.segment_id}
                  segment={s}
                  index={i}
                  text={textOf(s)}
                  active={i === activeIdx}
                  onText={setText}
                  onSeek={seekTo}
                />
              ))}
              {filter === "mod" && edited.length === 0 && (
                <div className="px-5 py-10 text-center text-sm text-fg-subtle">아직 수정한 문장이 없어요</div>
              )}
            </div>

            <div className="flex flex-col gap-2.5 border-t border-line px-5 pb-5 pt-4">
              {invalidInput && (
                <div role="alert" className="flex items-start gap-3 rounded-md border border-danger bg-white/80 px-4 py-3.5">
                  <span aria-hidden="true" className="font-bold text-danger">!</span>
                  <div className="flex flex-1 flex-col gap-1">
                    <span className="text-sm font-semibold">마지막 안내 화면 입력을 확인해 주세요</span>
                    <span className="text-[13px] text-fg-muted">
                      채널 이름은 30자 이하, 이모지 없이 적어 주세요. 링크는 http:// 또는 https://로 시작하고 200자 이하여야 해요.
                    </span>
                  </div>
                </div>
              )}
              {saveError && (
                <div role="alert" className="flex items-start gap-3 rounded-md border border-danger bg-white/80 px-4 py-3.5">
                  <span aria-hidden="true" className="font-bold text-danger">!</span>
                  <div className="flex flex-1 flex-col gap-1">
                    <span className="text-sm font-semibold">수정 내용을 저장하지 못했어요</span>
                    <span className="text-[13px] text-fg-muted">고친 문장은 이 화면에 그대로 남아 있어요.</span>
                  </div>
                  <button
                    type="button"
                    onClick={confirm}
                    disabled={saving}
                    className="text-[13px] font-semibold underline underline-offset-[3px]"
                  >
                    다시 시도
                  </button>
                </div>
              )}
              <details
                open={endCardOpen}
                onToggle={(e) => setEndCardOpen(e.currentTarget.open)}
                className="group rounded-md border border-line bg-white/50 px-3.5"
              >
                <summary className="flex min-h-10 cursor-pointer list-none items-center gap-2 text-[13px] font-semibold [&::-webkit-details-marker]:hidden">
                  <span aria-hidden="true" className="text-fg-subtle transition-transform group-open:rotate-90">▸</span>
                  마지막 안내 화면(선택)
                </summary>
                <div className="flex flex-col gap-2.5 pb-3.5 pt-1">
                  <label className="flex flex-col gap-1 text-xs text-fg-muted">
                    채널 이름
                    <input
                      name="channel_name"
                      type="text"
                      autoComplete="off"
                      maxLength={30}
                      aria-invalid={invalidInput || undefined}
                      value={channelName}
                      onChange={(e) => setChannelName(e.target.value)}
                      className={`h-10 rounded-sm border bg-transparent px-3 text-[14px] text-fg ${invalidInput ? "border-danger" : "border-line-strong"}`}
                    />
                  </label>
                  <label className="flex flex-col gap-1 text-xs text-fg-muted">
                    영상 링크
                    <input
                      name="video_url"
                      type="url"
                      autoComplete="off"
                      maxLength={200}
                      aria-invalid={invalidInput || undefined}
                      placeholder="https://"
                      value={videoUrl}
                      onChange={(e) => setVideoUrl(e.target.value)}
                      className={`h-10 rounded-sm border bg-transparent px-3 text-[14px] text-fg ${invalidInput ? "border-danger" : "border-line-strong"}`}
                    />
                  </label>
                  <span className="text-xs text-fg-subtle">비워 두면 &apos;전체 영상이 궁금하다면&apos;이 나와요</span>
                </div>
              </details>
              <button
                type="button"
                onClick={confirm}
                disabled={saving}
                className="flex h-12 items-center justify-center rounded-md bg-accent text-base font-bold text-accent-ink transition-transform active:scale-[0.98] disabled:opacity-60"
              >
                {saving ? "확정하는 중…" : "자막 확정"}
              </button>
              <span className="text-center text-xs text-fg-subtle">확정하면 숏폼 구성을 시작해요 · 약 5~15분</span>
            </div>
          </>
        )}
      </div>
    </WorkScene>
  );
}

type RowProps = {
  segment: TranscriptSegment;
  index: number;
  text: string;
  active: boolean;
  onText: (id: string, text: string) => void;
  onSeek: (t: number) => void;
};

/**
 * 문장 한 줄. 값이 바뀐 줄만 다시 그린다(10분 영상이면 150줄 안팎이라 글자마다 전체를 그리면 느려진다).
 * 화면 밖 줄은 content-visibility로 그리기를 미룬다. 키보드 포커스는 줄 테두리(focus-within)로 보여 준다.
 */
const SegmentRow = memo(function SegmentRow({ segment: s, index: i, text, active, onText, onSeek }: RowProps) {
  const edited = text !== s.text;
  return (
    <div
      onClick={() => onSeek(s.start)}
      className={`grid cursor-pointer grid-cols-[30px_minmax(0,1fr)] gap-2.5 border-b border-line px-5 py-3.5 [contain-intrinsic-size:auto_84px] [content-visibility:auto] focus-within:shadow-[inset_0_0_0_2px_var(--color-accent-text)] ${active ? "bg-orange/15" : ""}`}
    >
      <span className={`pt-0.5 font-mono text-[11px] tabular-nums ${active ? "text-orange-ink" : "text-fg-subtle"}`}>{no(i)}</span>
      <div className="flex min-w-0 flex-col gap-1.5">
        <div className="flex min-h-5 items-center justify-between gap-2">
          <span className={`font-mono text-xs tabular-nums ${active ? "text-orange-ink" : "text-fg-subtle"}`}>
            {timecode(s.start)} – {timecode(s.end)}
          </span>
          {edited && (
            <div className="flex items-center gap-2.5">
              <span className="flex items-center gap-1.5 text-[11px] font-semibold text-accent-text">
                <span aria-hidden="true" className="size-1.5 rounded-full bg-accent-text" />
                수정됨
              </span>
              <button
                type="button"
                aria-label={`문장 ${no(i)} 원래 문장으로 되돌리기`}
                onClick={() => onText(s.segment_id, s.text)}
                className="text-xs text-fg-muted underline underline-offset-[3px]"
              >
                되돌리기
              </button>
            </div>
          )}
        </div>
        <textarea
          rows={1}
          aria-label={`문장 ${no(i)} 자막 (${timecode(s.start)}부터 ${timecode(s.end)}까지)`}
          value={text}
          maxLength={2000}
          onChange={(e) => onText(s.segment_id, e.target.value)}
          onFocus={() => onSeek(s.start)}
          className="w-full resize-none border-0 bg-transparent p-0 text-[15px] leading-[1.55] text-fg outline-none [field-sizing:content]"
        />
      </div>
    </div>
  );
});
