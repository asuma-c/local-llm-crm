import pytest
import db
from schemas import DealExtraction

@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """テストごとに独立した一時SQLiteデータベースを使う"""
    test_db_path = tmp_path / "test_crm.db"
    monkeypatch.setattr(db, "DB_PATH", test_db_path)
    db.init_db()
    return test_db_path

def test_schema_normalization():
    """役職の自動除去・予算のカンマ区切り数値化・辞書展開が正しく動くか"""
    deal = DealExtraction(
        company_name="株式会社ミライテック",
        contact_name="鈴木健太部長",
        budget={"amount": "年間120万円"}, 
        confidence="高（前向き）",
        pain_point="既存CRMからの乗り換え",
        next_action="見積書送付",
        schedule=None,
    )
    assert deal.contact_name == "鈴木健太"
    assert deal.budget == "1,200,000"
    assert deal.confidence == "高"

    display = deal.to_display_dict()
    assert "日程" not in display
    assert display["担当者"] == "鈴木健太"
    assert display["予算"] == "1,200,000"

def test_duplicate_detection_and_history_update(temp_db):
    """表記ゆれ重複検知と、更新時の履歴追記＆日程リセット仕様を検証"""
    first_deal = DealExtraction(
        company_name="株式会社ミライテック",
        contact_name="鈴木健太",
        budget="1,200,000",
        confidence="中",
        pain_point="現行システムの操作性が悪い",
        next_action="見積書送付",
        schedule="2027年1月15日",
    )
    cid = db.register_new_customer(first_deal, "初回メモ")
    assert cid == 1

    second_deal = DealExtraction(
        company_name="(株)ミライテック",
        contact_name="鈴木",
        confidence="高",
        next_action=None,
        schedule=None,  
    )
    dups = db.find_duplicates(second_deal)
    assert len(dups) == 1
    assert dups[0]["id"] == cid
    assert "高" in dups[0]["match_level"]

    db.update_existing_customer(cid, second_deal, "2回目契約確定メモ")

    with db.get_connection() as conn:
        customer = conn.execute("SELECT * FROM customers WHERE id = ?", (cid,)).fetchone()
        activities = conn.execute("SELECT * FROM activities WHERE customer_id = ?", (cid,)).fetchall()

    assert len(activities) == 2
    assert customer["budget"] == "1,200,000"     
    assert customer["confidence"] == "高"         
    assert customer["schedule"] is None           
    assert customer["next_action"] is None        
