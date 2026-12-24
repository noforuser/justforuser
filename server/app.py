"""FastAPI server exposing analysis, authentication, OAuth2, PATs, and tamper-evident audit logs."""
from __future__ import annotations

import hashlib
import hmac
import os
import sys
import threading
import urllib.parse
from pathlib import Path

from dotenv import load_dotenv
import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from engine import analyze
from engine.analyzer import Analysis
from engine.cache import AnalysisCache, SessionProjects
from engine.diff_shield import analyze_diff, run_git_diff
from engine.util import MAX_FILE_BYTES, is_env_file, read_text, rel
from engine.whatif import simulate_merge_twins, simulate_move
from server.github_scanner import MAX_ZIP_BYTES, extract_zip_safely, fetch_github_repo
from server.security import SESSION_TTL_SECONDS, AuthUser, SecurityStore

REPO_ROOT = Path(__file__).resolve().parent.parent
# PyInstaller unpacks bundled data under sys._MEIPASS; in dev this is the repo root.
BUNDLE_ROOT = Path(getattr(sys, "_MEIPASS", REPO_ROOT)).resolve()
IS_FROZEN = bool(getattr(sys, "frozen", False))
load_dotenv(REPO_ROOT / ".env", override=False)
WEB_DIST = BUNDLE_ROOT / "web" / "dist"
DEMO_SHOP = BUNDLE_ROOT / "examples" / "demo-shop"
COOKIE_NAME = "jfu_session"
OAUTH_STATE_COOKIE = "jfu_oauth_state"

APP_VERSION = "0.4.0"
COPYRIGHT = "Copyright (c) 2026 noforuser (justforuser contributors)"
THIRD_PARTY_NOTICES = [
    {"name": name, "license": license_id, "role": role}
    for name, license_id, role in (
        ("Python", "PSF-2.0", "Language runtime"),
        ("FastAPI", "MIT", "HTTP API framework"),
        ("Starlette", "BSD-3-Clause", "ASGI toolkit"),
        ("Uvicorn", "BSD-3-Clause", "Embedded ASGI server"),
        ("Pydantic / pydantic-core", "MIT", "Request validation"),
        ("HTTPX / HTTPCore", "BSD-3-Clause", "HTTP client"),
        ("AnyIO", "MIT", "Async compatibility layer"),
        ("h11", "MIT", "HTTP/1.1 protocol"),
        ("certifi", "MPL-2.0", "CA certificate bundle"),
        ("idna", "BSD-3-Clause", "Internationalized domain names"),
        ("python-dotenv", "BSD-3-Clause", ".env loading"),
        ("Click", "BSD-3-Clause", "Command line interface"),
        ("Rich", "MIT", "Terminal output"),
        ("tree-sitter", "MIT", "Source parsing"),
        ("tree-sitter JavaScript, TypeScript, Java, Go grammars", "MIT", "Language grammars"),
        ("pywebview", "BSD-3-Clause", "Native desktop window"),
        ("Python.NET / clr-loader", "MIT", "Windows interop for pywebview"),
        ("Microsoft Edge WebView2 SDK", "BSD-3-Clause", "Embedded browser loader"),
        ("PyInstaller bootloader", "GPL-2.0 with bootloader exception", "Executable packaging"),
        ("React / React DOM / Scheduler", "MIT", "User interface"),
        ("Cytoscape.js", "MIT", "Graph rendering"),
        ("cytoscape-fcose / cose-base / layout-base", "MIT", "Graph layout"),
    )
]


def _read_license() -> str:
    for base in (BUNDLE_ROOT, REPO_ROOT):
        try:
            return (base / "LICENSE").read_text(encoding="utf-8")
        except OSError:
            continue
    return ""


def _read_notices() -> str:
    for base in (BUNDLE_ROOT, REPO_ROOT):
        try:
            return (base / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")
        except OSError:
            continue
    return ""


class ProjectSwitch(BaseModel):
    path: str


class RegisterBody(BaseModel):
    email: str
    username: str
    password: str
    preferred_lang: str = "auto"


class LoginBody(BaseModel):
    identifier: str
    password: str
    client_type: str = "web"


class LangBody(BaseModel):
    preferred_lang: str


class TokenCreateBody(BaseModel):
    label: str = "VS Code Extension"


class GithubScanBody(BaseModel):
    repo: str


class WhatIfMoveBody(BaseModel):
    node_id: str
    target_file: str


class WhatIfMergeBody(BaseModel):
    keep_id: str
    remove_id: str


class FileSaveBody(BaseModel):
    path: str
    content: str


def _client_ip(req: Request) -> str:
    return req.client.host if req.client else "127.0.0.1"


def _extract_token(req: Request) -> str | None:
    auth = req.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return req.cookies.get(COOKIE_NAME)


def _env_clean(key: str) -> str:
    return os.getenv(key, "").strip()


def _oauth_configured() -> dict[str, bool]:
    return {
        "github": bool(_env_clean("GITHUB_CLIENT_ID") and _env_clean("GITHUB_CLIENT_SECRET")),
        "google": bool(_env_clean("GOOGLE_CLIENT_ID") and _env_clean("GOOGLE_CLIENT_SECRET")),
    }


def create_app(
    project: str | Path | None = None,
    *,
    db_path: Path | None = None,
    require_auth: bool = True,
    public_demo: bool | None = None,
    desktop_mode: bool = False,
) -> FastAPI:
    initial_root = Path(project).resolve() if project is not None else None
    is_desktop = desktop_mode or os.getenv("JFU_DESKTOP", "") == "1"
    dialog_lock = threading.Lock()
    is_public_demo = (
        public_demo
        if public_demo is not None
        else os.getenv("JFU_PUBLIC_DEMO", "").lower() in ("1", "true", "yes")
    )
    demo_login_enabled = is_public_demo or os.getenv("JFU_DEMO_LOGIN", "1").lower() in ("1", "true", "yes")
    allowed_demo_roots = {
        REPO_ROOT.resolve(),
        DEMO_SHOP.resolve(),
    }
    if initial_root is not None:
        allowed_demo_roots.add(initial_root)
    store = SecurityStore(db_path=db_path)
    analysis_cache = AnalysisCache(max_entries=16)
    session_projects = SessionProjects(default_root=initial_root, max_sessions=256)
    if initial_root is not None:
        analysis_cache.get(initial_root)
    lock = threading.Lock()

    app = FastAPI(title="justforuser", version=APP_VERSION)
    app.state.security = store
    app.state.analysis_cache = analysis_cache
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _session_key(req: Request) -> str:
        raw = _extract_token(req)
        if raw:
            return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
        return f"anon:{_client_ip(req)}"

    def _active_root(req: Request) -> Path | None:
        return session_projects.get_root(_session_key(req))

    def current(req: Request, *, force: bool = False) -> Analysis:
        active = _active_root(req)
        if active is None:
            raise HTTPException(400, "No project imported yet")
        return analysis_cache.get(active, force=force)

    def get_optional_user(req: Request) -> tuple[AuthUser, str] | None:
        return store.authenticate_token(_extract_token(req))

    def require_user(req: Request) -> tuple[AuthUser | None, str]:
        found = get_optional_user(req)
        if found:
            return found
        if not require_auth:
            return None, "anonymous"
        raise HTTPException(401, "Authentication required")

    def _is_https(req: Request) -> bool:
        return req.url.scheme == "https" or req.headers.get("x-forwarded-proto", "").lower() == "https"

    def _external_base_url(req: Request) -> str:
        base = str(req.base_url).rstrip("/")
        if _is_https(req) and base.startswith("http://"):
            base = "https://" + base[7:]
        return base

    def _set_session_cookie(resp: Response, token: str, req: Request) -> None:
        resp.set_cookie(
            key=COOKIE_NAME,
            value=token,
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=_is_https(req),
            path="/",
        )

    # ================================================================ AUTH & AUDIT

    @app.get("/api/auth/status")
    def auth_status(req: Request) -> dict:
        found = get_optional_user(req)
        return {
            "auth_required": require_auth,
            "has_users": store.has_any_user(),
            "user": found[0].to_dict() if found else None,
            "client_type": found[1] if found else None,
            "oauth": _oauth_configured(),
            "public_demo": is_public_demo,
            "demo_login_enabled": demo_login_enabled,
            "desktop_mode": is_desktop,
        }

    # ================================================================ ABOUT & DESKTOP

    @app.get("/api/about")
    def about() -> dict:
        return {
            "name": "justforuser",
            "version": APP_VERSION,
            "edition": "Desktop Application" if is_desktop else "Web Server",
            "copyright": COPYRIGHT,
            "license": "MIT",
            "license_text": _read_license(),
            "third_party_notices": THIRD_PARTY_NOTICES,
            "third_party_full_text": _read_notices(),
        }

    @app.post("/api/desktop/pick-folder")
    def pick_folder(req: Request, _auth: tuple[AuthUser | None, str] = Depends(require_user)) -> dict:
        picker = getattr(app.state, "pick_folder", None)
        if not is_desktop or not callable(picker):
            raise HTTPException(403, "Native folder picker is only available in the desktop application")
        # A bodyless POST needs no CORS preflight, so reject other web origins explicitly.
        origin = req.headers.get("origin")
        if origin and urllib.parse.urlsplit(origin).netloc != req.headers.get("host"):
            raise HTTPException(403, "Cross-origin request rejected")
        if not dialog_lock.acquire(blocking=False):
            raise HTTPException(409, "A folder dialog is already open")
        try:
            chosen = picker()
        finally:
            dialog_lock.release()
        return {"path": str(chosen) if chosen else None}

    @app.post("/api/auth/demo-login")
    def auth_demo_login(req: Request, resp: Response) -> dict:
        if not demo_login_enabled:
            raise HTTPException(403, "Demo login is disabled")
        user, token = store.login_demo_guest(ip_address=_client_ip(req))
        _set_session_cookie(resp, token, req)
        return {"user": user.to_dict(), "token": token}

    @app.post("/api/auth/register")
    def auth_register(body: RegisterBody, req: Request, resp: Response) -> dict:
        if is_public_demo:
            raise HTTPException(403, "Public registration is disabled in demo mode")
        try:
            user, token = store.register_local(
                email=body.email,
                username=body.username,
                password=body.password,
                preferred_lang=body.preferred_lang if body.preferred_lang in ("auto", "tr", "en") else "auto",
                ip_address=_client_ip(req),
            )
        except ValueError as e:
            raise HTTPException(400, str(e))
        _set_session_cookie(resp, token, req)
        return {"user": user.to_dict(), "token": token}

    @app.post("/api/auth/login")
    def auth_login(body: LoginBody, req: Request, resp: Response) -> dict:
        try:
            user, token = store.login_local(
                identifier=body.identifier,
                password=body.password,
                client_type=body.client_type,
                ip_address=_client_ip(req),
                user_agent=req.headers.get("User-Agent"),
            )
        except PermissionError as e:
            code = 429 if str(e) == "rate_limited" else 401
            raise HTTPException(code, str(e))
        _set_session_cookie(resp, token, req)
        return {"user": user.to_dict(), "token": token}

    @app.post("/api/auth/logout")
    def auth_logout(req: Request, resp: Response) -> dict:
        tok = _extract_token(req)
        if tok:
            store.logout(tok, ip_address=_client_ip(req))
        resp.delete_cookie(COOKIE_NAME, path="/")
        return {"ok": True}

    @app.patch("/api/auth/preferences")
    def update_prefs(body: LangBody, auth: tuple[AuthUser | None, str] = Depends(require_user)) -> dict:
        user, _ = auth
        if not user:
            raise HTTPException(401, "Authentication required")
        try:
            updated = store.update_language(user.id, body.preferred_lang)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"user": updated.to_dict()}

    @app.get("/api/auth/tokens")
    def list_tokens(auth: tuple[AuthUser | None, str] = Depends(require_user)) -> dict:
        user, _ = auth
        if not user:
            raise HTTPException(401, "Authentication required")
        return {"tokens": store.list_pats(user.id)}

    @app.post("/api/auth/tokens")
    def create_token(
        body: TokenCreateBody,
        req: Request,
        auth: tuple[AuthUser | None, str] = Depends(require_user),
    ) -> dict:
        user, _ = auth
        if not user:
            raise HTTPException(401, "Authentication required")
        return store.create_pat(user, body.label, ip_address=_client_ip(req))

    @app.delete("/api/auth/tokens/{token_id}")
    def revoke_token(
        token_id: int,
        req: Request,
        auth: tuple[AuthUser | None, str] = Depends(require_user),
    ) -> dict:
        user, _ = auth
        if not user:
            raise HTTPException(401, "Authentication required")
        store.revoke_pat(user, token_id, ip_address=_client_ip(req))
        return {"ok": True}

    @app.get("/api/auth/audit")
    def get_audit_logs(
        req: Request,
        auth: tuple[AuthUser | None, str] = Depends(require_user),
    ) -> dict:
        user, ctype = auth
        if require_auth and (not user or user.role != "admin"):
            store.log_event(
                "security.admin_access_denied",
                user_id=user.id if user else None,
                actor=user.username if user else "anonymous",
                client_type=ctype,
                ip_address=_client_ip(req),
                meta={"endpoint": "/api/auth/audit"},
            )
            raise HTTPException(403, "Administrator access required to view audit logs")
        return {
            "integrity": store.verify_audit_chain(),
            "entries": store.list_audit_logs(user_id=None, limit=120),
        }

    # ================================================================ OAUTH 2.0

    @app.get("/api/auth/oauth/{provider}/start")
    def oauth_start(provider: str, req: Request) -> RedirectResponse:
        base_url = _external_base_url(req)
        redirect_uri = f"{base_url}/api/auth/oauth/{provider}/callback"
        st = store.create_oauth_state(provider)

        if provider == "github":
            cid = _env_clean("GITHUB_CLIENT_ID")
            if not cid:
                raise HTTPException(400, "GITHUB_CLIENT_ID not configured")
            params = urllib.parse.urlencode(
                {"client_id": cid, "redirect_uri": redirect_uri, "scope": "read:user user:email", "state": st}
            )
            resp = RedirectResponse(f"https://github.com/login/oauth/authorize?{params}")
        elif provider == "google":
            cid = _env_clean("GOOGLE_CLIENT_ID")
            if not cid:
                raise HTTPException(400, "GOOGLE_CLIENT_ID not configured")
            params = urllib.parse.urlencode(
                {
                    "client_id": cid,
                    "redirect_uri": redirect_uri,
                    "response_type": "code",
                    "scope": "openid email profile",
                    "state": st,
                }
            )
            resp = RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")
        else:
            raise HTTPException(404, "Unsupported OAuth provider")

        resp.set_cookie(
            key=OAUTH_STATE_COOKIE,
            value=st,
            max_age=600,
            httponly=True,
            samesite="lax",
            secure=_is_https(req),
            path="/",
        )
        return resp

    @app.get("/api/auth/oauth/{provider}/callback")
    def oauth_callback(provider: str, code: str, state: str, req: Request) -> RedirectResponse:
        cookie_state = req.cookies.get(OAUTH_STATE_COOKIE, "")
        if not cookie_state or not hmac.compare_digest(cookie_state, state):
            raise HTTPException(400, "OAuth state does not match browser session")
        if not store.consume_oauth_state(state, provider):
            raise HTTPException(400, "Invalid or expired OAuth state")
        base_url = _external_base_url(req)
        redirect_uri = f"{base_url}/api/auth/oauth/{provider}/callback"

        with httpx.Client(timeout=15) as client:
            if provider == "github":
                tok_res = client.post(
                    "https://github.com/login/oauth/access_token",
                    headers={"Accept": "application/json"},
                    data={
                        "client_id": _env_clean("GITHUB_CLIENT_ID"),
                        "client_secret": _env_clean("GITHUB_CLIENT_SECRET"),
                        "code": code,
                        "redirect_uri": redirect_uri,
                    },
                ).json()
                access = tok_res.get("access_token")
                if not access:
                    raise HTTPException(400, "GitHub token exchange failed")
                gh_headers = {"Authorization": f"Bearer {access}", "Accept": "application/vnd.github+json"}
                prof = client.get("https://api.github.com/user", headers=gh_headers).json()
                emails = client.get("https://api.github.com/user/emails", headers=gh_headers).json()
                verified_primary = next(
                    (e["email"] for e in emails if isinstance(e, dict) and e.get("primary") and e.get("verified")),
                    None,
                )
                verified_any = verified_primary or next(
                    (e["email"] for e in emails if isinstance(e, dict) and e.get("verified")),
                    None,
                )
                email = verified_any or f"{prof['id']}@users.noreply.github.com"
                email_verified = bool(verified_any) or email.endswith("@users.noreply.github.com")
                try:
                    _user, sess_tok = store.login_or_create_oauth(
                        provider="github",
                        sub=str(prof["id"]),
                        email=email,
                        username=prof.get("login", "ghuser"),
                        email_verified=email_verified,
                        allow_first_user_admin=not is_public_demo,
                        ip_address=_client_ip(req),
                    )
                except PermissionError as e:
                    raise HTTPException(403, str(e))
            elif provider == "google":
                tok_res = client.post(
                    "https://oauth2.googleapis.com/token",
                    data={
                        "client_id": _env_clean("GOOGLE_CLIENT_ID"),
                        "client_secret": _env_clean("GOOGLE_CLIENT_SECRET"),
                        "code": code,
                        "grant_type": "authorization_code",
                        "redirect_uri": redirect_uri,
                    },
                ).json()
                access = tok_res.get("access_token")
                if not access:
                    raise HTTPException(400, "Google token exchange failed")
                prof = client.get(
                    "https://www.googleapis.com/oauth2/v3/userinfo",
                    headers={"Authorization": f"Bearer {access}"},
                ).json()
                if not prof.get("email_verified"):
                    raise HTTPException(403, "Google account email is not verified")
                try:
                    _user, sess_tok = store.login_or_create_oauth(
                        provider="google",
                        sub=str(prof["sub"]),
                        email=prof["email"],
                        username=prof.get("name") or prof["email"].split("@")[0],
                        email_verified=True,
                        allow_first_user_admin=not is_public_demo,
                        ip_address=_client_ip(req),
                    )
                except PermissionError as e:
                    raise HTTPException(403, str(e))
            else:
                raise HTTPException(404, "Unsupported OAuth provider")

        redirect = RedirectResponse(url="/", status_code=302)
        redirect.delete_cookie(OAUTH_STATE_COOKIE, path="/")
        _set_session_cookie(redirect, sess_tok, req)
        return redirect

    # ================================================================ ANALYSIS

    @app.get("/api/analysis")
    def get_analysis(req: Request, auth: tuple[AuthUser | None, str] = Depends(require_user)) -> dict:
        presets = []
        if not is_desktop:
            if DEMO_SHOP.is_dir():
                presets.append({"label": "demo-shop", "path": str(DEMO_SHOP)})
            if not IS_FROZEN:
                presets.append({"label": "justforuser", "path": str(REPO_ROOT)})
        active = _active_root(req)
        if active is None:
            return {
                "empty": True,
                "root": "",
                "nodes": [],
                "edges": [],
                "clones": [],
                "warnings": [],
                "stats": {"nodes": {}, "edges": 0, "clones": {}, "warnings": {}},
                "coverage": {},
                "hotspots": [],
                "snippets": {},
                "presets": presets,
            }
        data = analysis_cache.get(active).to_dict(with_snippets=True)
        data["empty"] = False
        data["presets"] = presets
        return data

    @app.post("/api/project/close")
    def close_project(req: Request, auth: tuple[AuthUser | None, str] = Depends(require_user)) -> dict:
        user, ctype = auth
        session_projects.clear_root(_session_key(req))
        store.log_event(
            "project.closed",
            user_id=user.id if user else None,
            actor=user.username if user else "anonymous",
            client_type=ctype,
            ip_address=_client_ip(req),
            meta={},
        )
        return {"empty": True}

    @app.post("/api/import-zip")
    async def import_zip_archive(req: Request, auth: tuple[AuthUser | None, str] = Depends(require_user)) -> dict:
        import re as _re
        import zipfile as _zf

        user, ctype = auth
        if is_public_demo:
            raise HTTPException(403, "ZIP upload is disabled in public demo mode")
        raw_bytes = await req.body()
        if not raw_bytes:
            raise HTTPException(400, "Uploaded ZIP archive is empty")
        if len(raw_bytes) > MAX_ZIP_BYTES:
            raise HTTPException(400, "ZIP archive exceeds 25 MB limit")
        raw_name = urllib.parse.unquote(req.headers.get("x-filename", "imported-project.zip"))
        stem = Path(raw_name).stem or "imported-project"
        safe_slug = _re.sub(r"[^A-Za-z0-9_.-]+", "-", stem).strip("-.")[:64] or "imported-project"
        base_dir = (Path.home() / ".justforuser" / "imported_projects").resolve()
        base_dir.mkdir(parents=True, exist_ok=True)
        dest = (base_dir / safe_slug).resolve()
        if not dest.is_relative_to(base_dir):
            raise HTTPException(400, "Invalid archive name")

        try:
            with analysis_cache.lock_for(dest):
                count = extract_zip_safely(raw_bytes, dest)
        except (_zf.BadZipFile, ValueError) as e:
            raise HTTPException(400, f"Invalid ZIP archive: {e}")

        if count == 0:
            raise HTTPException(400, "No supported source files (.py, .ts, .js, .java, .go, .sql, .prisma, .env) found in ZIP")

        analyzed = analysis_cache.get(dest, force=True)
        with lock:
            allowed_demo_roots.add(dest)
        session_projects.set_root(_session_key(req), dest)
        store.log_event(
            "project.imported_zip",
            user_id=user.id if user else None,
            actor=user.username if user else "anonymous",
            client_type=ctype,
            ip_address=_client_ip(req),
            meta={"project": safe_slug, "files": count},
        )
        return {"project": safe_slug, "root": str(dest), "stats": analyzed.stats()}

    @app.post("/api/rescan")
    def rescan(req: Request, auth: tuple[AuthUser | None, str] = Depends(require_user)) -> dict:
        user, ctype = auth
        active = _active_root(req)
        if active is None:
            raise HTTPException(400, "No project imported yet")
        fresh = current(req, force=True)
        store.log_event(
            "scan.rescan",
            user_id=user.id if user else None,
            actor=user.username if user else "anonymous",
            client_type=ctype,
            ip_address=_client_ip(req),
            meta={"project": active.name},
        )
        return fresh.stats()

    @app.post("/api/project")
    def switch_project(
        body: ProjectSwitch,
        req: Request,
        auth: tuple[AuthUser | None, str] = Depends(require_user),
    ) -> dict:
        user, ctype = auth
        target = Path(body.path).expanduser().resolve()
        with lock:
            is_allowed = target in allowed_demo_roots
        if is_public_demo and not is_allowed:
            store.log_event(
                "security.sandbox_blocked",
                user_id=user.id if user else None,
                actor=user.username if user else "anonymous",
                client_type=ctype,
                ip_address=_client_ip(req),
                meta={"attempted_path": body.path[:80]},
            )
            raise HTTPException(403, "Public demo mode restricts scanning to bundled sample repositories")
        if not target.exists() or not target.is_dir():
            raise HTTPException(400, f"Directory not found: {body.path}")
        analyzed = analysis_cache.get(target)
        session_projects.set_root(_session_key(req), target)
        store.log_event(
            "project.switched",
            user_id=user.id if user else None,
            actor=user.username if user else "anonymous",
            client_type=ctype,
            ip_address=_client_ip(req),
            meta={"project": target.name},
        )
        return analyzed.stats()

    @app.get("/api/impact")
    def get_impact(req: Request, node: str = Query(...), _auth: tuple[AuthUser | None, str] = Depends(require_user)) -> dict:
        try:
            return current(req).impact(node)
        except KeyError:
            raise HTTPException(404, f"Unknown node: {node}")

    @app.get("/api/search")
    def search(req: Request, q: str = Query(..., min_length=1), _auth: tuple[AuthUser | None, str] = Depends(require_user)) -> list[dict]:
        return [n.to_dict() for n in current(req).find(q)]

    @app.get("/api/snippet")
    def snippet(
        req: Request,
        node: str = Query(...),
        context: int = 2,
        _auth: tuple[AuthUser | None, str] = Depends(require_user),
    ) -> dict:
        s = current(req).snippet(node, context=max(0, min(context, 20)))
        if s is None:
            raise HTTPException(404, "No source for this node")
        return s

    @app.post("/api/github-scan")
    def github_scan(
        body: GithubScanBody,
        req: Request,
        auth: tuple[AuthUser | None, str] = Depends(require_user),
    ) -> dict:
        user, ctype = auth
        try:
            dest, slug = fetch_github_repo(body.repo, guard=analysis_cache.lock_for)
        except LookupError as e:
            raise HTTPException(404, str(e))
        except ValueError as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            raise HTTPException(502, str(e))

        resolved_dest = dest.resolve()
        analyzed = analysis_cache.get(resolved_dest, force=True)
        with lock:
            allowed_demo_roots.add(resolved_dest)
        session_projects.set_root(_session_key(req), resolved_dest)

        store.log_event(
            "github.repo_scanned",
            user_id=user.id if user else None,
            actor=user.username if user else "anonymous",
            client_type=ctype,
            ip_address=_client_ip(req),
            meta={"repo": slug},
        )
        return {"repo": slug, "stats": analyzed.stats()}

    @app.get("/api/diff")
    def get_diff_impact(
        req: Request,
        base: str = Query("HEAD~1"),
        _auth: tuple[AuthUser | None, str] = Depends(require_user),
    ) -> dict:
        root_path = _active_root(req)
        if root_path is None:
            raise HTTPException(400, "No project imported yet")
        try:
            raw_diff = run_git_diff(root_path, base=base)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return analyze_diff(current(req), raw_diff)

    @app.post("/api/whatif/move")
    def whatif_move(
        body: WhatIfMoveBody,
        req: Request,
        _auth: tuple[AuthUser | None, str] = Depends(require_user),
    ) -> dict:
        try:
            return simulate_move(current(req), body.node_id, body.target_file)
        except KeyError:
            raise HTTPException(404, f"Unknown node: {body.node_id}")
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/whatif/merge-twins")
    def whatif_merge(
        body: WhatIfMergeBody,
        req: Request,
        _auth: tuple[AuthUser | None, str] = Depends(require_user),
    ) -> dict:
        try:
            return simulate_merge_twins(current(req), body.keep_id, body.remove_id)
        except KeyError as e:
            raise HTTPException(404, str(e))

    def _resolve_project_file(req: Request, rel_path: str) -> tuple[Path, Path]:
        active = _active_root(req)
        if active is None:
            raise HTTPException(400, "No project imported yet")
        active_resolved = active.resolve()
        cleaned = rel_path.strip().replace("\\", "/").lstrip("/")
        if not cleaned or "/.git/" in f"/{cleaned}/" or cleaned.startswith(".git/"):
            raise HTTPException(403, "Invalid file path")
        target = (active_resolved / cleaned).resolve()
        if target == active_resolved or not target.is_relative_to(active_resolved):
            raise HTTPException(403, "File path escapes active project root")
        return active_resolved, target

    @app.get("/api/file")
    def read_project_file(
        req: Request,
        path: str = Query(..., min_length=1),
        _auth: tuple[AuthUser | None, str] = Depends(require_user),
    ) -> dict:
        active_resolved, target = _resolve_project_file(req, path)
        if not target.is_file():
            raise HTTPException(404, f"File not found: {path}")
        if is_public_demo and is_env_file(target.name):
            raise HTTPException(403, "Environment files are redacted in public demo mode")
        if target.stat().st_size > MAX_FILE_BYTES:
            raise HTTPException(400, "File exceeds 1 MB editor limit")
        return {
            "path": rel(active_resolved, target),
            "content": read_text(target),
            "readonly": bool(is_public_demo),
        }

    @app.put("/api/file")
    def save_project_file(
        body: FileSaveBody,
        req: Request,
        auth: tuple[AuthUser | None, str] = Depends(require_user),
    ) -> dict:
        user, ctype = auth
        if is_public_demo:
            raise HTTPException(403, "Public demo mode is read-only")
        origin = req.headers.get("origin")
        if origin and urllib.parse.urlsplit(origin).netloc != req.headers.get("host"):
            raise HTTPException(403, "Cross-origin write rejected")
        active_resolved, target = _resolve_project_file(req, body.path)
        if not target.is_file():
            raise HTTPException(404, f"File not found: {body.path}")
        raw_text = body.content.replace("\r\n", "\n")
        encoded_check = raw_text.encode("utf-8")
        if len(encoded_check) > MAX_FILE_BYTES:
            raise HTTPException(400, "File exceeds 1 MB editor limit")

        # Preserve CRLF if the existing file on disk used CRLF
        try:
            existing_bytes = target.read_bytes()
            use_crlf = b"\r\n" in existing_bytes
        except OSError:
            use_crlf = False
        final_bytes = (raw_text.replace("\n", "\r\n") if use_crlf else raw_text).encode("utf-8")
        with analysis_cache.lock_for(active_resolved):
            target.write_bytes(final_bytes)
        fresh = analysis_cache.get(active_resolved, force=True)
        rel_str = rel(active_resolved, target)
        store.log_event(
            "file.saved",
            user_id=user.id if user else None,
            actor=user.username if user else "anonymous",
            client_type=ctype,
            ip_address=_client_ip(req),
            meta={"file": rel_str, "bytes": len(final_bytes)},
        )
        return {"ok": True, "path": rel_str, "stats": fresh.stats()}

    if WEB_DIST.exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(
                WEB_DIST / "index.html",
                headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
            )

    return app
