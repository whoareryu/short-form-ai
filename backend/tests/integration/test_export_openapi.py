"""OpenAPI 내보내기 스크립트. 앱이 이 파일로 Dart 클라이언트를 만든다."""

import json

from core.matrix.grid_keymaker_secret_manager import Settings
from scripts.export_openapi import main


def test_writes_openapi_with_app_endpoints_even_when_docs_are_off(tmp_path):
    out = tmp_path / "openapi.json"
    assert main([str(out)], settings=Settings(expose_docs=False)) == 0  # 운영 설정에서도 파일은 만든다
    schema = json.loads(out.read_text(encoding="utf-8"))
    assert schema["openapi"].startswith("3.")
    paths = schema["paths"]
    assert "get" in paths["/api/v1/projects"] and "post" in paths["/api/v1/auth/{provider}/token"]
    assert not [p for p in paths if p.startswith("/api/v1/internal")]
