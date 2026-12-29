"""MCP smoke: in-memory client <-> server, fake bridge, no Mac screen."""

import asyncio
import pytest

pytest.importorskip("mcp")
from mcp.shared.memory import create_connected_server_and_client_session
from sayclick.mcp import build


class FakeBridge:
    def __init__(self):
        self.calls = []

    async def close(self):
        pass

    async def call(self, op, **args):
        self.calls.append((op, args))
        if op == "observe":
            return {"jpeg": "aGVsbG8=", "seq": 7, "mode": "dry-run", "label": "Idle", "tasks": []}
        if op == "tasks":
            return []
        if op == "decide":
            return [{"name": "verify", "value": True}]
        if op == "act":
            return ["ok"]
        return {"ok": True, "op": op}


def test_mcp_tools_list_and_dry_run_calls():
    async def main():
        bridge = FakeBridge()
        server = build(bridge)
        async with create_connected_server_and_client_session(server._mcp_server) as client:
            tools = await client.list_tools()
            names = {t.name for t in tools.tools}
            assert {
                "sayclick_observe",
                "sayclick_run_task",
                "sayclick_task_status",
                "sayclick_tasks",
                "sayclick_act",
                "sayclick_point",
                "sayclick_decide",
                "sayclick_verify",
                "sayclick_stop",
                "sayclick_set_mode",
            } <= names
            r = await client.call_tool("sayclick_tasks", {})
            assert not r.isError
            r = await client.call_tool("sayclick_verify", {"instruction": "The dialog is closed"})
            assert not r.isError
            assert bridge.calls[-1][0] == "decide"
            r = await client.call_tool("sayclick_point", {"instruction": "  "})
            assert r.isError  # empty instruction rejected, nothing acted on

    asyncio.run(main())
