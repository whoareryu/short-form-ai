"""리소스·할당량 화면의 고정 한도. 바뀌면 출처를 다시 보고 고친다(2026-12-24 기준)."""

# Cloudflare R2 무료 사용량(월). 출처: https://developers.cloudflare.com/r2/pricing/
R2_PRICING_URL = "https://developers.cloudflare.com/r2/pricing/"
R2_FREE_STORAGE_BYTES = 10 * 1000**3  # 10 GB-month
R2_FREE_CLASS_A_OPS = 1_000_000  # 쓰기·목록(Class A) 월 100만 회
R2_FREE_CLASS_B_OPS = 10_000_000  # 읽기(Class B) 월 1,000만 회

# Cloudflare 속도 제한 규칙은 API 토큰이 없어 읽지 않는다. 출처: https://developers.cloudflare.com/waf/rate-limiting-rules/
CLOUDFLARE_RATE_LIMIT_URL = "https://developers.cloudflare.com/waf/rate-limiting-rules/"
CLOUDFLARE_RATE_LIMIT_NOTE = "Cloudflare 대시보드에서 관리(API 토큰이 설정에 없어 읽지 않는다)"

# 인스타 토큰 교체 주기. devlog의 토큰 나이 알림(devlog/tokenage.py LIFE_DAYS)과 같은 값
IG_TOKEN_LIFE_DAYS = 90
