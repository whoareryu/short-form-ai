import type { Project, PromptNoteStatus } from "@/contracts/editing";

const STATUS: Record<PromptNoteStatus, string> = {
  followed: "요청대로 골랐어요",
  partial: "요청을 일부만 따랐어요",
  unmet: "요청을 따르지 못했어요",
};

/**
 * 영상 프로젝트의 숏폼 지시 문장(prompt)과 그 지시를 얼마나 따랐는지(prompt_note). 지시가 없으면 아무것도 그리지 않는다.
 * 노트가 아직 없으면(숏폼 구성 전) pending 문구를, 구성이 끝났는데 없으면(옛 작업자, 노트 형식 오류) "참고해 골랐어요"를 보인다.
 * 일부만·못 따랐으면 강조색 테두리로 알린다(아이콘 없이 글로).
 */
export function VideoPromptNote({ project, pending, className = "" }: { project: Project; pending: boolean; className?: string }) {
  const prompt = project.kind === "video" ? project.prompt?.trim() : "";
  if (!prompt) return null;
  const note = project.prompt_note;
  const warn = note && note.status !== "followed";
  return (
    <section
      aria-label="내 요청"
      className={`panel flex flex-col gap-2 rounded-xl px-4 py-3.5 md:px-5 md:py-4 ${warn ? "border-accent-text" : ""} ${className}`}
    >
      <p className="m-0 flex gap-2.5 text-[15px] leading-[1.6]">
        <span className="flex-none font-semibold text-fg-subtle">요청</span>
        <span className="min-w-0 whitespace-pre-wrap break-words">{prompt}</span>
      </p>
      {note ? (
        <p className="m-0 text-[14px] leading-[1.6] text-fg-muted">
          <strong className={`font-semibold ${warn ? "text-accent-text" : "text-fg"}`}>{STATUS[note.status]}</strong>
          <span aria-hidden="true"> · </span>
          <span className="break-words">{note.note}</span>
        </p>
      ) : (
        <p className="m-0 text-[14px] leading-[1.6] text-fg-muted">{pending ? "숏폼을 고를 때 이 요청을 반영해요" : "요청을 참고해 골랐어요"}</p>
      )}
    </section>
  );
}
