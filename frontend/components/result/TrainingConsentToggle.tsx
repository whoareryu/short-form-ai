"use client";

import { useState } from "react";
import type { Project } from "@/contracts/editing";
import { setTrainingConsent } from "@/lib/editing";

/** 결과 화면의 AI 개선 동의 스위치. 업로드할 때 고른 값을 언제든 끄거나 다시 켠다(처리방침 2절). */
export function TrainingConsentToggle({ project, onChange }: { project: Project; onChange: (p: Project) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const on = project.training_consent;

  const toggle = async () => {
    if (busy) return;
    setBusy(true);
    setError(false);
    try {
      onChange(await setTrainingConsent(project.id, { consent: !on }));
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex max-w-[560px] flex-col gap-1.5">
      <div className="flex items-center justify-between gap-4">
        <div className="flex flex-col gap-0.5">
          <span className="text-[15px] font-semibold">AI 개선에 쓰기</span>
          <span className="text-[13px] text-fg-subtle">
            {on ? "켜짐 · 이 영상과 평가를 CutPick AI 개선에 써요" : "꺼짐 · 이 영상과 평가를 AI 개선에 쓰지 않아요"}
          </span>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={on}
          aria-label="AI 개선에 쓰기"
          aria-busy={busy}
          onClick={toggle}
          className="flex h-11 w-14 flex-none items-center justify-center"
        >
          {/* 누르는 영역은 44px, 보이는 스위치는 28px */}
          <span className={`relative box-border h-7 w-12 rounded-full transition-[background] duration-200 ${on ? "bg-accent" : "bg-off"}`}>
            <span className={`absolute top-1 size-5 rounded-full bg-white transition-[left] duration-200 ${on ? "left-[24px]" : "left-1"}`} />
          </span>
        </button>
      </div>
      {error && (
        <span role="alert" className="text-[13px] text-danger">
          바꾸지 못했어요. 잠시 뒤 다시 시도해 주세요.
        </span>
      )}
    </div>
  );
}
