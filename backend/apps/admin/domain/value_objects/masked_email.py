"""이메일 가림(설계 docs/design/admin-dashboard.md 2.3). 가림은 서버가 하고 원문은 브라우저로 보내지 않는다."""

SHOWN = 2  # 로컬부 앞에서 보이는 글자 수


def mask_email(email: str | None) -> str | None:
    """`abcd@gmail.com` → `ab***@gmail.com`. 로컬부가 2자 이하면 첫 1자만 보인다. 없으면 None."""
    if not email:
        return None
    local, at, domain = email.strip().rpartition("@")
    if not at or not local:
        return "***"
    shown = local[:SHOWN] if len(local) > SHOWN else local[:1]
    return f"{shown}***@{domain}"
