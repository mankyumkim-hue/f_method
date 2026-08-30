"""F_method 백테스트용 상태 머신.

이 모듈은 일봉 OHLC 데이터를 받아 사용자가 정한 사이클 조건을 먼저 찾고,
감시 조건이 충족된 뒤에는 F_method의 핵심 매수/매도 규칙을 일봉 기준으로
모의 실행한다.

주요 백테스트 가정:
- D 다음 거래일부터 사이클 저점 탐색을 시작한다.
- 돌파 고점이 계속 갱신되는 동안에는 눌림 저점 후보를 보지 않는다.
- 돌파 고점 다음 거래일부터 눌림 저점을 본다.
- 감시 조건이 발생한 당일에도 F_method 매수 조건을 만족하면 매수한다.
- 일반 국내 주식의 가격제한폭을 전제로 같은 날 고점 갱신과 50% 눌림이
  동시에 일어나는 경우는 없다고 보되, 예외 데이터에서는 고점 갱신을 우선한다.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Iterable, Optional

from f_strategy_1 import (
    build_sell_prices,
    calculate_next_buy_reference_price,
    evaluate_first_buy,
    round_half_up,
    sell_quantity_ratio,
)
from f_config import MAX_ROUND
from f_trade_state import floor_to_krx_tick


AVERAGE_LOSS_STOP_RATIO = 0.65


DAILY_TRACE_COLUMNS = (
    "종목코드",
    "종목명",
    "날짜",
    "단계",
    "시가",
    "고가",
    "저가",
    "종가",
    "양봉여부",
    "cycle_low일",
    "cycle_low",
    "breakout_high일",
    "breakout_high",
    "첫매수기준가",
    "pullback_low일",
    "pullback_low",
    "감시조건충족일",
    "당일고점갱신여부",
    "당일저점갱신여부",
    "당일감시조건충족여부",
    "당일리셋신호여부",
    "매수조건_시가종가",
    "매수조건_종가기준가",
    "매수조건_최종통과",
    "매수차수",
    "매수기준가",
    "당일매수가",
    "당일매수수량",
    "당일매수금액",
    "보유수량",
    "평균매수가",
    "매도차수",
    "매도가1",
    "매도가2",
    "매도가3",
    "매도가4",
    "매도가5",
    "당일매도항목",
    "당일매도가",
    "당일매도수량",
    "당일매도금액",
    "매도후보가격도달여부",
    "일중가격경로",
    "당일이벤트",
    "비고",
)

TRADE_DETAIL_COLUMNS = (
    "종목코드",
    "종목명",
    "날짜",
    "구분",
    "차수",
    "체결가격",
    "체결수량",
    "매수금액",
    "매도금액",
    "체결후보유수량",
    "체결후평균매수가",
    "저점",
    "체결후매수기준가",
    "체결후매도차수",
    "메모",
)

TRADE_SUMMARY_COLUMNS = (
    "종목코드",
    "종목명",
    "매매회차",
    "최초매수일",
    "최종매도일",
    "소요기간",
    "매수횟수",
    "매도횟수",
    "총매수수량",
    "총매도수량",
    "총매수금액",
    "총매도금액",
    "수익금",
    "수익율",
)


class ScanPhase(str, Enum):
    """사이클 탐색/매매 진행 단계."""

    SEEK_CYCLE_LOW = "cycle_low 탐색"
    SEEK_BREAKOUT_HIGH = "breakout_high 탐색"
    SEEK_PULLBACK_LOW = "pullback_low 탐색"
    TRADING = "매매"


@dataclass(frozen=True)
class DailyBar:
    """백테스트에 필요한 하루 OHLC 데이터."""

    trading_date: str
    open: int
    high: int
    low: int
    close: int
    ma20: int = 0
    ma60: int = 0
    ma120: int = 0

    @property
    def bullish(self) -> bool:
        return self.close >= self.open


@dataclass(frozen=True)
class SimulationConfig:
    """시뮬레이션 입력 조건."""

    start_date: str
    buy_amount: int
    initial_sell_round: int = 1
    code: str = ""
    name: str = ""
    breakout_entry_ratio: float = 0.5


def breakout_entry_threshold(breakout_high, drop_ratio: float) -> float:
    return float(breakout_high) * (1.0 - float(drop_ratio))


@dataclass
class CycleState:
    """현재 사이클의 저점, 돌파 고점, 눌림 저점 상태."""

    phase: ScanPhase = ScanPhase.SEEK_CYCLE_LOW
    cycle_low: int = 0
    cycle_low_date: str = ""
    breakout_high: int = 0
    breakout_high_date: str = ""
    pullback_low: int = 0
    pullback_low_date: str = ""
    watch_start_date: str = ""
    low_from_first_buy: bool = False
    reset_low: int = 0
    reset_low_date: str = ""


@dataclass
class TradeRecord:
    trading_date: str
    action: str
    price: int
    quantity: int
    memo: str = ""
    holding_quantity_after: int = 0
    average_buy_price_after: int = 0
    low_price_after: int = 0
    reference_price_after: int = 0
    sell_round_after: int = 1


@dataclass
class TradePosition:
    """F_method 핵심 매매 상태."""

    buy_amount: int
    reference_price: int
    buy_round: int = 1
    sell_round: int = 1
    low_price: int = 0
    observed_low_price: int = 0
    low_from_first_buy: bool = False
    holding_quantity: int = 0
    average_buy_price: int = 0
    buy_prices: list[int] = field(default_factory=lambda: [0] * MAX_ROUND)
    sell_prices: list[int] = field(default_factory=lambda: [0] * MAX_ROUND)
    sell_filled: list[bool] = field(default_factory=lambda: [False] * MAX_ROUND)
    sell_order_quantities: list[int] = field(default_factory=lambda: [0] * MAX_ROUND)
    ma_sell_filled: dict[str, bool] = field(
        default_factory=lambda: {"20일": False, "60일": False, "120일": False}
    )
    last_buy_date: str = ""
    first_buy_date: str = ""

    @property
    def has_holding(self) -> bool:
        return self.holding_quantity > 0


@dataclass
class SimulationResult:
    config: SimulationConfig
    cycle: CycleState
    trades: list[TradeRecord] = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    daily_trace_rows: list[dict[str, object]] = field(default_factory=list)

    @property
    def realized_profit(self) -> int:
        buy_total = sum(
            record.price * record.quantity
            for record in self.trades
            if record.action == "BUY"
        )
        sell_total = sum(
            record.price * record.quantity
            for record in self.trades
            if record.action == "SELL"
        )
        return sell_total - buy_total


@dataclass
class DayDecision:
    """날짜별 검산 CSV에 남길 당일 판정값."""

    buy_open_close: str = ""
    buy_close_reference: str = ""
    buy_passed: str = ""
    buy_reference: int = 0
    sell_target_reached: str = ""


def run_simulation(
    bars: Iterable[DailyBar],
    config: SimulationConfig,
) -> SimulationResult:
    """일봉 목록으로 사이클 탐색과 F_method 매매를 순차 실행한다."""

    result = SimulationResult(config=config, cycle=CycleState())
    position: Optional[TradePosition] = None

    for bar in sorted(bars, key=lambda item: item.trading_date):
        if bar.trading_date <= config.start_date:
            continue

        cycle = result.cycle
        event_start = len(result.events)
        trade_start = len(result.trades)
        decision = DayDecision()

        if cycle.phase == ScanPhase.SEEK_CYCLE_LOW:
            _record_cycle_low(cycle, bar, result)
            cycle.phase = ScanPhase.SEEK_BREAKOUT_HIGH
            _append_daily_trace_row(
                result,
                bar,
                position,
                decision,
                event_start,
                trade_start,
            )
            continue

        if cycle.phase == ScanPhase.SEEK_BREAKOUT_HIGH:
            _handle_breakout_search(cycle, bar, result)
            _append_daily_trace_row(
                result,
                bar,
                position,
                decision,
                event_start,
                trade_start,
            )
            continue

        if cycle.phase == ScanPhase.SEEK_PULLBACK_LOW:
            position = _handle_pullback_search(cycle, bar, config, result)
            if cycle.phase != ScanPhase.TRADING:
                _append_daily_trace_row(
                    result,
                    bar,
                    position,
                    decision,
                    event_start,
                    trade_start,
                )
                continue

        if cycle.phase == ScanPhase.TRADING:
            position = position or _new_position_from_cycle(config, cycle)
            _update_trading_pullback_low(cycle, bar, result)
            _sync_position_low_price(position, cycle, bar)
            _update_reset_low(cycle, position, bar, result)
            if _handle_reset_signal(cycle, position, bar, result):
                position = None
                _append_daily_trace_row(
                    result,
                    bar,
                    position,
                    decision,
                    event_start,
                    trade_start,
                )
                continue
            decision = _run_trading_day(position, bar, result)
            _update_reset_low(cycle, position, bar, result)

        _append_daily_trace_row(
            result,
            bar,
            position,
            decision,
            event_start,
            trade_start,
        )

    return result


def _record_cycle_low(
    cycle: CycleState,
    bar: DailyBar,
    result: SimulationResult,
) -> None:
    cycle.cycle_low = int(bar.low)
    cycle.cycle_low_date = bar.trading_date
    cycle.breakout_high = 0
    cycle.breakout_high_date = ""
    cycle.pullback_low = 0
    cycle.pullback_low_date = ""
    cycle.watch_start_date = ""
    cycle.low_from_first_buy = False
    cycle.reset_low = 0
    cycle.reset_low_date = ""
    result.events.append(
        f"{bar.trading_date} cycle_low 설정: {cycle.cycle_low:,}"
    )


def _handle_breakout_search(
    cycle: CycleState,
    bar: DailyBar,
    result: SimulationResult,
) -> None:
    if bar.low < cycle.cycle_low:
        _record_cycle_low(cycle, bar, result)
        return

    if bar.trading_date <= cycle.cycle_low_date:
        return

    if bar.high > cycle.breakout_high:
        cycle.breakout_high = int(bar.high)
        cycle.breakout_high_date = bar.trading_date
        result.events.append(
            f"{bar.trading_date} breakout_high 갱신: "
            f"{cycle.breakout_high:,}"
        )

    if cycle.breakout_high > cycle.cycle_low * 2:
        cycle.phase = ScanPhase.SEEK_PULLBACK_LOW
        result.events.append(
            f"{bar.trading_date} 2배 돌파: low {cycle.cycle_low:,}, "
            f"high {cycle.breakout_high:,}"
        )


def _handle_pullback_search(
    cycle: CycleState,
    bar: DailyBar,
    config: SimulationConfig,
    result: SimulationResult,
) -> Optional[TradePosition]:
    if bar.high > cycle.breakout_high:
        cycle.breakout_high = int(bar.high)
        cycle.breakout_high_date = bar.trading_date
        cycle.pullback_low = 0
        cycle.pullback_low_date = ""
        result.events.append(
            f"{bar.trading_date} breakout_high 추가 갱신: "
            f"{cycle.breakout_high:,}"
        )
        return None

    if bar.trading_date <= cycle.breakout_high_date:
        return None

    if cycle.pullback_low <= 0 or bar.low < cycle.pullback_low:
        cycle.pullback_low = int(bar.low)
        cycle.pullback_low_date = bar.trading_date
        result.events.append(
            f"{bar.trading_date} pullback_low 갱신: {cycle.pullback_low:,}"
        )

    entry_threshold = breakout_entry_threshold(
        cycle.breakout_high,
        config.breakout_entry_ratio,
    )
    if bar.close <= entry_threshold:
        cycle.phase = ScanPhase.TRADING
        cycle.watch_start_date = bar.trading_date
        first_reference_price = floor_to_krx_tick(entry_threshold)
        result.events.append(
            f"{bar.trading_date} 감시 조건 충족: "
            f"종가 {bar.close:,} <= "
            f"breakout_high {config.breakout_entry_ratio:.3f} drop "
            f"{entry_threshold:,.0f}, "
            f"첫 기준가 {first_reference_price:,}"
        )
        return _new_position_from_cycle(config, cycle)

    return None


def _new_position_from_cycle(
    config: SimulationConfig,
    cycle: CycleState,
) -> TradePosition:
    first_reference_price = floor_to_krx_tick(
        breakout_entry_threshold(cycle.breakout_high, config.breakout_entry_ratio)
    )
    initial_low = 0 if cycle.low_from_first_buy else int(cycle.cycle_low)
    return TradePosition(
        buy_amount=int(config.buy_amount),
        reference_price=first_reference_price,
        sell_round=max(1, min(MAX_ROUND, int(config.initial_sell_round))),
        low_price=initial_low,
        observed_low_price=initial_low,
        low_from_first_buy=bool(cycle.low_from_first_buy),
    )


def _sync_position_low_price(
    position: TradePosition,
    cycle: CycleState,
    bar: DailyBar,
) -> None:
    if position.low_from_first_buy:
        if not position.first_buy_date or bar.trading_date < position.first_buy_date:
            return
        if position.observed_low_price <= 0 or bar.low < position.observed_low_price:
            position.observed_low_price = int(bar.low)
        return
    if cycle.pullback_low <= 0:
        return
    if position.observed_low_price <= 0 or cycle.pullback_low < position.observed_low_price:
        position.observed_low_price = int(cycle.pullback_low)


def _update_reset_low(
    cycle: CycleState,
    position: TradePosition,
    bar: DailyBar,
    result: SimulationResult,
) -> None:
    if not position.first_buy_date or bar.trading_date < position.first_buy_date:
        return
    if cycle.reset_low <= 0 or bar.low < cycle.reset_low:
        cycle.reset_low = int(bar.low)
        cycle.reset_low_date = bar.trading_date
        result.events.append(
            f"{bar.trading_date} reset_low 갱신: {cycle.reset_low:,}"
        )


def _recalculate_buy_reference_price(position: TradePosition) -> None:
    low_price = int(position.low_price)
    if low_price <= 0:
        low_price = min(
            [price for price in position.buy_prices if price > 0]
            or [int(position.reference_price)]
        )
    stock = {
        "매수차수": position.buy_round,
        "매도차수": position.sell_round,
        "매수가": position.buy_prices,
        "저점": low_price,
    }
    position.reference_price = calculate_next_buy_reference_price(stock)


def _handle_reset_signal(
    cycle: CycleState,
    position: TradePosition,
    bar: DailyBar,
    result: SimulationResult,
) -> bool:
    if cycle.reset_low <= 0 or bar.high < cycle.reset_low * 2:
        return False

    reset_price = floor_to_krx_tick(cycle.reset_low * 2)
    if position.has_holding:
        quantity = int(position.holding_quantity)
        position.holding_quantity = 0
        result.trades.append(
            TradeRecord(
                trading_date=bar.trading_date,
                action="SELL",
                price=reset_price,
                quantity=quantity,
                memo="리셋청산",
                holding_quantity_after=0,
                average_buy_price_after=position.average_buy_price,
                low_price_after=position.low_price,
                reference_price_after=position.reference_price,
                sell_round_after=position.sell_round,
            )
        )
        result.events.append(
            f"{bar.trading_date} 리셋 신호 발생: 잔여 {quantity}주 "
            f"{reset_price:,}원 리셋청산"
        )

    cycle.cycle_low = cycle.reset_low
    cycle.cycle_low_date = cycle.reset_low_date
    cycle.breakout_high = int(bar.high)
    cycle.breakout_high_date = bar.trading_date
    cycle.pullback_low = 0
    cycle.pullback_low_date = ""
    cycle.watch_start_date = ""
    cycle.low_from_first_buy = True
    cycle.reset_low = 0
    cycle.reset_low_date = ""
    cycle.phase = ScanPhase.SEEK_PULLBACK_LOW
    result.events.append(
        f"{bar.trading_date} 매수 계획 리셋: cycle_low "
        f"{cycle.cycle_low:,}, breakout_high {cycle.breakout_high:,}"
    )
    return True


def _update_trading_pullback_low(
    cycle: CycleState,
    bar: DailyBar,
    result: SimulationResult,
) -> None:
    if cycle.pullback_low <= 0 or bar.low >= cycle.pullback_low:
        return
    cycle.pullback_low = int(bar.low)
    cycle.pullback_low_date = bar.trading_date
    result.events.append(
        f"{bar.trading_date} 매매중 pullback_low 갱신: {cycle.pullback_low:,}"
    )


def _run_trading_day(
    position: TradePosition,
    bar: DailyBar,
    result: SimulationResult,
) -> DayDecision:
    decision = DayDecision(buy_reference=int(position.reference_price))
    if position.has_holding and bar.trading_date > position.last_buy_date:
        position.sell_order_quantities = _build_sell_order_quantities(
            position.holding_quantity,
            position.sell_round,
        )
        decision.sell_target_reached = _run_sell_path(position, bar, result)

    if position.buy_round <= MAX_ROUND:
        buy_decision = _try_buy_at_close(position, bar, result)
        decision.buy_open_close = buy_decision.buy_open_close
        decision.buy_close_reference = buy_decision.buy_close_reference
        decision.buy_passed = buy_decision.buy_passed

    return decision


def _run_sell_path(
    position: TradePosition,
    bar: DailyBar,
    result: SimulationResult,
) -> str:
    prices = (
        [bar.open, bar.low, bar.close, bar.high, bar.close]
        if bar.bullish
        else [bar.open, bar.high, bar.close, bar.low, bar.close]
    )
    day_reference_price = int(bar.open)
    reached = "N"
    for price in prices:
        while position.has_holding:
            if _is_average_loss_stop_reached(position, int(price)):
                reached = "Y"
                _fill_average_loss_stop_sell(position, bar, result, int(price))
                continue

            plan = _build_sim_sell_plan(position, bar, day_reference_price)
            active_stop = _active_stop_target(plan)
            if active_stop and price <= int(active_stop["가격"]):
                reached = "Y"
                _fill_sell(position, bar, result, active_stop, int(price))
                continue

            limit_target = _next_reached_limit_target(plan, int(price))
            if limit_target is None:
                break
            reached = "Y"
            _fill_sell(position, bar, result, limit_target, int(limit_target["가격"]))
    return reached


def _is_average_loss_stop_reached(
    position: TradePosition,
    current_price: int,
) -> bool:
    if current_price <= 0 or position.average_buy_price <= 0:
        return False
    return current_price <= position.average_buy_price * AVERAGE_LOSS_STOP_RATIO


def _fill_average_loss_stop_sell(
    position: TradePosition,
    bar: DailyBar,
    result: SimulationResult,
    fill_price: int,
) -> None:
    quantity = int(position.holding_quantity)
    if quantity <= 0:
        return

    position.holding_quantity = 0
    position.sell_round = MAX_ROUND + 1
    position.buy_round = MAX_ROUND + 1
    result.trades.append(
        TradeRecord(
            trading_date=bar.trading_date,
            action="SELL",
            price=int(fill_price),
            quantity=quantity,
            memo="35%손절",
            holding_quantity_after=0,
            average_buy_price_after=position.average_buy_price,
            low_price_after=position.low_price,
            reference_price_after=position.reference_price,
            sell_round_after=position.sell_round,
        )
    )


def _build_sim_sell_plan(
    position: TradePosition,
    bar: DailyBar,
    current_price: int,
) -> list[dict[str, object]]:
    sell_round = max(1, min(MAX_ROUND, int(position.sell_round)))
    plan_count = 6 - sell_round
    candidates: list[dict[str, object]] = []

    for index in range(0, MAX_ROUND):
        price = int(position.sell_prices[index]) if index < len(position.sell_prices) else 0
        if price <= 0 or position.sell_filled[index]:
            continue
        candidates.append(
            {
                "항목": f"매도가{index + 1}",
                "가격": price,
                "종류": "지정가",
            }
        )

    for label, price in (
        ("20일", int(bar.ma20)),
        ("60일", int(bar.ma60)),
        ("120일", int(bar.ma120)),
    ):
        if price <= 0 or position.ma_sell_filled.get(label, False):
            continue
        if current_price <= 0 or price == current_price:
            continue
        candidates.append(
            {
                "항목": label,
                "가격": price,
                "종류": "지정가" if price > current_price else "손절대기",
            }
        )

    candidates.sort(key=_sell_candidate_sort_key)
    return candidates[:plan_count]


def _sell_candidate_priority(item: str) -> int:
    if item.startswith("매도가"):
        try:
            index = int(item.replace("매도가", ""))
        except ValueError:
            return 99
        if 1 <= index <= MAX_ROUND:
            return index
    return {"20일": 6, "60일": 7, "120일": 8}.get(item, 99)


def _sell_candidate_sort_key(item: dict[str, object]) -> tuple[int, int, str]:
    label = str(item.get("항목", ""))
    return (
        int(item.get("가격", 0)),
        _sell_candidate_priority(label),
        label,
    )


def _active_stop_target(
    plan: list[dict[str, object]],
) -> Optional[dict[str, object]]:
    stops = [item for item in plan if item.get("종류") == "손절대기"]
    if not stops:
        return None
    return max(stops, key=lambda item: int(item["가격"]))


def _next_reached_limit_target(
    plan: list[dict[str, object]],
    current_price: int,
) -> Optional[dict[str, object]]:
    limits = [
        item
        for item in plan
        if item.get("종류") == "지정가" and int(item.get("가격", 0)) <= current_price
    ]
    if not limits:
        return None
    return min(limits, key=_sell_candidate_sort_key)


def _fill_sell(
    position: TradePosition,
    bar: DailyBar,
    result: SimulationResult,
    target: dict[str, object],
    fill_price: int,
) -> None:
    item = str(target.get("항목", ""))
    sell_round = max(1, min(MAX_ROUND, int(position.sell_round)))
    quantity = (
        int(position.sell_order_quantities[sell_round - 1])
        if sell_round - 1 < len(position.sell_order_quantities)
        else 0
    )
    if quantity <= 0:
        quantity = position.holding_quantity
    quantity = min(position.holding_quantity, quantity)
    if quantity <= 0:
        return

    position.holding_quantity -= quantity
    if item.startswith("매도가"):
        sell_index = int(item.replace("매도가", "")) - 1
        if 0 <= sell_index < len(position.sell_filled):
            position.sell_filled[sell_index] = True
    elif item in position.ma_sell_filled:
        position.ma_sell_filled[item] = True

    position.sell_round = min(MAX_ROUND + 1, position.sell_round + 1)
    if position.observed_low_price > 0:
        position.low_price = (
            min(position.low_price, position.observed_low_price)
            if position.low_price > 0
            else position.observed_low_price
        )
    _recalculate_buy_reference_price(position)
    result.trades.append(
        TradeRecord(
            trading_date=bar.trading_date,
            action="SELL",
            price=int(fill_price),
            quantity=quantity,
            memo=item,
            holding_quantity_after=position.holding_quantity,
            average_buy_price_after=position.average_buy_price,
            low_price_after=position.low_price,
            reference_price_after=position.reference_price,
            sell_round_after=position.sell_round,
        )
    )


def _build_sell_order_quantities(
    holding_quantity: int,
    sell_round: int,
) -> list[int]:
    if holding_quantity <= 0:
        return [0] * MAX_ROUND
    sell_round = max(1, min(MAX_ROUND, int(sell_round)))
    if sell_round >= MAX_ROUND:
        return [0, 0, 0, 0, holding_quantity]

    count = 6 - sell_round
    unit = max(1, round_half_up(holding_quantity * sell_quantity_ratio({}, sell_round)))
    quantities = [0] * MAX_ROUND
    remaining = holding_quantity
    for index in range(sell_round - 1, sell_round - 1 + count):
        if index == sell_round - 1 + count - 1:
            quantity = remaining
        else:
            quantity = min(unit, remaining)
        quantities[index] = max(0, quantity)
        remaining -= quantity
    return quantities


def _sell_quantity_for_round(holding_quantity: int, sell_round: int) -> int:
    if holding_quantity <= 0:
        return 0
    sell_round = max(1, min(MAX_ROUND, int(sell_round)))
    if sell_round >= MAX_ROUND:
        return holding_quantity
    return max(1, round_half_up(holding_quantity * sell_quantity_ratio({}, sell_round)))


def _try_buy_at_close(
    position: TradePosition,
    bar: DailyBar,
    result: SimulationResult,
) -> DayDecision:
    decision_log = DayDecision(
        buy_open_close="Y" if int(bar.open) < int(bar.close) else "N",
        buy_close_reference=(
            "Y" if int(bar.close) < int(position.reference_price) else "N"
        ),
        buy_reference=int(position.reference_price),
    )
    decision = evaluate_first_buy(
        open_price=int(bar.open),
        expected_close_price=int(bar.close),
        reference_price=int(position.reference_price),
        buy_amount=int(position.buy_amount),
    )
    if not decision.eligible:
        decision_log.buy_passed = "N"
        return decision_log

    previous_quantity = position.holding_quantity
    previous_amount = position.average_buy_price * previous_quantity
    added_amount = int(bar.close) * decision.quantity
    new_quantity = previous_quantity + decision.quantity
    average_price = round_half_up((previous_amount + added_amount) / new_quantity)

    buy_index = position.buy_round - 1
    if 0 <= buy_index < MAX_ROUND:
        position.buy_prices[buy_index] = int(bar.close)

    position.holding_quantity = new_quantity
    position.average_buy_price = average_price
    position.sell_prices = build_sell_prices(average_price)
    position.sell_round = 1
    position.sell_filled = [False] * MAX_ROUND
    position.ma_sell_filled = {"20일": False, "60일": False, "120일": False}
    position.buy_round = min(MAX_ROUND + 1, position.buy_round + 1)
    position.observed_low_price = (
        min(position.observed_low_price, int(bar.low))
        if position.observed_low_price > 0
        else int(bar.low)
    )
    position.last_buy_date = bar.trading_date
    if not position.first_buy_date:
        position.first_buy_date = bar.trading_date
        position.low_price = int(bar.low)

    _recalculate_buy_reference_price(position)
    result.trades.append(
        TradeRecord(
            trading_date=bar.trading_date,
            action="BUY",
            price=int(bar.close),
            quantity=decision.quantity,
            memo=f"{buy_index + 1}차 매수",
            holding_quantity_after=position.holding_quantity,
            average_buy_price_after=position.average_buy_price,
            low_price_after=position.low_price,
            reference_price_after=position.reference_price,
            sell_round_after=position.sell_round,
        )
    )
    decision_log.buy_passed = "Y"
    return decision_log


def _append_daily_trace_row(
    result: SimulationResult,
    bar: DailyBar,
    position: Optional[TradePosition],
    decision: DayDecision,
    event_start: int,
    trade_start: int,
) -> None:
    cycle = result.cycle
    day_events = result.events[event_start:]
    day_trades = result.trades[trade_start:]
    buy_trades = [trade for trade in day_trades if trade.action == "BUY"]
    sell_trades = [trade for trade in day_trades if trade.action == "SELL"]

    buy_price = _join_ints(trade.price for trade in buy_trades)
    buy_quantity = _join_ints(trade.quantity for trade in buy_trades)
    buy_amount = _join_ints(trade.price * trade.quantity for trade in buy_trades)
    sell_items = ";".join(trade.memo for trade in sell_trades)
    sell_price = _join_ints(trade.price for trade in sell_trades)
    sell_quantity = _join_ints(trade.quantity for trade in sell_trades)
    sell_amount = _join_ints(trade.price * trade.quantity for trade in sell_trades)

    result.daily_trace_rows.append(
        {
            "종목코드": result.config.code,
            "종목명": result.config.name,
            "날짜": bar.trading_date,
            "단계": cycle.phase.value,
            "시가": int(bar.open),
            "고가": int(bar.high),
            "저가": int(bar.low),
            "종가": int(bar.close),
            "양봉여부": "Y" if bar.bullish else "N",
            "cycle_low일": cycle.cycle_low_date,
            "cycle_low": cycle.cycle_low,
            "breakout_high일": cycle.breakout_high_date,
            "breakout_high": cycle.breakout_high,
            "첫매수기준가": (
                floor_to_krx_tick(
                    breakout_entry_threshold(
                        cycle.breakout_high,
                        result.config.breakout_entry_ratio,
                    )
                )
                if cycle.breakout_high > 0
                else 0
            ),
            "pullback_low일": cycle.pullback_low_date,
            "pullback_low": cycle.pullback_low,
            "감시조건충족일": cycle.watch_start_date,
            "당일고점갱신여부": _event_flag(day_events, "breakout_high"),
            "당일저점갱신여부": _event_flag(day_events, "cycle_low", "pullback_low"),
            "당일감시조건충족여부": _event_flag(day_events, "감시 조건 충족"),
            "당일리셋신호여부": _event_flag(day_events, "리셋"),
            "매수조건_시가종가": decision.buy_open_close,
            "매수조건_종가기준가": decision.buy_close_reference,
            "매수조건_최종통과": decision.buy_passed,
            "매수차수": position.buy_round if position else "",
            "매수기준가": decision.buy_reference,
            "당일매수가": buy_price,
            "당일매수수량": buy_quantity,
            "당일매수금액": buy_amount,
            "보유수량": position.holding_quantity if position else 0,
            "평균매수가": position.average_buy_price if position else 0,
            "매도차수": position.sell_round if position else "",
            "매도가1": _sell_price_at(position, 0),
            "매도가2": _sell_price_at(position, 1),
            "매도가3": _sell_price_at(position, 2),
            "매도가4": _sell_price_at(position, 3),
            "매도가5": _sell_price_at(position, 4),
            "당일매도항목": sell_items,
            "당일매도가": sell_price,
            "당일매도수량": sell_quantity,
            "당일매도금액": sell_amount,
            "매도후보가격도달여부": decision.sell_target_reached,
            "일중가격경로": _intraday_path_text(bar),
            "당일이벤트": " | ".join(day_events),
            "비고": "",
        }
    )


def _event_flag(events: list[str], *patterns: str) -> str:
    return "Y" if any(pattern in event for event in events for pattern in patterns) else "N"


def _sell_price_at(position: Optional[TradePosition], index: int) -> int:
    if position is None or index >= len(position.sell_prices):
        return 0
    return int(position.sell_prices[index])


def _join_ints(values: Iterable[int]) -> str:
    return ";".join(str(int(value)) for value in values)


def _intraday_path_text(bar: DailyBar) -> str:
    if bar.bullish:
        return "시가->저가->종가->고가->종가"
    return "시가->고가->종가->저가->종가"


def export_simulation_csvs(
    result: SimulationResult,
    daily_trace_path: str | Path,
    trade_detail_path: str | Path,
) -> None:
    """날짜별 검산 CSV와 체결 상세 CSV를 저장한다."""

    _write_csv(
        Path(daily_trace_path),
        DAILY_TRACE_COLUMNS,
        result.daily_trace_rows,
    )
    _write_csv(
        Path(trade_detail_path),
        TRADE_DETAIL_COLUMNS,
        _trade_detail_rows(result),
    )


def export_trade_detail_and_summary_csvs(
    result: SimulationResult,
    trade_detail_path: str | Path,
    trade_summary_path: str | Path,
) -> None:
    """체결 상세 CSV와 완료 매매 단위 요약 CSV만 저장한다."""

    _write_csv(
        Path(trade_detail_path),
        TRADE_DETAIL_COLUMNS,
        _trade_detail_rows(result),
    )
    _write_csv(
        Path(trade_summary_path),
        TRADE_SUMMARY_COLUMNS,
        _trade_summary_rows(result),
    )


def _trade_detail_rows(result: SimulationResult) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for trade in result.trades:
        rows.append(
            {
                "종목코드": result.config.code,
                "종목명": result.config.name,
                "날짜": trade.trading_date,
                "구분": "매수" if trade.action == "BUY" else "매도",
                "차수": trade.memo,
                "체결가격": trade.price,
                "체결수량": trade.quantity,
                "매수금액": trade.price * trade.quantity
                if trade.action == "BUY"
                else 0,
                "매도금액": trade.price * trade.quantity
                if trade.action == "SELL"
                else 0,
                "체결후보유수량": trade.holding_quantity_after,
                "체결후평균매수가": trade.average_buy_price_after,
                "저점": trade.low_price_after,
                "체결후매수기준가": trade.reference_price_after,
                "체결후매도차수": trade.sell_round_after,
                "메모": trade.memo,
            }
        )
    return rows


def _trade_summary_rows(result: SimulationResult) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    current_trades: list[TradeRecord] = []
    trade_number = 1

    for trade in result.trades:
        if trade.action == "BUY" and not current_trades:
            current_trades = [trade]
            continue
        if current_trades:
            current_trades.append(trade)
        if (
            current_trades
            and trade.action == "SELL"
            and int(trade.holding_quantity_after) == 0
        ):
            rows.append(
                _make_trade_summary_row(
                    result,
                    trade_number,
                    current_trades,
                )
            )
            trade_number += 1
            current_trades = []

    if rows:
        rows.append(_make_total_summary_row(result, rows))
    return rows


def _make_trade_summary_row(
    result: SimulationResult,
    trade_number: int,
    trades: list[TradeRecord],
) -> dict[str, object]:
    buys = [trade for trade in trades if trade.action == "BUY"]
    sells = [trade for trade in trades if trade.action == "SELL"]
    buy_amount = sum(trade.price * trade.quantity for trade in buys)
    sell_amount = sum(trade.price * trade.quantity for trade in sells)
    profit = sell_amount - buy_amount
    profit_rate = profit / buy_amount if buy_amount > 0 else 0
    first_buy_date = buys[0].trading_date if buys else ""
    last_sell_date = sells[-1].trading_date if sells else ""
    duration = _duration_days(first_buy_date, last_sell_date)
    return {
        "종목코드": result.config.code,
        "종목명": result.config.name,
        "매매회차": trade_number,
        "최초매수일": first_buy_date,
        "최종매도일": last_sell_date,
        "소요기간": duration,
        "매수횟수": len(buys),
        "매도횟수": len(sells),
        "총매수수량": sum(trade.quantity for trade in buys),
        "총매도수량": sum(trade.quantity for trade in sells),
        "총매수금액": buy_amount,
        "총매도금액": sell_amount,
        "수익금": profit,
        "수익율": profit_rate,
    }


def _make_total_summary_row(
    result: SimulationResult,
    rows: list[dict[str, object]],
) -> dict[str, object]:
    buy_amount = sum(int(row.get("총매수금액", 0)) for row in rows)
    sell_amount = sum(int(row.get("총매도금액", 0)) for row in rows)
    profit = sell_amount - buy_amount
    profit_rate = profit / buy_amount if buy_amount > 0 else 0
    return {
        "종목코드": result.config.code,
        "종목명": result.config.name,
        "매매회차": "합계",
        "최초매수일": rows[0].get("최초매수일", ""),
        "최종매도일": rows[-1].get("최종매도일", ""),
        "소요기간": sum(int(row.get("소요기간", 0)) for row in rows),
        "매수횟수": sum(int(row.get("매수횟수", 0)) for row in rows),
        "매도횟수": sum(int(row.get("매도횟수", 0)) for row in rows),
        "총매수수량": sum(int(row.get("총매수수량", 0)) for row in rows),
        "총매도수량": sum(int(row.get("총매도수량", 0)) for row in rows),
        "총매수금액": buy_amount,
        "총매도금액": sell_amount,
        "수익금": profit,
        "수익율": profit_rate,
    }


def _duration_days(start_date: str, end_date: str) -> int:
    if not start_date or not end_date:
        return 0
    return (
        date.fromisoformat(end_date) - date.fromisoformat(start_date)
    ).days


def _write_csv(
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
