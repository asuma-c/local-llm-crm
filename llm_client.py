import httpx
from schemas import DealExtraction

OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "gemma2:2b"

SYSTEM_PROMPT = """
あなたは営業の商談メモからCRM登録用の情報を抽出するアシスタントです。
以下のルールを厳守してください。
1. 抽出対象は「会社名」「担当者」「予算」「確度」「課題・ニーズ」「次のアクション」「日程」の7項目のみ。
2. メモに明記されていない項目は、推測や補完を絶対にせず、必ず null にすること。
3. 「担当者」は氏名のみを抽出し、「部長」「課長」「様」「さん」などの役職・敬称は必ず除外すること（例：「鈴木健太部長」→「鈴木健太」）。
4. 「確度」は以下の基準で判定し、「高」「中」「低」のいずれか1文字で出力すること（判断材料がなければ null）。
   - 「高」：契約確定、受注、発注、導入決定、前向き、好感触、予算承認済み
   - 「中」：検討中、比較中、社内稟議中、デモ・見積もり依頼
   - 「低」：見送り、失注、予算なし、厳しい、時期尚早
5. 全項目ともネストしたオブジェクト（{}）は使わず、必ず単一の文字列または null で出力すること。
""".strip()




def extract_deal_info(memo: str) -> DealExtraction:
    payload = {
        "model": MODEL_NAME,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"以下の商談メモから情報を抽出してください。\n\n{memo}"},
        ],
        "stream": False,
        "format": DealExtraction.model_json_schema(),
        "options": {
            "temperature": 0.0,
        },
    }

    with httpx.Client(timeout=30.0) as client:
        res = client.post(OLLAMA_URL, json=payload)
        res.raise_for_status()
        content = res.json()["message"]["content"]

    extracted = DealExtraction.model_validate_json(content)

    invalid_tokens = {"null", "none", "不明", "未定", "なし", "記載なし"}
    for field_name in DealExtraction.model_fields:
        val = getattr(extracted, field_name)
        if isinstance(val, str) and val.strip().lower() in invalid_tokens:
            setattr(extracted, field_name, None)

    return extracted