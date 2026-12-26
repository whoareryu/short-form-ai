"""인스타 그래프 API 사용률. GET /me?fields=id 하나를 부르고 응답 헤더의 사용률(%)을 읽는다.

토큰은 Authorization 헤더로만 보낸다(주소에 넣으면 httpx 로그에 남는다). 오류 글에는 상태와 오류 코드만 넣는다.
X-App-Usage: {"call_count", "total_cputime", "total_time"}
X-Business-Use-Case-Usage: {"<비즈니스 ID>": [{"type", "call_count", ..., "estimated_time_to_regain_access"}]}
비즈니스 ID는 화면에 내지 않는다.
"""

import json

import httpx

from apps.admin.adapter.outbound.cache.ttl_cache import TtlCache
from apps.admin.app.dtos.resource_dtos import GraphUsage, UsageMetrics
from apps.admin.app.ports.output.clock import Clock
from apps.admin.app.ports.output.graph_usage_reader import GraphUsageReader
from apps.admin.domain.errors import ResourceUnavailable

URL = "https://graph.facebook.com/v27.0/me"
TIMEOUT_SECONDS = 1.5  # 조립 지점이 만드는 클라이언트의 시간 제한
CACHE_SECONDS = 60


def _json(raw: str | None) -> object:
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


def _metrics(item: object) -> UsageMetrics | None:
    return UsageMetrics.model_validate(item) if isinstance(item, dict) else None


class GraphApiUsageReader(GraphUsageReader):
    def __init__(self, token: str, client: httpx.Client, clock: Clock, cache: TtlCache[GraphUsage]) -> None:
        self._token = token
        self._client = client
        self._clock = clock
        self._cache = cache

    def usage(self) -> GraphUsage:
        if not self._token:
            raise ResourceUnavailable("인스타 토큰(IG_MESSAGING_TOKEN)이 설정되지 않았다")
        return self._cache.get(self._measure)

    def _measure(self) -> GraphUsage:
        try:
            res = self._client.get(URL, params={"fields": "id"}, headers={"Authorization": f"Bearer {self._token}"})
        except httpx.HTTPError as e:
            raise ResourceUnavailable(f"그래프 연결 실패({type(e).__name__})") from None
        if res.status_code != 200:
            body = _json(res.text)
            code = body.get("error", {}).get("code") if isinstance(body, dict) else None
            raise ResourceUnavailable(f"그래프 응답 {res.status_code}" + (f" (코드 {code})" if isinstance(code, int) else ""))
        business = _json(res.headers.get("x-business-use-case-usage"))
        items = [m for v in business.values() if isinstance(v, list) for m in map(_metrics, v) if m] \
            if isinstance(business, dict) else []
        return GraphUsage(app=_metrics(_json(res.headers.get("x-app-usage"))), business=items,
                          measured_at=self._clock.now())
