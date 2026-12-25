"""Sherlock Mobile PWA & Orchestrator Server."""

import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

from sherlock.audit_log import MetadataAuditLogger
from sherlock.config import Tier, load_config
from sherlock.orchestrator import SherlockOrchestrator
from sherlock.tools import SherlockStubBackend, ToolRouter

PUBLIC_DIR = Path(__file__).parent / "public"
AUDIT_LOGGER = MetadataAuditLogger(os.environ.get("SHERLOCK_AUDIT_LOG", "data/audit_log.jsonl"))

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("image/webp", ".webp")


def build_orchestrator(tier: Tier = "prod") -> SherlockOrchestrator:
    config = load_config(tier=tier)
    backend = SherlockStubBackend(config)
    router = ToolRouter(backend=backend, audit_logger=AUDIT_LOGGER)
    return SherlockOrchestrator(config=config, router=router, audit_logger=AUDIT_LOGGER)


class SherlockHTTPHandler(BaseHTTPRequestHandler):
    server_version = "SherlockPWA/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Suppress raw request bodies; log only method/path/status
        super().log_message(format, *args)

    def _send_json(self, status_code: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 2_000_000:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            tier: Tier = "trial" if self.headers.get("X-Sherlock-Tier") == "trial" else "prod"
            cfg = load_config(tier=tier)
            self._send_json(
                200,
                {
                    "ok": True,
                    "model": cfg.model,
                    "tier": cfg.tier,
                    "api_key_configured": bool(cfg.api_key),
                    "zero_pii_logging": True,
                },
            )
            return

        if path == "/api/audit-log":
            self._send_json(200, {"events": AUDIT_LOGGER.recent_events(limit=30)})
            return

        # Serve static PWA files from /public
        rel = "index.html" if path == "/" else path.lstrip("/")
        target = (PUBLIC_DIR / rel).resolve()
        if not str(target).startswith(str(PUBLIC_DIR.resolve())) or not target.is_file():
            self.send_error(404, "Not Found")
            return

        ctype, _ = mimetypes.guess_type(str(target))
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        if rel == "sw.js":
            self.send_header("Service-Worker-Allowed", "/")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/chat":
            try:
                body = self._read_json()
            except json.JSONDecodeError:
                self._send_json(400, {"error": "Invalid JSON"})
                return

            message = str(body.get("message", "")).strip()
            if not message:
                self._send_json(400, {"error": "Message is required"})
                return

            tier_val = body.get("tier") or self.headers.get("X-Sherlock-Tier") or "prod"
            tier: Tier = "trial" if tier_val == "trial" else "prod"
            history = body.get("history") if isinstance(body.get("history"), list) else []

            orchestrator = build_orchestrator(tier=tier)
            result = orchestrator.handle_message(message, history=history)
            self._send_json(200, result)
            return

        if path.startswith("/api/tools/"):
            tool_name = path.removeprefix("/api/tools/").strip("/")
            try:
                args = self._read_json()
            except json.JSONDecodeError:
                self._send_json(400, {"error": "Invalid JSON"})
                return

            orchestrator = build_orchestrator(tier="prod")
            result = orchestrator.router.execute(tool_name, args)
            self._send_json(200, result)
            return

        self.send_error(404, "Not Found")


def run_server(host: str = "0.0.0.0", port: int = 8080) -> None:
    server = ThreadingHTTPServer((host, port), SherlockHTTPHandler)
    print(f"Sherlock PWA listening on http://{host}:{port}")
    server.serve_forever()


if __name__ == "__main__":
    run_server(
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "8080")),
    )
