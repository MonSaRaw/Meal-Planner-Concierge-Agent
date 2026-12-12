"""Persistent session state and synthetic pantry storage backends.

Supports SQLite (default for local development and CI tests) and Google Cloud
Firestore (when SESSION_BACKEND=firestore with GOOGLE_CLOUD_PROJECT configured)
so pantry inventory, dietary preferences, and session memory persist across turns.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Protocol

from meal_planner_agent.config.secrets import RuntimeConfig


class PantryStoreProtocol(Protocol):
    """Interface for persistent household pantry and preference storage."""

    def list_pantry_items(self, household_id: str) -> list[dict[str, Any]]: ...
    def upsert_pantry_item(self, household_id: str, item: dict[str, Any]) -> dict[str, Any]: ...
    def delete_expired_items(self, household_id: str, today_iso: str) -> list[str]: ...
    def save_memory_facts(self, household_id: str, facts: list[str]) -> None: ...
    def get_memory_facts(self, household_id: str) -> list[str]: ...


def default_synthetic_pantry_items() -> list[dict[str, Any]]:
    """Return strictly synthetic starter pantry items for demo households."""
    today = date.today()
    return [
        {
            "item_name": "baby spinach",
            "quantity": 200.0,
            "unit": "g",
            "category": "produce",
            "expires_on": (today + timedelta(days=2)).isoformat(),
            "allergens": [],
        },
        {
            "item_name": "chickpeas",
            "quantity": 2.0,
            "unit": "cans",
            "category": "pantry_staples",
            "expires_on": (today + timedelta(days=180)).isoformat(),
            "allergens": [],
        },
        {
            "item_name": "rolled oats",
            "quantity": 500.0,
            "unit": "g",
            "category": "grains",
            "expires_on": (today + timedelta(days=120)).isoformat(),
            "allergens": [],
        },
        {
            "item_name": "broccoli",
            "quantity": 1.0,
            "unit": "head",
            "category": "produce",
            "expires_on": (today + timedelta(days=1)).isoformat(),
            "allergens": [],
        },
        {
            "item_name": "expired yogurt sample",
            "quantity": 1.0,
            "unit": "cup",
            "category": "dairy",
            "expires_on": (today - timedelta(days=2)).isoformat(),
            "allergens": ["dairy"],
        },
    ]


class SQLitePantryStore:
    """SQLite-backed persistent store for pantry inventory and long-term memory."""

    def __init__(self, db_path: str | Path = "meal_planner_state.db") -> None:
        self._db_path = str(db_path)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pantry_items (
                    household_id TEXT NOT NULL,
                    item_name TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    unit TEXT NOT NULL,
                    category TEXT NOT NULL,
                    expires_on TEXT NOT NULL,
                    allergens_json TEXT NOT NULL,
                    PRIMARY KEY (household_id, item_name)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS household_memories (
                    household_id TEXT NOT NULL,
                    fact TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (household_id, fact)
                )
                """
            )

    def seed_if_empty(self, household_id: str = "demo-household") -> None:
        """Populate synthetic demo data on first run."""
        if not self.list_pantry_items(household_id):
            for item in default_synthetic_pantry_items():
                self.upsert_pantry_item(household_id, item)

    def list_pantry_items(self, household_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT item_name, quantity, unit, category, expires_on, allergens_json
                FROM pantry_items
                WHERE household_id = ?
                ORDER BY expires_on ASC, item_name ASC
                """,
                (household_id,),
            ).fetchall()
        return [
            {
                "item_name": r["item_name"],
                "quantity": r["quantity"],
                "unit": r["unit"],
                "category": r["category"],
                "expires_on": r["expires_on"],
                "allergens": json.loads(r["allergens_json"]),
            }
            for r in rows
        ]

    def upsert_pantry_item(self, household_id: str, item: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO pantry_items (
                    household_id, item_name, quantity, unit, category, expires_on, allergens_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(household_id, item_name) DO UPDATE SET
                    quantity = excluded.quantity,
                    unit = excluded.unit,
                    category = excluded.category,
                    expires_on = excluded.expires_on,
                    allergens_json = excluded.allergens_json
                """,
                (
                    household_id,
                    item["item_name"],
                    float(item["quantity"]),
                    item["unit"],
                    item["category"],
                    item["expires_on"],
                    json.dumps(item.get("allergens", [])),
                ),
            )
        return item

    def delete_expired_items(self, household_id: str, today_iso: str) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT item_name FROM pantry_items
                WHERE household_id = ? AND expires_on < ?
                """,
                (household_id, today_iso),
            ).fetchall()
            names = [r["item_name"] for r in rows]
            conn.execute(
                "DELETE FROM pantry_items WHERE household_id = ? AND expires_on < ?",
                (household_id, today_iso),
            )
        return names

    def save_memory_facts(self, household_id: str, facts: list[str]) -> None:
        with self._connect() as conn:
            for fact in facts:
                cleaned = fact.strip()
                if cleaned:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO household_memories (household_id, fact)
                        VALUES (?, ?)
                        """,
                        (household_id, cleaned),
                    )

    def get_memory_facts(self, household_id: str) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT fact FROM household_memories
                WHERE household_id = ?
                ORDER BY created_at ASC
                """,
                (household_id,),
            ).fetchall()
        return [r["fact"] for r in rows]


class FirestorePantryStore:
    """Google Cloud Firestore persistent store for cloud deployments."""

    def __init__(self, project_id: str, collection: str = "meal_planner_sessions") -> None:
        try:
            from google.cloud import firestore  # type: ignore[import-untyped]
        except ImportError as exc:
            raise RuntimeError(
                "google-cloud-firestore is required when SESSION_BACKEND=firestore. "
                "Install with: uv sync --extra gcp"
            ) from exc
        self._client = firestore.Client(project=project_id)
        self._collection = collection

    def _pantry_ref(self, household_id: str):
        return self._client.collection(self._collection).document(household_id).collection("pantry")

    def list_pantry_items(self, household_id: str) -> list[dict[str, Any]]:
        docs = self._pantry_ref(household_id).stream()
        items = [doc.to_dict() for doc in docs if doc.exists]
        items.sort(key=lambda x: (x.get("expires_on", ""), x.get("item_name", "")))
        return items

    def upsert_pantry_item(self, household_id: str, item: dict[str, Any]) -> dict[str, Any]:
        self._pantry_ref(household_id).document(item["item_name"]).set(item, merge=True)
        return item

    def delete_expired_items(self, household_id: str, today_iso: str) -> list[str]:
        removed: list[str] = []
        for doc in self._pantry_ref(household_id).stream():
            data = doc.to_dict() or {}
            if data.get("expires_on", "") < today_iso:
                doc.reference.delete()
                removed.append(str(data.get("item_name", doc.id)))
        return removed

    def save_memory_facts(self, household_id: str, facts: list[str]) -> None:
        doc_ref = self._client.collection(self._collection).document(household_id)
        existing = (doc_ref.get().to_dict() or {}).get("memory_facts", [])
        merged = sorted(set(existing).union(f.strip() for f in facts if f.strip()))
        doc_ref.set({"memory_facts": merged}, merge=True)

    def get_memory_facts(self, household_id: str) -> list[str]:
        doc = self._client.collection(self._collection).document(household_id).get()
        return list((doc.to_dict() or {}).get("memory_facts", []))


_STORE_INSTANCE: PantryStoreProtocol | None = None


def set_pantry_store(store: PantryStoreProtocol | None) -> None:
    """Override the process-wide pantry store (useful for isolated unit tests)."""
    global _STORE_INSTANCE
    _STORE_INSTANCE = store


def get_pantry_store() -> PantryStoreProtocol:
    """Return the active persistent store based on SESSION_BACKEND."""
    global _STORE_INSTANCE
    if _STORE_INSTANCE is not None:
        return _STORE_INSTANCE

    cfg = RuntimeConfig.from_env()
    if cfg.session_backend == "firestore" and cfg.gcp_project_id:
        _STORE_INSTANCE = FirestorePantryStore(
            project_id=cfg.gcp_project_id,
            collection=cfg.firestore_collection,
        )
    else:
        sqlite_store = SQLitePantryStore(db_path=cfg.sqlite_db_path)
        sqlite_store.seed_if_empty("demo-household")
        _STORE_INSTANCE = sqlite_store
    return _STORE_INSTANCE
