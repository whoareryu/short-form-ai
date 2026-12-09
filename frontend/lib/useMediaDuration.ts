"use client";

import { useEffect, useState } from "react";

/**
 * 영상 주소의 메타데이터만 불러와 길이(초)를 읽는다. 주소가 없거나 만료돼 못 읽으면 null.
 * 결과 화면이 원본 길이를 알려고 쓴다(응답에 원본 길이가 없다).
 */
export function useMediaDuration(src: string | null): number | null {
  const [duration, setDuration] = useState<number | null>(null);

  useEffect(() => {
    setDuration(null);
    if (!src) return;
    const v = document.createElement("video");
    v.preload = "metadata";
    const onMeta = () => setDuration(Number.isFinite(v.duration) && v.duration > 0 ? v.duration : null);
    const onError = () => setDuration(null);
    v.addEventListener("loadedmetadata", onMeta);
    v.addEventListener("error", onError);
    v.src = src;
    return () => {
      v.removeEventListener("loadedmetadata", onMeta);
      v.removeEventListener("error", onError);
      v.removeAttribute("src"); // 내려받기를 멈춘다
      v.load();
    };
  }, [src]);

  return duration;
}
