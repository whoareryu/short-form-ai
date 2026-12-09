import { AppHeader } from "@/components/AppHeader";
import type { Project } from "@/contracts/editing";
import { shortId } from "@/lib/format";

/** awaiting_upload: 업로드 도중 창을 닫았거나 새로고침한 경우. 디자인 시안에 없는 상태라 404 화면 형식을 따른다. */
export function UploadIncomplete({ project }: { project: Project }) {
  return (
    <>
      <AppHeader stepper={{ step: 0, skipped: false, failedAt: -1 }} project={shortId(project.id)} />
      <main id="main" className="flex max-w-[720px] flex-col items-start gap-5 px-5 py-16 md:px-16 md:py-24">
        <h1 className="m-0 font-head text-[32px] leading-[1.12] tracking-[-0.04em] md:text-[44px]">업로드가 끝나지 않았어요</h1>
        <p className="m-0 text-base leading-[1.6] text-fg-muted">
          {project.filename} 파일을 올리는 도중에 멈췄어요. 처음 화면에서 영상을 다시 올려 주세요.
        </p>
        <a href="/" className="flex h-12 items-center rounded-md bg-accent px-[26px] text-[15px] font-bold text-accent-ink no-underline transition-transform active:scale-[0.98]">
          새 영상 올리기
        </a>
      </main>
    </>
  );
}
