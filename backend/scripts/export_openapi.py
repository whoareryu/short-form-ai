"""공개 API의 OpenAPI 문서를 파일로 쓴다. 앱(Flutter)이 이 파일로 Dart 클라이언트를 만든다.

실행: cd backend && .venv/bin/python -m scripts.export_openapi [출력 경로, 기본 openapi.json]
EXPOSE_DOCS=false(운영)여도 파일은 만든다. 생성기는 이 저장소에 설치하지 않는다(앱 쪽에서 돌린다).
"""

import argparse
import json
from pathlib import Path

from core.matrix.grid_keymaker_secret_manager import Settings, get_settings
from main import create_app


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description="OpenAPI 문서를 파일로 쓴다")
    parser.add_argument("out", nargs="?", default="openapi.json", type=Path)
    args = parser.parse_args(argv)
    schema = create_app(settings or get_settings()).openapi()
    args.out.write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{args.out}: 경로 {len(schema['paths'])}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
