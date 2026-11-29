# QR Code Generator Web App

Built on top of Python's `qrcode` library, this local web app turns your original QR script into an interactive browser studio with live preview, custom colors, size/margin controls, and PNG + SVG downloads.

## Project Structure

- `app.py` — Local HTTP web server (`http://127.0.0.1:8080`) serving the UI and `/api/generate`, `/api/download`, and `/api/health` endpoints.
- `qr_service.py` — Validation and QR rendering using `qrcode.QRCode` (PNG via Pillow and crisp vector SVG).
- `static/` — Browser UI (`index.html`, `styles.css`, `app.js`).
- `tests/test_app.py` — Unit and HTTP integration tests.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Running the App

```bash
.venv/bin/python app.py
```

Then open `http://127.0.0.1:8080` in your browser. You can also specify a custom port:

```bash
.venv/bin/python app.py --port 3000
```

## Running Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```
