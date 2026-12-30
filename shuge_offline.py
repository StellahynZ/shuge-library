# -*- coding: utf-8 -*-
"""星流书阁 · 手机离线阅读包（自包含单文件 HTML / 标准 EPUB）。

安全设计（默认即安全，用户无感）：
- 离线包不联网：HTML 头部带 CSP（default-src 'none'；connect-src 'none'；只允许内联样式/脚本与 data: 图片）。
- 包内不嵌任何账号、密码、CSRF、管理员令牌、长期令牌，不写电脑 IP/端口。
- 书的内容与元数据全部转义后写入 JSON（< > & 与行分隔符全部转义），阅读器只用 textContent 渲染，不用 innerHTML。
- 下载文件名经 safe_filename_part 清洗，响应头单行化，防头注入。
- EPUB 不写入离线令牌；进度回流只走「导出同步文件/同步码 → 在线页导入」，离线包本身从不发起写请求。
"""
import html as htmlmod
import json
import os
import tempfile
import time

CORE = None

MAX_CHAPTERS = 20000
MAX_TOTAL_CHARS = 30 * 1024 * 1024  # 单本离线包正文上限（约 30 MB 文本）
PACK_CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "img-src data:; font-src data:; connect-src 'none'; media-src 'none'; object-src 'none'; "
            "frame-src 'none'; form-action 'none'; base-uri 'none'")


def _json_for_script(obj):
    """把 JSON 安全放进 <script> 里：转义 < > & 以及 U+2028/U+2029，杜绝 </script> 注入。"""
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (s.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
             .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def safe_download_name(title, suffix):
    try:
        base = CORE.OPS.safe_filename_part(title or "未命名") or "book"
    except Exception:
        base = "book"
    base = "".join(ch for ch in base if ch not in '\r\n"\\/:*?<>|').strip(" .") or "book"
    if len(base) > 80:
        base = base[:80]
    return base + suffix


def download_disposition(name):
    import urllib.parse
    # 响应头只能单行：去掉一切控制字符
    safe = "".join(ch for ch in str(name) if ord(ch) >= 32 and ch != "\x7f")
    ascii_fallback = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in safe) or "book"
    return "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (ascii_fallback, urllib.parse.quote(safe, safe=""))


READER_CSS = r"""
:root{--bg:#f7f3e9;--fg:#2b2620;--muted:#8a8172;--line:#e2d9c6;--accent:#8a5a2b;--fs:20px;--lh:1.9}
html,body{margin:0;padding:0;background:var(--bg);color:var(--fg);font-family:-apple-system,"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif;}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{min-height:100vh;min-height:100dvh;display:flex;flex-direction:column}
header{position:sticky;top:0;z-index:20;display:flex;align-items:center;gap:8px;padding:calc(8px + env(safe-area-inset-top)) 12px 8px;background:var(--bg);border-bottom:1px solid var(--line)}
header .t{flex:1;min-width:0;font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--fg)}
button,select{font:inherit;color:inherit;background:transparent;border:1px solid var(--line);border-radius:10px;min-height:44px;min-width:44px;padding:0 10px;cursor:pointer}
button:active{opacity:.6}
#main{flex:1;overflow-y:auto;-webkit-overflow-scrolling:touch;padding:18px 20px calc(70px + env(safe-area-inset-bottom));max-width:820px;margin:0 auto;width:100%}
#ctitle{font-size:calc(var(--fs) * 1.15);font-weight:700;margin:8px 0 18px;line-height:1.5}
#text p{margin:0 0 0.95em;font-size:var(--fs);line-height:var(--lh);text-indent:2em;word-break:break-word;white-space:pre-wrap}
#text p.blank{min-height:.6em;text-indent:0}
footer{position:fixed;left:0;right:0;bottom:0;z-index:20;display:flex;align-items:center;gap:6px;padding:6px 10px calc(6px + env(safe-area-inset-bottom));background:var(--bg);border-top:1px solid var(--line)}
footer .pct{flex:1;text-align:center;font-size:13px;color:var(--muted)}
#toc{position:fixed;inset:0;z-index:40;background:rgba(0,0,0,.35);display:none}
#toc.open{display:block}
#toc .panel{position:absolute;left:0;top:0;bottom:0;width:82%;max-width:360px;background:var(--bg);display:flex;flex-direction:column;box-shadow:2px 0 18px rgba(0,0,0,.18)}
#toc .hd{display:flex;align-items:center;gap:8px;padding:calc(10px + env(safe-area-inset-top)) 12px 10px;border-bottom:1px solid var(--line);font-weight:700}
#toc .hd .x{margin-left:auto}
#toClist{flex:1;overflow-y:auto;padding:6px 0 calc(12px + env(safe-area-inset-bottom))}
#toClist div{padding:12px 16px;font-size:15px;border-bottom:1px solid var(--line);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#toClist div.cur{color:var(--accent);font-weight:700}
#toast{position:fixed;left:50%;bottom:calc(80px + env(safe-area-inset-bottom));transform:translateX(-50%);background:rgba(30,26,22,.9);color:#fff;padding:8px 14px;border-radius:10px;font-size:14px;opacity:0;transition:opacity .2s;pointer-events:none;z-index:60;max-width:86%;text-align:center}
#toast.show{opacity:1}
.theme-sepia{--bg:#f7f3e9;--fg:#2b2620;--line:#e2d9c6;--muted:#8a8172;--accent:#8a5a2b}
.theme-white{--bg:#ffffff;--fg:#1f2328;--line:#e5e7eb;--muted:#6b7280;--accent:#2563eb}
.theme-green{--bg:#d9ead3;--fg:#1f2d1f;--line:#b9d3ad;--muted:#5b7052;--accent:#2f6b2f}
.theme-dark{--bg:#141518;--fg:#c9ccd1;--line:#2a2d33;--muted:#868b94;--accent:#d4a45c}
#preview{white-space:pre-wrap;font-size:15px;line-height:1.7;max-height:70vh;overflow:auto;border:1px solid var(--line);border-radius:10px;padding:12px;margin-top:10px}
#modal{position:fixed;inset:0;z-index:50;background:rgba(0,0,0,.4);display:none;align-items:center;justify-content:center;padding:18px}
#modal.open{display:flex}
#modal .box{background:var(--bg);color:var(--fg);border-radius:14px;padding:16px;width:100%;max-width:420px;max-height:86vh;overflow:auto}
#modal h3{margin:0 0 8px;font-size:17px}
#modal .row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
#modal textarea{width:100%;min-height:120px;font-size:15px;font-family:ui-monospace,Menlo,Consolas,monospace;border:1px solid var(--line);border-radius:10px;padding:10px;background:transparent;color:inherit}
"""

READER_JS = r"""
(function(){
  var data = JSON.parse(document.getElementById('shuge-data').textContent);
  var KEY = 'shuge_offline_v1_' + (data.fingerprint || data.book_id || 'book');
  var S = {chapter: data.snapshot && data.snapshot.chapter || 0, pct: data.snapshot && data.snapshot.pct || 0,
           fs: 20, theme: 'sepia', marks: (data.snapshot && data.snapshot.bookmarks) || []};
  try { var raw = localStorage.getItem(KEY); if (raw) { var o = JSON.parse(raw); if (o && typeof o === 'object') { if (typeof o.chapter === 'number') S.chapter = o.chapter; if (typeof o.fs === 'number') S.fs = o.fs; if (o.theme) S.theme = o.theme; if (Array.isArray(o.marks)) S.marks = o.marks; if (typeof o.pct === 'number') S.pct = o.pct; } } } catch (e) {}
  var chapters = data.chapters || [];
  if (!chapters.length) chapters = [{title: data.title || '正文', text: data.text || ''}];
  if (S.chapter < 0 || S.chapter >= chapters.length) S.chapter = 0;
  var $ = function(id){ return document.getElementById(id); };
  var toastTimer = 0;
  function toast(m){ var t = $('toast'); t.textContent = m; t.classList.add('show'); clearTimeout(toastTimer); toastTimer = setTimeout(function(){ t.classList.remove('show'); }, 1500); }
  function safeSave(){
    var rec = {book_id: data.book_id, fingerprint: data.fingerprint, chapter: S.chapter, pct: S.pct,
               marks: S.marks.slice(-200), fs: S.fs, theme: S.theme, saved_at: Math.floor(Date.now() / 1000)};
    try { localStorage.setItem(KEY, JSON.stringify(rec)); } catch (e) {}
    return rec;
  }
  function applyStyle(){
    document.documentElement.style.setProperty('--fs', S.fs + 'px');
    document.body.className = 'theme-' + S.theme;
  }
  function render(){
    var ch = chapters[S.chapter] || {title: '', text: ''};
    $('ctitle').textContent = ch.title || ('第 ' + (S.chapter + 1) + ' 章');
    var box = $('text');
    while (box.firstChild) box.removeChild(box.firstChild);
    var lines = String(ch.text || '').replace(/\r/g, '').split('\n');
    var frag = document.createDocumentFragment();
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i].trim();
      var p = document.createElement('p');
      if (!line) { p.className = 'blank'; } else { p.textContent = line; }
      frag.appendChild(p);
    }
    box.appendChild(frag);
    $('main').scrollTop = 0;
    updatePct(0);
    renderToc();
    $('btnMark').textContent = isMarked(S.chapter) ? '★' : '☆';
  }
  function isMarked(idx){ for (var i = 0; i < S.marks.length; i++) { if (S.marks[i].chapter === idx) return true; } return false; }
  function updatePct(sc){
    var total = chapters.length || 1;
    var inner = 0;
    var m = $('main');
    if (sc !== undefined) { var max = m.scrollHeight - m.clientHeight; inner = max > 0 ? Math.min(1, sc / max) : 0; }
    var overall = (S.chapter + inner) / total;
    S.pct = Math.round(overall * 1000) / 10;
    $('pct').textContent = '第 ' + (S.chapter + 1) + ' / ' + total + ' 章 · ' + Math.floor(S.pct) + '%';
  }
  function go(idx){
    if (idx < 0) { toast('已经是第一章'); return; }
    if (idx >= chapters.length) { toast('已经是最后一章'); return; }
    S.chapter = idx; S.pct = Math.round(idx / (chapters.length || 1) * 1000) / 10;
    render(); safeSave();
  }
  function renderToc(){
    var box = $('toClist');
    while (box.firstChild) box.removeChild(box.firstChild);
    for (var i = 0; i < chapters.length; i++) {
      var d = document.createElement('div');
      d.textContent = (chapters[i].title || ('第 ' + (i + 1) + ' 章'));
      if (i === S.chapter) d.className = 'cur';
      (function(k){ d.addEventListener('click', function(){ $('toc').classList.remove('open'); go(k); }); })(i);
      box.appendChild(d);
    }
  }
  var rafPending = false, lastSave = 0;
  $('main').addEventListener('scroll', function(){
    if (rafPending) return;
    rafPending = true;
    requestAnimationFrame(function(){
      rafPending = false;
      updatePct($('main').scrollTop);
      var now = Date.now();
      if (now - lastSave > 1500) { lastSave = now; safeSave(); }
    });
  }, {passive: true});
  document.addEventListener('visibilitychange', function(){ if (document.hidden) safeSave(); });
  window.addEventListener('pagehide', safeSave);
  $('btnToc').addEventListener('click', function(){ $('toc').classList.add('open'); });
  $('tocClose').addEventListener('click', function(){ $('toc').classList.remove('open'); });
  $('toc').addEventListener('click', function(e){ if (e.target === $('toc')) $('toc').classList.remove('open'); });
  $('btnPrev').addEventListener('click', function(){ go(S.chapter - 1); });
  $('btnNext').addEventListener('click', function(){ go(S.chapter + 1); });
  $('btnMark').addEventListener('click', function(){
    var ch = chapters[S.chapter] || {};
    for (var i = 0; i < S.marks.length; i++) {
      if (S.marks[i].chapter === S.chapter) { S.marks.splice(i, 1); $('btnMark').textContent = '☆'; safeSave(); toast('已取消书签'); return; }
    }
    S.marks.push({chapter: S.chapter, pct: S.pct, snippet: (ch.title || '').slice(0, 80), created: Math.floor(Date.now() / 1000)});
    $('btnMark').textContent = '★'; safeSave(); toast('已加书签');
  });
  $('modal').addEventListener('click', function(e){ if (e.target === $('modal')) $('modal').classList.remove('open'); });
  $('btnFont').addEventListener('click', function(){
    $('modal').classList.add('open');
  });
  $('modalClose').addEventListener('click', function(){ $('modal').classList.remove('open'); });
  $('fsDown').addEventListener('click', function(){ S.fs = Math.max(14, S.fs - 1); applyStyle(); safeSave(); });
  $('fsUp').addEventListener('click', function(){ S.fs = Math.min(32, S.fs + 1); applyStyle(); safeSave(); });
  var themes = document.querySelectorAll('[data-theme]');
  for (var ti = 0; ti < themes.length; ti++) {
    themes[ti].addEventListener('click', function(){ S.theme = this.getAttribute('data-theme'); applyStyle(); safeSave(); });
  }
  function syncPayload(){
    return {shuge_offline_sync: 1, book_id: data.book_id, fingerprint: data.fingerprint, chapter: S.chapter,
            pct: S.pct, bookmarks: S.marks.slice(-200), saved_at: Math.floor(Date.now() / 1000)};
  }
  $('btnSync').addEventListener('click', function(){
    var payload = syncPayload();
    $('syncText').value = JSON.stringify(payload);
    $('syncText').select();
    toast('同步码已生成，回连后粘贴到星流书阁「导入阅读记录」');
  });
  $('btnSyncFile').addEventListener('click', function(){
    var payload = syncPayload();
    try {
      var blob = new Blob([JSON.stringify(payload)], {type: 'application/json'});
      var url = URL.createObjectURL(blob);
      var a = document.createElement('a');
      a.href = url; a.download = '星流书阁阅读记录-' + (data.book_id || 'book') + '.json';
      document.body.appendChild(a); a.click();
      setTimeout(function(){ document.body.removeChild(a); URL.revokeObjectURL(url); }, 500);
      toast('已导出阅读记录文件');
    } catch (e) { toast('导出失败，请改用同步码'); }
  });
  applyStyle(); render(); safeSave();
})();
"""

READER_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="__CSP__">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="referrer" content="no-referrer">
<title>__TITLE__ · 离线阅读</title>
<style>__CSS__</style>
</head>
<body class="theme-sepia">
<header>
  <button id="btnToc" aria-label="目录">☰</button>
  <div class="t" id="hdrTitle">__TITLE__</div>
  <button id="btnMark" aria-label="书签">☆</button>
  <button id="btnFont" aria-label="字号与底色">Aa</button>
</header>
<main id="main"><h1 id="ctitle"></h1><div id="text"></div></main>
<footer>
  <button id="btnPrev" aria-label="上一章">‹ 上一章</button>
  <div class="pct" id="pct"></div>
  <button id="btnNext" aria-label="下一章">下一章 ›</button>
</footer>
<div id="toc"><div class="panel"><div class="hd"><span>目录</span><button class="x" id="tocClose" aria-label="关闭">✕</button></div><div id="toClist"></div></div></div>
<div id="modal"><div class="box" id="appearance"><h3>阅读设置</h3>
  <div class="row"><button id="fsDown">字小一点</button><button id="fsUp">字大一点</button></div>
  <div class="row"><button data-theme="sepia">纸黄</button><button data-theme="white">白色</button><button data-theme="green">护眼绿</button><button data-theme="dark">夜间</button></div>
  <h3 style="margin-top:14px">把阅读记录带回星流书阁</h3>
  <div style="font-size:13px;color:var(--muted)">回连上电脑后，打开星流书阁这本书的「导入阅读记录」，粘贴同步码或选择导出的文件。</div>
  <textarea id="syncText" readonly aria-label="同步码"></textarea>
  <div class="row"><button id="btnSync">复制同步码</button><button id="btnSyncFile">导出阅读记录文件</button><button id="modalClose">关闭</button></div>
</div></div>
<div id="toast" role="status"></div>
<script type="application/json" id="shuge-data">__DATA__</script>
<script>__JS__</script>
</body>
</html>
"""


def _read_cover_b64(book_id):
    """小尺寸封面直接内嵌；超过 160 KB 或不存在就不带，控制包体积。"""
    import base64
    covers_dir = getattr(CORE, "COVERS_DIR", "")
    if not covers_dir or not book_id:
        return ""
    for ext, mime in (("jpg", "image/jpeg"), ("jpeg", "image/jpeg"), ("png", "image/png"), ("webp", "image/webp")):
        p = os.path.join(covers_dir, book_id + "." + ext)
        try:
            if os.path.isfile(p) and os.path.getsize(p) <= 160 * 1024:
                with open(p, "rb") as f:
                    return "data:%s;base64,%s" % (mime, base64.b64encode(f.read()).decode("ascii"))
        except OSError:
            continue
    return ""


def export_chapters(book, uid):
    """返回 (chapters[{title,text}], total_chars)；复用全文索引的文本抽取。"""
    out = []
    total = 0
    raw = CORE.FTS._extract_chapters({"id": book["id"], "relpath": book["relpath"], "ext": book["ext"]})
    for (ci, title, text) in raw[:MAX_CHAPTERS]:
        t = str(text or "").strip()
        if not t:
            continue
        if total + len(t) > MAX_TOTAL_CHARS:
            t = t[: max(0, MAX_TOTAL_CHARS - total)]
        out.append({"title": str(title or ("第 %d 章" % (ci + 1)))[:120], "text": t})
        total += len(t)
        if total >= MAX_TOTAL_CHARS:
            break
    return out, total


def build_html(book, chapters, snapshot):
    title = str(book.get("title") or os.path.splitext(book.get("name") or "")[0] or "未命名")
    author = str(book.get("author") or "")
    data = {
        "v": 1, "book_id": str(book.get("id") or ""), "fingerprint": str(book.get("fp") or ""),
        "title": title, "author": author,
        "chapters": chapters, "snapshot": snapshot or {},
        "cover": _read_cover_b64(book.get("id")),
    }
    page = (READER_HTML
            .replace("__CSP__", PACK_CSP)
            .replace("__CSS__", READER_CSS)
            .replace("__TITLE__", htmlmod.escape(title, quote=True))
            .replace("__DATA__", _json_for_script(data))
            .replace("__JS__", READER_JS))
    return page.encode("utf-8")


def build_epub(book, chapters, snapshot):
    title = str(book.get("title") or os.path.splitext(book.get("name") or "")[0] or "未命名")
    author = str(book.get("author") or "")
    chs = [{"title": c["title"], "text": c["text"]} for c in chapters]
    if snapshot and snapshot.get("bookmarks"):
        # 导出时把书签作为文末附注（只做静态快照，不作为回传凭据）
        lines = ["阅读到第 %d 章（%s%%）。本书签为导出时的快照。" % (int(snapshot.get("chapter") or 0) + 1, snapshot.get("pct") or 0)]
        for m in snapshot.get("bookmarks")[:200]:
            try:
                lines.append("第 %d 章 · %s" % (int(m.get("chapter") or 0) + 1, str(m.get("snippet") or "")[:80]))
            except Exception:
                continue
        chs.append({"title": "导出时的书签", "text": "\n".join(lines)})
    fd, tmp = tempfile.mkstemp(suffix=".epub")
    os.close(fd)
    try:
        CORE.OPS.build_epub(tmp, title, author, str(book.get("series") or ""), "zh-CN", chapters=chs)
        with open(tmp, "rb") as f:
            return f.read()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def snapshot_for(conn, book_id, uid):
    b = conn.execute("SELECT cur, pct FROM user_book_state WHERE book_id=? AND user_id=?", (book_id, uid)).fetchone()
    marks = [dict(r) for r in conn.execute(
        "SELECT chapter, pct, snippet, note, created FROM bookmarks WHERE book_id=? AND user_id=? ORDER BY created DESC LIMIT 200",
        (book_id, uid))]
    return {"chapter": int((b["cur"] if b else 0) or 0), "pct": float((b["pct"] if b else 0) or 0),
            "bookmarks": [{"chapter": int(m.get("chapter") or 0), "pct": float(m.get("pct") or 0),
                           "snippet": str(m.get("snippet") or "")[:80], "note": str(m.get("note") or "")[:500],
                           "created": float(m.get("created") or 0)} for m in marks]}


def estimate_bytes(book, fmt):
    """粗略预估下载大小（生成前展示给用户，避免等待）。"""
    size = int(book.get("size") or 0)
    if fmt == "epub":
        if (book.get("ext") or "").lower() == "epub":
            return max(1024, size)  # 原版 EPUB 原样返回，体积就是原文件大小
        return max(60 * 1024, int(size * 0.42) + 24 * 1024)
    return max(120 * 1024, int(size * 1.12) + 70 * 1024)