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


def test_session_isolation_analysis_cache_and_coverage(tmp_path: Path):
    from engine.cache import AnalysisCache

    app = create_app(DEMO, db_path=tmp_path / "iso.db", require_auth=True, public_demo=True)
    client_a = TestClient(app)
    client_b = TestClient(app)

    assert client_a.post("/api/auth/demo-login").status_code == 200
    assert client_b.post("/api/auth/demo-login").status_code == 200

    # Client A switches project to ROOT; Client B must stay isolated on DEMO!
    sw = client_a.post("/api/project", json={"path": str(ROOT)})
    assert sw.status_code == 200
    assert sum(sw.json()["nodes"].values()) > 40

    ans_a = client_a.get("/api/analysis").json()
    ans_b = client_b.get("/api/analysis").json()
    assert Path(ans_a["root"]).resolve() == ROOT.resolve()
    assert Path(ans_b["root"]).resolve() == DEMO.resolve()
    assert ans_b["coverage"]["parsed_files"] >= 5

    # AnalysisCache returns cached instance until file tree fingerprint changes
    proj = tmp_path / "cached_proj"
    proj.mkdir()
    f = proj / "mod.py"
    f.write_text("def alpha(x):\n    return x + 1\n", encoding="utf-8")
    cache = AnalysisCache(max_entries=4)
    a1 = cache.get(proj)
    a2 = cache.get(proj)
    assert a1 is a2
    f.write_text("def alpha(x):\n    return x + 999\n", encoding="utf-8")
    a3 = cache.get(proj)
    assert a3 is not a1


def test_whatif_preserves_shared_cross_file_imports(tmp_path: Path):
    from engine.whatif import simulate_move

    (tmp_path / "helper.py").write_text("def calc(v):\n    return v * 2\n", encoding="utf-8")
    (tmp_path / "service.py").write_text(
        "from helper import calc\n\n"
        "def first(x):\n    return calc(x)\n\n"
        "def second(y):\n    return calc(y)\n",
        encoding="utf-8",
    )
    (tmp_path / "target.py").write_text("def existing():\n    return 0\n", encoding="utf-8")

    a = analyze(tmp_path)
    # Moving only `first` out of `service.py` must KEEP `service.py -> helper.py` because `second` still calls `calc`!
    mv = simulate_move(a, "func:service.py::first", "target.py")
    assert mv["coupling_delta"] == 1
    assert mv["verdict"] == "caution"

    # Moving into a brand-new module with zero net coupling regression and zero new cycles is neutral (not caution)
    solo = tmp_path / "solo"
    solo.mkdir()
    (solo / "a.py").write_text("def f1():\n    return 1\n", encoding="utf-8")
    (solo / "b.py").write_text("def f2():\n    return 2\n", encoding="utf-8")
    mv_neutral = simulate_move(analyze(solo), "func:a.py::f1", "b.py")
    assert mv_neutral["coupling_delta"] == 0
    assert mv_neutral["cycles_delta"] == 0
    assert mv_neutral["verdict"] == "neutral"


def test_cross_file_routers_orm_queries_camelcase_and_tsconfig(tmp_path: Path):
    # 1. FastAPI APIRouter + include_router (concat), Flask Blueprint + register_blueprint (override), SQLAlchemy ORM queries
    be = tmp_path / "backend"
    be.mkdir()
    (be / "models.py").write_text(
        "class User:\n"
        "    __tablename__ = 'users'\n"
        "    id = Column('Integer')\n"
        "    full_name = Column('String')\n",
        encoding="utf-8",
    )
    (be / "users_router.py").write_text(
        "from fastapi import APIRouter\n"
        "from sqlalchemy import select\n"
        "from .models import User\n\n"
        "router = APIRouter(prefix='/users')\n\n"
        "@router.get('/{user_id}')\n"
        "def read_user(user_id: int, db):\n"
        "    stmt = select(User).where(User.full_name != '')\n"
        "    return {'full_name': 'Ada'}\n",
        encoding="utf-8",
    )
    (be / "legacy_bp.py").write_text(
        "from flask import Blueprint\n"
        "bp = Blueprint('legacy', __name__, url_prefix='/v1/legacy')\n\n"
        "@bp.route('/ping', methods=['GET'])\n"
        "def ping():\n"
        "    return 'pong'\n",
        encoding="utf-8",
    )
    (be / "app.py").write_text(
        "from fastapi import FastAPI\n"
        "from .users_router import router as users_router\n"
        "from .legacy_bp import bp\n\n"
        "app = FastAPI()\n"
        "app.include_router(users_router, prefix='/api')\n"
        "app.register_blueprint(bp, url_prefix='/v2/override')\n",
        encoding="utf-8",
    )

    # 2. Express Router() + app.use('/api/orders', ordersRouter)
    node_dir = tmp_path / "node_svc"
    node_dir.mkdir()
    (node_dir / "orders.ts").write_text(
        "import express from 'express';\n"
        "const router = express.Router();\n"
        "router.post('/checkout', (req, res) => res.json({ ok: true }));\n"
        "export default router;\n",
        encoding="utf-8",
    )
    (node_dir / "server.ts").write_text(
        "import express from 'express';\n"
        "import ordersRouter from './orders';\n"
        "const app = express();\n"
        "app.use('/api/orders', ordersRouter);\n",
        encoding="utf-8",
    )

    # 3. tsconfig.json with JSONC comments + "@api/*" glob inside strings + extends + camelCase field access
    fe = tmp_path / "frontend"
    (fe / "src" / "api").mkdir(parents=True)
    (fe / "tsconfig.base.json").write_text(
        "{\n"
        "  // Base JSONC config with /* glob inside string */ test\n"
        "  \"compilerOptions\": {\n"
        "    \"paths\": {\n"
        "      \"@api/*\": [\"./src/api/*\"],\n"
        "    }\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )
    (fe / "tsconfig.json").write_text(
        "{\n"
        "  \"extends\": \"./tsconfig.base.json\",\n"
        "  \"compilerOptions\": { \"strict\": true, }\n"
        "}\n",
        encoding="utf-8",
    )
    (fe / "src" / "api" / "users.ts").write_text(
        "export async function fetchProfile(id: number) {\n"
        "  const res = await fetch(`/api/users/${id}`);\n"
        "  return res.json();\n"
        "}\n"
        "export async function submitCheckout() {\n"
        "  return fetch('/api/orders/checkout', { method: 'POST' });\n"
        "}\n",
        encoding="utf-8",
    )
    (fe / "src" / "ProfileView.tsx").write_text(
        "import { fetchProfile } from '@api/users';\n"
        "export async function ProfileView() {\n"
        "  const u = await fetchProfile(1);\n"
        "  return u.fullName;\n"
        "}\n",
        encoding="utf-8",
    )

    a = analyze(tmp_path)
    # FastAPI concatenated prefix (/api + /users + /{user_id})
    assert "route:GET /api/users/{}" in a.graph.nodes
    # Flask register_blueprint url_prefix OVERRODE /v1/legacy -> /v2/override/ping
    assert "route:GET /v2/override/ping" in a.graph.nodes
    assert "route:GET /v1/legacy/ping" not in a.graph.nodes
    # Express mounted router (/api/orders + /checkout)
    assert "route:POST /api/orders/checkout" in a.graph.nodes

    # Full blast radius from SQLAlchemy `column:users.full_name` -> `read_user` -> `GET /api/users/{}` -> `@api/users::fetchProfile` -> `ProfileView` (via camelCase `u.fullName`!)
    imp = a.impact("column:users.full_name")
    aff = {item["id"] for item in imp["affected"]}
    assert "func:backend/users_router.py::read_user" in aff
    assert "route:GET /api/users/{}" in aff
    assert "func:frontend/src/api/users.ts::fetchProfile" in aff
    assert "func:frontend/src/ProfileView.tsx::ProfileView" in aff


def test_jfu_ignore_clone_baseline_and_pr_shield_markdown(tmp_path: Path):
    from engine.baseline import BASELINE_FILENAME, write_baseline
    from engine.diff_shield import analyze_diff, format_diff_markdown

    body = (
        "    total = 0\n"
        "    for item in items:\n"
        "        if item > 10:\n"
        "            total += item * 2\n"
        "        else:\n"
        "            total += item\n"
        "    return total\n"
    )
    # Ignored above decorator -> must be suppressed
    (tmp_path / "ignored.py").write_text(
        "# jfu:ignore intentional legacy copy\n"
        "@decorator\n"
        "def ignored_fn(items):\n" + body,
        encoding="utf-8",
    )
    # String literal mentioning "# jfu:ignore" -> must NOT suppress clone detection!
    (tmp_path / "alpha.py").write_text(
        "def alpha_fn(items):\n"
        "    note = '# jfu:ignore inside string must not count'\n" + body,
        encoding="utf-8",
    )
    (tmp_path / "beta.py").write_text(
        "def beta_fn(vals):\n"
        "    msg = 'normal'\n" + body.replace("items", "vals").replace("item", "v"),
        encoding="utf-8",
    )

    a1 = analyze(tmp_path)
    clone_SideIds = {c.a for c in a1.graph.clones} | {c.b for c in a1.graph.clones}
    assert "func:ignored.py::ignored_fn" not in clone_SideIds
    assert "func:alpha.py::alpha_fn" in clone_SideIds
    assert "func:beta.py::beta_fn" in clone_SideIds

    # Write baseline -> subsequent analyze() suppresses the baselined pair
    bpath = write_baseline(a1.graph, tmp_path / BASELINE_FILENAME)
    assert bpath.is_file()
    a2 = analyze(tmp_path)
    assert len(a2.graph.clones) == 0
    assert a2.coverage["suppressed_clones"] >= 1
    # apply_baseline=False ignores baseline
    assert len(analyze(tmp_path, apply_baseline=False).graph.clones) == 1

    # Markdown formatter includes sticky marker and escapes pipes / @mentions
    diff_res = analyze_diff(
        a1,
        "--- a/alpha.py\n+++ b/alpha.py\n@@ -3,1 +3,1 @@\n+    for item in items:\n",
    )
    diff_res["unupdated_twins"].append(
        {
            "modified": "func:alpha.py::alpha_fn",
            "modified_label": "alpha|fn",
            "modified_file": "alpha.py",
            "twin": "func:beta.py::beta_fn",
            "twin_label": "@admin_fn",
            "twin_file": "beta.py",
            "twin_line": 1,
            "kind": "near",
            "similarity": 0.95,
        }
    )
    md = format_diff_markdown(diff_res)
    assert "<!-- justforuser-pr-shield -->" in md
    assert "alpha\\|fn" in md
    assert "@\u200badmin_fn" in md


def test_sonnet_review_regressions(tmp_path: Path):
    import subprocess
    from engine.baseline import BASELINE_FILENAME
    from engine.cache import AnalysisCache
    from engine.diff_shield import analyze_diff, run_git_diff

    # 1. Cache invalidation when .jfu-baseline.json or tsconfig.json changes + BOM + "./tsconfig.base" extends
    proj = tmp_path / "cfg_cache"
    (proj / "src" / "lib").mkdir(parents=True)
    (proj / "src" / "lib" / "math.ts").write_text("export function addOne(n: number) { return n + 1; }\n", encoding="utf-8")
    (proj / "src" / "app.ts").write_text(
        "import { addOne } from '@lib/math';\nexport function run() { return addOne(5); }\n",
        encoding="utf-8",
    )

    cache = AnalysisCache(max_entries=4)
    before_cfg = cache.get(proj)
    assert not any(e.kind == "calls" for e in before_cfg.graph.edges)

    # Write BOM-prefixed tsconfig.base.json and tsconfig.json extending "./tsconfig.base" (without .json)
    (proj / "tsconfig.base.json").write_bytes(
        b"\xef\xbb\xbf" + b'{"compilerOptions": {"paths": {"@lib/*": ["./src/lib/*"]}}}'
    )
    (proj / "tsconfig.json").write_bytes(
        b"\xef\xbb\xbf" + b'{"extends": "./tsconfig.base"}'
    )
    after_cfg = cache.get(proj)
    assert after_cfg is not before_cfg
    assert any(e.kind == "calls" for e in after_cfg.graph.edges)

    # Malformed baseline JSON (`[]`) and bad token types must never crash analyze()
    (proj / BASELINE_FILENAME).write_text("[]", encoding="utf-8")
    after_bad_baseline = cache.get(proj)
    assert after_bad_baseline is not after_cfg

    (proj / BASELINE_FILENAME).write_text('{"clones": [{"a": "x", "b": "y", "tokens_a": "not_an_int"}]}', encoding="utf-8")
    assert cache.get(proj) is not after_bad_baseline

    # 2. Non-ASCII filename (ödeme.py) in git diff must not be octal-escaped away
    repo = tmp_path / "unicode_git"
    repo.mkdir()
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Tester"], cwd=repo, check=True, capture_output=True)

    tr_file = repo / "ödeme.py"
    tr_file.write_text("def hesapla(tutar):\n    return tutar * 1.2\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)

    tr_file.write_text("def hesapla(tutar):\n    return tutar * 1.18\n", encoding="utf-8")
    raw_diff = run_git_diff(repo, base="HEAD")
    assert "ödeme.py" in raw_diff
    dres = analyze_diff(analyze(repo), raw_diff)
    assert "ödeme.py" in dres["changed_files"]
    assert any(n["id"] == "func:ödeme.py::hesapla" for n in dres["touched_nodes"])


def test_about_license_and_desktop_endpoints(tmp_path: Path):
    from desktop.launcher import main as desktop_main

    # 1. Web server mode: /api/about exposes MIT license & third-party notices; folder picker is disabled (403)
    web_app = create_app(DEMO, db_path=tmp_path / "web_about.db", require_auth=False, desktop_mode=False)
    wc = TestClient(web_app)
    ab = wc.get("/api/about")
    assert ab.status_code == 200
    body = ab.json()
    assert body["version"] == "0.4.0"
    assert body["license"] == "MIT"
    assert "MIT License" in body["license_text"]
    assert "noforuser" in body["copyright"]
    assert len(body["third_party_notices"]) >= 10
    assert wc.post("/api/desktop/pick-folder").status_code == 403

    # 2. Desktop mode: exposes desktop_mode=True, invokes native picker callback, and blocks cross-origin CSRF
    desk_app = create_app(DEMO, db_path=tmp_path / "desk_about.db", require_auth=False, desktop_mode=True)
    desk_app.state.pick_folder = lambda: str(ROOT)
    dc = TestClient(desk_app)
    assert dc.get("/api/auth/status").json()["desktop_mode"] is True
    assert dc.get("/api/about").json()["edition"] == "Desktop Application"

    cross = dc.post("/api/desktop/pick-folder", headers={"Origin": "https://evil.example"})
    assert cross.status_code == 403

    picked = dc.post("/api/desktop/pick-folder")
    assert picked.status_code == 200
    assert Path(picked.json()["path"]).resolve() == ROOT.resolve()

    # 3. Desktop launcher headless smoke check (blank-slate default + explicit --project)
    assert desktop_main(["--headless-smoke"]) == 0
    assert desktop_main(["--headless-smoke", "--project", str(DEMO)]) == 0

    # 4. Blank-slate ("ham") workspace, ZIP import, and project close
    import io
    import zipfile

    raw_app = create_app(None, db_path=tmp_path / "raw_desk.db", require_auth=False, desktop_mode=True)
    rc = TestClient(raw_app)
    initial = rc.get("/api/analysis").json()
    assert initial["empty"] is True
    assert initial["nodes"] == []

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("backend/api.py", "from fastapi import FastAPI\napp = FastAPI()\n@app.get('/api/ping')\ndef ping():\n    return {'ok': True}\n")
        zf.writestr("frontend/client.ts", "export async function checkPing() { return fetch('/api/ping'); }\n")

    up = rc.post(
        "/api/import-zip",
        content=zbuf.getvalue(),
        headers={"Content-Type": "application/zip", "X-Filename": "sample-portal.zip"},
    )
    assert up.status_code == 200
    loaded = rc.get("/api/analysis").json()
    assert loaded["empty"] is False
    assert any(n["id"] == "route:GET /api/ping" for n in loaded["nodes"])

    assert rc.post("/api/project/close").status_code == 200
    assert rc.get("/api/analysis").json()["empty"] is True


def test_folder_agnostic_ast_and_graph_stack_inference(tmp_path: Path):
    """Even when folder names are random or deliberately backwards, AST + graph propagation stacks code accurately."""
    # 1. Pure ORM schema inside random folder `kutu_99/` -> must stack as `database` (`orm_schema`)
    (tmp_path / "kutu_99").mkdir()
    (tmp_path / "kutu_99" / "tablolar.py").write_text(
        "class Siparis:\n"
        "    __tablename__ = 'siparisler'\n"
        "    id = Column('Integer')\n"
        "    toplam_tutar = Column('Numeric')\n",
        encoding="utf-8",
    )

    # 2. Pure TypeScript math helper inside `armut/` (ZERO framework imports!)
    #    Imported ONLY by an Express server inside a folder misleadingly named `frontend/`!
    (tmp_path / "armut").mkdir()
    (tmp_path / "armut" / "hesap_motoru.ts").write_text(
        "export function kdvEkle(tutar: number): number {\n"
        "  return tutar * 1.2;\n"
        "}\n",
        encoding="utf-8",
    )

    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "sunucu_kapi.ts").write_text(
        "import express from 'express';\n"
        "import { kdvEkle } from '../armut/hesap_motoru';\n"
        "const app = express();\n"
        "app.get('/api/siparis/:id', (req, res) => {\n"
        "  const q = 'SELECT id, toplam_tutar FROM siparisler';\n"
        "  return res.json({ toplamTutar: kdvEkle(100), q });\n"
        "});\n",
        encoding="utf-8",
    )

    # 3. React JSX UI placed inside a folder misleadingly named `backend/`, importing a pure TS helper in `elma/`
    (tmp_path / "elma").mkdir()
    (tmp_path / "elma" / "formatlayici.ts").write_text(
        "export function paraYaz(n: number): string {\n"
        "  return `${n} TL`;\n"
        "}\n",
        encoding="utf-8",
    )
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "Gorunum.tsx").write_text(
        "import { useState } from 'react';\n"
        "import { paraYaz } from '../elma/formatlayici';\n"
        "export async function SiparisKarti() {\n"
        "  const [acik] = useState(true);\n"
        "  const r = await fetch('/api/siparis/1');\n"
        "  const d = await r.json();\n"
        "  return <div>{acik ? paraYaz(d.toplamTutar) : ''}</div>;\n"
        "}\n",
        encoding="utf-8",
    )

    # 4. Python Streamlit UI inside `rastgele/` -> must stack as `frontend` (NOT `backend`!)
    (tmp_path / "rastgele").mkdir()
    (tmp_path / "rastgele" / "analiz_ekrani.py").write_text(
        "import streamlit as st\n"
        "def ciz_panel():\n"
        "    return st.title('Merhaba')\n",
        encoding="utf-8",
    )

    a = analyze(tmp_path)
    nodes = a.graph.nodes

    # Pure ORM schema file -> database
    assert nodes["file:kutu_99/tablolar.py"].layer == "database"
    assert nodes["file:kutu_99/tablolar.py"].meta["role"] == "orm_schema"

    # Express server inside `frontend/` folder + pure TS helper inside `armut/` -> BOTH backend!
    assert nodes["file:frontend/sunucu_kapi.ts"].layer == "backend"
    assert nodes["func:armut/hesap_motoru.ts::kdvEkle"].layer == "backend"
    assert "imported_by_backend" in nodes["func:armut/hesap_motoru.ts::kdvEkle"].meta["stack_reasons"]

    # React JSX inside `backend/` folder + pure TS formatter inside `elma/` -> BOTH frontend!
    assert nodes["func:backend/Gorunum.tsx::SiparisKarti"].layer == "frontend"
    assert nodes["func:backend/Gorunum.tsx::SiparisKarti"].meta["role"] == "ui_component"
    assert nodes["func:elma/formatlayici.ts::paraYaz"].layer == "frontend"
    assert "imported_by_frontend" in nodes["func:elma/formatlayici.ts::paraYaz"].meta["stack_reasons"]

    # Python Streamlit UI -> frontend!
    assert nodes["func:rastgele/analiz_ekrani.py::ciz_panel"].layer == "frontend"

    # Cross-stack blast radius still links DB column -> Express route (in `frontend/`) -> React JSX (in `backend/`)!
    imp = a.impact("column:siparisler.toplam_tutar")
    aff = {x["id"] for x in imp["affected"]}
    assert "route:GET /api/siparis/{}" in aff
    assert "func:backend/Gorunum.tsx::SiparisKarti" in aff


def test_in_app_code_editor_diagnostics_and_file_save(tmp_path: Path):
    proj = tmp_path / "editable_proj"
    proj.mkdir()
    broken_py = proj / "service.py"
    broken_py.write_text("def broken(\n    return 1\n", encoding="utf-8")

    app = create_app(proj, db_path=tmp_path / "edit.db", require_auth=False, desktop_mode=True)
    client = TestClient(app)

    # 1. Initial analysis reports exact syntax_errors on file:service.py
    a1 = client.get("/api/analysis").json()
    fnode1 = next(n for n in a1["nodes"] if n["id"] == "file:service.py")
    assert len(fnode1["meta"]["syntax_errors"]) == 1
    assert fnode1["meta"]["syntax_errors"][0]["line"] >= 1

    # 2. Read file via GET /api/file
    rf = client.get("/api/file", params={"path": "service.py"})
    assert rf.status_code == 200
    assert "def broken(" in rf.json()["content"]
    assert rf.json()["readonly"] is False

    # 3. Path traversal outside project root must be blocked (403)
    assert client.get("/api/file", params={"path": "../outside.py"}).status_code == 403
    assert client.put("/api/file", json={"path": "../outside.py", "content": "x=1"}).status_code == 403

    # 4. Cross-origin CSRF write must be blocked (403)
    assert (
        client.put(
            "/api/file",
            json={"path": "service.py", "content": "def fixed():\n    return 42\n"},
            headers={"Origin": "https://attacker.example"},
        ).status_code
        == 403
    )

    # 5. Save fixed code via PUT /api/file -> updates disk, re-analyzes immediately, clears syntax_errors, and logs audit event
    sv = client.put("/api/file", json={"path": "service.py", "content": "def fixed():\n    return 42\n"})
    assert sv.status_code == 200
    assert "def fixed():" in broken_py.read_text(encoding="utf-8")

    a2 = client.get("/api/analysis").json()
    fnode2 = next(n for n in a2["nodes"] if n["id"] == "file:service.py")
    assert "syntax_errors" not in fnode2["meta"]
    assert any(n["id"] == "func:service.py::fixed" for n in a2["nodes"])

    logs = app.state.security.list_audit_logs()
    assert any(e["event_type"] == "file.saved" and e["meta"].get("file") == "service.py" for e in logs)

    # 6. Public demo mode blocks saving files (403)
    demo_app = create_app(proj, db_path=tmp_path / "demo_ro.db", require_auth=False, public_demo=True)
    demo_client = TestClient(demo_app)
    assert demo_client.put("/api/file", json={"path": "service.py", "content": "x=1"}).status_code == 403
