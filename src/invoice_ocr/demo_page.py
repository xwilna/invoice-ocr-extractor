"""Minimal self-contained HTML demo page served at ``/``.

No external CDN or font assets are referenced so the demo works offline and
inside a locked-down container.
"""

from __future__ import annotations

DEMO_PAGE_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Invoice OCR Extractor — Demo</title>
<style>
  :root {
    --bg: #f4f6fb;
    --card: #ffffff;
    --ink: #0f172a;
    --muted: #64748b;
    --line: #e2e8f0;
    --accent: #4f46e5;
    --accent-ink: #ffffff;
    --ok-bg: #dcfce7;
    --ok-ink: #166534;
    --warn-bg: #fef3c7;
    --warn-ink: #92400e;
    --err-bg: #fee2e2;
    --err-ink: #991b1b;
    --code-bg: #0f172a;
    --code-ink: #e2e8f0;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    background: var(--bg);
    color: var(--ink);
    line-height: 1.5;
  }
  .wrap { max-width: 1040px; margin: 0 auto; padding: 32px 20px 56px; }
  header { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; margin-bottom: 24px; }
  h1 { font-size: 1.6rem; margin: 0; letter-spacing: -0.02em; }
  .sub { color: var(--muted); margin: 6px 0 0; font-size: 0.95rem; }
  .pill { display: inline-block; padding: 6px 12px; border-radius: 999px; font-size: 0.82rem; font-weight: 600; }
  .pill-muted { background: var(--line); color: var(--muted); }
  .pill-ok { background: var(--ok-bg); color: var(--ok-ink); }
  .pill-warn { background: var(--warn-bg); color: var(--warn-ink); }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 18px; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 20px; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04); }
  h2 { font-size: 1.05rem; margin: 0 0 12px; }
  .hint { color: var(--muted); font-size: 0.85rem; margin: 10px 0 0; }
  input[type="file"] { width: 100%; font-size: 0.9rem; padding: 10px; border: 1px dashed #cbd5e1; border-radius: 10px; background: #f8fafc; }
  textarea {
    width: 100%; min-height: 150px; resize: vertical; padding: 12px; border-radius: 10px;
    border: 1px solid #cbd5e1; font: 0.88rem/1.5 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    color: var(--ink); background: #f8fafc;
  }
  textarea:focus, input[type="file"]:focus { outline: 2px solid var(--accent); outline-offset: 1px; }
  button {
    appearance: none; border: 0; border-radius: 10px; padding: 10px 16px; font-size: 0.9rem;
    font-weight: 600; cursor: pointer; background: var(--accent); color: var(--accent-ink);
    transition: filter 0.15s ease;
  }
  button:hover { filter: brightness(1.08); }
  button:disabled { opacity: 0.55; cursor: not-allowed; }
  button.secondary { background: var(--line); color: var(--ink); }
  .actions { margin-top: 14px; display: flex; gap: 10px; align-items: center; }
  #preview { display: none; margin-top: 14px; max-width: 100%; max-height: 220px; border-radius: 10px; border: 1px solid var(--line); }
  .result { margin-top: 22px; }
  .result-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
  .result-head h2 { margin: 0; }
  .status { min-height: 1.4em; font-size: 0.88rem; margin-bottom: 8px; color: var(--muted); }
  .status.error { color: var(--err-ink); font-weight: 600; }
  pre {
    margin: 0; padding: 16px; border-radius: 12px; background: var(--code-bg); color: var(--code-ink);
    font: 0.84rem/1.55 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    overflow-x: auto; min-height: 120px; white-space: pre-wrap; word-break: break-word;
  }
  footer { margin-top: 28px; color: var(--muted); font-size: 0.82rem; }
  code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>Invoice OCR Extractor</h1>
      <p class="sub">Upload a receipt or invoice image, or paste raw text, to get structured JSON.</p>
    </div>
    <div id="health" class="pill pill-muted" role="status">Checking OCR engine…</div>
  </header>

  <div class="grid">
    <section class="card" aria-labelledby="upload-title">
      <h2 id="upload-title">1. Upload an image</h2>
      <input id="file" type="file" accept="image/png,image/jpeg,image/webp,image/bmp,image/tiff" aria-label="Invoice image file">
      <img id="preview" alt="Selected invoice preview">
      <div class="actions">
        <button id="btn-image" type="button">Extract from image</button>
      </div>
      <p class="hint">PNG, JPEG, WebP, BMP or TIFF up to 10 MB. Images are preprocessed (grayscale, autocontrast, deskew option, resize) and sent to the configured OCR backend.</p>
    </section>

    <section class="card" aria-labelledby="text-title">
      <h2 id="text-title">2. Or paste invoice text</h2>
      <textarea id="text-input" aria-label="Invoice text" placeholder="Vendor: Acme Office Supply LLC&#10;Invoice No: INV-2026-0042&#10;Date: 2026-03-14&#10;Subtotal $240.00&#10;Tax $19.20&#10;Total $259.20"></textarea>
      <div class="actions">
        <button id="btn-text" type="button">Parse text</button>
        <button id="btn-sample" class="secondary" type="button">Load Persian sample</button>
      </div>
      <p class="hint">Text parsing works without Tesseract and accepts Persian/Arabic digits (۰-۹, ٠-٩), Persian separators and USD/EUR/GBP/IRR/Toman amounts.</p>
    </section>
  </div>

  <section class="result" aria-labelledby="result-title">
    <div class="result-head">
      <h2 id="result-title">Structured JSON</h2>
      <button id="btn-copy" class="secondary" type="button" disabled>Copy JSON</button>
    </div>
    <div id="status" class="status" role="status" aria-live="polite"></div>
    <pre id="output">{}</pre>
  </section>

  <footer>
    Demo UI for the FastAPI service. Field-level metrics published with this repository are measured on programmatically rendered synthetic fixtures — not real scanned receipts.
  </footer>
</div>

<script>
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var healthEl = $("health");
  var fileInput = $("file");
  var preview = $("preview");
  var textInput = $("text-input");
  var output = $("output");
  var statusEl = $("status");
  var btnImage = $("btn-image");
  var btnText = $("btn-text");
  var btnCopy = $("btn-copy");
  var btnSample = $("btn-sample");
  var previewUrl = null;

  var SAMPLE_FA = [
    "فروشنده: دفتر خدمات فنی آریا",
    "شماره فاکتور: ۰۰۴۲",
    "تاریخ: ۱۴۰۴/۰۹/۲۴",
    "جمع جزء ۴۵۰٬۰۰۰ تومان",
    "مالیات ۴۵٬۰۰۰ تومان",
    "قابل پرداخت ۴۹۵٬۰۰۰ تومان"
  ].join("\n");

  function setStatus(message, isError) {
    statusEl.textContent = message || "";
    statusEl.className = "status" + (isError ? " error" : "");
  }

  function showJson(payload) {
    output.textContent = JSON.stringify(payload, null, 2);
    btnCopy.disabled = false;
  }

  function errorMessage(data, res) {
    if (!data || data.detail == null) {
      return res.status + " " + (res.statusText || "Request failed");
    }
    if (Array.isArray(data.detail)) {
      return data.detail.map(function (item) { return item.msg || JSON.stringify(item); }).join("; ");
    }
    return typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
  }

  function setBusy(button, busy) {
    button.disabled = busy;
    if (busy) {
      button.dataset.label = button.textContent;
      button.textContent = "Working…";
    } else if (button.dataset.label) {
      button.textContent = button.dataset.label;
    }
  }

  fetch("/health")
    .then(function (res) { return res.json(); })
    .then(function (payload) {
      if (payload.tesseract_available) {
        healthEl.textContent = "OCR engine ready (" + payload.ocr_backend + ")";
        healthEl.className = "pill pill-ok";
      } else {
        healthEl.textContent = "Tesseract not installed — image upload returns 503; text parsing works";
        healthEl.className = "pill pill-warn";
      }
    })
    .catch(function () {
      healthEl.textContent = "Health check failed";
      healthEl.className = "pill pill-warn";
    });

  fileInput.addEventListener("change", function () {
    if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; }
    var file = fileInput.files && fileInput.files[0];
    if (!file) { preview.style.display = "none"; return; }
    previewUrl = URL.createObjectURL(file);
    preview.src = previewUrl;
    preview.style.display = "block";
  });

  btnImage.addEventListener("click", function () {
    var file = fileInput.files && fileInput.files[0];
    if (!file) { setStatus("Choose an image file first.", true); return; }
    var form = new FormData();
    form.append("file", file);
    setBusy(btnImage, true);
    setStatus("Preprocessing image and running OCR…", false);
    fetch("/extract-image", { method: "POST", body: form })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          if (!res.ok) { throw new Error(errorMessage(data, res)); }
          setStatus("Parsed with the " + data.backend + " backend.", false);
          showJson(data);
        });
      })
      .catch(function (err) { setStatus(err.message || "Request failed", true); })
      .finally(function () { setBusy(btnImage, false); });
  });

  btnText.addEventListener("click", function () {
    var text = textInput.value.trim();
    if (!text) { setStatus("Paste some invoice text first.", true); return; }
    setBusy(btnText, true);
    setStatus("Parsing text…", false);
    fetch("/extract-text", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: text })
    })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          if (!res.ok) { throw new Error(errorMessage(data, res)); }
          setStatus("Parsed pasted text.", false);
          showJson(data);
        });
      })
      .catch(function (err) { setStatus(err.message || "Request failed", true); })
      .finally(function () { setBusy(btnText, false); });
  });

  btnSample.addEventListener("click", function () {
    textInput.value = SAMPLE_FA;
    textInput.focus();
  });

  btnCopy.addEventListener("click", function () {
    var text = output.textContent;
    function done() {
      var old = btnCopy.textContent;
      btnCopy.textContent = "Copied!";
      setTimeout(function () { btnCopy.textContent = old; }, 1200);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done, function () {});
    }
  });
})();
</script>
</body>
</html>
"""
