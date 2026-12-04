"use client";

import { NicknameDialog } from "@/components/NicknameDialog";
import { useMe } from "@/lib/auth";

/** 로그인했는데 닉네임이 없으면 닉네임 창을 띄운다(닫을 수 없음). 헤더에 한 번만 둔다. */
export function NicknameGate() {
  const me = useMe();
  return me && !me.nickname ? <NicknameDialog current={null} required /> : null;
}
