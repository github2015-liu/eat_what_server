#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import sqlite3
import traceback
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
WEB_INDEX = BASE_DIR / "web" / "index.html"
DB_PATH = DATA_DIR / "shops.db"
DEFAULT_IMPORT_PATH = Path(r"D:\full_stack\capture-eat-data\exports\shops.jsonl")
HOST = "127.0.0.1"
PORT = 8090

ARRAY_FIELDS = [
    "categories", "cuisine_tags", "signature_dishes", "promotions",
    "menu_items", "raw_snapshot_paths", "text_sample",
]
OBJECT_FIELDS = ["candidates", "ext"]
FLOAT_FIELDS = {
    "rating", "avg_price", "min_order_amount", "delivery_fee",
    "packaging_fee", "longitude", "latitude",
}
INT_FIELDS = {"schema_version", "review_count", "monthly_sales_count", "text_count", "snapshot_count"}


def now_iso() -> str:
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def as_float(value):
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def as_int(value):
    if value in (None, ""):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}
    return False


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, list) else [parsed]
        except json.JSONDecodeError:
            return [item.strip() for item in text.replace("，", ",").split(",") if item.strip()]
    return [value]


def as_dict(value):
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except json.JSONDecodeError:
            return {"raw": value}
    return {"value": value}


def normalize_menu_item(item):
    if item is None:
        return {}
    if not isinstance(item, dict):
        item = {"name": str(item)}
    normalized = dict(item)
    for key in ("name", "category", "description", "raw", "monthly_sales_text"):
        if key in normalized and normalized[key] is not None:
            normalized[key] = str(normalized[key]).strip()
    for key in ("current_price", "price", "original_price"):
        normalized[key] = as_float(normalized.get(key))
    if normalized.get("current_price") is None and normalized.get("price") is not None:
        normalized["current_price"] = normalized["price"]
    if normalized.get("price") is None and normalized.get("current_price") is not None:
        normalized["price"] = normalized["current_price"]
    normalized["monthly_sales_count"] = as_int(normalized.get("monthly_sales_count"))
    normalized["is_signature"] = as_bool(normalized.get("is_signature"))
    return normalized


def make_record_id(record: dict) -> str:
    stable = record.get("platform_shop_id") or record.get("fingerprint")
    if stable:
        token = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in str(stable))
        return f"{record.get('platform') or 'manual'}_{token}"
    seed = "|".join(str(record.get(key) or "") for key in ["platform", "shop_name", "address", "captured_at"])
    return f"{record.get('platform') or 'manual'}_{hashlib.sha1(seed.encode('utf-8')).hexdigest()[:12]}"


def normalize(record: dict | None, existing: dict | None = None) -> dict:
    merged = dict(existing or {})
    if record:
        for key, value in record.items():
            if key not in {"id", "_db"} and not key.startswith("_"):
                merged[key] = value
    merged["platform"] = (merged.get("platform") or "manual").strip() or "manual"
    merged["shop_name"] = (merged.get("shop_name") or "").strip()
    for field in FLOAT_FIELDS:
        merged[field] = as_float(merged.get(field))
    for field in INT_FIELDS:
        merged[field] = as_int(merged.get(field))
    for field in ARRAY_FIELDS:
        merged[field] = as_list(merged.get(field))
    for field in OBJECT_FIELDS:
        merged[field] = as_dict(merged.get(field))
    merged["schema_version"] = merged.get("schema_version") or 1
    merged["menu_items"] = [normalize_menu_item(item) for item in merged.get("menu_items", [])]
    merged["is_deleted"] = as_bool(merged.get("is_deleted"))
    merged["captured_at"] = merged.get("captured_at") or now_iso()
    merged["last_seen_at"] = merged.get("last_seen_at") or merged["captured_at"]
    merged["record_id"] = (merged.get("record_id") or "").strip() or make_record_id(merged)
    return merged


def empty_record() -> dict:
    return normalize({
        "platform": "manual",
        "shop_name": "",
        "upload_status": "draft",
        "categories": [],
        "cuisine_tags": [],
        "signature_dishes": [],
        "promotions": [],
        "menu_items": [],
        "raw_snapshot_paths": [],
        "text_sample": [],
        "candidates": {},
        "ext": {},
        "notice": "",
        "business_hours": "",
        "is_deleted": False,
    })


def conn() -> sqlite3.Connection:
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    return db


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with conn() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS shops (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_id TEXT UNIQUE,
                platform TEXT,
                platform_shop_id TEXT,
                shop_name TEXT,
                brand_name TEXT,
                branch_name TEXT,
                address TEXT,
                city TEXT,
                district TEXT,
                business_hours TEXT,
                notice TEXT,
                phone TEXT,
                rating REAL,
                avg_price REAL,
                monthly_sales_text TEXT,
                delivery_time_text TEXT,
                menu_item_count INTEGER NOT NULL DEFAULT 0,
                category_count INTEGER NOT NULL DEFAULT 0,
                signature_dish_count INTEGER NOT NULL DEFAULT 0,
                is_deleted INTEGER NOT NULL DEFAULT 0,
                raw_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        db.commit()

def summary_payload(record: dict) -> dict:
    return {
        "record_id": record.get("record_id"),
        "platform": record.get("platform"),
        "platform_shop_id": record.get("platform_shop_id"),
        "shop_name": record.get("shop_name") or "",
        "brand_name": record.get("brand_name"),
        "branch_name": record.get("branch_name"),
        "address": record.get("address"),
        "city": record.get("city"),
        "district": record.get("district"),
        "business_hours": record.get("business_hours"),
        "notice": record.get("notice"),
        "phone": record.get("phone"),
        "rating": record.get("rating"),
        "avg_price": record.get("avg_price"),
        "monthly_sales_text": record.get("monthly_sales_text"),
        "delivery_time_text": record.get("delivery_time_text"),
        "menu_item_count": len(record.get("menu_items", [])),
        "category_count": len(record.get("categories", [])),
        "signature_dish_count": len(record.get("signature_dishes", [])),
        "is_deleted": 1 if record.get("is_deleted") else 0,
        "raw_json": json.dumps(record, ensure_ascii=False),
        "updated_at": now_iso(),
    }


def save_record(db: sqlite3.Connection, record: dict, shop_id: int | None = None) -> int:
    record = normalize(record)
    payload = summary_payload(record)
    if shop_id is None:
        existing = db.execute("SELECT id FROM shops WHERE record_id = ?", (record["record_id"],)).fetchone()
        if existing:
            shop_id = int(existing["id"])
        else:
            cols = list(payload.keys())
            marks = ", ".join("?" for _ in cols)
            cur = db.execute(
                f"INSERT INTO shops ({', '.join(cols)}) VALUES ({marks})",
                [payload[col] for col in cols],
            )
            db.commit()
            return int(cur.lastrowid)
    sets = ", ".join(f"{col} = ?" for col in payload)
    db.execute(f"UPDATE shops SET {sets} WHERE id = ?", [payload[col] for col in payload] + [shop_id])
    db.commit()
    return int(shop_id)


def get_shop(db: sqlite3.Connection, shop_id: int) -> dict | None:
    row = db.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone()
    if not row:
        return None
    item = normalize(json.loads(row["raw_json"] or "{}"))
    item["id"] = row["id"]
    item["_db"] = {"created_at": row["created_at"], "updated_at": row["updated_at"]}
    return item


def list_shops(db: sqlite3.Connection, query: str = "") -> list[dict]:
    sql = """
        SELECT id, record_id, platform, shop_name, brand_name, address, city, district,
               business_hours, rating, avg_price, monthly_sales_text, delivery_time_text,
               menu_item_count, category_count, signature_dish_count, is_deleted, updated_at
        FROM shops
    """
    params = []
    if query:
        like = f"%{query}%"
        sql += " WHERE shop_name LIKE ? OR brand_name LIKE ? OR address LIKE ? OR platform LIKE ? OR record_id LIKE ?"
        params.extend([like, like, like, like, like])
    sql += " ORDER BY updated_at DESC, id DESC"
    rows = db.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def count_shops(db: sqlite3.Connection) -> int:
    return int(db.execute("SELECT COUNT(*) FROM shops").fetchone()[0])


def import_jsonl(path: Path) -> dict:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"找不到导入文件: {path}")
    created = 0
    updated = 0
    imported = 0
    with conn() as db, path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            record = normalize(json.loads(line))
            existing = db.execute("SELECT id FROM shops WHERE record_id = ?", (record["record_id"],)).fetchone()
            save_record(db, record, int(existing["id"]) if existing else None)
            updated += 1 if existing else 0
            created += 0 if existing else 1
            imported += 1
    return {"path": str(path), "imported": imported, "created": created, "updated": updated}


class Handler(BaseHTTPRequestHandler):
    server_version = "EatWhatAdmin/1.0"

    def log_message(self, fmt, *args):
        return

    def send_json(self, data, status=HTTPStatus.OK):
        body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path, content_type: str):
        if not path.exists():
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return
        body = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self) -> dict:
        size = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(size) if size else b""
        return json.loads(raw.decode("utf-8")) if raw else {}

    def fail(self, exc: Exception):
        self.send_json({"ok": False, "error": str(exc), "traceback": traceback.format_exc(limit=3)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_GET(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/":
                self.send_file(WEB_INDEX, "text/html; charset=utf-8")
                return
            if parsed.path == "/api/shops":
                query = parse_qs(parsed.query).get("q", [""])[0].strip()
                with conn() as db:
                    self.send_json({"ok": True, "total": count_shops(db), "items": list_shops(db, query)})
                return
            if parsed.path.startswith("/api/shops/"):
                with conn() as db:
                    item = get_shop(db, int(parsed.path.rsplit("/", 1)[-1]))
                if not item:
                    self.send_json({"ok": False, "error": "店铺不存在"}, HTTPStatus.NOT_FOUND)
                    return
                self.send_json({"ok": True, "item": item})
                return
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
        except Exception as exc:
            self.fail(exc)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path == "/api/shops":
                with conn() as db:
                    shop_id = save_record(db, empty_record())
                    self.send_json({"ok": True, "item": get_shop(db, shop_id)}, HTTPStatus.CREATED)
                return
            if parsed.path == "/api/import-jsonl":
                payload = self.read_body()
                result = import_jsonl(payload.get("path") or DEFAULT_IMPORT_PATH)
                with conn() as db:
                    result["total"] = count_shops(db)
                self.send_json({"ok": True, **result})
                return
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
        except Exception as exc:
            self.fail(exc)

    def do_PUT(self):
        parsed = urlparse(self.path)
        try:
            if not parsed.path.startswith("/api/shops/"):
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
                return
            shop_id = int(parsed.path.rsplit("/", 1)[-1])
            payload = self.read_body()
            with conn() as db:
                current = get_shop(db, shop_id)
                if not current:
                    self.send_json({"ok": False, "error": "店铺不存在"}, HTTPStatus.NOT_FOUND)
                    return
                saved_id = save_record(db, normalize(payload, current), shop_id)
                self.send_json({"ok": True, "item": get_shop(db, saved_id)})
        except Exception as exc:
            self.fail(exc)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        try:
            if not parsed.path.startswith("/api/shops/"):
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
                return
            shop_id = int(parsed.path.rsplit("/", 1)[-1])
            with conn() as db:
                db.execute("DELETE FROM shops WHERE id = ?", (shop_id,))
                db.commit()
                total = count_shops(db)
            self.send_json({"ok": True, "deleted_id": shop_id, "total": total})
        except Exception as exc:
            self.fail(exc)


def bootstrap_import() -> None:
    with conn() as db:
        if count_shops(db) == 0 and DEFAULT_IMPORT_PATH.exists():
            result = import_jsonl(DEFAULT_IMPORT_PATH)
            print(f"[bootstrap] imported {result['imported']} shops")


def main() -> None:
    init_db()
    bootstrap_import()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Eat What Admin running at http://{HOST}:{PORT}")
    print(f"Database: {DB_PATH}")
    server.serve_forever()


if __name__ == "__main__":
    main()
