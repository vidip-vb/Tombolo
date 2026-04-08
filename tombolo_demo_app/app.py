from __future__ import annotations

import base64
import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from flask import Flask, Response, flash, g, make_response, redirect, render_template, request, url_for
try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None
    dict_row = None


APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "analytics.db"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USE_POSTGRES = DATABASE_URL.startswith("postgres://") or DATABASE_URL.startswith("postgresql://")
ALLOWED_UPLOAD_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_UPLOAD_BYTES = 4 * 1024 * 1024


DEFAULT_DEALS: list[dict[str, Any]] = [
    {
        "id": "toilet_roll",
        "name": "Gentille Quilted Toilet Roll",
        "quantity_label": "4 pack, 3-ply",
        "price": 0.99,
        "amazon_price": 1.38,
        "asda_price": 2.20,
        "threshold_total": 600,
        "threshold_current": 300,  # ~50% pre-filled from Robeson Hall
        "time_limit_days": 7,
        "eta_days": "3-5 days after deal closes",
        "image_url": "/static/photos/toilet_roll.png",
    },
    {
        "id": "wipes",
        "name": "Elbow Grease Antibacterial Wipes",
        "quantity_label": "80 pack",
        "price": 1.49,
        "amazon_price": 3.95,
        "asda_price": 2.50,
        "threshold_total": 1092,
        "threshold_current": 546,  # ~50% pre-filled from Robeson Hall
        "time_limit_days": 7,
        "eta_days": "3-5 days after deal closes",
        "image_url": "/static/photos/wipes.jpg",
    },
    {
        "id": "adapter",
        "name": "Status UK Visitor Travel Adapter",
        "quantity_label": "Works with EU, US, AU, Middle East & Asia plugs",
        "price": 1.99,
        "amazon_price": 6.99,
        "asda_price": 5.00,
        "threshold_total": 300,
        "threshold_current": 0,  # starts from zero
        "time_limit_days": 7,
        "eta_days": "3-5 days after deal closes",
        "image_url": "/static/photos/adapter.jpg",
    },
    {
        "id": "fairylqd",
        "name": "Fairy Original Washing Up Liquid",
        "brand_name": "Fairy",
        "product_title": "Original Washing Up Liquid",
        "quantity_label": "433ml",
        "price": 0.99,
        "amazon_price": 1.55,
        "asda_price": 1.35,
        "threshold_total": 300,
        "threshold_current": 0,
        "time_limit_days": 7,
        "eta_days": "3-5 days after deal closes",
        "image_url": "/static/photos/fairylqd.png",
    },
    {
        "id": "carexwash",
        "name": "Carex Original Hand Wash",
        "brand_name": "Carex",
        "product_title": "Original Hand Wash",
        "quantity_label": "250ml Dispenser",
        "price": 0.79,
        "amazon_price": 1.25,
        "asda_price": 1.35,
        "threshold_total": 100,
        "threshold_current": 0,
        "time_limit_days": 7,
        "eta_days": "3-5 days after deal closes",
        "image_url": "/static/photos/carexwash.png",
    },
    {
        "id": "kitchenroll",
        "name": "Plenty The Original Kitchen Roll",
        "brand_name": "Plenty",
        "product_title": "The Original Kitchen Roll",
        "quantity_label": "2 pack, 3-ply",
        "price": 1.49,
        "amazon_price": 2.49,
        "asda_price": 2.89,
        "threshold_total": 250,
        "threshold_current": 0,
        "time_limit_days": 7,
        "eta_days": "3-5 days after deal closes",
        "image_url": "/static/photos/kitchenroll.png",
    },
]


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "demo-only-change-me"
    app.logger.info("DB mode: %s", "postgres" if USE_POSTGRES else "sqlite")

    def slugify(text: str) -> str:
        value = re.sub(r"[^a-z0-9]+", "_", text.strip().lower()).strip("_")
        return value or f"product_{uuid.uuid4().hex[:8]}"

    def clamp_int(value: Any, default: int = 0, *, minimum: int | None = None) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            parsed = default
        if minimum is not None:
            parsed = max(minimum, parsed)
        return parsed

    def clamp_float(value: Any, default: float = 0.0, *, minimum: float | None = None) -> float:
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            parsed = default
        if minimum is not None:
            parsed = max(minimum, parsed)
        return parsed

    def preferred_image_url(value: Any) -> str:
        image_url = str(value or "").strip()
        if not image_url.startswith("/static/photos/"):
            return image_url
        path = Path(image_url)
        if path.suffix.lower() not in {".jpg", ".jpeg"}:
            return image_url
        png_name = f"{path.stem}.png"
        png_path = APP_DIR / "static" / "photos" / png_name
        if png_path.exists():
            return f"/static/photos/{png_name}"
        return image_url

    def image_url_with_version(image_url: str) -> str:
        if not image_url.startswith("/static/photos/"):
            return image_url
        clean_url = image_url.split("?", 1)[0]
        image_path = APP_DIR / clean_url.lstrip("/")
        try:
            version = int(image_path.stat().st_mtime)
        except FileNotFoundError:
            return clean_url
        return f"{clean_url}?v={version}"

    def split_brand_and_name(name: str) -> tuple[str, str]:
        words = [part for part in str(name or "").split() if part]
        if len(words) <= 1:
            return "", str(name or "").strip()
        second_word_stoplist = {
            "the",
            "original",
            "antibacterial",
            "visitor",
            "travel",
            "hand",
            "kitchen",
            "toilet",
            "dish",
            "washing",
            "liquid",
        }
        brand_words = 1
        second = words[1]
        if (second.isupper() or second.istitle()) and second.lower() not in second_word_stoplist:
            brand_words = 2
        brand = " ".join(words[:brand_words]).strip()
        title = " ".join(words[brand_words:]).strip()
        return brand, title or str(name or "").strip()

    def derive_meta_labels(quantity_label: str) -> list[str]:
        raw_parts = re.split(r",|/|·", str(quantity_label or ""))
        parts = [part.strip() for part in raw_parts if part.strip()]
        return parts[:3]

    def derive_unit_price(price: float, quantity_label: str) -> str:
        label = str(quantity_label or "").lower()
        match = re.search(r"(\d+(?:\.\d+)?)\s*(?:pack|pk|count|ct)\b", label)
        if match:
            units = float(match.group(1))
            if units > 0:
                return f"£{price / units:.2f} each"
        match = re.search(r"(\d+(?:\.\d+)?)\s*ml\b", label)
        if match:
            ml = float(match.group(1))
            if ml > 0:
                return f"£{price / (ml / 1000):.2f}/L"
        match = re.search(r"(\d+(?:\.\d+)?)\s*g\b", label)
        if match:
            grams = float(match.group(1))
            if grams > 0:
                return f"£{price / (grams / 100):.2f}/100g"
        return ""

    def deal_display_fields(deal: dict[str, Any], avg_savings_pct: int) -> dict[str, Any]:
        brand = str(deal.get("brand_name") or "").strip()
        title = str(deal.get("product_title") or "").strip()
        if not brand and not title:
            brand, title = split_brand_and_name(str(deal["name"]))
        return {
            "brand": brand,
            "title": title,
            "meta_labels": derive_meta_labels(str(deal["quantity_label"])),
            "unit_price_label": derive_unit_price(float(deal["price"]), str(deal["quantity_label"])),
            "savings_box_text": f"{avg_savings_pct}% off competitors",
        }

    def normalize_deal(raw: dict[str, Any], *, fallback_id: str) -> dict[str, Any]:
        product_id = str(raw.get("id") or fallback_id).strip() or fallback_id
        threshold_total = clamp_int(raw.get("threshold_total"), 1, minimum=1)
        threshold_current = clamp_int(raw.get("threshold_current"), 0, minimum=0)
        threshold_current = min(threshold_current, threshold_total)
        image_zoom = clamp_float(raw.get("image_zoom", raw.get("phone_image_zoom", 1.0)), 1.0, minimum=0.5)
        image_zoom = min(image_zoom, 2.5)
        image_x = clamp_float(raw.get("image_x", raw.get("phone_image_x", 0.0)), 0.0)
        image_y = clamp_float(raw.get("image_y", raw.get("phone_image_y", 0.0)), 0.0)
        return {
            "id": product_id,
            "name": str(raw.get("name") or "Untitled product").strip(),
            "brand_name": str(raw.get("brand_name") or "").strip(),
            "product_title": str(raw.get("product_title") or "").strip(),
            "quantity_label": str(raw.get("quantity_label") or "").strip(),
            "price": clamp_float(raw.get("price"), 0.0, minimum=0.0),
            "amazon_price": clamp_float(raw.get("amazon_price"), 0.0, minimum=0.0),
            "asda_price": clamp_float(raw.get("asda_price"), 0.0, minimum=0.0),
            "threshold_total": threshold_total,
            "threshold_current": threshold_current,
            "time_limit_days": clamp_int(raw.get("time_limit_days"), 7, minimum=1),
            "eta_days": str(raw.get("eta_days") or "").strip(),
            "image_url": preferred_image_url(raw.get("image_url")),
            "image_zoom": image_zoom,
            "image_x": max(-35.0, min(image_x, 35.0)),
            "image_y": max(-35.0, min(image_y, 35.0)),
        }

    def default_deals_payload() -> list[dict[str, Any]]:
        return [normalize_deal(d, fallback_id=str(d["id"])) for d in DEFAULT_DEALS]

    def configured_deal_end_iso() -> str:
        """
        Optional pin for deal window end (survives container restarts if set in env):
        DEAL_END_UTC=2026-03-31T23:59:59+00:00
        """
        raw = os.getenv("DEAL_END_UTC", "").strip()
        if not raw:
            return (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
        try:
            # Validate shape and normalize to ISO text.
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.isoformat()
        except ValueError:
            return (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()

    def init_db() -> None:
        if USE_POSTGRES:
            if psycopg is None:
                raise RuntimeError("DATABASE_URL is set but psycopg is not installed.")
            with psycopg.connect(DATABASE_URL, row_factory=dict_row, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS events (
                            id BIGSERIAL PRIMARY KEY,
                            ts_utc TEXT NOT NULL,
                            session_id TEXT NOT NULL,
                            event TEXT NOT NULL,
                            product_id TEXT,
                            metadata_json TEXT,
                            user_agent TEXT
                        )
                        """
                    )
                    cur.execute(
                        """
                        CREATE TABLE IF NOT EXISTS app_state (
                            key TEXT PRIMARY KEY,
                            value TEXT NOT NULL
                        )
                        """
                    )
                    cur.execute("CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id)")
                    cur.execute("CREATE INDEX IF NOT EXISTS idx_events_event ON events(event)")
                    cur.execute("SELECT value FROM app_state WHERE key = %s", ("deal_end_utc",))
                    existing = cur.fetchone()
                    if existing is None:
                        cur.execute(
                            """
                            INSERT INTO app_state (key, value)
                            VALUES (%s, %s)
                            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                            """,
                            ("deal_end_utc", configured_deal_end_iso()),
                        )
                    cur.execute("SELECT value FROM app_state WHERE key = %s", ("deals_json",))
                    existing_deals = cur.fetchone()
                    if existing_deals is None:
                        cur.execute(
                            """
                            INSERT INTO app_state (key, value)
                            VALUES (%s, %s)
                            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                            """,
                            ("deals_json", json.dumps(default_deals_payload())),
                        )
        else:
            with sqlite3.connect(DB_PATH) as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        ts_utc TEXT NOT NULL,
                        session_id TEXT NOT NULL,
                        event TEXT NOT NULL,
                        product_id TEXT,
                        metadata_json TEXT,
                        user_agent TEXT
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS app_state (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                    """
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_events_event ON events(event)")
                existing = conn.execute("SELECT value FROM app_state WHERE key = ?", ("deal_end_utc",)).fetchone()
                if existing is None:
                    conn.execute(
                        "INSERT OR REPLACE INTO app_state (key, value) VALUES (?, ?)",
                        ("deal_end_utc", configured_deal_end_iso()),
                    )
                existing_deals = conn.execute("SELECT value FROM app_state WHERE key = ?", ("deals_json",)).fetchone()
                if existing_deals is None:
                    conn.execute(
                        "INSERT OR REPLACE INTO app_state (key, value) VALUES (?, ?)",
                        ("deals_json", json.dumps(default_deals_payload())),
                    )
                conn.commit()

    def get_db() -> Any:
        if "db" not in g:
            if USE_POSTGRES:
                if psycopg is None:
                    raise RuntimeError("DATABASE_URL is set but psycopg is not installed.")
                g.db = psycopg.connect(DATABASE_URL, row_factory=dict_row, autocommit=True)
            else:
                g.db = sqlite3.connect(DB_PATH)
                g.db.row_factory = sqlite3.Row
        return g.db

    @app.teardown_appcontext
    def close_db(_: Exception | None) -> None:
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def _q(sql: str) -> str:
        return sql.replace("?", "%s") if USE_POSTGRES else sql

    def db_fetchall(sql: str, params: tuple[Any, ...] = ()) -> list[Any]:
        db = get_db()
        if USE_POSTGRES:
            with db.cursor() as cur:
                cur.execute(_q(sql), params)
                return cur.fetchall()
        return db.execute(_q(sql), params).fetchall()

    def db_fetchone(sql: str, params: tuple[Any, ...] = ()) -> Any:
        db = get_db()
        if USE_POSTGRES:
            with db.cursor() as cur:
                cur.execute(_q(sql), params)
                return cur.fetchone()
        return db.execute(_q(sql), params).fetchone()

    def db_execute(sql: str, params: tuple[Any, ...] = ()) -> None:
        db = get_db()
        if USE_POSTGRES:
            with db.cursor() as cur:
                cur.execute(_q(sql), params)
        else:
            db.execute(_q(sql), params)
            db.commit()

    def log_event(session_id: str, event: str, product_id: str | None = None, metadata: dict[str, Any] | None = None) -> None:
        db_execute(
            """
            INSERT INTO events (ts_utc, session_id, event, product_id, metadata_json, user_agent)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                datetime.now(timezone.utc).isoformat(),
                session_id,
                event,
                product_id,
                json.dumps(metadata or {}),
                request.headers.get("User-Agent", ""),
            ),
        )

    def get_deal_end_iso() -> str:
        row = db_fetchone("SELECT value FROM app_state WHERE key = ?", ("deal_end_utc",))
        if row and row["value"]:
            return str(row["value"])
        # Fallback safety (should not happen after init_db).
        fallback = configured_deal_end_iso()
        if USE_POSTGRES:
            db_execute(
                """
                INSERT INTO app_state (key, value)
                VALUES (?, ?)
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                """,
                ("deal_end_utc", fallback),
            )
        else:
            db_execute("INSERT OR REPLACE INTO app_state (key, value) VALUES (?, ?)", ("deal_end_utc", fallback))
        return fallback

    def get_deals() -> list[dict[str, Any]]:
        row = db_fetchone("SELECT value FROM app_state WHERE key = ?", ("deals_json",))
        if not row or not row["value"]:
            deals = default_deals_payload()
            save_deals(deals)
            return deals

        try:
            parsed = json.loads(str(row["value"]))
        except (TypeError, ValueError, json.JSONDecodeError):
            parsed = []

        if not isinstance(parsed, list) or not parsed:
            deals = default_deals_payload()
            save_deals(deals)
            return deals

        deals: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for idx, item in enumerate(parsed):
            if not isinstance(item, dict):
                continue
            fallback_id = slugify(str(item.get("name") or f"product_{idx + 1}"))
            deal = normalize_deal(item, fallback_id=fallback_id)
            if deal["id"] in seen_ids:
                deal["id"] = slugify(f"{deal['id']}_{idx + 1}")
            seen_ids.add(deal["id"])
            deals.append(deal)

        if not deals:
            deals = default_deals_payload()
            save_deals(deals)
            return deals

        existing_ids = {str(d["id"]) for d in deals}
        missing_defaults = [
            normalize_deal(default_deal, fallback_id=str(default_deal["id"]))
            for default_deal in DEFAULT_DEALS
            if str(default_deal["id"]) not in existing_ids
        ]
        if missing_defaults:
            deals.extend(missing_defaults)
            save_deals(deals)

        return deals

    def save_deals(deals: list[dict[str, Any]]) -> None:
        payload = json.dumps(deals)
        if USE_POSTGRES:
            db_execute(
                """
                INSERT INTO app_state (key, value)
                VALUES (?, ?)
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                """,
                ("deals_json", payload),
            )
        else:
            db_execute("INSERT OR REPLACE INTO app_state (key, value) VALUES (?, ?)", ("deals_json", payload))

    def save_uploaded_image(file_obj: Any) -> str:
        if not file_obj or not getattr(file_obj, "filename", ""):
            return ""
        ext = Path(str(file_obj.filename)).suffix.lower()
        if ext not in ALLOWED_UPLOAD_EXTENSIONS:
            raise ValueError("Please upload a PNG, JPG, JPEG, WEBP, or GIF image.")
        raw = file_obj.read()
        if not raw:
            raise ValueError("The uploaded image was empty.")
        if len(raw) > MAX_UPLOAD_BYTES:
            raise ValueError("Please upload an image smaller than 4 MB.")
        mime_type = getattr(file_obj, "mimetype", "") or ""
        if not mime_type.startswith("image/"):
            mime_type = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".webp": "image/webp",
                ".gif": "image/gif",
            }.get(ext, "application/octet-stream")
        encoded = base64.b64encode(raw).decode("ascii")
        return f"data:{mime_type};base64,{encoded}"

    def parse_deal_form(form: Any, files: Any, *, existing_id: str | None = None, current_image_url: str = "") -> dict[str, Any]:
        brand_name = str(form.get("brand_name", "")).strip()
        product_title = str(form.get("product_title", "")).strip()
        name = str(form.get("name", "")).strip()
        if not name:
            name = " ".join(part for part in [brand_name, product_title] if part).strip()
        fallback_id = existing_id or slugify(name)
        image_url = str(form.get("image_url", "")).strip()
        uploaded = files.get("image_file") if files else None
        remove_current_image = str(form.get("remove_current_image", "")).lower() in {"1", "true", "on", "yes"}
        if uploaded and getattr(uploaded, "filename", ""):
            image_url = save_uploaded_image(uploaded)
        elif remove_current_image:
            image_url = ""
        elif not image_url:
            image_url = current_image_url
        deal = normalize_deal(
            {
                "id": existing_id or fallback_id,
                "name": name,
                "brand_name": brand_name,
                "product_title": product_title,
                "quantity_label": form.get("quantity_label", ""),
                "price": form.get("price", 0),
                "amazon_price": form.get("amazon_price", 0),
                "asda_price": form.get("asda_price", 0),
                "threshold_total": form.get("threshold_total", 1),
                "threshold_current": form.get("threshold_current", 0),
                "time_limit_days": form.get("time_limit_days", 7),
                "eta_days": form.get("eta_days", ""),
                "image_url": image_url,
                "image_zoom": form.get("image_zoom", 1),
                "image_x": form.get("image_x", 0),
                "image_y": form.get("image_y", 0),
            },
            fallback_id=fallback_id,
        )
        if not deal["name"]:
            deal["name"] = " ".join(part for part in [deal["brand_name"], deal["product_title"]] if part).strip() or "Untitled product"
        return deal

    def get_joined_quantities() -> dict[str, int]:
        """
        Sum confirmed joined quantity per product from tracked join events.
        Falls back to +1 if quantity metadata is missing/invalid.
        """
        rows = db_fetchall(
            """
            SELECT product_id, metadata_json
            FROM events
            WHERE event = 'join_click'
              AND product_id IS NOT NULL
            """
        )

        totals = {d["id"]: 0 for d in get_deals()}
        for row in rows:
            pid = row["product_id"]
            if pid not in totals:
                continue

            qty = 1
            raw_meta = row["metadata_json"] or "{}"
            try:
                meta = json.loads(raw_meta)
                if isinstance(meta, dict):
                    raw_qty = meta.get("quantity", 1)
                    qty = int(raw_qty)
            except (ValueError, TypeError, json.JSONDecodeError):
                qty = 1

            # Guardrails: UI only allows 1..3.
            qty = max(1, min(qty, 3))
            totals[pid] += qty

        return totals

    def get_quantity_distribution_by_product() -> dict[str, dict[int, int]]:
        """
        Return distribution of confirmed quantities (1/2/3) per product.
        """
        rows = db_fetchall(
            """
            SELECT product_id, metadata_json
            FROM events
            WHERE event = 'join_click'
              AND product_id IS NOT NULL
            """
        )

        dist: dict[str, dict[int, int]] = {d["id"]: {1: 0, 2: 0, 3: 0} for d in get_deals()}
        for row in rows:
            pid = row["product_id"]
            if pid not in dist:
                continue
            qty = 1
            try:
                meta = json.loads(row["metadata_json"] or "{}")
                if isinstance(meta, dict):
                    qty = int(meta.get("quantity", 1))
            except (ValueError, TypeError, json.JSONDecodeError):
                qty = 1
            qty = max(1, min(qty, 3))
            dist[pid][qty] += 1
        return dist

    def get_session_quantity_distribution() -> dict[str, int]:
        """
        Bucket total committed quantity per session:
        1, 2, 3, 4-5, 6+
        """
        rows = db_fetchall(
            """
            SELECT session_id, metadata_json
            FROM events
            WHERE event = 'join_click'
            """
        )

        totals_by_session: dict[str, int] = {}
        for row in rows:
            sid = str(row["session_id"])
            qty = 1
            try:
                meta = json.loads(row["metadata_json"] or "{}")
                if isinstance(meta, dict):
                    qty = int(meta.get("quantity", 1))
            except (ValueError, TypeError, json.JSONDecodeError):
                qty = 1
            qty = max(1, min(qty, 3))
            totals_by_session[sid] = totals_by_session.get(sid, 0) + qty

        buckets = {"1": 0, "2": 0, "3": 0, "4-5": 0, "6+": 0}
        for total in totals_by_session.values():
            if total == 1:
                buckets["1"] += 1
            elif total == 2:
                buckets["2"] += 1
            elif total == 3:
                buckets["3"] += 1
            elif total <= 5:
                buckets["4-5"] += 1
            else:
                buckets["6+"] += 1
        return buckets

    def ensure_session_id() -> str:
        sid = request.cookies.get("tombolo_session_id")
        if sid:
            return sid
        return str(uuid.uuid4())

    def csv_response(rows: list[dict[str, Any]], header: list[str], filename: str) -> Response:
        out = [",".join(header)]
        for row in rows:
            vals = [row.get(k, "") for k in header]
            quoted = []
            for v in vals:
                s = str(v).replace('"', '""')
                quoted.append(f'"{s}"')
            out.append(",".join(quoted))
        return Response(
            "\n".join(out),
            mimetype="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    def parse_metadata(raw: str | None) -> dict[str, Any]:
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}

    def device_type_from_ua(ua: str) -> str:
        u = (ua or "").lower()
        mobile_markers = ["iphone", "android", "mobile", "ipad"]
        return "mobile" if any(m in u for m in mobile_markers) else "desktop"

    @app.route("/")
    def index() -> Response:
        session_id = ensure_session_id()
        now = datetime.now(timezone.utc)
        deals = get_deals()
        joined_qty = get_joined_quantities()
        deal_end_iso = get_deal_end_iso()
        deals_enriched = []
        for d in deals:
            effective_current = int(d["threshold_current"]) + int(joined_qty.get(d["id"], 0))
            avg_comp = (float(d["amazon_price"]) + float(d["asda_price"])) / 2.0
            avg_savings = (1 - (float(d["price"]) / avg_comp)) * 100 if avg_comp > 0 else 0
            deals_enriched.append(
                {
                    **d,
                    "image_url": image_url_with_version(str(d["image_url"])),
                    "threshold_current": effective_current,
                    "avg_savings_pct": round(avg_savings),
                    **deal_display_fields(d, round(avg_savings)),
                }
            )
        view_response = make_response(
            render_template(
                "index.html",
                deals=deals_enriched,
                now_iso=now.isoformat(),
                deal_end_iso=deal_end_iso,
            )
        )
        if not request.cookies.get("tombolo_session_id"):
            view_response.set_cookie("tombolo_session_id", session_id, max_age=60 * 60 * 24 * 30, samesite="Lax")
            log_event(session_id, "session_start")
        log_event(session_id, "page_view")
        return view_response

    @app.route("/track", methods=["POST"])
    def track() -> tuple[dict[str, str], int]:
        session_id = ensure_session_id()
        payload = request.get_json(silent=True) or {}
        event = str(payload.get("event", "")).strip()
        product_id = payload.get("product_id")
        metadata = payload.get("metadata")

        allowed = {"join_click", "no_deal_click", "exit_without_join", "countdown_expired", "dropoff_step"}
        if event not in allowed:
            return {"status": "ignored"}, 400

        log_event(session_id, event, product_id, metadata if isinstance(metadata, dict) else {})
        return {"status": "ok"}, 200

    @app.route("/admin")
    def admin() -> str:
        return render_template("admin_home.html")

    @app.route("/admin/products")
    def admin_products() -> str:
        deals = []
        for d in get_deals():
            avg_comp = (float(d["amazon_price"]) + float(d["asda_price"])) / 2.0
            avg_savings = (1 - (float(d["price"]) / avg_comp)) * 100 if avg_comp > 0 else 0
            deals.append({**d, **deal_display_fields(d, round(avg_savings))})
        return render_template("admin.html", deals=deals)

    @app.route("/admin/data")
    def admin_data() -> str:
        deals = get_deals()
        summary = db_fetchall(
            """
            SELECT event, product_id, COUNT(*) AS n
            FROM events
            GROUP BY event, product_id
            ORDER BY event, n DESC
            """
        )

        joined_qty = get_joined_quantities()
        qty_dist = get_quantity_distribution_by_product()
        session_qty_dist = get_session_quantity_distribution()
        deal_counts = {d["id"]: {"join_events": 0, "joins_qty": int(joined_qty.get(d["id"], 0))} for d in deals}
        for row in summary:
            if row["event"] == "join_click" and row["product_id"] in deal_counts:
                deal_counts[row["product_id"]]["join_events"] = row["n"]

        deal_view = []
        for d in deals:
            joins = deal_counts[d["id"]]["joins_qty"]
            effective = d["threshold_current"] + joins
            pct = round(min(effective / d["threshold_total"], 1.0) * 100, 1)
            deal_view.append(
                {
                    **d,
                    "image_url": image_url_with_version(str(d["image_url"])),
                    "joins": joins,
                    "join_events": deal_counts[d["id"]]["join_events"],
                    "qty_1": qty_dist[d["id"]][1],
                    "qty_2": qty_dist[d["id"]][2],
                    "qty_3": qty_dist[d["id"]][3],
                    "effective": effective,
                    "effective_pct": pct,
                }
            )

        return render_template("admin_data.html", summary=summary, deals=deal_view, session_qty_dist=session_qty_dist)

    @app.route("/admin/products", methods=["POST"])
    def admin_add_product() -> Response:
        deals = get_deals()
        try:
            deal = parse_deal_form(request.form, request.files)
        except ValueError as exc:
            flash(str(exc))
            return redirect(url_for("admin_products"))
        if any(existing["id"] == deal["id"] for existing in deals):
            deal["id"] = slugify(f"{deal['id']}_{len(deals) + 1}")
        deals.append(deal)
        save_deals(deals)
        flash(f"Added product: {deal['name']}")
        return redirect(url_for("admin_products"))

    @app.route("/admin/products/<product_id>", methods=["POST"])
    def admin_update_product(product_id: str) -> Response:
        deals = get_deals()
        next_deals: list[dict[str, Any]] = []
        found = False
        for deal in deals:
            if deal["id"] == product_id:
                try:
                    updated = parse_deal_form(
                        request.form,
                        request.files,
                        existing_id=product_id,
                        current_image_url=str(deal.get("image_url", "")),
                    )
                except ValueError as exc:
                    flash(str(exc))
                    return redirect(url_for("admin_products"))
                next_deals.append(updated)
                found = True
            else:
                next_deals.append(deal)
        if not found:
            flash("Product not found.")
            return redirect(url_for("admin_products"))
        save_deals(next_deals)
        flash(f"Saved changes for: {updated['name']}")
        return redirect(url_for("admin_products"))

    @app.route("/admin/reset", methods=["POST"])
    def admin_reset() -> Response:
        """
        Reset pilot analytics state:
        - clears all tracked events
        - resets shared deal window end to now + 7 days
        """
        db_execute("DELETE FROM events")
        if USE_POSTGRES:
            db_execute(
                """
                INSERT INTO app_state (key, value)
                VALUES (?, ?)
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                """,
                ("deal_end_utc", configured_deal_end_iso()),
            )
        else:
            db_execute("INSERT OR REPLACE INTO app_state (key, value) VALUES (?, ?)", ("deal_end_utc", configured_deal_end_iso()))
        return redirect(url_for("admin_data"))

    @app.route("/export.csv")
    def export_csv() -> Response:
        rows = db_fetchall(
            """
            SELECT id, ts_utc, session_id, event, product_id, metadata_json, user_agent
            FROM events
            ORDER BY id ASC
            """
        )
        header = ["id", "ts_utc", "session_id", "event", "product_id", "metadata_json", "user_agent"]
        payload_rows = []
        for row in rows:
            payload_rows.append({k: (row[k] if row[k] is not None else "") for k in header})
        return csv_response(payload_rows, header, "tombolo_events.csv")

    @app.route("/export_analysis.csv")
    def export_analysis_csv() -> Response:
        """
        Cleaner analysis export:
        one row per tracked event with flattened metadata + useful derived columns.
        """
        rows = db_fetchall(
            """
            SELECT id, ts_utc, session_id, event, product_id, metadata_json, user_agent
            FROM events
            ORDER BY id ASC
            """
        )

        payload_rows: list[dict[str, Any]] = []
        for row in rows:
            meta = parse_metadata(row["metadata_json"])
            qty = meta.get("quantity", "")
            try:
                qty = int(qty) if qty != "" else ""
            except (TypeError, ValueError):
                qty = ""

            ts_utc = str(row["ts_utc"] or "")
            event_date = ts_utc[:10] if len(ts_utc) >= 10 else ""
            event_hour_utc = ts_utc[11:13] if len(ts_utc) >= 13 else ""
            ua = row["user_agent"] or ""
            event = row["event"] or ""

            payload_rows.append(
                {
                    "id": row["id"],
                    "ts_utc": ts_utc,
                    "event_date_utc": event_date,
                    "event_hour_utc": event_hour_utc,
                    "session_id": row["session_id"] or "",
                    "event": event,
                    "product_id": row["product_id"] or "",
                    "quantity": qty,
                    "step": meta.get("step", ""),
                    "source": meta.get("source", ""),
                    "reason": meta.get("reason", ""),
                    "device_type": device_type_from_ua(ua),
                    "is_join_event": 1 if event == "join_click" else 0,
                    "join_qty": qty if event == "join_click" and isinstance(qty, int) else 0,
                    "metadata_json": row["metadata_json"] or "",
                }
            )

        header = [
            "id",
            "ts_utc",
            "event_date_utc",
            "event_hour_utc",
            "session_id",
            "event",
            "product_id",
            "quantity",
            "step",
            "source",
            "reason",
            "device_type",
            "is_join_event",
            "join_qty",
            "metadata_json",
        ]
        return csv_response(payload_rows, header, "tombolo_events_analysis.csv")

    @app.route("/healthz")
    def healthz() -> tuple[dict[str, str], int]:
        return {"status": "ok"}, 200

    @app.route("/debug_db")
    def debug_db() -> tuple[dict[str, Any], int]:
        # Safe operational debug endpoint for pilot setup checks.
        mode = "postgres" if USE_POSTGRES else "sqlite"
        db = get_db()
        event_rows = db_fetchone("SELECT COUNT(*) AS n FROM events")
        state_rows = db_fetchone("SELECT COUNT(*) AS n FROM app_state")
        return {
            "mode": mode,
            "database_url_set": bool(DATABASE_URL),
            "event_rows": int(event_rows["n"]) if event_rows and event_rows["n"] is not None else 0,
            "app_state_rows": int(state_rows["n"]) if state_rows and state_rows["n"] is not None else 0,
        }, 200

    @app.route("/admin/export")
    def admin_export_redirect() -> Response:
        return redirect(url_for("export_csv"))

    init_db()
    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True, port=5050)
