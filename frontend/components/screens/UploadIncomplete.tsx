import { AppHeader } from "@/components/AppHeader";
import { WorkPage, WorkScene } from "@/components/WorkScene";
import type { Project } from "@/contracts/editing";
import { stepperOf } from "@/lib/flow";
import { shortId } from "@/lib/format";

/** awaiting_upload: 업로드 도중 창을 닫았거나 새로고침한 경우. 디자인 시안에 없는 상태라 404 화면 형식을 따른다. */
export function UploadIncomplete({ project }: { project: Project }) {
  const photo = project.kind === "photo";
  return (
    <WorkPage>
      <AppHeader light stepper={stepperOf(project)} project={shortId(project.id)} />
      <WorkScene tone="cobalt" className="px-5 py-16 md:px-16 md:py-24">
        <div className="flex max-w-[720px] flex-col items-start gap-5">
        <h1 className="mega m-0 text-[clamp(36px,5vw,64px)] leading-[1.04] text-ink">
          업로드가 <span className="text-cobalt">끝나지 않았어요</span>
        </h1>
        <p className="m-0 text-base leading-[1.6] text-fg-muted">
          {photo
            ? "사진을 올리는 도중에 멈췄어요. 사진과 설명을 처음부터 다시 올려 주세요."
            : `${project.filename} 파일을 올리는 도중에 멈췄어요. 처음 화면에서 영상을 다시 올려 주세요.`}
        </p>
        <a href={photo ? "/photo" : "/video"} className="flex h-12 items-center rounded-md bg-accent px-[26px] text-[15px] font-bold text-accent-ink no-underline transition-transform active:scale-[0.98]">
          {photo ? "사진 다시 올리기" : "새 영상 올리기"}
        </a>
        </div>
      </WorkScene>
    </WorkPage>
  );
}
