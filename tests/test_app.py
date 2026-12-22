import json
import sys
from pathlib import Path

import pytest
import httpx
from fastapi.testclient import TestClient
from strands import Agent
from strands.models.model import Model
from strands.session import FileSessionManager

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server

HEADERS = {"X-Harness-Client": "1"}


class FixtureModel(Model):
    """Deterministic provider for checking real SDK persistence without AWS charges."""
    def __init__(self):
        self.seen = []

    def get_config(self):
        return {"model_id": "fixture", "context_window_limit": 200000}

    def update_config(self, **kwargs):
        pass

    async def structured_output(self, *args, **kwargs):
        raise NotImplementedError
        yield

    async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs):
        self.seen = json.loads(json.dumps(messages))
        answer = "Reviewed the synthetic packet."
        yield {"messageStart": {"role": "assistant"}}
        yield {"contentBlockStart": {"start": {}, "contentBlockIndex": 0}}
        yield {"contentBlockDelta": {"delta": {"text": answer}, "contentBlockIndex": 0}}
        yield {"contentBlockStop": {"contentBlockIndex": 0}}
        yield {"messageStop": {"stopReason": "end_turn"}}
        yield {"metadata": {"usage": {"inputTokens": 10, "outputTokens": 8, "totalTokens": 18}, "metrics": {"latencyMs": 1}}}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "DATA", tmp_path / "data")
    server.MODEL_CACHE.clear()
    server.ACTIVE.clear()
    server.TAKEOVERS.clear()
    async def catalog(config, refresh=False):
        return {"models": [{"id": "fixture", "name": "Fixture", "provider": "Test", "route": "Single region"}], "preferred": "fixture"}
    monkeypatch.setattr(server, "models_for", catalog)
    with TestClient(server.app) as client:
        yield client


def session(client):
    return client.post("/api/sessions", json={}, headers=HEADERS).json()


def test_history_draft_rename_delete_persist(client):
    one = session(client)
    client.patch("/api/sessions/" + one["id"], json={"draft": "Unsaved incident", "title": "FROI review"}, headers=HEADERS)
    server.initialize()  # startup again must preserve existing state
    restored = client.get("/api/sessions/" + one["id"]).json()
    assert restored["title"] == "FROI review" and restored["draft"] == "Unsaved incident"
    assert client.get("/api/sessions").json()[0]["id"] == one["id"]
    assert client.delete("/api/sessions/" + one["id"], headers=HEADERS).status_code == 200
    assert client.get("/api/sessions/" + one["id"]).status_code == 404


def test_request_boundaries(client):
    assert client.post("/api/sessions", json={}).status_code == 403
    assert client.post("/api/sessions", json={}, headers={**HEADERS, "Origin": "https://untrusted.example"}).status_code == 403
    assert client.get("/api/settings", headers={"Host": "untrusted.example"}).status_code == 400
    assert client.get("/api/settings").headers["cache-control"] == "no-store"


@pytest.mark.parametrize("config", [
    {}, {"mcpServers": []}, {"mcpServers": {"bad name": {"command": "python"}}},
    {"mcpServers": {"demo": {"command": "python", "args": "script.py"}}},
    {"mcpServers": {"demo": {"url": "http://untrusted.example/mcp"}}},
    {"mcpServers": {"demo": {"url": "https://user:secret@example.com/mcp"}}},
    {"mcpServers": {"demo": {"command": "python", "url": "https://example.com"}}},
    {"mcpServers": {"demo": {"url": "https://example.com", "transport": "sse"}}},
])
def test_invalid_mcp_never_saved(client, config):
    before = client.get("/api/settings").json()
    response = client.put("/api/settings", json={**before, "mcp": config}, headers=HEADERS)
    assert response.status_code == 422
    assert client.get("/api/settings").json()["mcp"] == before["mcp"]


def test_both_transport_configurations_and_disable(client):
    config = {"mcpServers": {"local": {"command": "python", "args": ["test.py"], "enabled": False},
                             "remote": {"type": "http", "url": "https://example.com/mcp", "headers": {"Authorization": "Bearer ${TOKEN}"}}}}
    body = client.get("/api/settings").json()
    assert client.put("/api/settings", json={**body, "mcp": config}, headers=HEADERS).status_code == 200
    server.initialize()
    assert server.settings()["mcp"] == config


def test_environment_references(monkeypatch):
    monkeypatch.setenv("TEST_MCP_TOKEN", "synthetic")
    assert server.expand_env("Bearer ${TEST_MCP_TOKEN}") == "Bearer synthetic"
    monkeypatch.delenv("MISSING_MCP_TEST", raising=False)
    with pytest.raises(ValueError, match="Set environment"):
        server.expand_env("${MISSING_MCP_TEST}")


@pytest.mark.parametrize("new_model_enabled", [True, False])
def test_catalog_uses_active_streaming_models_and_profiles(monkeypatch, new_model_enabled):
    base = {"modelId": "anthropic.claude-sonnet-5-5", "modelName": "Claude Sonnet 5.5", "providerName": "Anthropic",
            "responseStreamingSupported": True, "modelLifecycle": {"status": "ACTIVE"}, "inferenceTypesSupported": []}
    class FakeBedrock:
        def get_foundation_model_availability(self, **kwargs):
            enabled = new_model_enabled or kwargs["modelId"] != base["modelId"]
            return {"agreementAvailability": {"status": "AVAILABLE" if enabled else "NOT_AVAILABLE"}, "authorizationStatus": "AUTHORIZED",
                    "entitlementAvailability": "AVAILABLE", "regionAvailability": "AVAILABLE"}
        def list_foundation_models(self, **kwargs):
            return {"modelSummaries": [base, {**base, "modelId": "anthropic.claude-sonnet-5", "modelName": "Claude Sonnet 5"}, {**base, "modelId": "old", "modelLifecycle": {"status": "LEGACY"}}]}
        def get_paginator(self, name):
            assert name == "list_inference_profiles"
            return self
        def paginate(self):
            for prefix in ["global", "us"]:
                yield {"inferenceProfileSummaries": [{"status": "ACTIVE", "type": "SYSTEM_DEFINED",
                    "inferenceProfileId": prefix+"."+base["modelId"], "inferenceProfileName": prefix+" Sonnet 5.5",
                    "models": [{"modelArn": "arn:aws:bedrock:us-east-1::foundation-model/"+base["modelId"]}]}]}
            yield {"inferenceProfileSummaries": [{"status": "ACTIVE", "type": "SYSTEM_DEFINED",
                "inferenceProfileId": "us.anthropic.claude-sonnet-5", "inferenceProfileName": "US Sonnet 5",
                "models": [{"modelArn": "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-sonnet-5"}]}]}
    class FakeSession:
        def client(self, *args, **kwargs):
            return FakeBedrock()
    monkeypatch.setattr(server, "aws_session", lambda config: FakeSession())
    result = server.discover_models({"profile": "", "region": "us-east-1"})
    assert len(result["models"]) == 3
    assert result["preferred"] == ("us.anthropic.claude-sonnet-5-5" if new_model_enabled else "us.anthropic.claude-sonnet-5")


def test_stream_and_real_sdk_session_resume(client, monkeypatch):
    seen = []
    def fixture_agent(config, session_id, stack):
        model = FixtureModel()
        seen.append(model)
        return Agent(model=model, agent_id="main", callback_handler=None,
                     session_manager=FileSessionManager(session_id=session_id, storage_dir=str(server.DATA / "checkpoints")))
    monkeypatch.setattr(server, "open_agent", fixture_agent)
    one = session(client)
    for text in ["My synthetic incident number is TEST-123", "Recall my incident number"]:
        response = client.post(f"/api/sessions/{one['id']}/chat", json={"message": text}, headers=HEADERS)
        events = [json.loads(line) for line in response.text.splitlines()]
        assert response.status_code == 200
        assert any(event["type"] == "text" for event in events)
        assert events[-1] == {"type": "done", "status": "complete"}
    assert any("TEST-123" in str(message) for message in seen[-1].seen)
    restored = client.get("/api/sessions/" + one["id"]).json()
    assert len(restored["messages"]) == 4
    assert restored["messages"][-1]["content"] == "Reviewed the synthetic packet."
    assert restored["draft"] == ""
    assert not server.ACTIVE


def test_stream_failure_keeps_user_message_and_releases_run(client, monkeypatch):
    def fail(*args):
        raise ValueError("MCP server demo could not connect")
    monkeypatch.setattr(server, "open_agent", fail)
    one = session(client)
    response = client.post(f"/api/sessions/{one['id']}/chat", json={"message": "Synthetic question"}, headers=HEADERS)
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[-1]["status"] == "error"
    assert any(e["type"] == "error" for e in events)
    assert client.get("/api/sessions/"+one["id"]).json()["messages"][-1]["status"] == "error"
    assert not server.ACTIVE


def test_busy_prevents_settings_and_deletion(client):
    one = session(client)
    import threading
    server.ACTIVE[one["id"]] = threading.Event()
    assert client.put("/api/settings", json=client.get("/api/settings").json(), headers=HEADERS).status_code == 409
    assert client.delete("/api/sessions/"+one["id"], headers=HEADERS).status_code == 409
    assert client.post("/api/sessions/"+one["id"]+"/stop", headers=HEADERS).status_code == 200
    assert server.ACTIVE[one["id"]].is_set()


def test_stop_interrupts_active_sdk_turn(client, monkeypatch):
    import asyncio
    import threading
    from concurrent.futures import ThreadPoolExecutor
    started = threading.Event()
    class WaitingModel(FixtureModel):
        async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs):
            started.set()
            while not kwargs["cancel_signal"].is_set():
                await asyncio.sleep(0.01)
            yield {"messageStart": {"role": "assistant"}}
    monkeypatch.setattr(server, "open_agent", lambda *args: Agent(model=WaitingModel(), callback_handler=None))
    one = session(client)
    with ThreadPoolExecutor(max_workers=1) as pool:
        response = pool.submit(client.post, f"/api/sessions/{one['id']}/chat",
                               json={"message": "Wait for cancellation"}, headers=HEADERS)
        assert started.wait(5)
        assert client.post(f"/api/sessions/{one['id']}/stop", headers=HEADERS).status_code == 200
        events = [json.loads(line) for line in response.result(timeout=5).text.splitlines()]
    assert events[-1]["status"] == "stopped"
    assert not server.ACTIVE


def test_stdio_mcp_probe_and_call():
    config = {"mcpServers": {"demo": {"command": sys.executable,
              "args": [str(server.ROOT / "examples/demo_mcp.py")]}}}
    report = server.probe_mcp(config)
    assert report[0]["status"] == "connected", report
    assert set(report[0]["tools"]) == {"demo_echo", "demo_insurance_checklist"}
    with server.make_mcp("demo", config["mcpServers"]["demo"]) as client:
        result = client.call_tool_sync("test-call", "echo", {"message": "synthetic test"})
        assert "synthetic test" in str(result)


def test_mcp_probe_explains_wrapped_connection_failure_without_secrets(monkeypatch):
    class FailedClient:
        def __enter__(self):
            try:
                raise ExceptionGroup("transport", [httpx.ConnectError("secret-token-in-url")])
            except ExceptionGroup as error:
                raise RuntimeError("client failed to initialize") from error
        def __exit__(self, *args):
            pass
    monkeypatch.setattr(server, "make_mcp", lambda *args: FailedClient())
    report = server.probe_mcp({"mcpServers": {"gw-billing-center-mcp": {"type": "http", "url": "http://127.0.0.1:8002/mcp?token=private"}}})[0]
    assert "127.0.0.1:8002" in report["error"]
    assert "could not connect" in report["error"].lower()
    assert "start" in report["error"].lower()
    assert "secret" not in report["error"] and "private" not in report["error"] and "token" not in report["error"]


def test_local_tool_opt_in_persists_and_releases_old_helpers(client, monkeypatch):
    closed = []
    monkeypatch.setattr(server.LOCAL_TOOLS, "close", lambda *args: closed.append(args))
    before = client.get("/api/settings").json()
    assert not before.get("local_tools", {}).get("computer", False)
    flags = {"browser": True, "computer": True}
    response = client.put("/api/settings", json={**before, "local_tools": flags}, headers=HEADERS)
    assert response.status_code == 200
    assert client.get("/api/settings").json()["local_tools"] == flags
    assert client.get("/api/settings").json()["mcp"] == before["mcp"]
    assert len(closed) == 1
    server.initialize()
    assert server.settings()["local_tools"] == flags
    client.put("/api/settings", json={**before, "local_tools": {"browser": False, "computer": False}}, headers=HEADERS)
    assert len(closed) == 2


def test_local_agent_includes_enabled_tools_alongside_mcp(client, monkeypatch):
    from contextlib import ExitStack
    configured = []
    native_tools = [object(), object()]
    monkeypatch.setattr(server.LOCAL_TOOLS, "tools", lambda sid, cfg: configured.append((sid, cfg)) or native_tools)
    monkeypatch.setattr(server, "BedrockModel", lambda **kw: FixtureModel())
    monkeypatch.setattr(server, "aws_session", lambda config: None)
    monkeypatch.setattr(server, "prepare_mcp_tools", lambda tools: tools)
    captured = {}
    monkeypatch.setattr(server, "Agent", lambda **kwargs: captured.update(kwargs) or captured)
    config = server.settings()
    config["local_tools"] = {"browser": True, "computer": True}
    with ExitStack() as stack:
        server.open_agent(config, "fixture-session", stack)
    assert configured == [("fixture-session", config["local_tools"])]
    assert captured["tools"] == native_tools


def test_deleting_conversation_closes_local_browser_and_removes_private_files(client, monkeypatch):
    one = session(client)
    closed = []
    monkeypatch.setattr(server.LOCAL_TOOLS, "close", lambda sid=None: closed.append(sid))
    work = server.DATA / "local-automation" / one["id"]
    work.mkdir(parents=True)
    (work / "synthetic.png").write_bytes(b"synthetic")
    assert client.delete("/api/sessions/" + one["id"], headers=HEADERS).status_code == 200
    assert closed == [one["id"]]
    assert not work.exists()


def test_concise_browser_schema_keeps_fields_named_description_and_title():
    from local_tools import concise_schema
    schema = {"description": "Repeated prose", "$defs": {"Action": {
        "type": "object", "required": ["description", "title"], "properties": {
            "description": {"type": "string", "minLength": 1, "description": "Prose"},
            "title": {"type": "string", "title": "Prose"}}}},
        "properties": {"action": {"$ref": "#/$defs/Action"}}}
    result = concise_schema(schema)
    action = result["$defs"]["Action"]
    assert action["required"] == ["description", "title"]
    assert action["properties"]["description"] == {"type": "string", "minLength": 1}
    assert action["properties"]["title"] == {"type": "string"}
    assert result["properties"]["action"]["$ref"] == "#/$defs/Action"
    assert "description" in schema
