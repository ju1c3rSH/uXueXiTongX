# uXueXiTongX

More stable video playback, more accurate answering, effortless to use.

A fully automated study assistant for Chaoxing Xuexitong (超星学习通). Features auto video playback, PDF auto-scrolling, and AI-powered quiz answering — built on Selenium and WebSocket browser automation.

[中文说明](README.md)

![Script Panel](image/README/08282ba3-ffbe-4d88-9e09-f88763a3fbfe.png)

This project builds upon:

- **[@chaolucky18](https://github.com/chaolucky18)**'s [xuexitongScript](https://github.com/chaolucky18/xuexitongScript) — the original JS automation script
- **[@unraous](https://github.com/unraous)**'s [uXuexitongJS](https://github.com/unraous/uXuexitongJS) — added Python backend with AI answering

Thanks to both previous authors. This project is a full rewrite fixing numerous issues, maintained independently.

---

## Features

### JS Automation

- Three-level nested iframe traversal; auto-detects video / PDF / quiz content
- Lock & cooldown mechanisms coordinate concurrent tasks
- Script auto-reconnects after page refresh
- Dual-speed liveness monitor re-injects the script automatically

### AI Answering

- Font de-obfuscation via ddddocr glyph recognition (replaces hash lookup)
- Works with any OpenAI-compatible API endpoint
- Three switchable protocols: OpenAI Chat Completions / OpenAI Responses / Anthropic Messages (Claude)
- Adjustable reasoning effort (off / minimal / low / medium / high / extra high / maximum); Anthropic additionally supports adaptive thinking and fixed-budget thinking
- Auto-retry on failure with fallback answers
- Dual-channel web search: a search engine (fetched locally and compressed into the context) or the model's built-in server-side search, or both
- Optional vision mode: screenshots sent to multimodal models

### Question Extraction

- Structured JSON extraction from pages
- Automatic image download + OCR (formulas included)
- Patch mode remembers wrong answers to avoid repeats

### Stability

- Multi-threaded race-condition handling
- WebSocket auto-reconnect
- Cookie persistence
- iframe load timeouts & cross-origin exception handling

### GUI

- PyQt5 + qfluentwidgets
- Live log panel, config management, theme switching (light/dark/accent), i18n (EN/中文)

---

## Quick Start

1. Fill in your API Key and Base URL on the **API** page (OpenAI-compatible)
2. Click **Launch Browser** (first launch may be slow)
3. Log in to Xuexitong in the opened browser and enter a course page
4. Click **Inject Script**
5. Click **Start Mouse** — automation begins

Found a bug? Please open an Issue.

### Download Release

Download the Windows build from [Releases](https://github.com/ju1c3rSH/uXueXiTongX/releases), extract and run.

### Run from Source

```bash
git clone https://github.com/ju1c3rSH/uXueXiTongX.git
cd uXueXiTongX

python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
python src/main.py
```

### Pure JS Mode

If you don't need AI answering, paste `src/main_script/script.js` into the browser console.

---

## License & Disclaimer

Licensed under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/).

You must credit the original authors (@chaolucky18, @unraous, @ju1c3rSH) and indicate modifications.

For learning purposes only. Not for commercial use. Use responsibly — misuse of automation scripts may lead to consequences including account action by your institution.

For copyright concerns, please open an Issue.
