from __future__ import annotations

import csv
import json
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Callable, Iterable


BASE_DIR = Path(__file__).resolve().parent
F_METHOD_DIR = BASE_DIR.parent
DATA_DIR = Path(r"D:\coding\data\stocks_csv_adjusted")
STATE_PATH = BASE_DIR / "f_stock_search_state.json"
MIN_REFERENCE_PRICE = 1_000

if str(F_METHOD_DIR) not in sys.path:
    sys.path.insert(0, str(F_METHOD_DIR))

from f_simulation import DailyBar, SimulationConfig, run_simulation  # noqa: E402
from f_config import STATE_PATH as F_METHOD_STATE_PATH  # noqa: E402
from f_state_store import load_stocks, save_stocks  # noqa: E402
from f_trade_state import (  # noqa: E402
    ceil_to_krx_tick,
    create_stock,
    floor_to_krx_tick as trade_floor_to_krx_tick,
)
import f_strategy_1  # noqa: E402


DICT1_COLUMNS = (
    "등록 날짜",
    "갱신 날짜",
    "종목코드",
    "종목명",
    "저점",
    "고점",
    "현재가",
    "고점대비 하락률",
    "기준가",
    "삭제",
    "이동",
)
DICT2_COLUMNS = (
    "갱신 날짜",
    "종목코드",
    "종목명",
    "고점대비 하락률",
    "기준가",
    "수정 기준가",
    "평균 수익률",
    "총 매매 횟수",
    "손실 횟수",
    "원안",
    "원안s",
    "1안",
    "2안",
    "3안",
    "4안",
    "5안",
    "6안",
    "7안",
    "1st 기준",
    "다시",
    "삭제",
    "확인",
    "등록",
)
PLAN_NAMES = ("원안", "원안s", "1안", "2안", "3안", "4안", "5안", "6안", "7안")
OPTIMIZED_PLAN_NAMES = ("원안s", "1안", "2안", "3안", "4안", "5안", "6안", "7안")
FIRST_BUY_RATIOS = (0.45, 0.475, 0.50, 0.525, 0.55, 0.575, 0.60)

PLAN_CONFIGS: dict[str, dict[str, object]] = {
    "원안": {
        "sell_price_multipliers": (1.05, 1.10, 1.15, 1.20, 1.25),
        "ma_multiplier": 1.00,
        "sell_quantity_ratios": {1: 0.200, 2: 0.250, 3: 0.333, 4: 0.500, 5: 1.000},
    },
    "원안s": {
        "sell_price_multipliers": (1.05, 1.10, 1.15, 1.20, 1.25),
        "ma_multiplier": 1.00,
        "sell_quantity_ratios": {1: 0.200, 2: 0.250, 3: 0.333, 4: 0.500, 5: 1.000},
    },
    "1안": {
        "sell_price_multipliers": (1.13, 1.18, 1.23, 1.28, 1.33),
        "ma_multiplier": 1.20,
        "sell_quantity_ratios": {1: 0.150, 2: 0.247, 3: 0.328, 4: 0.488, 5: 1.000},
    },
    "2안": {
        "sell_price_multipliers": (1.13, 1.18, 1.23, 1.28, 1.33),
        "ma_multiplier": 1.20,
        "sell_quantity_ratios": {1: 0.100, 2: 0.333, 3: 0.500, 4: 0.667, 5: 1.000},
    },
    "3안": {
        "sell_price_multipliers": (1.21, 1.26, 1.31, 1.36, 1.41),
        "ma_multiplier": 1.14,
        "sell_quantity_ratios": {1: 0.150, 2: 0.353, 3: 0.545, 4: 0.600, 5: 1.000},
    },
    "4안": {
        "sell_price_multipliers": (1.21, 1.26, 1.31, 1.36, 1.41),
        "ma_multiplier": 1.14,
        "sell_quantity_ratios": {1: 0.100, 2: 0.333, 3: 0.500, 4: 0.667, 5: 1.000},
    },
    "5안": {
        "sell_price_multipliers": (1.21, 1.26, 1.31, 1.36, 1.41),
        "ma_multiplier": 1.20,
        "sell_quantity_ratios": {1: 0.100, 2: 0.247, 3: 0.328, 4: 0.488, 5: 1.000},
    },
    "6안": {
        "sell_price_multipliers": (1.21, 1.26, 1.31, 1.36, 1.41),
        "ma_multiplier": 1.20,
        "sell_quantity_ratios": {1: 0.100, 2: 0.353, 3: 0.545, 4: 0.600, 5: 1.000},
    },
    "7안": {
        "sell_price_multipliers": (1.21, 1.26, 1.31, 1.36, 1.41),
        "ma_multiplier": 1.20,
        "sell_quantity_ratios": {1: 0.100, 2: 0.289, 3: 0.406, 4: 0.684, 5: 1.000},
    },
}


@dataclass(frozen=True)
class StockCsv:
    code: str
    name: str
    category: str
    bars: list[DailyBar]
    path: Path


@dataclass(frozen=True)
class SyncResult:
    added_count: int
    updated_count: int
    removed_count: int
    latest_date: str
    added_codes: list[str]
    added_drop_codes: list[str]
    updated_codes: list[str]
    removed_codes: list[str]


def empty_state() -> dict[str, object]:
    return {
        "dict1": {},
        "dict2": {},
        "today_codes": [],
        "yesterday_codes": [],
        "last_search_trading_date": "",
    }


def load_state(path: Path = STATE_PATH) -> dict[str, object]:
    if not path.exists():
        return empty_state()
    with path.open("r", encoding="utf-8-sig") as file:
        raw = json.load(file)
    state = empty_state()
    for key in ("dict1", "dict2"):
        items = raw.get(key, {})
        if isinstance(items, dict):
            migrated = {}
            for code, value in items.items():
                if not isinstance(value, dict):
                    continue
                row = dict(value)
                legacy_date = str(row.pop("조회 날짜", "") or "")
                update_date = str(row.get("갱신 날짜", "") or legacy_date)
                row["갱신 날짜"] = update_date
                if key == "dict1":
                    row["등록 날짜"] = str(
                        row.get("등록 날짜", "") or legacy_date or update_date
                    )
                migrated[normalize_code(code)] = row
            state[key] = migrated
    for key in ("today_codes", "yesterday_codes"):
        values = raw.get(key, [])
        if isinstance(values, list):
            state[key] = sorted_unique_codes(values)
    state["last_search_trading_date"] = str(raw.get("last_search_trading_date", ""))
    return state


def save_state(
    dict1: dict[str, dict[str, object]],
    dict2: dict[str, dict[str, object]],
    today_codes: Iterable[str] = (),
    yesterday_codes: Iterable[str] = (),
    last_search_trading_date: str = "",
    path: Path = STATE_PATH,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "dict1": dict(sorted(dict1.items())),
        "dict2": dict(sorted(dict2.items())),
        "today_codes": sorted_unique_codes(today_codes),
        "yesterday_codes": sorted_unique_codes(yesterday_codes),
        "last_search_trading_date": str(last_search_trading_date or ""),
    }
    with path.open("w", encoding="utf-8-sig") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)


def normalize_code(value: object) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits.zfill(6) if digits else ""


def sorted_unique_codes(values: Iterable[object]) -> list[str]:
    return sorted(
        {
            code
            for code in (normalize_code(value) for value in values)
            if code
        }
    )


def to_int(value: object) -> int:
    text = str(value or "").strip().replace(",", "")
    if not text:
        return 0
    try:
        return int(float(text))
    except ValueError:
        digits = "".join(ch for ch in text if ch.isdigit() or ch == "-")
        try:
            return int(digits)
        except ValueError:
            return 0


def to_float(value: object) -> float:
    text = str(value or "").strip().replace(",", "")
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def floor_to_krx_tick(price: float | int) -> int:
    value = int(price)
    if value <= 0:
        return 0
    if value < 2_000:
        tick = 1
    elif value < 5_000:
        tick = 5
    elif value < 20_000:
        tick = 10
    elif value < 50_000:
        tick = 50
    elif value < 200_000:
        tick = 100
    elif value < 500_000:
        tick = 500
    else:
        tick = 1_000
    return value // tick * tick


def target_data_date(now: datetime | None = None) -> date:
    now = now or datetime.now()
    target = now.date()
    if now.time() < time(16, 0):
        target -= timedelta(days=1)
    while target.weekday() >= 5:
        target -= timedelta(days=1)
    return target


@contextmanager
def quiet_import():
    yield


def last_csv_date(path: Path) -> date | None:
    last_text = ""
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            text = str(row.get("날짜", "")).strip()
            if text:
                last_text = text
    if not last_text:
        return None
    return date.fromisoformat(last_text[:10])


def data_dir_latest_date(data_dir: Path = DATA_DIR) -> date:
    dates = [
        item
        for item in (last_csv_date(path) for path in data_dir.glob("*.csv"))
        if item is not None
    ]
    return max(dates) if dates else target_data_date()


def read_csv_rows(path: Path) -> list[dict[str, object]]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return [dict(row) for row in csv.DictReader(file)]


def write_csv_rows(path: Path, fieldnames: list[str], rows: Iterable[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_stock_csv(path: Path) -> StockCsv:
    bars: list[DailyBar] = []
    code = normalize_code(path.stem)
    name = ""
    category = ""
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        for row in reader:
            code = normalize_code(row.get("종목코드")) or code
            name = str(row.get("종목명", "") or name).strip()
            category = str(row.get("업종명", "") or category).strip()
            trading_date = str(row.get("날짜", "")).strip()
            open_price = to_int(row.get("시가"))
            high = to_int(row.get("고가"))
            low = to_int(row.get("저가"))
            close = to_int(row.get("종가"))
            if not trading_date or min(open_price, high, low, close) <= 0:
                continue
            bars.append(
                DailyBar(
                    trading_date=trading_date,
                    open=open_price,
                    high=high,
                    low=low,
                    close=close,
                    ma20=to_int(row.get("이동평균선20")),
                    ma60=to_int(row.get("이동평균선60")),
                    ma120=to_int(row.get("이동평균선120")),
                )
            )
    return StockCsv(code=code, name=name, category=category, bars=bars, path=path)


def scan_reset_candidates(
    existing: dict[str, dict[str, object]],
    data_dir: Path = DATA_DIR,
    logger: Callable[[str], None] | None = None,
) -> dict[str, dict[str, object]]:
    found: dict[str, dict[str, object]] = {}
    paths = sorted(data_dir.glob("*.csv"))

    for index, path in enumerate(paths, start=1):
        code = normalize_code(path.stem)
        if not code or code in existing:
            continue
        try:
            stock = load_stock_csv(path)
            candidate = make_reset_candidate(stock, stock_latest_date(stock))
            if candidate is not None:
                found[code] = candidate
        except Exception as exc:
            if logger:
                logger(f"[탐색 오류] {path.name}: {exc}")
        if logger and (index == len(paths) or index % 50 == 0):
            percent = int(index / len(paths) * 100) if paths else 100
            logger(f"탐색 중 {percent}%")
    return found


def sync_reset_candidates(
    dict1: dict[str, dict[str, object]],
    data_dir: Path = DATA_DIR,
    logger: Callable[[str], None] | None = None,
    progress_callback: Callable[[int], None] | None = None,
) -> SyncResult:
    paths = sorted(data_dir.glob("*.csv"))
    csv_codes = {
        code
        for code in (normalize_code(path.stem) for path in paths)
        if code
    }
    removed_codes = sorted(code for code in list(dict1) if code not in csv_codes)
    for code in removed_codes:
        dict1.pop(code, None)

    added_codes: list[str] = []
    updated_codes: list[str] = []
    added_drop_codes: list[str] = []
    latest_dates: list[str] = []
    last_percent = -1

    for index, path in enumerate(paths, start=1):
        code = normalize_code(path.stem)
        if not code:
            continue
        try:
            stock = load_stock_csv(path)
            latest_date = stock_latest_date(stock)
            if not latest_date:
                continue
            latest_dates.append(latest_date)
            existing = dict1.get(code)
            if existing is not None and to_int(existing.get("기준가")) <= MIN_REFERENCE_PRICE:
                dict1.pop(code, None)
                removed_codes.append(code)
                continue
            if existing is not None and latest_date <= str(existing.get("갱신 날짜", "")):
                continue

            candidate = make_reset_candidate(stock, latest_date)
            if candidate is None or to_int(candidate.get("기준가")) <= MIN_REFERENCE_PRICE:
                if existing is not None:
                    dict1.pop(code, None)
                    removed_codes.append(code)
                continue

            if existing is None:
                dict1[code] = candidate
                added_codes.append(code)
                if to_float(candidate.get("고점대비 하락률")) >= 20.0:
                    added_drop_codes.append(code)
            else:
                candidate["등록 날짜"] = str(
                    existing.get("등록 날짜", "")
                    or existing.get("갱신 날짜", "")
                    or latest_date
                )
                candidate["이동됨"] = bool(existing.get("이동됨", False))
                dict1[code] = candidate
                updated_codes.append(code)
        except Exception as exc:
            if logger:
                logger(f"[탐색 오류] {path.name}: {exc}")
        finally:
            # This must run even when the stock is skipped with ``continue``.
            # Emit only when the integer percentage changes to keep the GUI light.
            percent = int(index / len(paths) * 100) if paths else 100
            if progress_callback and percent != last_percent:
                progress_callback(percent)
                last_percent = percent
            elif not progress_callback and logger and (
                index == len(paths) or index % 50 == 0
            ):
                logger(f"탐색 중 {percent}%")

    return SyncResult(
        added_count=len(added_codes),
        updated_count=len(updated_codes),
        removed_count=len(sorted_unique_codes(removed_codes)),
        latest_date=max(latest_dates) if latest_dates else target_data_date().isoformat(),
        added_codes=sorted_unique_codes(added_codes),
        added_drop_codes=sorted_unique_codes(added_drop_codes),
        updated_codes=sorted_unique_codes(updated_codes),
        removed_codes=sorted_unique_codes(removed_codes),
    )


def stock_latest_date(stock: StockCsv) -> str:
    if not stock.bars:
        return ""
    return max(str(bar.trading_date) for bar in stock.bars)


def make_reset_candidate(stock: StockCsv, lookup_date: str) -> dict[str, object] | None:
    if not stock.bars:
        return None
    result = run_simulation(
        stock.bars,
        SimulationConfig(
            start_date="0000-00-00",
            buy_amount=1_000_000,
            code=stock.code,
            name=stock.name,
        ),
    )
    reset_dates = [
        event[:10]
        for event in result.events
        if len(event) >= 10 and ("리셋 신호" in event or "매수 계획 리셋" in event)
    ]
    if not reset_dates:
        return None

    reset_date = max(reset_dates)
    if lookup_date <= reset_date:
        return None
    if any(trade.action == "BUY" and trade.trading_date > reset_date for trade in result.trades):
        return None

    cycle = result.cycle
    high = int(cycle.breakout_high or 0)
    low = int(cycle.cycle_low or 0)
    latest = stock.bars[-1]
    current = int(latest.close)
    if high <= 0 or low <= 0 or current <= 0:
        return None
    drop_rate = (high - current) / high * 100
    return {
        "등록 날짜": date.today().isoformat(),
        "갱신 날짜": lookup_date,
        "종목코드": stock.code,
        "종목명": stock.name,
        "저점": low,
        "고점": high,
        "현재가": current,
        "고점대비 하락률": round(drop_rate, 2),
        "기준가": floor_to_krx_tick(high * 0.5),
        "이동됨": False,
    }


def move_to_dict2(
    code: str,
    dict1: dict[str, dict[str, object]],
    dict2: dict[str, dict[str, object]],
) -> bool:
    code = normalize_code(code)
    row = dict1.get(code)
    if row is None:
        return False
    row["이동됨"] = True
    item = dict2.setdefault(
        code,
        {
            "갱신 날짜": row.get("갱신 날짜", date.today().isoformat()),
            "종목코드": code,
            "종목명": row.get("종목명", ""),
            "고점": row.get("고점", ""),
            "고점대비 하락률": row.get("고점대비 하락률", ""),
            "기준가": row.get("기준가", ""),
            "수정 기준가": "",
            "평균 수익률": "",
            "총 매매 횟수": "",
            "손실 횟수": "",
            "통계 기준안": "",
            "확인됨": False,
            **{name: "" for name in PLAN_NAMES},
        },
    )
    update_dict2_market_fields_from_dict1_row(item, row)
    return True


def make_dict2_row_from_code(code: str, data_dir: Path = DATA_DIR) -> dict[str, object] | None:
    code = normalize_code(code)
    if not code:
        return None
    path = data_dir / f"{code}.csv"
    if not path.exists():
        return None
    stock = load_stock_csv(path)
    candidate = make_reset_candidate(stock, stock_latest_date(stock))
    row = {
        "갱신 날짜": date.today().isoformat(),
        "종목코드": code,
        "종목명": stock.name,
        "고점": "",
        "고점대비 하락률": "",
        "기준가": "",
        "수정 기준가": "",
        "평균 수익률": "",
        "총 매매 횟수": "",
        "손실 횟수": "",
        "통계 기준안": "",
        "확인됨": False,
        **{name: "" for name in PLAN_NAMES},
    }
    if candidate is not None:
        update_dict2_market_fields_from_dict1_row(row, candidate)
    return row


def update_dict2_market_fields(
    dict1: dict[str, dict[str, object]],
    dict2: dict[str, dict[str, object]],
) -> None:
    for code, row in dict2.items():
        source = dict1.get(normalize_code(code))
        if source is not None:
            update_dict2_market_fields_from_dict1_row(row, source)


def update_dict2_market_fields_from_dict1_row(
    target: dict[str, object],
    source: dict[str, object],
) -> None:
    for column in ("갱신 날짜", "종목명", "고점", "고점대비 하락률", "기준가"):
        if column in source:
            target[column] = source.get(column, "")


def filtered_drop_rows(
    dict1: dict[str, dict[str, object]],
    threshold: float = 20.0,
) -> list[dict[str, object]]:
    return [
        row
        for row in sorted_dict_rows(dict1)
        if (
            to_float(row.get("고점대비 하락률")) >= threshold
            and to_int(row.get("기준가")) > MIN_REFERENCE_PRICE
        )
    ]


def filtered_drop_codes(
    dict1: dict[str, dict[str, object]],
    codes: Iterable[str],
    threshold: float = 20.0,
) -> list[str]:
    return sorted_unique_codes(
        code
        for code in codes
        if (
            to_float(dict1.get(code, {}).get("고점대비 하락률")) >= threshold
            and to_int(dict1.get(code, {}).get("기준가")) > MIN_REFERENCE_PRICE
        )
    )


def rows_by_codes(
    data: dict[str, dict[str, object]],
    codes: Iterable[str],
) -> list[dict[str, object]]:
    rows = []
    for code in sorted_unique_codes(codes):
        row = data.get(code)
        if row is not None:
            rows.append(row)
    return sorted(
        rows,
        key=lambda item: (
            str(item.get("갱신 날짜", "")),
            str(item.get("종목코드", "")),
        ),
        reverse=True,
    )


def prepare_search_code_buckets(
    *,
    today_codes: Iterable[str],
    yesterday_codes: Iterable[str],
    last_search_trading_date: str,
    current_trading_date: str,
) -> tuple[list[str], list[str], str]:
    current = str(current_trading_date or "")
    last = str(last_search_trading_date or "")
    today = sorted_unique_codes(today_codes)
    yesterday = sorted_unique_codes(yesterday_codes)
    if current and last and current != last:
        return [], today, current
    if current and not last:
        return today, yesterday, current
    return today, yesterday, last or current


def add_today_codes(
    today_codes: Iterable[str],
    new_codes: Iterable[str],
) -> list[str]:
    return sorted_unique_codes([*today_codes, *new_codes])


def remove_codes(
    codes: Iterable[str],
    removed_codes: Iterable[str],
) -> list[str]:
    removed = set(sorted_unique_codes(removed_codes))
    return sorted_unique_codes(code for code in codes if normalize_code(code) not in removed)


def sorted_dict_rows(data: dict[str, dict[str, object]]) -> list[dict[str, object]]:
    return sorted(
        data.values(),
        key=lambda item: (
            str(item.get("갱신 날짜", "")),
            str(item.get("종목코드", "")),
        ),
        reverse=True,
    )


def simulate_missing_rows(
    dict2: dict[str, dict[str, object]],
    data_dir: Path = DATA_DIR,
    logger: Callable[[str], None] | None = None,
) -> int:
    changed = 0
    for code, row in list(dict2.items()):
        if (
            all(str(row.get(name, "")).strip() for name in PLAN_NAMES)
            and str(row.get("평균 수익률", "")).strip()
            and str(row.get("총 매매 횟수", "")).strip()
            and str(row.get("손실 횟수", "")).strip()
            and str(row.get("통계 기준안", "")).strip()
            and str(row.get("1st 기준", "")).strip()
            and str(row.get("수정 기준가", "")).strip()
        ):
            continue
        run_simulation_for_row(code, row, data_dir)
        changed += 1
        if logger:
            logger(f"simulation 완료 {code}")
    return changed


def simulation_row_complete(row: dict[str, object]) -> bool:
    return (
        all(str(row.get(name, "")).strip() for name in PLAN_NAMES)
        and str(row.get("평균 수익률", "")).strip() != ""
        and str(row.get("총 매매 횟수", "")).strip() != ""
        and str(row.get("손실 횟수", "")).strip() != ""
        and str(row.get("통계 기준안", "")).strip() != ""
        and str(row.get("1st 기준", "")).strip() != ""
        and str(row.get("수정 기준가", "")).strip() != ""
    )


def register_row_in_f_method(
    row: dict[str, object],
    buy_amount: int,
    *,
    data_dir: Path = DATA_DIR,
    state_path: Path = F_METHOD_STATE_PATH,
) -> dict[str, object]:
    if not simulation_row_complete(row):
        raise ValueError("simulation 시행해 주세요")

    amount = int(buy_amount)
    if amount <= 0:
        raise ValueError("f_method.py에서 매수 금액을 먼저 입력해 주세요")

    code = normalize_code(row.get("종목코드"))
    if not code:
        raise ValueError("종목 코드가 올바르지 않습니다")

    stocks = load_stocks(state_path)
    if code in stocks:
        raise ValueError(f"{code} 종목은 이미 f_method.py에 등록되어 있습니다")

    reference_price = trade_floor_to_krx_tick(to_int(row.get("수정 기준가")))
    if reference_price <= 0:
        raise ValueError("수정 기준가가 올바르지 않습니다")

    first_buy_ratio = to_float(row.get("1st 기준"))
    if first_buy_ratio <= 0:
        raise ValueError("1st 기준이 올바르지 않습니다")

    simulation_plan = str(row.get("통계 기준안", "")).strip()
    if simulation_plan not in PLAN_NAMES:
        raise ValueError("simulation 최적안을 확인할 수 없습니다")
    sell_method = simulation_plan

    source = load_stock_csv(data_dir / f"{code}.csv")
    if len(source.bars) < 120:
        raise ValueError("120거래일 가격 데이터가 부족합니다")
    latest = source.bars[-1]
    daily_rows = [
        {"날짜": bar.trading_date, "종가": int(bar.close)}
        for bar in source.bars[-160:]
    ]
    closes = [int(item["종가"]) for item in daily_rows]

    stock = create_stock(
        code=code,
        name=str(row.get("종목명") or source.name),
        round_number=1,
        buy_amount=amount,
        reference_price=reference_price,
        current_price=int(latest.close),
        price_date=latest.trading_date,
        sell_method=sell_method,
        break_high=first_buy_ratio,
    )
    stock["20일"] = int(sum(closes[-20:]) / 20 + 0.5)
    stock["60일"] = int(sum(closes[-60:]) / 60 + 0.5)
    stock["120일"] = int(sum(closes[-120:]) / 120 + 0.5)
    stock["일봉종가"] = daily_rows
    stock["과거종가"] = closes[-119:]
    stock["전일종가"] = int(closes[-1])
    stock["상한가"] = trade_floor_to_krx_tick(stock["전일종가"] * 1.3)
    stock["하한가"] = ceil_to_krx_tick(stock["전일종가"] * 0.7)
    stock["가격제한기준일"] = latest.trading_date
    stock["이평계산일"] = latest.trading_date
    stocks[code] = stock
    save_stocks(state_path, stocks)
    return stock


def rerun_simulation_row(
    code: str,
    dict2: dict[str, dict[str, object]],
    data_dir: Path = DATA_DIR,
) -> bool:
    code = normalize_code(code)
    row = dict2.get(code)
    if row is None:
        return False
    for name in PLAN_NAMES:
        row[name] = ""
        row.pop(f"{name} 수익률", None)
    row["평균 수익률"] = ""
    row["총 매매 횟수"] = ""
    row["손실 횟수"] = ""
    row["통계 기준안"] = ""
    row["1st 기준"] = ""
    row["수정 기준가"] = ""
    run_simulation_for_row(code, row, data_dir)
    return True


def run_simulation_for_row(code: str, row: dict[str, object], data_dir: Path = DATA_DIR) -> None:
    stock = load_stock_csv(data_dir / f"{normalize_code(code)}.csv")
    plan_results: dict[str, tuple[int, float | None, int, int, float]] = {}
    for plan_name in PLAN_NAMES:
        if plan_name in OPTIMIZED_PLAN_NAMES:
            profit, rate, trade_count, plan_loss_count, first_buy_ratio = (
                run_best_first_buy_ratio_result(stock, plan_name)
            )
        else:
            profit, rate, trade_count, plan_loss_count = run_plan_result(
                stock,
                plan_name,
                breakout_entry_ratio=0.5,
            )
            first_buy_ratio = 0.5
        plan_results[plan_name] = (
            profit,
            rate,
            trade_count,
            plan_loss_count,
            first_buy_ratio,
        )
        row[plan_name] = profit
        if rate is not None:
            row[f"{plan_name} 수익률"] = rate
        else:
            row.pop(f"{plan_name} 수익률", None)
    best_plan = best_profit_plan_name(plan_results)
    if best_plan:
        _profit, rate, trade_count, loss_count, first_buy_ratio = plan_results[best_plan]
        row["평균 수익률"] = format_profit_rate(rate) if rate is not None else ""
        row["총 매매 횟수"] = trade_count
        row["손실 횟수"] = loss_count
        row["통계 기준안"] = best_plan
        row["1st 기준"] = format_first_buy_ratio(first_buy_ratio)
        row["수정 기준가"] = corrected_reference_price(row, first_buy_ratio)
    else:
        row["평균 수익률"] = ""
        row["총 매매 횟수"] = ""
        row["손실 횟수"] = ""
        row["통계 기준안"] = ""
        row["1st 기준"] = ""
        row["수정 기준가"] = ""


def best_profit_plan_name(
    plan_results: dict[str, tuple[int, float | None, int, int, float]],
) -> str:
    if not plan_results:
        return ""
    return max(
        (name for name in PLAN_NAMES if name in plan_results),
        key=lambda name: plan_results[name][0],
        default="",
    )


def run_plan_result(
    stock: StockCsv,
    plan_name: str,
    breakout_entry_ratio: float = 0.5,
) -> tuple[int, float | None, int, int]:
    config = plan_config(plan_name)
    bars = adjusted_bars_for_plan(stock.bars, config)
    with apply_plan_config(plan_name):
        result = run_simulation(
            bars,
            SimulationConfig(
                start_date="0000-00-00",
                buy_amount=1_000_000,
                code=stock.code,
                name=stock.name,
                breakout_entry_ratio=float(breakout_entry_ratio),
            ),
        )
    buy_amount, sell_amount, trade_count, loss_count = completed_trade_stats(result.trades)
    profit = sell_amount - buy_amount
    rate = (sell_amount / buy_amount - 1.0) if buy_amount > 0 else None
    return profit, rate, trade_count, loss_count


def run_best_first_buy_ratio_result(
    stock: StockCsv,
    plan_name: str,
) -> tuple[int, float | None, int, int, float]:
    best_result: tuple[int, float | None, int, int, float] | None = None
    for ratio in FIRST_BUY_RATIOS:
        profit, rate, trade_count, loss_count = run_plan_result(
            stock,
            plan_name,
            breakout_entry_ratio=ratio,
        )
        candidate = (profit, rate, trade_count, loss_count, float(ratio))
        if best_result is None or candidate[0] > best_result[0]:
            best_result = candidate
    if best_result is None:
        return 0, None, 0, 0, 0.5
    return best_result


def run_plan_profit(stock: StockCsv, plan_name: str) -> int:
    profit, _rate, _trade_count, _loss_count = run_plan_result(stock, plan_name)
    return profit


def completed_trade_profit(trades) -> int:
    buy_amount, sell_amount, _trade_count, _loss_count = completed_trade_stats(trades)
    return sell_amount - buy_amount


def completed_trade_totals(trades) -> tuple[int, int]:
    buy_total, sell_total, _trade_count, _loss_count = completed_trade_stats(trades)
    return buy_total, sell_total


def completed_trade_stats(trades) -> tuple[int, int, int, int]:
    buy_total = 0
    sell_total = 0
    trade_count = 0
    loss_count = 0
    current_trades = []
    for trade in trades:
        if trade.action == "BUY" and not current_trades:
            current_trades = [trade]
            continue
        if current_trades:
            current_trades.append(trade)
        if current_trades and trade.action == "SELL" and int(trade.holding_quantity_after) == 0:
            buy_amount = sum(
                int(item.price) * int(item.quantity)
                for item in current_trades
                if item.action == "BUY"
            )
            sell_amount = sum(
                int(item.price) * int(item.quantity)
                for item in current_trades
                if item.action == "SELL"
            )
            buy_total += buy_amount
            sell_total += sell_amount
            trade_count += 1
            if sell_amount < buy_amount:
                loss_count += 1
            current_trades = []
    return buy_total, sell_total, trade_count, loss_count


def format_profit_rate(rate: float) -> str:
    return f"{rate * 100:.2f}%"


def format_first_buy_ratio(value: float) -> str:
    return f"{float(value):.3f}".rstrip("0").rstrip(".")


def corrected_reference_price(row: dict[str, object], first_buy_ratio: float) -> int:
    high = to_int(row.get("고점"))
    if high <= 0:
        base_reference = to_int(row.get("기준가"))
        if base_reference > 0:
            high = int(base_reference / 0.5)
    if high <= 0:
        return 0
    return floor_to_krx_tick(high * (1.0 - float(first_buy_ratio)))


@contextmanager
def apply_plan_config(plan_name: str):
    config = plan_config(plan_name)
    strategy_config = f_strategy_1.SELL_METHOD_CONFIGS[f_strategy_1.DEFAULT_SELL_METHOD]
    original_multipliers = tuple(strategy_config.get("sell_price_multipliers", ()))
    original_ratios = dict(strategy_config.get("sell_quantity_ratios", {}))
    strategy_config["sell_price_multipliers"] = tuple(config["sell_price_multipliers"])
    strategy_config["sell_quantity_ratios"] = dict(config["sell_quantity_ratios"])
    try:
        yield
    finally:
        strategy_config["sell_price_multipliers"] = original_multipliers
        strategy_config["sell_quantity_ratios"] = original_ratios


def plan_config(plan_name: str) -> dict[str, object]:
    return PLAN_CONFIGS.get(str(plan_name), PLAN_CONFIGS["원안"])


def adjusted_bars_for_plan(
    bars: Iterable[DailyBar],
    config: dict[str, object],
) -> list[DailyBar]:
    multiplier = float(config.get("ma_multiplier", 1.0))
    if multiplier == 1.0:
        return list(bars)
    return [
        DailyBar(
            trading_date=bar.trading_date,
            open=bar.open,
            high=bar.high,
            low=bar.low,
            close=bar.close,
            ma20=adjusted_ma_price(bar.ma20, multiplier),
            ma60=adjusted_ma_price(bar.ma60, multiplier),
            ma120=adjusted_ma_price(bar.ma120, multiplier),
        )
        for bar in bars
    ]


def adjusted_ma_price(price: int, multiplier: float) -> int:
    if int(price) <= 0:
        return 0
    return trade_floor_to_krx_tick(int(price) * multiplier)


def best_worst_plan_names(row: dict[str, object]) -> tuple[set[str], set[str]]:
    values: dict[str, int] = {}
    for name in PLAN_NAMES:
        text = str(row.get(name, "")).strip()
        if text == "":
            continue
        values[name] = to_int(text)
    if len(values) < 2:
        return set(), set()
    high = max(values.values())
    low = min(values.values())
    if high == low:
        return set(), set()
    return (
        {name for name, value in values.items() if value == high},
        {name for name, value in values.items() if value == low},
    )
