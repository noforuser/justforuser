"""Model Context Protocol (MCP) stdio server for justforuser.

Allows AI coding assistants inside VS Code (GitHub Copilot, Antigravity, Cursor, Claude, etc.)
to query cross-stack blast radius and structural AST twins BEFORE editing code.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from engine.cache import AnalysisCache
from server.security import SecurityStore

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "jfu_blast_radius",
        "description": (
            "Analyze cross-stack blast radius before modifying a function, API endpoint, SQL table/column, "
            "or .env variable. Returns all dependent nodes across Database, Backend, API, and Frontend layers, "
            "plus forgotten structural AST twins (same logic under different names/languages) that must also be updated."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "description": "Symbol name, file path, route ('GET /api/orders'), env key, or 'table.column'.",
                },
                "project_path": {
                    "type": "string",
                    "description": "Optional root path of project to analyze (defaults to workspace root).",
                },
            },
            "required": ["target"],
        },
    },
    {
        "name": "jfu_find_twins",
        "description": (
            "Find structural AST code clones (exact, near, and cross-language twins such as Python <-> TypeScript) "
            "across the project so duplicate logic is not left out of sync."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {
                    "type": "string",
                    "description": "Optional root path of project to analyze.",
                }
            },
        },
    },
    {
        "name": "jfu_scan_summary",
        "description": (
            "Scan the full-stack project and return architectural warnings (missing API endpoints, undefined .env vars, "
            "circular imports), structural twins, and central dependency hotspots."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {
                    "type": "string",
                    "description": "Optional root path of project to analyze.",
                }
            },
        },
    },
    {
        "name": "jfu_node_source",
        "description": "Read the exact source code lines of a graph node or symbol.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "description": "Node ID or symbol name to inspect.",
                },
                "project_path": {
                    "type": "string",
                    "description": "Optional root path of project.",
                },
            },
            "required": ["target"],
        },
    },
]


class McpDispatcher:
    def __init__(self, default_root: Path, store: SecurityStore | None = None, token: str | None = None) -> None:
        self.default_root = default_root.resolve()
        self.store = store
        self.token = token or os.getenv("JFU_TOKEN")
        self._cache = AnalysisCache(max_entries=8)

    def _resolve_actor(self) -> tuple[int | None, str]:
        if self.store and self.token:
            found = self.store.authenticate_token(self.token)
            if found:
                return found[0].id, found[0].username
        return None, "mcp-agent"

    def _log_tool(self, tool_name: str, root: Path) -> None:
        if not self.store:
            return
        uid, actor = self._resolve_actor()
        self.store.log_event(
            "mcp.tool_called",
            user_id=uid,
            actor=actor,
            client_type="vscode-mcp",
            meta={"tool": tool_name, "project": root.name},
        )

    def call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        root = Path(args.get("project_path") or self.default_root).resolve()
        if not root.is_dir():
            return {"isError": True, "content": [{"type": "text", "text": f"Directory not found: {root}"}]}

        a = self._cache.get(root)
        self._log_tool(name, root)

        if name == "jfu_scan_summary":
            payload = {
                "root": str(root),
                "stats": a.stats(),
                "warnings": [w.to_dict() for w in a.graph.warnings],
                "clones": [c.to_dict() for c in a.graph.clones],
                "hotspots": a.hotspots(12),
            }
            return {"content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}]}

        if name == "jfu_find_twins":
            clones = []
            for c in a.graph.clones:
                na = a.graph.nodes.get(c.a)
                nb = a.graph.nodes.get(c.b)
                clones.append(
                    {
                        "kind": c.kind,
                        "similarity": c.similarity,
                        "a": na.to_dict() if na else {"id": c.a},
                        "b": nb.to_dict() if nb else {"id": c.b},
                    }
                )
            return {"content": [{"type": "text", "text": json.dumps(clones, indent=2, ensure_ascii=False)}]}

        if name == "jfu_blast_radius":
            target_q = str(args.get("target", "")).strip()
            matches = a.find(target_q)
            if not matches:
                return {"isError": True, "content": [{"type": "text", "text": f"No node matched '{target_q}'."}]}
            exact = [m for m in matches if m.label == target_q]
            chosen = exact[0] if len(exact) == 1 else matches[0]
            res = a.impact(chosen.id)
            return {"content": [{"type": "text", "text": json.dumps(res, indent=2, ensure_ascii=False)}]}

        if name == "jfu_node_source":
            target_q = str(args.get("target", "")).strip()
            matches = a.find(target_q)
            if not matches:
                return {"isError": True, "content": [{"type": "text", "text": f"No node matched '{target_q}'."}]}
            snip = a.snippet(matches[0].id, context=3)
            return {"content": [{"type": "text", "text": json.dumps(snip or {}, indent=2, ensure_ascii=False)}]}

        return {"isError": True, "content": [{"type": "text", "text": f"Unknown tool: {name}"}]}

    def handle_rpc(self, msg: dict[str, Any]) -> dict[str, Any] | None:
        method = msg.get("method", "")
        msg_id = msg.get("id")

        # Notifications have no id and expect no response
        if msg_id is None:
            return None

        if method == "initialize":
            client_proto = (msg.get("params") or {}).get("protocolVersion") or "2024-11-05"
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": client_proto,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "justforuser", "version": "0.4.0"},
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": MCP_TOOLS}}

        if method == "tools/call":
            params = msg.get("params") or {}
            tname = params.get("name", "")
            targs = params.get("arguments") or {}
            return {"jsonrpc": "2.0", "id": msg_id, "result": self.call_tool(tname, targs)}

        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }


def run_mcp_stdio(root: Path, token: str | None = None) -> None:
    store = SecurityStore()
    dispatcher = McpDispatcher(root, store=store, token=token)
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = dispatcher.handle_rpc(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
