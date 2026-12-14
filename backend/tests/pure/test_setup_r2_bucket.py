"""R2 버킷 설정 스크립트의 설정값 테스트(네트워크 없음)."""

import json

import pytest

from core.matrix.grid_keymaker_secret_manager import Settings
from scripts.setup_r2_bucket import bucket_config, main


def test_bucket_config_has_cors_and_lifecycle():
    config = bucket_config(["https://app.example.com", "http://localhost:3000"], retention_days=14)
    assert config["cors"] == {"CORSRules": [{
        "AllowedOrigins": ["https://app.example.com", "http://localhost:3000"],
        "AllowedMethods": ["PUT", "GET", "HEAD"],
        "AllowedHeaders": ["Content-Type"],
        "ExposeHeaders": ["ETag"],
        "MaxAgeSeconds": 3600,
    }]}
    assert config["lifecycle"] == {"Rules": [
        {"ID": "expire-projects", "Status": "Enabled", "Filter": {"Prefix": "projects/"},
         "Expiration": {"Days": 14}},
        {"ID": "expire-db-backups", "Status": "Enabled", "Filter": {"Prefix": "backups/db/"},
         "Expiration": {"Days": 30}},
        {"ID": "abort-incomplete-multipart", "Status": "Enabled", "Filter": {"Prefix": ""},
         "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1}},
    ]}


def test_bucket_config_rejects_bad_input():
    with pytest.raises(ValueError):
        bucket_config([], retention_days=14)
    with pytest.raises(ValueError):
        bucket_config(["https://a.example.com"], retention_days=0)


def test_dry_run_prints_config_without_network(capsys):
    settings = Settings(frontend_base_url="https://app.example.com/", r2_bucket="b")
    assert main(["--dry-run", "--retention-days", "7"], settings) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["bucket"] == "b"
    assert printed["cors"]["CORSRules"][0]["AllowedOrigins"] == ["https://app.example.com"]
    assert printed["lifecycle"]["Rules"][0]["Expiration"] == {"Days": 7}
