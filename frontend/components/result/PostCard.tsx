"use client";

import { useRef, useState } from "react";
import type { Post } from "@/contracts/editing";
import { ApiError } from "@/lib/api";
import { editShortPost } from "@/lib/editing";

// 서버 규칙(backend post 값 객체)과 같은 한도. 글자 수는 서버처럼 코드 포인트로 센다.
const TITLE_MAX = 40;
const CAPTION_MAX = 300;
const TAGS_MAX = 10;
const TAG_MAX = 30;
// 해시태그에 넣을 수 없는 제어 문자(Cc). 공백·#은 나눌 때 이미 빠진다.
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/;
// 제목·캡션은 서버가 NUL만 막는다(캡션 줄바꿈도 Cc라 Cc 전체를 막으면 안 된다).
const NUL = "\u0000";

const len = (s: string) => Array.from(s).length;

/** 해시태그 입력 한 줄을 태그 목록으로: 공백·쉼표·#에서 나누고 #은 떼고 겹치는 태그는 하나만 둔다. */
export function parseHashtags(input: string): string[] {
  return [...new Set(input.split(/[\s,#]+/).filter(Boolean))];
}

/** 인스타 캡션에 바로 붙여 넣는 모양: 캡션, 빈 줄, #태그들. */
export function captionForCopy(post: Post): string {
  const tags = post.hashtags.map((t) => `#${t}`).join(" ");
  return tags ? `${post.caption}\n\n${tags}` : post.caption;
}

/** 긴 글(일기)을 블로그 등에 붙여 넣는 모양: 제목, 본문, 날짜·시간대별 글(소제목 줄 + 글)을 빈 줄로 나눈다. 긴 글이 없으면 null. */
export function diaryForCopy(post: Post): string | null {
  const sections = post.sections ?? [];
  if (!post.body && sections.length === 0) return null;
  return [post.title, post.body ?? "", ...sections.map((x) => `${x.heading}\n${x.text}`)].filter(Boolean).join("\n\n");
}

function check(title: string, caption: string, tags: string[]) {
  return {
    title:
      title.trim() === ""
        ? "제목을 적어 주세요."
        : len(title.trim()) > TITLE_MAX
          ? `제목은 ${TITLE_MAX}자까지예요.`
          : title.includes(NUL)
            ? "제목에 쓸 수 없는 문자가 있어요."
            : null,
    caption:
      caption.trim() === ""
        ? "캡션을 적어 주세요."
        : len(caption.trim()) > CAPTION_MAX
          ? `캡션은 ${CAPTION_MAX}자까지예요.`
          : caption.includes(NUL)
            ? "캡션에 쓸 수 없는 문자가 있어요."
            : null,
    hashtags:
      tags.length > TAGS_MAX
        ? `해시태그는 ${TAGS_MAX}개까지예요.`
        : tags.some((t) => len(t) > TAG_MAX)
          ? `해시태그 하나는 ${TAG_MAX}자까지예요.`
          : tags.some((t) => CONTROL.test(t))
            ? "해시태그에 쓸 수 없는 문자가 있어요."
            : null,
  };
}

function saveError(e: unknown): string {
  if (e instanceof ApiError && e.error === "UnknownShort") return "이 숏폼을 찾지 못했어요. 화면을 새로고침해 주세요.";
  if (e instanceof ApiError && e.status === 422) return "규칙에 맞지 않아 저장하지 못했어요. 글자 수와 해시태그를 확인해 주세요.";
  if (e instanceof ApiError && (e.status === 409 || e.status === 404)) return "지금은 고칠 수 없어요. 화면을 새로고침해 주세요.";
  return "저장하지 못했어요. 잠시 뒤 다시 시도해 주세요.";
}

const fieldClass = (bad: boolean) =>
  `rounded-[10px] border bg-transparent px-3 text-[14px] text-fg ${bad ? "border-danger" : "border-line-strong"}`;

function Counter({ value, max, id }: { value: number; max: number; id: string }) {
  return (
    <span id={id} className={`font-mono text-xs tabular-nums ${value > max ? "font-semibold text-danger" : "text-fg-subtle"}`}>
      {value}/{max}
    </span>
  );
}

/**
 * 숏폼과 함께 내는 글(제목·캡션·해시태그). 여행일지처럼 긴 글(body·sections)이 있으면 접힌 "일기"로 보이고 따로 복사한다(고치기는 제목·캡션·해시태그만). 보기, 캡션+해시태그 한 번에 복사, 그 자리에서 고치기(PUT, 영상은 다시 만들지 않는다).
 * 글이 없으면(옛 결과, 글 만들기 실패) 조용한 한 줄만 둔다. 가짜 글을 만들지 않는다.
 */
export function PostCard({
  projectId,
  shortId,
  shortTitle,
  initial,
}: {
  projectId: string;
  shortId: string;
  shortTitle: string;
  initial: Post | null;
}) {
  const [post, setPost] = useState<Post | null>(initial);
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState("");
  const [caption, setCaption] = useState("");
  const [tagText, setTagText] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const editBtn = useRef<HTMLButtonElement>(null);
  const id = (k: string) => `post-${k}-${shortId}`;

  // 같은 문장을 다시 넣어도 읽히도록 잠깐 비웠다가 넣는다
  const announce = (msg: string) => {
    setNotice("");
    setTimeout(() => setNotice(msg), 60);
  };

  // 알림 영역은 보기·편집 화면과 상관없이 늘 붙어 있어야 화면 읽기 프로그램이 바뀐 내용을 읽는다
  const live = (
    <span role="status" aria-live="polite" className="sr-only">
      {notice}
    </span>
  );

  if (!post) {
    return <p className="m-0 px-1 text-[13px] text-fg-subtle">이번 결과에는 글이 없어요</p>;
  }

  const tags = parseHashtags(tagText);
  const problems = check(title, caption, tags);
  const invalid = Object.values(problems).some(Boolean);

  const open = () => {
    setTitle(post.title);
    setCaption(post.caption);
    setTagText(post.hashtags.map((t) => `#${t}`).join(" "));
    setError(null);
    setNotice("");
    setEditing(true);
  };

  const close = () => {
    setEditing(false);
    setError(null);
    // 고치기 버튼으로 초점을 돌려 키보드 사용자가 자리를 잃지 않게 한다
    requestAnimationFrame(() => editBtn.current?.focus());
  };

  const diary = diaryForCopy(post);

  const copyText = async (text: string, done: string) => {
    try {
      await navigator.clipboard.writeText(text);
      announce(done);
    } catch {
      announce("복사하지 못했어요. 글을 길게 눌러 직접 복사해 주세요");
    }
  };
  const copy = () => copyText(captionForCopy(post), "캡션과 해시태그를 복사했어요");

  const save = async () => {
    if (invalid) return;
    setSaving(true);
    setError(null);
    try {
      // body·sections는 이 카드에서 고치지 않으니 받은 값을 그대로 보낸다(PUT은 통째로 바꾼다)
      const saved = await editShortPost(projectId, shortId, { ...post, title: title.trim(), caption: caption.trim(), hashtags: tags });
      setPost(saved);
      announce("글을 저장했어요");
      close();
    } catch (e) {
      setError(saveError(e));
    } finally {
      setSaving(false);
    }
  };

  if (!editing) {
    return (
      <>
        <section aria-label={`${shortTitle} 글`} className="flex flex-col gap-3 rounded-xl border border-line bg-surface px-3.5 py-3">
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-[13px] text-fg-muted">함께 올릴 글</span>
            <span className="font-mono text-xs tabular-nums text-fg-subtle">해시태그 {post.hashtags.length}</span>
          </div>
          <div className="flex flex-col gap-1.5">
            <h3 className="m-0 text-[15px] font-bold leading-[1.35]">{post.title}</h3>
            <p className="m-0 whitespace-pre-line break-words text-[14px] leading-[1.55] text-fg">{post.caption}</p>
            {post.hashtags.length > 0 && (
              <p className="m-0 break-words text-[13px] leading-[1.6] text-accent-text">
                {post.hashtags.map((t) => `#${t}`).join(" ")}
              </p>
            )}
          </div>
          {diary && (
            <details className="group flex flex-col border-t border-line pt-3">
              <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-2 text-[14px] font-semibold [&::-webkit-details-marker]:hidden">
                일기 {post.sections?.length ? `· 단락 ${post.sections.length}개` : ""}
                <span aria-hidden="true" className="text-fg-subtle transition-transform group-open:rotate-45">
                  +
                </span>
              </summary>
              <div className="flex flex-col gap-3 pb-1 pt-1">
                {post.body && <p className="m-0 whitespace-pre-line break-words text-[14px] leading-[1.7] text-fg">{post.body}</p>}
                {post.sections?.map((x, i) => (
                  <div key={i} className="flex flex-col gap-1">
                    <h4 className="m-0 text-[13px] font-bold text-fg">{x.heading}</h4>
                    <p className="m-0 whitespace-pre-line break-words text-[14px] leading-[1.7] text-fg-muted">{x.text}</p>
                  </div>
                ))}
                <button
                  type="button"
                  onClick={() => copyText(diary, "일기를 복사했어요")}
                  aria-label={`${shortTitle} 일기 복사`}
                  className="flex h-11 items-center justify-center rounded-[10px] border border-line-strong text-[14px] font-semibold hover:bg-raised"
                >
                  일기 복사
                </button>
              </div>
            </details>
          )}
          {notice && (
            <span aria-hidden="true" className="text-[13px] font-semibold text-accent-text">
              {notice}
            </span>
          )}
          <div className="flex gap-2">
            <button
              type="button"
              onClick={copy}
              aria-label={`${shortTitle} 캡션 복사(해시태그 포함)`}
              className="flex h-11 flex-1 items-center justify-center rounded-[10px] border border-line-strong text-[14px] font-semibold hover:bg-raised"
            >
              캡션 복사
            </button>
            <button
              ref={editBtn}
              type="button"
              onClick={open}
              aria-label={`${shortTitle} 글 고치기`}
              className="h-11 rounded-[10px] border border-line-strong px-3.5 text-[14px] font-semibold hover:bg-raised"
            >
              고치기
            </button>
          </div>
        </section>
        {live}
      </>
    );
  }

  return (
    <>
      <form
        aria-label={`${shortTitle} 글 고치기`}
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape" && !saving) {
            e.preventDefault();
            close();
          }
        }}
        className="flex flex-col gap-3 rounded-xl border border-line bg-surface px-3.5 py-3"
      >
        <fieldset disabled={saving} className="m-0 flex min-w-0 flex-col gap-3 border-0 p-0">
          <legend className="mb-0.5 p-0 text-[13px] text-fg-muted">함께 올릴 글 고치기</legend>

          <div className="flex flex-col gap-1">
            <div className="flex items-baseline justify-between">
              <label htmlFor={id("title")} className="text-[13px] font-semibold">
                제목
              </label>
              <Counter value={len(title.trim())} max={TITLE_MAX} id={id("title-count")} />
            </div>
            <input
              id={id("title")}
              name="title"
              type="text"
              autoComplete="off"
              autoFocus
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              aria-invalid={problems.title ? true : undefined}
              aria-describedby={`${id("title-count")}${problems.title ? ` ${id("title-err")}` : ""}`}
              className={`h-11 ${fieldClass(!!problems.title)}`}
            />
            {problems.title && (
              <span id={id("title-err")} className="text-[13px] text-danger">
                {problems.title}
              </span>
            )}
          </div>

          <div className="flex flex-col gap-1">
            <div className="flex items-baseline justify-between">
              <label htmlFor={id("caption")} className="text-[13px] font-semibold">
                캡션
              </label>
              <Counter value={len(caption.trim())} max={CAPTION_MAX} id={id("caption-count")} />
            </div>
            <textarea
              id={id("caption")}
              name="caption"
              rows={6}
              value={caption}
              onChange={(e) => setCaption(e.target.value)}
              aria-invalid={problems.caption ? true : undefined}
              aria-describedby={`${id("caption-count")}${problems.caption ? ` ${id("caption-err")}` : ""}`}
              className={`resize-y py-2.5 leading-[1.55] ${fieldClass(!!problems.caption)}`}
            />
            {problems.caption && (
              <span id={id("caption-err")} className="text-[13px] text-danger">
                {problems.caption}
              </span>
            )}
          </div>

          <div className="flex flex-col gap-1">
            <div className="flex items-baseline justify-between">
              <label htmlFor={id("tags")} className="text-[13px] font-semibold">
                해시태그
              </label>
              <Counter value={tags.length} max={TAGS_MAX} id={id("tags-count")} />
            </div>
            <input
              id={id("tags")}
              name="hashtags"
              type="text"
              autoComplete="off"
              value={tagText}
              onChange={(e) => setTagText(e.target.value)}
              aria-invalid={problems.hashtags ? true : undefined}
              aria-describedby={`${id("tags-help")} ${id("tags-count")}${problems.hashtags ? ` ${id("tags-err")}` : ""}`}
              className={`h-11 ${fieldClass(!!problems.hashtags)}`}
            />
            <span id={id("tags-help")} className="text-[12px] text-fg-subtle">
              띄어쓰기나 쉼표로 나눠요. #은 붙여도 되고 안 붙여도 돼요.
            </span>
            {problems.hashtags && (
              <span id={id("tags-err")} className="text-[13px] text-danger">
                {problems.hashtags}
              </span>
            )}
          </div>
        </fieldset>

        {error && (
          <span role="alert" className="text-[13px] text-danger">
            {error}
          </span>
        )}
        <div className="flex gap-2">
          <button
            type="submit"
            disabled={saving || invalid}
            className="flex h-11 flex-1 items-center justify-center rounded-[10px] bg-accent text-[14px] font-bold text-accent-ink transition-transform active:scale-[0.98] disabled:opacity-60"
          >
            {saving ? "저장하는 중…" : "저장"}
          </button>
          <button
            type="button"
            onClick={close}
            disabled={saving}
            className="h-11 rounded-[10px] border border-line-strong px-3.5 text-[14px] font-semibold hover:bg-raised"
          >
            취소
          </button>
        </div>
        <span className="text-[12px] text-fg-subtle">영상은 그대로 두고 글만 바꿔요</span>
      </form>
      {live}
    </>
  );
}
