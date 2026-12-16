import { AppHeader } from "@/components/AppHeader";
import { WorkPage, WorkScene } from "@/components/WorkScene";

/** 7a: 없는 프로젝트. 단계 표시는 숨긴다. */
export function NotFound({ path }: { path?: string }) {
  return (
    <WorkPage>
      <AppHeader light />
      <WorkScene tone="stone" className="grid content-center items-center gap-16 px-5 py-16 md:px-16 md:py-24 lg:grid-cols-2">
        <span
          aria-hidden="true"
          className="font-mono text-[96px] font-medium leading-none tracking-[-0.04em] text-cobalt-hi/55 tabular-nums md:text-[176px]"
        >
          --:--
        </span>
        <div className="flex flex-col items-start gap-5">
          <h1 className="mega m-0 text-[clamp(36px,5vw,64px)] leading-[1.04] text-ink">
            프로젝트를
            <br />
            찾을 수 없어요
          </h1>
          <p className="m-0 text-base leading-[1.6] text-fg-muted">
            주소가 잘못되었거나 삭제된 프로젝트예요. 프로젝트는 만든 계정에서만 열리니, 다른 계정으로 로그인하지 않았는지도 확인해 주세요.
          </p>
          {path && <span className="break-all font-mono text-xs text-fg-subtle">{path}</span>}
          <a href="/" className="flex h-12 items-center rounded-md bg-accent px-[26px] text-[15px] font-bold text-accent-ink no-underline transition-transform active:scale-[0.98]">
            새 영상 올리기
          </a>
        </div>
      </WorkScene>
    </WorkPage>
  );
}
