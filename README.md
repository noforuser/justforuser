# justforuser (`jfu`)

[![Live Demo](https://img.shields.io/badge/Live_Demo-justforuser.onrender.com-10b981?style=for-the-badge)](https://justforuser.onrender.com)

> **Try it in your browser:** **[https://justforuser.onrender.com](https://justforuser.onrender.com)** *(Click **"One-Click Reviewer Demo Access"** to explore without registration)*

**Cross-Stack Blast Radius, AST Structural Clone Detection, Tamper-Evident Audit Logs & VS Code / MCP Integration**

`justforuser` is a developer analysis platform built to uncover the blind spots that single-language static analyzers miss:

1. **Cross-Stack Blast Radius:** Connects `.env` configuration keys, SQL schema tables & columns, Python/Node backend API routes, and React/TypeScript frontend `fetch` calls in a **unified dependency graph** — showing everything that breaks across layers before you change a line of code.
2. **AST Structural & Cross-Language Twins:** Strips variable/function identifiers and compares normalized Abstract Syntax Tree (AST) control-flow skeletons (`Python ast` + `Tree-sitter`) to catch duplicated business logic — even across **different programming languages** (e.g., Python backend ↔ TypeScript frontend).
3. **Security, OAuth 2.0 & Tamper-Evident Audit Trail:**
   - Local accounts secured with CSPRNG-salted `scrypt` hashing, constant-time `hmac.compare_digest`, HTTP-only session cookies, and brute-force rate limiting.
   - Built-in **GitHub & Google OAuth 2.0** authorization flows.
   - One-time **Personal Access Tokens (`jfu_pat_...`)** stored as `SHA-256` digests on the server and inside the OS keychain (`SecretStorage`) in VS Code.
   - **HMAC-SHA256 Hash-Chained Audit Logs:** Every authentication, token, project scan, and MCP tool event links cryptographically to `prev_hash → entry_hash`, making database log tampering immediately detectable.
4. **VS Code Extension & Model Context Protocol (MCP):**
   - Ships with an MCP stdio server (`jfu mcp`) and a native VS Code extension (`vscode-ext/`) providing inline **CodeLens** blast/twin counts, **Problems** diagnostics, an embedded blueprint Webview, and automatic tool registration for VS Code AI assistants.
5. **Internationalization (`i18n`):** Defaults to **English (`EN`)** with built-in **Turkish (`TR`)** and automatic system-locale switching.

---

## Architecture

```text
justforuser/
├── engine/       # Core analyzer: Python AST, Tree-sitter JS/TS, SQL schema, .env, AST clone detector
├── cli/          # Rich terminal CLI (`jfu`) + standalone single-file HTML report exporter
├── server/       # FastAPI server: graph APIs, Auth, OAuth 2.0, PATs & HMAC-SHA256 audit log store
├── web/          # React 19 + TypeScript + Cytoscape layered architectural blueprint UI (EN / TR)
├── vscode-ext/   # VS Code extension: SecretStorage auth, CodeLens, Diagnostics, Webview & MCP provider
├── examples/     # Full-stack sample app (`demo-shop`) with cross-layer links & cross-language AST twins
└── tests/        # End-to-end pytest suite (blast radius, clones, auth, tamper detection, sandbox, MCP)
```

---

## Quick Start

### 1. Install Dependencies
```bash
python -m venv .venv
# Windows:
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\pip install --no-deps -e .

# Build Web UI:
cd web && npm install && npm run build && cd ..
```

### 2. Launch the Interactive Web Dashboard
```bash
jfu serve examples/demo-shop --port 8765
```
Open **`http://127.0.0.1:8765`** in your browser (or run `start.bat` on Windows).

### 3. CLI Commands
```bash
# Scan a repository and print warnings, AST twins, and hotspots:
jfu scan examples/demo-shop

# Inspect cross-stack blast radius + forgotten twins for any symbol, column, route, or .env key:
jfu impact examples/demo-shop calculate_total
jfu impact examples/demo-shop users.full_name

# Export a zero-dependency standalone interactive HTML report:
jfu report examples/demo-shop -o report.html

# Start the Model Context Protocol (MCP) server over stdio for AI coding agents:
jfu mcp examples/demo-shop
```

---

## Optional OAuth 2.0 Configuration

Set any of the following environment variables before starting `jfu serve` to enable social sign-in on the login screen:

```bash
export GITHUB_CLIENT_ID="..."
export GITHUB_CLIENT_SECRET="..."
export GOOGLE_CLIENT_ID="..."
export GOOGLE_CLIENT_SECRET="..."
```

---

## Running the Test Suite

```bash
pytest -v
```

---

## Cloud Deployment (Docker / Render / Hugging Face Spaces)

The repository includes a multi-stage [`Dockerfile`](./Dockerfile) and [`render.yaml`](./render.yaml) configured with `JFU_PUBLIC_DEMO=1` (sandboxing directory scans to bundled sample repositories and logging unauthorized path attempts to the cryptographic audit chain).
