(() => {
  const DEFAULTS = {
    text: "https://example.com",
    fill_color: "#111827",
    back_color: "#ffffff",
    box_size: 10,
    border: 4,
    error_correction: "M",
  };

  const EC_DESCRIPTIONS = {
    L: "Low (7% recovery)",
    M: "Medium (15% recovery)",
    Q: "Quartile (25% recovery)",
    H: "High (30% recovery)",
  };

  const HEX_RE = /^#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$/;

  const form = document.getElementById("qr-form");
  const textInput = document.getElementById("qr-text");
  const charCount = document.getElementById("char-count");
  const inputError = document.getElementById("input-error");

  const fillPicker = document.getElementById("fill-color-picker");
  const fillHex = document.getElementById("fill-color-hex");
  const backPicker = document.getElementById("back-color-picker");
  const backHex = document.getElementById("back-color-hex");
  const contrastWarning = document.getElementById("contrast-warning");

  const boxSizeInput = document.getElementById("box-size");
  const boxSizeValue = document.getElementById("box-size-value");
  const borderInput = document.getElementById("border-size");
  const borderValue = document.getElementById("border-size-value");
  const ecHint = document.getElementById("ec-hint");
  const ecButtons = Array.from(document.querySelectorAll(".seg-btn"));

  const previewImg = document.getElementById("qr-preview-img");
  const qrFrame = document.getElementById("qr-frame");
  const emptyState = document.getElementById("empty-state");
  const metaVersion = document.getElementById("meta-version");
  const metaGrid = document.getElementById("meta-grid");
  const metaPixels = document.getElementById("meta-pixels");

  const downloadPngBtn = document.getElementById("download-png-btn");
  const downloadSvgBtn = document.getElementById("download-svg-btn");
  const copySvgBtn = document.getElementById("copy-svg-btn");
  const statusNote = document.getElementById("status-note");

  let selectedEc = DEFAULTS.error_correction;
  let lastSvgText = "";
  let debounceTimer = null;
  let activeController = null;

  function normalizeHex(raw) {
    const trimmed = (raw || "").trim();
    const match = HEX_RE.exec(trimmed);
    if (!match) return null;
    let digits = match[1];
    if (digits.length === 3) {
      digits = digits.split("").map((ch) => ch + ch).join("");
    }
    return `#${digits.toLowerCase()}`;
  }

  function relativeLuminance(hex) {
    const n = normalizeHex(hex);
    if (!n) return 0;
    const channels = [1, 3, 5].map((idx) => {
      const srgb = parseInt(n.slice(idx, idx + 2), 16) / 255;
      return srgb <= 0.03928 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
  }

  function updateContrastWarning() {
    const fg = normalizeHex(fillHex.value);
    const bg = normalizeHex(backHex.value);
    if (!fg || !bg) {
      contrastWarning.hidden = true;
      return;
    }
    const l1 = relativeLuminance(fg);
    const l2 = relativeLuminance(bg);
    const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    contrastWarning.hidden = ratio >= 3.0;
  }

  function currentPayload(format = "svg") {
    return {
      text: textInput.value.trim(),
      fill_color: normalizeHex(fillHex.value) || DEFAULTS.fill_color,
      back_color: normalizeHex(backHex.value) || DEFAULTS.back_color,
      box_size: Number(boxSizeInput.value),
      border: Number(borderInput.value),
      error_correction: selectedEc,
      format,
    };
  }

  function setExportsEnabled(enabled) {
    downloadPngBtn.disabled = !enabled;
    downloadSvgBtn.disabled = !enabled;
    copySvgBtn.disabled = !enabled;
  }

  function updateReadouts() {
    charCount.textContent = `${textInput.value.length} / 2953`;
    boxSizeValue.textContent = `${boxSizeInput.value} px`;
    const borderNum = Number(borderInput.value);
    borderValue.textContent = `${borderNum} ${borderNum === 1 ? "module" : "modules"}`;
    ecHint.textContent = EC_DESCRIPTIONS[selectedEc];
    updateContrastWarning();
  }

  async function renderPreview() {
    const payload = currentPayload("svg");
    if (!payload.text) {
      inputError.textContent = "Please enter a URL or text to encode.";
      qrFrame.hidden = true;
      emptyState.hidden = false;
      metaVersion.textContent = "Version —";
      metaGrid.textContent = "Grid —";
      metaPixels.textContent = "Size —";
      lastSvgText = "";
      setExportsEnabled(false);
      return;
    }

    const fg = normalizeHex(fillHex.value);
    const bg = normalizeHex(backHex.value);
    if (!fg || !bg) {
      inputError.textContent = "Colors must be valid hex values (e.g. #111827).";
      setExportsEnabled(false);
      return;
    }

    inputError.textContent = "";

    if (activeController) {
      activeController.abort();
    }
    activeController = new AbortController();

    try {
      const response = await fetch("/api/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: activeController.signal,
      });

      const data = await response.json();
      if (!response.ok) {
        inputError.textContent = data.error || "Could not generate QR code.";
        setExportsEnabled(false);
        return;
      }

      previewImg.src = data.data_url;
      lastSvgText = data.svg_text || "";
      qrFrame.hidden = false;
      emptyState.hidden = true;

      metaVersion.textContent = `Version ${data.meta.version}`;
      metaGrid.textContent = `${data.meta.modules}×${data.meta.modules}`;
      metaPixels.textContent = `${data.meta.pixel_size}×${data.meta.pixel_size} px`;
      setExportsEnabled(true);
    } catch (err) {
      if (err.name !== "AbortError") {
        inputError.textContent = "Unable to reach the local QR server.";
        setExportsEnabled(false);
      }
    }
  }

  function schedulePreview(delayMs = 140) {
    updateReadouts();
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(renderPreview, delayMs);
  }

  function syncColorPair(picker, hexInput, fallback) {
    picker.addEventListener("input", () => {
      hexInput.value = picker.value;
      schedulePreview(60);
    });

    hexInput.addEventListener("input", () => {
      const normalized = normalizeHex(hexInput.value);
      if (normalized) {
        picker.value = normalized;
      }
      schedulePreview(120);
    });

    hexInput.addEventListener("blur", () => {
      const normalized = normalizeHex(hexInput.value);
      hexInput.value = normalized || fallback;
      picker.value = hexInput.value;
      schedulePreview(0);
    });
  }

  function triggerDownload(format) {
    const payload = currentPayload(format);
    if (!payload.text) return;
    const params = new URLSearchParams({
      text: payload.text,
      fill_color: payload.fill_color,
      back_color: payload.back_color,
      box_size: String(payload.box_size),
      border: String(payload.border),
      error_correction: payload.error_correction,
      format,
    });
    const link = document.createElement("a");
    link.href = `/api/download?${params.toString()}`;
    link.download = `qrcode.${format}`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    statusNote.textContent = `Downloaded qrcode.${format}`;
  }

  syncColorPair(fillPicker, fillHex, DEFAULTS.fill_color);
  syncColorPair(backPicker, backHex, DEFAULTS.back_color);

  textInput.addEventListener("input", () => schedulePreview(150));
  boxSizeInput.addEventListener("input", () => schedulePreview(60));
  borderInput.addEventListener("input", () => schedulePreview(60));

  ecButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      selectedEc = btn.dataset.ec;
      ecButtons.forEach((other) => {
        const isSelected = other === btn;
        other.classList.toggle("active", isSelected);
        other.setAttribute("aria-pressed", String(isSelected));
      });
      schedulePreview(0);
    });
  });

  document.querySelectorAll(".swatch").forEach((swatch) => {
    swatch.addEventListener("click", () => {
      const fg = swatch.dataset.fill;
      const bg = swatch.dataset.back;
      fillPicker.value = fg;
      fillHex.value = fg;
      backPicker.value = bg;
      backHex.value = bg;
      schedulePreview(0);
    });
  });

  document.getElementById("swap-colors-btn").addEventListener("click", () => {
    const prevFill = normalizeHex(fillHex.value) || DEFAULTS.fill_color;
    const prevBack = normalizeHex(backHex.value) || DEFAULTS.back_color;
    fillPicker.value = prevBack;
    fillHex.value = prevBack;
    backPicker.value = prevFill;
    backHex.value = prevFill;
    schedulePreview(0);
  });

  document.getElementById("sample-btn").addEventListener("click", () => {
    textInput.value = "https://github.com";
    schedulePreview(0);
  });

  document.getElementById("clear-btn").addEventListener("click", () => {
    textInput.value = "";
    statusNote.textContent = "";
    schedulePreview(0);
    textInput.focus();
  });

  document.getElementById("reset-btn").addEventListener("click", () => {
    textInput.value = DEFAULTS.text;
    fillPicker.value = DEFAULTS.fill_color;
    fillHex.value = DEFAULTS.fill_color;
    backPicker.value = DEFAULTS.back_color;
    backHex.value = DEFAULTS.back_color;
    boxSizeInput.value = String(DEFAULTS.box_size);
    borderInput.value = String(DEFAULTS.border);
    selectedEc = DEFAULTS.error_correction;
    ecButtons.forEach((btn) => {
      const active = btn.dataset.ec === selectedEc;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
    statusNote.textContent = "Reset to default settings.";
    schedulePreview(0);
  });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    statusNote.textContent = "";
    schedulePreview(0);
  });

  downloadPngBtn.addEventListener("click", () => triggerDownload("png"));
  downloadSvgBtn.addEventListener("click", () => triggerDownload("svg"));

  copySvgBtn.addEventListener("click", async () => {
    if (!lastSvgText) return;
    try {
      await navigator.clipboard.writeText(lastSvgText);
      statusNote.textContent = "SVG markup copied to clipboard.";
    } catch {
      statusNote.textContent = "Clipboard access unavailable — use Download SVG instead.";
    }
  });

  updateReadouts();
  renderPreview();
})();
