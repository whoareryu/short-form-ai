"""R2 버킷의 CORS와 수명주기 규칙을 설정한다.

실행: cd backend && .venv/bin/python -m scripts.setup_r2_bucket [--dry-run] [--retention-days 14]
R2 CORS는 정규식을 지원하지 않는다. cors_origin_regex의 출처(Vercel 프리뷰 등)는 직접 업로드할 수 없다.
"""

import argparse
import json

from apps.editing.adapter.outbound.storage.r2_object_storage import create_r2_client
from core.matrix.grid_keymaker_secret_manager import Settings, get_settings

DB_BACKUP_DAYS = 30  # backups/db/(scripts/backup_db.sh가 올리는 DB 덤프) 보관 일수


def bucket_config(origins: list[str], *, retention_days: int) -> dict:
    """버킷에 보낼 CORS·수명주기 설정."""
    if not origins:
        raise ValueError("허용 출처가 없다(FRONTEND_BASE_URL 확인)")
    if retention_days < 1:
        raise ValueError("retention_days는 1 이상")
    cors = {"CORSRules": [{
        "AllowedOrigins": origins,
        "AllowedMethods": ["PUT", "GET", "HEAD"],
        "AllowedHeaders": ["Content-Type"],
        "ExposeHeaders": ["ETag"],
        "MaxAgeSeconds": 3600,
    }]}
    lifecycle = {"Rules": [
        {"ID": "expire-projects", "Status": "Enabled", "Filter": {"Prefix": "projects/"},
         "Expiration": {"Days": retention_days}},
        {"ID": "expire-db-backups", "Status": "Enabled", "Filter": {"Prefix": "backups/db/"},
         "Expiration": {"Days": DB_BACKUP_DAYS}},
        {"ID": "abort-incomplete-multipart", "Status": "Enabled", "Filter": {"Prefix": ""},
         "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}},
    ]}
    return {"cors": cors, "lifecycle": lifecycle}


def main(argv: list[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description="R2 버킷 CORS·수명주기 설정")
    parser.add_argument("--dry-run", action="store_true", help="보낼 설정을 출력만 한다")
    parser.add_argument("--retention-days", type=int, default=14, help="projects/ 객체 보관 일수")
    args = parser.parse_args(argv)
    settings = settings or get_settings()
    config = bucket_config(settings.cors_origins, retention_days=args.retention_days)

    if args.dry_run:
        print(json.dumps({"bucket": settings.r2_bucket, **config}, ensure_ascii=False, indent=2))
        return 0
    client = create_r2_client(settings.r2_endpoint_url, settings.r2_access_key_id,
                              settings.r2_secret_access_key.get_secret_value())
    client.put_bucket_cors(Bucket=settings.r2_bucket, CORSConfiguration=config["cors"])
    client.put_bucket_lifecycle_configuration(Bucket=settings.r2_bucket, LifecycleConfiguration=config["lifecycle"])
    print(f"설정 완료: {settings.r2_bucket}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
