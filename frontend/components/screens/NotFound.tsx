import { AppHeader } from "@/components/AppHeader";
import { WorkPage, WorkScene } from "@/components/WorkScene";
import { SiteFooter } from "@/components/landing/SiteFooter";

/** 7a: 없는 프로젝트. 단계 표시는 숨긴다. */
export function NotFound({ path }: { path?: string }) {
  return (
    <WorkPage>
      <AppHeader light nav />
      <WorkScene className="grid content-center items-center gap-16 px-5 py-16 md:px-16 md:py-24 lg:grid-cols-2">
        {/* 신호 없는 모니터: 편집기 판 안 빈 화면과 비어 있는 타임코드 */}
        <div aria-hidden="true" className="deck flex aspect-video w-full max-w-[560px] flex-col justify-between rounded-2xl border border-white/10 p-4 md:p-5">
          <span className="font-mono text-xs tabular-nums text-fg-subtle">프로그램 · --:--:--:--</span>
          <span className="self-center font-mono text-[56px] font-medium leading-none tabular-nums text-fg-subtle/60 md:text-[88px]">--:--</span>
          <span className="h-1 rounded-full bg-sunken" />
        </div>
        <div className="flex flex-col items-start gap-5">
          <h1 className="m-0 text-title-work text-ink">
            프로젝트를
            <br />
            찾을 수 없어요
          </h1>
          <p className="m-0 text-base leading-[1.6] text-fg-muted">
            주소가 잘못되었거나 삭제된 프로젝트예요. 프로젝트는 만든 계정에서만 열리니, 다른 계정으로 로그인하지 않았는지도 확인해 주세요.
          </p>
          {path && <span className="break-all font-mono text-xs text-fg-subtle">{path}</span>}
          <a href="/" className="flex h-12 items-center rounded-[10px] bg-accent px-[26px] text-[15px] font-bold text-accent-ink no-underline transition-transform active:scale-[0.98]">
            새 영상 올리기
          </a>
        </div>
      </WorkScene>
      <SiteFooter />
    </WorkPage>
  );
}
