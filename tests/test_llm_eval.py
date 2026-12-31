import json
from pathlib import Path
import httpx
import pytest
from llm_client import OLLAMA_URL, extract_deal_info

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_memos.json"

def is_ollama_running() -> bool:
    try:
        res = httpx.get(OLLAMA_URL.replace("/api/chat", "/api/tags"), timeout=2.0)
        return res.status_code == 200
    except Exception:
        return False

def load_cases():
    with open(FIXTURE_PATH, encoding="utf-8") as f:
        return json.load(f)

@pytest.mark.skipif(not is_ollama_running(), reason="Ollamaサーバーが起動していないためスキップ")
@pytest.mark.parametrize("case", load_cases(), ids=lambda c: c["case_name"])
def test_llm_extraction_accuracy(case):
    """JSONフィクスチャの商談メモが仕様通りに構造化されるか評価する"""
    result = extract_deal_info(case["memo"])
    result_dict = result.model_dump()

    for field, expected_val in case["expected"].items():
        actual_val = result_dict.get(field)
        assert actual_val is not None, f"[{case['case_name']}] {field} が抽出できませんでした"
        assert expected_val in actual_val, (
            f"[{case['case_name']}] {field} の値が期待と異なります: 期待='{expected_val}', 実際='{actual_val}'"
        )

    for field in case["must_be_none"]:
        assert result_dict.get(field) is None, (
            f"[{case['case_name']}] 未記載の {field} に値が入っています: {result_dict.get(field)}"
        )
