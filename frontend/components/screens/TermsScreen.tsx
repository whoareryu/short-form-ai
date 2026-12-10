import { AppHeader } from "@/components/AppHeader";

const BANS = [
  "법을 어기는 목적으로 쓰는 것",
  "미성년자를 해치는 것",
  "남을 해칠 목적으로 허위 정보를 만드는 것",
  "남을 해칠 수 있는 개인정보를 쓰는 것",
  "기계가 만든 것임을 밝히지 않고 퍼뜨리는 것",
  "명예훼손, 비방, 괴롭힘",
  "동의 없이 남을 흉내 내는 것",
  "사람의 권리에 불리한 완전 자동 결정",
  "차별",
  "약점을 이용해 행동을 왜곡하는 것",
];

const H2 = "m-0 font-head text-[20px] leading-[1.3] tracking-[-0.02em]";
const P = "m-0 text-base leading-[1.7] text-fg-muted [text-wrap:pretty]";

/** /terms: 이용 약관. 로그인 없이 볼 수 있다. */
export function TermsScreen() {
  return (
    <>
      <AppHeader />
      <main id="main" className="mx-auto flex w-full max-w-[760px] flex-col gap-8 px-5 py-10 md:px-10 md:py-16">
        <h1 className="m-0 font-head text-[32px] leading-[1.12] tracking-[-0.04em] md:text-[44px]">CutPick 이용 약관</h1>
        <section className="flex flex-col gap-3">
          <h2 className={H2}>1. 서비스</h2>
          <p className={P}>CutPick은 긴 영상에서 숏폼을 골라 편집해 주고, 사진으로 홍보 영상을 만들어 주는 서비스예요.</p>
        </section>
        <section className="flex flex-col gap-3">
          <h2 className={H2}>2. AI 음성 안내</h2>
          <p className={P}>
            사진 홍보 영상의 음성은 Supertone의 Supertonic 모델(Open RAIL-M)로 만든 AI 음성이고, 영상에 &quot;AI 음성&quot; 표시가 들어가요.
            이 표시를 지우거나 사람 목소리인 것처럼 속이지 않아요.
          </p>
        </section>
        <section className="flex flex-col gap-3">
          <h2 className={H2}>3. 금지하는 사용</h2>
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
        </section>
      </main>
    </>
  );
}
