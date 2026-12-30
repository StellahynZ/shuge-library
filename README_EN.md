# Xingliu Shuge · Local Novel Library (English Quick Start, V2.5.20261230.9)

> Version scheme: `Major.Minor.YYYYMMDD.Patch` — current build `V2.5.20261230.9` (rebranded as 星流书阁 / Xingliu Shuge; see `CHANGELOG.md`).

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

## V2.5.20261230.9 highlights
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
- Open source & code signing: the project is open sourced under MIT. All current builds are **unsigned**; the first SignPath Foundation application was not approved on 2026-12-30 (newly open-sourced, insufficient public visibility/reputation; not a code-quality judgment). The SignPath policy, artifact configuration and CI workflow are kept as backup (see `SIGNING_POLICY.md`, `signpath/README.md`, `.github/workflows/release.yml`). After accumulating public usage and external feedback the application may be resubmitted, or a paid certificate subscription may be used; if approved later, tagged GitHub Actions builds would sign only `星流书阁/星流书阁.exe` with a certificate issued to SignPath Foundation. The application itself stays fully offline; signing happens only in GitHub-hosted CI.

## V2.4 highlights
- Fully offline rule: loopback only unless LAN sharing is enabled; private LAN ranges only, public IPs get 403; no external requests, zero telemetry. On this PC you are signed in automatically as local admin; the login page offers "disable LAN sharing and return to local-only mode".
- Reading stats: current/longest streak, weekly (7-day) and monthly (30-day) bar charts, daily goal, average speed and estimated remaining reading time per book; "Continue Reading" cards on the shelf home.
- Advanced search: space = AND, `-word` excludes, filters by author / tag / format / status, search history; multi-keyword FTS5 with LIKE fallback.
- Annotation export templates: customize Markdown header, HTML header/subtitle/footer, fields and color display names; templates travel inside rule-pack JSON (pure file exchange, no server/account). Rule exports bundle TXT rules, password dictionary and non-classic templates.
- Import pipeline (Curate → Import Pipeline): choose a folder → extract archives → clean TXT → convert TXT/MOBI/AZW3 to EPUB (local Calibre first, built-in fallback) → template rename → duplicate report. Preview never touches your library; apply imports into `_入库整理/<job>`; undo moves them to the recoverable Recycle Bin. Batch duplicate detection compares cleaned-text fingerprints, so cross-format copies are still flagged.
- Shelves: multi-condition smart shelves (AND/OR over status, format, tag, author, series, keyword, progress, cover), list-view progress bars, auto-tag rules by format/author (add-only, run after scans).
- LAN QR login: Settings → LAN diagnostics → Phone QR Login; the PC shows an offline-generated QR (pure local, no QR API) and a phone on the same Wi-Fi scans it to sign in automatically (admin or read-only guest). One-time token, 5-minute TTL, memory-only, LAN/private addresses only; no internet involved.
- Desktop shell: green single-file `星流书阁.exe` (~54 KB since V2.5.20261230.3, with local icon, version metadata and `asInvoker` manifest; .NET Framework WinForms offline replacement because Tauri/Electron dependencies cannot be installed without internet). Tray minimization, file-argument/drag-drop import via local `/api/local_import`, HKCU file associations. Unsigned; some antivirus heuristics may flag it — source is in `desktop/ShugeShell.cs`.
- English UI toggle (`中文 / EN` in the sidebar or Settings), keyboard shortcuts (`?`, `Alt+1..9`, `/`, Enter/Space on cards/nav, Esc, Tab focus loop in dialogs), skip link, ARIA roles/labels, focus-visible outlines, WCAG AA/AAA contrast-checked secondary text.
- PDF: real text layer for selecting text, page-positioned highlights/notes (`meta: pdf_page` + normalized rects), overlay highlights and chips, text reflow mode with annotation list and reflow selection. CBR verified with local UnRAR; MOBI/AZW3 → EPUB via local Calibre or built-in extractor. No Chinese thesaurus.

## Features (short)
- EPUB / PDF / TXT / MD / FB2 / HTML / DOCX / ODT / RTF / UMD / MOBI / AZW3 / DOC and comic reader (CBZ/CBR/CBT, CB7 with 7-Zip); archives ZIP/RAR/7Z/TAR/TAR.GZ/TGZ/BZ2/XZ/GZ; PDF via bundled pdf.js; TTS read-aloud; in-book search. Optional offline conversion for LIT/LRF/TCR/SNB via locally installed Calibre/LibreOffice.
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

Full documentation is in `README.md` (Chinese). License: MIT.
