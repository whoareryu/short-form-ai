"""전역 HTTP 처리 테스트: 오류 본문, 본문 크기 상한, CORS, 처리되지 않은 오류."""

import logging

import pytest
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient
from pydantic import BaseModel

from core.matrix.grid_keymaker_secret_manager import Settings
from core.matrix.grid_sentinel_http_manager import install_http

ORIGIN = "https://app.example.com"
SETTINGS = Settings(
    frontend_base_url=f"{ORIGIN}/,http://localhost:3000",
    cors_origin_regex=r"https://[a-z0-9-]+\.vercel\.app",
    max_request_bytes=100,
    max_internal_request_bytes=1000,
    worker_token="w" * 32,
)
WORKER = {"X-Worker-Token": "w" * 32}


class Body(BaseModel):
    n: int


def build_app() -> FastAPI:
    app = FastAPI()
    install_http(app, SETTINGS)

    @app.post("/echo")
    def echo(body: Body) -> Body:
        return body

    @app.post("/api/v1/internal/echo")
    def internal_echo(body: dict) -> dict:
        return {"size": len(str(body))}

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("비밀 내부 정보")

    return app


@pytest.fixture
def client() -> TestClient:
    return TestClient(build_app())


def test_validation_error_body(client):
    res = client.post("/echo", json={"n": "not-a-number"})
    assert res.status_code == 422
    assert res.json()["error"] == "ValidationError"
    [error] = res.json()["detail"]
    assert error["loc"] == ["body", "n"] and "input" not in error


def test_http_errors_use_common_body(client):
    res = client.get("/nowhere")
    assert res.status_code == 404 and res.json() == {"error": "HTTPError", "detail": "Not Found"}
    res = client.get("/echo")
    assert res.status_code == 405 and res.json()["error"] == "HTTPError"


def test_unexpected_error_is_500_json_with_cors(client, caplog):
    with caplog.at_level(logging.ERROR):
        res = client.get("/boom", headers={"Origin": ORIGIN})
    assert res.status_code == 500
    assert res.json() == {"error": "InternalError", "detail": "서버 오류"}
    assert res.headers["access-control-allow-origin"] == ORIGIN
    assert "비밀 내부 정보" not in res.text
    assert any(r.exc_info and "비밀 내부 정보" in str(r.exc_info[1]) for r in caplog.records)


def test_body_over_limit_is_413_with_cors(client):
    res = client.post("/echo", content=b'{"n": 1}' + b" " * 100, headers={
        "Content-Type": "application/json", "Origin": ORIGIN})
    assert res.status_code == 413 and res.json()["error"] == "HTTPError"
    assert res.headers["access-control-allow-origin"] == ORIGIN
    assert client.post("/echo", json={"n": 1}).status_code == 200


def test_internal_routes_have_larger_limit_with_worker_token(client):
    body = {"k": "x" * 500}
    assert client.post("/api/v1/internal/echo", json=body, headers=WORKER).status_code == 200
    res = client.post("/api/v1/internal/echo", json={"k": "x" * 1000}, headers=WORKER)
    assert res.status_code == 413


@pytest.mark.parametrize("headers", [{}, {"X-Worker-Token": "wrong"}])
def test_internal_routes_without_valid_token_get_public_limit(client, headers):
    """인증 전에 큰 본문을 끝까지 읽지 않도록, 토큰이 맞을 때만 큰 상한을 쓴다."""
    res = client.post("/api/v1/internal/echo", json={"k": "x" * 500}, headers=headers)
    assert res.status_code == 413


def test_chunked_body_over_limit_is_413(client):
    def chunks():
        yield b'{"n": 1'
        yield b" " * 200
        yield b"}"

    res = client.post("/echo", content=chunks(), headers={"Content-Type": "application/json"})
    assert res.status_code == 413 and res.json()["error"] == "HTTPError"


@pytest.mark.parametrize("origin", [ORIGIN, "http://localhost:3000", "https://my-app-git-x.vercel.app"])
def test_preflight_allows_configured_origins(client, origin):
    res = client.options("/echo", headers={
        "Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert res.status_code == 200
    assert res.headers["access-control-allow-origin"] == origin
    assert res.headers["access-control-allow-credentials"] == "true"  # 로그인 세션 쿠키


def test_preflight_rejects_other_origins(client):
    res = client.options("/echo", headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "POST"})
    assert res.status_code == 400
    assert "access-control-allow-origin" not in res.headers


SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "strict-transport-security": "max-age=63072000",
}


def build_header_app() -> FastAPI:
    app = FastAPI()
    install_http(app, SETTINGS)

    @app.get("/plain")
    def plain() -> dict:
        return {}

    @app.get("/api/v1/auth/me")
    def me() -> dict:
        return {}

    @app.get("/api/v1/admin/stats")
    def admin_stats() -> dict:
        return {}

    @app.get("/api/v1/admin/own")
    def own_headers(response: Response) -> dict:
        response.headers["Cache-Control"] = "private, max-age=5"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        return {}

    return app


@pytest.mark.parametrize("path", ["/plain", "/api/v1/auth/me", "/api/v1/admin/stats", "/missing"])
def test_security_headers_on_every_response(path):
    res = TestClient(build_header_app()).get(path)
    for name, value in SECURITY_HEADERS.items():
        assert res.headers[name] == value


def test_security_headers_on_unhandled_error():
    res = TestClient(build_app(), raise_server_exceptions=False).get("/boom")
    assert res.status_code == 500 and res.headers["x-frame-options"] == "DENY"


def test_security_headers_harmless_on_local_http():
    res = TestClient(build_header_app(), base_url="http://localhost:8000").get("/plain")
    assert res.status_code == 200 and res.headers["strict-transport-security"] == "max-age=63072000"


@pytest.mark.parametrize("path", ["/api/v1/auth/me", "/api/v1/admin/stats"])
def test_private_paths_are_no_store(path):
    assert TestClient(build_header_app()).get(path).headers["cache-control"] == "no-store"


def test_plain_path_has_no_cache_control():
    assert "cache-control" not in TestClient(build_header_app()).get("/plain").headers


def test_existing_headers_are_not_overwritten():
    res = TestClient(build_header_app()).get("/api/v1/admin/own")
    assert res.headers["cache-control"] == "private, max-age=5" and res.headers["x-frame-options"] == "SAMEORIGIN"


# Origin 검사: 쿠키 세션으로 상태를 바꾸는 요청은 허용 출처에서만 받는다(CSRF 방어)
COOKIE = {"cutpick_session": "s"}
EVIL = "https://evil.example.com"


def build_origin_app() -> FastAPI:
    app = FastAPI()
    install_http(app, SETTINGS)
    for path in ("/api/v1/projects", "/api/v1/internal/jobs/claim", "/api/instagram/webhook"):
        app.add_api_route(path, lambda: {"ok": True}, methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    return app


@pytest.fixture
def origin_client() -> TestClient:
    return TestClient(build_origin_app())


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize("origin", [ORIGIN, "http://localhost:3000", "https://pr-1.vercel.app"])
def test_cookie_write_from_allowed_origin_passes(origin_client, method, origin):
    origin_client.cookies.update(COOKIE)
    res = origin_client.request(method, "/api/v1/projects", headers={"Origin": origin})
    assert res.status_code == 200


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize("origin", [EVIL, "null", "https://pr-1.vercel.app.evil.com", f"{ORIGIN}.evil.com"])
def test_cookie_write_from_other_origin_is_403(origin_client, method, origin):
    origin_client.cookies.update(COOKIE)
    res = origin_client.request(method, "/api/v1/projects", headers={"Origin": origin})
    assert res.status_code == 403 and res.json()["error"] == "origin_forbidden"


@pytest.mark.parametrize("referer, status", [
    (f"{ORIGIN}/projects/1?x=y", 200),
    (f"{EVIL}/page", 403),
    ("not a url", 403),
])
def test_referer_is_checked_when_origin_missing(origin_client, referer, status):
    origin_client.cookies.update(COOKIE)
    assert origin_client.post("/api/v1/projects", headers={"Referer": referer}).status_code == status


def test_origin_wins_over_referer(origin_client):
    origin_client.cookies.update(COOKIE)
    res = origin_client.post("/api/v1/projects", headers={"Origin": EVIL, "Referer": f"{ORIGIN}/"})
    assert res.status_code == 403


def test_cookie_write_without_origin_or_referer_passes(origin_client):
    """브라우저는 교차 출처 POST에 Origin을 늘 붙인다. 둘 다 없으면 브라우저 밖 클라이언트로 보고 통과시킨다."""
    origin_client.cookies.update(COOKIE)
    assert origin_client.post("/api/v1/projects").status_code == 200


def test_safe_methods_are_not_checked(origin_client):
    origin_client.cookies.update(COOKIE)
    assert origin_client.get("/api/v1/projects", headers={"Origin": EVIL}).status_code == 200


def test_bearer_only_request_is_not_checked(origin_client):
    res = origin_client.post("/api/v1/projects", headers={"Origin": EVIL, "Authorization": "Bearer t"})
    assert res.status_code == 200


def test_request_without_session_cookie_is_not_checked(origin_client):
    origin_client.cookies.update({"other": "x"})
    assert origin_client.post("/api/v1/projects", headers={"Origin": EVIL}).status_code == 200


def test_cookie_with_bearer_is_still_checked(origin_client):
    """쿠키가 있으면 세션은 쿠키로 확인된다(session_token이 쿠키를 먼저 본다)."""
    origin_client.cookies.update(COOKIE)
    res = origin_client.post("/api/v1/projects", headers={"Origin": EVIL, "Authorization": "Bearer t"})
    assert res.status_code == 403


@pytest.mark.parametrize("path", ["/api/v1/internal/jobs/claim", "/api/instagram/webhook"])
def test_worker_and_webhook_paths_are_excluded(origin_client, path):
    origin_client.cookies.update(COOKIE)
    assert origin_client.post(path, headers={"Origin": EVIL}).status_code == 200


def test_origin_403_has_security_headers(origin_client):
    origin_client.cookies.update(COOKIE)
    res = origin_client.post("/api/v1/projects", headers={"Origin": EVIL})
    assert res.status_code == 403 and res.headers["X-Content-Type-Options"] == "nosniff"
