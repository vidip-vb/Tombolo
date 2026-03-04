from __future__ import annotations

import csv
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from flask import Flask, Response, g, make_response, redirect, render_template, request, url_for


APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "analytics.db"


DEALS: list[dict[str, Any]] = [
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
        "name": "Status UK Visitor Universal Travel Adapter",
        "quantity_label": "Works with EU, US, AU, Middle East & Asia plugs (to UK socket)",
        "price": 1.99,
        "amazon_price": 6.99,
        "asda_price": 5.00,
        "threshold_total": 300,
        "threshold_current": 0,  # starts from zero
        "time_limit_days": 7,
        "eta_days": "3-5 days after deal closes",
        "image_url": "/static/photos/adapter.jpg",
    },
]


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "demo-only-change-me"

    def init_db() -> None:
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
            conn.execute("CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_events_event ON events(event)")
            conn.commit()

    def get_db() -> sqlite3.Connection:
        if "db" not in g:
            g.db = sqlite3.connect(DB_PATH)
            g.db.row_factory = sqlite3.Row
        return g.db

    @app.teardown_appcontext
    def close_db(_: Exception | None) -> None:
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def log_event(session_id: str, event: str, product_id: str | None = None, metadata: dict[str, Any] | None = None) -> None:
        db = get_db()
        db.execute(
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
        db.commit()

    def ensure_session_id() -> str:
        sid = request.cookies.get("tombolo_session_id")
        if sid:
            return sid
        return str(uuid.uuid4())

    @app.route("/")
    def index() -> Response:
        session_id = ensure_session_id()
        now = datetime.now(timezone.utc)
        deals_enriched = []
        for d in DEALS:
            avg_comp = (float(d["amazon_price"]) + float(d["asda_price"])) / 2.0
            avg_savings = (1 - (float(d["price"]) / avg_comp)) * 100 if avg_comp > 0 else 0
            deals_enriched.append({**d, "avg_savings_pct": round(avg_savings)})
        view_response = make_response(
            render_template(
                "index.html",
                deals=deals_enriched,
                now_iso=now.isoformat(),
                deal_end_iso=(now + timedelta(days=7)).isoformat(),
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

        allowed = {"join_click", "no_deal_click", "exit_without_join", "countdown_expired"}
        if event not in allowed:
            return {"status": "ignored"}, 400

        log_event(session_id, event, product_id, metadata if isinstance(metadata, dict) else {})
        return {"status": "ok"}, 200

    @app.route("/admin")
    def admin() -> str:
        db = get_db()
        summary = db.execute(
            """
            SELECT event, product_id, COUNT(*) AS n
            FROM events
            GROUP BY event, product_id
            ORDER BY event, n DESC
            """
        ).fetchall()

        deal_counts = {d["id"]: {"joins": 0} for d in DEALS}
        for row in summary:
            if row["event"] == "join_click" and row["product_id"] in deal_counts:
                deal_counts[row["product_id"]]["joins"] = row["n"]

        deal_view = []
        for d in DEALS:
            joins = deal_counts[d["id"]]["joins"]
            effective = d["threshold_current"] + joins
            pct = round(min(effective / d["threshold_total"], 1.0) * 100, 1)
            deal_view.append({**d, "joins": joins, "effective": effective, "effective_pct": pct})

        return render_template("admin.html", summary=summary, deals=deal_view)

    @app.route("/export.csv")
    def export_csv() -> Response:
        db = get_db()
        rows = db.execute(
            """
            SELECT id, ts_utc, session_id, event, product_id, metadata_json, user_agent
            FROM events
            ORDER BY id ASC
            """
        ).fetchall()

        output = []
        header = ["id", "ts_utc", "session_id", "event", "product_id", "metadata_json", "user_agent"]
        output.append(",".join(header))
        for row in rows:
            fields = [row[k] if row[k] is not None else "" for k in header]
            quoted = []
            for f in fields:
                s = str(f).replace('"', '""')
                quoted.append(f'"{s}"')
            output.append(",".join(quoted))

        return Response(
            "\n".join(output),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=tombolo_events.csv"},
        )

    @app.route("/healthz")
    def healthz() -> tuple[dict[str, str], int]:
        return {"status": "ok"}, 200

    @app.route("/admin/export")
    def admin_export_redirect() -> Response:
        return redirect(url_for("export_csv"))

    init_db()
    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True, port=5050)
