import ast
import re
import unicodedata
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator

class DealExtraction(BaseModel):
    company_name: Optional[str] = Field(
        default=None, description="会社名（例：株式会社ミライテック）。記載がなければnull"
    )
    contact_name: Optional[str] = Field(
        default=None, description="担当者の氏名のみ（役職や敬称は除く。例：鈴木健太）。記載がなければnull"
    )
    budget: Optional[str] = Field(
        default=None, description="予算・金額（例：年間120万円）。記載がなければnull"
    )
    confidence: Optional[Literal["高", "中", "低"]] = Field(
        default=None, description="受注の確度・温度感。前向き・高いなら「高」、検討中なら「中」、厳しい・低いなら「低」。判断できなければnull"
    )
    pain_point: Optional[str] = Field(
        default=None, description="顧客が抱えている課題や導入目的（1行で簡潔に）。記載がなければnull"
    )
    next_action: Optional[str] = Field(
        default=None, description="次のアクション・タスク。記載がなければnull"
    )
    schedule: Optional[str] = Field(
        default=None, description="次回日程や期限（例：2027年1月15日まで）。記載がなければnull"
    )

    @field_validator("company_name", "contact_name", "budget", "confidence", "pain_point", "next_action", "schedule", mode="before")
    @classmethod
    def clean_llm_output(cls, v: Any) -> Optional[str]:
        if v is None:
            return None
        if isinstance(v, dict):
            v = next((str(val) for val in v.values() if val), None)
        elif isinstance(v, str) and v.strip().startswith("{") and v.strip().endswith("}"):
            try:
                parsed = ast.literal_eval(v.strip())
                if isinstance(parsed, dict):
                    v = next((str(val) for val in parsed.values() if val), None)
            except Exception:
                pass

        if not isinstance(v, str):
            return None

        cleaned = v.strip()
        if cleaned.lower() in {"", "null", "none", "不明", "未定", "なし", "記載なし"}:
            return None
        return cleaned

    @field_validator("confidence", mode="before")
    @classmethod
    def normalize_confidence(cls, v: Any) -> Optional[str]:
        if not isinstance(v, str):
            return None
        for level in ("高", "中", "低"):
            if level in v:
                return level
        return None

    @field_validator("contact_name", mode="after")
    @classmethod
    def strip_honorifics_and_titles(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        pattern = r"(代表取締役社長|代表取締役|取締役|執行役員|本部長|事業部長|部長|次長|課長|係長|主任|リーダー|マネージャー|店長|社長|専務|常務|様|さん|氏|殿)+$"
        return re.sub(pattern, "", v).strip() or None

    @field_validator("budget", mode="after")
    @classmethod
    def normalize_budget(cls, v: Optional[str]) -> Optional[str]:
        if not v:
            return None
        text = unicodedata.normalize("NFKC", v).replace(",", "")
        match = re.search(r"(\d+(?:\.\d+)?)\s*(億|万|千)?", text)
        if not match:
            return v
        num = float(match.group(1))
        unit = match.group(2)
        multiplier = {"億": 100_000_000, "万": 10_000, "千": 1_000}.get(unit, 1)
        amount = int(num * multiplier)
        return f"{amount:,}" if amount >= 1000 else v

    def to_display_dict(self) -> dict[str, str]:
        """未記載（Noneや空文字）を除外した表示用辞書を返す"""
        labels = {
            "company_name": "会社名",
            "contact_name": "担当者",
            "budget": "予算",
            "confidence": "確度",
            "pain_point": "課題・ニーズ",
            "next_action": "次のアクション",
            "schedule": "日程",
        }
        raw = self.model_dump(exclude_none=True)
        return {labels[k]: v for k, v in raw.items() if v}
