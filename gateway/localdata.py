"""本地榜单文件查询：读用户从蝉妈妈导出的 CSV / Excel。

放文件的位置：工作台\\data\\hits\\*.csv 或 *.xlsx
不爬虫、不登录，只读本地文件。
"""

from __future__ import annotations

import csv
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
DATA_DIR = WORKSPACE / "data" / "hits"

# 列名模糊匹配（蝉妈妈导出表头版本多）
ALIASES = {
    "title": ["商品名称", "商品标题", "商品名", "标题", "名称", "视频标题", "文案", "desc", "title", "content"],
    "category": ["类目", "分类", "品类", "一级类目", "行业", "关键词", "source_keyword", "keyword"],
    "sales": ["销量", "近30天销量", "成交件数", "月销量", "预估销量"],
    "gmv": ["GMV", "销售额", "成交额", "预估GMV", "成交金额"],
    "price": ["价格", "单价", "售价"],
    "date": ["日期", "统计日期", "时间", "数据日期", "发布时间", "create_time", "publish_time", "time"],
    "url": ["链接", "商品链接", "视频链接", "详情链接", "抖音链接", "url", "aweme_url", "note_url", "share_url"],
    "aweme_id": ["aweme_id", "awemeid", "note_id", "noteid", "vid", "视频id"],
    "digg": ["liked_count", "digg_count", "点赞", "点赞数", "like_count", "likes"],
}

_UNIT = {"万": 1e4, "w": 1e4, "W": 1e4, "亿": 1e8, "k": 1e3, "K": 1e3}


def _pick(row: dict, key: str) -> str:
    for alias in ALIASES[key]:
        for col, val in row.items():
            if col and alias.lower() in str(col).lower():
                return str(val or "").strip()
    return ""


def to_number(text: str) -> float:
    """'5w~10w' / '1.2万' / '¥39.9' / '8,800' -> 数值（区间取中值）。"""
    if not text:
        return 0.0
    s = str(text).replace(",", "").replace("¥", "").replace("￥", "").strip()
    parts = [p for p in re.split(r"[~\-—至]", s) if p.strip()]
    vals = []
    for p in parts:
        m = re.search(r"(\d+(?:\.\d+)?)\s*([万wW亿kK]?)", p)
        if m:
            vals.append(float(m.group(1)) * _UNIT.get(m.group(2), 1))
    return sum(vals) / len(vals) if vals else 0.0


def _parse_date(text: str) -> date | None:
    s = (text or "").strip().split(" ")[0].split("T")[0]
    if not s:
        return None
    # 时间戳（MediaCrawler 的 create_time 常是秒级）
    if s.isdigit() and len(s) >= 10:
        try:
            return datetime.fromtimestamp(int(s)).date()
        except ValueError:
            return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    m = re.search(r"(\d{1,2})月(\d{1,2})日", s)
    if m:
        try:
            return date(date.today().year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    return None


def _read_json(path: Path) -> list[dict]:
    """读 MediaCrawler 之类的导出：可能是 list，也可能包一层 {"data": [...]}。"""
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            raw = json.loads(path.read_text(encoding=enc))
            break
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        except Exception:  # noqa: BLE001
            return []
    else:
        return []

    if isinstance(raw, dict):
        for key in ("data", "items", "results", "list", "aweme_list"):
            if isinstance(raw.get(key), list):
                raw = raw[key]
                break
        else:
            raw = [raw]
    if not isinstance(raw, list):
        return []
    return [x for x in raw if isinstance(x, dict)]


def _read_csv(path: Path) -> list[dict]:
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            with path.open("r", encoding=enc, newline="") as f:
                return list(csv.DictReader(f))
        except (UnicodeDecodeError, LookupError):
            continue
        except Exception:  # noqa: BLE001
            return []
    return []


def _read_xlsx(path: Path) -> list[dict]:
    try:
        from openpyxl import load_workbook  # type: ignore
    except Exception:  # noqa: BLE001
        return []
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        head = [str(c or "").strip() for c in rows[0]]
        out = []
        for r in rows[1:]:
            if not any(r):
                continue
            out.append({head[i]: ("" if v is None else str(v)) for i, v in enumerate(r) if i < len(head)})
        return out
    except Exception:  # noqa: BLE001
        return []


def files() -> list[Path]:
    if not DATA_DIR.exists():
        return []
    return sorted([p for p in DATA_DIR.iterdir()
                   if p.suffix.lower() in {".csv", ".xlsx", ".xls", ".json"}])


def _rows_of(p: Path) -> list[dict]:
    suf = p.suffix.lower()
    if suf == ".csv":
        return _read_csv(p)
    if suf == ".json":
        return _read_json(p)
    return _read_xlsx(p)


def status() -> dict:
    fs = files()
    rows = 0
    for p in fs:
        rows += len(_rows_of(p))
    return {"dir": str(DATA_DIR), "files": len(fs), "rows": rows}


def query(category: str = "", days: int = 30, limit: int = 10) -> dict:
    fs = files()
    if not fs:
        return {
            "ok": False,
            "error": "还没有榜单数据",
            "hint": (f"把蝉妈妈导出的 CSV/Excel 放到：{DATA_DIR}\n"
                     "或者在 .env 里配 BAOKUAN_DB 指向你的 baokuan.db"),
            "dir": str(DATA_DIR),
            "items": [],
        }

    cutoff = date.today() - timedelta(days=max(1, int(days or 30)))
    kw = (category or "").strip().lower()
    items: list[dict] = []

    for p in fs:
        rows = _rows_of(p)
        for row in rows:
            title = _pick(row, "title")
            if not title:
                continue
            cat = _pick(row, "category")
            if kw and kw not in (title + " " + cat).lower():
                continue
            d = _parse_date(_pick(row, "date"))
            if d and d < cutoff:
                continue

            url = _pick(row, "url")
            if not url:
                aid = _pick(row, "aweme_id")
                if aid:
                    url = f"https://www.douyin.com/video/{aid}"

            items.append({
                "title": title[:60],
                "category": cat[:20],
                "url": url[:300],
                "sales": to_number(_pick(row, "sales")),
                "gmv": to_number(_pick(row, "gmv")),
                "digg": to_number(_pick(row, "digg")),
                "date": d.isoformat() if d else "",
                "source": p.name,
            })

    items.sort(key=lambda x: (x["gmv"], x["sales"], x.get("digg", 0)), reverse=True)
    items = items[:max(1, int(limit or 10))]
    return {
        "ok": True,
        "count": len(items),
        "category": category,
        "days": days,
        "files": len(fs),
        "items": items,
        "note": "来自你导入的蝉妈妈导出表，未做任何抓取" if items else "没匹配到，检查品类关键词或日期范围",
    }
