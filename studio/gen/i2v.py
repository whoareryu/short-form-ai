"""Wan2.2 TI2V-5B 이미지→영상 측정(로드맵 1E, 지표 `i2v_seconds_per_clip`·`i2v_peak_vram_gib`).

devlog/imagegen/.venv에서 저장소 루트를 기준으로 돈다:
    devlog/imagegen/.venv/bin/python -m studio.gen.i2v <사진> --preset 480p --seconds 3 [--out 폴더]
결과: <폴더>/<시각>-<preset>-<초>s.mp4, 같은 이름의 -input.png·.json(측정값). 표준 출력 마지막 줄도 측정값 JSON.

시스템 메모리가 23GB라 텍스트 인코더(UMT5)를 먼저 GPU에서 돌려 임베딩만 남기고 내린 뒤 영상 모델을 올린다.
모델을 올리는 순간부터 끝까지 작업자·devlog와 같은 GPU 잠금(/tmp/cutpick-gpu.lock, CUTPICK_GPU_LOCK)을 잡는다.
잠금을 못 잡으면 every초마다 다시 보고, wait초가 지나면 GpuBusy로 멈춘다. 기다린 시간은 lock_wait_seconds로 따로 남긴다.
torch·diffusers는 생성할 때만 불러온다(테스트는 worker/.venv에서 무거운 모델 없이 돈다).
"""

import argparse
import contextlib
import fcntl
import json
import os
import resource
import subprocess
import sys
import threading
import time
import traceback
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from studio import ROOT

MODEL = "Wan-AI/Wan2.2-TI2V-5B-Diffusers"
REVISION = "b8fff7315c768468a5333511427288870b2e9635"
FPS = 24  # TI2V-5B는 24fps로 학습됐다(모델 카드)
PRESETS = {"480p": (480, 832), "720p": (704, 1280)}  # 세로 (가로, 세로). 32의 배수(VAE 16 × 패치 2)
STEPS, GUIDANCE, SEED = 50, 5.0, 1
NEGATIVE = ("low quality, blurry, distorted, deformed, text, watermark, logo, people, hands, "
            "static, jitter, flicker, morphing")
GPU_LOCK = "/tmp/cutpick-gpu.lock"
GPU_WAIT, GPU_EVERY = 30 * 60, 5.0
VRAM_LIMIT_GIB = 15.0  # 로드맵 1E 통과 기준
OUT = ROOT / "studio" / "data" / "i2v"  # git 무시


class GpuBusy(RuntimeError):
    pass


def frames_for(seconds: float, fps: int = FPS) -> int:
    """seconds초에 가장 가까운 4k+1 프레임 수(Wan VAE 시간 압축 4)."""
    k = max(1, round(seconds * fps / 4))
    return 4 * k + 1


@contextlib.contextmanager
def gpu_lock(wait: float = GPU_WAIT, every: float = GPU_EVERY, sleep=time.sleep,
             clock=time.monotonic) -> Iterator[dict]:
    """GPU 잠금 파일에 flock 배타 잠금을 잡는다(devlog/promoreel.py와 같은 방식). {"waited": 초}를 준다."""
    path = os.environ.get("CUTPICK_GPU_LOCK", GPU_LOCK)
    start = clock()
    with open(path, "a") as f:
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if clock() - start >= wait:
                    raise GpuBusy(f"GPU 잠금({path})을 {wait:.0f}초 안에 잡지 못했다") from None
                sleep(every)
        try:
            yield {"waited": round(clock() - start, 1)}
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def smi_used_mib(run=subprocess.run) -> int | None:
    """nvidia-smi가 보는 GPU 전체 사용량(다른 프로세스 포함). 못 읽으면 None."""
    try:
        r = run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=10)
        return int(r.stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return None


class SmiPeak:
    """생성하는 동안 1초마다 nvidia-smi 사용량을 읽어 최댓값을 남긴다(교차 확인용)."""

    def __init__(self, read=smi_used_mib, every: float = 1.0):
        self.read, self.every, self.peak = read, every, None
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)

    def _loop(self):
        while not self._stop.is_set():
            v = self.read()
            if v is not None:
                self.peak = v if self.peak is None else max(self.peak, v)
            self._stop.wait(self.every)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join()


def crop(img, width: int, height: int):
    """가운데를 채워 자른다."""
    from PIL import Image
    s = max(width / img.width, height / img.height)
    img = img.convert("RGB").resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    left, top = (img.width - width) // 2, (img.height - height) // 2
    return img.crop((left, top, left + width, top + height))


def encode(frames, out: Path, fps: int = FPS, run=subprocess.run) -> None:
    """PIL 프레임을 시스템 FFmpeg로 H.264 mp4에 쓴다(imagegen venv에 imageio가 없다)."""
    w, h = frames[0].size
    data = b"".join(f.convert("RGB").tobytes() for f in frames)
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
         "-r", str(fps), "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", str(out)],
        input=data, check=True)


def report(args, width: int, height: int, frames: int, times: dict, peak_reserved: int, peak_alloc: int,
           smi_base: int | None, smi_peak: int | None, rss_kib: int, video: Path, ok: bool,
           error: str | None = None) -> dict:
    gib = 2 ** 30
    gen = times.get("generate")
    vram = round(peak_reserved / gib, 2)
    return {
        "metric_version": 1,
        "model": MODEL, "revision": REVISION,
        "preset": args.preset, "seconds": args.seconds, "fps": FPS, "width": width, "height": height,
        "frames": frames, "steps": args.steps, "offload": args.offload, "fp8": args.fp8,
        "guidance": GUIDANCE, "seed": args.seed,
        "image": str(args.image), "prompt": args.prompt, "video": str(video) if ok else None,
        "lock_wait_seconds": times.get("lock_wait"),
        "text_encode_seconds": times.get("text_encode"),
        "load_seconds": times.get("load"),
        "generate_seconds": gen,
        "total_seconds": times.get("total"),
        "i2v_seconds_per_clip": gen,  # 모델을 올린 뒤 한 클립 생성(디노이즈+VAE 디코드). 불러오기는 load_seconds
        "i2v_peak_vram_gib": vram,  # torch 최대 예약량(텍스트 인코딩 포함 전 구간)
        "i2v_peak_vram_pass": ok and vram <= VRAM_LIMIT_GIB,
        "torch_peak_allocated_gib": round(peak_alloc / gib, 2),
        "smi_baseline_mib": smi_base, "smi_peak_mib": smi_peak,
        "peak_rss_gib": round(rss_kib / 2 ** 20, 2),
        "ok": ok, "error": error,
    }


def generate(args, width: int, height: int, frames: int, video: Path, times: dict) -> None:
    """모델을 올리고 한 클립을 만든다. GPU 잠금 안에서 부른다."""
    import gc

    import torch
    from diffusers import WanImageToVideoPipeline, WanTransformer3DModel
    from diffusers.pipelines.wan import pipeline_wan_i2v
    from PIL import Image
    from transformers import UMT5EncoderModel

    if not hasattr(pipeline_wan_i2v, "ftfy"):  # ftfy가 없는 venv. 프롬프트가 평범한 영어라 고칠 것이 없다
        pipeline_wan_i2v.ftfy = type("ftfy", (), {"fix_text": staticmethod(lambda s: s)})
    img = crop(Image.open(args.image), width, height)
    img.save(video.with_name(video.stem + "-input.png"))

    t0 = time.monotonic()
    te = UMT5EncoderModel.from_pretrained(MODEL, revision=REVISION, subfolder="text_encoder",
                                          torch_dtype=torch.bfloat16).to("cuda")
    pipe = WanImageToVideoPipeline.from_pretrained(MODEL, revision=REVISION, text_encoder=te, transformer=None,
                                                   torch_dtype=torch.bfloat16)
    with torch.no_grad():
        pe, ne = pipe.encode_prompt(args.prompt, NEGATIVE, do_classifier_free_guidance=True, device="cuda")
    pipe.text_encoder = None
    del te
    gc.collect()
    torch.cuda.empty_cache()
    times["text_encode"] = round(time.monotonic() - t0, 1)

    t0 = time.monotonic()
    tr = WanTransformer3DModel.from_pretrained(MODEL, revision=REVISION, subfolder="transformer",
                                               torch_dtype=torch.bfloat16)
    if args.fp8:  # 가중치를 fp8로 들고 있다가 층마다 bf16으로 올려 계산한다(가중치 VRAM 약 절반)
        tr.enable_layerwise_casting(storage_dtype=torch.float8_e4m3fn, compute_dtype=torch.bfloat16)
    if args.offload:  # 블록 하나씩 GPU에 올렸다 내린다. 가중치(약 10GB) 자리를 활성값에 내준다.
        # use_stream=True는 고정 메모리 사본을 따로 만들어 시스템 메모리 23GB를 다 써 WSL이 재시작됐다(검증 기록)
        tr.enable_group_offload(onload_device=torch.device("cuda"), offload_device=torch.device("cpu"),
                                offload_type="block_level", num_blocks_per_group=1, use_stream=False)
    else:
        tr.to("cuda")
    pipe.transformer = tr
    pipe.vae.to("cuda")
    pipe.vae.enable_tiling()
    times["load"] = round(time.monotonic() - t0, 1)

    t0 = time.monotonic()
    g = torch.Generator("cuda").manual_seed(args.seed)
    out = pipe(image=img, prompt_embeds=pe, negative_prompt_embeds=ne, height=height, width=width,
               num_frames=frames, num_inference_steps=args.steps, guidance_scale=GUIDANCE, generator=g,
               output_type="pil").frames[0]
    torch.cuda.synchronize()
    times["generate"] = round(time.monotonic() - t0, 1)
    encode(out, video)


def parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Wan2.2 TI2V-5B 이미지→영상 한 클립 측정")
    p.add_argument("image", type=Path)
    p.add_argument("--preset", choices=sorted(PRESETS), default="480p")
    p.add_argument("--seconds", type=float, default=3.0)
    p.add_argument("--steps", type=int, default=STEPS)
    p.add_argument("--seed", type=int, default=SEED)
    p.add_argument("--prompt", default="slow gentle camera push-in, soft steam rising, warm light flickering in the "
                                       "blurred background, cinematic product shot")
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--lock-wait", type=float, default=GPU_WAIT)
    p.add_argument("--fp8", action="store_true", help="영상 모델 가중치를 fp8로 저장해 VRAM을 줄인다(계산은 bf16)")
    p.add_argument("--offload", action="store_true", help="영상 모델을 블록 단위로 CPU에 두고 돌린다(VRAM이 모자랄 때)")
    a = p.parse_args(argv)
    if a.seconds <= 0 or a.steps <= 0:
        p.error("--seconds와 --steps는 0보다 커야 한다")
    if not a.image.is_file():
        p.error(f"사진이 없다: {a.image}")
    return a


def main(argv: list[str], gen=generate, lock=gpu_lock, smi=smi_used_mib, cuda_peaks=None) -> int:
    args = parse(argv)
    width, height = PRESETS[args.preset]
    frames = frames_for(args.seconds)
    args.out.mkdir(parents=True, exist_ok=True)
    video = args.out / f"{datetime.now():%Y%m%d-%H%M%S}-{args.preset}-{args.seconds:g}s.mp4"
    times: dict = {}
    smi_base = smi_peak = None
    ok, error = False, None
    t0 = time.monotonic()
    try:
        with lock(wait=args.lock_wait) as held:
            times["lock_wait"] = held["waited"]
            smi_base = smi()
            with SmiPeak(smi) as peak:
                gen(args, width, height, frames, video, times)
            smi_peak = peak.peak
            ok = True
    except Exception as e:  # 메모리 부족 등도 측정 기록으로 남긴다
        traceback.print_exc()
        error = f"{type(e).__name__}: {e}"[:500]
    times["total"] = round(time.monotonic() - t0, 1)
    reserved, alloc = (cuda_peaks or _cuda_peaks)()
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rec = report(args, width, height, frames, times, reserved, alloc, smi_base, smi_peak, rss, video, ok, error)
    video.with_suffix(".json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rec, ensure_ascii=False))
    return 0 if ok else 1


def _cuda_peaks() -> tuple[int, int]:
    torch = sys.modules.get("torch")
    if torch is None or not torch.cuda.is_available():
        return 0, 0
    return torch.cuda.max_memory_reserved(), torch.cuda.max_memory_allocated()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
