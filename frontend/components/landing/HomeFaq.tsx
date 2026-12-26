import Link from "next/link";
import type { ReactNode } from "react";
import { WRAP } from "@/components/landing/ui";

/**
 * 첫 화면 자주 묻는 질문(개편 R6): 두 칸 접기 목록. 답은 이미 공개한 사실만 쓴다
 * (올리기 화면 질문 목록, 개인정보처리방침 3·5절과 AI 개선 동의, 처리 화면 안내 시간, 푸터 영상 출처, 헤더 "무료로 시작").
 * 접기는 <details>라 키보드(Tab, Enter·Space)로 그대로 열고 닫힌다.
 */
const PRIVACY = (
  <Link href="/privacy" className="font-semibold text-fg underline underline-offset-[3px]">
    개인정보처리방침
  </Link>
);

const QA: [string, ReactNode][] = [
  ["돈이 드나요?", "지금은 무료로 써 볼 수 있어요."],
  ["어떤 영상을 올릴 수 있나요?", "MP4, MOV, WEBM 형식의 30분 이하, 1080p 이하 영상을 하나씩 올릴 수 있어요."],
  ["만드는 데 얼마나 걸리나요?", "보통 5~15분 걸려요. 창을 닫아도 처리 페이지 링크로 다시 들어오면 이어서 볼 수 있어요."],
  [
    "다른 사람 얼굴이 나와도 괜찮나요?",
    "주인공이 아닌 얼굴과 자동차 번호판은 기본으로 흐리게 가려져요. 원하면 끌 수도 있어요. 번호판은 놓칠 수 있으니 공유 전에 확인해 주세요.",
  ],
  [
    "올린 영상은 언제 지워지나요?",
    <>올린 영상과 만든 영상은 저장한 날부터 14일 뒤 자동으로 지워져요. 탈퇴하면 그 전이라도 원본과 결과 영상을 바로 지워요. 자세한 건 {PRIVACY}에 있어요.</>,
  ],
  [
    "내 영상을 AI 학습에 쓰나요?",
    "올릴 때 \"AI 개선에 쓰기\"에 동의한 영상만 써요. 기본은 꺼져 있고, 동의하지 않아도 똑같이 쓸 수 있어요. 결과 화면에서 언제든 끌 수 있어요.",
  ],
  [
    "첫 화면 예시 영상은 어디서 왔나요?",
    "숏폼 예시는 CC BY 라이선스 영상으로 CutPick이 만든 결과물이에요. 원작자와 라이선스는 맨 아래 영상 출처에 적었어요. 홍보 영상 예시의 라떼는 AI로 만든 가상 상품이에요.",
  ],
];

const half = Math.ceil(QA.length / 2);

function Item({ q, a }: { q: string; a: ReactNode }) {
  return (
    <details className="group border-b border-line">
      <summary className="flex min-h-16 cursor-pointer list-none items-center justify-between gap-4 py-4 text-[16px] font-bold tracking-[-0.01em] text-fg md:text-[17px] [&::-webkit-details-marker]:hidden">
        {q}
        <span aria-hidden="true" className="relative size-4 flex-none text-fg-muted">
          <span className="absolute inset-x-0 top-1/2 h-0.5 -translate-y-1/2 rounded-full bg-current" />
          <span className="absolute inset-y-0 left-1/2 w-0.5 -translate-x-1/2 rounded-full bg-current transition-transform duration-200 ease-[cubic-bezier(0.23,1,0.32,1)] group-open:scale-y-0" />
        </span>
      </summary>
      <p className="m-0 max-w-[38em] pb-5 text-[15px] leading-[1.75] text-fg-muted">{a}</p>
    </details>
  );
}

export function HomeFaq() {
  return (
    <section aria-labelledby="faq-title" className="pb-24 md:pb-32">
      <div className={`${WRAP} grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,2.2fr)] lg:gap-16`}>
        <h2 id="faq-title" className="m-0 font-display text-display-section text-ink">
          자주 묻는
          <br className="hidden lg:inline" /> 질문
        </h2>
        <div className="grid gap-x-10 md:grid-cols-2">
          {[QA.slice(0, half), QA.slice(half)].map((col, i) => (
            <div key={i} className={`flex flex-col border-t border-line ${i ? "max-md:border-t-0" : ""}`}>
              {col.map(([q, a]) => (
                <Item key={q} q={q} a={a} />
              ))}
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
