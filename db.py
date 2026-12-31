import re
import sqlite3
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from typing import Optional
from schemas import DealExtraction

DB_PATH = Path("main.db")

def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db() -> None:
    """顧客マスタ(customers)と商談履歴(activities)の2テーブルを作成する"""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                company_name TEXT,
                normalized_company TEXT,
                contact_name TEXT,
                budget TEXT,
                confidence TEXT,
                pain_point TEXT,
                next_action TEXT,
                schedule TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                pain_point TEXT,
                next_action TEXT,
                schedule TEXT,
                raw_memo TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
            )
            """
        )

def normalize_company_name(name: Optional[str]) -> str:
    if not name:
        return ""
    text = unicodedata.normalize("NFKC", name).lower()
    corp_types = [
        "株式会社", "有限会社", "合同会社", "合資会社",
        "(株)", "（株）", "㈱", "(有)", "（有）", "㈲",
        "inc.", "inc", "co.,ltd.", "co., ltd.", "ltd.",
    ]
    for corp in corp_types:
        text = text.replace(corp, "")
    text = re.sub(r"[\s・\-_.,]", "", text)
    return text.strip()

def find_duplicates(deal: DealExtraction) -> list[dict]:
    norm_target = normalize_company_name(deal.company_name)
    if not norm_target:
        return []

    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM customers ORDER BY updated_at DESC").fetchall()

    duplicates = []
    for row in rows:
        existing_norm = row["normalized_company"] or ""
        if not existing_norm:
            continue
        similarity = SequenceMatcher(None, norm_target, existing_norm).ratio()
        if norm_target == existing_norm or similarity >= 0.8:
            same_contact = False
            if deal.contact_name and row["contact_name"]:
                c1 = unicodedata.normalize("NFKC", deal.contact_name).replace(" ", "")
                c2 = unicodedata.normalize("NFKC", row["contact_name"]).replace(" ", "")
                same_contact = (c1 in c2) or (c2 in c1)

            match_level = "高（会社名＋担当者が一致）" if same_contact else "中（同一・類似企業の別案件）"
            item = dict(row)
            item["match_level"] = match_level
            duplicates.append(item)
    return duplicates

def register_new_customer(deal: DealExtraction, raw_memo: str) -> int:
    """新規顧客としてマスタ登録し、1件目の商談履歴も同時に記録する"""
    norm_company = normalize_company_name(deal.company_name)
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO customers (
                company_name, normalized_company, contact_name,
                budget, confidence, pain_point, next_action, schedule
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                deal.company_name, norm_company, deal.contact_name,
                deal.budget, deal.confidence, deal.pain_point,
                deal.next_action, deal.schedule,
            ),
        )
        customer_id = cur.lastrowid
        conn.execute(
            """
            INSERT INTO activities (customer_id, pain_point, next_action, schedule, raw_memo)
            VALUES (?, ?, ?, ?, ?)
            """,
            (customer_id, deal.pain_point, deal.next_action, deal.schedule, raw_memo),
        )
        return customer_id

def update_existing_customer(customer_id: int, deal: DealExtraction, raw_memo: str) -> None:
    """既存顧客マスタを更新（日程・次アクションは記載がなければNULLにリセット）し、履歴を追記する"""
    norm_company = normalize_company_name(deal.company_name) or None
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE customers
            SET company_name = COALESCE(?, company_name),
                normalized_company = COALESCE(?, normalized_company),
                contact_name = COALESCE(?, contact_name),
                budget = COALESCE(?, budget),
                confidence = COALESCE(?, confidence),
                pain_point = ?,
                next_action = ?,
                schedule = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                deal.company_name,
                norm_company,
                deal.contact_name,
                deal.budget,
                deal.confidence,
                deal.pain_point,
                deal.next_action,  
                deal.schedule,
                customer_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO activities (customer_id, pain_point, next_action, schedule, raw_memo)
            VALUES (?, ?, ?, ?, ?)
            """,
            (customer_id, deal.pain_point, deal.next_action, deal.schedule, raw_memo),
        )

