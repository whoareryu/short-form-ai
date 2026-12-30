"""LLM 평가 사례 검수 화면: 자막 목록에서 좋은/피할 구간, 말 판정, 고유명사를 고치고 저장한다.
계획 docs/plans/llm-eval-set.md 3.4, 설계 docs/design/eval-harness.md 7장.

    worker/.venv/bin/python -m harness.tools.evalkit.llm_review <사례 폴더> [--port 8766]

평가 라벨 검수 화면(review.py)과 같은 규칙이다: 127.0.0.1에서만 열고, Host는 이 포트의 127.0.0.1·localhost만, Origin이
있으면 같은 출처만, 저장은 Content-Type: application/json만 받는다. 저장은 사례의 expect만 바꾼다(자막·얼굴 비율은
사례 파일 그대로 둔다). 검수 표시는 서버가 정한다: "검수 완료"로 고른 절만 "confirmed"·"reviewed"가 true가 되고 나머지
절은 보낸 값과 상관없이 false가 된다.
"""

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from harness.tools.evalkit import llmcase

HTML = Path(__file__).with_name("llm_review.html")
MAX_BODY = 5 * 1024 * 1024


def mark_reviewed(case: dict, done: list[str]) -> dict:
    for name in llmcase.SECTIONS:
        sec = case["expect"].get(name)
        if isinstance(sec, dict):
            sec["confirmed"] = sec["reviewed"] = name in done
    return case


def save(path: Path, expect, done: list[str]) -> tuple[dict | None, str | None]:
    """사례 파일의 expect만 바꿔 저장한다. (저장한 사례, 오류)."""
    case = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(expect, dict):
        return None, "expect는 JSON 객체여야 한다"
    case["expect"] = expect
    if msg := llmcase.problem(case, done):
        return None, msg
    llmcase.write_json(path, mark_reviewed(case, done))
    return case, None


def make_server(cases: Path, port: int = 8766) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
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

        def _allowed(self) -> bool:
            port = self.server.server_address[1]
            host = self.headers.get("Host", "")
            origin = self.headers.get("Origin")
            if host not in (f"127.0.0.1:{port}", f"localhost:{port}") or (origin and origin != f"http://{host}"):
                self._json(403, {"error": "로컬 검수 화면에서만 부를 수 있다"})
                return False
            return True

        def _case(self) -> Path | None:
            cid = unquote(self.path[len("/api/case/"):].split("?")[0])
            path = cases / f"{cid}.json"
            if not llmcase.CASE_ID.match(cid) or not path.is_file():
                self._json(404, {"error": f"사례가 없다: {cid}"})
                return None
            return path

        def do_GET(self):
            if not self._allowed():
                return None
            if self.path in ("/", "/index.html"):
                return self._send(200, HTML.read_bytes(), "text/html; charset=utf-8")
            if self.path == "/api/cases":
                out = []
                for p in sorted(cases.glob("*.json")):
                    if llmcase.CASE_ID.match(p.stem):
                        c = json.loads(p.read_text(encoding="utf-8"))
                        out.append({"id": p.stem, "source": c.get("source"),
                                    "sections": {s: llmcase.reviewed(c, s) for s in llmcase.SECTIONS}})
                return self._json(200, out)
            if self.path.startswith("/api/case/"):
                if path := self._case():
                    return self._send(200, path.read_bytes(), "application/json; charset=utf-8")
                return None
            return self._json(404, {"error": "없는 주소"})

        def do_POST(self):
            if not self._allowed():
                return None
            if not self.path.startswith("/api/case/"):
                return self._json(404, {"error": "없는 주소"})
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                return self._json(415, {"error": "Content-Type은 application/json"})
            path = self._case()
            if not path:
                return None
            raw = self.headers.get("Content-Length", "")
            if not raw.isdigit() or int(raw) > MAX_BODY:
                return self._json(400, {"error": "Content-Length가 틀렸거나 너무 크다"})
            try:
                body = json.loads(self.rfile.read(int(raw)))
                expect, done = body["expect"], list(body.get("done") or [])
            except (ValueError, KeyError, TypeError):
                return self._json(400, {"error": "본문은 {\"expect\": {...}, \"done\": [절 이름]}"})
            case, msg = save(path, expect, done)
            if msg:
                return self._json(400, {"error": msg})
            return self._json(200, {"ok": True, "case": case})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m harness.tools.evalkit.llm_review", description="LLM 평가 사례 검수 화면")
    ap.add_argument("cases", type=Path, help="사례 폴더(llmcase extract·llm_draft가 만든 것)")
    ap.add_argument("--port", type=int, default=8766)
    args = ap.parse_args(argv)
    server = make_server(args.cases, args.port)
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
