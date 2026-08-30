from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

import f_strategy_1
from f_simulation import DailyBar, SimulationConfig, _trade_summary_rows, run_simulation


DATA_DIR = Path(r"D:\coding\data\stocks_csv_kiwoom")
BASE_OUTPUT_DIR = Path(r"D:\coding\F_method")
OUTPUT_TAG = "kiwoom"
BUY_AMOUNT = 1_000_000
START_DATE = "0000-00-00"
BREAKOUT_OUTPUT_DIR = BASE_OUTPUT_DIR / "simulation_breakout_high"
BREAKOUT_RATIOS = (0.45, 0.475, 0.50, 0.525, 0.55, 0.575, 0.60)
BREAKOUT_PLAN_NAMES = ("원안", "3안", "5안")
TOTAL_CATEGORY = "전체"

BASE_SELL_MULTIPLIERS = (1.05, 1.10, 1.15, 1.20, 1.25)
BASE_SELL_QUANTITY_RATIOS = {
    1: 0.20,
    2: 0.25,
    3: 0.333333333,
    4: 0.50,
    5: 1.00,
}
SEARCH_CONFIGS = {
    "sell1": {
        "index": 0,
        "label": "매도가1",
        "values": (
            1.03,
            1.035,
            1.04,
            1.045,
            1.05,
            1.055,
            1.06,
            1.065,
            1.07,
            1.075,
            1.08,
            1.085,
            1.09,
            1.095,
            1.099,
        ),
    },
    "sell2": {
        "index": 1,
        "label": "매도가2",
        "values": (
            1.08,
            1.085,
            1.09,
            1.095,
            1.10,
            1.105,
            1.11,
            1.115,
            1.12,
            1.125,
            1.13,
            1.135,
            1.14,
            1.145,
            1.149,
        ),
    },
    "sell3": {
        "index": 2,
        "label": "매도가3",
        "values": (
            1.13,
            1.135,
            1.14,
            1.145,
            1.15,
            1.155,
            1.16,
            1.165,
            1.17,
            1.175,
            1.18,
            1.185,
            1.19,
            1.195,
            1.199,
        ),
    },
    "sell4": {
        "index": 3,
        "label": "매도가4",
        "values": (
            1.18,
            1.185,
            1.19,
            1.195,
            1.20,
            1.205,
            1.21,
            1.215,
            1.22,
            1.225,
            1.23,
            1.235,
            1.24,
            1.245,
            1.249,
        ),
    },
    "sell5": {
        "index": 4,
        "label": "매도가5",
        "values": (
            1.23,
            1.235,
            1.24,
            1.245,
            1.25,
            1.255,
            1.26,
            1.265,
            1.27,
            1.275,
            1.28,
            1.285,
            1.29,
            1.295,
            1.299,
        ),
    },
}
PLAN_CONFIGS = {
    "원안": (1.05, 1.10, 1.15, 1.20, 1.25),
    "1안": (1.13, 1.18, 1.23, 1.28, 1.33),
    "2안": (1.13, 1.18, 1.23, 1.28, 1.33),
    "3안": (1.13, 1.18, 1.23, 1.28, 1.33),
    "4안": (1.13, 1.18, 1.23, 1.28, 1.33),
    "5안": (1.13, 1.18, 1.23, 1.28, 1.33),
    "6안": (1.13, 1.18, 1.23, 1.28, 1.33),
    "7안": (1.13, 1.18, 1.23, 1.28, 1.33),
    "8안": (1.13, 1.18, 1.23, 1.28, 1.33),
    "9안": (1.13, 1.18, 1.23, 1.28, 1.33),
    "10안": (1.13, 1.18, 1.23, 1.28, 1.33),
    "11안": (1.13, 1.18, 1.23, 1.28, 1.33),
    "12안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "13안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "14안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "15안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "16안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "17안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "18안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "19안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "20안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "21안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "22안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "23안": (1.21, 1.26, 1.31, 1.36, 1.41),
    "24안": (1.21, 1.26, 1.31, 1.36, 1.41),
}
PLAN_MA_MULTIPLIERS = {
    "원안": 1.00,
    "1안": 1.20,
    "2안": 1.20,
    "3안": 1.20,
    "4안": 1.20,
    "5안": 1.20,
    "6안": 1.20,
    "7안": 1.20,
    "8안": 1.20,
    "9안": 1.14,
    "10안": 1.14,
    "11안": 1.14,
    "12안": 1.14,
    "13안": 1.14,
    "14안": 1.14,
    "15안": 1.14,
    "16안": 1.14,
    "17안": 1.20,
    "18안": 1.20,
    "19안": 1.20,
    "20안": 1.20,
    "21안": 1.20,
    "22안": 1.20,
    "23안": 1.20,
    "24안": 1.20,
}
PLAN_SELL_QUANTITY_RATIOS = {
    "원안": dict(BASE_SELL_QUANTITY_RATIOS),
    "1안": {1: 0.150, 2: 0.247, 3: 0.328, 4: 0.488, 5: 1.000},
    "2안": {1: 0.100, 2: 0.256, 3: 0.343, 4: 0.523, 5: 1.000},
    "3안": {1: 0.150, 2: 0.271, 3: 0.371, 4: 0.590, 5: 1.000},
    "4안": {1: 0.150, 2: 0.294, 3: 0.417, 4: 0.714, 5: 1.000},
    "5안": {1: 0.150, 2: 0.353, 3: 0.545, 4: 0.600, 5: 1.000},
    "6안": {1: 0.100, 2: 0.289, 3: 0.406, 4: 0.684, 5: 1.000},
    "7안": {1: 0.100, 2: 0.333, 3: 0.500, 4: 0.667, 5: 1.000},
    "8안": {1: 0.100, 2: 0.367, 3: 0.579, 4: 0.625, 5: 1.000},
    "9안": {1: 0.150, 2: 0.247, 3: 0.328, 4: 0.488, 5: 1.000},
    "10안": {1: 0.100, 2: 0.256, 3: 0.343, 4: 0.523, 5: 1.000},
    "11안": {1: 0.150, 2: 0.271, 3: 0.371, 4: 0.590, 5: 1.000},
    "12안": {1: 0.150, 2: 0.294, 3: 0.417, 4: 0.714, 5: 1.000},
    "13안": {1: 0.150, 2: 0.353, 3: 0.545, 4: 0.600, 5: 1.000},
    "14안": {1: 0.100, 2: 0.289, 3: 0.406, 4: 0.684, 5: 1.000},
    "15안": {1: 0.100, 2: 0.333, 3: 0.500, 4: 0.667, 5: 1.000},
    "16안": {1: 0.100, 2: 0.367, 3: 0.579, 4: 0.625, 5: 1.000},
    "17안": {1: 0.100, 2: 0.247, 3: 0.328, 4: 0.488, 5: 1.000},
    "18안": {1: 0.100, 2: 0.256, 3: 0.343, 4: 0.523, 5: 1.000},
    "19안": {1: 0.100, 2: 0.271, 3: 0.371, 4: 0.590, 5: 1.000},
    "20안": {1: 0.100, 2: 0.294, 3: 0.417, 4: 0.714, 5: 1.000},
    "21안": {1: 0.100, 2: 0.353, 3: 0.545, 4: 0.600, 5: 1.000},
    "22안": {1: 0.100, 2: 0.289, 3: 0.406, 4: 0.684, 5: 1.000},
    "23안": {1: 0.100, 2: 0.333, 3: 0.500, 4: 0.667, 5: 1.000},
    "24안": {1: 0.100, 2: 0.367, 3: 0.579, 4: 0.625, 5: 1.000},
}
MA_MULTIPLIERS = (0.98, 0.99, 1.01, 1.02, 1.03, 1.04, 1.05, 1.06, 1.07)
MA_CONFIGS = {
    "ma20": {"field": "ma20", "label": "20일선", "values": MA_MULTIPLIERS},
    "ma60": {"field": "ma60", "label": "60일선", "values": MA_MULTIPLIERS},
    "ma120": {"field": "ma120", "label": "120일선", "values": MA_MULTIPLIERS},
}

ALL_STOCK_COLUMNS = (
    "변수명",
    "변수값",
    "종목카테고리",
    "종목코드",
    "종목명",
    "매매횟수",
    "총매수금액",
    "총매도금액",
    "수익금",
    "수익율",
    "성공매매횟수",
    "성공률",
)

CATEGORY_COLUMNS = (
    "변수명",
    "변수값",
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

ERROR_COLUMNS = ("변수명", "변수값", "종목코드", "파일", "오류")

PLAN_ALL_STOCK_COLUMNS = (
    "비교명",
    "조합명",
    "매도가1",
    "매도가2",
    "매도가3",
    "매도가4",
    "매도가5",
    "20일선",
    "60일선",
    "120일선",
    "매도가1 비율",
    "매도가2 비율",
    "매도가3 비율",
    "매도가4 비율",
    "매도가5 비율",
    "종목카테고리",
    "종목코드",
    "종목명",
    "매매횟수",
    "총매수금액",
    "총매도금액",
    "수익금",
    "수익율",
    "성공매매횟수",
    "성공률",
)

PLAN_CATEGORY_COLUMNS = (
    "비교명",
    "조합명",
    "매도가1",
    "매도가2",
    "매도가3",
    "매도가4",
    "매도가5",
    "20일선",
    "60일선",
    "120일선",
    "매도가1 비율",
    "매도가2 비율",
    "매도가3 비율",
    "매도가4 비율",
    "매도가5 비율",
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

PLAN_ERROR_COLUMNS = ("비교명", "조합명", "종목코드", "파일", "오류")

PLAN_COMPARISON_COLUMNS = (
    "카테고리",
    "종목명",
    "원안 매수금액",
    "원안 매도금액",
    "원안 수익금",
    "원안 수익률",
    "1안 매수금액",
    "1안 매도금액",
    "1안 수익금",
    "1안 수익률",
)

BREAKOUT_ALL_STOCK_COLUMNS = (
    "변수명",
    "첫매수기준비율",
    "매매안",
    "매도가1",
    "매도가2",
    "매도가3",
    "매도가4",
    "매도가5",
    "20일선",
    "60일선",
    "120일선",
    "매도가1 비율",
    "매도가2 비율",
    "매도가3 비율",
    "매도가4 비율",
    "매도가5 비율",
    "종목카테고리",
    "종목코드",
    "종목명",
    "매매횟수",
    "총매수금액",
    "총매도금액",
    "수익금",
    "수익율",
    "성공매매횟수",
    "성공률",
)

BREAKOUT_CATEGORY_COLUMNS = (
    "변수명",
    "첫매수기준비율",
    "매매안",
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

BREAKOUT_ERROR_COLUMNS = ("비교명", "첫매수기준비율", "매매안", "종목코드", "파일", "오류")


@dataclass(frozen=True)
class SearchSpec:
    key: str
    label: str
    index: int
    values: tuple[float, ...]

    @property
    def output_dir(self) -> Path:
        tag = f"{OUTPUT_TAG}_" if OUTPUT_TAG else ""
        return BASE_OUTPUT_DIR / f"simulation_search_{tag}{self.key}"

    @property
    def chart_dir(self) -> Path:
        return self.output_dir / "charts"

    @property
    def all_stock_path(self) -> Path:
        return self.output_dir / f"{self.key}_search_all_stock_summary.csv"

    @property
    def category_path(self) -> Path:
        return self.output_dir / f"{self.key}_search_category_summary.csv"

    @property
    def error_path(self) -> Path:
        return self.output_dir / f"{self.key}_search_errors.csv"


@dataclass(frozen=True)
class PlanSpec:
    key: str = "sell_plans"
    label: str = "매도가조합"
    values: tuple[str, ...] = tuple(PLAN_CONFIGS.keys())

    @property
    def output_dir(self) -> Path:
        tag = f"{OUTPUT_TAG}_" if OUTPUT_TAG else ""
        return BASE_OUTPUT_DIR / f"simulation_search_{tag}sell_plans"

    @property
    def chart_dir(self) -> Path:
        return self.output_dir / "charts"

    @property
    def all_stock_path(self) -> Path:
        return self.output_dir / "sell_plans_search_all_stock_summary.csv"

    @property
    def category_path(self) -> Path:
        return self.output_dir / "sell_plans_search_category_summary.csv"

    @property
    def error_path(self) -> Path:
        return self.output_dir / "sell_plans_search_errors.csv"

    @property
    def comparison_path(self) -> Path:
        return self.output_dir / "sell_plans_original_vs_1an_summary.csv"


@dataclass(frozen=True)
class BreakoutSpec:
    key: str = "breakout_high"
    label: str = "첫매수기준비율"
    ratios: tuple[float, ...] = BREAKOUT_RATIOS
    plans: tuple[str, ...] = BREAKOUT_PLAN_NAMES

    @property
    def output_dir(self) -> Path:
        return BREAKOUT_OUTPUT_DIR

    @property
    def chart_dir(self) -> Path:
        return self.output_dir / "graphs"

    @property
    def all_stock_path(self) -> Path:
        return self.output_dir / "breakout_high_summary_by_stock.csv"

    @property
    def category_path(self) -> Path:
        return self.output_dir / "breakout_high_summary_by_category.csv"

    @property
    def error_path(self) -> Path:
        return self.output_dir / "breakout_high_errors.csv"


@dataclass(frozen=True)
class MaSpec:
    key: str
    label: str
    field: str
    values: tuple[float, ...]

    @property
    def output_dir(self) -> Path:
        tag = f"{OUTPUT_TAG}_" if OUTPUT_TAG else ""
        return BASE_OUTPUT_DIR / f"simulation_search_{tag}{self.key}"

    @property
    def chart_dir(self) -> Path:
        return self.output_dir / "charts"

    @property
    def all_stock_path(self) -> Path:
        return self.output_dir / f"{self.key}_search_all_stock_summary.csv"

    @property
    def category_path(self) -> Path:
        return self.output_dir / f"{self.key}_search_category_summary.csv"

    @property
    def error_path(self) -> Path:
        return self.output_dir / f"{self.key}_search_errors.csv"


@dataclass(frozen=True)
class StockInput:
    code: str
    name: str
    category: str
    bars: list[DailyBar]
    path: Path


def main() -> None:
    global DATA_DIR, OUTPUT_TAG
    args = parse_args()
    DATA_DIR = Path(args.data_dir)
    OUTPUT_TAG = args.output_tag.strip()
    print(f"입력 데이터 폴더: {DATA_DIR}")
    print(f"결과 폴더 태그: {OUTPUT_TAG or '(없음)'}")
    if args.target == "breakout_high":
        breakout_spec = BreakoutSpec()
        if args.charts_only:
            rebuild_breakout_charts_only(breakout_spec)
        else:
            run_breakout_search(breakout_spec)
        return
    if args.target == "plans":
        plan_spec = PlanSpec()
        if args.charts_only:
            rebuild_plan_charts_only(plan_spec)
        else:
            run_plan_search(plan_spec)
        return
    if args.target in ("ma20", "ma60", "ma120", "ma_all"):
        specs = selected_ma_specs(args.target)
        for spec in specs:
            if args.charts_only:
                rebuild_charts_only(spec)
            else:
                run_ma_search(spec)
        return

    specs = selected_specs(args.target)
    for spec in specs:
        if args.charts_only:
            rebuild_charts_only(spec)
        else:
            run_search(spec)


def run_search(spec: SearchSpec) -> None:
    spec.output_dir.mkdir(parents=True, exist_ok=True)
    spec.chart_dir.mkdir(parents=True, exist_ok=True)

    all_stock_rows: list[dict[str, object]] = []
    errors: list[dict[str, object]] = []
    category_stats = make_empty_category_stats(spec)

    csv_paths = sorted(DATA_DIR.glob("*.csv"))
    for index, csv_path in enumerate(csv_paths, start=1):
        try:
            stock = load_stock_csv(csv_path)
            if not stock.bars:
                raise ValueError("사용 가능한 OHLC 데이터가 없습니다.")
        except Exception as exc:
            errors.append(
                {
                    "비교명": spec.label,
                    "조합명": "",
                    "종목코드": csv_path.stem,
                    "파일": str(csv_path),
                    "오류": str(exc),
                }
            )
            print(
                f"[{spec.key}] [{index}/{len(csv_paths)}] "
                f"load failed {csv_path.name}: {exc}"
            )
            continue

        for value in spec.values:
            try:
                set_sell_multipliers(spec, value)
                result = run_simulation(
                    stock.bars,
                    SimulationConfig(
                        start_date=START_DATE,
                        buy_amount=BUY_AMOUNT,
                        code=stock.code,
                        name=stock.name,
                    ),
                )
                complete_rows = completed_trade_rows(result)
                stock_row = make_stock_result_row(spec, stock, value, complete_rows)
                all_stock_rows.append(stock_row)
                update_category_stats(category_stats, stock_row, complete_rows)
            except Exception as exc:
                errors.append(
                    {
                        "변수명": spec.label,
                        "변수값": value,
                        "종목코드": stock.code,
                        "파일": str(stock.path),
                        "오류": str(exc),
                    }
                )
                print(
                    f"[{spec.key}] [{index}/{len(csv_paths)}] failed "
                    f"{stock.code} value={value}: {exc}"
                )

        print(f"[{spec.key}] [{index}/{len(csv_paths)}] done {stock.code} {stock.name}")

    category_rows = make_category_rows(spec, category_stats)
    write_csv(spec.all_stock_path, ALL_STOCK_COLUMNS, all_stock_rows)
    write_csv(spec.category_path, CATEGORY_COLUMNS, category_rows)
    write_csv(spec.error_path, ERROR_COLUMNS, errors)
    draw_category_charts(spec, category_rows)

    print(f"[{spec.key}] all_stock_summary: {spec.all_stock_path}")
    print(f"[{spec.key}] category_summary: {spec.category_path}")
    print(f"[{spec.key}] charts: {spec.chart_dir}")
    print(f"[{spec.key}] errors: {spec.error_path}")


def rebuild_charts_only(spec: SearchSpec) -> None:
    spec.chart_dir.mkdir(parents=True, exist_ok=True)
    if not spec.category_path.exists():
        raise FileNotFoundError(f"카테고리 요약 CSV가 없습니다: {spec.category_path}")
    category_rows = read_csv(spec.category_path)
    draw_category_charts(spec, category_rows)
    print(f"[{spec.key}] category_summary: {spec.category_path}")
    print(f"[{spec.key}] charts: {spec.chart_dir}")


def run_plan_search(spec: PlanSpec) -> None:
    spec.output_dir.mkdir(parents=True, exist_ok=True)
    spec.chart_dir.mkdir(parents=True, exist_ok=True)

    all_stock_rows: list[dict[str, object]] = []
    errors: list[dict[str, object]] = []
    category_stats = make_empty_plan_category_stats(spec)
    comparison_by_stock: dict[str, dict[str, object]] = {}

    csv_paths = sorted(DATA_DIR.glob("*.csv"))
    for index, csv_path in enumerate(csv_paths, start=1):
        try:
            stock = load_stock_csv(csv_path)
            if not stock.bars:
                raise ValueError("사용 가능한 OHLC 데이터가 없습니다.")
        except Exception as exc:
            errors.append(
                {
                    "변수명": spec.label,
                    "변수값": "",
                    "종목코드": csv_path.stem,
                    "파일": str(csv_path),
                    "오류": str(exc),
                }
            )
            print(
                f"[{spec.key}] [{index}/{len(csv_paths)}] "
                f"load failed {csv_path.name}: {exc}"
            )
            continue

        for plan_name in spec.values:
            try:
                set_plan_multipliers(plan_name)
                plan_stock = replace_stock_bars(
                    stock,
                    adjust_all_ma_bars(
                        stock.bars,
                        PLAN_MA_MULTIPLIERS.get(plan_name, 1.0),
                    ),
                )
                result = run_simulation(
                    plan_stock.bars,
                    SimulationConfig(
                        start_date=START_DATE,
                        buy_amount=BUY_AMOUNT,
                        code=plan_stock.code,
                        name=plan_stock.name,
                    ),
                )
                complete_rows = completed_trade_rows(result)
                stock_row = make_plan_stock_result_row(
                    spec,
                    plan_stock,
                    plan_name,
                    complete_rows,
                )
                all_stock_rows.append(stock_row)
                update_plan_category_stats(category_stats, stock_row, complete_rows)
                comparison_item = comparison_by_stock.setdefault(
                    plan_stock.code,
                    {
                        "카테고리": plan_stock.category,
                        "종목명": plan_stock.name,
                    },
                )
                comparison_item[plan_name] = stock_row
            except Exception as exc:
                errors.append(
                    {
                        "비교명": spec.label,
                        "조합명": plan_name,
                        "종목코드": stock.code,
                        "파일": str(stock.path),
                        "오류": str(exc),
                    }
                )
                print(
                    f"[{spec.key}] [{index}/{len(csv_paths)}] failed "
                    f"{stock.code} plan={plan_name}: {exc}"
                )

        print(f"[{spec.key}] [{index}/{len(csv_paths)}] done {stock.code} {stock.name}")

    category_rows = make_plan_category_rows(spec, category_stats)
    comparison_rows = make_plan_comparison_rows(comparison_by_stock)
    write_csv(spec.all_stock_path, PLAN_ALL_STOCK_COLUMNS, all_stock_rows)
    write_csv(spec.category_path, PLAN_CATEGORY_COLUMNS, category_rows)
    write_csv(spec.comparison_path, PLAN_COMPARISON_COLUMNS, comparison_rows)
    write_csv(spec.error_path, PLAN_ERROR_COLUMNS, errors)
    draw_plan_category_charts(spec, category_rows)

    print(f"[{spec.key}] all_stock_summary: {spec.all_stock_path}")
    print(f"[{spec.key}] category_summary: {spec.category_path}")
    print(f"[{spec.key}] comparison_summary: {spec.comparison_path}")
    print(f"[{spec.key}] charts: {spec.chart_dir}")
    print(f"[{spec.key}] errors: {spec.error_path}")


def run_breakout_search(spec: BreakoutSpec) -> None:
    spec.output_dir.mkdir(parents=True, exist_ok=True)
    spec.chart_dir.mkdir(parents=True, exist_ok=True)

    all_stock_rows: list[dict[str, object]] = []
    errors: list[dict[str, object]] = []
    category_stats = make_empty_breakout_category_stats(spec)

    csv_paths = sorted(DATA_DIR.glob("*.csv"))
    for index, csv_path in enumerate(csv_paths, start=1):
        try:
            stock = load_stock_csv(csv_path)
            if not stock.bars:
                raise ValueError("사용 가능한 OHLC 데이터가 없습니다.")
        except Exception as exc:
            errors.append(
                {
                    "비교명": spec.label,
                    "첫매수기준비율": "",
                    "매매안": "",
                    "종목코드": csv_path.stem,
                    "파일": str(csv_path),
                    "오류": str(exc),
                }
            )
            print(
                f"[{spec.key}] [{index}/{len(csv_paths)}] "
                f"load failed {csv_path.name}: {exc}"
            )
            continue

        for ratio in spec.ratios:
            for plan_name in spec.plans:
                try:
                    ma_multiplier = set_default_from_sell_method(plan_name)
                    plan_stock = replace_stock_bars(
                        stock,
                        adjust_all_ma_bars(stock.bars, ma_multiplier),
                    )
                    result = run_simulation(
                        plan_stock.bars,
                        SimulationConfig(
                            start_date=START_DATE,
                            buy_amount=BUY_AMOUNT,
                            code=plan_stock.code,
                            name=plan_stock.name,
                            breakout_entry_ratio=float(ratio),
                        ),
                    )
                    complete_rows = completed_trade_rows(result)
                    stock_row = make_breakout_stock_result_row(
                        spec,
                        plan_stock,
                        ratio,
                        plan_name,
                        complete_rows,
                    )
                    all_stock_rows.append(stock_row)
                    update_breakout_category_stats(
                        category_stats,
                        stock_row,
                        complete_rows,
                    )
                except Exception as exc:
                    errors.append(
                        {
                            "비교명": spec.label,
                            "첫매수기준비율": ratio,
                            "매매안": plan_name,
                            "종목코드": stock.code,
                            "파일": str(stock.path),
                            "오류": str(exc),
                        }
                    )
                    print(
                        f"[{spec.key}] [{index}/{len(csv_paths)}] failed "
                        f"{stock.code} ratio={ratio} plan={plan_name}: {exc}"
                    )

        print(f"[{spec.key}] [{index}/{len(csv_paths)}] done {stock.code} {stock.name}")

    category_rows = make_breakout_category_rows(spec, category_stats)
    write_csv(spec.all_stock_path, BREAKOUT_ALL_STOCK_COLUMNS, all_stock_rows)
    write_csv(spec.category_path, BREAKOUT_CATEGORY_COLUMNS, category_rows)
    write_csv(spec.error_path, BREAKOUT_ERROR_COLUMNS, errors)
    draw_breakout_category_charts(spec, category_rows)

    print(f"[{spec.key}] all_stock_summary: {spec.all_stock_path}")
    print(f"[{spec.key}] category_summary: {spec.category_path}")
    print(f"[{spec.key}] charts: {spec.chart_dir}")
    print(f"[{spec.key}] errors: {spec.error_path}")


def run_ma_search(spec: MaSpec) -> None:
    spec.output_dir.mkdir(parents=True, exist_ok=True)
    spec.chart_dir.mkdir(parents=True, exist_ok=True)

    all_stock_rows: list[dict[str, object]] = []
    errors: list[dict[str, object]] = []
    category_stats = make_empty_category_stats(spec)

    set_default_sell_price_multipliers(tuple(BASE_SELL_MULTIPLIERS))
    set_default_sell_quantity_ratios(BASE_SELL_QUANTITY_RATIOS)
    csv_paths = sorted(DATA_DIR.glob("*.csv"))
    for index, csv_path in enumerate(csv_paths, start=1):
        try:
            stock = load_stock_csv(csv_path)
            if not stock.bars:
                raise ValueError("사용 가능한 OHLC 데이터가 없습니다.")
        except Exception as exc:
            errors.append(
                {
                    "변수명": spec.label,
                    "변수값": "",
                    "종목코드": csv_path.stem,
                    "파일": str(csv_path),
                    "오류": str(exc),
                }
            )
            print(
                f"[{spec.key}] [{index}/{len(csv_paths)}] "
                f"load failed {csv_path.name}: {exc}"
            )
            continue

        for value in spec.values:
            try:
                set_default_sell_price_multipliers(tuple(BASE_SELL_MULTIPLIERS))
                set_default_sell_quantity_ratios(BASE_SELL_QUANTITY_RATIOS)
                adjusted_stock = replace_stock_bars(
                    stock,
                    adjust_ma_bars(stock.bars, spec.field, value),
                )
                result = run_simulation(
                    adjusted_stock.bars,
                    SimulationConfig(
                        start_date=START_DATE,
                        buy_amount=BUY_AMOUNT,
                        code=adjusted_stock.code,
                        name=adjusted_stock.name,
                    ),
                )
                complete_rows = completed_trade_rows(result)
                stock_row = make_stock_result_row(spec, adjusted_stock, value, complete_rows)
                all_stock_rows.append(stock_row)
                update_category_stats(category_stats, stock_row, complete_rows)
            except Exception as exc:
                errors.append(
                    {
                        "변수명": spec.label,
                        "변수값": value,
                        "종목코드": stock.code,
                        "파일": str(stock.path),
                        "오류": str(exc),
                    }
                )
                print(
                    f"[{spec.key}] [{index}/{len(csv_paths)}] failed "
                    f"{stock.code} value={value}: {exc}"
                )

        print(f"[{spec.key}] [{index}/{len(csv_paths)}] done {stock.code} {stock.name}")

    category_rows = make_category_rows(spec, category_stats)
    write_csv(spec.all_stock_path, ALL_STOCK_COLUMNS, all_stock_rows)
    write_csv(spec.category_path, CATEGORY_COLUMNS, category_rows)
    write_csv(spec.error_path, ERROR_COLUMNS, errors)
    draw_category_charts(spec, category_rows)

    print(f"[{spec.key}] all_stock_summary: {spec.all_stock_path}")
    print(f"[{spec.key}] category_summary: {spec.category_path}")
    print(f"[{spec.key}] charts: {spec.chart_dir}")
    print(f"[{spec.key}] errors: {spec.error_path}")


def rebuild_plan_charts_only(spec: PlanSpec) -> None:
    spec.chart_dir.mkdir(parents=True, exist_ok=True)
    if not spec.category_path.exists():
        raise FileNotFoundError(f"카테고리 요약 CSV가 없습니다: {spec.category_path}")
    category_rows = read_csv(spec.category_path)
    draw_plan_category_charts(spec, category_rows)
    print(f"[{spec.key}] category_summary: {spec.category_path}")
    print(f"[{spec.key}] charts: {spec.chart_dir}")


def rebuild_breakout_charts_only(spec: BreakoutSpec) -> None:
    spec.chart_dir.mkdir(parents=True, exist_ok=True)
    if not spec.category_path.exists():
        raise FileNotFoundError(f"카테고리 요약 CSV가 없습니다: {spec.category_path}")
    category_rows = read_csv(spec.category_path)
    draw_breakout_category_charts(spec, category_rows)
    print(f"[{spec.key}] category_summary: {spec.category_path}")
    print(f"[{spec.key}] charts: {spec.chart_dir}")


def selected_specs(target: str) -> list[SearchSpec]:
    keys = ("sell1", "sell2", "sell3", "sell4", "sell5") if target == "all" else (target,)
    return [make_search_spec(key) for key in keys]


def selected_ma_specs(target: str) -> list[MaSpec]:
    keys = ("ma20", "ma60", "ma120") if target == "ma_all" else (target,)
    return [make_ma_spec(key) for key in keys]


def make_search_spec(key: str) -> SearchSpec:
    config = SEARCH_CONFIGS[key]
    return SearchSpec(
        key=key,
        label=str(config["label"]),
        index=int(config["index"]),
        values=tuple(float(value) for value in config["values"]),
    )


def make_ma_spec(key: str) -> MaSpec:
    config = MA_CONFIGS[key]
    return MaSpec(
        key=key,
        label=str(config["label"]),
        field=str(config["field"]),
        values=tuple(float(value) for value in config["values"]),
    )


def set_sell_multipliers(spec: SearchSpec, value: float) -> None:
    multipliers = list(BASE_SELL_MULTIPLIERS)
    multipliers[spec.index] = float(value)
    set_default_sell_price_multipliers(tuple(multipliers))
    set_default_sell_quantity_ratios(BASE_SELL_QUANTITY_RATIOS)


def set_plan_multipliers(plan_name: str) -> None:
    set_default_sell_price_multipliers(tuple(PLAN_CONFIGS[plan_name]))
    set_default_sell_quantity_ratios(PLAN_SELL_QUANTITY_RATIOS[plan_name])


def set_default_from_sell_method(plan_name: str) -> float:
    config = f_strategy_1.SELL_METHOD_CONFIGS[plan_name]
    set_default_sell_price_multipliers(tuple(config["sell_price_multipliers"]))
    set_default_sell_quantity_ratios(dict(config["sell_quantity_ratios"]))
    return float(config.get("ma_multiplier", 1.0))


def set_default_sell_price_multipliers(multipliers: tuple[float, ...]) -> None:
    f_strategy_1.SELL_METHOD_CONFIGS[f_strategy_1.DEFAULT_SELL_METHOD][
        "sell_price_multipliers"
    ] = tuple(multipliers)


def set_default_sell_quantity_ratios(ratios: dict[int, float]) -> None:
    f_strategy_1.SELL_METHOD_CONFIGS[f_strategy_1.DEFAULT_SELL_METHOD][
        "sell_quantity_ratios"
    ] = dict(ratios)


def load_stock_csv(path: Path) -> StockInput:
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

    return StockInput(
        code=code,
        name=name,
        category=category or "미분류",
        bars=bars,
        path=path,
    )


def replace_stock_bars(stock: StockInput, bars: list[DailyBar]) -> StockInput:
    return StockInput(
        code=stock.code,
        name=stock.name,
        category=stock.category,
        bars=bars,
        path=stock.path,
    )


def adjust_ma_bars(
    bars: list[DailyBar],
    field: str,
    multiplier: float,
) -> list[DailyBar]:
    adjusted: list[DailyBar] = []
    for bar in bars:
        ma20 = bar.ma20
        ma60 = bar.ma60
        ma120 = bar.ma120
        if field == "ma20" and ma20 > 0:
            ma20 = int(ma20 * multiplier)
        elif field == "ma60" and ma60 > 0:
            ma60 = int(ma60 * multiplier)
        elif field == "ma120" and ma120 > 0:
            ma120 = int(ma120 * multiplier)
        adjusted.append(
            DailyBar(
                trading_date=bar.trading_date,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                ma20=ma20,
                ma60=ma60,
                ma120=ma120,
            )
        )
    return adjusted


def adjust_all_ma_bars(
    bars: list[DailyBar],
    multiplier: float,
) -> list[DailyBar]:
    if multiplier == 1.0:
        return bars
    adjusted: list[DailyBar] = []
    for bar in bars:
        adjusted.append(
            DailyBar(
                trading_date=bar.trading_date,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                ma20=int(bar.ma20 * multiplier) if bar.ma20 > 0 else bar.ma20,
                ma60=int(bar.ma60 * multiplier) if bar.ma60 > 0 else bar.ma60,
                ma120=int(bar.ma120 * multiplier) if bar.ma120 > 0 else bar.ma120,
            )
        )
    return adjusted


def has_ohlc(row: dict[str, str]) -> bool:
    return all(
        clean_text(row.get(column))
        for column in ("날짜", "시가", "고가", "저가", "종가")
    )


def completed_trade_rows(result) -> list[dict[str, object]]:
    return [
        row
        for row in _trade_summary_rows(result)
        if str(row.get("매매회차", "")) != "합계"
    ]


def make_stock_result_row(
    spec: SearchSpec,
    stock: StockInput,
    value: float,
    complete_rows: list[dict[str, object]],
) -> dict[str, object]:
    buy_amount = sum(to_int(row.get("총매수금액")) for row in complete_rows)
    sell_amount = sum(to_int(row.get("총매도금액")) for row in complete_rows)
    profit = sell_amount - buy_amount
    trade_count = len(complete_rows)
    success_count = sum(1 for row in complete_rows if to_int(row.get("수익금")) > 0)
    return {
        "변수명": spec.label,
        "변수값": value,
        "종목카테고리": stock.category,
        "종목코드": stock.code,
        "종목명": stock.name,
        "매매횟수": trade_count,
        "총매수금액": buy_amount,
        "총매도금액": sell_amount,
        "수익금": profit,
        "수익율": profit / buy_amount if buy_amount > 0 else 0,
        "성공매매횟수": success_count,
        "성공률": success_count / trade_count if trade_count > 0 else 0,
    }


def make_empty_category_stats(spec: SearchSpec) -> dict[float, dict[str, dict[str, object]]]:
    return {value: {} for value in spec.values}


def make_empty_plan_category_stats(
    spec: PlanSpec,
) -> dict[str, dict[str, dict[str, object]]]:
    return {value: {} for value in spec.values}


def make_empty_breakout_category_stats(
    spec: BreakoutSpec,
) -> dict[float, dict[str, dict[str, dict[str, object]]]]:
    return {ratio: {plan: {} for plan in spec.plans} for ratio in spec.ratios}


def update_category_stats(
    stats: dict[float, dict[str, dict[str, object]]],
    stock_row: dict[str, object],
    complete_rows: list[dict[str, object]],
) -> None:
    value = float(stock_row["변수값"])
    category = str(stock_row["종목카테고리"])
    item = stats[value].setdefault(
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
    item["매매횟수"] = to_int(item["매매횟수"]) + to_int(stock_row["매매횟수"])
    item["총매수금액"] = to_int(item["총매수금액"]) + to_int(stock_row["총매수금액"])
    item["총매도금액"] = to_int(item["총매도금액"]) + to_int(stock_row["총매도금액"])
    item["수익금"] = to_int(item["수익금"]) + to_int(stock_row["수익금"])
    item["성공매매횟수"] = to_int(item["성공매매횟수"]) + sum(
        1 for row in complete_rows if to_int(row.get("수익금")) > 0
    )
    if to_int(stock_row["매매횟수"]) > 0:
        item["종목수익율목록"].append(float(stock_row["수익율"]))


def update_plan_category_stats(
    stats: dict[str, dict[str, dict[str, object]]],
    stock_row: dict[str, object],
    complete_rows: list[dict[str, object]],
) -> None:
    value = str(stock_row["조합명"])
    category = str(stock_row["종목카테고리"])
    item = stats[value].setdefault(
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
    item["매매횟수"] = to_int(item["매매횟수"]) + to_int(stock_row["매매횟수"])
    item["총매수금액"] = to_int(item["총매수금액"]) + to_int(stock_row["총매수금액"])
    item["총매도금액"] = to_int(item["총매도금액"]) + to_int(stock_row["총매도금액"])
    item["수익금"] = to_int(item["수익금"]) + to_int(stock_row["수익금"])
    item["성공매매횟수"] = to_int(item["성공매매횟수"]) + sum(
        1 for row in complete_rows if to_int(row.get("수익금")) > 0
    )
    if to_int(stock_row["매매횟수"]) > 0:
        item["종목수익율목록"].append(float(stock_row["수익율"]))


def update_breakout_category_stats(
    stats: dict[float, dict[str, dict[str, dict[str, object]]]],
    stock_row: dict[str, object],
    complete_rows: list[dict[str, object]],
) -> None:
    ratio = float(stock_row["첫매수기준비율"])
    plan_name = str(stock_row["매매안"])
    for category in (str(stock_row["종목카테고리"]), TOTAL_CATEGORY):
        item = stats[ratio][plan_name].setdefault(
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
        item["매매횟수"] = to_int(item["매매횟수"]) + to_int(stock_row["매매횟수"])
        item["총매수금액"] = to_int(item["총매수금액"]) + to_int(stock_row["총매수금액"])
        item["총매도금액"] = to_int(item["총매도금액"]) + to_int(stock_row["총매도금액"])
        item["수익금"] = to_int(item["수익금"]) + to_int(stock_row["수익금"])
        item["성공매매횟수"] = to_int(item["성공매매횟수"]) + sum(
            1 for row in complete_rows if to_int(row.get("수익금")) > 0
        )
        if to_int(stock_row["매매횟수"]) > 0:
            item["종목수익율목록"].append(float(stock_row["수익율"]))


def make_category_rows(
    spec: SearchSpec,
    stats: dict[float, dict[str, dict[str, object]]],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for value in spec.values:
        for category, item in sorted(stats[value].items()):
            trade_count = to_int(item["매매횟수"])
            rates = list(item["종목수익율목록"])
            rows.append(
                {
                    "변수명": spec.label,
                    "변수값": value,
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


def make_plan_stock_result_row(
    spec: PlanSpec,
    stock: StockInput,
    value: str,
    complete_rows: list[dict[str, object]],
) -> dict[str, object]:
    buy_amount = sum(to_int(row.get("총매수금액")) for row in complete_rows)
    sell_amount = sum(to_int(row.get("총매도금액")) for row in complete_rows)
    profit = sell_amount - buy_amount
    trade_count = len(complete_rows)
    success_count = sum(1 for row in complete_rows if to_int(row.get("수익금")) > 0)
    multipliers = PLAN_CONFIGS[value]
    ma_multiplier = PLAN_MA_MULTIPLIERS.get(value, 1.0)
    ratios = PLAN_SELL_QUANTITY_RATIOS[value]
    return {
        "비교명": spec.label,
        "조합명": value,
        "매도가1": multipliers[0],
        "매도가2": multipliers[1],
        "매도가3": multipliers[2],
        "매도가4": multipliers[3],
        "매도가5": multipliers[4],
        "20일선": ma_multiplier,
        "60일선": ma_multiplier,
        "120일선": ma_multiplier,
        "매도가1 비율": ratios[1],
        "매도가2 비율": ratios[2],
        "매도가3 비율": ratios[3],
        "매도가4 비율": ratios[4],
        "매도가5 비율": ratios[5],
        "종목카테고리": stock.category,
        "종목코드": stock.code,
        "종목명": stock.name,
        "매매횟수": trade_count,
        "총매수금액": buy_amount,
        "총매도금액": sell_amount,
        "수익금": profit,
        "수익율": profit / buy_amount if buy_amount > 0 else 0,
        "성공매매횟수": success_count,
        "성공률": success_count / trade_count if trade_count > 0 else 0,
    }


def make_breakout_stock_result_row(
    spec: BreakoutSpec,
    stock: StockInput,
    ratio: float,
    plan_name: str,
    complete_rows: list[dict[str, object]],
) -> dict[str, object]:
    buy_amount = sum(to_int(row.get("총매수금액")) for row in complete_rows)
    sell_amount = sum(to_int(row.get("총매도금액")) for row in complete_rows)
    profit = sell_amount - buy_amount
    trade_count = len(complete_rows)
    success_count = sum(1 for row in complete_rows if to_int(row.get("수익금")) > 0)
    config = f_strategy_1.SELL_METHOD_CONFIGS[plan_name]
    multipliers = tuple(config["sell_price_multipliers"])
    ma_multiplier = float(config.get("ma_multiplier", 1.0))
    ratios = dict(config["sell_quantity_ratios"])
    return {
        "변수명": spec.label,
        "첫매수기준비율": ratio,
        "매매안": plan_name,
        "매도가1": multipliers[0],
        "매도가2": multipliers[1],
        "매도가3": multipliers[2],
        "매도가4": multipliers[3],
        "매도가5": multipliers[4],
        "20일선": ma_multiplier,
        "60일선": ma_multiplier,
        "120일선": ma_multiplier,
        "매도가1 비율": ratios[1],
        "매도가2 비율": ratios[2],
        "매도가3 비율": ratios[3],
        "매도가4 비율": ratios[4],
        "매도가5 비율": ratios[5],
        "종목카테고리": stock.category,
        "종목코드": stock.code,
        "종목명": stock.name,
        "매매횟수": trade_count,
        "총매수금액": buy_amount,
        "총매도금액": sell_amount,
        "수익금": profit,
        "수익율": profit / buy_amount if buy_amount > 0 else 0,
        "성공매매횟수": success_count,
        "성공률": success_count / trade_count if trade_count > 0 else 0,
    }


def make_plan_category_rows(
    spec: PlanSpec,
    stats: dict[str, dict[str, dict[str, object]]],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for value in spec.values:
        for category, item in sorted(stats[value].items()):
            trade_count = to_int(item["매매횟수"])
            rates = list(item["종목수익율목록"])
            ma_multiplier = PLAN_MA_MULTIPLIERS.get(value, 1.0)
            ratios = PLAN_SELL_QUANTITY_RATIOS[value]
            rows.append(
                {
                    "비교명": spec.label,
                    "조합명": value,
                    "매도가1": PLAN_CONFIGS[value][0],
                    "매도가2": PLAN_CONFIGS[value][1],
                    "매도가3": PLAN_CONFIGS[value][2],
                    "매도가4": PLAN_CONFIGS[value][3],
                    "매도가5": PLAN_CONFIGS[value][4],
                    "20일선": ma_multiplier,
                    "60일선": ma_multiplier,
                    "120일선": ma_multiplier,
                    "매도가1 비율": ratios[1],
                    "매도가2 비율": ratios[2],
                    "매도가3 비율": ratios[3],
                    "매도가4 비율": ratios[4],
                    "매도가5 비율": ratios[5],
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


def make_breakout_category_rows(
    spec: BreakoutSpec,
    stats: dict[float, dict[str, dict[str, dict[str, object]]]],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for ratio in spec.ratios:
        for plan_name in spec.plans:
            for category, item in sorted(stats[ratio][plan_name].items()):
                trade_count = to_int(item["매매횟수"])
                rates = list(item["종목수익율목록"])
                rows.append(
                    {
                        "변수명": spec.label,
                        "첫매수기준비율": ratio,
                        "매매안": plan_name,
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


def make_plan_comparison_rows(
    comparison_by_stock: dict[str, dict[str, object]],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for item in sorted(
        comparison_by_stock.values(),
        key=lambda row: (str(row.get("카테고리", "")), str(row.get("종목명", ""))),
    ):
        original = dict(item.get("원안", {}))
        plan1 = dict(item.get("1안", {}))
        if not original or not plan1:
            continue
        rows.append(
            {
                "카테고리": item.get("카테고리", ""),
                "종목명": item.get("종목명", ""),
                "원안 매수금액": to_int(original.get("총매수금액")),
                "원안 매도금액": to_int(original.get("총매도금액")),
                "원안 수익금": to_int(original.get("수익금")),
                "원안 수익률": float(original.get("수익율", 0) or 0),
                "1안 매수금액": to_int(plan1.get("총매수금액")),
                "1안 매도금액": to_int(plan1.get("총매도금액")),
                "1안 수익금": to_int(plan1.get("수익금")),
                "1안 수익률": float(plan1.get("수익율", 0) or 0),
            }
        )
    return rows


def draw_category_charts(spec: SearchSpec, rows: list[dict[str, object]]) -> None:
    if not rows:
        return
    setup_korean_font()
    by_category: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        by_category.setdefault(str(row["종목카테고리"]), []).append(row)

    draw_combined_chart(spec, by_category)
    for category, category_rows in by_category.items():
        draw_single_category_chart(spec, category, category_rows)


def setup_korean_font() -> None:
    plt.rcParams["font.family"] = "Malgun Gothic"
    plt.rcParams["axes.unicode_minus"] = False


def draw_combined_chart(
    spec: SearchSpec,
    by_category: dict[str, list[dict[str, object]]],
) -> None:
    plt.figure(figsize=(14, 8))
    for category, rows in sorted(by_category.items()):
        ordered = sorted(rows, key=lambda row: float(row["변수값"]))
        plt.plot(
            [float(row["변수값"]) for row in ordered],
            [to_int(row["수익금"]) for row in ordered],
            marker="o",
            linewidth=1,
            label=category,
        )
    plt.title(f"{spec.label} 변수별 카테고리 수익금")
    plt.xlabel(f"{spec.label} 변수")
    plt.ylabel("수익금")
    plt.grid(True, alpha=0.3)
    plt.legend(fontsize=8, ncol=2)
    plt.tight_layout()
    plt.savefig(spec.chart_dir / f"{spec.key}_category_profit_amount_all.png", dpi=150)
    plt.close()


def draw_single_category_chart(
    spec: SearchSpec,
    category: str,
    rows: list[dict[str, object]],
) -> None:
    ordered = sorted(rows, key=lambda row: float(row["변수값"]))
    plt.figure(figsize=(9, 5))
    plt.plot(
        [float(row["변수값"]) for row in ordered],
        [to_int(row["수익금"]) for row in ordered],
        marker="o",
        linewidth=2,
    )
    plt.title(f"{category} - {spec.label} 변수별 수익금")
    plt.xlabel(f"{spec.label} 변수")
    plt.ylabel("수익금")
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig(spec.chart_dir / f"{safe_filename(category)}.png", dpi=150)
    plt.close()


def draw_plan_category_charts(spec: PlanSpec, rows: list[dict[str, object]]) -> None:
    if not rows:
        return
    setup_korean_font()
    by_category: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        by_category.setdefault(str(row["종목카테고리"]), []).append(row)

    draw_plan_combined_chart(spec, by_category)
    for category, category_rows in by_category.items():
        draw_plan_single_category_chart(spec, category, category_rows)


def draw_plan_combined_chart(
    spec: PlanSpec,
    by_category: dict[str, list[dict[str, object]]],
) -> None:
    plt.figure(figsize=(14, 8))
    order = {name: index for index, name in enumerate(spec.values)}
    for category, rows in sorted(by_category.items()):
        ordered = sorted(rows, key=lambda row: order[str(row["조합명"])])
        plt.plot(
            [str(row["조합명"]) for row in ordered],
            [to_int(row["수익금"]) for row in ordered],
            marker="o",
            linewidth=1,
            label=category,
        )
    plt.title("매도가 조합별 카테고리 수익금")
    plt.xlabel("매도가 조합")
    plt.ylabel("수익금")
    plt.grid(True, alpha=0.3)
    plt.legend(fontsize=8, ncol=2)
    plt.tight_layout()
    plt.savefig(spec.chart_dir / "sell_plans_category_profit_amount_all.png", dpi=150)
    plt.close()


def draw_plan_single_category_chart(
    spec: PlanSpec,
    category: str,
    rows: list[dict[str, object]],
) -> None:
    order = {name: index for index, name in enumerate(spec.values)}
    ordered = sorted(rows, key=lambda row: order[str(row["조합명"])])
    plt.figure(figsize=(9, 5))
    plt.plot(
        [str(row["조합명"]) for row in ordered],
        [to_int(row["수익금"]) for row in ordered],
        marker="o",
        linewidth=2,
    )
    plt.title(f"{category} - 매도가 조합별 수익금")
    plt.xlabel("매도가 조합")
    plt.ylabel("수익금")
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig(spec.chart_dir / f"{safe_filename(category)}.png", dpi=150)
    plt.close()


def draw_breakout_category_charts(
    spec: BreakoutSpec,
    rows: list[dict[str, object]],
) -> None:
    if not rows:
        return
    setup_korean_font()
    by_category: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        by_category.setdefault(str(row["종목카테고리"]), []).append(row)

    for category, category_rows in by_category.items():
        draw_breakout_single_category_chart(spec, category, category_rows)


def draw_breakout_single_category_chart(
    spec: BreakoutSpec,
    category: str,
    rows: list[dict[str, object]],
) -> None:
    plt.figure(figsize=(9, 5))
    for plan_name in spec.plans:
        plan_rows = [
            row for row in rows
            if str(row["매매안"]) == plan_name
        ]
        ordered = sorted(plan_rows, key=lambda row: float(row["첫매수기준비율"]))
        if not ordered:
            continue
        plt.plot(
            [float(row["첫매수기준비율"]) for row in ordered],
            [to_int(row["수익금"]) for row in ordered],
            marker="o",
            linewidth=2,
            label=plan_name,
        )
    plt.title(f"{category} - 첫 매수 기준비율별 수익금")
    plt.xlabel("첫 매수 기준비율")
    plt.ylabel("수익금")
    plt.xticks(list(spec.ratios), [str(value) for value in spec.ratios])
    plt.grid(True, alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(spec.chart_dir / f"{safe_filename(category)}.png", dpi=150)
    plt.close()


def safe_filename(value: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", value.strip())
    return cleaned or "미분류"


def clean_text(value: object) -> str:
    return str(value or "").strip()


def to_int(value: object) -> int:
    text = clean_text(value).replace(",", "")
    if not text:
        return 0
    return int(float(text))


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


def read_csv(path: Path) -> list[dict[str, object]]:
    with path.open("r", newline="", encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="매도가 변수 탐색 시뮬레이션 및 그래프 생성"
    )
    parser.add_argument(
        "--target",
        choices=(
            "sell1",
            "sell2",
            "sell3",
            "sell4",
            "sell5",
            "plans",
            "all",
            "ma20",
            "ma60",
            "ma120",
            "ma_all",
            "breakout_high",
        ),
        default="all",
        help=(
            "탐색할 변수입니다. 기본값 all은 sell1~sell5를 모두 실행합니다. "
            "plans는 원안/1안/2안/3안/4안 조합 비교입니다. "
            "ma20/ma60/ma120/ma_all은 이평선 매도가격 보정 실험입니다. "
            "breakout_high는 첫 매수 기준비율 실험입니다."
        ),
    )
    parser.add_argument(
        "--charts-only",
        "--graphs-only",
        action="store_true",
        help="기존 카테고리 요약 CSV를 읽어서 그래프만 다시 생성합니다.",
    )
    parser.add_argument(
        "--data-dir",
        default=str(DATA_DIR),
        help="시뮬레이션에 사용할 종목 CSV 폴더입니다. 기본값은 키움 수정주가 폴더입니다.",
    )
    parser.add_argument(
        "--output-tag",
        default=OUTPUT_TAG,
        help="결과 폴더명에 붙일 태그입니다. 기본값은 kiwoom입니다.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    main()
