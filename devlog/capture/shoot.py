"""우리 화면을 가짜 API 응답으로 띄워 휴대폰 크기로 찍는다. devlog/capture/.venv에서 돈다.

사용: shoot.py <화면 주소> <미디어 폴더> <출력 폴더>
API(API 주소)와 미디어(MEDIA 주소)는 모두 가로채서 답한다. 실제 백엔드·R2에는 닿지 않는다.
제대로 찍은 화면 경로만 표준 출력에 한 줄씩 낸다. 찍기 직전 오류 화면·빈 화면이면(broken) 그 화면은 내지 않고
표준 오류에 "캡처 실패 <이름>: <까닭>"을, 스크립트 오류는 "캡처 경고 <이름>: ..."를 남긴다(devlog.screens가 로그로
옮긴다).
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "http://api.capture.test"  # 빌드할 때 NEXT_PUBLIC_API_BASE로 넣는 값
MEDIA = "http://media.capture.test"
NOW = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)  # 화면 시계를 고정해 같은 화면은 같은 그림이 되게
VIEW = {"width": 390, "height": 844}

ME = {"id": "u-1", "provider": "kakao", "name": None, "nickname": "컷픽데모", "email": None}
SEGMENTS = [
    ("오늘은 집에서 만드는 군밤 라떼를 소개할게요", 0.0, 3.2),
    ("밤은 껍질째 오븐에 이십 분 구워 주세요", 3.4, 6.8),
    ("우유를 데우고 구운 밤을 곱게 갈아 넣어요", 7.0, 10.5),
    ("위에 크림을 올리면 완성이에요", 10.7, 13.0),
    ("생각보다 간단하죠? 꼭 한번 해 보세요", 13.2, 16.0),
]
SHORTS = [
    ("밤 굽는 법 20분이면 끝", "full_subtitle", 3.4, 33.0, "20분이면 끝나는 군밤"),
    ("크림 올리기 한 번에", "highlight", 40.0, 72.0, "카페 크림 한 번에"),
    ("오늘의 겨울 음료", "full_subtitle", 80.0, 118.0, None),
]


def project(pid: str, status: str, **kw) -> dict:
    p = {
        "id": pid, "kind": "video", "prompt": None, "filename": "winter-latte.mp4", "content_type": "video/mp4",
        "size_bytes": 412_000_000, "status": status, "media_kind": "speech", "persons": [],
        "protagonist_person_ids": [], "blur_enabled": True, "reframe_enabled": True, "failure_code": None,
        "failed_stage": None, "failure_reason": None, "retries_left": 2, "source_url": f"{MEDIA}/source.mp4",
        "created_at": (NOW - timedelta(minutes=3)).isoformat(), "updated_at": (NOW - timedelta(minutes=1)).isoformat(),
    }
    p.update(kw)
    return p


def _member(i: int) -> dict:
    thumb = f"{MEDIA}/person-{i}.png"
    return {"person_id": f"p{i}", "thumbnail_url": thumb, "split_from": None,
            "tracks": [{"track_id": f"t{i}-{k}", "thumbnail_url": thumb} for k in (1, 2)]}


# frontend/contracts/editing.ts의 Person(members·tracks). 빠지면 인물 고르기 화면이 오류 화면으로 찍힌다
PERSONS = [{"person_id": f"p{i}", "thumbnail_url": f"{MEDIA}/person-{i}.png", "members": [_member(i)]} for i in (1, 2, 3)]
# (파일 이름, 주소, 프로젝트 또는 None, 로그인 여부). 파일 이름 첫 마디가 다르면 일지에서 따로 쓰인다(sources._family).
SCENES = [
    ("upload", "/video", None, True),
    ("photo", "/photo", None, True),
    ("login", "/login", None, False),
    ("processing", "/projects/00000000-0000-4000-8000-000000000001",
     project("00000000-0000-4000-8000-000000000001", "analyzing"), True),
    ("protagonist", "/projects/00000000-0000-4000-8000-000000000002",
     project("00000000-0000-4000-8000-000000000002", "awaiting_protagonist", persons=PERSONS), True),
    ("transcript", "/projects/00000000-0000-4000-8000-000000000003",
     project("00000000-0000-4000-8000-000000000003", "awaiting_transcript_review"), True),
    ("result", "/projects/00000000-0000-4000-8000-000000000004",
     project("00000000-0000-4000-8000-000000000004", "done"), True),
    ("failed", "/projects/00000000-0000-4000-8000-000000000005",
     project("00000000-0000-4000-8000-000000000005", "failed", failure_code="job_failed", failed_stage="render",
             failure_reason="렌더링 중 오류가 났어요"), True),
]


def answer(path: str, scene_project: dict | None, logged_in: bool) -> tuple[int, object]:
    """가짜 API. 모르는 주소는 404."""
    if path == "/api/v1/auth/me":
        return (200, ME) if logged_in else (401, {"error": "Unauthenticated", "detail": None})
    if scene_project and path == f"/api/v1/projects/{scene_project['id']}":
        return 200, scene_project
    if scene_project and path.endswith("/transcript"):
        return 200, {"segments": [{"segment_id": f"s{i}", "start": a, "end": b, "text": t}
                                  for i, (t, a, b) in enumerate(SEGMENTS, 1)]}
    if scene_project and path.endswith("/shorts"):
        return 200, {"shorts": [{"short_id": f"short-{i}", "index": i, "title": t, "style": st, "start": a, "end": b,
                                 "hook_title": h, "download_url": f"{MEDIA}/short-{i}.mp4"}
                                for i, (t, st, a, b, h) in enumerate(SHORTS, 1)]}
    return 404, {"error": "NotFound", "detail": None}


# 찍기 직전 화면 글자에 있으면 오류 화면이다(Next.js 오류·404, 우리 404 화면)
ERROR_TEXTS = ("This page couldn't load", "This page couldn’t load", "Application error", "Unhandled Runtime Error",
               "This page could not be found", "404: This page", "Internal Server Error", "프로젝트를 찾을 수 없어요")
MIN_TEXT = 20  # 화면 글자가 이보다 적으면 빈 화면


def broken(text: str, status: int | None) -> str | None:
    """찍기 직전 화면이 오류·빈 화면인 까닭. 멀쩡하면 None. text는 body 글자, status는 화면 문서 응답 코드.
    잡히지 않은 스크립트 오류(pageerror)는 자동 재생 거부(NotAllowedError)처럼 무해한 것도 있어 실패로 보지 않고
    로그로만 남긴다(shoot)."""
    flat = " ".join(text.split())
    if status is not None and status >= 400:
        return f"화면 응답 {status}"
    found = next((t for t in ERROR_TEXTS if t in flat), None)
    if found:
        return f"오류 화면 글자 '{found}'"
    if len(flat) < MIN_TEXT:
        return f"빈 화면(글자 {len(flat)}자)"
    return None


WAIT_MEDIA = """async () => {
  await document.fonts.ready;
  const videos = [...document.querySelectorAll('video')];
  await Promise.all(videos.map(v => new Promise(done => {
    v.pause();
    const seek = () => { v.addEventListener('seeked', done, {once: true}); v.currentTime = 0.5; };
    if (v.readyState >= 1) seek(); else v.addEventListener('loadedmetadata', seek, {once: true});
    setTimeout(done, 5000);
  })));
  await Promise.all([...document.images].map(i => i.complete ? null : new Promise(d => { i.onload = i.onerror = d; setTimeout(d, 5000); })));
}"""


def api_handler(origin: str, proj: dict | None, logged_in: bool):
    cors = {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true",
            "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Allow-Methods": "GET, POST, PUT"}

    def handle(route) -> None:
        if route.request.method == "OPTIONS":
            return route.fulfill(status=204, headers=cors)
        status, body = answer(route.request.url.removeprefix(API).split("?")[0], proj, logged_in)
        route.fulfill(status=status, json=body, headers=cors)

    return handle


def shoot(base: str, media: Path, out: Path) -> list[Path]:
    from playwright.sync_api import TimeoutError, sync_playwright

    out.mkdir(parents=True, exist_ok=True)
    shots = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, path, proj, logged_in in SCENES:
            ctx = browser.new_context(viewport=VIEW, device_scale_factor=2, color_scheme="light",
                                      reduced_motion="reduce", locale="ko-KR", timezone_id="Asia/Seoul")
            page = ctx.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.clock.set_fixed_time(NOW)
            origin = base.rstrip("/")

            page.route(f"{API}/**", api_handler(origin, proj, logged_in))
            page.route(f"{MEDIA}/**", lambda route: route.fulfill(path=media / route.request.url.rsplit("/", 1)[-1]))
            response = page.goto(f"{origin}{path}", wait_until="load")
            try:  # 처리 중 화면은 5초마다 다시 물어서 끝내 조용해지지 않는다
                page.wait_for_load_state("networkidle", timeout=4000)
            except TimeoutError:
                pass
            page.evaluate(WAIT_MEDIA)
            for e in errors:
                print(f"캡처 경고 {name}: 스크립트 오류 {e[:160]}", file=sys.stderr)
            why = broken(page.inner_text("body"), response.status if response else None)
            if why:
                print(f"캡처 실패 {name}: {why}", file=sys.stderr)
                ctx.close()
                continue
            dest = out / f"{name}.png"
            page.screenshot(path=dest, animations="disabled", caret="hide")
            shots.append(dest)
            ctx.close()
        browser.close()
    return shots


if __name__ == "__main__":
    for s in shoot(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])):
        print(s)
