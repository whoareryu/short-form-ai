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
