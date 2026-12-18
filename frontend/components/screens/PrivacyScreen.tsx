import type { ReactNode } from "react";
import { AppHeader } from "@/components/AppHeader";
import { CONTACT_EMAIL, OPERATOR } from "@/lib/brand";

const H2 = "m-0 font-head text-[20px] leading-[1.3] tracking-[-0.02em]";
const H3 = "m-0 text-base font-semibold";
const P = "m-0 text-base leading-[1.7] text-fg-muted [text-wrap:pretty]";
const UL = "m-0 flex list-disc flex-col gap-1.5 pl-5 text-base leading-[1.7] text-fg-muted";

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

type Transfer = {
  to: string;
  contact: string;
  what: ReactNode[];
  why: string;
  where: ReactNode;
  when: string;
  keep: ReactNode;
};

const SEND_ON_USE = "서비스를 쓸 때마다 네트워크로 보내요";

// 근거: docs/review-verification/privacy-policy.md(코드에서 확인한 사실, 각 회사 공개 문서)
const TRANSFERS: Transfer[] = [
  {
    to: "Cloudflare, Inc. (R2 저장소)",
    contact: "privacyquestions@cloudflare.com",
    what: [
      "올린 원본 영상, 여행일지·브이로그 영상 클립(영상 속 사람의 얼굴·목소리 포함)과 사진",
      "영상 속 인물 대표 얼굴 사진(썸네일), 얼굴·번호판 위치 기록, 받아쓰기 결과",
      "만든 숏폼·홍보 영상·여행 영상·브이로그",
      "여행일지·브이로그: 사진·영상 클립마다 찍은 날짜·시각과 도시 이름 기록(좌표 없음)",
      "DB 백업(회원 정보와 프로젝트 기록 포함)",
    ],
    why: "파일 보관과 전달",
    where: "아시아·태평양 지역(Cloudflare R2 APAC 위치, 구체적인 국가는 Cloudflare가 공개하지 않아요)",
    when: "파일을 올리거나 만들 때, 백업은 매일 네트워크로 보내요",
    keep: "영상·사진·분석 파일은 저장한 날부터 14일, DB 백업은 30일",
  },
  {
    to: "Cloudflare, Inc. (Cloudflare Tunnel)",
    contact: "privacyquestions@cloudflare.com",
    what: [
      "화면과 서버가 주고받는 모든 요청(로그인 쿠키, 닉네임, 프로젝트 정보 등)이 이곳을 거쳐 서버로 가요",
      "이때 IP 주소 등 접속 정보가 Cloudflare에 전달돼요",
    ],
    why: "서버 연결 전달",
    where: "주로 미국과 유럽경제지역(EEA)",
    when: SEND_ON_USE,
    keep: "Cloudflare 정책에 따름",
  },
  {
    to: "Anthropic, PBC (Claude API)",
    contact: "privacy@anthropic.com",
    what: [
      "말이 있는 영상: 받아쓰기한 자막 문장과 그 시각(숏폼 구간 나누기)",
      "말이 없거나 적은 영상: 후보 장면의 대표 화면 이미지. 얼굴이 담길 수 있어요(장면 고르기)",
      "운영 설정에 따라 다른 단계의 입력도 보낼 수 있어요: 사진 홍보 영상의 사진(줄인 사본)과 홍보 요청문, 여행일지의 사진(위치 정보를 지운 줄인 사본. 얼굴 흐리기를 켜면 흐린 사본)과 메모·찍은 날짜·도시 이름, 영상 클립이 든 여행일지·브이로그의 장면 대표 화면(줄인 새 사본. 얼굴 흐리기를 켜면 흐린 사본)과 메모·찍은 날짜·시간대·도시 이름·장면에 말소리가 있는지 여부(예/아니요). 소리와 받아쓰기는 보내지 않아요, 말이 있는 영상인지 판단·분위기 판단·스티커 고르기에 쓰는 자막 문장",
    ],
    why: "숏폼 구간 나누기와 장면 고르기 등 영상 분석",
    where: "미국에 저장해요. 처리는 미국·유럽·아시아·호주 일부 지역에서 이뤄질 수 있어요",
    when: "영상 분석을 요청할 때 네트워크로 보내요",
    keep: "Anthropic은 받은 입력·출력을 학습에 쓰지 않고 받은 뒤 30일 안에 자동 삭제해요(이용정책 위반 조사 때는 최대 2년)",
  },
  {
    to: "Vercel Inc.",
    contact: "privacy@vercel.com",
    what: [
      "화면 파일을 받을 때 브라우저가 보내는 요청 정보(IP 주소, 브라우저 정보, 요청 경로). 회원 정보·영상은 Vercel을 거치지 않아요(브라우저가 서버와 R2에 바로 보내요)",
    ],
    why: "화면(웹 페이지) 전달",
    where: "미국(화면 서버 기본 지역). 정적 파일은 접속한 곳에서 가장 가까운 Vercel 전송 지점에서 받아요",
    when: "화면에 접속할 때마다 네트워크로 보내요",
    keep: "Vercel 정책에 따름",
  },
  {
    to: "Volentio JSD Limited (jsDelivr)",
    contact: "legal@jsdelivr.com",
    what: ["화면 글꼴(Pretendard)을 받을 때 브라우저가 보내는 IP 주소, 브라우저 정보, 리퍼러(접속한 사이트 도메인), 요청 주소"],
    why: "화면 글꼴 전달",
    where: "영국(회사 소재지)",
    when: "화면에 접속할 때 네트워크로 보내요",
    keep: "jsDelivr 정책에 따름",
  },
  {
    to: "Google LLC, (주)카카오",
    contact: "각 회사 개인정보처리방침의 문의처",
    what: ["로그인할 때 계정 식별값, 이름(카카오는 프로필 닉네임), 확인된 이메일을 받아요"],
    why: "로그인",
    where: "Google: 미국, 카카오: 대한민국",
    when: "로그인할 때 네트워크로 주고받아요",
    keep: "각 회사 정책에 따름",
  },
];

/** /privacy: 개인정보처리방침(법률 검토 전 초안). 로그인 없이 볼 수 있다. */
export function PrivacyScreen() {
  return (
    <>
      <AppHeader />
      <main id="main" className="mx-auto flex w-full max-w-[760px] flex-col gap-8 px-5 py-10 md:px-10 md:py-16">
        <h1 className="m-0 font-head text-title-work">CutPick 개인정보처리방침</h1>
        <p className={P}>
          {OPERATOR}(이하 &quot;운영자&quot;)는 CutPick을 운영하면서 개인정보 보호법에 따라 이용자의 개인정보를 아래와 같이 처리해요.
        </p>

        <Section title="1. 처리 목적">
          <ul className={UL}>
            <li>회원 확인과 로그인 유지</li>
            <li>올린 영상·사진으로 숏폼, 홍보 영상, 여행일지, 브이로그 만들기(얼굴 찾기·가리기, 받아쓰기, 편집, 글쓰기)</li>
            <li>이용 한도 적용과 서비스 운영 지표(가입·프로젝트 수, 처리 시간, 실패 까닭) 확인</li>
            <li>장애 대응과 복구를 위한 백업</li>
            <li>부정 이용 방지, 보안 사고 확인, 서비스 개선(방문 통계)</li>
            <li>서비스 개선: 숏폼 평가·메모와 다운로드 기록으로 편집 품질을 확인해요</li>
            <li>AI 개선(평가 세트·학습): AI 개선에 동의한 프로젝트의 영상과 평가만 써요(2절 &quot;AI 개선 동의&quot;)</li>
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
            구글이나 카카오 계정이면 누구나 가입할 수 있어요. 운영자가 잠시 이용할 수 있는 계정을 정해 둘 때는 그 밖의 계정은
            로그인을 거절하고 회원 정보를 저장하지 않아요. 다만 같은 시도가 되풀이되는지 보려고 입력된 이메일의 가린 값과 되돌릴
            수 없게 바꾼 값을 서비스 이용 기록에 남겨요.
          </p>
          <h3 className={H3}>영상 프로젝트</h3>
          <ul className={UL}>
            <li>원본 영상(영상 속 사람의 얼굴과 목소리 포함), 파일 이름·형식·크기</li>
            <li>영상 속 인물 대표 얼굴 사진(썸네일)과 얼굴·번호판 위치 기록, 받아쓰기 자막(고친 문장 포함)</li>
            <li>고른 주인공, 얼굴 흐림·화면 맞춤 설정, 첫 문구(훅), 끝 카드에 적은 채널 이름·영상 주소(선택)</li>
            <li>만든 숏폼 영상</li>
          </ul>
          <h3 className={H3}>사진 홍보 영상 프로젝트</h3>
          <ul className={UL}>
            <li>올린 사진 1~5장(이름·형식·크기 포함), 홍보 요청문, 만든 홍보 영상</li>
          </ul>
          <h3 className={H3}>여행일지 프로젝트</h3>
          <ul className={UL}>
            <li>올린 사진 3~20장(이름·형식·크기 포함), 메모, 위치 보여 주기·얼굴 흐리기 설정, 만든 여행 영상과 글(일기)</li>
            <li>사진마다 찍은 날짜·시각, 위치 보여 주기를 켰을 때는 도시 이름도</li>
          </ul>
          <h3 className={H3}>영상 클립이 든 여행일지·브이로그 프로젝트</h3>
          <ul className={UL}>
            <li>
              올린 사진·영상 클립 3~20개(이름·형식·크기, 클립은 길이도), 메모(브이로그는 선택), 위치 보여 주기·얼굴 흐리기 설정,
              만든 영상과 글(일기)
            </li>
            <li>사진·클립마다 찍은 날짜·시각, 위치 보여 주기를 켰을 때는 도시 이름도(브이로그는 위치 보여 주기가 기본으로 꺼져 있어요)</li>
            <li>
              말소리가 있는 장면은 원래 소리를 살려 넣어요. 그래서 결과 영상에 함께 찍힌 다른 사람의 목소리가 남을 수 있어요. 공유 전에
              꼭 확인해 주세요. 소리를 받아쓰거나 AI에 보내지는 않고, 장면에 말소리가 있는지 여부(예/아니요)만 AI에 보내요.
            </li>
            <li>처리 중에 만든 중간 결과(얼굴·번호판을 흐린 장면 영상, 찍은 날짜·도시 이름 목록)도 저장소에 두고, 저장한 날부터 14일 뒤 자동으로 지워져요</li>
          </ul>
          <p className={P}>
            사진 속 위치 정보(GPS 좌표)는 운영자 장비 안에서 도시 이름을 찾는 데만 써요. DB, 만든 영상과 글, AI에 보내는 내용, 서버
            기록에는 좌표를 남기지 않아요. 다만 올린 원본 사진은 처리하기 전, 업로드가 끝나지 않았을 때, 처리가 실패했을 때 위치 정보를
            담은 채 저장소에 남을 수 있고, 다른 파일처럼 저장한 날부터 14일 뒤 자동으로 지워져요. 처리를 마치면 원본 사진은
            위치·촬영 정보(EXIF)를 지운 사본으로 바꿔 둬요. 위치 보여 주기를 끄면 도시 이름도 쓰지 않아요. 아이폰에서 웹으로 올리면
            사진에 위치가 빠져 있을 수 있어요. 함께 간 사람의 이름은 글에 쓰지 않도록 해요.
          </p>
          <p className={P}>
            영상 클립에 담긴 위치·촬영 정보도 같아요. 위치는 운영자 장비 안에서만 도시 이름으로 바꾸고 DB, 만든 영상과 글, AI에 보내는
            내용, 서버 기록 어디에도 좌표를 남기지 않아요. 올린 원본 클립은 사진과 같이 처리 전·업로드 미완료·처리 실패 때는 위치 정보를
            담은 채 남을 수 있고 저장한 날부터 14일 뒤 자동으로 지워져요. 처리를 마치면 원본 클립은 위치·촬영 정보를 지운 사본으로 바꿔
            둬요.
          </p>
          <p className={P}>
            도시 이름은{" "}
            <a href="https://www.geonames.org/" className="text-fg underline underline-offset-[3px]">
              GeoNames
            </a>
            의 도시 자료(
            <a href="https://creativecommons.org/licenses/by/4.0/deed.ko" className="text-fg underline underline-offset-[3px]">
              CC BY 4.0
            </a>
            )를 운영자 장비에 내려받아 찾아요. 좌표를 GeoNames나 다른 지도 서비스로 보내지 않아요.
          </p>
          <h3 className={H3}>숏폼 평가와 다운로드 기록</h3>
          <ul className={UL}>
            <li>숏폼마다 남긴 평가(좋아요·아쉬워요), 고른 아쉬운 이유, 메모(선택, 300자), 평가를 남기거나 고친 시각</li>
            <li>숏폼마다 다운로드를 누른 횟수와 처음·마지막으로 누른 시각(누를 때 자동으로 남아요)</li>
          </ul>
          <p className={P}>
            평가와 다운로드 기록은 프로젝트 기록에 붙어 있어 회원 번호로 누가 남겼는지 알 수 있어요. 평가 메모는 관리자가 원문으로 볼
            수 있으니 개인정보를 적지 말아 주세요. 평가는 남기지 않아도 되고, 남긴 평가는 결과 화면에서 지울 수 있어요.
          </p>
          <h3 className={H3}>AI 개선 동의(선택)</h3>
          <ul className={UL}>
            <li>영상을 올릴 때 &quot;내 영상과 평가를 CutPick AI 개선에 쓰는 데 동의해요&quot;를 고를 수 있어요. 기본은 꺼져 있어요</li>
            <li>동의 여부, 마지막으로 동의한 시각, 철회한 시각을 프로젝트마다 저장해요</li>
            <li>
              동의한 프로젝트의 영상(영상 속 얼굴·목소리 포함)과 평가만 AI 편집 품질을 시험하는 평가 세트와 학습에 써요. 동의하지 않은
              프로젝트는 쓰지 않아요
            </li>
            <li>동의하지 않아도 서비스를 똑같이 쓸 수 있어요. 동의해도 영상 보관 기간(14일)은 같아요</li>
            <li>
              언제든 철회할 수 있어요. 결과 화면의 &quot;AI 개선에 쓰기&quot;를 끄거나 {mail}로 알려 주세요. 끄면 그 뒤로는 그
              프로젝트를 AI 개선에 쓰지 않아요
            </li>
            <li>철회하면 그 뒤로는 쓰지 않고, 평가용으로 따로 보관한 사본이 있으면 지워요</li>
          </ul>
          <h3 className={H3}>이용하면서 생기는 정보</h3>
          <ul className={UL}>
            <li>
              로그인 쿠키 <code>cutpick_session</code>(30일). 브라우저에는 무작위 값만 두고, 서버에는 그 값의 해시만 저장해요
            </li>
            <li>
              로그인하는 동안만 쓰는 쿠키 <code>cutpick_oauth_state</code>, <code>cutpick_oauth_next</code>(10분)
            </li>
            <li>소개 영상을 봤는지 여부(브라우저 저장소에만 두고 서버로 보내지 않아요)</li>
            <li>
              서버 오류 기록: 장애가 났을 때의 오류 내용. 장애 대응을 위해 자동으로 생겨요. 요청마다 남는 서버 접속 기록은 남기지
              않아요
            </li>
            <li>
              서비스 이용 기록(운영자 DB에 저장): 접속 시각, 요청 경로(쿼리 제외), 응답 결과, 처리 시간, 브라우저 정보(User-Agent 앞
              200자), 국가(Cloudflare가 알려 준 값), 접속 IP의 앞부분(IPv4는 앞 3자리 묶음, IPv6는 앞 48비트)과 열쇠를 써서
              되돌릴 수 없게 바꾼 값, 로그인한 경우 회원 번호. 원래 IP는 저장하지 않아요
            </li>
            <li>화면 방문 기록: 연 페이지의 경로와 들어온 사이트 주소(도메인만). 위 서비스 이용 기록에 함께 남겨요</li>
          </ul>
          <p className={P}>
            같은 사람을 묶으려고 얼굴 특징값을 계산하지만 처리하는 동안 메모리에서만 쓰고 저장하지 않아요. 받아쓰기, 얼굴 찾기, AI
            음성 만들기는 운영자 장비에서 돌리고 외부로 보내지 않아요. 분석·광고용 쿠키나 추적 도구는 쓰지 않아요. 화면 방문 기록도 쿠키나 외부 분석 도구 없이 운영자 DB에만
            남겨요.
          </p>
        </Section>

        <Section title="3. 보유·이용 기간">
          <ul className={UL}>
            <li>올린 영상·사진, 인물 썸네일, 분석 파일, 흐린 장면 영상 같은 중간 결과, 만든 영상: 저장한 날부터 14일 뒤 저장소 규칙으로 자동 삭제</li>
            <li>
              회원 정보와 프로젝트 기록(파일 이름, 받아쓰기 자막, 홍보 요청문, 설정): 삭제를 요청할 때까지 보관해요. 요청하면 지체 없이
              지워요(6절)
            </li>
            <li>
              로그인 세션: 로그인한 날부터 30일 동안 쓸 수 있고, 로그아웃하면 서버 기록을 바로 지워요. 기간이 끝난 세션 기록은 매일
              DB 백업을 마친 뒤 자동으로 지워요
            </li>
            <li>DB 백업: 매일 만들고 운영자 장비에 최근 14개, R2 저장소에 30일 보관</li>
            <li>서버 오류 기록: 서버를 다시 배포해 새로 띄울 때까지 보관되고, 그때 지워져요</li>
            <li>서비스 이용 기록(화면 방문 기록, 로그인 거절 기록 포함): 90일 뒤 자동 삭제</li>
            <li>
              숏폼 평가 메모: 평가를 마지막으로 남기거나 고친 날부터 90일 뒤 자동 삭제. 평가·아쉬운 이유·다운로드 기록과 AI 개선 동의
              여부는 통계를 위해 프로젝트 기록과 같이 삭제를 요청할 때까지 보관해요
            </li>
            <li>
              관리자의 개인정보 열람 기록: 2년(법정 최소 1년). 2년이 지나면 매일 DB 백업을 마친 뒤 자동으로 지워요
            </li>
          </ul>
        </Section>

        <Section title="4. 처리 위탁과 국외 이전">
          <p className={P}>
            서비스를 제공하려면 아래 회사에 개인정보 처리를 맡기고, 그 과정에서 개인정보가 국외로 옮겨져요. 이용 계약을 이행하는 데
            필요한 처리 위탁·보관이라 이 방침에 공개하고 따로 동의를 받지 않아요(개인정보 보호법 제28조의8 제1항 제3호). 아래 표는 처리
            위탁(제26조) 공개도 겸해요.
          </p>
          {TRANSFERS.map((t) => (
            <div key={t.to} className="flex flex-col gap-2 rounded-xl border border-line bg-surface p-4">
              <h3 className={H3}>{t.to}</h3>
              <ul className={UL}>
                {t.what.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
              <p className={P}>
                목적: {t.why} · 국가: {t.where} · 시기·방법: {t.when} · 보관: {t.keep} · 연락처: {t.contact}
              </p>
            </div>
          ))}
          <p className={P}>
            국외 이전을 원하지 않으면 {mail}로 알려 주세요. 다만 위 회사 없이는 서비스를 제공할 수 없어서, 이전을 거부하면 서비스를
            이용하기 어려워요.
          </p>
          <p className={P}>
            영상 처리, 자동 배포, DB 백업 같은 서버 작업이 실패하면 그 작업 기록의 끝 20줄(오류 내용 포함)이 운영자가 정한 알림
            서비스로 보내질 수 있어요. 이메일·이름을 일부러 담지는 않아요. 알림 주소가 없거나 보내지 못하면 운영자 장비의 기록
            파일에만 남아요.
          </p>
        </Section>

        <Section title="5. 파기 절차와 방법">
          <p className={P}>
            삭제 요청을 받으면 지체 없이 지우고, 전자 파일은 복구할 수 없는 방법으로 지워요.
          </p>
          <ul className={UL}>
            <li>영상·사진·분석 파일: 보관 기간이 끝나면 저장소 규칙이 자동으로 지워요</li>
            <li>회원 정보와 프로젝트 기록: 삭제 요청을 받으면 운영자가 DB에서 지워요</li>
            <li>서비스 이용 기록: 매일 DB 백업을 마친 뒤 90일이 지난 기록을 자동으로 지워요</li>
            <li>숏폼 평가 메모: 매일 DB 백업을 마친 뒤 90일이 지난 메모를 자동으로 지워요(평가와 이유는 남아요)</li>
            <li>만료된 로그인 세션 기록과 2년이 지난 관리자 열람 기록: 매일 DB 백업을 마친 뒤 자동으로 지워요</li>
            <li>DB 백업: 보관 기간이 지난 백업부터 차례로 지워요. 그래서 지운 정보도 백업에 최대 30일 남을 수 있어요</li>
          </ul>
        </Section>

        <Section title="6. 정보주체의 권리와 행사 방법">
          <p className={P}>
            이용자는 언제든 자기 개인정보의 열람, 정정, 삭제, 처리 정지를 요청할 수 있어요. 지금은 화면에 회원 탈퇴와 프로젝트 삭제
            기능이 없어요. {mail}로 요청하면 10일 안에 처리하고 결과를 알려 드려요.
          </p>
          <p className={P}>
            AI 개선 동의는 결과 화면에서 직접 끌 수 있어요. 숏폼 평가도 결과 화면에서 바로 지울 수 있어요.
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
            <li>화면과 서버 사이 전송 구간은 HTTPS로 암호화해요</li>
            <li>올린 영상·사진은 14일 뒤 자동으로 지워요</li>
            <li>비밀 값(열쇠·토큰)은 서버 환경 변수로만 관리해요</li>
            <li>관리자의 개인정보 열람 기록을 2년 보관해요. 이 기록에도 접속 IP는 되돌릴 수 없게 바꾼 값으로만 남겨요</li>
            <li>서비스 이용 기록에는 원래 IP를 저장하지 않고, IP의 앞부분과 열쇠를 써서 되돌릴 수 없게 바꾼 값만 남겨요</li>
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
            이 처리방침은 2026년 12월 17일부터 시행해요. 숏폼 평가·다운로드 기록과 AI 개선 동의 항목을 더했어요.
          </p>
          <p className={P}>2026년 12월 18일: 여행일지 프로젝트의 처리 항목과 위치 정보 처리 방법을 더했어요.</p>
          <p className={P}>
            2026년 12월 18일: 영상 클립이 든 여행일지·브이로그 프로젝트의 처리 항목(클립 길이, 찍은 시각, 도시 이름, 말소리 장면의 원래
            소리, 중간 결과 보관)과 클립 위치 정보 처리 방법을 더했어요.
          </p>
        </Section>
      </main>
    </>
  );
}
