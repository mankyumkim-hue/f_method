from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable

from f_simulation import (
    DailyBar,
    SimulationConfig,
    _trade_summary_rows,
    export_trade_detail_and_summary_csvs,
    run_simulation,
)


DATA_DIR = Path(r"D:\coding\data\stocks_csv_adjusted")
OUTPUT_DIR = Path(r"D:\coding\F_method\simulation_all_stocks")
BUY_AMOUNT = 1_000_000
START_DATE = "0000-00-00"

DETAIL_DIR = OUTPUT_DIR / "trade_detail"
SUMMARY_DIR = OUTPUT_DIR / "trade_summary"
ALL_STOCK_TOTAL_PATH = OUTPUT_DIR / "all_stock_total_summary.csv"
CATEGORY_SUMMARY_PATH = OUTPUT_DIR / "category_summary.csv"
ERROR_PATH = OUTPUT_DIR / "simulation_errors.csv"

ALL_STOCK_TOTAL_COLUMNS = (
    "행구분",
    "종목카테고리",
    "종목코드",
    "종목명",
    "매매횟수",
    "최초매수일",
    "최종매도일",
    "소요기간",
    "총매수금액",
    "총매도금액",
    "수익금",
    "수익율",
    "성공매매횟수",
    "성공률",
)

CATEGORY_SUMMARY_COLUMNS = (
    "종목카테고리",
    "종목수",
    "매매횟수",
    "총매수금액",
    "총매도금액",
    "수익금",
    "수익률",
    "성공매매횟수",
    "성공률",
)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    DETAIL_DIR.mkdir(parents=True, exist_ok=True)
    SUMMARY_DIR.mkdir(parents=True, exist_ok=True)

    total_rows: list[dict[str, object]] = []
    category_stats: dict[str, dict[str, object]] = {}
    errors: list[dict[str, object]] = []

    csv_paths = sorted(DATA_DIR.glob("*.csv"))
    for index, csv_path in enumerate(csv_paths, start=1):
        try:
            code, name, category, bars = load_stock_csv(csv_path)
            if not bars:
                raise ValueError("사용 가능한 OHLC 데이터가 없습니다.")

            result = run_simulation(
                bars,
                SimulationConfig(
                    start_date=START_DATE,
                    buy_amount=BUY_AMOUNT,
                    code=code,
                    name=name,
                ),
            )

            export_trade_detail_and_summary_csvs(
                result,
                DETAIL_DIR / f"{code}_trade_detail.csv",
                SUMMARY_DIR / f"{code}_trade_summary.csv",
            )

            complete_rows = [
                row
                for row in _trade_summary_rows(result)
                if str(row.get("매매회차", "")) != "합계"
            ]
            stock_total = make_stock_total_row(code, name, category, complete_rows)
            total_rows.append(stock_total)
            update_category_stats(category_stats, category, stock_total, complete_rows)
            print(f"[{index}/{len(csv_paths)}] done {code} {name}")
        except Exception as exc:
            errors.append(
                {
                    "파일": str(csv_path),
                    "오류": str(exc),
                }
            )
            print(f"[{index}/{len(csv_paths)}] failed {csv_path.name}: {exc}")

    category_rows = make_category_summary_rows(category_stats)
    write_all_stock_total(total_rows, category_rows)
    write_csv(CATEGORY_SUMMARY_PATH, CATEGORY_SUMMARY_COLUMNS, category_rows)
    write_csv(ERROR_PATH, ("파일", "오류"), errors)

    print(f"trade_detail: {DETAIL_DIR}")
    print(f"trade_summary: {SUMMARY_DIR}")
    print(f"all_stock_total: {ALL_STOCK_TOTAL_PATH}")
    print(f"category_summary: {CATEGORY_SUMMARY_PATH}")
    print(f"errors: {ERROR_PATH}")


def load_stock_csv(path: Path) -> tuple[str, str, str, list[DailyBar]]:
    bars: list[DailyBar] = []
    code = path.stem
    name = ""
    category = ""

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            code = clean_text(row.get("종목코드")) or code
            name = clean_text(row.get("종목명")) or name
            category = clean_text(row.get("업종명")) or category
            if not has_ohlc(row):
                continue
            bars.append(
                DailyBar(
                    trading_date=clean_text(row.get("날짜")),
                    open=to_int(row.get("시가")),
                    high=to_int(row.get("고가")),
                    low=to_int(row.get("저가")),
                    close=to_int(row.get("종가")),
                    ma20=to_int(row.get("이동평균선20")),
                    ma60=to_int(row.get("이동평균선60")),
                    ma120=to_int(row.get("이동평균선120")),
                )
            )

    return code, name, category or "미분류", bars


def has_ohlc(row: dict[str, str]) -> bool:
    return all(
        clean_text(row.get(column))
        for column in ("날짜", "시가", "고가", "저가", "종가")
    )


def clean_text(value: object) -> str:
    return str(value or "").strip()


def to_int(value: object) -> int:
    text = clean_text(value).replace(",", "")
    if not text:
        return 0
    return int(float(text))


def make_stock_total_row(
    code: str,
    name: str,
    category: str,
    complete_rows: list[dict[str, object]],
) -> dict[str, object]:
    buy_amount = sum(to_int(row.get("총매수금액")) for row in complete_rows)
    sell_amount = sum(to_int(row.get("총매도금액")) for row in complete_rows)
    profit = sell_amount - buy_amount
    trade_count = len(complete_rows)
    success_count = sum(1 for row in complete_rows if to_int(row.get("수익금")) > 0)
    return {
        "행구분": "종목합계",
        "종목카테고리": category,
        "종목코드": code,
        "종목명": name,
        "매매횟수": trade_count,
        "최초매수일": first_value(complete_rows, "최초매수일"),
        "최종매도일": last_value(complete_rows, "최종매도일"),
        "소요기간": sum(to_int(row.get("소요기간")) for row in complete_rows),
        "총매수금액": buy_amount,
        "총매도금액": sell_amount,
        "수익금": profit,
        "수익율": profit / buy_amount if buy_amount > 0 else 0,
        "성공매매횟수": success_count,
        "성공률": success_count / trade_count if trade_count > 0 else 0,
    }


def update_category_stats(
    stats: dict[str, dict[str, object]],
    category: str,
    stock_total: dict[str, object],
    complete_rows: list[dict[str, object]],
) -> None:
    item = stats.setdefault(
        category,
        {
            "종목수": 0,
            "매매횟수": 0,
            "총매수금액": 0,
            "총매도금액": 0,
            "수익금": 0,
            "종목수익율목록": [],
            "성공매매횟수": 0,
        },
    )
    item["종목수"] = to_int(item["종목수"]) + 1
    item["매매횟수"] = to_int(item["매매횟수"]) + to_int(stock_total["매매횟수"])
    item["총매수금액"] = to_int(item["총매수금액"]) + to_int(stock_total["총매수금액"])
    item["총매도금액"] = to_int(item["총매도금액"]) + to_int(stock_total["총매도금액"])
    item["수익금"] = to_int(item["수익금"]) + to_int(stock_total["수익금"])
    item["성공매매횟수"] = to_int(item["성공매매횟수"]) + sum(
        1 for row in complete_rows if to_int(row.get("수익금")) > 0
    )
    if to_int(stock_total["매매횟수"]) > 0:
        item["종목수익율목록"].append(float(stock_total["수익율"]))


def make_category_summary_rows(
    stats: dict[str, dict[str, object]],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for category, item in sorted(stats.items()):
        trade_count = to_int(item["매매횟수"])
        rates = list(item["종목수익율목록"])
        rows.append(
            {
                "종목카테고리": category,
                "종목수": to_int(item["종목수"]),
                "매매횟수": trade_count,
                "총매수금액": to_int(item["총매수금액"]),
                "총매도금액": to_int(item["총매도금액"]),
                "수익금": to_int(item["수익금"]),
                "수익률": sum(rates) / len(rates) if rates else 0,
                "성공매매횟수": to_int(item["성공매매횟수"]),
                "성공률": (
                    to_int(item["성공매매횟수"]) / trade_count
                    if trade_count > 0
                    else 0
                ),
            }
        )
    return rows


def write_all_stock_total(
    total_rows: list[dict[str, object]],
    category_rows: list[dict[str, object]],
) -> None:
    rows: list[dict[str, object]] = sorted(
        total_rows,
        key=lambda row: (str(row.get("종목카테고리", "")), str(row.get("종목코드", ""))),
    )
    rows.extend(make_appended_category_rows(category_rows))
    write_csv(ALL_STOCK_TOTAL_PATH, ALL_STOCK_TOTAL_COLUMNS, rows)


def make_appended_category_rows(
    category_rows: Iterable[dict[str, object]],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for row in category_rows:
        rows.append(
            {
                "행구분": "카테고리요약",
                "종목카테고리": row.get("종목카테고리", ""),
                "종목코드": "",
                "종목명": "",
                "매매횟수": row.get("매매횟수", 0),
                "최초매수일": "",
                "최종매도일": "",
                "소요기간": "",
                "총매수금액": row.get("총매수금액", 0),
                "총매도금액": row.get("총매도금액", 0),
                "수익금": row.get("수익금", 0),
                "수익율": row.get("수익률", 0),
                "성공매매횟수": row.get("성공매매횟수", 0),
                "성공률": row.get("성공률", 0),
            }
        )
    return rows


def first_value(rows: list[dict[str, object]], column: str) -> str:
    return str(rows[0].get(column, "")) if rows else ""


def last_value(rows: list[dict[str, object]], column: str) -> str:
    return str(rows[-1].get(column, "")) if rows else ""


def write_csv(
    path: Path,
    columns: tuple[str, ...],
    rows: Iterable[dict[str, object]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


if __name__ == "__main__":
    main()
