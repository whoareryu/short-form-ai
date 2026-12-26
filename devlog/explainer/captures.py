"""공개 화면 캡처: https://cutpick.co.kr 의 로그인 없이 보이는 화면만 휴대폰 크기(390×844, 2배)로 찍는다.

로그인 뒤 화면(올리기·처리 중·결과)은 가짜 데이터로 찍는 `devlog.screens`(worker/out/screens/auto/)를 쓴다. 실제 고객
데이터·개인정보는 찍지 않는다. 찍기는 devlog/capture/.venv(Playwright)에서 돈다. 주제 파일은 `capture:<이름>`으로 부른다.

    worker/.venv/bin/python -m devlog.explainer.captures [--out DIR] [경로 ...]
"""

import argparse
import subprocess
import sys
from pathlib import Path

from devlog import ROOT

SITE = "https://cutpick.co.kr"
PAGES = {"home": "/", "c-shorts": "/c/shorts", "c-marketing": "/c/marketing", "c-travel": "/c/travel",
         "c-vlog": "/c/vlog", "video": "/video", "photo": "/photo", "travel": "/travel",
         "vlog": "/vlog"}
OUT = ROOT / "devlog" / "out" / "explainer" / "captures"
CAPTURE_PY = ROOT / "devlog" / "capture" / ".venv" / "bin" / "python"
SHOOT = """
import sys
from playwright.sync_api import sync_playwright
site, out, pairs = sys.argv[1], sys.argv[2], sys.argv[3:]
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    # 첫 화면은 새 탭마다 짧은 로고 인트로를 띄운다. 이번 탭에서 이미 본 것으로 표시해 본 화면을 찍는다(키는 frontend LogoIntro.tsx SEEN_KEY)
    pg.add_init_script("try{sessionStorage.setItem('cutpick.logoIntro','1')}catch(e){}")
    for name, path in zip(pairs[::2], pairs[1::2]):
        pg.goto(site + path, wait_until="networkidle")
        pg.wait_for_timeout(2500)
        pg.screenshot(path=f"{out}/{name}.png")
        pg.screenshot(path=f"{out}/{name}-full.png", full_page=True)
        print(name)
    b.close()
"""


def resolve(ref: str) -> Path:
    """주제의 그림 경로: capture:<이름>이면 캡처 폴더, 아니면 저장소 기준 경로."""
    if ref.startswith("capture:"):
        return OUT / f"{ref.split(':', 1)[1]}.png"
    p = Path(ref)
    return p if p.is_absolute() else ROOT / p


def shoot(names: list[str], out: Path = OUT) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    pairs = [x for n in names for x in (n, PAGES[n])]
    subprocess.run([str(CAPTURE_PY), "-c", SHOOT, SITE, str(out), *pairs], check=True)
    return [out / f"{n}.png" for n in names]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="공개 화면 캡처")
    p.add_argument("names", nargs="*", default=list(PAGES))
    p.add_argument("--out", type=Path, default=OUT)
    args = p.parse_args(argv)
    for path in shoot(args.names, args.out):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
