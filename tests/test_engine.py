"""End-to-end tests for engine, auth, tamper-evident audit chain, MCP server, and HTML report."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from cli.report import build_report
from engine import analyze
from engine.mcp_server import McpDispatcher
from server.app import create_app
from server.security import SecurityStore

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "examples" / "demo-shop"


def test_cross_stack_blast_radius():
    a = analyze(DEMO)
    res = a.impact("column:users.full_name")
    affected_ids = {item["id"] for item in res["affected"]}
    assert "func:backend/main.py::get_user" in affected_ids
    assert "route:GET /api/users/{}" in affected_ids
    assert "func:frontend/src/api.ts::fetchUser" in affected_ids
    assert "func:frontend/src/UserCard.tsx::UserCard" in affected_ids


def test_structural_and_cross_language_clones():
    a = analyze(DEMO)
    pairs = {(c.a, c.b): (c.kind, c.similarity) for c in a.graph.clones}
    pairs.update({(c.b, c.a): (c.kind, c.similarity) for c in a.graph.clones})

    py_a = "func:backend/pricing.py::calculate_total"
    py_b = "func:backend/utils/legacy.py::compute_order_sum"
    ts_c = "func:frontend/src/cart.ts::cartTotal"

    assert pairs[(py_a, py_b)] == ("exact", 1.0)
    assert pairs[(py_a, ts_c)][0] == "cross-language"
    assert pairs[(py_a, ts_c)][1] >= 0.85

    impact = a.impact(py_a)
    twin_ids = {t["twin"] for t in impact["twins"]}
    assert py_b in twin_ids
    assert ts_c in twin_ids


def test_warnings_and_circular_imports(tmp_path: Path):
    a = analyze(DEMO)
    kinds = {w.kind for w in a.graph.warnings}
    assert "missing_endpoint" in kinds
    assert "undefined_env" in kinds
    assert "unused_env" in kinds

    (tmp_path / "a.py").write_text("import b\ndef fa(): return 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("import a\ndef fb(): return 2\n", encoding="utf-8")
    cyc = analyze(tmp_path)
    assert any(w.kind == "circular_import" for w in cyc.graph.warnings)


def test_auth_pat_and_protected_endpoints(tmp_path: Path):
    app = create_app(DEMO, db_path=tmp_path / "sec.db", require_auth=True)
    client = TestClient(app)

    # Unauthenticated request is rejected
    assert client.get("/api/analysis").status_code == 401

    # Register initial account
    reg = client.post(
        "/api/auth/register",
        json={"email": "umut@example.com", "username": "umut", "password": "StrongPassword123!", "preferred_lang": "tr"},
    )
    assert reg.status_code == 200
    assert reg.json()["user"]["username"] == "umut"

    # Cookie session now grants access
    r = client.get("/api/analysis")
    assert r.status_code == 200
    assert len(r.json()["nodes"]) > 15

    # Generate Personal Access Token for VS Code
    pat_res = client.post("/api/auth/tokens", json={"label": "VS Code Laptop"})
    assert pat_res.status_code == 200
    raw_pat = pat_res.json()["token"]
    pat_id = pat_res.json()["id"]
    assert raw_pat.startswith("jfu_pat_")

    # Fresh client (simulating VS Code extension) authenticates via Bearer PAT
    vscode_client = TestClient(app)
    assert vscode_client.get("/api/analysis", headers={"Authorization": f"Bearer {raw_pat}"}).status_code == 200

    # Revoking PAT immediately blocks access
    assert client.delete(f"/api/auth/tokens/{pat_id}").status_code == 200
    assert vscode_client.get("/api/analysis", headers={"Authorization": f"Bearer {raw_pat}"}).status_code == 401


def test_tamper_evident_audit_hash_chain(tmp_path: Path):
    db_file = tmp_path / "audit.db"
    store = SecurityStore(db_path=db_file)
    user, _tok = store.register_local(email="sec@example.com", username="secops", password="SafePassword99!")
    store.log_event("scan.rescan", user_id=user.id, actor=user.username, meta={"password_attempt": "should_not_leak", "project": "demo"})

    # Sensitive keys must be redacted
    logs = store.list_audit_logs()
    assert logs[0]["meta"]["password_attempt"] == "[REDACTED]"

    # Chain must verify cleanly
    check_ok = store.verify_audit_chain()
    assert check_ok["valid"] is True
    assert check_ok["checked_entries"] >= 2

    # Simulate database attacker altering a log row
    with sqlite3.connect(db_file) as conn:
        conn.execute("UPDATE audit_logs SET actor = 'attacker_forged' WHERE id = 1")
        conn.commit()

    check_bad = store.verify_audit_chain()
    assert check_bad["valid"] is False
    assert check_bad["broken_at_id"] == 1
    assert check_bad["reason"] == "entry_hash_tampered"


def test_mcp_server_jsonrpc_and_html_report(tmp_path: Path):
    store = SecurityStore(db_path=tmp_path / "mcp.db")
    mcp = McpDispatcher(DEMO, store=store)

    init_resp = mcp.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}})
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "justforuser"

    tools_resp = mcp.handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
    assert {"jfu_blast_radius", "jfu_find_twins", "jfu_scan_summary", "jfu_node_source"} <= tool_names

    call_resp = mcp.handle_rpc(
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "jfu_blast_radius", "arguments": {"target": "calculate_total"}}}
    )
    payload = json.loads(call_resp["result"]["content"][0]["text"])
    assert payload["risk"] == "high"
    assert len(payload["twins"]) == 2

    out_html = tmp_path / "report.html"
    build_report(analyze(DEMO), out_html)
    assert "window.__JFU_DATA__" in out_html.read_text(encoding="utf-8")


def test_public_demo_sandbox_and_demo_login(tmp_path: Path):
    app = create_app(DEMO, db_path=tmp_path / "pub.db", require_auth=True, public_demo=True)
    client = TestClient(app)

    st = client.get("/api/auth/status").json()
    assert st["public_demo"] is True
    assert st["demo_login_enabled"] is True

    # 1-click reviewer demo login succeeds and has 'demo' role
    dl = client.post("/api/auth/demo-login")
    assert dl.status_code == 200
    assert dl.json()["user"]["username"] == "demo-reviewer"
    assert dl.json()["user"]["role"] == "demo"

    # Non-admin (demo) cannot read audit logs -> 403 Forbidden
    assert client.get("/api/auth/audit").status_code == 403

    # Switching to allowed preset (REPO_ROOT) succeeds
    ok_sw = client.post("/api/project", json={"path": str(ROOT)})
    assert ok_sw.status_code == 200

    # Attempting to scan arbitrary directory outside sandbox is blocked (403) and logged
    bad_sw = client.post("/api/project", json={"path": str(tmp_path)})
    assert bad_sw.status_code == 403

    # Public demo mode disables open registration
    reg_blocked = TestClient(app).post(
        "/api/auth/register",
        json={"email": "intruder@example.com", "username": "noforuser", "password": "OwnerPassword123!"},
    )
    assert reg_blocked.status_code == 403

    # Admin via GitHub OAuth (verified) can inspect audit logs
    admin_user, admin_tok = app.state.security.login_or_create_oauth(
        provider="github",
        sub="999999",
        email="admin@example.com",
        username="noforuser",
        email_verified=True,
        allow_first_user_admin=False,
    )
    assert admin_user.role == "admin"

    audit = TestClient(app).get("/api/auth/audit", headers={"Authorization": f"Bearer {admin_tok}"}).json()
    assert audit["integrity"]["valid"] is True
    event_types = {e["event_type"] for e in audit["entries"]}
    assert "auth.demo_login" in event_types
    assert "security.sandbox_blocked" in event_types
    assert "security.admin_access_denied" in event_types


def test_security_hardening_regressions(tmp_path: Path):
    import pytest
    from engine.diff_shield import run_git_diff

    # 1. .env values must never leak into snippets or standalone HTML reports
    a = analyze(DEMO)
    assert a.snippet("env:DATABASE_URL") is None
    data = a.to_dict(with_snippets=True)
    assert not any(k.startswith("env:") for k in data["snippets"])

    out_html = tmp_path / "safe-report.html"
    build_report(a, out_html)
    assert "sk_test_replace_me" not in out_html.read_text(encoding="utf-8")

    # 2. Local registration with admin username 'noforuser' must NOT grant admin when another user exists
    app = create_app(DEMO, db_path=tmp_path / "rbac.db", require_auth=True, public_demo=False)
    c1 = TestClient(app)
    r1 = c1.post("/api/auth/register", json={"email": "first@example.com", "username": "first", "password": "Password123!"})
    assert r1.status_code == 200
    assert r1.json()["user"]["role"] == "admin"

    c2 = TestClient(app)
    r2 = c2.post("/api/auth/register", json={"email": "fake@example.com", "username": "noforuser", "password": "Password123!"})
    assert r2.status_code == 200
    assert r2.json()["user"]["role"] == "user"
    assert c2.get("/api/auth/audit").status_code == 403

    # 3. OAuth must not hijack an existing local account via email collision or unverified email
    with pytest.raises(PermissionError):
        app.state.security.login_or_create_oauth(
            provider="google", sub="g-1", email="first@example.com", username="hijack", email_verified=True
        )
    with pytest.raises(PermissionError):
        app.state.security.login_or_create_oauth(
            provider="google", sub="g-2", email="unverified@example.com", username="unv", email_verified=False
        )

    # 4. git diff option injection (--output=...) must be rejected
    with pytest.raises(ValueError):
        run_git_diff(ROOT, base="--output=pwned.txt")
    assert c1.get("/api/diff", params={"base": "--output=pwned.txt"}).status_code == 400


def test_java_go_prisma_and_sqlalchemy_polyglot(tmp_path: Path):
    # Prisma schema
    (tmp_path / "schema.prisma").write_text(
        'model Invoice {\n  id Int @id\n  amount_cents Int\n  @@map("invoices")\n}\n',
        encoding="utf-8",
    )
    # SQLAlchemy model
    (tmp_path / "models.py").write_text(
        'class Account:\n    __tablename__ = "accounts"\n    balance = Column("Integer")\n',
        encoding="utf-8",
    )
    # Spring Boot controller querying invoices
    (tmp_path / "InvoiceController.java").write_text(
        '@RestController\n@RequestMapping("/api")\npublic class InvoiceController {\n'
        '  @GetMapping("/invoices")\n'
        '  public String list() {\n'
        '    String q = "SELECT id, amount_cents FROM invoices";\n'
        '    return System.getenv("BILLING_KEY");\n'
        '  }\n}\n',
        encoding="utf-8",
    )
    # Go Gin service
    (tmp_path / "server.go").write_text(
        'package main\nfunc setup(r Router) {\n  r.POST("/api/pay", handlePay)\n}\n'
        'func handlePay() string {\n  q := "UPDATE accounts SET balance = 0"\n  return os.Getenv("PAY_SECRET")\n}\n',
        encoding="utf-8",
    )
    # Frontend calling both Java and Go endpoints
    (tmp_path / "client.ts").write_text(
        'export async function loadInvoices() { const r = await fetch("/api/invoices"); const d = await r.json(); return d.amount_cents; }\n'
        'export async function payNow() { return fetch("/api/pay", { method: "POST" }); }\n',
        encoding="utf-8",
    )

    a = analyze(tmp_path)
    assert "table:invoices" in a.graph.nodes
    assert "column:invoices.amount_cents" in a.graph.nodes
    assert "table:accounts" in a.graph.nodes
    assert "column:accounts.balance" in a.graph.nodes
    assert "route:GET /api/invoices" in a.graph.nodes
    assert "route:POST /api/pay" in a.graph.nodes

    # Cross-stack blast radius from Prisma column -> Java Spring Boot -> TypeScript UI!
    imp = a.impact("column:invoices.amount_cents")
    aff = {x["id"] for x in imp["affected"]}
    assert "func:InvoiceController.java::InvoiceController.list" in aff
    assert "route:GET /api/invoices" in aff
    assert "func:client.ts::loadInvoices" in aff


def test_diff_shield_and_whatif_simulator():
    from engine.diff_shield import analyze_diff
    from engine.whatif import simulate_merge_twins, simulate_move

    a = analyze(DEMO)
    sample_diff = (
        "--- a/backend/pricing.py\n"
        "+++ b/backend/pricing.py\n"
        "@@ -10,2 +10,2 @@\n"
        "+    if subtotal > 750:\n"
    )
    dres = analyze_diff(a, sample_diff)
    assert dres["risk"] == "high"
    twin_names = {t["twin_label"] for t in dres["unupdated_twins"]}
    assert "compute_order_sum" in twin_names
    assert "cartTotal" in twin_names

    mv = simulate_move(a, "func:backend/pricing.py::calculate_total", "backend/shared/pricing_core.py")
    assert mv["to_file"] == "backend/shared/pricing_core.py"
    assert any(r["file"] == "backend/main.py" for r in mv["import_rewrites"])

    mg = simulate_merge_twins(
        a,
        "func:backend/pricing.py::calculate_total",
        "func:backend/utils/legacy.py::compute_order_sum",
    )
    assert mg["saved_ast_tokens"] >= 20
    assert any(c["caller"] == "invoice_total" for c in mg["rerouted_callers"])


def test_github_zip_slip_protection(tmp_path: Path):
    import io
    import zipfile
    import pytest
    from server.github_scanner import extract_zip_safely, parse_github_target

    assert parse_github_target("https://github.com/noforuser/justforuser") == ("noforuser", "justforuser", None)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("repo-main/../../escape.py", "print('bad')\n")

    with pytest.raises(ValueError):
        extract_zip_safely(buf.getvalue(), tmp_path / "extracted")
