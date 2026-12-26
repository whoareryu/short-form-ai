import Link from "next/link";
import { Logo } from "@/components/Logo";
import { CATEGORIES } from "@/components/landing/categories";
import { CREDITS } from "@/components/landing/media";
import { WRAP } from "@/components/landing/ui";
import { CONTACT_EMAIL, OPERATOR, SERVICE_DESCRIPTION, SERVICE_NAME } from "@/lib/brand";

const COL_TITLE = "m-0 text-[13px] font-semibold text-fg-subtle";
const COL_LINK =
  "inline-flex min-h-10 items-center text-[15px] font-medium text-fg-muted no-underline underline-offset-[3px] transition-colors duration-150 [@media(hover:hover)]:hover:text-fg [@media(hover:hover)]:hover:underline";

/**
 * 모든 공개 화면의 꼬리(2026-12-27, 관리자 화면은 빼고). 가장 어두운 바탕(night)에 왼쪽 큰 한 줄(제목체), 오른쪽 사이트 지도 세 칸
 * (서비스 넷, 회사·문의, 약관·개인정보), 맨 아래 로고·설명·저작권 줄.
 * credits면 맨 위에 예시 영상 출처(숏폼 원본 CC BY, 가상 상품 표시)를 둔다. 예시 영상을 보여 주는 화면(첫 화면·카테고리 화면)에서 켠다.
 */
export function SiteFooter({ credits = false }: { credits?: boolean }) {
  return (
    <footer id="site-footer" className="scene border-t border-line bg-night">
      {credits && (
        <div className={`${WRAP} pb-14 pt-14 md:pt-16`}>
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
        </div>
      )}
      <div className={credits ? "border-t border-line" : ""}>
        <div className={`${WRAP} flex flex-col gap-14 pb-10 pt-16 md:gap-20 md:pt-24`}>
          <div className="grid gap-12 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)] lg:gap-16">
            <p className="m-0 font-display text-display-section text-ink">
              찍어 둔 영상,
              <br />
              이제 올릴 차례예요
            </p>
            <div className="grid grid-cols-2 gap-x-6 gap-y-10 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.5fr)_minmax(0,1fr)]">
              <nav aria-labelledby="ft-service" className="flex flex-col gap-2">
                <h2 id="ft-service" className={COL_TITLE}>
                  서비스
                </h2>
                <ul className="m-0 flex list-none flex-col p-0">
                  {CATEGORIES.map((c) => (
                    <li key={c.slug}>
                      <Link href={c.href ?? `/c/${c.slug}`} className={COL_LINK}>
                        {c.name}
                      </Link>
                    </li>
                  ))}
                </ul>
              </nav>
              <section aria-labelledby="ft-company" className="flex flex-col gap-2">
                <h2 id="ft-company" className={COL_TITLE}>
                  회사
                </h2>
                <ul className="m-0 flex list-none flex-col p-0">
                  <li className="flex min-h-10 items-center text-[15px] font-medium text-fg-muted">운영 {OPERATOR}</li>
                  <li>
                    <a href={`mailto:${CONTACT_EMAIL}`} className={`${COL_LINK} [overflow-wrap:anywhere]`}>
                      {CONTACT_EMAIL}
                    </a>
                  </li>
                </ul>
              </section>
              <nav aria-labelledby="ft-policy" className="flex flex-col gap-2">
                <h2 id="ft-policy" className={COL_TITLE}>
                  정책
                </h2>
                <ul className="m-0 flex list-none flex-col p-0">
                  <li>
                    <Link href="/terms" className={COL_LINK}>
                      이용 약관
                    </Link>
                  </li>
                  <li>
                    <Link href="/privacy" className={`${COL_LINK} font-bold text-fg`}>
                      개인정보처리방침
                    </Link>
                  </li>
                </ul>
              </nav>
            </div>
          </div>
          <div className="flex flex-col gap-3 border-t border-line pt-8 md:flex-row md:items-center md:justify-between md:gap-10">
            <div className="flex flex-col gap-2 md:flex-row md:items-center md:gap-5">
              <Logo small />
              <p className="m-0 text-[13px] text-fg-subtle">{SERVICE_DESCRIPTION}</p>
            </div>
            <p className="m-0 flex-none text-[13px] text-fg-subtle">
              © 2026 {OPERATOR}({SERVICE_NAME})
            </p>
          </div>
        </div>
      </div>
    </footer>
  );
}
