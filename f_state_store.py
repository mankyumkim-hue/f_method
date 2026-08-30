"""종목 dict의 수동 저장 및 불러오기."""

import json
from pathlib import Path
from typing import Any, Dict

from f_trade_state import normalize_stock


def save_stocks(path: Path, stocks: Dict[str, Dict[str, Any]]) -> None:
    """현재 종목 상태 전체를 JSON 파일에 저장한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as file:
        json.dump(stocks, file, ensure_ascii=False, indent=2)
        file.flush()
    temp_path.replace(path)


def load_stocks(path: Path) -> Dict[str, Dict[str, Any]]:
    """마지막으로 저장한 종목 상태를 불러온다."""

    if not path.exists():
        return {}

    with path.open("r", encoding="utf-8") as file:
        raw = json.load(file)

    if not isinstance(raw, dict):
        raise ValueError("저장 파일의 최상위 데이터가 dict가 아닙니다.")

    stocks: Dict[str, Dict[str, Any]] = {}
    for code, value in raw.items():
        if not isinstance(value, dict):
            raise ValueError(f"{code} 종목의 저장 데이터가 올바르지 않습니다.")
        normalized = normalize_stock(str(code), value)
        stocks[normalized["종목코드"]] = normalized
    return stocks
