"""백엔드 작업자 API(docs/spec/editing-worker-contract.md) 클라이언트."""

from typing import Any

import httpx

PREFIX = "/api/v1/internal/jobs"


class ApiError(RuntimeError):
    def __init__(self, status: int, error: str, detail: Any) -> None:
        super().__init__(f"{status} {error}: {detail}")
        self.status = status
        self.error = error
        self.detail = detail


class LeaseLost(ApiError):
    """작업이 더는 이 작업자 몫이 아니다. 버리고 다음 작업으로 간다."""


class JobsClient:
    def __init__(self, api_base: str, token: str, worker_id: str, *,
                 transport: httpx.BaseTransport | None = None, timeout: float = 30.0) -> None:
        self.worker_id = worker_id
        self._http = httpx.Client(base_url=api_base + PREFIX, headers={"X-Worker-Token": token},
                                  timeout=timeout, transport=transport)

    def _post(self, path: str, body: dict) -> httpx.Response:
        res = self._http.post(path, json=body)
        if res.status_code >= 400:
            try:
                data = res.json()
                error, detail = data.get("error", "HTTPError"), data.get("detail")
            except (ValueError, AttributeError):
                error, detail = "HTTPError", res.text[:500]
            cls = LeaseLost if res.status_code == 409 and error == "LeaseLost" else ApiError
            raise cls(res.status_code, error, detail)
        return res

    def claim(self, kinds: list[str] | None) -> dict | None:
        """받을 작업이 없으면 None."""
        body: dict[str, Any] = {"worker_id": self.worker_id}
        if kinds is not None:
            body["kinds"] = kinds
        res = self._post("/claim", body)
        return None if res.status_code == 204 else res.json()

    def heartbeat(self, job_id: str) -> dict:
        return self._post(f"/{job_id}/heartbeat", {"worker_id": self.worker_id}).json()

    def artifact_urls(self, job_id: str, put: list[str], get: list[str]) -> dict:
        return self._post(f"/{job_id}/artifact-urls", {"worker_id": self.worker_id, "put": put, "get": get}).json()

    def complete(self, job_id: str, result: dict) -> None:
        self._post(f"/{job_id}/complete", {"worker_id": self.worker_id, "result": result})

    def fail(self, job_id: str, error: str, retryable: bool, reason: str | None = None) -> None:
        text = (error or "알 수 없는 오류")[:2000]
        body = {"worker_id": self.worker_id, "error": text, "retryable": retryable}
        if reason is not None:  # 사유가 있을 때만 보낸다
            body["reason"] = reason
        self._post(f"/{job_id}/fail", body)

    def close(self) -> None:
        self._http.close()
