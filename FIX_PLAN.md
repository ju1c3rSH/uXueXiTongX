# FIX PLAN — uXueXiTongX Project Scan

**Date**: 2026-08-04  
**Tests**: 15/15 pass (pytest)  
**JS Syntax**: OK

---

## Critical (Functionality Broken)

### 1. `src/app/auto_answer/__init__.py` — `base64` NameError
- `base64.b64decode(font_base64)` at line 42 but `base64` was never imported.
- Entire quizData AI answering flow is dead (the primary flow used by current JS).
- **Fix**: Add `import base64` at top.

### 2. `src/gui_fluent/pages/advanced_page.py` — Reset writes to wrong path
- `_on_reset` copies default config to `Path.cwd() / "config.toml"`, but the app actually reads `data/config.toml`.
- **Root cause**: `CONFIG_PATH = writable_path("data", "config.toml")`.
- Reset silently does nothing; also explains stale root `config.toml`.
- **Fix**: Copy to `data/config.toml` using `CONFIG_PATH`. Reload UI after.

### 3. `src/gui_fluent/pages/settings_page.py` — Browser "Auto" not actually auto
- Selecting "Auto" saves `"Auto"` to config, but `load_settings` / `launch_driver` only treats `""` as auto.
- `driver_map.get("Auto", ...)` falls back to Firefox — silently forces Firefox, defeating purpose.
- **Fix**: Save `""` (empty string) when "Auto" selected.

### 4. `src/app/auto_answer/_core_of_answer.py` — AttributeError on `reasoning_content`
- `completion.choices[0].message.reasoning_content` — not all models return this field.
- Accessing it on a model without thinking → AttributeError → not caught in retry loop → AI answer entirely failed for that batch.
- **Fix**: `getattr(completion.choices[0].message, "reasoning_content", None)`.

### 5. `src/app/_driver_manager.py` — `launch_script` no None guard + false-success UX
- If driver not launched, clicking Inject → `self._driver.window_handles` → AttributeError in worker thread, but GUI shows "Script injected" success.
- Similarly `launch_driver` failure shows "Browser launched" success.
- **Fix**: Method returns True/False + validate `self._driver is not None`. GUI checks result and jid.

### 6. Theme not applied at startup
- `main.py` never calls `setTheme()/setThemeColor()` on saved values.
- User's theme choice resets every launch until they visit Theme page.
- **Fix**: Apply `ui.fluent_mode` and `ui.theme` in `main.py` after QApplication init.

### 7. `src/main_script/modules/core.js` — top-level `const` breaks script re-injection
- Monitor re-injects script via `execute_script()` in same page context.
- Top-level `const` declarations redeclare → SyntaxError → re-injection fails silently.
- AGENTS.md explicitly warns about this; core.js violates it (lines 29-75).
- **Fix**: Change top-level `const` → `var` in core.js, rebuild script.js.

### 8. `src/app/utils/file_path.py` — `ensure_file` creates file for directory path
- `question_images = ["data", "temp", "images"]` is a directory, not a file.
- `ensure_file` calls `path.touch()` → creates a plain *file* named `images`.
- When `ImageProcessor.__init__` does `mkdir(parents=True, exist_ok=True)`, `FileExistsError` is raised because a file with that name already exists.
- **Fix**: `ensure_file` → if path has no suffix (heuristic for directory), call `mkdir(parents=True, exist_ok=True)` instead.

---

## High (UX / Robustness)

### 9. WS server double-start → thread dies silently
- Each `launch_script` call starts a new WS thread. Port 8765 conflict → unhandled OSError.
- **Fix**: Track `_ws_started` flag; skip (log warning) if already started.

### 10. `pretend_active` mouse thread — AttributeError after driver_quit
- `driver_quit()` sets `self._driver = None`, then mouse loop does `self._driver.window_handles` → AttributeError (not caught) → traceback in daemon thread.
- **Fix**: Guard with `if self._driver is None: break` or catch AttributeError.

### 11. `_depry_question.py` uses `print` instead of `logging`
- Replace with `logging.info()`.

### 12. `_create_map.py` — uncaught exception in future
- One glyph render/OCR failure → `future.result()` re-raises → kills entire font mapping.
- **Fix**: Wrap `future.result()` per-future in try/except.

### 13. Missing i18n keys + non-retranslatable widgets
- Keys not in translations.json: "Logcat", "Clear", "Speed", "Connection Lost", "Browser Disconnected", "The browser connection was lost...", "Restart", "Launch Failed", "Injection Failed" etc.
- `script_page` retranslate misses logcat label, clear button.
- **Fix**: Add keys to translations.json, store refs for retranslation, add failure messages.

### 14. `extract_simple_answers` KeyError risk
- `q["题号"]` → `q.get("题号", "")`.

### 15. `settings_page.py` dead proxy field
- Proxy LineEdit created, never populated, never saved. Duplicated with Advanced page.
- **Fix**: Remove dead field from Settings page.

### 16. `quiz.js` `answerFixes` infinite loop / TypeError guards
- Single-choice while loop: if all 4 options tried → infinite loop.
- Judge/single branches: `ansStr[0]` on undefined → TypeError.
- **Fix**: Add iteration cap on while, optional chaining guards.

### 17. `video.js` duplicated console.log line 177-178
- Remove duplicate.

---

## Medium (Polish / QoL)

### 18. `_web_search.py` dependency
- Code imports `ddgs`; requirements.txt has only `duckduckgo-search==7.5.3` (deprecated shim).
- **Fix**: Replace with `ddgs>=9.0`. Add to build.spec hiddenimports.

### 19. `_messenger` no JSON error handling
- corrupted message → `json.loads` → uncaught exception → WS handler dies.
- **Fix**: try/except around json.loads, log warning.

### 20. Font deobfuscation graceful fallback
- If font extraction fails and ttf doesn't exist → `create_font_mapping` → TTFont FileNotFoundError → crash.
- **Fix**: Wrap font mapping + decode in try/except in `answer_questions`; if fails → create empty mapping → continue with raw (undecoded) text.

### 21. `_inject_cookies` per-cookie exception handling
- `driver.add_cookie()` may throw for invalid cookie → partial injection lost.
- **Fix**: Wrap per-cookie in try/except.

### 22. Add "Test Connection" button to API page
- User can verify API config without launching browser.
- **Fix**: Add `test_api_connection()` to Configuration, button + translation.

### 23. `version.py` docstring mismatch
- Docstring says "1.0.0" fallback, code returns "0.0.0". Fix docstring.

### 24. AGENTS.md config path update
- Says "Runtime: config.toml at CWD" — actual is `data/config.toml`.
- Update to match actual path.

### 25. API page placeholder defaults inconsistent with default_config.toml
- Placeholder shows moonshot values, config defaults to deepseek. Set placeholders from config values.

### 26. `_image_processor.py` — `aiofiles.open` used for saving bytes, no `aiofiles` need
- `file_path.write_bytes(img_bytes)` already synchronous. Using `aiofiles` elsewhere is fine but here it's sync OK.

### 27. `script_page` busy guard — double Inject would start second WS thread (fixed by #9)
- Already guarded by busy flag. OK.

---

## Issues Excluded (not actionable / out of scope)

- **QML GUI (`src/gui/`)** — legacy, not used by main.py. Not packaged. Not a bug.
- **`tools/audio_viz.py`** — unrelated dev tool with encoding issue. Not in production path.
- **`config/config.json`** — tracked, legacy config. Not used. Leave.
- **Root stale `config.toml`** — gitignored, created by bug #2. Leave for user migration.
- **`src/data/log/`** — old log file(s) inside src/. Untracked, stale. Leave.
- **`answer_questions_file` sync `time.sleep(2)` in async context** — minor, acceptable.
- **JS `confirm()` dialogs** — intentional UX for Tampermonkey-style usage.
- **`anti-detection` overrides** — intentional countermeasures.

---

## Summary

| Priority | Count | Estimate |
|----------|-------|----------|
| Critical | 8     | ~2h      |
| High     | 9     | ~1.5h    |
| Medium   | 10    | ~1.5h    |
| **Total**| **27**| **~5h**  |
