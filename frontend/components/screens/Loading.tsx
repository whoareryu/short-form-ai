import { WorkScene } from "@/components/WorkScene";

/** 7b: 프로젝트 상태를 처음 불러오는 동안의 스켈레톤. 작업 화면처럼 흰 헤더 + 종이색 바탕. */
export function Loading() {
  return (
    <div aria-busy="true" aria-label="프로젝트를 불러오는 중" className="scene flex min-h-dvh flex-col">
      <div className="flex items-center justify-between border-b border-line bg-surface px-5 py-[22px] md:px-10">
        <div className="h-5 w-20 rounded-sm bg-raised" />
        <div className="hidden gap-2.5 md:flex">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-3 w-16 rounded-sm bg-raised" />
          ))}
        </div>
      </div>
      <WorkScene className="flex flex-col gap-4 px-5 pb-14 pt-12 md:px-16">
        <div className="h-10 w-3/5 rounded-[10px] bg-raised" />
        <div className="h-3.5 w-4/5 rounded-md bg-raised" />
        <div className="panel mt-3 aspect-[16/7] w-full rounded-2xl" />
      </WorkScene>
    </div>
  );
}
