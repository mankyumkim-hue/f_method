"""F_method와 종목 탐색기가 공유하는 등록 설정."""

import json
from pathlib import Path


SETTINGS_PATH = Path(__file__).resolve().parent / "f_registration_settings.json"


def load_buy_amount(path: Path = SETTINGS_PATH) -> int:
    if not path.exists():
        return 0
    try:
        with path.open("r", encoding="utf-8") as file:
            value = json.load(file).get("매수금액", 0)
        return max(0, int(value))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return 0


def save_buy_amount(value: int, path: Path = SETTINGS_PATH) -> None:
    amount = int(value)
    if amount <= 0:
        raise ValueError("매수 금액은 0보다 큰 정수여야 합니다.")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as file:
        json.dump({"매수금액": amount}, file, ensure_ascii=False, indent=2)
        file.flush()
    temp_path.replace(path)
