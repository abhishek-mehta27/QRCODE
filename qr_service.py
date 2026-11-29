"""Core QR code generation and validation service built on the `qrcode` library."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import re
from typing import Literal

import qrcode
from qrcode import constants

OutputFormat = Literal["png", "svg"]
ErrorLevel = Literal["L", "M", "Q", "H"]

ERROR_CORRECTION_MAP: dict[ErrorLevel, int] = {
    "L": constants.ERROR_CORRECT_L,
    "M": constants.ERROR_CORRECT_M,
    "Q": constants.ERROR_CORRECT_Q,
    "H": constants.ERROR_CORRECT_H,
}

HEX_COLOR_RE = re.compile(r"^#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")
MIN_BOX_SIZE = 4
MAX_BOX_SIZE = 32
MIN_BORDER = 0
MAX_BORDER = 12
MAX_TEXT_LENGTH = 2953


class ValidationError(ValueError):
    """Raised when QR generation parameters fail validation."""


@dataclass(frozen=True)
class QROptions:
    """Validated parameters for generating a QR code."""

    text: str
    box_size: int = 10
    border: int = 4
    fill_color: str = "#111827"
    back_color: str = "#ffffff"
    error_correction: ErrorLevel = "M"
    output_format: OutputFormat = "png"


@dataclass(frozen=True)
class QRResult:
    """Generated QR image payload alongside structural metadata."""

    data: bytes
    content_type: str
    filename: str
    version: int
    modules: int
    pixel_size: int


def normalize_hex_color(value: str, field_name: str) -> str:
    """Validate and expand a 3- or 6-digit hex color string to `#rrggbb`."""
    cleaned = value.strip() if isinstance(value, str) else ""
    match = HEX_COLOR_RE.match(cleaned)
    if not match:
        raise ValidationError(f"{field_name} must be a valid hex color (e.g. #111827).")
    digits = match.group(1)
    if len(digits) == 3:
        digits = "".join(ch * 2 for ch in digits)
    return f"#{digits.lower()}"


def _parse_int(value: object, field_name: str, minimum: int, maximum: int) -> int:
    """Parse an integer within inclusive bounds."""
    try:
        parsed = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field_name} must be an integer.") from exc
    if parsed < minimum or parsed > maximum:
        raise ValidationError(f"{field_name} must be between {minimum} and {maximum}.")
    return parsed


def validate_options(payload: dict[str, object]) -> QROptions:
    """Validate raw request parameters into normalized `QROptions`."""
    raw_text = payload.get("text", "")
    text = raw_text.strip() if isinstance(raw_text, str) else ""
    if not text:
        raise ValidationError("Please enter a URL or text to encode.")
    if len(text) > MAX_TEXT_LENGTH:
        raise ValidationError(f"Content must be {MAX_TEXT_LENGTH} characters or fewer.")

    box_size = _parse_int(payload.get("box_size", 10), "box_size", MIN_BOX_SIZE, MAX_BOX_SIZE)
    border = _parse_int(payload.get("border", 4), "border", MIN_BORDER, MAX_BORDER)
    fill_color = normalize_hex_color(str(payload.get("fill_color", "#111827")), "fill_color")
    back_color = normalize_hex_color(str(payload.get("back_color", "#ffffff")), "back_color")

    ec_raw = str(payload.get("error_correction", "M")).strip().upper()
    if ec_raw not in ERROR_CORRECTION_MAP:
        raise ValidationError("error_correction must be one of L, M, Q, or H.")

    fmt_raw = str(payload.get("format", "png")).strip().lower()
    if fmt_raw not in ("png", "svg"):
        raise ValidationError("format must be either 'png' or 'svg'.")

    return QROptions(
        text=text,
        box_size=box_size,
        border=border,
        fill_color=fill_color,
        back_color=back_color,
        error_correction=ec_raw,  # type: ignore[arg-type]
        output_format=fmt_raw,  # type: ignore[arg-type]
    )


def _render_svg(matrix: list[list[bool]], box_size: int, fill_color: str, back_color: str) -> bytes:
    """Render a QR boolean matrix (including border) as a crisp single-path SVG."""
    total_modules = len(matrix)
    pixel_size = total_modules * box_size

    path_commands: list[str] = []
    for row_idx, row in enumerate(matrix):
        col_idx = 0
        while col_idx < len(row):
            if not row[col_idx]:
                col_idx += 1
                continue
            run_start = col_idx
            while col_idx < len(row) and row[col_idx]:
                col_idx += 1
            x = run_start * box_size
            y = row_idx * box_size
            w = (col_idx - run_start) * box_size
            path_commands.append(f"M{x} {y}h{w}v{box_size}h-{w}z")

    path_data = "".join(path_commands)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {pixel_size} {pixel_size}" '
        f'width="{pixel_size}" height="{pixel_size}" '
        f'shape-rendering="crispEdges" role="img" aria-label="Generated QR Code">'
        f'<rect width="100%" height="100%" fill="{back_color}"/>'
        f'<path d="{path_data}" fill="{fill_color}"/>'
        f"</svg>"
    )
    return svg.encode("utf-8")


def generate_qr(options: QROptions) -> QRResult:
    """Build and render a QR code in PNG or SVG format from validated options."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECTION_MAP[options.error_correction],
        box_size=options.box_size,
        border=options.border,
    )
    qr.add_data(options.text)
    qr.make(fit=True)

    matrix = qr.get_matrix()
    total_modules = len(matrix)
    core_modules = total_modules - (2 * options.border)
    pixel_size = total_modules * options.box_size

    if options.output_format == "svg":
        data = _render_svg(matrix, options.box_size, options.fill_color, options.back_color)
        content_type = "image/svg+xml; charset=utf-8"
        filename = "qrcode.svg"
    else:
        img = qr.make_image(fill_color=options.fill_color, back_color=options.back_color)
        buffer = BytesIO()
        img.save(buffer, format="PNG")
        data = buffer.getvalue()
        content_type = "image/png"
        filename = "qrcode.png"

    return QRResult(
        data=data,
        content_type=content_type,
        filename=filename,
        version=int(qr.version),
        modules=core_modules,
        pixel_size=pixel_size,
    )
