"""Hosted Streamable HTTP mode: per-request key extraction and a real JSON-RPC round trip over /mcp."""
import httpx
import pytest
from starlette.testclient import TestClient

import server
from server import extract_key


def test_extract_key_from_bearer_header():
    assert extract_key({"authorization": "Bearer sk_cal_abc"}, {}) == "sk_cal_abc"


def test_extract_key_from_query_param():
    assert extract_key({}, {"key": "sk_cal_xyz"}) == "sk_cal_xyz"


def test_header_wins_over_query_and_non_keys_ignored():
    assert extract_key({"authorization": "Bearer sk_cal_h"}, {"key": "sk_cal_q"}) == "sk_cal_h"
    assert extract_key({"authorization": "Bearer some.jwt.token"}, {}) is None
    assert extract_key({}, {}) is None


RPC_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                   "clientInfo": {"name": "test", "version": "1"}}}


@pytest.fixture
def http_client(monkeypatch):
    seen = {}

    def backend(req: httpx.Request):
        seen["auth"] = req.headers.get("authorization")
        return httpx.Response(200, json={"name": "User B", "email": "b@gmail.com"})

    monkeypatch.setattr(server, "BACKEND_TRANSPORT", httpx.MockTransport(backend))
    monkeypatch.setattr(server, "API_URL", "https://api.test")
    with TestClient(server.build_http_app()) as c:
        yield c, seen


def rpc(c, body, **kw):
    r = c.post("/mcp", json=body, headers={**RPC_HEADERS, **kw.pop("headers", {})}, **kw)
    assert r.status_code == 200, r.text
    return r.json()


def test_health(http_client):
    c, _ = http_client
    assert c.get("/health").json() == {"status": "ok"}


def test_tools_list_over_http(http_client):
    c, _ = http_client
    rpc(c, INIT)
    names = {t["name"] for t in rpc(c, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]}
    assert names == {"get_current_context", "list_events", "create_event", "update_event",
                     "delete_event", "find_free_slots"}


def test_tool_call_uses_the_callers_key(http_client):
    c, seen = http_client
    call = {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "get_current_context", "arguments": {}}}
    out = rpc(c, call, headers={"Authorization": "Bearer sk_cal_userb"})
    assert "User B" in out["result"]["content"][0]["text"]
    assert seen["auth"] == "Bearer sk_cal_userb"
    out = rpc(c, call, params={"key": "sk_cal_fromquery"})
    assert seen["auth"] == "Bearer sk_cal_fromquery"


def test_tool_call_without_key_explains(http_client, monkeypatch):
    c, _ = http_client
    monkeypatch.setattr(server, "ENV_KEY", "")
    call = {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {"name": "get_current_context", "arguments": {}}}
    text = rpc(c, call)["result"]["content"][0]["text"]
    assert "CALENDAR_API_KEY" in text or "key" in text.lower()
