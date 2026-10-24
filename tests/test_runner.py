from __future__ import annotations

import json
from pathlib import Path

import httpx

from adaptive_constraints.domain import ModelSpec
from adaptive_constraints.model_client import ModelClient
from adaptive_constraints.runner import run_task


def test_model_client_builds_openai_request_and_passes_seed() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"id": "req-1", "echo": "secret", "choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": 4}})

    client = ModelClient(base_url="https://example.test/v1", api_key="secret", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    model = ModelSpec(id="m", name="provider/model", platform="siliconflow", temperature=0.7, max_output_tokens=20, seeds=(9,))
    response = client.generate([{"role": "user", "content": "hello"}], model, 9)
    assert seen["model"] == "provider/model"
    assert seen["seed"] == 9
    assert response.request_id == "req-1"
    assert response.usage["total_tokens"] == 4
    assert response.raw_response["echo"] == "[REDACTED]"


def test_model_client_redacts_api_key_from_timeout_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("request failed with super-secret", request=request)

    model = ModelSpec(id="m", name="provider/model", platform="siliconflow", temperature=0.7, max_output_tokens=20, seeds=(9,))
    client = ModelClient(
        base_url="https://example.test/v1",
        api_key="super-secret",
        timeout=0.01,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    try:
        client.generate([{"role": "user", "content": "hello"}], model, 9)
    except Exception as exc:
        assert "super-secret" not in str(exc)
        assert "[REDACTED]" in str(exc)
    else:  # pragma: no cover - defensive assertion
        raise AssertionError("expected timeout")


class FakeClient:
    def __init__(self, fail_round: int | None = None, failures: int = 0) -> None:
        self.calls = 0
        self.fail_round = fail_round
        self.failures = failures

    def generate(self, messages, model, seed):
        from adaptive_constraints.model_client import ModelResponse

        self.calls += 1
        round_number = self.calls
        if self.fail_round is not None and self.failures and self.fail_round <= round_number < self.fail_round + 3:
            self.failures -= 1
            raise RuntimeError("key-secret should not leak")
        return ModelResponse("draft-%s" % round_number, {"total_tokens": 1}, "req-%s" % round_number, {"choices": []}, 1, model.id, model.temperature, model.max_output_tokens, seed)


def test_run_task_writes_each_round_and_is_idempotent(tmp_path: Path) -> None:
    fake = FakeClient()
    first = run_task("B01", "C4", "model_a", 1, tmp_path, client=fake)
    assert first.status == "completed"
    assert fake.calls == 3
    assert len(list(tmp_path.glob("*/round-*.request.json"))) == 3
    assert (tmp_path / "manifest.sqlite3").exists()
    again = run_task("B01", "C4", "model_a", 1, tmp_path, client=FakeClient())
    assert again.run_id == first.run_id
    assert len((tmp_path / "manifest.json").read_text(encoding="utf-8").splitlines()) >= 3


def test_retry_and_resume_after_partial_failure(tmp_path: Path) -> None:
    failed = run_task("B01", "C4", "model_a", 1, tmp_path, client=FakeClient(fail_round=2, failures=3), max_retries=1)
    assert failed.status == "failed"
    resumed = run_task("B01", "C4", "model_a", 1, tmp_path, client=FakeClient(), resume=True)
    assert resumed.status == "completed"
