"""Qwen3-TTS 합성 서버. 전용 venv(worker/tts/qwen3/.venv)에서 돌고 worker 모듈을 import하지 않는다.

    .venv/bin/python server.py MODEL_DIR [--idle 초]

모델을 한 번 올려 두고 표준 입력의 JSON 한 줄마다 한 문장을 합성한다.
요청 {"text", "speaker", "instruct"(없으면 null), "language", "seed", "out", 선택 SAMPLING 값} → out에 float32 numpy(.npy)를 쓰고
응답 {"ok": true, "sample_rate"} 한 줄. 실패는 {"ok": false, "error"}. 시작하면 {"ready": true, "sample_rate"}.
라이브러리가 표준 출력에 찍는 글이 응답과 섞이지 않게 표준 출력은 오류 출력으로 돌리고 응답은 원래 표준 출력으로만 쓴다.
idle초 동안 요청이 없거나 입력이 닫히면 끝낸다(GPU 메모리를 돌려준다)."""

import argparse
import json
import os
import select
import sys


SAMPLING = ("temperature", "top_k", "top_p", "subtalker_temperature")  # 요청에 있으면 생성에 넘긴다(tts/qwen.py와 같다)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("model_dir")
    p.add_argument("--idle", type=float, default=60.0)
    args = p.parse_args()
    proto = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)

    import numpy as np
    import torch
    from qwen_tts import Qwen3TTSModel

    model = Qwen3TTSModel.from_pretrained(args.model_dir, device_map="cuda:0", dtype=torch.bfloat16)
    rate = None

    def say(text: str, speaker: str, language: str, seed: int, instruct: str | None = None, **sampling):
        torch.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
        wavs, sr = model.generate_custom_voice(text=text, speaker=speaker, language=language, instruct=instruct,
                                               **sampling)
        return np.asarray(wavs[0], dtype="float32"), sr

    _, rate = say("준비", "Sohee", "Korean", 0)  # 예열(첫 호출이 느리다)
    proto.write(json.dumps({"ready": True, "sample_rate": rate}) + "\n")
    stdin = sys.stdin
    while True:
        ready, _, _ = select.select([stdin], [], [], args.idle)
        if not ready:
            return 0
        line = stdin.readline()
        if not line:
            return 0
        try:
            req = json.loads(line)
            sampling = {k: req[k] for k in SAMPLING if k in req}
            wav, sr = say(req["text"], req["speaker"], req["language"], int(req["seed"]), req.get("instruct"), **sampling)
            np.save(req["out"], wav)
            proto.write(json.dumps({"ok": True, "sample_rate": sr}) + "\n")
        except Exception as e:  # noqa: BLE001  한 문장 실패로 서버를 내리지 않는다
            proto.write(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
