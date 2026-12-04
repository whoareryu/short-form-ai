import { SERVICE_NAME } from "@/lib/brand";

/** 슬라이스 로고: 9:16 세로 프레임을 사선으로 자른 두 조각. 아래 조각이 오른쪽으로 3px 어긋난다. */
export function LogoMark({ small = false, className = "bg-accent" }: { small?: boolean; className?: string }) {
  const size = small ? "h-[22px] w-3" : "h-6 w-[13px]";
  return (
    <span aria-hidden="true" className={`relative flex-none ${size}`}>
      <span className={`absolute inset-0 ${className} [clip-path:polygon(0_0,100%_0,100%_30%,0_54%)]`} />
      <span className={`absolute inset-0 ${className} translate-x-[3px] [clip-path:polygon(0_66%,100%_42%,100%_100%,0_100%)]`} />
    </span>
  );
}

export function Logo({ small = false }: { small?: boolean }) {
  return (
    <a
      href="/"
      aria-label={`${SERVICE_NAME} 홈`}
      className={`flex items-center text-fg no-underline ${small ? "gap-2" : "gap-2.5"}`}
    >
      <LogoMark small={small} />
      <span className={`font-head font-black tracking-[-0.03em] ${small ? "text-[17px]" : "text-[19px]"}`}>{SERVICE_NAME}</span>
    </a>
  );
}
