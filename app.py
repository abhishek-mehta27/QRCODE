"""Local HTTP web application server for the QR Code Generator."""

from __future__ import annotations

import argparse
import base64
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from qr_service import ValidationError, generate_qr, validate_options

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
MAX_REQUEST_BYTES = 64 * 1024


class QRAppHandler(BaseHTTPRequestHandler):
    """HTTP request handler serving static UI files and QR generation endpoints."""

    server_version = "QRStudioHTTP/1.0"

    def log_message(self, format: str, *args: object) -> None:
        """Keep server logs concise."""
        print(f"[qr-app] {self.address_string()} - {format % args}")

    def _send_bytes(
        self,
        status: HTTPStatus,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: HTTPStatus, payload: dict[str, object]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _serve_static(self, rel_path: str) -> None:
        target = (STATIC_DIR / rel_path).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "File not found."})
            return
        mime_type, _ = mimetypes.guess_type(str(target))
        content_type = mime_type or "application/octet-stream"
        if content_type.startswith("text/") or content_type == "application/javascript":
            content_type = f"{content_type}; charset=utf-8"
        self._send_bytes(HTTPStatus.OK, target.read_bytes(), content_type)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/":
            self._serve_static("index.html")
            return
        if path.startswith("/static/"):
            self._serve_static(path.removeprefix("/static/"))
            return
        if path == "/api/health":
            self._send_json(HTTPStatus.OK, {"status": "ok"})
            return
        if path == "/api/download":
            params = {k: v[0] for k, v in parse_qs(parsed.query).items() if v}
            try:
                options = validate_options(params)
                result = generate_qr(options)
            except ValidationError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_bytes(
                HTTPStatus.OK,
                result.data,
                result.content_type,
                extra_headers={
                    "Content-Disposition": f'attachment; filename="{result.filename}"',
                },
            )
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/generate":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length header."})
            return

        if content_length <= 0 or content_length > MAX_REQUEST_BYTES:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Request body is missing or too large."})
            return

        try:
            raw_body = self.rfile.read(content_length)
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Request body must be valid JSON."})
            return

        if not isinstance(payload, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "JSON payload must be an object."})
            return

        try:
            options = validate_options(payload)
            result = generate_qr(options)
        except ValidationError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return

        encoded = base64.b64encode(result.data).decode("ascii")
        self._send_json(
            HTTPStatus.OK,
            {
                "format": options.output_format,
                "content_type": result.content_type,
                "filename": result.filename,
                "data_url": f"data:{result.content_type.split(';')[0]};base64,{encoded}",
                "svg_text": result.data.decode("utf-8") if options.output_format == "svg" else None,
                "meta": {
                    "version": result.version,
                    "modules": result.modules,
                    "pixel_size": result.pixel_size,
                    "box_size": options.box_size,
                    "border": options.border,
                    "error_correction": options.error_correction,
                },
            },
        )


def create_server(host: str = "127.0.0.1", port: int = 8080) -> ThreadingHTTPServer:
    """Create a configured `ThreadingHTTPServer` instance."""
    return ThreadingHTTPServer((host, port), QRAppHandler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the QR Code Generator Web App.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "8080")),
        help="Port to listen on (default: 8080)",
    )
    args = parser.parse_args()

    server = create_server(args.host, args.port)
    actual_port = server.server_address[1]
    print(f"QR Code Generator running at http://{args.host}:{actual_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down QR Code Generator.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
