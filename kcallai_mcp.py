#!/usr/bin/env python3
"""Kurage 通話AI分析（kcallai）— MCP サーバー（stdio・読むだけ・2026-12-05）。

Claude Code / Claude Desktop / Codex などの AI から、kcallai が判定した電話の記録を読む。
  - callai_summary    … 直近7日（と前の7日）の成約・失注・成約率、失注の理由、指摘（言えていないこと・担当者の抜け・金額トラブルの兆し）
  - callai_calls      … 電話の一覧（日時・相手・担当・用件・結果・理由・言えていないこと）。結果・担当で絞れる
  - callai_call       … 電話1件の判定と、決め手になった言葉、音声テキスト
  - callai_callbacks  … 折り返しが確認できない不在着信・留守電
データベース（設定の db）を読み取り専用で開くだけで、取り込み・判定・通知・設定の変更をする口は無い。
呼び出しは outputs/mcp_log.jsonl に残す。

kcallai を置いたサーバーで動かす（データベースは社外に出ない）。登録（Claude Code・同じサーバーで使うとき）:
  claude mcp add kcallai -e KCALLAI_CONFIG=/path/to/kcallai.json -- python3 /path/to/kcallai/kcallai_mcp.py
手元の PC から使うときは ssh 越しに: claude mcp add kcallai -- ssh <サーバー> python3 /path/to/kcallai/kcallai_mcp.py
AI の名前を記録に残すとき: -e KCALLAI_AGENT=Claude
プロトコル: MCP stdio transport（JSON-RPC 2.0・1行1メッセージ）。
"""
import datetime as dt
import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from kcallai import db, rules  # noqa: E402
from kcallai.config import Config  # noqa: E402
from kcallai.util import parse_date, today_jst, ymd  # noqa: E402

AGENT = os.environ.get("KCALLAI_AGENT", "AI")[:60]
CFG = Config(os.environ.get("KCALLAI_CONFIG") or os.path.join(ROOT, "kcallai.json"))
MISS_KEYS = ("名乗り", "料金の目安", "到着の時刻", "用件の確認", "お名前", "住所")


def _ro_connect(path):
    """読み取り専用で開く（スキーマの作成も含めて、何も書かない）"""
    if not os.path.exists(path):
        raise ValueError(f"データベースがありません: {path}（python3 -m kcallai run を先に）")
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    con.row_factory = sqlite3.Row
    return con


db.connect = _ro_connect   # rules.load_calls などは db.connect を使うので、読み取り専用に差し替える


def _end(a):
    if a.get("date"):
        return parse_date(str(a["date"]))
    calls = rules.load_calls(CFG)
    y = today_jst() - dt.timedelta(days=1)
    if not calls:
        return y
    return min(parse_date(max((c["started_at"] or "")[:10] for c in calls)), y)


def _row(r, transcript=False):
    o = {"id": r["id"], "at": (r["started_at"] or "").replace("T", " ")[:16], "direction": r.get("direction"), "action": r.get("action"),
         "caller": r.get("caller_name") or r.get("caller_number"), "staff": r.get("staff"), "duration_sec": r.get("duration_sec"),
         "category": r.get("category"), "outcome": r.get("outcome"), "reasons": r.get("reasons") or [],
         "not_said": [k for k, v in (r.get("checks") or {}).items() if v is False and k in MISS_KEYS]}
    if transcript:
        o.update(caller_number=r.get("caller_number"), checks=r.get("checks"), evidence=r.get("evidence"), flags=r.get("flags"),
                 summary=r.get("summary"), transcript=r.get("transcript"))
    return o


def summary(a):
    s, findings = rules.summarize(CFG, _end(a))
    return {"date": s["date"], "from": s["d_from"], "days": s["days"], "sample_data": bool(s.get("sample") or CFG.sample),
            "latest_day": s["day"], "current": s["cur"], "previous": s["prev"], "lost_reasons": s["reasons"], "categories": s["categories"],
            "visits": s["visits"], "callbacks_unconfirmed": len(s["callbacks"]),
            "findings": [{"severity": f["severity"], "title": f["title"], "detail": f["detail"], "suggestion": f.get("suggestion"),
                          "example_ids": (f.get("items") or [])[:5]} for f in findings],
            "note": "数字は通知メールと現場の録音の文字起こしから、決まった言葉で数えたもの（生成AIは使っていない）。"}


def calls(a):
    days = max(1, min(int(a.get("days") or 7), 90))
    end = today_jst()
    rows = rules.load_calls(CFG, ymd(end - dt.timedelta(days=days)), ymd(end))
    oc, st = a.get("outcome") or "", a.get("staff") or ""
    if oc == "失注・検討":
        rows = [r for r in rows if r["outcome"] in ("失注", "検討")]
    elif oc:
        rows = [r for r in rows if r["outcome"] == oc]
    if st:
        rows = [r for r in rows if r.get("staff") == st]
    limit = max(1, min(int(a.get("limit") or 50), 200))
    return {"days": days, "count": len(rows), "calls": [_row(r) for r in reversed(rows)][:limit]}


def call(a):
    i = str(a.get("id") or "")
    r = next((x for x in rules.load_calls(CFG) if i in (x["id"], x.get("merged"))), None)
    if not r:
        raise ValueError("その id の電話はありません（callai_calls の id）")
    return _row(r, transcript=True)


def callbacks(a):
    s, _ = rules.summarize(CFG, _end(a))
    return {"date": s["date"], "callbacks": s["callbacks"],
            "note": "不在・留守電のあと、同じ番号と話した記録が無いもの。通知メールは着信だけなので、こちらから掛けた折り返しは見えない。"}


S = lambda d: {"type": "string", "description": d}
DATE = S("この日までの直近7日（YYYY-MM-DD・省略で最新）")
TOOLS = [
    {"name": "callai_summary", "description": "直近7日と前の7日の、着信・成約・失注・検討・成約率、失注・検討の理由、用件の内訳、現場の会話、指摘（言えていないこと・担当者の抜け・金額トラブルの兆し）。",
     "inputSchema": {"type": "object", "properties": {"date": DATE}}},
    {"name": "callai_calls", "description": "電話の一覧（新しい順）。日時・相手・担当・用件・結果・失注の理由・言えていないこと（名乗り・料金の目安・到着の時刻など）。",
     "inputSchema": {"type": "object", "properties": {"days": {"type": "integer", "description": "何日前まで（既定7・最大90）"},
                                                     "outcome": S("成約・失注・検討・失注・検討・不明・不在・留守電・営業電話・対象外で絞る"),
                                                     "staff": S("担当者の名前で絞る"), "limit": {"type": "integer", "description": "件数（既定50・最大200）"}}}},
    {"name": "callai_call", "description": "電話1件の判定（用件・結果・理由・応対の確認）と、判定の決め手になった言葉、音声テキスト。",
     "inputSchema": {"type": "object", "properties": {"id": S("電話の id（callai_calls の id）")}, "required": ["id"]}},
    {"name": "callai_callbacks", "description": "折り返しが確認できない不在着信・留守電（日時・相手・番号・留守電の文）。",
     "inputSchema": {"type": "object", "properties": {"date": DATE}}},
]
FN = {"callai_summary": summary, "callai_calls": calls, "callai_call": call, "callai_callbacks": callbacks}


def log(name, args):
    try:
        os.makedirs(CFG.outputs, exist_ok=True)
        with open(os.path.join(CFG.outputs, "mcp_log.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="seconds"), "agent": AGENT, "tool": name,
                                 "args": {k: str(v)[:40] for k, v in args.items()}}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            m = json.loads(line)
        except ValueError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            continue
        mid, method = m.get("id"), m.get("method", "")
        if mid is None:
            continue
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": (m.get("params") or {}).get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                "serverInfo": {"name": "kcallai", "version": "1.0.0"},
                "instructions": "Kurage 通話AI分析（電話の文字起こしから成約・失注・応対の抜けを判定）の記録を読むだけの窓口です。失注の理由や、言えていないことが多い担当者を読んで、電話での言い方や朝礼で伝えることを考えるのに使います。取り込み・判定・通知・設定の変更はできません。"}})
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            p = m.get("params") or {}
            name, args = p.get("name", ""), p.get("arguments") or {}
            if name not in FN:
                send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": f"この道具は使えません: {name}"}], "isError": True}})
                continue
            log(name, args)
            try:
                text, err = json.dumps(FN[name](args), ensure_ascii=False, indent=1, default=str), False
            except (ValueError, KeyError, OSError, sqlite3.Error) as e:
                text, err = str(e), True
            send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}], "isError": err}})
        else:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}})


if __name__ == "__main__":
    main()
