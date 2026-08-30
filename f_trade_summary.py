"""매도 1회 단위 요약, 완료 요약, CSV 누적 저장."""

import csv
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple


FEE_RATE = 0.0023

SELL_RESULT_COLUMNS = (
    "날짜",
    "종목 코드",
    "종목명",
    "매매안",
    "매수 차수",
    "매도 차수",
    "평균 매수가",
    "평균 매도가",
    "매도 수",
    "수익률",
    "손익 금액",
)

DAILY_RESULT_COLUMNS = (
    "날짜",
    "종목 수",
    "총 매도 금액",
    "손익 금액",
)

COMPLETED_RESULT_COLUMNS = (
    "날짜",
    "종목 코드",
    "종목명",
    "매매안",
    "평균 수익률",
    "손익 금액",
)


def empty_summary_state() -> Dict[str, Any]:
    return {
        "summary_display_dict": {},
        "summary_accumulate_dict": {},
        "completed_summary_dict": {},
        "finish_display_dict": {},
        "retention_trading_dates": [],
        "daily_exported_dates": [],
    }


def load_summary_state(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return empty_summary_state()

    with path.open("r", encoding="utf-8") as file:
        raw = json.load(file)
    if not isinstance(raw, dict):
        raise ValueError("요약 저장 파일의 최상위 데이터가 dict가 아닙니다.")

    state = empty_summary_state()
    for key in state:
        value = raw.get(key, state[key])
        if isinstance(state[key], dict) and isinstance(value, dict):
            state[key] = value
        elif isinstance(state[key], list) and isinstance(value, list):
            state[key] = value
    return state


def save_summary_state(path: Path, state: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False, indent=2)
        file.flush()
    temp_path.replace(path)


def make_record_id(date_text: str, code: str, sell_item: str, sequence: int) -> str:
    return f"{date_text}|{code}|{sell_item}|{sequence}"


def make_sell_record(
    *,
    date_text: str,
    stock: Dict[str, Any],
    sell_round: int,
    sell_item: str,
    average_sell_price: int,
    sell_quantity: int,
    sequence: int,
) -> Tuple[str, Dict[str, Any]]:
    average_buy_price = int(stock.get("평균매수가", 0))
    profit_rate = (
        (average_sell_price - average_buy_price) / average_buy_price - FEE_RATE
        if average_buy_price > 0
        else 0
    )
    profit_amount = int(
        round(
            (average_sell_price * sell_quantity * (1 - FEE_RATE))
            - (average_buy_price * sell_quantity)
        )
    )
    record_id = make_record_id(date_text, stock["종목코드"], sell_item, sequence)
    record = {
        "id": record_id,
        "날짜": date_text,
        "종목 코드": stock["종목코드"],
        "종목명": stock.get("종목명", ""),
        "매매안": stock.get("매매안") or stock.get("매도방법", "원안"),
        "매수 차수": int(stock.get("매수차수", 1)),
        "매도 차수": int(sell_round),
        "매도 항목": sell_item,
        "평균 매수가": average_buy_price,
        "평균 매도가": int(average_sell_price),
        "매도 수": int(sell_quantity),
        "수익률": float(profit_rate),
        "손익 금액": profit_amount,
        "csv저장완료": False,
    }
    return record_id, record


def add_sell_record(
    state: Dict[str, Any],
    record_id: str,
    record: Dict[str, Any],
) -> None:
    state["summary_display_dict"][record_id] = record
    code = record["종목 코드"]
    state["summary_accumulate_dict"].setdefault(code, [])
    state["summary_accumulate_dict"][code].append(record)


def make_completed_record(
    *,
    date_text: str,
    code: str,
    name: str,
    records: Iterable[Dict[str, Any]],
) -> Dict[str, Any]:
    rows = list(records)
    average_rate = (
        sum(float(row.get("수익률", 0)) for row in rows) / len(rows)
        if rows
        else 0
    )
    profit_amount = sum(int(row.get("손익 금액", 0)) for row in rows)
    sell_method = next(
        (str(row.get("매매안", "")) for row in rows if row.get("매매안")),
        "",
    )
    return {
        "날짜": date_text,
        "종목 코드": code,
        "종목명": name,
        "매매안": sell_method,
        "평균 수익률": average_rate,
        "손익 금액": profit_amount,
        "csv저장완료": False,
    }


def _append_csv_rows(
    path: Path,
    columns: Tuple[str, ...],
    rows: List[Dict[str, Any]],
) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    exists = path.exists() and path.stat().st_size > 0
    with path.open("a", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        if not exists:
            writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def export_daily_csvs(
    *,
    state: Dict[str, Any],
    date_text: str,
    sell_result_path: Path,
    daily_result_path: Path,
    completed_result_path: Path,
) -> Tuple[int, int, int]:
    sell_rows = [
        row
        for row in state["summary_display_dict"].values()
        if row.get("날짜") == date_text and not row.get("csv저장완료", False)
    ]
    _append_csv_rows(sell_result_path, SELL_RESULT_COLUMNS, sell_rows)
    for row in sell_rows:
        row["csv저장완료"] = True

    daily_rows: List[Dict[str, Any]] = []
    if date_text not in state["daily_exported_dates"]:
        all_today_rows = [
            row
            for row in state["summary_display_dict"].values()
            if row.get("날짜") == date_text
        ]
        if all_today_rows:
            daily_rows.append(
                {
                    "날짜": date_text,
                    "종목 수": len(
                        {row.get("종목 코드", "") for row in all_today_rows}
                    ),
                    "총 매도 금액": sum(
                        int(row.get("평균 매도가", 0))
                        * int(row.get("매도 수", 0))
                        for row in all_today_rows
                    ),
                    "손익 금액": sum(
                        int(row.get("손익 금액", 0)) for row in all_today_rows
                    ),
                }
            )
            state["daily_exported_dates"].append(date_text)
    _append_csv_rows(daily_result_path, DAILY_RESULT_COLUMNS, daily_rows)

    completed_rows = [
        row
        for row in state["completed_summary_dict"].values()
        if row.get("날짜") == date_text and not row.get("csv저장완료", False)
    ]
    _append_csv_rows(
        completed_result_path, COMPLETED_RESULT_COLUMNS, completed_rows
    )
    for row in completed_rows:
        row["csv저장완료"] = True

    return len(sell_rows), len(daily_rows), len(completed_rows)
