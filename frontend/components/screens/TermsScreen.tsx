import Link from "next/link";
import { AppHeader } from "@/components/AppHeader";
import { CONTACT_EMAIL, OPERATOR } from "@/lib/brand";
import { SiteFooter } from "@/components/landing/SiteFooter";

const BANS = [
  "어느 나라든, 어느 단계의 법이나 규정이든 어기는 방식으로 쓰는 것",
  "미성년자를 이용하거나 해치는 것, 또는 그렇게 하려고 시도하는 것",
  "남을 해칠 목적으로, 거짓임이 확인되는 정보나 콘텐츠를 만들거나 퍼뜨리는 것",
  "개인을 해치는 데 쓰일 수 있는 개인 식별 정보를 만들거나 퍼뜨리는 것",
  "정보나 콘텐츠(이미지, 코드, 게시글, 기사 등)를 만들거나 퍼뜨리면서, 어떤 맥락에서든 기계가 만든 것임을 분명하고 알아볼 수 있게 밝히지 않는 것",
  "남을 명예훼손하거나 깎아내리거나 괴롭히는 것",
  "동의 없이 남을 흉내 내거나(딥페이크 등) 흉내 내려고 시도하는 것",
  "개인의 법적 권리에 불리한 영향을 주거나 구속력 있는 의무를 만들거나 바꾸는, 완전 자동 결정에 쓰는 것",
  "온라인·오프라인의 사회적 행동이나 알려졌거나 예측된 개인·성격 특성을 이유로, 개인이나 집단을 차별하거나 해치려는 목적 또는 그런 결과를 낳는 쓰임",
  "나이, 사회적·신체적·정신적 특성에 따른 특정 집단의 약점을 이용해, 그 집단 사람의 행동을 크게 왜곡하고 본인이나 다른 사람에게 신체적·심리적 해를 입히거나 입힐 가능성이 있게 하는 것",
  "법으로 보호받는 특성이나 범주를 이유로 개인이나 집단을 차별하려는 목적 또는 그런 결과를 낳는 쓰임",
  "의료 조언을 하거나 의료 결과를 해석해 주는 것",
  "사법 행정, 법 집행, 이민·난민 절차에 쓸 정보를 만들거나 퍼뜨리는 것(예: 문서 속 주장 사이의 인과관계를 끌어내거나 글을 분석해 어떤 사람이 사기나 범죄를 저지를 것이라고 예측하기, 무차별적이거나 임의로 대상을 골라 쓰기)",
  "영상의 \"AI 음성\" 표시를 지우거나 가리는 것, 사람 목소리인 것처럼 속이는 것",
];

const H2 = "m-0 font-head text-[20px] leading-[1.3] tracking-[-0.02em]";
const P = "m-0 text-base leading-[1.7] text-fg-muted [text-wrap:pretty]";

/** /terms: 이용 약관. 로그인 없이 볼 수 있다. */
export function TermsScreen() {
  return (
    <>
      <AppHeader />
      <main id="main" className="mx-auto flex w-full max-w-[760px] flex-col gap-8 px-5 py-10 md:px-10 md:py-16">
        <h1 className="m-0 font-head text-title-work">CutPick 이용 약관</h1>
        <section className="flex flex-col gap-3">
          <h2 className={H2}>1. 서비스</h2>
          <p className={P}>CutPick은 긴 영상에서 숏폼을 골라 편집해 주고, 사진으로 홍보 영상을 만들어 주는 서비스예요.</p>
          <p className={P}>
            개인정보는{" "}
            <Link href="/privacy" className="text-fg underline underline-offset-[3px]">
              개인정보처리방침
            </Link>
            에 따라 처리해요. 문의: {OPERATOR},{" "}
            <a href={`mailto:${CONTACT_EMAIL}`} className="text-fg underline underline-offset-[3px]">
              {CONTACT_EMAIL}
            </a>
          </p>
        </section>
        <section className="flex flex-col gap-3">
          <h2 className={H2}>2. AI 음성 안내</h2>
          <p className={P}>
            사진 홍보 영상의 음성은 Alibaba Qwen의 Qwen3-TTS 모델(Apache-2.0)로 만든 AI 음성이에요. 이 모델을 쓸 수 없을 때는 Supertone의
            Supertonic 모델(Open RAIL-M)로 대신 만들어요. 영상에는 &quot;AI 음성&quot; 표시가 들어가요.
            이 표시를 지우거나 사람 목소리인 것처럼 속이지 않아요.
          </p>
        </section>
        <section className="flex flex-col gap-3">
          <h2 className={H2}>3. 금지하는 사용</h2>
          <p className={P}>CutPick을 쓰는 사람은 AI 음성이 들어간 영상을 만들거나 쓸 때 다음을 하지 않아야 해요.</p>
          <ul className="m-0 flex list-disc flex-col gap-1.5 pl-5 text-base leading-[1.7] text-fg-muted">
            {BANS.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        </section>
        <section className="flex flex-col gap-3">
          <h2 className={H2}>4. 어겼을 때</h2>
          <p className={P}>약관을 어기면 이용을 막을 수 있어요.</p>
        </section>
        <section className="flex flex-col gap-3">
          <h2 className={H2}>5. 시행일</h2>
          <p className={P}>2026-12-10</p>
          <p className={P}>2026-12-20: AI 음성 모델 표기를 Qwen3-TTS(기본)와 Supertonic(대체)으로 바꿨어요.</p>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
