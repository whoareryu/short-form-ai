import type { ReactNode } from "react";
import { AppHeader } from "@/components/AppHeader";
import { CONTACT_EMAIL, OPERATOR } from "@/lib/brand";

const H2 = "m-0 font-head text-[20px] leading-[1.3] tracking-[-0.02em]";
const H3 = "m-0 text-base font-semibold";
const P = "m-0 text-base leading-[1.7] text-fg-muted [text-wrap:pretty]";
const UL = "m-0 flex list-disc flex-col gap-1.5 pl-5 text-base leading-[1.7] text-fg-muted";

/** 운영자가 확인해 채워야 하는 자리. 법률 검토 전 초안이라 눈에 띄게 둔다. */
function Todo({ children }: { children: ReactNode }) {
  return <mark className="rounded-sm bg-danger-soft px-1 font-semibold text-danger">[{children}]</mark>;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className={H2}>{title}</h2>
      {children}
    </section>
  );
}

const mail = (
  <a href={`mailto:${CONTACT_EMAIL}`} className="text-fg underline underline-offset-[3px]">
    {CONTACT_EMAIL}
  </a>
);

type Transfer = { to: string; what: ReactNode[]; why: string; where: ReactNode; keep: ReactNode };

// 근거: docs/review-verification/privacy-policy.md(코드에서 확인한 사실과 파일 위치)
const TRANSFERS: Transfer[] = [
  {
    to: "Cloudflare, Inc. (R2 저장소)",
    what: [
      "올린 원본 영상(영상 속 사람의 얼굴·목소리 포함)과 사진",
      "영상 속 인물 대표 얼굴 사진(썸네일), 얼굴 위치 기록, 받아쓰기 결과",
      "만든 숏폼·홍보 영상",
      "DB 백업(회원 정보와 프로젝트 기록 포함)",
    ],
    why: "파일 보관과 전달",
    where: <Todo>R2 버킷 저장 위치 확인 필요</Todo>,
    keep: "영상·사진·분석 파일은 저장한 날부터 14일, DB 백업은 30일",
  },
  {
    to: "Cloudflare, Inc. (Cloudflare Tunnel)",
    what: ["화면과 서버가 주고받는 모든 요청(로그인 쿠키, 닉네임, 프로젝트 정보 등)이 이곳을 거쳐 서버로 가요"],
    why: "서버 연결 전달",
    where: <Todo>국가 확인 필요</Todo>,
    keep: <Todo>Cloudflare 처리 기록 보관 기간 확인 필요</Todo>,
  },
  {
    to: "Anthropic, PBC (Claude API)",
    what: [
      "말이 있는 영상: 받아쓰기한 자막 문장과 그 시각(숏폼 구간 나누기)",
      "말이 없거나 적은 영상: 후보 장면의 대표 화면 이미지. 얼굴이 담길 수 있어요(장면 고르기)",
      <>
        사진 홍보 영상의 사진과 홍보 요청문은 운영자 장비의 AI로 처리해 보내지 않아요.{" "}
        <Todo>운영 설정(CUTPICK_LLM_ROUTE) 확인 필요</Todo>
      </>,
    ],
    why: "숏폼 구간 나누기와 장면 고르기",
    where: "미국",
    keep: <Todo>Anthropic API 데이터 보관 기간 확인 필요</Todo>,
  },
  {
    to: "Vercel Inc.",
    what: [
      "화면 파일을 받을 때 브라우저가 보내는 요청 정보(IP 주소 등). 회원 정보·영상은 Vercel을 거치지 않아요(브라우저가 서버와 R2에 바로 보내요)",
    ],
    why: "화면(웹 페이지) 전달",
    where: <Todo>국가 확인 필요</Todo>,
    keep: <Todo>Vercel 접속 기록 보관 기간 확인 필요</Todo>,
  },
  {
    to: "Google LLC, (주)카카오",
    what: ["로그인할 때 계정 식별값, 이름(카카오는 프로필 닉네임), 확인된 이메일을 받아요"],
    why: "로그인",
    where: "Google: 미국, 카카오: 대한민국",
    keep: "각 회사 정책에 따름",
  },
];

/** /privacy: 개인정보처리방침(법률 검토 전 초안). 로그인 없이 볼 수 있다. */
export function PrivacyScreen() {
  return (
    <>
      <AppHeader />
      <main id="main" className="mx-auto flex w-full max-w-[760px] flex-col gap-8 px-5 py-10 md:px-10 md:py-16">
        <h1 className="m-0 font-head text-[32px] leading-[1.12] tracking-[-0.04em] md:text-[44px]">CutPick 개인정보처리방침</h1>
        <p className={P}>
          {OPERATOR}(이하 &quot;운영자&quot;)는 CutPick을 운영하면서 개인정보 보호법에 따라 이용자의 개인정보를 아래와 같이 처리해요.
        </p>

        <Section title="1. 처리 목적">
          <ul className={UL}>
            <li>회원 확인과 로그인 유지</li>
            <li>올린 영상·사진으로 숏폼과 홍보 영상 만들기(얼굴 찾기·가리기, 받아쓰기, 편집)</li>
            <li>이용 한도 적용과 서비스 운영 지표(가입·프로젝트 수, 처리 시간, 실패 까닭) 확인</li>
            <li>장애 대응과 복구를 위한 백업</li>
          </ul>
        </Section>

        <Section title="2. 처리 항목">
          <h3 className={H3}>로그인(필수)</h3>
          <ul className={UL}>
            <li>구글 또는 카카오 계정 식별값, 이름(카카오는 프로필 닉네임)</li>
            <li>이메일(구글·카카오가 확인한 이메일일 때만)</li>
            <li>CutPick에서 정한 닉네임, 가입 시각, 마지막 로그인 시각</li>
          </ul>
          <p className={P}>
            지금은 초대한 이메일만 쓸 수 있어요. 초대 목록에 없는 계정은 로그인을 거절하고 정보를 저장하지 않아요.
          </p>
          <h3 className={H3}>영상 프로젝트</h3>
          <ul className={UL}>
            <li>원본 영상(영상 속 사람의 얼굴과 목소리 포함), 파일 이름·형식·크기</li>
            <li>영상 속 인물 대표 얼굴 사진(썸네일)과 얼굴 위치 기록, 받아쓰기 자막(고친 문장 포함)</li>
            <li>고른 주인공, 얼굴 흐림·화면 맞춤 설정, 첫 문구(훅), 끝 카드에 적은 채널 이름·영상 주소(선택)</li>
            <li>만든 숏폼 영상</li>
          </ul>
          <h3 className={H3}>사진 홍보 영상 프로젝트</h3>
          <ul className={UL}>
            <li>올린 사진 1~5장(이름·형식·크기 포함), 홍보 요청문, 만든 홍보 영상</li>
          </ul>
          <h3 className={H3}>이용하면서 생기는 정보</h3>
          <ul className={UL}>
            <li>
              로그인 쿠키 <code>cutpick_session</code>(30일). 브라우저에는 무작위 값만 두고, 서버에는 그 값의 해시만 저장해요
            </li>
            <li>
              로그인하는 동안만 쓰는 쿠키 <code>cutpick_oauth_state</code>, <code>cutpick_oauth_next</code>(10분)
            </li>
            <li>화면 밝기 선택과 소개 영상을 봤는지 여부(브라우저 저장소에만 두고 서버로 보내지 않아요)</li>
            <li>
              서버 접속 기록: <Todo>서버 로그 보관 여부와 기간 확인 필요</Todo>
            </li>
          </ul>
          <p className={P}>
            같은 사람을 묶으려고 얼굴 특징값을 계산하지만 처리하는 동안 메모리에서만 쓰고 저장하지 않아요. 받아쓰기, 얼굴 찾기, AI
            음성 만들기는 운영자 장비에서 돌리고 외부로 보내지 않아요. 분석·광고용 쿠키나 추적 도구는 쓰지 않아요.
          </p>
        </Section>

        <Section title="3. 보유·이용 기간">
          <ul className={UL}>
            <li>올린 영상·사진, 인물 썸네일, 분석 파일, 만든 영상: 저장한 날부터 14일 뒤 저장소 규칙으로 자동 삭제</li>
            <li>
              회원 정보와 프로젝트 기록(파일 이름, 받아쓰기 자막, 홍보 요청문, 설정): 지금은 자동 삭제가 없어 삭제를 요청할 때까지
              보관해요. <Todo>보유 기간 정책 확정 필요</Todo>
            </li>
            <li>
              로그인 세션: 로그인한 날부터 30일 동안 쓸 수 있고, 로그아웃하면 서버 기록을 바로 지워요. 기간이 끝난 세션 기록은 아직
              자동으로 지우지 않아요
            </li>
            <li>DB 백업: 매일 만들고 운영자 장비에 최근 14개, R2 저장소에 30일 보관</li>
            <li>
              관리자 열람 기록: 2년 <Todo>법률 확인 필요</Todo>
            </li>
          </ul>
        </Section>

        <Section title="4. 처리 위탁과 국외 이전">
          <p className={P}>
            서비스를 쓰는 동안 아래 회사로 네트워크를 통해 보내요. <Todo>각 회사 연락처와 위탁 계약, 국외 이전 동의 방식 확인 필요</Todo>
          </p>
          {TRANSFERS.map((t) => (
            <div key={t.to} className="flex flex-col gap-2 rounded-sm border border-line bg-surface p-4">
              <h3 className={H3}>{t.to}</h3>
              <ul className={UL}>
                {t.what.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
              <p className={P}>
                목적: {t.why} · 국가: {t.where} · 보관: {t.keep}
              </p>
            </div>
          ))}
          <p className={P}>
            화면 글꼴(Pretendard)은 jsDelivr CDN에서 받아요. 이때 브라우저가 IP 주소 등 요청 정보를 그 CDN에 보내요. 장애 알림을 받을
            때 오류 기록의 끝부분을 알림 서비스로 보낼 수 있어요. <Todo>쓰는 알림 서비스 확인 필요</Todo>
          </p>
        </Section>

        <Section title="5. 파기 절차와 방법">
          <ul className={UL}>
            <li>영상·사진·분석 파일: 보관 기간이 끝나면 저장소 규칙이 자동으로 지워요</li>
            <li>회원 정보와 프로젝트 기록: 삭제 요청을 받으면 운영자가 DB에서 지워요</li>
            <li>DB 백업: 보관 기간이 지난 백업부터 차례로 지워요. 그래서 지운 정보도 백업에 최대 30일 남을 수 있어요</li>
          </ul>
        </Section>

        <Section title="6. 정보주체의 권리와 행사 방법">
          <p className={P}>
            이용자는 언제든 자기 개인정보의 열람, 정정, 삭제, 처리 정지를 요청할 수 있어요. 지금은 화면에 회원 탈퇴와 프로젝트 삭제
            기능이 없어요. {mail}로 요청하면 10일 안에 처리하고 결과를 알려 드려요.
          </p>
          <p className={P}>
            <Todo>만 14세 미만 가입 제한 여부 확인 필요</Todo>
          </p>
        </Section>

        <Section title="7. 안전성 확보 조치">
          <ul className={UL}>
            <li>로그인 쿠키는 스크립트가 읽을 수 없게(HttpOnly) 두고, 운영 서버에서는 HTTPS로만 보내요</li>
            <li>프로젝트는 만든 사람만 볼 수 있어요</li>
            <li>파일 주소는 시간 제한이 있어요(올리기 30분, 받기 1시간)</li>
            <li>영상을 처리하는 장비는 DB에 직접 붙지 않고, 전용 토큰으로 정해진 서버 기능만 써요</li>
            <li>
              관리자는 지정한 이메일 계정만이고, 관리자 화면에서 이메일은 가려서 보여요. 원문 이메일을 볼 때마다 누가 언제 봤는지
              기록이 남아요. 관리자도 받아쓰기·요청문·영상은 화면에서 볼 수 없어요
            </li>
            <li>
              <Todo>내부 관리계획, 접근 권한 관리, 접속 기록 보관 등 관리적 조치 확인 필요</Todo>
            </li>
          </ul>
        </Section>

        <Section title="8. 개인정보 보호책임자">
          <ul className={UL}>
            <li>이름: {OPERATOR}</li>
            <li>연락처: {mail}</li>
          </ul>
        </Section>

        <Section title="9. 권익 침해 구제">
          <ul className={UL}>
            <li>개인정보침해 신고센터: privacy.kisa.or.kr, 국번 없이 118</li>
            <li>개인정보 분쟁조정위원회: www.kopico.go.kr, 1833-6972</li>
          </ul>
        </Section>

        <Section title="10. 시행일">
          <p className={P}>
            <Todo>시행일</Todo>
          </p>
        </Section>
      </main>
    </>
  );
}
