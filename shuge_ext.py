# -*- coding: utf-8 -*-
"""星流书阁 · 开放接口：OPDS 1.2 目录订阅 与 KOReader KOSync 同步。"""
import time
import json
import hmac
import hashlib
import urllib.parse
from xml.sax.saxutils import escape as xesc

CORE = None

OPDS_NAV = "application/atom+xml;profile=opds-catalog;kind=navigation;charset=utf-8"
OPDS_ACQ = "application/atom+xml;profile=opds-catalog;kind=acquisition;charset=utf-8"
MEDIA = {
    "epub": "application/epub+zip", "txt": "text/plain; charset=utf-8", "pdf": "application/pdf",
    "mobi": "application/x-mobipocket-ebook", "azw3": "application/vnd.amazon.ebook",
    "azw": "application/vnd.amazon.ebook", "prc": "application/x-mobipocket-ebook",
    "pdb": "application/vnd.palm", "fb2": "application/x-fictionbook+xml",
    "html": "text/html", "htm": "text/html", "xhtml": "application/xhtml+xml",
    "md": "text/markdown", "markdown": "text/markdown",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "docm": "application/vnd.ms-word.document.macroEnabled.12", "doc": "application/msword",
    "odt": "application/vnd.oasis.opendocument.text", "rtf": "application/rtf",
    "umd": "application/octet-stream", "lit": "application/x-ms-reader", "lrf": "application/octet-stream",
    "cbz": "application/vnd.comicbook+zip", "cbc": "application/vnd.comicbook+zip", "cbr": "application/vnd.comicbook-rar",
    "cb7": "application/octet-stream", "cbt": "application/x-cbt",
}


def _base(host, scheme="http"):
    host = (host or "127.0.0.1").strip()
    return "%s://%s" % (scheme, host)


def opds_root(base):
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    entries = [
        ("全部书籍", "/opds/all", "书库里的全部电子书"),
        ("最近添加", "/opds/recent", "最近入库的电子书"),
        ("按作者浏览", "/opds/authors", "按作者分类"),
        ("按系列浏览", "/opds/series", "按系列分类"),
    ]
    body = []
    for title, path, desc in entries:
        body.append(
            '<entry><title>%s</title><id>urn:shuge:opds:%s</id><updated>%s</updated><content type="text">%s</content>'
            '<link rel="subsection" href="%s" type="%s"/></entry>'
            % (xesc(title), xesc(path), now, xesc(desc), base + path, OPDS_NAV))
    xml = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opds="http://opds-spec.org/2010/catalog">\n'
           '<id>urn:shuge:opds:root</id><title>星流书阁 · 本地书库</title><updated>%s</updated>\n'
           '<author><name>Xingliu Shuge</name></author>\n'
           '<link rel="self" href="%s/opds" type="%s"/>\n'
           '<link rel="search" href="%s/opds/opensearch.xml" type="application/opensearchdescription+xml"/>\n'
           '%s\n</feed>' % (now, base, OPDS_NAV, base, "\n".join(body)))
    return xml.encode("utf-8")


def opds_search_desc(base):
    xml = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<OpenSearchDescription xmlns="http://a9.com/-/spec/opensearch/1.1/">\n'
           '<ShortName>星流书阁</ShortName><Description>搜索星流书阁书库</Description>\n'
           '<InputEncoding>UTF-8</InputEncoding>\n'
           '<Url type="application/atom+xml" template="%s/opds/search?q={searchTerms}"/>\n'
           '</OpenSearchDescription>' % base)
    return xml.encode("utf-8")


def _updated(ts):
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(ts) if ts else time.time()))
    except Exception:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def opds_books(base, title, books, self_path="/opds/all", up=None):
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    body = []
    for b in books:
        ext = (b.get("ext") or "").lower()
        mt = MEDIA.get(ext, "application/octet-stream")
        bid = b.get("id") or ""
        t = b.get("title") or b.get("name") or ""
        au = b.get("author") or ""
        body.append(
            '<entry><title>%s</title><id>urn:shuge:book:%s</id><updated>%s</updated>'
            '<author><name>%s</name></author>'
            '<dc:language>zh</dc:language><dc:identifier>urn:shuge:book:%s</dc:identifier>'
            '<summary>%s</summary>'
            '<link rel="http://opds-spec.org/acquisition" href="%s/opds/download/%s" type="%s"/>'
            '<link rel="http://opds-spec.org/image" href="%s/opds/cover/%s" type="image/jpeg"/>'
            '</entry>' % (
                xesc(t), xesc(bid), _updated(b.get("added") or time.time()), xesc(au or "佚名"), xesc(bid),
                xesc(((b.get("tags") or []) and ("标签：" + " / ".join(b.get("tags") or [])) or "")[:200]),
                base, xesc(bid), mt, base, xesc(bid)))
    links = ('<link rel="self" href="%s%s" type="%s"/>' % (base, xesc(self_path), OPDS_ACQ) +
             ('<link rel="start" href="%s/opds" type="%s"/>' % (base, OPDS_NAV)) +
             ('<link rel="up" href="%s%s" type="%s"/>' % (base, xesc(up), OPDS_NAV) if up else "") +
             '<link rel="search" href="%s/opds/opensearch.xml" type="application/opensearchdescription+xml"/>' % base)
    xml = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:dc="http://purl.org/dc/terms/" xmlns:opds="http://opds-spec.org/2010/catalog">\n'
           '<id>urn:shuge:opds:%s</id><title>%s</title><updated>%s</updated>\n%s\n%s\n</feed>'
           % (xesc(self_path), xesc(title), now, links, "\n".join(body)))
    return xml.encode("utf-8")


def opds_facets(base, title, groups, kind, self_path):
    """groups: [{name,count}]"""
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    body = []
    for g in groups:
        name = g.get("name") or ""
        q = urllib.parse.urlencode({"name": name})
        body.append(
            '<entry><title>%s</title><id>urn:shuge:opds:%s:%s</id><updated>%s</updated>'
            '<content type="text">%d 本</content>'
            '<link rel="subsection" href="%s/opds/%s?%s" type="%s"/></entry>'
            % (xesc(name), xesc(kind), xesc(name), now, g.get("count", 0), base, xesc(kind), xesc(q), OPDS_ACQ))
    xml = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opds="http://opds-spec.org/2010/catalog">\n'
           '<id>urn:shuge:opds:%s</id><title>%s</title><updated>%s</updated>\n'
           '<link rel="self" href="%s%s" type="%s"/>'
           '<link rel="start" href="%s/opds" type="%s"/>'
           '<link rel="search" href="%s/opds/opensearch.xml" type="application/opensearchdescription+xml"/>\n'
           '%s\n</feed>' % (xesc(kind), xesc(title), now, base, xesc(self_path), OPDS_NAV, base, OPDS_NAV, base, "\n".join(body)))
    return xml.encode("utf-8")


# --------------------------------------------------------------------------
# KOSync（KOReader 进度同步协议）
# --------------------------------------------------------------------------
def ensure_kosync_tables(conn):
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS kosync_users (
            username TEXT PRIMARY KEY,
            password_md5 TEXT NOT NULL,
            created REAL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS kosync_progress (
            username TEXT NOT NULL,
            document TEXT NOT NULL,
            progress TEXT DEFAULT '',
            percentage REAL DEFAULT 0,
            device TEXT DEFAULT '',
            device_id TEXT DEFAULT '',
            timestamp REAL DEFAULT 0,
            PRIMARY KEY (username, document)
        );
        """
    )
    conn.commit()


def kosync_create(username, password):
    import re as _re
    username = str(username or "").strip()
    password = str(password or "")
    # 长度与字符集校验：用户名 4–40 位（字母/数字/._-），密码 4–128 位；不破坏 KOReader 正常建号协议
    if (not (4 <= len(username) <= 40) or not _re.fullmatch(r"[A-Za-z0-9_.\-]+", username)
            or not (4 <= len(password) <= 128)):
        return 400, {"message": "invalid username or password"}
    md5 = hashlib.md5(password.encode("utf-8")).hexdigest()
    conn = CORE.db()
    try:
        if conn.execute("SELECT 1 FROM kosync_users WHERE username=?", (username,)).fetchone():
            return 409, {"message": "username exists"}
        conn.execute("INSERT INTO kosync_users (username, password_md5, created) VALUES (?,?,?)",
                     (username, md5, time.time()))
        conn.commit()
        return 201, {"username": username}
    finally:
        conn.close()


def kosync_auth(username, key):
    username = str(username or "").strip()
    key = str(key or "").strip().lower()
    if not username or not key:
        return False
    conn = CORE.db()
    try:
        r = conn.execute("SELECT password_md5 FROM kosync_users WHERE username=?", (username,)).fetchone()
        if not r or not r["password_md5"]:
            return False
        try:
            return hmac.compare_digest(str(r["password_md5"]), key)
        except Exception:
            return str(r["password_md5"]) == key
    finally:
        conn.close()


def kosync_put_progress(username, data):
    doc = str(data.get("document") or "")[:200]
    if not doc:
        return 400, {"message": "missing document"}
    try:
        pct = float(data.get("percentage") or 0)
        if pct != pct or pct in (float("inf"), float("-inf")):
            pct = 0.0
    except Exception:
        pct = 0.0
    pct = max(0.0, min(100.0, pct))
    ts = time.time()
    conn = CORE.db()
    try:
        conn.execute(
            "INSERT INTO kosync_progress (username, document, progress, percentage, device, device_id, timestamp) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(username, document) DO UPDATE SET progress=excluded.progress, "
            "percentage=excluded.percentage, device=excluded.device, device_id=excluded.device_id, timestamp=excluded.timestamp",
            (username, doc, str(data.get("progress") or "")[:20000], pct, str(data.get("device") or "")[:120],
             str(data.get("device_id") or "")[:120], ts))
        conn.commit()
    finally:
        conn.close()
    return 200, {"document": doc, "timestamp": int(ts)}


def kosync_get_progress(username, document):
    conn = CORE.db()
    try:
        r = conn.execute("SELECT * FROM kosync_progress WHERE username=? AND document=?", (username, document)).fetchone()
        if not r:
            return 200, {}
        return 200, {"document": r["document"], "progress": r["progress"], "percentage": r["percentage"],
                     "device": r["device"], "device_id": r["device_id"], "timestamp": int(r["timestamp"])}
    finally:
        conn.close()