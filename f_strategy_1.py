"""F_method 최초 매수 전략의 순수 계산 로직."""

import math
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional

from f_trade_state import floor_to_krx_tick


DEFAULT_SELL_METHOD = "원안"

SELL_METHOD_CONFIGS: Dict[str, Dict[str, Any]] = {
    "원안": {
        "sell_price_multipliers": (1.05, 1.10, 1.15, 1.20, 1.25),
        "ma_multiplier": 1.00,
        "sell_quantity_ratios": {
            1: 0.20,
            2: 0.25,
            3: 0.333,
            4: 0.50,
            5: 1.00,
        },
    },
    "원안s": {
        "sell_price_multipliers": (1.05, 1.10, 1.15, 1.20, 1.25),
        "ma_multiplier": 1.00,
        "sell_quantity_ratios": {
            1: 0.20,
            2: 0.25,
            3: 0.333,
            4: 0.50,
            5: 1.00,
        },
    },
    "1안": {
        "sell_price_multipliers": (1.13, 1.18, 1.23, 1.28, 1.33),
        "ma_multiplier": 1.20,
        "sell_quantity_ratios": {
            1: 0.150,
            2: 0.247,
            3: 0.328,
            4: 0.488,
            5: 1.00,
        },
    },
    "2안": {
        "sell_price_multipliers": (1.13, 1.18, 1.23, 1.28, 1.33),
        "ma_multiplier": 1.20,
        "sell_quantity_ratios": {
            1: 0.100,
            2: 0.333,
            3: 0.500,
            4: 0.667,
            5: 1.00,
        },
    },
    "3안": {
        "sell_price_multipliers": (1.21, 1.26, 1.31, 1.36, 1.41),
        "ma_multiplier": 1.14,
        "sell_quantity_ratios": {
            1: 0.150,
            2: 0.353,
            3: 0.545,
            4: 0.600,
            5: 1.00,
        },
    },
    "4안": {
        "sell_price_multipliers": (1.21, 1.26, 1.31, 1.36, 1.41),
        "ma_multiplier": 1.14,
        "sell_quantity_ratios": {
            1: 0.100,
            2: 0.333,
            3: 0.500,
            4: 0.667,
            5: 1.00,
        },
    },
    "5안": {
        "sell_price_multipliers": (1.21, 1.26, 1.31, 1.36, 1.41),
        "ma_multiplier": 1.20,
        "sell_quantity_ratios": {
            1: 0.100,
            2: 0.247,
            3: 0.328,
            4: 0.488,
            5: 1.00,
        },
    },
    "6안": {
        "sell_price_multipliers": (1.21, 1.26, 1.31, 1.36, 1.41),
        "ma_multiplier": 1.20,
        "sell_quantity_ratios": {
            1: 0.100,
            2: 0.353,
            3: 0.545,
            4: 0.600,
            5: 1.00,
        },
    },
    "7안": {
        "sell_price_multipliers": (1.21, 1.26, 1.31, 1.36, 1.41),
        "ma_multiplier": 1.20,
        "sell_quantity_ratios": {
            1: 0.100,
            2: 0.289,
            3: 0.406,
            4: 0.684,
            5: 1.00,
        },
    },
}


def get_sell_method_name(stock: Dict[str, Any]) -> str:
    method = str(
        stock.get("매매안") or stock.get("매도방법", DEFAULT_SELL_METHOD)
    ).strip()
    return method if method in SELL_METHOD_CONFIGS else DEFAULT_SELL_METHOD


def get_sell_method_config(stock_or_method) -> Dict[str, Any]:
    if isinstance(stock_or_method, dict):
        method = get_sell_method_name(stock_or_method)
    else:
        method = str(stock_or_method or DEFAULT_SELL_METHOD).strip()
        if method not in SELL_METHOD_CONFIGS:
            method = DEFAULT_SELL_METHOD
    return SELL_METHOD_CONFIGS[method]


@dataclass(frozen=True)
class BuyDecision:
    eligible: bool
    quantity: int = 0
    reason: str = ""


def round_half_up(value: float) -> int:
    """Python의 bankers rounding 대신 일반적인 사사오입을 적용한다."""

    return math.floor(value + 0.5)


def calculate_buy_quantity(buy_amount: int, expected_close_price: int) -> int:
    if buy_amount <= 0 or expected_close_price <= 0:
        return 0
    return round_half_up(buy_amount / expected_close_price)


def evaluate_first_buy(
    *,
    open_price: int,
    expected_close_price: int,
    reference_price: int,
    buy_amount: int,
) -> BuyDecision:
    """종가 예상 체결가를 기준으로 최초 시장가 매수 여부를 판정한다."""

    if open_price <= 0:
        return BuyDecision(False, reason="당일 시가가 없습니다.")
    if expected_close_price <= 0:
        return BuyDecision(False, reason="종가 예상 체결가가 없습니다.")
    if open_price >= expected_close_price:
        return BuyDecision(False, reason="양봉 조건을 충족하지 않았습니다.")
    if expected_close_price >= reference_price:
        return BuyDecision(False, reason="종가 예상 체결가가 기준가 미만이 아닙니다.")

    quantity = calculate_buy_quantity(buy_amount, expected_close_price)
    if quantity <= 0:
        return BuyDecision(False, reason="계산된 매수 수량이 0주입니다.")
    return BuyDecision(True, quantity=quantity, reason="매수 조건 충족")


def build_sell_prices(
    average_buy_price: int,
    sell_method: str = DEFAULT_SELL_METHOD,
) -> list[int]:
    """평균 매수가 기준 5단계 매도가를 바로 아래 호가로 계산한다."""

    if average_buy_price <= 0:
        return [0, 0, 0, 0, 0]
    config = get_sell_method_config(sell_method)
    return [
        floor_to_krx_tick(average_buy_price * multiplier)
        for multiplier in config["sell_price_multipliers"]
    ]


def adjusted_moving_average_price(stock: Dict[str, Any], label: str) -> int:
    price = int(stock.get(label, 0))
    if price <= 0:
        return 0
    multiplier = float(get_sell_method_config(stock).get("ma_multiplier", 1.0))
    return floor_to_krx_tick(price * multiplier)


def sell_quantity_ratio(stock: Dict[str, Any], sell_round: int) -> float:
    config = get_sell_method_config(stock)
    ratios = config.get("sell_quantity_ratios", {})
    return float(ratios.get(int(sell_round), 1.0))


def calculate_next_buy_reference_price(stock: Dict[str, Any]) -> int:
    """매수 체결 후 다음 추가매수 기준가를 계산한다.

    매도차수 1~3, 매수차수 2~5:
        직전 매수가 × 0.9

    매도차수 4~6, 매수차수 2~5:
        최초 매수일 당일 저가부터 마지막 완전 체결 매도일 저가까지의
        최저가 × 0.9. 매도 없는 날의 더 낮은 저가는 다음 매도 체결
        전까지 후보로만 누적하며 기준가에는 반영하지 않는다.

    모든 기준가는 호가 단위로 내림한다.
    """

    buy_round = int(stock.get("매수차수", 1))
    sell_round = int(stock.get("매도차수", 1))
    if buy_round < 2 or buy_round > 5:
        return 0

    if 1 <= sell_round <= 3:
        buy_prices = stock.get("매수가", [0] * 5)
        previous_buy_price = (
            int(buy_prices[buy_round - 2])
            if buy_round - 2 < len(buy_prices)
            else 0
        )
        if previous_buy_price <= 0:
            return 0
        return floor_to_krx_tick(previous_buy_price * 0.9)

    if 4 <= sell_round <= 6:
        low_price = int(stock.get("저점", 0))
        if low_price <= 0:
            return 0
        return floor_to_krx_tick(low_price * 0.9)

    return 0


def _sell_price_label(index: int) -> str:
    return f"매도가{index + 1}"


def _is_sell_price_filled(stock: Dict[str, Any], index: int) -> bool:
    filled = stock.get("매도체결표시", [False] * 5)
    return bool(filled[index]) if 0 <= index < len(filled) else False


def _is_ma_sell_filled(stock: Dict[str, Any], label: str) -> bool:
    return bool(stock.get("이평매도체결표시", {}).get(label, False))


def is_sell_item_filled(stock: Dict[str, Any], item: str) -> bool:
    """현재 매도 사이클에서 해당 매도 종류가 이미 체결됐는지 반환한다."""

    if item.startswith("매도가"):
        try:
            index = int(item.replace("매도가", "")) - 1
        except ValueError:
            return False
        return _is_sell_price_filled(stock, index)
    if item in {"20일", "60일", "120일"}:
        return _is_ma_sell_filled(stock, item)
    return False


def sell_candidate_priority(item: str) -> int:
    if item.startswith("매도가"):
        try:
            index = int(item.replace("매도가", ""))
        except ValueError:
            return 99
        if 1 <= index <= 5:
            return index
    return {"20일": 6, "60일": 7, "120일": 8}.get(item, 99)


def sell_candidate_sort_key(item: Dict[str, Any]) -> tuple[int, int, str]:
    label = str(item.get("항목", ""))
    return (
        int(item.get("가격", 0)),
        sell_candidate_priority(label),
        label,
    )


def build_sell_candidates(stock: Dict[str, Any]) -> List[Dict[str, Any]]:
    """매도차수 기준 후보를 만들고 지정가/손절 대기로 분리한다."""

    current_price = int(stock.get("현재가", 0))
    sell_round = max(1, min(5, int(stock.get("매도차수", 1))))
    candidates: List[Dict[str, Any]] = []

    sell_prices = stock.get("매도가", [0] * 5)
    for index in range(0, 5):
        price = int(sell_prices[index]) if index < len(sell_prices) else 0
        label = _sell_price_label(index)
        if price <= 0 or _is_sell_price_filled(stock, index):
            continue
        candidates.append(
            {
                "항목": label,
                "가격": price,
                "종류": "지정가",
                "출처": "매도가",
            }
        )

    for label in ("20일", "60일", "120일"):
        price = adjusted_moving_average_price(stock, label)
        if price <= 0 or _is_ma_sell_filled(stock, label):
            continue
        if current_price <= 0 or price == current_price:
            continue
        order_type = "지정가" if price > current_price else "손절대기"
        candidates.append(
            {
                "항목": label,
                "가격": price,
                "종류": order_type,
                "출처": "이동평균",
            }
        )

    return sorted(candidates, key=sell_candidate_sort_key)


def build_active_sell_plan(stock: Dict[str, Any]) -> Dict[str, Any]:
    """현재 매도차수에서 사용할 매도 후보 묶음을 만든다."""

    sell_round = max(1, min(5, int(stock.get("매도차수", 1))))
    plan_count = 6 - sell_round
    selected = build_sell_candidates(stock)[:plan_count]
    limit_targets = [
        item for item in selected if item.get("종류") == "지정가"
    ]
    stop_targets = [
        item for item in selected if item.get("종류") == "손절대기"
    ]
    active_stop = get_active_stop_target(stop_targets)
    return {
        "전체후보": selected,
        "지정가후보": limit_targets,
        "손절후보": stop_targets,
        "활성손절": active_stop,
    }


def get_active_stop_target(
    stop_targets: Iterable[Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """아직 체결되지 않은 손절 후보 중 가격이 가장 높은 항목을 반환한다."""

    valid_targets = [
        target
        for target in stop_targets
        if int(target.get("가격", 0)) > 0
    ]
    if not valid_targets:
        return None
    return max(valid_targets, key=lambda item: int(item["가격"]))
