"use client";

import { useState } from "react";
import type { FeedbackReason, ShortFeedback } from "@/contracts/editing";
import { ApiError } from "@/lib/api";
import { deleteShortFeedback, submitShortFeedback } from "@/lib/editing";

const NOTE_MAX = 300;
export const REASONS: { value: FeedbackReason; label: string }[] = [
  { value: "bad_cut", label: "구간이 어색해요" },
  { value: "bad_subtitle", label: "자막이 틀려요" },
  { value: "bad_blur", label: "블러가 잘못됐어요" },
  { value: "bad_framing", label: "화면 구도가 아쉬워요" },
  { value: "boring", label: "재미없어요" },
  { value: "other", label: "기타" },
];

const toggleBtn =
  "flex h-10 flex-1 items-center justify-center rounded-lg border text-[14px] font-semibold transition-colors disabled:opacity-60 aria-pressed:border-accent aria-pressed:bg-accent-soft aria-pressed:text-accent-text";

function errorText(e: unknown, action: "send" | "cancel"): string {
  if (e instanceof ApiError && e.error === "UnknownShort") return "이 숏폼을 찾지 못했어요. 화면을 새로고침해 주세요.";
  if (e instanceof ApiError && e.error === "ValidationError") return `보낼 수 없는 내용이에요. 메모는 ${NOTE_MAX}자까지 적어 주세요.`;
  if (e instanceof ApiError && e.status === 409) return "지금은 평가할 수 없어요. 화면을 새로고침해 주세요.";
  return action === "send" ? "보내지 못했어요. 잠시 뒤 다시 시도해 주세요." : "취소하지 못했어요. 잠시 뒤 다시 시도해 주세요.";
}

/**
 * 숏폼 하나의 평가 줄: 좋아요는 바로 보내고, 아쉬워요는 이유(여러 개)·메모를 펼쳐 "보내기"로 보낸다.
 * 이미 평가한 버튼을 다시 누르면 평가를 지운다(DELETE). 다른 버튼을 누르면 바꾼다. 폼이 열려 있을 때 아쉬워요는 폼만 닫는다.
 * 사진 프로젝트(photo)는 블러 단계가 없어 블러 이유를 보이지 않는다.
 */
export function ShortFeedbackRow({
  projectId,
  shortId,
  shortTitle,
  initial,
  photo,
}: {
  projectId: string;
  shortId: string;
  shortTitle: string;
  initial: ShortFeedback | null;
  photo: boolean;
}) {
  const [saved, setSaved] = useState<ShortFeedback | null>(initial);
  const [open, setOpen] = useState(false);
  const [reasons, setReasons] = useState<FeedbackReason[]>(initial?.reasons ?? []);
  const [note, setNote] = useState(initial?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [thanks, setThanks] = useState(false);
  const errorId = `feedback-error-${shortId}`;

  const send = async (rating: "good" | "bad") => {
    setBusy(true);
    setError(null);
    setThanks(false);
    try {
      const req = rating === "good" ? { rating } : { rating, reasons, note: note.trim() || null };
      setSaved(await submitShortFeedback(projectId, shortId, req));
      setOpen(false);
      setThanks(true);
    } catch (e) {
      setError(errorText(e, "send"));
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    setBusy(true);
    setError(null);
    setThanks(false);
    try {
      await deleteShortFeedback(projectId, shortId);
      setSaved(null);
      setOpen(false);
      setReasons([]);
      setNote("");
    } catch (e) {
      setError(errorText(e, "cancel"));
    } finally {
      setBusy(false);
    }
  };

  // 보내지 않고 접으면 고르던 이유·메모를 저장값으로 되돌린다.
  const close = () => {
    setOpen(false);
    setError(null);
    setReasons(saved?.rating === "bad" ? saved.reasons : []);
    setNote(saved?.rating === "bad" ? (saved.note ?? "") : "");
  };

  const onBad = () => {
    if (open) return close();
    if (saved?.rating === "bad") return cancel();
    setError(null);
    setThanks(false);
    setOpen(true);
  };

  // 좋아요를 보낸 뒤 아쉬워요를 펼치면 아쉬워요 쪽만 눌린 것으로 보인다(닫으면 좋아요로 돌아온다).
  const good = saved?.rating === "good" && !open;
  const bad = saved?.rating === "bad" || open;
  const onGood = () => (good ? cancel() : send("good"));
  const choices = photo ? REASONS.filter((r) => r.value !== "bad_blur") : REASONS;
  const savedReasons = saved?.rating === "bad" ? REASONS.filter((r) => saved.reasons.includes(r.value)) : [];

  return (
    <div className="flex flex-col gap-2.5 rounded-xl border border-line bg-surface px-3.5 py-3">
      <span id={`feedback-label-${shortId}`} className="text-[13px] text-fg-muted">
        이 숏폼 어때요?
      </span>
      <div role="group" aria-labelledby={`feedback-label-${shortId}`} aria-describedby={error ? errorId : undefined} className="flex gap-2">
        <button
          type="button"
          aria-pressed={good}
          aria-label={`${shortTitle} 좋아요`}
          disabled={busy}
          onClick={() => void onGood()}
          className={`${toggleBtn} ${good ? "" : "border-line-strong text-fg hover:bg-raised"}`}
        >
          좋아요
        </button>
        <button
          type="button"
          aria-pressed={bad}
          aria-expanded={open}
          aria-controls={`feedback-form-${shortId}`}
          aria-label={`${shortTitle} 아쉬워요`}
          disabled={busy}
          onClick={() => void onBad()}
          className={`${toggleBtn} ${bad ? "" : "border-line-strong text-fg hover:bg-raised"}`}
        >
          아쉬워요
        </button>
      </div>

      {saved?.rating === "bad" && !open && (
        <div className="flex items-center justify-between gap-2">
          <span className="min-w-0 text-[13px] text-fg-muted">
            {savedReasons.length > 0 ? savedReasons.map((r) => r.label).join(", ") : "이유를 고르지 않았어요"}
          </span>
          <button
            type="button"
            onClick={() => {
              setThanks(false);
              setOpen(true);
            }}
            disabled={busy}
            className="flex min-h-6 flex-none items-center px-1 py-0.5 text-[13px] font-semibold underline underline-offset-[3px]"
          >
            이유 고치기
          </button>
        </div>
      )}

      {open && (
        <form
          id={`feedback-form-${shortId}`}
          onSubmit={(e) => {
            e.preventDefault();
            void send("bad");
          }}
          className="flex flex-col gap-2.5"
        >
          <fieldset disabled={busy} className="m-0 flex min-w-0 flex-col border-0 p-0">
            <legend className="mb-1.5 p-0 text-[13px] text-fg-muted">어떤 점이 아쉬웠나요? (여러 개 고를 수 있어요)</legend>
            <div className="flex flex-wrap gap-1.5">
              {choices.map((r) => (
                <label
                  key={r.value}
                  className="flex h-9 cursor-pointer items-center rounded-full border border-line-strong px-3 text-[13px] font-semibold text-fg-muted has-[:checked]:border-accent has-[:checked]:bg-accent-soft has-[:checked]:text-accent-text has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent"
                >
                  <input
                    type="checkbox"
                    value={r.value}
                    checked={reasons.includes(r.value)}
                    onChange={(e) =>
                      setReasons((rs) => (e.target.checked ? [...rs, r.value] : rs.filter((x) => x !== r.value)))
                    }
                    className="sr-only"
                  />
                  {r.label}
                </label>
              ))}
            </div>
          </fieldset>
          <label className="flex flex-col gap-1 text-[13px] text-fg-muted">
            <span className="flex justify-between">
              메모(선택)
              <span aria-live="polite" className="tabular-nums text-fg-subtle">
                {note.length}/{NOTE_MAX}
              </span>
            </span>
            <textarea
              name="note"
              rows={2}
              maxLength={NOTE_MAX}
              disabled={busy}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="resize-none rounded-[10px] border border-line-strong bg-transparent px-3 py-2 text-[14px] text-fg"
            />
          </label>
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={busy}
              className="flex h-11 flex-1 items-center justify-center rounded-[10px] bg-accent text-[14px] font-bold text-accent-ink transition-transform active:scale-[0.98] disabled:opacity-60"
            >
              {busy ? "보내는 중…" : "보내기"}
            </button>
            <button
              type="button"
              onClick={close}
              disabled={busy}
              className="h-11 rounded-[10px] border border-line-strong px-3.5 text-[14px] font-semibold hover:bg-raised"
            >
              닫기
            </button>
          </div>
        </form>
      )}

      {error && (
        <span id={errorId} role="alert" className="text-[13px] text-danger">
          {error}
        </span>
      )}
      <span role="status" className="text-[13px] text-fg-subtle empty:hidden">
        {thanks ? "고마워요. 의견을 받았어요." : ""}
      </span>
    </div>
  );
}
