# Xingliu Shuge · Local Novel Library (English Quick Start, V2.5.20270101.29)

> Version scheme: `Major.Minor.YYYYMMDD.Patch` — current build `V2.5.20270101.29` (see `CHANGELOG.md`).

Xingliu Shuge is a local-first, fully offline personal ebook library for Chinese web novels / EPUBs / PDFs / comics.
It runs offline on Windows (bundled Python) or Linux/macOS/Docker, with no telemetry and no external network requests.

## Code signing policy
**Current status (2026-12-30): all release builds and `星流书阁.exe` are unsigned.** The first free open-source code-signing application submitted to the SignPath Foundation on 2026-12-30 was not approved (newly open-sourced, insufficient public visibility / reputation signals; this is not a judgment on code quality or security). No signed build is provided for now; after accumulating public usage and external feedback the application may be resubmitted, or a paid code-signing certificate subscription may be used. The SignPath policy, artifact configuration and CI workflow are retained in the repository as backup. See [`SIGNING_POLICY.md`](SIGNING_POLICY.md) for team roles, build/signing process and verification. If approved in the future, only `星流书阁/星流书阁.exe` built by tagged GitHub Actions would be Authenticode-signed.

## Privacy policy
Xingliu Shuge is local-first and fully offline; it does not collect or transfer any user data to external systems. See [`隐私说明.md`](隐私说明.md) for the full privacy statement (Chinese).

This program will not transfer any information to other networked systems unless specifically requested by the user or the person installing or operating it.

Xingliu Shuge is a library manager only and does not provide any book source. Please keep books you lawfully own or have the right to use; any sharing or distribution to others via LAN links or OPDS is the user's own responsibility.

## Quick start (Windows)
1. Unzip the whole folder (keep `星流书阁.exe` next to `runtime`, `web`, `server.py`, etc.).
2. Double-click `星流书阁.exe` (desktop shell: starts the local server, opens the browser, stays in the system tray; right-click the tray icon to import files, register file associations or exit). If Windows shows "Windows protected your PC", click "More info → Run anyway" — Xingliu Shuge is a personal local app and **current builds are unsigned (not signed)**; the first SignPath Foundation application was not approved on 2026-12-30 (public visibility / reputation, not code quality), and no signed package is offered for now. It is not a virus. Alternatively double-click `启动星流书阁.bat` (Start Xingliu Shuge); see also `首次使用说明.txt`. `停止星流书阁.bat` remains available.
3. In the opened browser page, choose your book folder (or paste its path) → click "开始整理我的书架" (Start organizing my shelf).
4. Books are indexed automatically; open `http://127.0.0.1:8765/`.
5. Optional: run `安装文件关联.bat` (or tray menu → register file associations) to open `.epub/.txt/.pdf/.mobi/.azw3/...` with Xingliu Shuge on double-click (HKCU only, no admin). `卸载文件关联.bat` removes it.

## V2.5.20270101.29 highlights (current, tutorial + Phase 1B–4 rollout)

- **Optional beginner tutorial** (5 steps, closed by default, can auto-show once on start), Phase 1B visual polish (collapsible filters, frameless shelf cards, horizontal continue card, empty-state actions, reader typography tokens, focus-visible outlines), Phase 2 help anchors for 7 panels, footnote/PDF return-stack and reader back-position button, fullscreen pressure pass, and a Document Picture-in-Picture read-only companion window POC.
- **Phase 3 library tools**: reconciliation report with automatic reconnect log / ambiguous candidates / manual relink preserving book ID & user data / removable record with undo; read-only storage ledger and undoable "empty recycle bin" (moves files to `data/trash_hold`, one-click restore); private review & 0–5 rating (detail dialog, sort by rating, included in backup and portable packs). Schema v7.
- **Phase 4 library tools**: TXT layout clinic (glued headings, repeated headers, blank piles, optional hard-wrap/ads; preview; save as new book in `_已转换`, original SHA256 unchanged, undoable); author initial-character bucket option in Author Cabin; author alias merge (display/facets/search only, DB and folders untouched, reversible); selected-book portable pack (manifest v1, trial pack option, secure ZIP validation, merge by fingerprint/content, undoable import).
- **Engineering**: `shuge_iteration.py`, `scripts/regression_v57_iteration.py`, sample library generator, 2000-book benchmark, screenshot/contrast/5-second validation docs, WebView2 spike and independent decision notes; CI adds v26–v31, v57, and a Windows Playwright browser regression job.

## V2.5.20270101.28 highlights (previous, "Moonlit Bookplate" privacy & reading update)

- **Privacy suite (瞬隐护读)**: one-key frosted veil (`Ctrl+Alt+B`, Esc or same hotkey to clear), auto-veil on window blur (off by default, enable in 护读 settings), desktop-shell boss key `Ctrl+Alt+H` (global hotkey: hides/restores the Edge/Chrome `--app` window; notifies the page via `/api/client/boss_state` so TTS pauses/resumes; no more opening a window when none exists; detects hotkey-registration failures), 4 safe-cover modes (glass / neutral / custom / off, covering shelf, continue card, detail, search and edit dialog).
- **Reading enhancements**: radial quick wheel (hold `` ` `` for 0.2s, centered 8 sectors, customizable), reading position back-stack (`Alt+←`, up to 30 stops), immersive fullscreen button in the reader top bar (plus F11), true incognito reading (no local progress writes, no progress POST, no auto status change), clean-read display filter.
- **Offline manual**: `scripts/docs2help.py` generates `web/help-data.js` (40 sections) from the Chinese manual, walkthrough script and `docs/护读增强说明.md`; searchable offline in the help dialog.
- **Open-source & governance**: license switched to **AGPL-3.0-only** (`LICENSE`, `LICENSING.md`) with `CLA.md`, `TRADEMARK.md`, `CODE_OF_CONDUCT.md`, `GOVERNANCE.md`, `ROADMAP.md`, issue/PR templates, `docs/COMPARISON.md`, `docs/验收-16条.md`. No commercial dual licensing is currently offered (SignPath Foundation's OSS terms require an OSI license without commercial dual-licensing); CLA keeps relicensing rights for future decisions.
- **Fixes**: no-incognito-leak progress guards; boss-key window discovery by title when an Edge process is already running; wheel no longer swallows veil/boss hotkeys; safe-cover `.ecover`; modifier requirement when recording non-wheel hotkeys; `backdrop-filter` fallback for the veil.
- **Verification**: new `scripts/regression_v56_enhance.py`; CI now compiles all Python modules, runs `audit_no_outbound.py`, checks generated help data freshness, and Linux CI adds v55/v56 regression. Windows builds are still **unsigned** (see `SIGNING_POLICY.md`).
- **Known boundaries**: OS-level screenshot protection (SetWindowDisplayAffinity) is not possible for external browser windows — a WebView2 shell is a separate evaluation item; the desktop-shell global boss key is fixed to `Ctrl+Alt+H` (rebinding in the in-page panel only affects the in-page fallback).

## V2.5.20270101.27 highlights (previous, deep-debug pass)
- **Dictionary popup fixes**: clicking the reading page now actually closes the dictionary popup (it previously only closed via Esc/close button/leaving the reader, contrary to the docs); tapping the page no longer also toggles the reader chrome.
- **Lookup race guard**: `openDictLookup` now uses a sequence token so late responses from an earlier word never overwrite the latest query; closing the popup invalidates in-flight requests.
- **Multi-word selection fallback**: selecting a whole phrase that has no entry retries with the first word and notes "selection has several words, looked up 'xxx'".
- **Local dictionary index memory**: dropped the full `exact` dict and duplicated `(lower, idx)` tuple list; exact and prefix lookups now use `bisect` over one normalized word list + index order. 120k-entry benchmark: retained memory 49.6 MB → 31.0 MB (~-37%), load 1.01s → 0.85s, identical results on all edge cases.
- **Gather undo rollback**: if removing the library record fails during undo, the file is moved back to the library instead of silently leaving a stale record.
- **Tests**: fixed two test-script bugs — `regression_v50` (allow private/LAN URLs from `lan_urls`, block only public URLs) and `regression_v51` (`jget(j3)` before `.get` on bytes). Windows real-machine rerun: v32 163/0, v55 16/0, v50 61/0, v51 33/0, v33 72/0, v38 137/0; no-outbound audit 0 failures; Edge/Playwright probe for popup close / multi-word fallback / out-of-order race / Esc passed with zero JS errors.

## V2.5.20261231.26 highlights (previous)
- **Multi-folder gather**: in Organizer → Import Pipeline, add several local folders, preview, then move all supported ebooks into the library root (optional archives; never overwrite; undoable; non-ebook files stay in place).
- **Custom context menu**: right-click books, rows, 3D spines, archives or blank areas for a native Xingliu Shuge menu; right-click a book to select it for batch mode, select all by author, open, view details, reveal, or move to recycle bin.
- **3D bookshelf paging & motion**: renders one screen at a time with previous/next buttons, hover fan-out by author, cover pop for the hovered book, page transitions, and full-library loading independent of grid page size.
- **Portable upgrade takeover**: `升级星流书阁.bat` copies old data/config into the new version folder (skipping rebuildable caches), retargets the desktop shortcut, leaves the old folder untouched and deletable.
- **Interaction fixes**: archives page loads real archives, direct upload button, clearer pipeline validation without waiting for the server, search placeholder follows full-text mode.
- **Offline direct connect & inbox (wave 1)**: Settings → Toolbox has an offline direct-connect guide and a default-off USB/folder drop inbox (`DATA_DIR/投递箱收件目录`) with stability checks, sha256 dedupe, magic-byte validation and no overwrite.
- **Library maintenance (wave 2)**: health check, background task center, batch repair (reparse/reextract/cover/to-EPUB/series/index/overview, originals untouched), filename import rules with preview and undo.
- **Data safety (wave 3)**: version families (keep all copies, choose primary/manual group), unified undo center (7 sources), hardened backup validate/restore (schema/SQLite integrity/required tables/config, pre-restore snapshot and rollback).
- **Reading & multi-device (wave 4)**: cross-volume reading queue, notes export by book/series/tag to Markdown/HTML (inline-only, no scripts/links), LAN multi-device state and redacted access log, on-demand read-only guest.
- **STELLA Engine (星流引擎, wave 8, v1.3.0)**: a read-only assembly layer unifying 6 chambers / 30 signature capabilities (ingest / clean / index / curate / guard / lan) with live per-capability probing (ready / degraded / unavailable plus measured facts, no invented numbers), instant catalog search & filtering by keyword / chamber / state, 13 verified deep-link buttons across 10 capabilities that jump to the matching toolbox panel (no fake links for unwired features), a 15-item read-only engine self-check (Python runtime, SQLite FTS5, core modules, bundled engines, 7-Zip, data dir, library schema, safe XML entry, purify self-test, error catalog, catalog integrity, static assets, offline manual, offline-shell Service Worker, zero outbound; ok / warn / fail / skip + verdict), a read-only text inspection pipeline (encoding diagnosis → invisible characters → purify dry-run → mojibake repair preview → TXT layout clinic → text stats; preview only, never edits text, library or settings; 1,000,000-character receive cap, 120,000-character inspection cap with explicit warning), one-click read-only inspection of a text-format book from the library (TXT / EPUB / FB2 / DOCX …; original file and reading progress untouched) plus a 「STELLA 体检」 shortcut button in the book detail dialog (text formats only), and Markdown / JSON report export of the measured overview, capability details and self-check results. **v1.3.0 free-flow**: `Ctrl+Shift+E` / `⌘⇧E` opens or hides STELLA from anywhere (switching straight back from another panel without losing work) and `Ctrl+K` finds the engine; the working state (filters, selected book, pasted draft, inspection results, up to 20 cached book results, export record, self-check) persists per user in the tab's `sessionStorage` — closing/reopening, jumping to another panel, or reloading the page restores it (reload reopens STELLA; drafts over 20,000 characters stay in memory only; nothing leaves the machine); the book picker can be filtered by title / author / format (Enter inspects the first match), selecting a book inspects it immediately, `‹ previous / next ›` cycles the current list, inspected books are marked and re-shown from cache instantly; each result ends with a measured “next step” row that deep-links to Purify & Repair or the book detail's layout clinic (or opens the book), and says “no issues found” when clean; `/` focuses catalog search inside STELLA, `Ctrl+Enter` inspects pasted text, a two-step “Reset panel” clears only the UI workspace and never touches the library. Entry: Settings → toolbox → 「星流引擎 · STELLA」; CLI: `python scripts/stella.py check|list [--layer|--q]|inspect <file>|report [--format md|json] [--out FILE]`; API: `GET /api/engine` (optional `q` / `layer` / `state`), `GET /api/engine/selfcheck`, `GET /api/engine/report`, `GET /api/engine/books`, `POST /api/engine/inspect`, `POST /api/engine/inspect_book`; `/api/health` includes the engine identity. Fully offline, zero outbound requests.
- **Format extensions (wave 7)**: native Calibre CBC (`.cbc`) comic collections (nested CBZ/CBR/CBT/CB7/CBA + UTF-8 `comics.txt`, ordered chapter labels, safe fallback warnings; nested CBZ/CBT read with the standard library, nested CBR/CB7 via the bundled 7-Zip engine, archive content is never executed).
- **Format extensions (wave 5)**: MHT/MHTML, WebArchive, JAD/JAR, WPS, FB2.ZIP, iBooks/OEBZip, CBA probing; Shift_JIS/CP932/EUC-JP/EUC-KR/CP949 TXT decoding; single-book archive detection; archive code is never executed, DRM is never bypassed.
- **Unified purify engine v0.3 (wave 6)**: default off; literal/whole-word first; contains/anti-bypass/regex explicit; regex needs test confirmation; single-char/short words require test confirmation and show strong warnings; whitelist spans always win; per-book pause; remove-line density and delete-ratio warnings; spans/examples/stats/elapsed preview; hit log, config history/rollback, per-rule toggle; conservative punctuation cleanup preserving ellipsis/dash/section breaks/images/tables/links; errors fall back to original; purified EPUB export validated and original sha256 unchanged; Legado import preview (`@js:` unsupported, regex disabled); mojibake manual preview only; script-aware zero-width cleanup; `filter=raw|purified` (default purified, originals read-only).
- **Local vaccine (fully local, no online fetch/subscription)**: single vaccine cards (.xlc/.json/copy), .xlv packs (manifest/rules/allowlist/LICENSE/sha256, import/export), local `疫苗箱/` folder (default off, preview only, never auto-imports/enables), vaccine library (pack/version/rule count, category toggles, local override/pause/rollback, pack rules lower priority than local rules, whitelist highest), bundled seed pack (generic ad/watermark/layout phrases, default off, no sensitive words), strict schema/duplicate/short-word/ReDoS/size/hash validation.
- **Tests**: new v47–v54 regressions wired into CI; no-outbound audit 0 failures; version `V2.5.20261231.26`, desktop shell `2.5.0.26`, service-worker cache `shell-22`.

## V2.5.20261231.13 highlights (historical)
- **LAN inbox (P0)**: the sidebar "Inbox" is off by default; an admin on the PC opens it manually to generate a one-time short-lived token and offline QR code. A phone on the same Wi-Fi scans it and uploads to a pending queue; the PC chooses Import / Extract / Convert to EPUB / Ignore / Discard. Existing files are never overwritten; rejected uploads show a readable reason in the inbox.
- **Library overview / logical collections / merge (P1–P3)**: one sidebar entry "Library Overview" with tabs Text Overview / Logical Collections / Merge into Book. Overview shows extraction status, chapters/words, preview and in-book search; collections group volumes logically without touching originals; physical merge supports only EPUB/TXT, saves into `_已转换/合集/` and can be undone.
- **Phone remote second screen (minimal read-only)**: off by default, enabled by an admin locally in Lab; a phone on the same Wi-Fi scans a one-time QR to view TOC/bookmarks/progress/annotations and control page/chapter turns or TTS. It cannot modify the library.
- **Offline ISBN lookup**: typing ISBN-10/13 in search checks only the local library, no network and no wishlist.
- **Performance & restraint**: engine extraction cache in `data/cache/engines` (not backed up); overview cache capped at 500 books; first overview load computes at most 30 matching books; the three extension views share one sidebar entry; guest accounts do not see admin-only extension entries.
- **Regression**: v41–v46 all green (inbox/overview/collections/merge/remote/lab+ISBN); v32 163/0, v39 42/0, v40 35/0; no-outbound audit 0 failures; version `V2.5.20261231.13`, desktop shell `2.5.0.13`, service-worker cache `shell-12`.

## V2.5.20261230.12 highlights (historical)
- **All tools ship with the portable package**: the green package bundles the unmodified official 7-Zip 26.07 binaries (`vendor/7zip/win64`, `win32`, `linux-x64`) through `shuge_archive.py`; RAR / RAR5 / 7Z / AES ZIP / CBR / CB7 no longer require or call a system WinRAR / UnRAR / 7-Zip. Works fully offline on a bare machine.
- **Fully built-in format conversion**: removed every Calibre `ebook-convert` and LibreOffice `soffice` call; non-EPUB → EPUB uses only the built-in parser/generator and saves to `_已转换/`; LIT/LRF/TCR/SNB/PML now clearly report "not supported by the built-in parser" and hide the invalid convert/check buttons.
- **Safety & compatibility**: 4000-entry / 512 MB limits, path traversal / symlink / absolute path rejection; portable upgrade copies the new engine into the old folder; release packaging gate and Windows build verify `vendor/7zip/`.
- **Bundled legacy-format engines**: added `vendor/eruditio` (Apache-2.0) and `vendor/ebook-rs` (MIT) covering LIT/LRF/SNB/PML/PMLZ/RB/CHM/DjVu/TXTZ/HTMLZ/OEB/FBZ/KFX/AZW4/XPS/OXPS; DRM-protected LIT is not cracked. `shuge_engines.py` wraps local temp-file invocation.
- **Regression**: new `regression_v40.py` (bundled engines, 11 legacy formats generated on the fly, XPS, corrupt/DRM LIT, HTTP ingest and LRF→EPUB); v39 `42/0`, v37 `105/0`, portable-upgrade & packaging gate 0 failures, no-outbound audit passes; version `V2.5.20261230.12`, desktop shell `2.5.0.12`, service-worker cache `shell-11`.

### V2.5.20261230.9 highlights (historical)
- **First-run "Browse…" folder dialog fix**: on Windows the folder chooser is now shown with an off-screen TopMost owner form so it comes to the foreground and appears in the taskbar instead of hiding behind the browser; duplicate clicks are guarded, and cancel/failure shows a plain message in setup instead of silently swallowing the error.
- **List concurrency bottleneck fixed**: on a 1k synthetic library, single-request list p95 dropped from 15.49ms to 1.40ms; 10-way concurrent list p50/p95 dropped from 889.22/1423.44ms to 22.83/44.80ms and throughput rose from 10.67 to 312.16 RPS (hot instance: 45.06ms p95, 308.86 RPS). Root cause was redundant full-table scan plus per-row Python object construction per request causing GIL head-of-line blocking; fixed with a read-only response cache keyed by `uid + raw query` and invalidated by an independent connection's `PRAGMA data_version` plus DB file `(inode, size, mtime_ns)`. No concurrency throttling, no query-semantics or security-check changes.
- **Batch metadata editing (admin)**: shelf batch selection → "Edit metadata" lets you update author / series / series index / publisher / tags for multiple books at once (unchecked fields untouched; checked + blank clears). Up to 500 books per batch, field whitelist with length/non-negative validation, same-origin CSRF and admin guards, atomic transaction, reading progress/bookmarks/annotations untouched, `op_log` audit trail, and an Undo action that restores only unchanged fields and reports conflicts for fields edited later. Lists and search reflect changes immediately. New error codes `SH-META-001~005`; `regression_v38.py` 141/0.
- **Compatibility**: the `books` table gains a `series_index` column auto-migrated on startup; existing data/progress/annotations/preferences/trash remain compatible.
- **Regression**: full v26–v38, v36 (170/0), v37 (105/0), v38 (141/0), `audit_no_outbound.py` and red-team R3 all pass; version `V2.5.20261230.9`, desktop shell `2.5.0.9`, service-worker cache `shell-8`.
- **Signing status unchanged**: packages and `星流书阁.exe` remain unsigned; SignPath first application was not approved on 2026-12-30 and no signed package is offered for now.



| Shelf home | Reader (TXT) |
|---|---|
| ![Shelf home](docs/screenshots/01-shelf.png) | ![Reader](docs/screenshots/02-reader-txt.png) |

| Reader settings (per-book layout / TXT encoding) | EPUB footnote/endnote overlay |
|---|---|
| ![Reader settings](docs/screenshots/03-reader-settings-encoding.png) | ![EPUB footnote overlay](docs/screenshots/04-epub-footnote.png) |

### V2.5.20261230.8 highlights (historical)
- **Calibre read-only import (admin, Curate → Calibre Import)**: point to a local Calibre library folder containing `metadata.db`; preview new/duplicate/invalid items, import, and undo the batch. The source Calibre folder is opened read-only (`mode=ro` + `query_only`) and is never modified, moved or written to; the Calibre application itself is not required. Imports one preferred format per book (EPUB > AZW3 > MOBI > PDF > TXT, etc.), available metadata (author, series + index, tags, description, publisher, pubdate) and covers. Limits: 500 books / 2GB per batch, 600MB per file, 20MB cover (magic-number checked); path traversal and out-of-library symlinks are rejected; duplicate detection by content fingerprint and normalized title+author; no network access.
- **Encrypted MOBI/AZW3 detection**: Palm-header-encrypted MOBI/AZW3 files are marked `broken` + `drm` at ingest and return `SH-BOOK-004` on read paths (DRM-protected, never cracked) instead of being misreported as corrupt; unencrypted MOBI still parses.
- **Reliability deep tests**: restore interrupted by `kill -9` at three timings, `RLIMIT_FSIZE`/read-only disk-full simulation, KOSync 10-requests/10-minute rate limit, long-transaction `SQLITE_BUSY` write retries, and legacy global prefs migration all pass; new `scripts/regression_v36.py` (170/0).
- **Performance baseline**: new `scripts/perf_bench_library.py` and `docs/16-large-library-benchmark.md` with a 1k synthetic library baseline (bootstrap/list/search/open/chapter/memory and concurrency); 5k/10k were explicitly skipped by user decision; no scope expansion beyond measurements.
- **Regression**: `regression_v37.py` (Calibre, 105/0), full v26–v35, `audit_no_outbound.py`, and red-team R3 all pass. Version unified at `V2.5.20261230.8`, desktop shell `2.5.0.8`, service-worker cache `shell-6`.
- **Signing status unchanged**: current packages and `星流书阁.exe` remain unsigned; the first SignPath application was not approved on 2026-12-30 and no signed package is offered for now; configuration is kept for future use.

### V2.5.20261230.7 highlights (historical)
- **Branding icon**: light-purple theme with the mascot girl 「星流礼赞」 ("Xingliu Lizan", lit. Xingliu's Blessing) reading a book, and a small 「星流小印」 ("Xingliu seal") book-stamp in the top-left corner. The 192/512/maskable icons and `desktop/shuge.ico` were replaced; the Service Worker cache is now `shell-5`.
- **Security hardening**: protocol-relative / dangerous URLs are blocked by the resolver; stale or fingerprint-less sync records are conservatively rejected (SH-PROG-004 / SH-BOOK-009); rule-pack regexes are ReDoS-checked before saving (SH-RULE-001); encrypted EPUB (`encryption.xml`) and PDF (`/Encrypt`) files are marked broken and are **not** decrypted; preferences are isolated per account; SQLite cold-start write locks / `mmap=0` / IOERR retries were reinforced.
- **Reading**: safe EPUB internal links with a footnote/endnote overlay (external links never navigate or load; the note returns you to the original position; CSP stays strict); manual TXT encoding override (auto / UTF-8 / GBK / GB18030 / Big5 / UTF-16), saved per book; per-book layout preferences persist to the server and travel with backups.
- **Backup**: backup failures are surfaced with a human message and error code (SH-BACKUP-001); restore takes an automatic snapshot first (5 kept), and rolls back on failure/interruption (SH-BACKUP-002) without damaging the main database.
- **Regression / CI**: new scripts `regression_v33.py` / `v34.py` / `v35.py`; Linux core regression runs in CI (`.github/workflows/ci-linux.yml`); new error codes are registered in the single source `shuge_errors.py`.

## V2.5.20261230.3 highlights
- Launcher branding: `星流书阁.exe` now embeds a multi-size local icon, assembly metadata (FileDescription/Product/Company, FileVersion 2.5.0.3, ProductVersion V2.5.20261230.3, copyright) and an `asInvoker` manifest; still an unsigned .NET WinForms shell (~54 KB), so SmartScreen reputation is not guaranteed — wording and in-package `首次使用说明.txt` were rewritten to give plain click-by-click guidance instead of internals.
- Icon bug fix: the old `web/icons/icon-192.png` / `icon-512.png` had the "星流书阁" glyphs clipped; all three icons (192, 512, maskable 512) were redrawn, matching the new `desktop/shuge.ico`. Service Worker cache is now `shuge-v25-20261230-shell-3`.
- Server logic is unchanged apart from the version string; data schema remains v5. Historical V2.5.20261230.2 hardening details remain in `CHANGELOG.md`.
- Open source & code signing: the project was first open sourced under MIT in late 2026 (since V2.5.20270101.28 the license is **AGPL-3.0-only**; see `LICENSING.md`). All current builds are **unsigned**; the first SignPath Foundation application was not approved on 2026-12-30 (newly open-sourced, insufficient public visibility/reputation; not a code-quality judgment). The SignPath policy, artifact configuration and CI workflow are kept as backup (see `SIGNING_POLICY.md`, `signpath/README.md`, `.github/workflows/release.yml`). After accumulating public usage and external feedback the application may be resubmitted, or a paid certificate subscription may be used; if approved later, tagged GitHub Actions builds would sign only `星流书阁/星流书阁.exe` with a certificate issued to SignPath Foundation. The application itself stays fully offline; signing happens only in GitHub-hosted CI.

## V2.4 highlights
- Fully offline rule: loopback only unless LAN sharing is enabled; private LAN ranges only, public IPs get 403; no external requests, zero telemetry. On this PC you are signed in automatically as local admin; the login page offers "disable LAN sharing and return to local-only mode".
- Reading stats: current/longest streak, weekly (7-day) and monthly (30-day) bar charts, daily goal, average speed and estimated remaining reading time per book; "Continue Reading" cards on the shelf home.
- Advanced search: space = AND, `-word` excludes, filters by author / tag / format / status, search history; multi-keyword FTS5 with LIKE fallback.
- Annotation export templates: customize Markdown header, HTML header/subtitle/footer, fields and color display names; templates travel inside rule-pack JSON (pure file exchange, no server/account). Rule exports bundle TXT rules, password dictionary and non-classic templates.
- Import pipeline (Curate → Import Pipeline): choose a folder → extract archives (bundled 7-Zip) → clean TXT → convert TXT/MOBI/AZW3 to EPUB (fully built-in) → template rename → duplicate report. Preview never touches your library; apply imports into `_入库整理/<job>`; undo moves them to the recoverable Recycle Bin. Batch duplicate detection compares cleaned-text fingerprints, so cross-format copies are still flagged.
- Shelves: multi-condition smart shelves (AND/OR over status, format, tag, author, series, keyword, progress, cover), list-view progress bars, auto-tag rules by format/author (add-only, run after scans).
- LAN QR login: Settings → LAN diagnostics → Phone QR Login; the PC shows an offline-generated QR (pure local, no QR API) and a phone on the same Wi-Fi scans it to sign in automatically (admin or read-only guest). One-time token, 5-minute TTL, memory-only, LAN/private addresses only; no internet involved.
- Desktop shell: green single-file `星流书阁.exe` (~54 KB since V2.5.20261230.3, with local icon, version metadata and `asInvoker` manifest; .NET Framework WinForms offline replacement because Tauri/Electron dependencies cannot be installed without internet). Tray minimization, file-argument/drag-drop import via local `/api/local_import`, HKCU file associations. Unsigned; some antivirus heuristics may flag it — source is in `desktop/ShugeShell.cs`.
- English UI toggle (`中文 / EN` in the sidebar or Settings), keyboard shortcuts (`?`, `Alt+1..9`, `/`, Enter/Space on cards/nav, Esc, Tab focus loop in dialogs), skip link, ARIA roles/labels, focus-visible outlines, WCAG AA/AAA contrast-checked secondary text.
- PDF: real text layer for selecting text, page-positioned highlights/notes (`meta: pdf_page` + normalized rects), overlay highlights and chips, text reflow mode with annotation list and reflow selection. CBR/CB7 are read with the bundled 7-Zip engine; MOBI/AZW3 → EPUB is fully built-in. No external tools required. No Chinese thesaurus.

## Features (short)
- EPUB / KEPUB / PDF / TXT / TXTZ / MD / FB2 / FBZ / HTML / HTMLZ / DOCX / ODT / RTF / UMD / MOBI / AZW3 / AZW8 / KF8 / DOC and comic reader (CBZ/CBC/CBR/CB7/CBT, all built in); archives ZIP/RAR/7Z/TAR/TAR.GZ/TGZ/BZ2/XZ/GZ; PDF via bundled pdf.js; TTS read-aloud; in-book search. All archive and comic tools ship with the portable package (7-Zip). PML/PMLZ, OEB, LRS, TCR, XPS/OXPS, TXTZ, HTMLZ and FBZ are parsed natively with the Python standard library; LIT/LRF/SNB/RB/CHM/DjVu text layers/KFX/AZW4 use the bundled Eruditio / ebook-rs fallback engines. DRM-protected files are never decrypted.
- Annotations (5-color highlights, underline, notes) with a cross-book "Notes" page (search, edit, jump, export as
  printable HTML quote cards / Markdown / CSV / JSON); bookmarks with notes. Annotations store an in-chapter character anchor and chapter title (works after reflow / font changes / two-page mode), warn "原文可能已改动" when the quote can no longer be located, and can still jump to that chapter.
- Full-text search results grouped by book with highlighted snippets; smart duplicate finder
  (same content / same title / core title / similar title) with suggested keeper, side-by-side compare
  (metadata, TOC, first-chapter excerpt), a cross-format "possibly the same book" hint, ignore groups,
  two-step preview confirmation for bulk identical-content cleanup, and merge that transfers tags, reading progress,
  annotations and bookmarks before moving others to the recoverable trash.
- Chapter health check (duplicate / missing / out-of-order chapter numbers, short or empty chapters, mojibake
  patterns such as 锟斤拷 / Ã¤, ads), EPUB TOC-vs-spine coverage report, TXT chapter-rule auto recommendation with
  one-click apply, and a library health dashboard. Recycle-bin entries show size/availability, support "reveal in
  folder" (local only) and a separately confirmed irrecoverable purge (never auto-emptied).
- Novel file toolbox: EPUB check & auto-repair, EPUB merge / split, TXT cleanup, TXT → EPUB, batch find & replace,
  template-based rename, duplicate merging to a recoverable quarantine folder, broken-EPUB forensics, nested archive preview.
- Full-text search (SQLite FTS5), server-side paging, authors / series views, custom smart shelves, batch actions.
- Optional **LAN-only sharing** (same Wi-Fi): PC → phone/tablet/another PC with accounts (admin / user / guest read-only),
  read-only share links per book, OPDS 1.2 and KOSync for KOReader. Off by default; only loopback/private LAN IPs are
  accepted and public IP requests are rejected with 403.
- Backups: automatic DB backups + one-click full backup zip (DB + covers + config + password dictionary) + optional
  "daily full backup on first launch"; restores run SQLite `integrity_check` and schema-version compatibility checks first;
  backup failures are reported with an error code (SH-BACKUP-001); an automatic pre-restore snapshot is kept (5 copies)
  and a failed/interrupted restore rolls back (SH-BACKUP-002); backup list shows size, full timestamp and marks daily auto backups.
- EPUB internal links open a footnote/endnote overlay; external links are never loaded. TXT encoding can be overridden
  manually (auto/UTF-8/GBK/GB18030/Big5/UTF-16) and is saved per book; per-book layout preferences persist server-side.
- Security: loopback only by default, CSRF/Origin/Content-Type checks, CSP, scrypt password hashing, extraction limits.

## CLI
`python server.py --port 8765 --library "/path/to/books" --host 127.0.0.1 --data-dir /path/to/data`

## Docker
`docker compose up -d --build` → open `http://127.0.0.1:8765/` and create the admin account on first visit.
(`docker-compose.yml` binds the port to 127.0.0.1 by default; to use it from a phone on the same Wi-Fi, change ports
to `"8765:8765"` and enable LAN sharing in Settings. LAN sharing only accepts private LAN source IPs.)

## Privacy
No uploads, no telemetry, **no external network requests at all**: Google Books scraping and dictionary lookup have been
removed, no CDN resources are loaded, and no port mapping/UPnP is performed. All data lives in `data/` next to the program.
The only listener is either `127.0.0.1` (default) or, after you explicitly enable LAN sharing, `0.0.0.0` restricted to
loopback and RFC1918 private LAN clients. See `隐私说明.md` (Chinese privacy notes).

Full documentation is in `README.md` (Chinese).

## License

Source code, documentation and self-drawn assets of Xingliu Shuge are licensed under **GNU AGPL-3.0-only** since V2.5.20270101.28 (see `LICENSE`; earlier releases were MIT, not retroactively changed). See `LICENSING.md` for plain-language notes. Third-party components (pdf.js Apache-2.0, Python PSF-2.0 runtime, 7-Zip LGPL-2.1 with unRAR restriction, Eruditio Apache-2.0 with modification notice, ebook-rs MIT, fonts OFL/BSD) are listed in `THIRD_PARTY_NOTICES.md`.

### Pricing and commercialization

- **There is currently no paid plan**: no membership, activation keys, paywalls, ads, or data monetization; core features remain free and fully usable.
- The current focus is stability and experience, built through open source and community feedback; commercialization is not the current roadmap.
- Only a few non-mainline possibilities are kept in the official documentation: voluntary sponsorships or donations that do not compromise product independence or the offline promise; and business support or customization arranged separately with the maintainer (without requiring closed-source licensing).
- Commercial dual licensing is **not offered today** (see `LICENSING.md`). If commercial dual licensing or paid support is introduced in the future, it will be announced separately and will apply only to new versions and new licensing options; it will not retroactively change the license of existing releases. Any such change will be stated publicly in advance.

## Contributing, security & trademarks

- Read `CONTRIBUTING.md` and `CLA.md` before opening a pull request; PRs must state agreement to the CLA. Red lines: zero outbound network requests, local-first data safety, portable Windows package, no closed-source components, no online book sources / cloud sync / cloud AI / plugin marketplace.
- Report vulnerabilities privately as described in `SECURITY.md`; do not post exploit details in public issues.
- The names 星流书阁 / Xingliu Shuge, icons and official builds are covered by `TRADEMARK.md`; forks must rename and replace icons. Governance rules are in `GOVERNANCE.md` and the roadmap in `ROADMAP.md`.
- Windows releases are currently **unsigned**; signing policy and verification steps are in `SIGNING_POLICY.md`.
