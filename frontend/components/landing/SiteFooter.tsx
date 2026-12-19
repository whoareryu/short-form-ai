import Link from "next/link";
import { Logo } from "@/components/Logo";
import { CREDITS } from "@/components/landing/media";
import { WRAP } from "@/components/landing/ui";
import { SERVICE_DESCRIPTION } from "@/lib/brand";

/** 첫 화면·카테고리 화면 꼬리: 영상 출처(숏폼 원본 CC BY, 가상 상품 표시) 두 칸 목록, 그 아래 로고·설명·약관 링크. */
export function SiteFooter() {
  return (
    <footer id="site-footer" className="scene border-t border-line bg-bg">
      <div className={`${WRAP} flex flex-col gap-10 pb-12 pt-14 md:pt-16`}>
        {/* 영상 출처 두 칸 목록(시안 A): 왼쪽 제목, 오른쪽 원작자 · 영상 제목 · 라이선스 */}
        <section aria-labelledby="credits-title" className="grid gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,2.4fr)] md:gap-10">
          <h2 id="credits-title" className="m-0 text-title-sub text-ink">
            영상 출처
          </h2>
          <div className="flex flex-col gap-4 text-[13px] leading-[1.65] text-fg-muted">
            <ul className="m-0 flex list-none flex-col divide-y divide-line border-y border-line p-0">
              {Object.values(CREDITS).map((c) => (
                <li key={c.url} className="grid gap-1 py-3.5 md:grid-cols-[9rem_minmax(0,1fr)_auto] md:items-baseline md:gap-6">
                  <span className="text-[14px] font-bold text-fg">{c.author}</span>
                  <a href={c.url} target="_blank" rel="noopener noreferrer" className="min-w-0 text-[14px] text-fg-muted underline decoration-line-strong underline-offset-[3px] [@media(hover:hover)]:hover:text-fg [@media(hover:hover)]:hover:decoration-fg">
                    {c.title}
                  </a>
                  <span className="font-mono text-[12px] text-fg-subtle">{c.license}</span>
                </li>
              ))}
            </ul>
            <p className="m-0 max-w-[62em]">
              숏폼 예시는 위 CC BY 영상으로 CutPick이 만든 결과물을 잘라 쓰고 아래 자막을 한국어로 옮긴 것이에요(모르는 행인이 크게 나오는 장면은 뺐어요). 원작자와 영상에 감사드려요. 원작자가 CutPick을 추천한 것은 아니에요. 내려 달라고 하시면 바로 내릴게요.
            </p>
            <p className="m-0 max-w-[62em]">
              홍보 영상 예시의 군밤 크림 라떼와 가게 이름은 실제로 팔지 않는 가상 상품이고, 사진은 AI(FLUX)로 만든 예시예요.
            </p>
          </div>
        </section>
        <div className="flex flex-col gap-4 border-t border-line pt-8 md:flex-row md:items-center md:justify-between md:gap-10">
          <div className="flex flex-col gap-2">
            <Logo small />
            <p className="m-0 text-sm text-fg-muted">{SERVICE_DESCRIPTION}</p>
          </div>
          <nav aria-label="약관과 정책" className="-ml-2 flex items-center md:ml-0 md:-mr-2">
            <Link href="/terms" className="inline-flex h-11 items-center px-2 text-sm text-fg-muted underline-offset-[3px] [@media(hover:hover)]:hover:text-fg [@media(hover:hover)]:hover:underline">
              이용 약관
            </Link>
            <span aria-hidden="true" className="h-3 w-px bg-line" />
            <Link href="/privacy" className="inline-flex h-11 items-center px-2 text-sm font-semibold text-fg underline-offset-[3px] [@media(hover:hover)]:hover:underline">
              개인정보처리방침
            </Link>
          </nav>
        </div>
      </div>
    </footer>
  );
}
