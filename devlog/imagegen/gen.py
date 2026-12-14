"""가상 상품 사진 만들기(FLUX.1-schnell, docs/design/devlog-promo-reels.md 6절).

이 venv(devlog/imagegen/.venv)에서만 돈다: .venv/bin/python gen.py <spec.json> <폴더>
spec: {"seed": 정수, "prompts": ["...", ...]} → <폴더>/shot-1.png, shot-2.png, ...
프로세스가 끝나면 VRAM이 돌아가므로 운영 작업자와 GPU를 오래 나눠 쓰지 않는다.
"""

import json
import sys
from pathlib import Path

import torch
from diffusers import FluxPipeline
from diffusers.quantizers import PipelineQuantizationConfig

MODEL = "black-forest-labs/FLUX.1-schnell"
REVISION = "169573f54945f633efbe126a40a5676b4228363c"
WIDTH, HEIGHT = 768, 1024  # 3:4 세로. 서비스 scene_frame이 1080×1920 가운데를 채운다
STEPS = 4  # schnell 권장값
MAX_SEQUENCE = 256  # schnell의 T5 최대 길이


def load() -> FluxPipeline:
    quant = PipelineQuantizationConfig(
        quant_backend="bitsandbytes_4bit",
        quant_kwargs={"load_in_4bit": True, "bnb_4bit_quant_type": "nf4", "bnb_4bit_compute_dtype": torch.bfloat16},
        components_to_quantize=["transformer", "text_encoder_2"],
    )
    return FluxPipeline.from_pretrained(MODEL, revision=REVISION, quantization_config=quant,
                                        torch_dtype=torch.bfloat16).to("cuda")


def main(argv: list[str]) -> int:
    spec = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    out = Path(argv[1])
    out.mkdir(parents=True, exist_ok=True)
    pipe = load()
    for n, prompt in enumerate(spec["prompts"], 1):
        generator = torch.Generator("cuda").manual_seed(int(spec["seed"]) + n)
        image = pipe(prompt, width=WIDTH, height=HEIGHT, num_inference_steps=STEPS, guidance_scale=0.0,
                     max_sequence_length=MAX_SEQUENCE, generator=generator).images[0]
        image.save(out / f"shot-{n}.png")
        print(out / f"shot-{n}.png", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
