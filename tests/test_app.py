"""Tests for QR code generation service and local HTTP server endpoints."""

from __future__ import annotations

import base64
from io import BytesIO
import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PIL import Image

from app import create_server
from qr_service import ValidationError, generate_qr, validate_options


class QRServiceTests(unittest.TestCase):
    def test_generate_png_with_custom_colors_and_dimensions(self) -> None:
        options = validate_options(
            {
                "text": "https://example.com",
                "box_size": 12,
                "border": 2,
                "fill_color": "#1d4ed8",
                "back_color": "#fef3c7",
                "error_correction": "H",
                "format": "png",
            }
        )
        result = generate_qr(options)

        self.assertEqual(result.content_type, "image/png")
        self.assertEqual(result.filename, "qrcode.png")
        self.assertTrue(result.data.startswith(b"\x89PNG\r\n\x1a\n"))

        with Image.open(BytesIO(result.data)) as img:
            self.assertEqual(img.size, (result.pixel_size, result.pixel_size))
            rgb = img.convert("RGB")
            # Corner pixel sits inside the quiet zone border and should match back_color.
            self.assertEqual(rgb.getpixel((0, 0)), (254, 243, 199))
            # Top-left finder module starts at (border * box_size) and should match fill_color.
            finder_offset = 2 * 12
            self.assertEqual(rgb.getpixel((finder_offset, finder_offset)), (29, 78, 216))

    def test_generate_svg_contains_custom_colors_and_viewbox(self) -> None:
        options = validate_options(
            {
                "text": "hello world",
                "box_size": 8,
                "border": 3,
                "fill_color": "#0f0",
                "back_color": "#ffffff",
                "error_correction": "Q",
                "format": "svg",
            }
        )
        result = generate_qr(options)
        svg_text = result.data.decode("utf-8")

        self.assertEqual(result.filename, "qrcode.svg")
        self.assertIn("<svg ", svg_text)
        self.assertIn(f'viewBox="0 0 {result.pixel_size} {result.pixel_size}"', svg_text)
        self.assertIn('fill="#00ff00"', svg_text)
        self.assertIn('fill="#ffffff"', svg_text)

    def test_validation_rejects_invalid_inputs(self) -> None:
        with self.assertRaises(ValidationError):
            validate_options({"text": "   "})
        with self.assertRaises(ValidationError):
            validate_options({"text": "https://example.com", "fill_color": "blue"})
        with self.assertRaises(ValidationError):
            validate_options({"text": "https://example.com", "box_size": 99})
        with self.assertRaises(ValidationError):
            validate_options({"text": "https://example.com", "border": -1})
        with self.assertRaises(ValidationError):
            validate_options({"text": "https://example.com", "format": "jpg"})


class QRServerIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = create_server("127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_index_and_health_routes(self) -> None:
        with urlopen(f"http://127.0.0.1:{self.port}/") as resp:
            html = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200)
            self.assertIn("QR Code Generator", html)

        with urlopen(f"http://127.0.0.1:{self.port}/api/health") as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(payload, {"status": "ok"})

    def test_generate_and_download_endpoints(self) -> None:
        body = json.dumps(
            {
                "text": "https://example.com/test",
                "box_size": 10,
                "border": 4,
                "fill_color": "#111827",
                "back_color": "#ffffff",
                "error_correction": "M",
                "format": "png",
            }
        ).encode("utf-8")
        req = Request(
            f"http://127.0.0.1:{self.port}/api/generate",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(resp.status, 200)
            self.assertTrue(data["data_url"].startswith("data:image/png;base64,"))
            raw_png = base64.b64decode(data["data_url"].split(",", 1)[1])
            self.assertTrue(raw_png.startswith(b"\x89PNG"))

        with urlopen(
            f"http://127.0.0.1:{self.port}/api/download?text=https://example.com&format=svg&fill_color=%23be123c"
        ) as resp:
            svg_bytes = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertIn("attachment; filename=\"qrcode.svg\"", resp.headers.get("Content-Disposition", ""))
            self.assertIn('fill="#be123c"', svg_bytes.decode("utf-8"))

    def test_generate_endpoint_returns_400_for_empty_text(self) -> None:
        req = Request(
            f"http://127.0.0.1:{self.port}/api/generate",
            data=json.dumps({"text": ""}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(HTTPError) as ctx:
            urlopen(req)
        self.assertEqual(ctx.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
