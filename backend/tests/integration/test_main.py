"""앱 조립 테스트: 문서 노출과 내부 API 숨김."""

from fastapi.testclient import TestClient

from core.matrix.grid_keymaker_secret_manager import Settings
from main import create_app


def test_docs_can_be_disabled():
    client = TestClient(create_app(Settings(expose_docs=False)))
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404


def test_openapi_hides_internal_routes_and_declares_enums():
    schema = TestClient(create_app(Settings(expose_docs=True))).get("/openapi.json").json()
    assert "/api/v1/projects/{project_id}/retry" in schema["paths"]
    assert not [p for p in schema["paths"] if p.startswith("/api/v1/internal")]
    status = schema["components"]["schemas"]["ProjectResponse"]["properties"]["status"]
    assert "awaiting_upload" in status["enum"]


# 공개 API가 실제로 내는 오류 응답(G-2). 401은 모든 경로(로그인 필수), 422는 모든 경로(경로 UUID·본문 검증), 503은 저장소를 쓰는 경로
_P = "/api/v1/projects"
_ERRORS = {
    ("post", _P): {401, 422, 429, 503},
    ("post", _P + "/photo"): {401, 422, 429, 503},
    ("post", _P + "/travel"): {401, 422, 429, 503},
    ("post", _P + "/diary"): {401, 422, 429, 503},
    ("get", _P): {401, 422},
    ("post", _P + "/{project_id}/upload-url"): {401, 404, 409, 422, 503},
    ("post", _P + "/{project_id}/input-upload-urls"): {401, 404, 409, 422, 503},
    ("post", _P + "/{project_id}/upload-complete"): {401, 404, 409, 422, 429, 503},
    ("post", _P + "/{project_id}/multipart-upload"): {401, 404, 409, 422, 503},
    ("post", _P + "/{project_id}/multipart-upload/parts"): {401, 404, 409, 422, 503},
    ("post", _P + "/{project_id}/multipart-upload/complete"): {401, 404, 409, 422, 429, 503},
    ("post", _P + "/{project_id}/multipart-upload/abort"): {401, 404, 409, 422, 503},
    ("get", _P + "/{project_id}"): {401, 404, 422, 503},
    ("post", _P + "/{project_id}/protagonist"): {401, 404, 409, 422, 429, 503},
    ("get", _P + "/{project_id}/transcript"): {401, 404, 422},
    ("post", _P + "/{project_id}/transcript/confirm"): {401, 404, 409, 422, 429, 503},
    ("get", _P + "/{project_id}/shorts"): {401, 404, 422, 503},
    ("post", _P + "/{project_id}/retry"): {401, 404, 409, 422, 429, 503},
    ("post", _P + "/{project_id}/shorts/{short_id}/hook-title"): {401, 404, 409, 422, 429, 503},
    ("post", _P + "/{project_id}/shorts/{short_id}/style"): {401, 404, 409, 422, 429, 503},
    ("post", _P + "/{project_id}/persons/merge"): {401, 404, 409, 422, 503},
    ("post", _P + "/{project_id}/persons/reset"): {401, 404, 409, 422, 503},
    ("post", _P + "/{project_id}/persons/split"): {401, 404, 409, 422, 503},
    ("put", _P + "/{project_id}/shorts/{short_id}/post"): {401, 404, 409, 422},
    ("put", _P + "/{project_id}/shorts/{short_id}/feedback"): {401, 404, 409, 422},
    ("delete", _P + "/{project_id}/shorts/{short_id}/feedback"): {401, 404, 422},
    ("post", _P + "/{project_id}/shorts/{short_id}/download"): {401, 404, 409, 422},
    ("put", _P + "/{project_id}/training-consent"): {401, 404, 422, 503},
}


def _ref(response: dict) -> str:
    return response["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]


def test_openapi_declares_error_responses_with_common_body():
    schema = create_app(Settings(expose_docs=True)).openapi()
    public = {(m, p) for p, ops in schema["paths"].items() if p.startswith(_P) for m in ops}
    assert public == set(_ERRORS)
    for (method, path), codes in _ERRORS.items():
        responses = schema["paths"][path][method]["responses"]
        declared = {int(c) for c in responses if int(c) >= 400}
        assert declared == codes, (method, path)
        for code in codes:
            expected = "ValidationErrorResponse" if code == 422 else "ErrorResponse"
            assert _ref(responses[str(code)]) == expected, (method, path, code)

    components = schema["components"]["schemas"]
    error = components["ErrorResponse"]
    assert error["required"] == ["error", "detail"]
    assert error["properties"]["error"]["type"] == error["properties"]["detail"]["type"] == "string"
    assert "HTTPValidationError" not in components  # FastAPI 기본 422 형식은 실제 본문과 달라 쓰지 않는다
    detail = components["ValidationErrorResponse"]["properties"]["detail"]
    assert {"type": "string"} in detail["anyOf"]  # 도메인 검증 오류는 문자열
    assert any(s.get("type") == "array" for s in detail["anyOf"])  # 요청 검증 오류는 배열
