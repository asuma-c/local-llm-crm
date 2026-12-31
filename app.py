import pandas as pd
import streamlit as st
from db import (
    find_duplicates,
    get_connection,
    init_db,
    register_new_customer,
    update_existing_customer,
)
from llm_client import extract_deal_info
from schemas import DealExtraction

st.set_page_config(page_title="商談メモ CRM構造化ツール", layout="wide")
init_db()

if "extracted" not in st.session_state:
    st.session_state.extracted = None
if "duplicates" not in st.session_state:
    st.session_state.duplicates = []
if "raw_memo" not in st.session_state:
    st.session_state.raw_memo = ""

st.title("商談メモ → CRM構造化＆重複検知")

memo_input = st.text_area(
    "商談メモを貼り付けてください",
    height=140,
    placeholder="例：本日、株式会社ミライテックの鈴木健太部長と商談。既存CRMからの乗り換えを検討中で受注確度は高い。想定予算は年間120万円。2027年1月15日までに見積書を送付する。",
)

if st.button("情報を抽出する", type="primary"):
    if not memo_input.strip():
        st.warning("商談メモを入力してください。")
    else:
        with st.spinner("ローカルLLMで抽出＆重複チェック中..."):
            try:
                deal = extract_deal_info(memo_input)
                dups = find_duplicates(deal)
                st.session_state.extracted = deal
                st.session_state.duplicates = dups
                st.session_state.raw_memo = memo_input
            except Exception as e:
                st.error(f"抽出中にエラーが発生しました: {e}")

if st.session_state.extracted is not None:
    st.divider()
    deal: DealExtraction = st.session_state.extracted
    dups: list[dict] = st.session_state.duplicates

    if dups:
        st.warning(f"⚠️ 重複の可能性がある既存顧客が {len(dups)} 件見つかりました（履歴として追記保存できます）")
        for d in dups:
            with st.expander(f"【{d['match_level']}】 {d['company_name']}（担当: {d['contact_name'] or '未設定'} / 確度: {d['confidence'] or '-'}）"):
                st.write(f"**予算:** {d['budget'] or '未記載'} ｜ **課題:** {d['pain_point'] or '未記載'}")
                st.write(f"**前回アクション:** {d['next_action'] or '未記載'}（日程: {d['schedule'] or '未記載'}）")

    st.subheader("抽出結果（未記載の項目は非表示）")
    display_items = deal.to_display_dict()

    if not display_items:
        st.info("抽出できる項目が見つかりませんでした。")
    else:
        edited_values = {}
        field_map = {
            "会社名": "company_name",
            "担当者": "contact_name",
            "予算": "budget",
            "確度": "confidence",
            "課題・ニーズ": "pain_point",
            "次のアクション": "next_action",
            "日程": "schedule",
        }
        cols = st.columns(2)
        for idx, (label, val) in enumerate(display_items.items()):
            key_name = field_map[label]
            with cols[idx % 2]:
                if key_name == "confidence":
                    options = ["高", "中", "低"]
                    default_idx = options.index(val) if val in options else 0
                    edited_values[key_name] = st.selectbox(label, options=options, index=default_idx)
                else:
                    edited_values[key_name] = st.text_input(label, value=val)

        btn_col1, btn_col2 = st.columns(2)
        with btn_col1:
            if st.button("新規顧客として登録", type="primary", use_container_width=True):
                final_deal = DealExtraction(**edited_values)
                new_id = register_new_customer(final_deal, st.session_state.raw_memo)
                st.success(f"新規顧客として登録しました（顧客ID: {new_id}）")
                st.session_state.extracted = None
                st.rerun()

        with btn_col2:
            if dups:
                target = dups[0]
                if st.button(f"既存顧客 (ID:{target['id']} {target['company_name']}) に商談履歴を追記・更新", use_container_width=True):
                    final_deal = DealExtraction(**edited_values)
                    update_existing_customer(target["id"], final_deal, st.session_state.raw_memo)
                    st.success(f"ID:{target['id']} の最新情報を更新し、商談履歴を1件追加しました")
                    st.session_state.extracted = None
                    st.rerun()

st.divider()
st.subheader("顧客・案件一覧（最新ステータス）")

with get_connection() as conn:
    customers = conn.execute(
        """
        SELECT
            c.id AS ID,
            COALESCE(c.company_name, '') AS 会社名,
            COALESCE(c.contact_name, '') AS 担当者,
            COALESCE(c.budget, '') AS 予算,
            COALESCE(c.confidence, '') AS 確度,
            COALESCE(c.pain_point, '') AS 課題,
            COALESCE(c.next_action, '') AS 次のアクション,
            COALESCE(c.schedule, '') AS 日程,
            COUNT(a.id) AS 商談回数,
            c.updated_at AS 最終更新
        FROM customers c
        LEFT JOIN activities a ON c.id = a.customer_id
        GROUP BY c.id
        ORDER BY c.id ASC
        """
    ).fetchall()

if not customers:
    st.caption("まだデータはありません。")
else:
    df = pd.DataFrame([dict(r) for r in customers])
    st.dataframe(df, use_container_width=True, hide_index=True)

    st.subheader("商談履歴タイムライン（過去のやり取りログ）")
    customer_options = {f"ID:{r['ID']} | {r['会社名'] or '会社名なし'}（担当: {r['担当者'] or '未設定'}）": r["ID"] for r in customers}
    selected_label = st.selectbox("履歴を見る顧客を選択", list(customer_options.keys()))
    selected_id = customer_options[selected_label]

    with get_connection() as conn:
        logs = conn.execute(
            "SELECT * FROM activities WHERE customer_id = ? ORDER BY id DESC",
            (selected_id,),
        ).fetchall()

    for log in logs:
        with st.container(border=True):
            st.caption(f"記録日時: {log['created_at']}")
            st.write(f"**課題:** {log['pain_point'] or '未記載'} ｜ **次アクション:** {log['next_action'] or '未記載'} ｜ **日程:** {log['schedule'] or '未記載'}")
            with st.expander("元の商談メモを見る"):
                st.text(log["raw_memo"])
