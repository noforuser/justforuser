# justforuser (`jfu`)

[![Download Windows EXE](https://img.shields.io/badge/Download_for_Windows-justforuser.exe_(x64)-10b981?style=for-the-badge&logo=windows)](https://github.com/noforuser/justforuser/releases/latest/download/justforuser.exe)
[![GitHub Release](https://img.shields.io/github/v/release/noforuser/justforuser?style=for-the-badge&color=3b82f6)](https://github.com/noforuser/justforuser/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b?style=for-the-badge)](./LICENSE)

> **Direct Windows Desktop Download (No installation required):**
> - **Standalone Executable:** [**`justforuser.exe`**](https://github.com/noforuser/justforuser/releases/latest/download/justforuser.exe) *(Single-file Windows 10/11 x64 desktop studio)*
> - **Full Release Archive (`.zip`):** [**`justforuser-v0.4.0-win64.zip`**](https://github.com/noforuser/justforuser/releases/latest) *(Includes `justforuser.exe`, `LICENSE.txt`, and `THIRD_PARTY_NOTICES.txt`)*

**Cross-Stack Blast Radius Studio, Folder-Agnostic AST Stack Classifier, Live Diagnostic Code Editor & Structural Twin Analyzer**

`justforuser` is a native desktop studio, CLI, VS Code extension, and MCP server built to uncover cross-layer dependencies, contract breakages, and duplicated logic across polyglot codebases.

---

## Key Capabilities

1. **Clean Desktop Studio with 1-Click Project Import (`justforuser.exe`):**
   - Launches directly into a clean workspace powered by Microsoft Edge WebView2 — import any **local project directory**, **`.zip` archive**, or **public GitHub repository URL (`https://github.com/owner/repo`)** in one click.
   - Customizable **Category Colors** across the interactive blueprint, legend, sidebar, and inspector (with instant reset to curated defaults).
2. **Folder-Agnostic AST & Dependency-Graph Stack Inference:**
   - Classifies files and functions into **Frontend**, **API / HTTP**, **Backend**, **Database**, and **Config (`.env`)** purely from **AST code semantics** (JSX, DOM APIs, React/UI hooks, Python UI toolkits, HTTP route handlers, SQL/ORM queries, server runtimes) and **import/call graph propagation** — regardless of how directories are named.
   - Displays transparent **AST Stack Detection** proof tags on every node.
3. **Interactive Blast Simulator with Predicted Error Codes & Breakpoint Lines:**
   - Trace step-by-step propagation waves from `.env` keys and SQL / **Prisma** / **SQLAlchemy** / **JPA** columns through **FastAPI / Flask / Express / Spring Boot / Go** routes up to **React / TypeScript** UI components (`tsconfig.json` `paths` + `snake_case ↔ camelCase` DTO field matching).
   - Click any propagation wave card to inspect its **Predicted Error Code** (`TS2554 / TypeError`, `HTTP 500 / 422`, `SQLSTATE 42703`, `UI undefined`), simulated diagnostic console output, causal chain, and **highlighted breakpoint line** in the actual source code.
4. **Built-In Code Editor & Live Diagnostics (`Ctrl+S` Direct Disk Save):**
   - View all existing **syntax errors**, **broken API contracts**, **missing/unused `.env` keys**, **unknown SQL tables**, and **AST code twins** line-by-line inside the **Code Editor** tab.
   - Edit source files directly inside the app and press **`Save to File (Ctrl+S)`** to write changes back to disk and re-analyze the entire architecture immediately.
5. **AST Structural & Cross-Language Twins (with Baseline & Ignore Controls):**
   - Compares identifier-erased AST control-flow skeletons across `Python`, `TypeScript/JavaScript`, `Java`, and `Go` to catch duplicated business rules across files and languages.
   - Supports `# jfu:ignore` / `// jfu:ignore` comments and `.jfu-baseline.json` (`jfu clones --write-baseline`).
6. **What-If Drag-and-Drop Refactor Sandbox & Pull Request Shield:**
   - Simulate moving functions between files or merging structural twins before editing code (computing Tarjan SCC circular dependency deltas and import rewrites).
   - Includes `jfu diff --markdown` and a sticky Pull Request review GitHub Action (`.github/workflows/pr-shield.yml`).
7. **VS Code Extension, MCP Server & Tamper-Evident Security Store:**
   - Native VS Code extension (`vscode-ext/`) and MCP stdio server (`jfu mcp`) for AI coding agents.
   - Optional local authentication (`--require-auth`) with `scrypt` password hashing, Personal Access Tokens (`jfu_pat_...`), and an **HMAC-SHA256 hash-chained audit trail**.
   - Built-in **English (`EN`)** and **Turkish (`TR`)** localization, plus in-app **MIT License & Third-Party Open-Source Notices** viewer.

---

## Repository Structure

```text
justforuser/
├── desktop/      # Native Windows WebView2 launcher, .ico generator, PE VersionInfo & OSS license collector
├── engine/       # Core AST parsers (Python, JS/TS, Java, Go, SQL, Prisma), stack inference, clones & What-If
├── server/       # Embedded FastAPI engine, ZIP/GitHub importer, live file editor API & security audit store
├── web/          # React 19 + TypeScript + Cytoscape studio UI (Map, Blast Simulator, Code Editor, Twins, Audit)
├── cli/          # Rich terminal CLI (`jfu`) + standalone HTML report exporter
├── vscode-ext/   # VS Code extension: CodeLens, Diagnostics, Webview & MCP tool provider
├── examples/     # Full-stack polyglot sample project (`demo-shop`) for automated tests & CLI demos
└── tests/        # End-to-end pytest suite (19 integration & security regression tests)
```

---

## Running & Building from Source

### 1. Run the Desktop App or CLI from Source
```bash
python -m venv .venv
# Windows:
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\pip install pywebview pillow pyinstaller
.\.venv\Scripts\pip install --no-deps -e .

# Build Frontend UI:
cd web && npm install && npm run build && cd ..

# Launch Native Desktop Window:
.\.venv\Scripts\python desktop/launcher.py
```

### 2. Compile Standalone Windows `justforuser.exe`
```powershell
.\.venv\Scripts\python desktop\make_icon.py
.\.venv\Scripts\python desktop\collect_licenses.py
.\.venv\Scripts\pyinstaller --noconfirm justforuser.spec
# Output: dist\justforuser.exe
```

### 3. CLI & MCP Commands
```bash
# Scan a project directory in the terminal:
jfu scan path/to/project

# Inspect cross-stack blast radius & forgotten twins:
jfu impact path/to/project calculate_total

# Check PR diff blast radius and fail CI on unupdated structural twins:
jfu diff . --base HEAD~1 --fail-on-twins

# Start the Model Context Protocol (MCP) server over stdio:
jfu mcp path/to/project
```

---

## Running the Test Suite

```bash
pytest -v
```

---

## License

Released under the [MIT License](./LICENSE). Third-party open-source attributions and license texts for bundled dependencies are documented in [`THIRD_PARTY_NOTICES.txt`](./THIRD_PARTY_NOTICES.txt).
