"use client";

import { useState } from "react";
import Link from "next/link";
import { AppHeader } from "@/components/AppHeader";
import { LogoMark } from "@/components/Logo";
import { WorkPage, WorkScene } from "@/components/WorkScene";
import { LOGIN_ERRORS, loginUrl, type Provider } from "@/lib/auth";
import { SERVICE_NAME } from "@/lib/brand";
import { SiteFooter } from "@/components/landing/SiteFooter";

/** 구글 브랜드 가이드: 흰 바탕, #747775 테두리, #1F1F1F 글자, 공식 G 로고. */
function GoogleMark() {
  return (
    <svg aria-hidden="true" viewBox="0 0 48 48" className="size-5 flex-none">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  );
}

/** 카카오 디자인 가이드: #FEE500 바탕, 검은 말풍선, 85% 검정 글자. */
function KakaoMark() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className="size-5 flex-none">
      <path
        fill="#000"
        d="M12 3C6.48 3 2 6.48 2 10.78c0 2.78 1.86 5.21 4.66 6.59l-.95 3.48c-.08.31.27.56.54.38l4.13-2.74c.53.06 1.07.09 1.62.09 5.52 0 10-3.48 10-7.8S17.52 3 12 3z"
      />
    </svg>
  );
}

const BUTTON =
  "flex h-[52px] w-full items-center justify-center gap-3 rounded-[10px] px-5 text-[15px] font-semibold transition-transform active:scale-[0.98] disabled:pointer-events-none disabled:opacity-60";

const PROVIDERS: { id: Provider; label: string; className: string; mark: () => React.ReactNode }[] = [
  { id: "kakao", label: "카카오 로그인", className: "bg-[#FEE500] text-black/85", mark: KakaoMark },
  {
    id: "google",
    label: "Google 계정으로 로그인",
    className: "border border-[#747775] bg-white text-[#1F1F1F]",
    mark: GoogleMark,
  },
];

/** 로그인 화면. 버튼을 누르면 백엔드가 제공자 동의 화면으로 보내고, 끝나면 next로 돌아온다. */
export function LoginScreen({ error, next }: { error?: string; next: string }) {
  const [pending, setPending] = useState<Provider | null>(null);
  // 만 14세 미만은 가입할 수 없다. 화면에서만 확인하고 서버에 저장하지 않는다.
  const [adult, setAdult] = useState(false);
  const message = error ? (LOGIN_ERRORS[error] ?? LOGIN_ERRORS.failed) : null;

  function go(provider: Provider) {
    setPending(provider);
    window.location.assign(loginUrl(provider, next));
  }

  return (
    <WorkPage>
      <AppHeader light />
      <WorkScene className="flex items-center justify-center px-5 py-16">
        <section
          aria-labelledby="login-title"
          className="panel flex w-full max-w-[420px] flex-col gap-7 rounded-2xl p-8 md:p-10"
        >
          <div className="flex flex-col items-start gap-4">
            <LogoMark />
            <h1 id="login-title" className="m-0 text-title-sub text-ink">
              {SERVICE_NAME}에 로그인
            </h1>
            <p className="m-0 text-[15px] leading-[1.6] text-fg-muted">
              만든 프로젝트는 로그인한 계정에서만 열려요.
            </p>
          </div>

          {message && (
            <p role="alert" className="m-0 scene rounded-xl border border-danger bg-surface px-4 py-3 text-sm font-medium text-danger">
              {message}
            </p>
          )}

          <label className="flex cursor-pointer items-start gap-2.5 text-[14px] leading-[1.6] text-fg-muted">
            <input
              type="checkbox"
              checked={adult}
              onChange={(e) => setAdult(e.target.checked)}
              className="mt-1 size-4 flex-none accent-accent"
            />
            <span>만 14세 이상입니다. 만 14세 미만은 가입할 수 없어요.</span>
          </label>

          <div className="flex flex-col gap-3">
            {PROVIDERS.map(({ id, label, className, mark: Mark }) => (
              <button
                key={id}
                type="button"
                onClick={() => go(id)}
                disabled={!adult || pending !== null}
                aria-busy={pending === id}
                className={`${BUTTON} ${className}`}
              >
                <Mark />
                {pending === id ? "이동하는 중…" : label}
              </button>
            ))}
          </div>

          <p className="m-0 text-[13px] leading-[1.6] text-fg-subtle">
            처음 로그인하면 계정이 자동으로 만들어져요. 계정의 이름과 이메일을 받고, 올린 영상·사진은 14일 뒤 자동으로 지워져요.{" "}
            <Link href="/privacy" className="underline underline-offset-[3px]">
              개인정보처리방침
            </Link>
          </p>
        </section>
      </WorkScene>
      <SiteFooter />
    </WorkPage>
  );
}
