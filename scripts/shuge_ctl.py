#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""shuge_ctl.py — 星流书阁「本机豆包」命令行控制（仅回环、仅标准库）。

边界（与 SECURITY.md 一致）：
- 只连接 127.0.0.1 / localhost / ::1，绝不连其他主机；端口与数据目录可参数化。
- 令牌来自 data/assistant_token（或 --token / 环境变量 SHUGE_ASSISTANT_TOKEN），
  令牌不会出现在任何输出、错误信息或日志里。
- 只读命令：status / search / book / shelves / stats / notes / continue。
- 写命令（需在星流书阁设置里开启「允许本机豆包整理书库」）：tag / untag / status-set /
  shelf-add / shelf-remove / bookmark-add / note-add / shelf-create / undo。
- 输出默认为稳定 JSON；加 --human 输出中文摘要。失败时退出码非 0，stderr 为
  {"code", "message", "rid"}。

用法示例：
  python3 scripts/shuge_ctl.py status
  python3 scripts/shuge_ctl.py search --q "小说" --tag "连载" --human
  python3 scripts/shuge_ctl.py tag --book-id <id> --tags "标签1,标签2"
  python3 scripts/shuge_ctl.py undo
"""
import argparse
import http.client
import json
import os
import sys

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18801
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
READ_COMMANDS = ("status", "search", "book", "shelves", "stats", "notes", "continue")
WRITE_COMMANDS = ("tag", "untag", "status-set", "shelf-add", "shelf-remove",
                  "bookmark-add", "note-add", "shelf-create", "undo")


def _script_dir():
    return os.path.dirname(os.path.abspath(__file__))


def _default_data_dir():
    env = os.environ.get("SHUGE_DATA_DIR", "").strip()
    if env:
        return env
    return os.path.join(_script_dir(), "..", "data")


def _read_token(args):
    tok = (args.token or os.environ.get("SHUGE_ASSISTANT_TOKEN", "") or "").strip()
    if tok:
        return tok
    try:
        p = os.path.join(os.path.abspath(args.data_dir), "assistant_token")
        with open(p, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def _split_ids(raw):
    if not raw:
        return []
    return [x.strip() for x in str(raw).split(",") if x.strip()]


def _http_call(host, port, token, method, path, body=None, timeout=10):
    headers = {"Accept": "application/json"}
    if token:
        headers["X-Assistant-Token"] = token
    payload = None
    if body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", "replace")
    except OSError as e:
        # 不回显主机/路径等敏感细节，只给通用人话码
        return 0, {"code": "SH-NET-001", "message": "连不上星流书阁本机服务（服务未启动或端口不对）", "rid": ""}
    finally:
        try:
            conn.close()
        except Exception:
            pass
    try:
        data = json.loads(raw)
    except Exception:
        data = {"code": "SH-SYSTEM-001", "message": raw[:160] or "服务返回了无法识别的内容", "rid": ""}
    if not isinstance(data, dict):
        data = {"code": "SH-SYSTEM-001", "message": "服务返回了无法识别的内容", "rid": ""}
    return resp.status, data


def _err(code, message, rid=""):
    return {"code": code or "SH-SYSTEM-001", "message": message, "rid": rid or ""}


def _build_body(args, command):
    body = {}
    ids = _split_ids(args.book_ids) if args.book_ids else ([args.book_id] if args.book_id else [])
    if command in ("tag", "untag"):
        body["tags"] = _split_ids(args.tags)
        if ids:
            body["book_ids"] = ids
        elif args.book_id:
            body["book_id"] = args.book_id
    elif command == "status-set":
        body["status"] = args.status
        if ids:
            body["book_ids"] = ids
        elif args.book_id:
            body["book_id"] = args.book_id
    elif command in ("shelf-add", "shelf-remove"):
        body["shelf_id"] = args.shelf_id
        if ids:
            body["book_ids"] = ids
        elif args.book_id:
            body["book_id"] = args.book_id
    elif command == "bookmark-add":
        body["book_id"] = args.book_id
        body["chapter"] = args.chapter or 0
        body["pct"] = args.pct or 0.0
        body["snippet"] = args.snippet or ""
        body["note"] = args.note or ""
    elif command == "note-add":
        body["book_id"] = args.book_id
        body["quote"] = args.quote or ""
        body["note"] = args.note or ""
        body["color"] = args.color or "yellow"
        body["chapter"] = args.chapter or 0
        body["pct"] = args.pct or 0.0
    elif command == "shelf-create":
        body["name"] = args.name or ""
    return body


def _query_get(args, command):
    if command == "search":
        q = []
        if args.q:
            q.append(("q", args.q))
        if args.tag:
            q.append(("tag", args.tag))
        if args.status:
            q.append(("status", args.status))
        if args.author:
            q.append(("author", args.author))
        if args.limit:
            q.append(("limit", str(args.limit)))
        return q
    if command == "notes" and args.q:
        return [("q", args.q)]
    return []


def _human(command, data):
    d = data.get("data", data)
    if command == "status":
        return "星流书阁运行中：版本 %s，书库就绪 %s，共 %d 本；模式：%s" % (
            d.get("version", "?"), "是" if d.get("lib_ready") else "否",
            int(d.get("total") or 0), "只读" if d.get("read_only") else "可写")
    if command in ("search", "continue"):
        items = d.get("items") or []
        lines = ["共 %d 本：" % int(d.get("total") or len(items))]
        for b in items[:20]:
            lines.append("· [%s] %s — %s（%s）" % (b.get("id", ""), b.get("title") or b.get("name") or "未命名",
                         b.get("author") or "佚名", b.get("status") or "unread"))
        return "\n".join(lines)
    if command == "book":
        b = d.get("book") or {}
        return "《%s》作者：%s｜状态：%s｜标签：%s" % (
            b.get("title") or b.get("name") or "未命名", b.get("author") or "佚名",
            b.get("status") or "unread", "、".join(b.get("tags") or []))
    if command == "shelves":
        items = d.get("items") or []
        lines = ["共 %d 个书架：" % len(items)]
        for s in items:
            lines.append("· #%s %s（%d 本）" % (s.get("id"), s.get("name"), int(s.get("count") or 0)))
        return "\n".join(lines)
    if command == "stats":
        return "阅读统计：" + json.dumps(d, ensure_ascii=False)
    if command == "notes":
        items = d.get("items") or []
        lines = ["共 %d 条批注/笔记：" % len(items)]
        for n in items[:20]:
            lines.append("· 《%s》%s：%s" % (n.get("book_title") or "未命名", n.get("quote") or "", n.get("note") or ""))
        return "\n".join(lines)
    if data.get("ok"):
        return "操作成功：应用 %s 项，可撤销（undo）。" % int(data.get("applied") or 0)
    return json.dumps(data, ensure_ascii=False)


def main(argv=None):
    ap = argparse.ArgumentParser(description="星流书阁本机豆包控制 CLI（仅回环）")
    ap.add_argument("command", choices=READ_COMMANDS + WRITE_COMMANDS)
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=int(os.environ.get("SHUGE_PORT", "") or DEFAULT_PORT))
    ap.add_argument("--data-dir", default=_default_data_dir())
    ap.add_argument("--token", default="")
    ap.add_argument("--human", action="store_true", help="输出中文摘要")
    ap.add_argument("--q", default="")
    ap.add_argument("--tag", default="")
    ap.add_argument("--status", default="")
    ap.add_argument("--author", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--book-id", default="")
    ap.add_argument("--book-ids", default="")
    ap.add_argument("--tags", default="")
    ap.add_argument("--shelf-id", type=int, default=0)
    ap.add_argument("--name", default="")
    ap.add_argument("--color", default="")
    ap.add_argument("--chapter", type=int, default=0)
    ap.add_argument("--pct", type=float, default=0.0)
    ap.add_argument("--snippet", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--quote", default="")
    args = ap.parse_args(argv)

    host = (args.host or "").strip().lower().strip("[]")
    if host not in _LOOPBACK:
        sys.stderr.write(json.dumps(_err("SH-AI-002", "该 CLI 只允许连接本机回环地址（127.0.0.1/localhost/::1）"), ensure_ascii=False) + "\n")
        return 2
    port = args.port or DEFAULT_PORT
    token = _read_token(args)

    command = args.command
    if command in READ_COMMANDS:
        path = {
            "status": "/api/assistant/status", "search": "/api/assistant/search",
            "book": "/api/assistant/book/%s" % args.book_id,
            "shelves": "/api/assistant/shelves", "stats": "/api/assistant/stats",
            "notes": "/api/assistant/notes", "continue": "/api/assistant/continue",
        }[command]
        if command == "book" and not args.book_id:
            sys.stderr.write(json.dumps(_err("SH-AI-007", "缺少 --book-id"), ensure_ascii=False) + "\n")
            return 2
        q = _query_get(args, command)
        if q:
            from urllib.parse import urlencode
            path = path + "?" + urlencode(q)
        st, data = _http_call(host, port, token, "GET", path)
    else:
        path = {
            "tag": "/api/assistant/tag", "untag": "/api/assistant/untag",
            "status-set": "/api/assistant/status-set", "shelf-add": "/api/assistant/shelf-add",
            "shelf-remove": "/api/assistant/shelf-remove", "bookmark-add": "/api/assistant/bookmark-add",
            "note-add": "/api/assistant/note-add", "shelf-create": "/api/assistant/shelf-create",
            "undo": "/api/assistant/undo",
        }[command]
        body = _build_body(args, command)
        if command != "shelf-create" and command != "undo" and not body.get("book_id") and not body.get("book_ids"):
            sys.stderr.write(json.dumps(_err("SH-AI-007", "缺少书籍标识 --book-id / --book-ids"), ensure_ascii=False) + "\n")
            return 2
        st, data = _http_call(host, port, token, "POST", path, body=body)

    if st >= 400 or data.get("code"):
        err = _err(data.get("code"), data.get("message") or "操作失败", data.get("rid"))
        sys.stderr.write(json.dumps(err, ensure_ascii=False) + "\n")
        return 1 if st else 3

    out = {"ok": True, "command": command, "data": data}
    if args.human:
        print(_human(command, out))
    else:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
