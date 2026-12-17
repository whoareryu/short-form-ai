"""평가 라벨 검수 화면: 초안(draft·candidates)을 영상과 겹쳐 보며 고치고 저장한다. 설계 docs/design/eval-harness.md.

    worker/.venv/bin/python -m harness.tools.evalkit.review <라벨 폴더> <영상 폴더> [--port 8765]

127.0.0.1에서만 연다(로컬 폴더만 읽고 쓰고, 밖으로 아무것도 보내지 않는다). 화면은 의존성 없는 review.html 하나다.
Host는 127.0.0.1·localhost(이 포트)만, Origin이 있으면 같은 출처만, 저장(POST)은 Content-Type: application/json만
받는다(다른 사이트의 요청 위조·DNS 리바인딩을 막는다).
검수 표시는 서버가 정한다: 저장할 때 "검수 완료"로 고른 절(done)만 "confirmed": true, "reviewed": true가 되고 그 절의
얼굴 프레임·문장도 모두 "reviewed": true가 된다. 고르지 않은 절은 클라이언트가 보낸 값과 상관없이 절과 항목의 표시를
모두 false로 되돌린다(고친 내용만 남고 평가에 쓰이지 않는다).
"""

import argparse
import json
import os
import re
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from harness.tools.evalkit.evaluate import ITEMS, SECTIONS, _unfilled
from harness.tools.evalkit.draft import VIDEO_EXT

HTML = Path(__file__).with_name("review.html")
CLIP = re.compile(r"^\w[\w.-]*\Z")  # 라벨 파일 이름(경로 문자·숨김 파일 없음)
CHUNK = 1024 * 1024
MAX_BODY = 50 * 1024 * 1024
EPS = 1e-6  # 상자 끝이 1을 넘는지 볼 때 소수 반올림 여유


def mark_reviewed(label: dict, done: list[str]) -> dict:
    """done의 절은 확정·검수 완료로, 나머지 절은 확정·검수 안 됨으로 표시한다(그 절의 항목 모두 포함)."""
    for name in SECTIONS:
        sec = label.get(name)
        if not isinstance(sec, dict):
            continue
        flag = name in done
        sec["confirmed"] = sec["reviewed"] = flag
        for item in (sec.get(ITEMS[name]) or []) if name in ITEMS else []:
            item["reviewed"] = flag
    return label


def problem(label: dict, done: list[str]) -> str | None:
    """저장하면 안 되는 라벨이면 그 설명."""
    if not isinstance(label, dict):
        return "라벨은 JSON 객체여야 한다"
    for name in done:
        if name not in SECTIONS or not isinstance(label.get(name), dict):
            return f"검수 완료로 고른 절이 없다: {name}"
    for f in (label.get("faces") or {}).get("frames") or []:
        for face in f.get("faces", []):
            box = face.get("box")
            if not (isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box)
                    and box[0] >= 0 and box[1] >= 0 and box[2] > 0 and box[3] > 0
                    and box[0] + box[2] <= 1 + EPS and box[1] + box[3] <= 1 + EPS):
                return f"얼굴 상자는 [x, y, w, h](화면 안 0~1 비율, 넓이 > 0)여야 한다: {f.get('t')}초 {box}"
            if not str(face.get("id") or "").strip():
                return f"얼굴 id가 비었다: {f.get('t')}초"
    stt = label.get("stt") or {}
    for s in stt.get("sentences") or []:
        if not (isinstance(s.get("start"), (int, float)) and isinstance(s.get("end"), (int, float))
                and s["start"] < s["end"]):
            return f"문장 시각은 start < end여야 한다: {s}"
        if not str(s.get("text") or "").strip():
            return f"빈 문장이 있다: {s['start']}초(지우거나 들은 말을 적는다)"
    for gap in stt.get("silences") or []:
        if not (isinstance(gap, list) and len(gap) == 2 and gap[0] < gap[1]):
            return f"무음 구간은 [시작, 끝](시작 < 끝)이어야 한다: {gap}"
    # 검수 완료로 고른 절만 확정된 것으로 보고 evaluate와 같은 빈 값 검사를 한다
    return _unfilled({k: v for k, v in label.items() if k not in SECTIONS or k in done})


def find_video(videos: Path, clip: str, label: dict) -> Path | None:
    name = Path(str(label.get("video") or "")).name
    if name and (videos / name).is_file():
        return videos / name
    return next((p for p in sorted(videos.iterdir()) if p.stem == clip and p.suffix.lower() in VIDEO_EXT), None)


def write_label(path: Path, label: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(label, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def make_server(labels: Path, videos: Path, port: int = 8765) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # 요청마다 줄을 남기지 않는다
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, data) -> None:
            self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _clip(self, prefix: str) -> tuple[str, Path] | None:
            clip = unquote(self.path[len(prefix):].split("?")[0])
            path = labels / f"{clip}.json"
            if not CLIP.match(clip) or not path.is_file():
                self._json(404, {"error": f"라벨이 없다: {clip}"})
                return None
            return clip, path

        def _allowed(self) -> bool:
            """Host는 이 포트의 127.0.0.1·localhost만, Origin이 있으면 같은 출처만. 아니면 403을 보내고 False."""
            port = self.server.server_address[1]
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            if host not in (f"127.0.0.1:{port}", f"localhost:{port}") or (origin and origin != f"http://{host}"):
                self._json(403, {"error": "로컬 검수 화면에서만 부를 수 있다"})
                return False
            return True

        def do_GET(self):
            if not self._allowed():
                return None
            if self.path in ("/", "/index.html"):
                return self._send(200, HTML.read_bytes(), "text/html; charset=utf-8")
            if self.path == "/api/clips":
                out = []
                for p in sorted(labels.glob("*.json")):
                    if CLIP.match(p.stem):
                        label = json.loads(p.read_text(encoding="utf-8"))
                        out.append({"clip": p.stem, "sections": {n: bool(label[n].get("reviewed"))
                                                                 for n in SECTIONS if isinstance(label.get(n), dict)}})
                return self._json(200, out)
            if self.path.startswith("/api/label/"):
                if found := self._clip("/api/label/"):
                    return self._send(200, found[1].read_bytes(), "application/json; charset=utf-8")
                return None
            if self.path.startswith("/video/"):
                if found := self._clip("/video/"):
                    clip, path = found
                    video = find_video(videos, clip, json.loads(path.read_text(encoding="utf-8")))
                    if video is None:
                        return self._json(404, {"error": f"영상이 없다: {clip}"})
                    return self._video(video)
                return None
            return self._json(404, {"error": "없는 주소"})

        def _video(self, video: Path) -> None:
            size = video.stat().st_size
            start, end = 0, size - 1
            m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
            if m and (m[1] or m[2]):
                if m[1]:
                    start, end = int(m[1]), min(int(m[2]) if m[2] else size - 1, size - 1)
                else:
                    start = max(0, size - int(m[2]))
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.end_headers()
                    return
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            ctype = {".webm": "video/webm", ".mkv": "video/x-matroska", ".mov": "video/quicktime"}.get(
                video.suffix.lower(), "video/mp4")
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            try:
                with video.open("rb") as f:
                    f.seek(start)
                    left = end - start + 1
                    while left > 0 and (chunk := f.read(min(CHUNK, left))):
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):  # 브라우저가 다른 위치로 넘기며 끊는다
                pass

        def do_POST(self):
            if not self._allowed():
                return None
            if not self.path.startswith("/api/label/"):
                return self._json(404, {"error": "없는 주소"})
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                return self._json(415, {"error": "Content-Type은 application/json"})
            found = self._clip("/api/label/")
            if not found:
                return None
            raw = self.headers.get("Content-Length", "")
            if not raw.isdigit():
                return self._json(400, {"error": "Content-Length가 0 이상의 정수가 아니다"})
            length = int(raw)
            if length > MAX_BODY:
                return self._json(413, {"error": "너무 크다"})
            try:
                body = json.loads(self.rfile.read(length))
                label, done = body["label"], list(body.get("done") or [])
            except (ValueError, KeyError, TypeError):
                return self._json(400, {"error": "본문은 {\"label\": {...}, \"done\": [절 이름]}"})
            if msg := problem(label, done):
                return self._json(400, {"error": msg})
            write_label(found[1], mark_reviewed(label, done))
            return self._json(200, {"ok": True, "label": label})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m harness.tools.evalkit.review", description="평가 라벨 검수 화면을 띄운다.")
    ap.add_argument("labels", type=Path, help="라벨 폴더(<클립>.json, draft가 만든 초안)")
    ap.add_argument("videos", type=Path, help="영상 폴더(라벨의 video 파일)")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args(argv)
    server = make_server(args.labels, args.videos, args.port)
    print(f"검수 화면: http://127.0.0.1:{server.server_address[1]}/ (끝내려면 Ctrl+C)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
