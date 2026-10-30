from __future__ import annotations

import concurrent.futures
import hashlib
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
    model = ModelSpec(id="m", name="provider/model", platform="deepseek", temperature=0.7, max_output_tokens=20, seeds=(9,))
    response = client.generate([{"role": "user", "content": "hello"}], model, 9)
    assert seen["model"] == "provider/model"
    assert seen["seed"] == 9
    assert response.request_id == "req-1"
    assert response.usage["total_tokens"] == 4
    assert response.raw_response["echo"] == "[REDACTED]"


def test_model_client_redacts_api_key_from_timeout_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("request failed with super-secret", request=request)

    model = ModelSpec(id="m", name="provider/model", platform="deepseek", temperature=0.7, max_output_tokens=20, seeds=(9,))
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


def test_model_client_ignores_malformed_no_proxy(monkeypatch) -> None:
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,::1,[::1]")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:7897")
    client = ModelClient(api_key="test-key")
    assert client.proxy == "http://127.0.0.1:7897"
    http_client = client._new_http_client()
    http_client.close()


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


class RecordingClient(FakeClient):
    def __init__(self) -> None:
        super().__init__()
        self.message_counts: list[int] = []
        self.system_counts: list[int] = []

    def generate(self, messages, model, seed):
        self.message_counts.append(len(messages))
        self.system_counts.append(sum(1 for message in messages if message.role == "system"))
        return super().generate(messages, model, seed)


def test_multi_round_history_is_linear_and_does_not_duplicate_system(tmp_path: Path) -> None:
    client = RecordingClient()
    manifest = run_task("B01", "C4", "model_a", 1, tmp_path, client=client)
    assert manifest.status == "completed"
    assert client.message_counts == [2, 4, 6]
    assert client.system_counts == [1, 1, 1]


def test_c2_history_is_linear_and_does_not_duplicate_fixed_script(tmp_path: Path) -> None:
    client = RecordingClient()
    manifest = run_task("B01", "C2", "model_a", 1, tmp_path, client=client)
    assert manifest.status == "completed"
    assert client.message_counts == [6, 10, 14]
    assert client.system_counts == [1, 1, 1]


def test_each_call_records_hash_config_id_and_timestamp(tmp_path: Path) -> None:
    manifest = run_task("B01", "C4", "model_a", 1, tmp_path, client=FakeClient())
    assert manifest.status == "completed"
    config_path = Path("configs/experiment.json")
    config_hash = hashlib.sha256(config_path.read_bytes()).hexdigest()
    config_model = json.loads(config_path.read_text(encoding="utf-8"))["models"][0]
    assert manifest.config_sha256 == config_hash
    run_dir = next(path for path in tmp_path.iterdir() if path.is_dir())
    for number in range(1, 4):
        request = json.loads((run_dir / f"round-{number:02d}.request.json").read_text(encoding="utf-8"))
        response = json.loads((run_dir / f"round-{number:02d}.response.json").read_text(encoding="utf-8"))
        for payload in (request, response):
            assert payload["config_sha256"] == config_hash
            assert payload["config_id"] == config_model["id"]
            assert payload["model"] == config_model["name"]
            assert payload["platform"] == config_model["platform"]
            assert payload["timestamp"]
        assert response["error"] is None
        assert response["usage"]["total_tokens"] == 1
        assert response["elapsed_ms"] == 1
        assert response["raw_response"] == {"choices": []}


def test_parallel_runs_share_manifest_safely(tmp_path: Path) -> None:
    def work(condition: str):
        return run_task("B01", condition, "model_a", 1, tmp_path, client=FakeClient())

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(work, ["C1", "C2", "C3", "C4"]))

    assert all(result.status == "completed" for result in results)
    records = [
        json.loads(line)
        for line in (tmp_path / "manifest.json").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    latest: dict[str, str] = {}
    for record in records:
        latest[str(record["run_id"])] = str(record["status"])
    assert len(latest) == 4
    assert set(latest.values()) == {"completed"}
    assert (tmp_path / "manifest.sqlite3").exists()
    for result in results:
        run_dir = tmp_path / result.run_id
        for number in range(1, 4):
            json.loads((run_dir / f"round-{number:02d}.request.json").read_text(encoding="utf-8"))
            json.loads((run_dir / f"round-{number:02d}.response.json").read_text(encoding="utf-8"))
