"""F_method 메인 실행 파일."""

import contextlib
import faulthandler
import html
import io
import json
import logging
import os
import re
import sys
import threading
import time as time_module
import traceback
import urllib.request
import warnings
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

# 현재 PyQt5/SIP 조합에서 발생하는 무해한 호환성 경고만 숨긴다.
warnings.filterwarnings(
    "ignore",
    message=r"sipPyTypeDict\(\) is deprecated.*",
    category=DeprecationWarning,
)

from PyQt5 import uic
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidgetItem,
)
try:
    from PyQt5.QAxContainer import QAxWidget
except ImportError:  # pragma: no cover - 64비트/비키움 환경
    QAxWidget = None

from f_column import (
    FinishColumn,
    RegColumn,
    SummaryColumn,
    TradeColumn,
    WatchColumn,
    format_won,
    setup_main_window_ui,
)
from f_config import (
    BUY_DECISION_TIME,
    COMMUNICATION_RESTART_EXIT_CODE,
    DAILY_MA_UPDATE_END_TIME,
    DAILY_MA_REQUEST_INTERVAL_MS,
    DAILY_MA_UPDATE_START_TIME,
    MAX_ROUND,
    MIN_ROUND,
    ORDER_INTERVAL_MS,
    PRICE_LOOKBACK_DAYS,
    RESTART_REQUEST_PATH,
    COMPLETED_RESULT_CSV_PATH,
    DAILY_RESULT_CSV_PATH,
    LOG_DIR,
    SELL_RESULT_CSV_PATH,
    SUMMARY_EXPORT_TIME,
    SUMMARY_STATE_PATH,
    STATE_PATH,
    UI_PATH,
)
from f_order_manager import BuyOrderRequest, SequentialBuyOrderQueue
from f_registration_settings import load_buy_amount, save_buy_amount
from f_state_store import load_stocks, save_stocks
from f_strategy_1 import (
    build_active_sell_plan,
    build_sell_prices,
    calculate_buy_quantity,
    calculate_next_buy_reference_price,
    evaluate_first_buy,
    sell_quantity_ratio,
    round_half_up,
)
from f_trade_state import (
    BUY_ACCEPTED,
    BUY_FAILED,
    BUY_QUEUED,
    BUY_SENT,
    COMPLETED_WATCH,
    HOLDING,
    PARTIALLY_FILLED,
    WAITING,
    ceil_to_krx_tick,
    create_stock,
    floor_to_krx_tick,
)
from f_trade_summary import (
    add_sell_record,
    empty_summary_state,
    export_daily_csvs,
    load_summary_state,
    make_completed_record,
    make_sell_record,
    save_summary_state,
)


REG_TABLE_STATES = {
    WAITING,
    BUY_QUEUED,
    BUY_SENT,
    BUY_ACCEPTED,
    BUY_FAILED,
}
TRADE_TABLE_STATES = {PARTIALLY_FILLED, HOLDING}
AVERAGE_LOSS_STOP_RATIO = 0.65
AVERAGE_LOSS_STOP_ITEM = "35%손절"
BREAK_HIGH_OPTIONS = (
    ("checkBox_1", 0.45),
    ("checkBox_2", 0.475),
    ("checkBox_3", 0.50),
    ("checkBox_4", 0.525),
    ("checkBox_5", 0.55),
    ("checkBox_6", 0.575),
    ("checkBox_7", 0.60),
)

RUNTIME_LOGGER = logging.getLogger("F_method")
CRASH_LOG_PATH = None
FATAL_LOG_HANDLE = None
_EXCEPTION_HOOK_INSTALLED = False
SLACK_WEBHOOK_URL = os.environ.get("F_METHOD_SLACK_WEBHOOK_URL", "").strip()


def _send_slack_message(message: str) -> None:
    """슬랙 웹훅으로 간단한 텍스트 메시지를 전송한다."""

    if not SLACK_WEBHOOK_URL:
        return
    try:
        payload = json.dumps({"text": message}).encode("utf-8")
        request = urllib.request.Request(
            SLACK_WEBHOOK_URL,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            response.read()
    except Exception as error:
        RUNTIME_LOGGER.warning("Slack 전송 실패: %s", error)


def _write_crash_log(title: str, exc_type, exc_value, exc_traceback) -> None:
    """처리되지 않은 예외의 전체 traceback을 별도 파일에 기록한다."""

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        if CRASH_LOG_PATH is not None:
            with open(CRASH_LOG_PATH, "a", encoding="utf-8") as file:
                file.write(f"\n[{timestamp}] {title}\n")
                traceback.print_exception(exc_type, exc_value, exc_traceback, file=file)
                file.flush()
    except Exception:
        pass
    try:
        RUNTIME_LOGGER.critical(
            title,
            exc_info=(exc_type, exc_value, exc_traceback),
        )
    except Exception:
        pass


def setup_runtime_logging() -> None:
    """실행·UI·예외 로그와 가능한 범위의 네이티브 충돌 로그를 준비한다."""

    global CRASH_LOG_PATH, FATAL_LOG_HANDLE, _EXCEPTION_HOOK_INSTALLED

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    day_text = datetime.now().strftime("%Y-%m-%d")
    runtime_path = LOG_DIR / f"f_method_{day_text}.log"
    CRASH_LOG_PATH = LOG_DIR / f"f_crash_{day_text}.log"
    fatal_path = LOG_DIR / f"f_fatal_{day_text}.log"
    CRASH_LOG_PATH.touch(exist_ok=True)

    RUNTIME_LOGGER.setLevel(logging.INFO)
    RUNTIME_LOGGER.propagate = False
    if not RUNTIME_LOGGER.handlers:
        handler = logging.FileHandler(runtime_path, encoding="utf-8")
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        )
        RUNTIME_LOGGER.addHandler(handler)

    if FATAL_LOG_HANDLE is None:
        try:
            FATAL_LOG_HANDLE = open(fatal_path, "a", encoding="utf-8", buffering=1)
            faulthandler.enable(FATAL_LOG_HANDLE, all_threads=True)
        except Exception as error:
            RUNTIME_LOGGER.error("네이티브 충돌 로그 준비 실패: %s", error)

    if not _EXCEPTION_HOOK_INSTALLED:
        previous_hook = sys.excepthook

        def exception_hook(exc_type, exc_value, exc_traceback):
            _write_crash_log("처리되지 않은 Python 예외", exc_type, exc_value, exc_traceback)
            previous_hook(exc_type, exc_value, exc_traceback)

        sys.excepthook = exception_hook

        if hasattr(threading, "excepthook"):
            previous_thread_hook = threading.excepthook

            def thread_exception_hook(args):
                _write_crash_log(
                    f"스레드 예외: {getattr(args.thread, 'name', '')}",
                    args.exc_type,
                    args.exc_value,
                    args.exc_traceback,
                )
                previous_thread_hook(args)

            threading.excepthook = thread_exception_hook
        _EXCEPTION_HOOK_INSTALLED = True

    RUNTIME_LOGGER.info("프로그램 로그 기록 시작 / PID=%s", os.getpid())


@dataclass
class KiwoomOrder:
    rqname: str
    order_type: int
    code: str
    quantity: int
    price: int
    hoga: str
    original_order_no: str = ""
    meta: Optional[Dict[str, Any]] = None


def parse_int(text) -> int:
    value = str(text or "").strip().replace(",", "").replace("+", "")
    value = value.replace("-", "")
    if not value:
        return 0
    match = re.search(r"\d+", value)
    return int(match.group(0)) if match else 0


def mask_account_number(account_no: str) -> str:
    digits = str(account_no or "").strip()
    if len(digits) <= 4:
        return "*" * len(digits)
    return f"{'*' * (len(digits) - 4)}{digits[-4:]}"


def calculate_upper_limit_price(previous_close: int) -> int:
    """전일 종가 기준 상한가를 호가 단위로 내림 계산한다."""

    if previous_close <= 0:
        return 0
    return floor_to_krx_tick(previous_close * 1.3)


def calculate_lower_limit_price(previous_close: int) -> int:
    """전일 종가 기준 하한가를 호가 단위로 올림 계산한다."""

    if previous_close <= 0:
        return 0
    return ceil_to_krx_tick(previous_close * 0.7)


def normalize_date_text(value) -> str:
    """pykrx/문자열 날짜를 YYYY-MM-DD 형식으로 맞춘다."""

    text = str(value)
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    digits = re.sub(r"\D", "", text)
    if len(digits) >= 8:
        return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    return ""


class FMainWindow(QMainWindow):
    """F_method의 메인 윈도우."""

    def __init__(self):
        super().__init__()

        if not UI_PATH.is_file():
            raise FileNotFoundError(f"UI 파일을 찾을 수 없습니다: {UI_PATH}")

        uic.loadUi(str(UI_PATH), self)
        setup_main_window_ui(self)

        self.stocks: Dict[str, dict] = {}
        self.strategy_running = False
        self.exchange_trading_day = False
        self.ocx = None
        self.logged_in = False
        self._auto_restart_enabled = "--auto-start" in sys.argv
        self._restart_requested = False
        self.account_no = ""
        self.real_screen_no = "9300"
        self.real_registered_codes: set[str] = set()
        self._screen_no = 9400
        self._kiwoom_order_queue: List[KiwoomOrder] = []
        self._last_order_sent_at = 0.0
        self._order_meta_by_no: Dict[str, Dict[str, Any]] = {}
        self._pending_order_meta_by_code: Dict[str, List[Dict[str, Any]]] = {}
        self._pending_buy_by_code: Dict[str, Dict[str, Any]] = {}
        self._pending_daily_closes: Dict[str, str] = {}
        self._pending_balance_sync = False
        self.account_recovery_ready = False
        self._account_recovery_in_progress = False
        self._account_recovery_stage = ""
        self._balance_sync_snapshot: Dict[str, Dict[str, int]] = {}
        self._recovery_saved_snapshot: Dict[str, Dict[str, Any]] = {}
        self._recovery_unfilled_orders: Dict[str, Dict[str, Any]] = {}
        self._recovery_event_during_sync = False
        self._sell_plan_create_date = ""
        self._summary_export_date = ""
        self._completion_close_process_date = ""
        self._retention_cleanup_date = ""
        self.summary_state = empty_summary_state()
        self._daily_close_requester: Optional[
            Callable[[str, str], bool]
        ] = None
        self._daily_ma_request_date = ""
        self._daily_ma_pending_codes: set[str] = set()
        self._daily_ma_request_queue: list[str] = []
        self._daily_ma_success_count = 0
        self._daily_ma_failure_count = 0
        self._daily_ma_missing_requester_log_date = ""
        self._daily_ma_start_time = time.fromisoformat(
            DAILY_MA_UPDATE_START_TIME
        )
        self._daily_ma_end_time = time.fromisoformat(DAILY_MA_UPDATE_END_TIME)
        self.daily_ma_request_timer = QTimer(self)
        self.daily_ma_request_timer.setSingleShot(True)
        self.daily_ma_request_timer.timeout.connect(
            self._send_next_daily_ma_request
        )
        self._buy_decision_time = time.fromisoformat(BUY_DECISION_TIME)
        self.buy_order_queue = SequentialBuyOrderQueue(
            interval_ms=ORDER_INTERVAL_MS,
            sender=self._send_kiwoom_market_buy,
            on_result=self._on_buy_order_send_result,
            parent=self,
        )
        self.market_clock_timer = QTimer(self)
        self.market_clock_timer.setInterval(200)
        self.market_clock_timer.timeout.connect(self.process_market_clock)
        self.kiwoom_order_timer = QTimer(self)
        self.kiwoom_order_timer.setSingleShot(True)
        self.kiwoom_order_timer.timeout.connect(self._drain_kiwoom_order_queue)
        self._realtime_ui_codes: set[str] = set()
        self._full_table_refresh_in_progress = False
        self._full_table_refresh_requested = False
        self._reg_sort_column: Optional[RegColumn] = None
        self._reg_sort_ascending = True
        self._trade_sort_column: Optional[TradeColumn] = None
        self._trade_sort_ascending = True
        self.realtime_ui_timer = QTimer(self)
        self.realtime_ui_timer.setSingleShot(True)
        self.realtime_ui_timer.setInterval(500)
        self.realtime_ui_timer.timeout.connect(self._flush_realtime_ui_refresh)
        self._connect_signals()
        self._load_registration_buy_amount()
        self._load_saved_stocks()
        self._load_summary_state()

    def _connect_signals(self) -> None:
        sell_method_buttons = (
            ("pushButton_add0", "원안"),
            ("pushButton_add0_2", "원안s"),
            ("pushButton_add1", "1안"),
            ("pushButton_add2", "2안"),
            ("pushButton_add3", "3안"),
            ("pushButton_add4", "4안"),
            ("pushButton_add5", "5안"),
            ("pushButton_add6", "6안"),
            ("pushButton_add7", "7안"),
        )
        for button_name, sell_method in sell_method_buttons:
            if hasattr(self, button_name):
                getattr(self, button_name).clicked.connect(
                    lambda _checked=False, method=sell_method: self.add_stock(method)
                )
        if hasattr(self, "pushButton_add"):
            self.pushButton_add.clicked.connect(
                lambda _checked=False: self.add_stock("원안")
            )
        self.pushButton_reset.clicked.connect(self.reset_inputs)
        self.pushButton_save.clicked.connect(self.save_stock_state)
        self.pushButton_start.clicked.connect(self.start_strategy)
        self.pushButton_stop.clicked.connect(self.stop_strategy)
        self.lineEdit_cost.editingFinished.connect(
            self._save_registration_buy_amount
        )
        self.tableWidget_trade.horizontalHeader().sectionClicked.connect(
            self._on_trade_header_clicked
        )
        self.tableWidget_reg.horizontalHeader().sectionClicked.connect(
            self._on_reg_header_clicked
        )

    def _on_reg_header_clicked(self, section: int) -> None:
        sortable_columns = {
            int(RegColumn.NAME): RegColumn.NAME,
            int(RegColumn.SELL_METHOD): RegColumn.SELL_METHOD,
        }
        column = sortable_columns.get(int(section))
        if column is None:
            return
        if self._reg_sort_column == column:
            self._reg_sort_ascending = not self._reg_sort_ascending
        else:
            self._reg_sort_column = column
            self._reg_sort_ascending = True
        self.tableWidget_reg.horizontalHeader().setSortIndicator(
            int(column),
            Qt.AscendingOrder if self._reg_sort_ascending else Qt.DescendingOrder,
        )
        self.tableWidget_reg.horizontalHeader().setSortIndicatorShown(True)
        self.refresh_reg_table()

    def _on_trade_header_clicked(self, section: int) -> None:
        sortable_columns = {
            int(TradeColumn.NAME): TradeColumn.NAME,
            int(TradeColumn.SELL_METHOD): TradeColumn.SELL_METHOD,
            int(TradeColumn.BUY_ROUND): TradeColumn.BUY_ROUND,
            int(TradeColumn.SELL_ROUND): TradeColumn.SELL_ROUND,
        }
        column = sortable_columns.get(int(section))
        if column is None:
            return
        if self._trade_sort_column == column:
            self._trade_sort_ascending = not self._trade_sort_ascending
        else:
            self._trade_sort_column = column
            self._trade_sort_ascending = True
        self.tableWidget_trade.horizontalHeader().setSortIndicator(
            int(column),
            Qt.AscendingOrder if self._trade_sort_ascending else Qt.DescendingOrder,
        )
        self.tableWidget_trade.horizontalHeader().setSortIndicatorShown(True)
        self.refresh_trade_table()

    @staticmethod
    def _parse_positive_int(text: str, label: str) -> int:
        cleaned = text.strip().replace(",", "")
        if not re.fullmatch(r"\d+", cleaned):
            raise ValueError(f"{label}은(는) 0보다 큰 정수여야 합니다.")
        value = int(cleaned)
        if value <= 0:
            raise ValueError(f"{label}은(는) 0보다 큰 정수여야 합니다.")
        return value

    def _read_and_validate_inputs(self) -> Tuple[str, int, int, int]:
        code = self.lineEdit_code.text().strip()
        if not re.fullmatch(r"\d{6}", code):
            raise ValueError("종목 코드는 6자리 숫자로 입력해야 합니다.")
        if code in self.stocks:
            raise ValueError(f"{code} 종목은 이미 등록되어 있습니다.")

        reference_price = self._parse_positive_int(
            self.lineEdit_ref.text(), "기준가"
        )
        buy_amount = self._parse_positive_int(
            self.lineEdit_cost.text(), "매수 금액"
        )
        round_number = self._parse_positive_int(
            self.lineEdit_number.text(), "차수"
        )
        if not MIN_ROUND <= round_number <= MAX_ROUND:
            raise ValueError(
                f"차수는 {MIN_ROUND}부터 {MAX_ROUND}까지 입력할 수 있습니다."
            )

        return code, reference_price, buy_amount, round_number

    def _read_selected_break_high(self) -> float:
        """종목 등록 시 선택된 B.H 값 하나를 반환한다."""

        selected = [
            value
            for checkbox_name, value in BREAK_HIGH_OPTIONS
            if hasattr(self, checkbox_name)
            and getattr(self, checkbox_name).isChecked()
        ]
        if not selected:
            raise ValueError("B.H 기준을 하나 선택해 주세요.")
        if len(selected) > 1:
            raise ValueError("B.H 기준은 하나만 선택할 수 있습니다.")
        return float(selected[0])

    def _load_registration_buy_amount(self) -> None:
        amount = load_buy_amount()
        if amount > 0 and not self.lineEdit_cost.text().strip():
            self.lineEdit_cost.setText(f"{amount:,}")

    def _save_registration_buy_amount(self) -> None:
        text = self.lineEdit_cost.text().strip().replace(",", "")
        if not text.isdigit() or int(text) <= 0:
            return
        try:
            save_buy_amount(int(text))
        except (OSError, ValueError):
            pass

    def add_stock(self, sell_method: str = "원안") -> None:
        """입력값과 pykrx 조회 결과를 검증한 뒤 종목을 등록한다."""

        try:
            code, raw_reference, buy_amount, round_number = (
                self._read_and_validate_inputs()
            )
            break_high = self._read_selected_break_high()
        except ValueError as error:
            self._show_registration_error(str(error))
            return

        existing_stock = self.stocks.get(code)
        if existing_stock is not None and bool(existing_stock.get("watch등록", False)):
            QMessageBox.warning(self, "종목 등록 실패", "이미 매매 완료한 종목 입니다")
            self._append_reg_log(f"[등록 거부] {code} 이미 매매 완료한 종목")
            return

        market_data = self._fetch_name_and_latest_close(code)
        if market_data is None:
            self._show_registration_error(
                f"{code} 종목을 pykrx에서 조회하지 못했습니다."
            )
            return

        name, current_price, price_date, ma20, ma60, ma120, daily_rows = market_data
        reference_price = floor_to_krx_tick(raw_reference)

        self.stocks[code] = create_stock(
            code=code,
            name=name,
            round_number=round_number,
            buy_amount=buy_amount,
            reference_price=reference_price,
            current_price=current_price,
            price_date=price_date,
            sell_method=sell_method,
            break_high=break_high,
        )
        self.stocks[code]["20일"] = ma20
        self.stocks[code]["60일"] = ma60
        self.stocks[code]["120일"] = ma120
        self.stocks[code]["일봉종가"] = daily_rows[-160:]
        self._recalculate_daily_indicators(self.stocks[code])
        self._save_stocks_silently()
        self.refresh_reg_table()
        self._append_reg_log(
            f"[등록] {code} {name} / B.H {break_high:g} / 매매안 {sell_method} / 차수 {round_number} / "
            f"기준가 {reference_price:,}원 / 현재가 {current_price:,}원"
        )

    def _fetch_name_and_latest_close(
        self, code: str
    ) -> Optional[Tuple[str, int, str, int, int, int, list[dict]]]:
        """종목명, 최근 종가와 20일·60일·120일 이동평균을 가져온다."""

        try:
            # pykrx 1.2.x는 import 중 KRX 로그인 안내를 콘솔에 출력한다.
            # 종가 조회는 로그인 없이 가능하므로 불필요한 출력만 가린다.
            with contextlib.redirect_stdout(io.StringIO()):
                with contextlib.redirect_stderr(io.StringIO()):
                    from pykrx import stock
        except Exception as error:
            self._append_reg_log(f"[pykrx 오류] 불러오기 실패: {error}")
            return None

        try:
            name = self._fetch_stock_name(code, stock)
            if not name:
                return None

            end_date = datetime.now().date()
            start_date = end_date - timedelta(days=PRICE_LOOKBACK_DAYS)
            frame = stock.get_market_ohlcv_by_date(
                start_date.strftime("%Y%m%d"),
                end_date.strftime("%Y%m%d"),
                code,
            )
            if frame is None or frame.empty or "종가" not in frame.columns:
                return None

            daily_rows = self._daily_rows_from_ohlcv_frame(
                frame,
                include_today_close=True,
                target_date=end_date,
            )
            closes = [int(row["종가"]) for row in daily_rows]
            if len(closes) < 120:
                self._append_reg_log(
                    f"[pykrx 오류] {code}: 이동평균 계산에 필요한 "
                    f"120거래일 데이터 부족 ({len(closes)}일)"
                )
                return None

            latest_date = daily_rows[-1]["날짜"]
            latest_close = int(daily_rows[-1]["종가"])
            if latest_close <= 0:
                return None
            ma20 = round_half_up(sum(closes[-20:]) / 20)
            ma60 = round_half_up(sum(closes[-60:]) / 60)
            ma120 = round_half_up(sum(closes[-120:]) / 120)
            return name, latest_close, latest_date, ma20, ma60, ma120, daily_rows
        except Exception as error:
            self._append_reg_log(f"[pykrx 오류] {code}: {error}")
            return None

    def _fetch_stock_name(self, code: str, pykrx_stock) -> Optional[str]:
        """KRX 인증 가능 시 pykrx를, 그 외에는 공개 종목 페이지를 사용한다."""

        if os.getenv("KRX_ID") and os.getenv("KRX_PW"):
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(io.StringIO()):
                        name = pykrx_stock.get_market_ticker_name(code)
                if isinstance(name, str) and name.strip() and name.strip() != code:
                    return name.strip()
            except Exception:
                pass

        return self._fetch_stock_name_from_naver(code)

    def _fetch_stock_name_from_naver(self, code: str) -> Optional[str]:
        """pykrx의 KRX 종목명 조회가 불가능할 때 종목명을 보조 조회한다."""

        url = f"https://finance.naver.com/item/main.naver?code={code}"
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                encoding = response.headers.get_content_charset() or "euc-kr"
                page = response.read().decode(encoding, errors="ignore")
        except Exception as error:
            self._append_reg_log(f"[종목명 조회 오류] {code}: {error}")
            return None

        patterns = (
            r'<div[^>]+class="wrap_company"[^>]*>.*?<h2[^>]*>\s*<a[^>]*>(.*?)</a>',
            r"<title>\s*(.*?)\s*[:\-]\s*네이버",
        )
        for pattern in patterns:
            match = re.search(pattern, page, flags=re.IGNORECASE | re.DOTALL)
            if not match:
                continue
            name = re.sub(r"<[^>]+>", "", match.group(1))
            name = html.unescape(name).strip()
            if name and name != code:
                return name
        return None

    def _daily_rows_from_ohlcv_frame(
        self,
        frame,
        *,
        include_today_close: bool,
        target_date: date,
    ) -> list[dict]:
        """OHLCV frame에서 기준일 이전/이하의 날짜별 종가 목록을 만든다."""

        rows: list[dict] = []
        if frame is None or frame.empty or "종가" not in frame.columns:
            return rows
        for index, row in frame.iterrows():
            row_date = index.date()
            if include_today_close:
                allowed = row_date <= target_date
            else:
                allowed = row_date < target_date
            close_price = abs(int(row["종가"]))
            if allowed and close_price > 0:
                rows.append(
                    {
                        "날짜": row_date.isoformat(),
                        "종가": close_price,
                    }
                )
        rows.sort(key=lambda item: item["날짜"])
        return rows

    def _merge_daily_close_rows(self, stock: dict, new_rows: Iterable[dict]) -> int:
        """저장된 일봉종가에 새 거래일 종가를 병합하고 추가 개수를 반환한다."""

        existing = {
            normalize_date_text(row.get("날짜", "")): int(row.get("종가", 0))
            for row in stock.get("일봉종가", [])
            if isinstance(row, dict)
            and normalize_date_text(row.get("날짜", ""))
            and int(row.get("종가", 0)) > 0
        }
        before_dates = set(existing)
        for row in new_rows:
            if not isinstance(row, dict):
                continue
            date_text = normalize_date_text(row.get("날짜", ""))
            close_price = int(row.get("종가", 0))
            if date_text and close_price > 0:
                existing[date_text] = close_price
        merged = [
            {"날짜": date_text, "종가": close_price}
            for date_text, close_price in sorted(existing.items())
        ][-160:]
        stock["일봉종가"] = merged
        return len(set(existing) - before_dates)

    def _recalculate_daily_indicators(self, stock: dict) -> bool:
        """저장된 일봉종가에서 20/60/120일, 전일종가, 상·하한가를 계산한다."""

        rows = [
            row for row in stock.get("일봉종가", [])
            if isinstance(row, dict) and int(row.get("종가", 0)) > 0
        ]
        rows.sort(key=lambda item: normalize_date_text(item.get("날짜", "")))
        stock["일봉종가"] = rows[-160:]
        closes = [int(row["종가"]) for row in stock["일봉종가"]]
        if len(closes) < 120:
            return False
        stock["20일"] = round_half_up(sum(closes[-20:]) / 20)
        stock["60일"] = round_half_up(sum(closes[-60:]) / 60)
        stock["120일"] = round_half_up(sum(closes[-120:]) / 120)
        stock["전일종가"] = int(closes[-1])
        stock["상한가"] = calculate_upper_limit_price(stock["전일종가"])
        stock["하한가"] = calculate_lower_limit_price(stock["전일종가"])
        stock["가격제한기준일"] = normalize_date_text(stock["일봉종가"][-1]["날짜"])
        stock["과거종가"] = closes[-119:]
        return True

    def _last_saved_daily_close_date(self, stock: dict) -> Optional[date]:
        rows = [
            row for row in stock.get("일봉종가", [])
            if isinstance(row, dict) and normalize_date_text(row.get("날짜", ""))
        ]
        if not rows:
            return None
        last_text = max(normalize_date_text(row["날짜"]) for row in rows)
        try:
            return date.fromisoformat(last_text)
        except ValueError:
            return None

    def refresh_previous_close_limits_before_login(self) -> None:
        """시작 버튼 실행 시 키움 로그인 전에 일봉종가와 이동평균을 누적 갱신한다."""

        if not self.stocks:
            return

        now = datetime.now()
        include_today_close = now.time() >= time(15, 31)
        target_date = now.date()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                with contextlib.redirect_stderr(io.StringIO()):
                    from pykrx import stock as pykrx_stock
        except Exception as error:
            self._append_trade_log(f"[가격제한 갱신 실패] pykrx 불러오기 실패: {error}")
            return

        success_count = 0
        failure_count = 0
        end_date = target_date.strftime("%Y%m%d")
        added_total = 0
        for code, item in self.stocks.items():
            try:
                last_saved_date = self._last_saved_daily_close_date(item)
                if last_saved_date is None or len(item.get("일봉종가", [])) < 120:
                    start_fetch_date = target_date - timedelta(days=PRICE_LOOKBACK_DAYS)
                else:
                    start_fetch_date = last_saved_date + timedelta(days=1)

                if start_fetch_date <= target_date:
                    frame = pykrx_stock.get_market_ohlcv_by_date(
                        start_fetch_date.strftime("%Y%m%d"),
                        end_date,
                        code,
                    )
                    new_rows = self._daily_rows_from_ohlcv_frame(
                        frame,
                        include_today_close=include_today_close,
                        target_date=target_date,
                    )
                else:
                    new_rows = []
                added_count = self._merge_daily_close_rows(item, new_rows)

                if not self._recalculate_daily_indicators(item):
                    # 저장 데이터가 부족하거나 깨진 경우 한 번 전체 기간으로 복구한다.
                    frame = pykrx_stock.get_market_ohlcv_by_date(
                        (target_date - timedelta(days=PRICE_LOOKBACK_DAYS)).strftime("%Y%m%d"),
                        end_date,
                        code,
                    )
                    full_rows = self._daily_rows_from_ohlcv_frame(
                        frame,
                        include_today_close=include_today_close,
                        target_date=target_date,
                    )
                    item["일봉종가"] = []
                    added_count = self._merge_daily_close_rows(item, full_rows)
                    if not self._recalculate_daily_indicators(item):
                        raise ValueError(
                            f"120거래일 종가 부족 ({len(item.get('일봉종가', []))}일)"
                        )
            except Exception as error:
                failure_count += 1
                self._append_trade_log(f"[일봉 갱신 실패] {code}: {error}")
                continue

            item["상한가시가매도대기"] = False
            item["상한가시가매도해제"] = False
            added_total += added_count
            success_count += 1

        if success_count:
            try:
                save_stocks(STATE_PATH, self.stocks)
            except Exception as error:
                self._append_trade_log(f"[일봉 저장 실패] {error}")
        self.refresh_all_tables()
        basis_text = "당일 종가" if include_today_close else "전일 종가"
        self._append_trade_log(
            f"[일봉/이동평균 갱신 완료] 기준 {basis_text} / "
            f"성공 {success_count}개 / 실패 {failure_count}개 / "
            f"추가 거래일 {added_total}개"
        )

    def reset_inputs(self) -> None:
        """매수 금액을 제외한 등록 입력값을 비운다."""

        self.lineEdit_code.clear()
        self.lineEdit_ref.clear()
        self.lineEdit_number.clear()
        self.lineEdit_code.setFocus()

    def set_daily_close_requester(
        self,
        requester: Optional[Callable[[str, str], bool]],
    ) -> None:
        """키움 일봉 TR 요청 함수(code, 거래일)를 연결한다."""

        self._daily_close_requester = requester
        self._daily_ma_missing_requester_log_date = ""

    def set_exchange_trading_day(self, is_trading_day: bool) -> None:
        """키움 장 운영 상태를 통해 오늘의 거래일 여부를 설정한다."""

        self.exchange_trading_day = bool(is_trading_day)

    def login_kiwoom(self) -> bool:
        """키움 OpenAPI+ 로그인 창을 열고 이벤트를 연결한다."""

        if self.logged_in:
            return True
        if QAxWidget is None:
            self._append_trade_log(
                "[키움] QAxContainer를 사용할 수 없습니다. 32비트 키움 환경에서 실행해야 합니다."
            )
            return False
        if self.ocx is None:
            self.ocx = QAxWidget("KHOPENAPI.KHOpenAPICtrl.1")
            if self.ocx.isNull():
                self._append_trade_log("[키움] OpenAPI+ OCX 생성 실패")
                self.ocx = None
                return False
            self.ocx.OnEventConnect.connect(self._on_event_connect)
            self.ocx.OnReceiveRealData.connect(self._on_receive_real_data)
            self.ocx.OnReceiveTrData.connect(self._on_receive_tr_data)
            self.ocx.OnReceiveChejanData.connect(self._on_receive_chejan_data)
            self.ocx.OnReceiveMsg.connect(self._on_receive_msg)
        result = self.ocx.dynamicCall("CommConnect()")
        if result != 0:
            self._append_trade_log(f"[키움] 로그인 창 호출 실패: {result}")
            return False
        self._append_trade_log("[키움] 로그인 창을 열었습니다.")
        return True

    def _on_event_connect(self, err_code: int) -> None:
        if err_code != 0:
            self.logged_in = False
            self.account_recovery_ready = False
            if err_code == -106 and self.strategy_running and self._auto_restart_enabled:
                self._request_restart_after_communication_loss(err_code)
                return
            self._append_trade_log(f"[키움] 로그인 실패: {err_code}")
            return
        accounts = str(self.ocx.dynamicCall("GetLoginInfo(QString)", "ACCNO") or "")
        account_list = [account.strip() for account in accounts.split(";") if account.strip()]
        self.account_no = account_list[0] if account_list else ""
        self.logged_in = True
        self.exchange_trading_day = True
        user_id = self.ocx.dynamicCall("GetLoginInfo(QString)", "USER_ID")
        self._append_trade_log(
            f"[키움] 로그인 성공: {user_id}, 계좌: {mask_account_number(self.account_no)}"
        )
        self._update_real_registrations()
        self._start_account_recovery()

    def _request_restart_after_communication_loss(self, err_code: int) -> None:
        """Lock trading, persist state, and ask f_auto.py for a safe restart."""

        if self._restart_requested:
            return
        self._restart_requested = True
        self.strategy_running = False
        self.account_recovery_ready = False
        self._account_recovery_in_progress = False
        self.market_clock_timer.stop()
        self.daily_ma_request_timer.stop()
        self.kiwoom_order_timer.stop()
        self.realtime_ui_timer.stop()
        self._realtime_ui_codes.clear()
        self._daily_ma_request_queue.clear()
        self._daily_ma_pending_codes.clear()
        self._kiwoom_order_queue.clear()
        self.buy_order_queue.clear()

        self._append_trade_log(
            f"[키움 통신 종료] 오류 {err_code}. 주문을 잠그고 안전 재시작을 요청합니다."
        )
        self._save_stocks_silently()
        self._save_summary_state()
        request = {
            "reason": "kiwoom_communication_loss",
            "error_code": int(err_code),
            "requested_at": datetime.now().isoformat(timespec="seconds"),
            "pid": os.getpid(),
        }
        temporary_path = RESTART_REQUEST_PATH.with_suffix(".tmp")
        try:
            temporary_path.write_text(
                json.dumps(request, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            temporary_path.replace(RESTART_REQUEST_PATH)
        except Exception as error:
            self._append_trade_log(f"[재시작 요청 저장 실패] {error}")

        QTimer.singleShot(
            300,
            lambda: QApplication.instance().exit(COMMUNICATION_RESTART_EXIT_CODE),
        )

    def _next_screen_no(self) -> str:
        self._screen_no += 1
        if self._screen_no > 9999:
            self._screen_no = 9400
        return str(self._screen_no)

    def _real_data(self, code: str, fid: int) -> str:
        if self.ocx is None:
            return ""
        return str(self.ocx.dynamicCall("GetCommRealData(QString, int)", code, fid)).strip()

    def _chejan(self, fid: int) -> str:
        if self.ocx is None:
            return ""
        return str(self.ocx.dynamicCall("GetChejanData(int)", fid)).strip()

    @staticmethod
    def _normalize_code(code: str) -> str:
        return str(code or "").strip().lstrip("A").zfill(6)

    def _update_real_registrations(self) -> None:
        if self.ocx is None or not self.logged_in:
            return
        target_codes = {
            code for code, stock in self.stocks.items()
            if not stock.get("감시중지", False)
        }
        if target_codes == self.real_registered_codes:
            return
        self._remove_all_real_registrations()
        if not target_codes:
            return
        codes_text = ";".join(sorted(target_codes))
        # 10 현재가/예상체결가, 16 시가, 17 고가, 18 저가, 20 체결시간,
        # 23 예상체결 관련 값(환경에 따라 미수신 가능)
        result = self.ocx.dynamicCall(
            "SetRealReg(QString, QString, QString, QString)",
            self.real_screen_no,
            codes_text,
            "10;16;17;18;20;23",
            "0",
        )
        if result == 0:
            self.real_registered_codes = target_codes
            self._append_trade_log(f"[키움] 실시간 등록: {len(target_codes)}종목")
        else:
            self._append_trade_log(f"[키움] 실시간 등록 실패: {result}")

    def _remove_all_real_registrations(self) -> None:
        if self.ocx is not None:
            for code in sorted(self.real_registered_codes):
                self.ocx.dynamicCall("SetRealRemove(QString, QString)", self.real_screen_no, code)
        self.real_registered_codes.clear()

    def _on_receive_real_data(self, code, real_type, real_data) -> None:
        code = self._normalize_code(code)
        real_type_text = str(real_type or "")
        fid_10 = abs(parse_int(self._real_data(code, 10)))
        fid_16 = abs(parse_int(self._real_data(code, 16)))
        fid_17 = abs(parse_int(self._real_data(code, 17)))
        fid_18 = abs(parse_int(self._real_data(code, 18)))
        fid_23 = abs(parse_int(self._real_data(code, 23)))
        is_expected_real = "예상" in real_type_text

        if is_expected_real:
            expected_price = fid_10 or fid_23
            if expected_price <= 0:
                return
            self.update_realtime_quote(
                code,
                open_price=fid_16,
                current_price=0,
                expected_close_price=expected_price,
                low_price=0,
                high_price=0,
                trading_date=date.today().isoformat(),
                update_current_price=False,
            )
            return

        current_price = fid_10
        if current_price <= 0:
            return
        self.update_realtime_quote(
            code,
            open_price=fid_16,
            current_price=current_price,
            expected_close_price=fid_23,
            low_price=fid_18,
            high_price=fid_17,
            trading_date=date.today().isoformat(),
        )

    def start_strategy(self) -> None:
        """시간 기반 전략 감시를 시작한다."""

        if self.strategy_running:
            self._append_trade_log("[전략 시작 무시] 이미 감시가 실행 중입니다.")
            return
        already_logged_in = self.logged_in
        self.account_recovery_ready = False
        self.refresh_previous_close_limits_before_login()
        login_requested = self.login_kiwoom()
        self.strategy_running = True
        self.market_clock_timer.start()
        self._update_real_registrations()
        self._append_trade_log(
            "[전략 시작] 실시간 시세·자동 매수/매도 감시를 시작했습니다."
        )
        if already_logged_in and login_requested:
            self._start_account_recovery()

    def stop_strategy(self) -> None:
        """신규 조건 판정과 대기 주문 전송을 중지한다."""

        self.strategy_running = False
        self.account_recovery_ready = False
        self.market_clock_timer.stop()
        self.daily_ma_request_timer.stop()
        self.kiwoom_order_timer.stop()
        self.realtime_ui_timer.stop()
        self._realtime_ui_codes.clear()
        self._daily_ma_request_queue.clear()
        self._daily_ma_pending_codes.clear()
        self._daily_ma_request_date = ""
        self._kiwoom_order_queue.clear()
        self.buy_order_queue.clear()
        self._remove_all_real_registrations()
        self._append_trade_log("[전략 중지]")

    def update_realtime_quote(
        self,
        code: str,
        *,
        open_price: int,
        current_price: int,
        expected_close_price: int,
        low_price: int = 0,
        high_price: int = 0,
        trading_date: Optional[str] = None,
        update_current_price: bool = True,
    ) -> bool:
        """키움 실시간 시세 이벤트를 종목 dict에 반영한다."""

        stock = self.stocks.get(code)
        if stock is None:
            return False

        normalized_open = abs(int(open_price))
        if normalized_open > 0:
            stock["시가"] = normalized_open

        normalized_current = abs(int(current_price))
        if update_current_price and normalized_current > 0:
            stock["현재가"] = normalized_current
            day_low = abs(int(low_price or normalized_current))
            day_high = abs(int(high_price or normalized_current))
            stock["일중저가"] = day_low
            stock["일중고가"] = max(int(stock.get("일중고가", 0)), day_high)
            if stock.get("매매상태") in TRADE_TABLE_STATES and day_low > 0:
                # 최초 매수일부터 현재까지의 최저가는 후보로 누적한다.
                # 실제 추가매수 기준에 쓰는 '저점'은 매도 체결일에만 확정한다.
                previous_candidate = int(stock.get("저점후보", 0))
                stock["저점후보"] = (
                    min(previous_candidate, day_low)
                    if previous_candidate > 0
                    else day_low
                )
                if stock.get("최초매수일"):
                    previous_reset_low = int(stock.get("리셋최저가", 0))
                    if previous_reset_low <= 0 or day_low < previous_reset_low:
                        stock["리셋최저가"] = day_low
                        stock["리셋최저가일"] = trading_date or date.today().isoformat()

        normalized_expected = abs(int(expected_close_price))
        if normalized_expected > 0:
            stock["종가예상체결가"] = normalized_expected
        stock["실시간기준일"] = trading_date or date.today().isoformat()
        stock["가격출처"] = "kiwoom"
        if self.logged_in and not self.account_recovery_ready:
            self._schedule_realtime_ui_refresh(code)
            return True
        if self._process_completed_watch_reset(stock):
            self.refresh_all_tables()
            return True
        self._process_upper_limit_failed_next_day_buy(stock)
        self._update_open_limit_wait_state(stock)
        self._process_sell_stop_watch(stock)
        self._schedule_realtime_ui_refresh(code)
        return True

    def _process_upper_limit_failed_next_day_buy(self, stock: dict) -> None:
        """상한가 매수 실패 다음 거래일의 시가 돌파 매수를 처리한다."""

        if not stock.get("상한가매수실패대기", False):
            return
        if stock.get("매매상태") in TRADE_TABLE_STATES:
            self._clear_upper_limit_buy_failure(stock)
            self._save_stocks_silently()
            return

        trading_date = str(stock.get("실시간기준일", ""))
        failed_date = str(stock.get("상한가매수실패일", ""))
        if not trading_date or not failed_date or trading_date <= failed_date:
            return
        if stock.get("상한가매수다음날요청일") == trading_date:
            return

        open_price = int(stock.get("시가", 0))
        failed_open = int(stock.get("상한가매수실패시가", 0))
        code = stock.get("종목코드", "")
        if open_price <= 0 or failed_open <= 0:
            return

        if open_price <= failed_open:
            self._append_trade_log(
                f"[상한가 미체결 다음날 매수 취소] {code} "
                f"시가 {open_price:,}원 <= 전일 시가 {failed_open:,}원"
            )
            self._clear_upper_limit_buy_failure(stock)
            self._save_stocks_silently()
            return

        quantity = calculate_buy_quantity(int(stock.get("매수금액", 0)), open_price)
        if quantity <= 0:
            self._append_trade_log(
                f"[상한가 미체결 다음날 매수 제외] {code} 계산 수량 0주"
            )
            self._clear_upper_limit_buy_failure(stock)
            self._save_stocks_silently()
            return

        stock["상한가매수다음날요청일"] = trading_date
        stock["주문요청수량"] = quantity
        stock["매매상태"] = BUY_QUEUED
        stock["주문오류"] = ""
        self.buy_order_queue.enqueue(
            BuyOrderRequest(
                code=code,
                quantity=quantity,
                decision_price=open_price,
                decision_date=trading_date,
            )
        )
        self._append_trade_log(
            f"[상한가 미체결 다음날 매수] {code} "
            f"시가 {open_price:,}원 > 전일 시가 {failed_open:,}원 / {quantity}주"
        )
        self._save_stocks_silently()

    @staticmethod
    def _clear_upper_limit_buy_failure(stock: dict) -> None:
        stock["상한가매수실패대기"] = False
        stock["상한가매수실패일"] = ""
        stock["상한가매수실패시가"] = 0
        stock["상한가매수실패가격"] = 0
        stock["상한가매수다음날요청일"] = ""

    def _update_open_limit_wait_state(self, stock: dict) -> None:
        open_price = int(stock.get("시가", 0))
        current_price = int(stock.get("현재가", 0))
        upper_limit = int(stock.get("상한가", 0))
        code = stock.get("종목코드", "")

        if (
            stock.get("매매상태") in TRADE_TABLE_STATES
            and upper_limit > 0
            and open_price == upper_limit
            and not stock.get("상한가시가매도해제", False)
        ):
            if current_price >= upper_limit:
                if not stock.get("상한가시가매도대기", False):
                    stock["상한가시가매도대기"] = True
                    self._append_trade_log(
                        f"[매도 대기] {code} 시가가 상한가라 매도 주문 보류"
                    )
            else:
                stock["상한가시가매도대기"] = False
                stock["상한가시가매도해제"] = True
                self._append_trade_log(
                    f"[매도 대기 해제] {code} 상한가 시가 후 1호가 이상 하락"
                )
                if stock.get("지정가매도후보"):
                    self._submit_next_limit_sell(stock)

    def update_historical_closes(
        self, code: str, previous_closes: Iterable[int]
    ) -> bool:
        """키움 일봉 TR에서 받은 과거 확정 종가를 최근 119개까지 저장한다."""

        stock = self.stocks.get(code)
        if stock is None:
            return False
        stock["과거종가"] = [
            abs(int(value))
            for value in previous_closes
            if abs(int(value)) > 0
        ][-119:]
        return True

    def _request_kiwoom_daily_closes(self, code: str, trading_date: str) -> bool:
        if self.ocx is None or not self.logged_in:
            return False
        rqname = f"DAILY_CLOSE_{code}"
        self._pending_daily_closes[rqname] = code
        self.ocx.dynamicCall("SetInputValue(QString, QString)", "종목코드", code)
        self.ocx.dynamicCall("SetInputValue(QString, QString)", "기준일자", trading_date.replace("-", ""))
        self.ocx.dynamicCall("SetInputValue(QString, QString)", "수정주가구분", "1")
        result = self.ocx.dynamicCall(
            "CommRqData(QString, QString, int, QString)",
            rqname,
            "opt10081",
            0,
            self._next_screen_no(),
        )
        if result != 0:
            self._pending_daily_closes.pop(rqname, None)
            return False
        return True

    def request_account_balance_sync(self, reason: str = "") -> bool:
        if self.ocx is None or not self.logged_in or not self.account_no:
            return False
        if self._pending_balance_sync:
            return False
        self._balance_sync_snapshot = {}
        self._pending_balance_sync = True
        requested = self._request_account_balance_page(0)
        if not requested:
            self._pending_balance_sync = False
            return False
        if reason:
            self._append_trade_log(f"[잔고 조회 요청] {reason}")
        return True

    def _request_account_balance_page(self, prev_next: int) -> bool:
        if self.ocx is None or not self.logged_in or not self.account_no:
            return False
        self.ocx.dynamicCall("SetInputValue(QString, QString)", "계좌번호", self.account_no)
        self.ocx.dynamicCall("SetInputValue(QString, QString)", "비밀번호", "")
        self.ocx.dynamicCall("SetInputValue(QString, QString)", "비밀번호입력매체구분", "00")
        self.ocx.dynamicCall("SetInputValue(QString, QString)", "조회구분", "2")
        result = self.ocx.dynamicCall(
            "CommRqData(QString, QString, int, QString)",
            "ACCOUNT_BALANCE_SYNC",
            "opw00018",
            int(prev_next),
            self._next_screen_no(),
        )
        return result == 0

    def _on_receive_tr_data(self, screen_no, rqname, trcode, record_name, prev_next, *_args) -> None:
        rqname = str(rqname)
        trcode = str(trcode)
        if rqname in self._pending_daily_closes:
            code = self._pending_daily_closes.pop(rqname)
            closes = self._parse_daily_closes(trcode, rqname)
            self.on_daily_closes_received(code, closes, self._daily_ma_request_date)
            return
        if rqname == "ACCOUNT_BALANCE_SYNC":
            self._apply_account_balance_sync(trcode, rqname)
            if str(prev_next).strip() == "2":
                if not self._request_account_balance_page(2):
                    self._pending_balance_sync = False
                    self._fail_account_recovery("잔고 연속조회 요청 실패")
                return
            self._pending_balance_sync = False
            self.refresh_all_tables()
            self._append_trade_log("[잔고 조회 반영] 완료")
            if self._account_recovery_in_progress and self._account_recovery_stage == "balance":
                self._request_recovery_unfilled_orders(0)
            return
        if rqname == "ACCOUNT_UNFILLED_SYNC":
            self._apply_unfilled_order_page(trcode, rqname)
            if str(prev_next).strip() == "2":
                if not self._request_recovery_unfilled_orders(2):
                    self._fail_account_recovery("미체결 연속조회 요청 실패")
                return
            self._finish_account_recovery()
            return

    def _comm_data(self, trcode, rqname, item_name: str, index: int = 0) -> str:
        if self.ocx is None:
            return ""
        return str(
            self.ocx.dynamicCall(
                "GetCommData(QString, QString, int, QString)",
                trcode,
                rqname,
                index,
                item_name,
            )
        ).strip()

    def _parse_daily_closes(self, trcode, rqname) -> List[int]:
        repeat_count = int(self.ocx.dynamicCall("GetRepeatCnt(QString, QString)", trcode, rqname) or 0)
        rows: List[Tuple[str, int]] = []
        for index in range(repeat_count):
            day = self._comm_data(trcode, rqname, "일자", index)
            close = abs(parse_int(self._comm_data(trcode, rqname, "현재가", index)))
            if close <= 0:
                close = abs(parse_int(self._comm_data(trcode, rqname, "종가", index)))
            if day and close > 0:
                rows.append((day, close))
        rows.sort(key=lambda item: item[0])
        return [close for _day, close in rows]

    def _apply_account_balance_sync(self, trcode, rqname) -> None:
        repeat_count = int(self.ocx.dynamicCall("GetRepeatCnt(QString, QString)", trcode, rqname) or 0)
        changed = False
        for index in range(repeat_count):
            code = self._normalize_code(self._comm_data(trcode, rqname, "종목번호", index))
            stock = self.stocks.get(code)
            if stock is None:
                continue
            holding = abs(parse_int(self._comm_data(trcode, rqname, "보유수량", index)))
            sellable = abs(parse_int(self._comm_data(trcode, rqname, "매매가능수량", index)))
            average = abs(parse_int(self._comm_data(trcode, rqname, "평균단가", index)))
            self._balance_sync_snapshot[code] = {
                "보유수량": holding,
                "주문가능수량": sellable,
                "평균매수가": average,
            }
            if holding > 0 and not self._account_recovery_in_progress:
                stock["보유수량"] = holding
                stock["주문가능수량"] = sellable
                changed = True
            if average > 0 and not self._account_recovery_in_progress:
                previous_average = int(stock.get("평균매수가", 0))
                stock["평균매수가"] = average
                if average != previous_average:
                    stock["매도가"] = build_sell_prices(
                        average,
                        str(stock.get("매매안") or stock.get("매도방법", "원안")),
                    )
                    self._append_trade_log(
                        f"[평균매수가 보정] {code} 프로그램 계산 {previous_average:,}원 / "
                        f"키움 평균단가 {average:,}원"
                    )
                changed = True
        if changed:
            self._save_stocks_silently()

    def _start_account_recovery(self) -> None:
        """로그인 직후 로컬 상태와 키움 잔고·미체결 주문을 대조한다."""

        self.account_recovery_ready = False
        self._account_recovery_in_progress = True
        self._account_recovery_stage = "balance"
        self._sell_plan_create_date = ""
        self._recovery_unfilled_orders = {}
        self._recovery_event_during_sync = False
        self._recovery_saved_snapshot = {
            code: {
                "매매상태": stock.get("매매상태", WAITING),
                "보유수량": int(stock.get("보유수량", 0)),
                "매수주문번호": str(stock.get("매수주문번호", "")),
                "활성매도주문번호": str(stock.get("활성매도주문번호", "")),
                "활성매도주문항목": str(stock.get("활성매도주문항목", "")),
            }
            for code, stock in self.stocks.items()
        }
        self._kiwoom_order_queue.clear()
        self.buy_order_queue.clear()
        self._append_trade_log("[복구 시작] 신규 주문 잠금 / 잔고·미체결 주문 동기화")
        if not self.request_account_balance_sync("프로그램 시작 복구"):
            self._fail_account_recovery("잔고 조회 요청 실패")

    def _fail_account_recovery(self, reason: str) -> None:
        self.account_recovery_ready = False
        self._account_recovery_in_progress = False
        self._account_recovery_stage = "failed"
        self._append_trade_log(f"[복구 실패] {reason} / 신규 주문 잠금 유지")

    def _request_recovery_unfilled_orders(self, prev_next: int) -> bool:
        if self.ocx is None or not self.logged_in or not self.account_no:
            self._fail_account_recovery("미체결 조회 전 로그인 또는 계좌 정보 없음")
            return False
        if int(prev_next) == 0:
            self._account_recovery_stage = "unfilled"
            self._recovery_unfilled_orders = {}
            self._append_trade_log("[복구 진행] 미체결 주문 조회")
        self.ocx.dynamicCall("SetInputValue(QString, QString)", "계좌번호", self.account_no)
        self.ocx.dynamicCall("SetInputValue(QString, QString)", "전체종목구분", "0")
        self.ocx.dynamicCall("SetInputValue(QString, QString)", "매매구분", "0")
        self.ocx.dynamicCall("SetInputValue(QString, QString)", "체결구분", "1")
        result = self.ocx.dynamicCall(
            "CommRqData(QString, QString, int, QString)",
            "ACCOUNT_UNFILLED_SYNC",
            "opt10075",
            int(prev_next),
            self._next_screen_no(),
        )
        if result != 0:
            if int(prev_next) == 0:
                self._fail_account_recovery(f"미체결 조회 요청 실패: {result}")
            return False
        return True

    def _apply_unfilled_order_page(self, trcode: str, rqname: str) -> None:
        repeat_count = int(
            self.ocx.dynamicCall("GetRepeatCnt(QString, QString)", trcode, rqname) or 0
        )
        for index in range(repeat_count):
            order_no = str(self._comm_data(trcode, rqname, "주문번호", index)).strip()
            raw_code = (
                self._comm_data(trcode, rqname, "종목코드", index)
                or self._comm_data(trcode, rqname, "종목번호", index)
            )
            code = self._normalize_code(raw_code) if str(raw_code).strip() else ""
            order_type = str(self._comm_data(trcode, rqname, "주문구분", index)).strip()
            unfilled = abs(parse_int(self._comm_data(trcode, rqname, "미체결수량", index)))
            if not order_no or not code or unfilled <= 0:
                continue
            side = "buy" if "매수" in order_type else "sell" if "매도" in order_type else ""
            self._recovery_unfilled_orders[order_no] = {
                "주문번호": order_no,
                "원주문번호": str(self._comm_data(trcode, rqname, "원주문번호", index)).strip(),
                "종목코드": code,
                "종목명": str(self._comm_data(trcode, rqname, "종목명", index)).strip(),
                "구분": side,
                "주문구분": order_type,
                "주문상태": str(self._comm_data(trcode, rqname, "주문상태", index)).strip(),
                "주문수량": abs(parse_int(self._comm_data(trcode, rqname, "주문수량", index))),
                "미체결수량": unfilled,
                "주문가격": abs(parse_int(self._comm_data(trcode, rqname, "주문가격", index))),
            }

    @staticmethod
    def _infer_recovered_sell_item(stock: dict, order_price: int) -> str:
        saved_item = str(stock.get("활성매도주문항목", ""))
        if saved_item:
            return saved_item
        for index, price in enumerate(stock.get("매도가", [0] * 5), start=1):
            if order_price > 0 and int(price) == order_price:
                return f"매도가{index}"
        for item in ("20일", "60일", "120일"):
            if order_price > 0 and int(stock.get(item, 0)) == order_price:
                return item
        return "복구매도"

    def _mark_recovery_issue(self, stock: dict, reason: str) -> None:
        stock["복구확인필요"] = True
        stock["복구오류"] = reason
        stock["감시중지"] = True
        self._append_trade_log(
            f"[복구 확인 필요] {stock.get('종목코드', '')} {reason} / 해당 종목 감시 중지"
        )

    def _finish_account_recovery(self) -> None:
        """조회된 계좌 상태를 반영하고 안전한 종목만 주문 잠금을 해제한다."""

        if self._recovery_event_during_sync:
            self._append_trade_log("[복구 재조회] 동기화 중 주문 이벤트 수신")
            self._start_account_recovery()
            return

        orders_by_code: Dict[str, List[Dict[str, Any]]] = {}
        for order in self._recovery_unfilled_orders.values():
            orders_by_code.setdefault(str(order.get("종목코드", "")), []).append(order)

        issue_count = 0
        for code, stock in self.stocks.items():
            saved = self._recovery_saved_snapshot.get(code, {})
            saved_holding = int(saved.get("보유수량", stock.get("보유수량", 0)))
            balance = self._balance_sync_snapshot.get(
                code, {"보유수량": 0, "주문가능수량": 0, "평균매수가": 0}
            )
            actual_holding = int(balance.get("보유수량", 0))
            stock["보유수량"] = actual_holding
            stock["주문가능수량"] = int(balance.get("주문가능수량", 0))
            if int(balance.get("평균매수가", 0)) > 0:
                balance_average = int(balance["평균매수가"])
                previous_average = int(stock.get("평균매수가", 0))
                stock["평균매수가"] = balance_average
                if balance_average != previous_average:
                    stock["매도가"] = build_sell_prices(
                        balance_average,
                        str(stock.get("매매안") or stock.get("매도방법", "원안")),
                    )
                    self._append_trade_log(
                        f"[평균매수가 복구] {code} 저장값 {previous_average:,}원 / "
                        f"키움 평균단가 {balance_average:,}원"
                    )
            existing_recovery_issue = bool(stock.get("복구확인필요", False))
            if not existing_recovery_issue:
                stock["복구확인필요"] = False
                stock["복구오류"] = ""

            code_orders = orders_by_code.get(code, [])
            buy_orders = [order for order in code_orders if order.get("구분") == "buy"]
            sell_orders = [order for order in code_orders if order.get("구분") == "sell"]

            if buy_orders:
                order = buy_orders[0]
                stock["매수주문번호"] = str(order["주문번호"])
                stock["주문요청수량"] = int(order.get("주문수량", 0))
                stock["매매상태"] = PARTIALLY_FILLED if actual_holding > saved_holding else BUY_ACCEPTED
                self._order_meta_by_no[str(order["주문번호"])] = {
                    "side": "buy",
                    "code": code,
                    "quantity": int(order.get("주문수량", 0)),
                    "decision_price": int(stock.get("매수판정가격", 0)),
                }
                if len(buy_orders) > 1:
                    self._mark_recovery_issue(stock, f"미체결 매수 주문 {len(buy_orders)}건 발견")
            elif saved.get("매매상태") in {BUY_QUEUED, BUY_SENT, BUY_ACCEPTED}:
                stock["매수주문번호"] = ""
                if actual_holding == saved_holding:
                    stock["매매상태"] = HOLDING if actual_holding > 0 else BUY_FAILED
                    stock["주문오류"] = "복구 시 미체결 주문 없음"
                else:
                    stock["매매상태"] = HOLDING if actual_holding > 0 else BUY_FAILED
                    self._mark_recovery_issue(
                        stock,
                        f"종료 중 매수 체결 가능성: 저장 {saved_holding}주 / 계좌 {actual_holding}주",
                    )

            if sell_orders:
                saved_order_no = str(saved.get("활성매도주문번호", ""))
                order = next(
                    (item for item in sell_orders if str(item["주문번호"]) == saved_order_no),
                    sell_orders[0],
                )
                item = self._infer_recovered_sell_item(stock, int(order.get("주문가격", 0)))
                stock["활성매도주문번호"] = str(order["주문번호"])
                stock["활성매도주문항목"] = item
                stock["활성매도주문수량"] = int(order.get("미체결수량", 0))
                stock["활성매도주문가격"] = int(order.get("주문가격", 0))
                stock["활성매도주문종류"] = "지정가"
                self._order_meta_by_no[str(order["주문번호"])] = {
                    "side": "sell",
                    "code": code,
                    "item": item,
                    "quantity": int(order.get("주문수량", 0)),
                    "price": int(order.get("주문가격", 0)),
                    "market": False,
                }
                if len(sell_orders) > 1:
                    self._mark_recovery_issue(stock, f"미체결 매도 주문 {len(sell_orders)}건 발견")
            elif str(saved.get("활성매도주문번호", "")):
                stock["활성매도주문번호"] = ""
                stock["활성매도주문수량"] = 0
                stock["활성매도주문가격"] = 0
                if actual_holding != saved_holding:
                    self._mark_recovery_issue(
                        stock,
                        f"종료 중 매도 체결 가능성: 저장 {saved_holding}주 / 계좌 {actual_holding}주",
                    )

            if actual_holding != saved_holding and not stock.get("복구확인필요", False):
                self._mark_recovery_issue(
                    stock,
                    f"보유수량 불일치: 저장 {saved_holding}주 / 계좌 {actual_holding}주",
                )
            if stock.get("복구확인필요", False):
                issue_count += 1

        unknown_orders = [
            order for order in self._recovery_unfilled_orders.values()
            if order.get("종목코드") not in self.stocks
        ]
        if unknown_orders:
            self._append_trade_log(
                f"[복구 주의] dict에 없는 종목의 미체결 주문 {len(unknown_orders)}건"
            )

        self._account_recovery_in_progress = False
        self._account_recovery_stage = "complete"
        self.account_recovery_ready = True
        self._save_stocks_silently()
        self.refresh_all_tables()
        self._append_trade_log(
            f"[복구 완료] 잔고 {len(self._balance_sync_snapshot)}종목 / "
            f"미체결 {len(self._recovery_unfilled_orders)}건 / 확인 필요 {issue_count}종목 / 신규 주문 잠금 해제"
        )

        now_time = datetime.now().time().replace(microsecond=0)
        if time(8, 57) <= now_time < time(15, 30):
            self.prepare_daily_sell_plans(date.today().isoformat())

    @staticmethod
    def _is_sell_quantity_calculation_time(current_time: time) -> bool:
        """매도수량 자동 계산은 08:57:00~08:59:59 사이에만 실행한다."""

        normalized_time = current_time.replace(microsecond=0)
        return time(8, 57) <= normalized_time < time(9, 0)

    def process_market_clock(
        self,
        now: Optional[datetime] = None,
        is_trading_day: Optional[bool] = None,
    ) -> None:
        """일일 이동평균 갱신과 최초 매수 판정을 거래일에 실행한다."""

        if not self.strategy_running:
            return
        if not self.logged_in or not self.account_recovery_ready:
            return

        now = now or datetime.now()
        trading_day = (
            self.exchange_trading_day
            if is_trading_day is None
            else bool(is_trading_day)
        )
        if not trading_day:
            return

        today = now.date().isoformat()
        current_time = now.time().replace(microsecond=0)
        self.cleanup_display_retention_for_trading_day(today)
        if self._is_sell_quantity_calculation_time(current_time):
            self.prepare_daily_sell_plans(today)

        if self._buy_decision_time <= current_time < time(15, 30):
            self.run_buy_decision(today, now.strftime("%H:%M:%S"))

        if current_time >= time.fromisoformat(SUMMARY_EXPORT_TIME):
            self.update_watch_after_close(today)
            self.export_summary_csvs(today)

        overdue_completion = any(
            bool(stock.get("완료이관대기", False))
            and bool(completion_date := normalize_date_text(stock.get("매매완료일", "")))
            and completion_date < today
            for stock in self.stocks.values()
        )
        if current_time >= time(15, 31) or overdue_completion:
            self.process_completed_trades_after_close(today)

    def request_daily_moving_average_update(self, trading_date: str) -> None:
        """해당 거래일에 한 번 모든 dict 종목의 키움 일봉 조회를 요청한다."""

        if self._daily_ma_request_date == trading_date:
            return
        if not self.stocks:
            self._daily_ma_request_date = trading_date
            self._append_trade_log(
                f"[이동평균 갱신 완료] {trading_date} 등록 종목 0개"
            )
            return
        if self._daily_close_requester is None:
            if self._daily_ma_missing_requester_log_date != trading_date:
                self._daily_ma_missing_requester_log_date = trading_date
                self._append_trade_log(
                    "[이동평균 갱신 대기] 키움 일봉 조회 함수가 연결되지 않았습니다."
                )
            return

        self._daily_ma_request_date = trading_date
        self._daily_ma_pending_codes = set(self.stocks)
        self._daily_ma_request_queue = list(self.stocks)
        self._daily_ma_success_count = 0
        self._daily_ma_failure_count = 0
        self._send_next_daily_ma_request()

    def _send_next_daily_ma_request(self) -> None:
        if not self._daily_ma_request_queue:
            self._finish_daily_ma_update_if_done(
                self._daily_ma_request_date
            )
            return

        code = self._daily_ma_request_queue.pop(0)
        try:
            accepted = bool(
                self._daily_close_requester(
                    code,
                    self._daily_ma_request_date,
                )
            )
        except Exception as error:
            accepted = False
            self._append_trade_log(
                f"[이동평균 요청 실패] {code}: {error}"
            )
        if not accepted:
            self._daily_ma_pending_codes.discard(code)
            self._daily_ma_failure_count += 1
            self._append_trade_log(
                f"[이동평균 요청 실패] {code}: 키움 요청 거부"
            )

        if self._daily_ma_request_queue:
            self.daily_ma_request_timer.start(
                DAILY_MA_REQUEST_INTERVAL_MS
            )
        else:
            self._finish_daily_ma_update_if_done(
                self._daily_ma_request_date
            )

    def on_daily_closes_received(
        self,
        code: str,
        closes: Iterable[int],
        trading_date: str,
    ) -> bool:
        """키움 일봉 TR 응답으로 20일·60일·120일 이동평균을 계산한다."""

        if trading_date != self._daily_ma_request_date:
            return False
        if code not in self._daily_ma_pending_codes:
            return False

        values = [
            abs(int(value))
            for value in closes
            if abs(int(value)) > 0
        ]
        stock = self.stocks.get(code)
        if stock is None or len(values) < 120:
            self._daily_ma_failure_count += 1
            self._append_trade_log(
                f"[이동평균 갱신 실패] {code}: "
                f"120거래일 종가 부족 ({len(values)}일)"
            )
        else:
            stock["20일"] = round_half_up(sum(values[-20:]) / 20)
            stock["60일"] = round_half_up(sum(values[-60:]) / 60)
            stock["120일"] = round_half_up(sum(values[-120:]) / 120)
            if datetime.now().time() >= time(15, 31):
                stock["전일종가"] = int(values[-1])
                stock["상한가"] = calculate_upper_limit_price(stock["전일종가"])
                stock["하한가"] = calculate_lower_limit_price(stock["전일종가"])
                stock["가격제한기준일"] = trading_date
            stock["이평계산일"] = trading_date
            stock["과거종가"] = values[-119:]
            self._daily_ma_success_count += 1
            self._append_trade_log(
                f"[이동평균 갱신] {code} "
                f"20일 {stock['20일']:,}원 / "
                f"60일 {stock['60일']:,}원 / 120일 {stock['120일']:,}원 / "
                f"전일종가 {stock['전일종가']:,}원 / "
                f"상한가 {stock['상한가']:,}원 / 하한가 {stock['하한가']:,}원"
            )
            if stock.get("매매상태") in TRADE_TABLE_STATES:
                self.create_active_sell_plan(code, trading_date)

        self._daily_ma_pending_codes.discard(code)
        self.refresh_all_tables()
        self._finish_daily_ma_update_if_done(trading_date)
        return True

    def _finish_daily_ma_update_if_done(self, trading_date: str) -> None:
        if self._daily_ma_pending_codes:
            return
        self._append_trade_log(
            f"[이동평균 갱신 완료] {trading_date} "
            f"성공 {self._daily_ma_success_count}개 / "
            f"실패 {self._daily_ma_failure_count}개"
        )

    def run_first_buy_decision(
        self,
        trading_date: str,
        decision_time: str = BUY_DECISION_TIME,
        codes: Optional[Iterable[str]] = None,
    ) -> None:
        """하위 호환용: 최초/추가 매수 공통 판정을 실행한다."""

        self.run_buy_decision(trading_date, decision_time, codes)

    def run_buy_decision(
        self,
        trading_date: str,
        decision_time: str = BUY_DECISION_TIME,
        codes: Optional[Iterable[str]] = None,
    ) -> None:
        """종가 예상 체결가로 최초 매수와 추가매수를 공통 판정한다."""

        target_codes = set(codes) if codes is not None else None
        for stock in self.stocks.values():
            if (
                target_codes is not None
                and stock.get("종목코드") not in target_codes
            ):
                continue
            if stock.get("매매상태") not in {WAITING, BUY_FAILED, *TRADE_TABLE_STATES}:
                continue
            if stock.get("매매상태") in TRADE_TABLE_STATES and int(stock.get("매수차수", 1)) > MAX_ROUND:
                continue
            if stock.get("감시중지", False):
                continue
            if stock.get("매수판정일") == trading_date:
                continue
            if stock.get("실시간기준일") != trading_date:
                self._append_buy_decision_skip_log(
                    stock,
                    trading_date,
                    "당일 실시간 시세 없음",
                )
                continue

            open_price = int(stock.get("시가", 0))
            expected_close = int(stock.get("종가예상체결가", 0))
            stock["매수판정시간"] = decision_time
            stock["매수판정시가"] = open_price
            stock["매수판정가격"] = expected_close

            decision = evaluate_first_buy(
                open_price=open_price,
                expected_close_price=expected_close,
                reference_price=int(stock.get("기준가", 0)),
                buy_amount=int(stock.get("매수금액", 0)),
            )
            if not decision.eligible:
                self._append_buy_decision_skip_log(
                    stock,
                    trading_date,
                    decision.reason,
                )
                continue

            self._mark_upper_limit_buy_failure_candidate(
                stock,
                trading_date,
                open_price=open_price,
                expected_close=expected_close,
            )
            stock["주문요청수량"] = decision.quantity
            stock["매매상태"] = BUY_QUEUED
            stock["매수판정일"] = trading_date
            stock["주문오류"] = ""
            self.buy_order_queue.enqueue(
                BuyOrderRequest(
                    code=stock["종목코드"],
                    quantity=decision.quantity,
                    decision_price=expected_close,
                    decision_date=trading_date,
                )
            )
            self._append_trade_log(
                f"[매수 대기] {stock['종목코드']} 종가 예상 체결가 "
                f"{expected_close:,}원 / {decision.quantity}주"
            )

        self.refresh_all_tables()

    def _mark_upper_limit_buy_failure_candidate(
        self,
        stock: dict,
        trading_date: str,
        *,
        open_price: int,
        expected_close: int,
    ) -> None:
        """상한가 종가예상체결가 매수는 미체결 가능성이 있어 다음날 조건을 준비한다."""

        upper_limit = int(stock.get("상한가", 0))
        if upper_limit <= 0 or expected_close < upper_limit:
            return
        stock["상한가매수실패대기"] = True
        stock["상한가매수실패일"] = trading_date
        stock["상한가매수실패시가"] = int(open_price)
        stock["상한가매수실패가격"] = int(expected_close)
        stock["상한가매수다음날요청일"] = ""
        self._append_trade_log(
            f"[상한가 매수 미체결 대비] {stock['종목코드']} "
            f"당일 시가 {open_price:,}원 / 예상체결가 {expected_close:,}원"
        )
        self._save_stocks_silently()

    def _save_stocks_silently(self) -> None:
        try:
            save_stocks(STATE_PATH, self.stocks)
        except Exception as error:
            self._append_trade_log(f"[상태 자동저장 실패] {error}")

    def _append_buy_decision_skip_log(
        self,
        stock: dict,
        trading_date: str,
        reason: str,
    ) -> None:
        """매수 제외 로그를 가격값과 함께 남기되 같은 사유 반복 로그는 줄인다."""

        code = stock.get("종목코드", "")
        open_price = int(stock.get("시가", 0))
        expected_close = int(stock.get("종가예상체결가", 0))
        current_price = int(stock.get("현재가", 0))
        reference_price = int(stock.get("기준가", 0))
        log_key = f"{trading_date}|{reason}"
        if stock.get("매수제외로그키") == log_key:
            return
        stock["매수제외로그키"] = log_key
        self._append_trade_log(
            f"[매수 제외] {code} {reason} / "
            f"시가 {open_price:,}원 / "
            f"예상체결가 {expected_close:,}원 / "
            f"현재가 {current_price:,}원 / "
            f"기준가 {reference_price:,}원"
        )

    def _send_kiwoom_market_buy(self, request: BuyOrderRequest) -> bool:
        stock = self.stocks.get(request.code)
        if stock is None:
            return False
        meta = {
            "side": "buy",
            "code": request.code,
            "quantity": request.quantity,
            "decision_price": request.decision_price,
        }
        self._pending_buy_by_code[request.code] = meta
        return self._queue_kiwoom_order(
            KiwoomOrder(
                rqname="BUY",
                order_type=1,
                code=request.code,
                quantity=request.quantity,
                price=0,
                hoga="03",
                meta=meta,
            )
        )

    def send_limit_sell_order(self, stock: dict, target: dict, quantity: int) -> str:
        if quantity <= 0:
            return ""
        code = stock["종목코드"]
        price = int(target.get("가격", 0))
        if price <= 0:
            return ""
        pending_order_no = f"PENDING-{code}-{datetime.now().strftime('%H%M%S%f')}"
        meta = {
            "side": "sell",
            "code": code,
            "item": target.get("항목", ""),
            "quantity": int(quantity),
            "price": price,
            "market": False,
        }
        self._pending_order_meta_by_code.setdefault(code, []).append(meta)
        queued = self._queue_kiwoom_order(
            KiwoomOrder(
                rqname=f"SELL-{meta['item']}",
                order_type=2,
                code=code,
                quantity=int(quantity),
                price=price,
                hoga="00",
                meta=meta,
            )
        )
        if queued:
            self._append_trade_log(
                f"[지정가 매도 전송대기] {code} {meta['item']} "
                f"{price:,}원 / {quantity}주"
            )
            return pending_order_no
        return ""

    def send_market_sell_order(self, stock: dict, quantity: int, item: str) -> str:
        if quantity <= 0:
            return ""
        code = stock["종목코드"]
        pending_order_no = f"PENDING-MARKET-{code}-{datetime.now().strftime('%H%M%S%f')}"
        meta = {
            "side": "sell",
            "code": code,
            "item": item or "시장가",
            "quantity": int(quantity),
            "price": 0,
            "market": True,
        }
        self._pending_order_meta_by_code.setdefault(code, []).append(meta)
        queued = self._queue_kiwoom_order(
            KiwoomOrder(
                rqname=f"MARKET-SELL-{meta['item']}",
                order_type=2,
                code=code,
                quantity=int(quantity),
                price=0,
                hoga="03",
                meta=meta,
            )
        )
        if queued:
            stock["활성매도주문번호"] = pending_order_no
            stock["활성매도주문항목"] = meta["item"]
            stock["활성매도주문수량"] = int(quantity)
            stock["활성매도주문가격"] = 0
            stock["활성매도주문종류"] = "시장가"
            self._append_trade_log(f"[시장가 매도 전송대기] {code} {meta['item']} {quantity}주")
            self._save_stocks_silently()
            return pending_order_no
        return ""

    def _queue_kiwoom_order(self, order: KiwoomOrder) -> bool:
        if not self.logged_in or self.ocx is None or not self.account_no:
            self._append_trade_log("[키움] 로그인/계좌 확인 전이라 주문을 보낼 수 없습니다.")
            return False
        if not self.account_recovery_ready:
            self._append_trade_log(
                f"[복구 잠금] 계좌·미체결 동기화 전 주문 차단: {order.rqname}/{order.code}"
            )
            return False
        if order.quantity <= 0:
            self._append_trade_log(f"[키움] 주문 수량 오류 {order.rqname}/{order.code}")
            return False
        self._kiwoom_order_queue.append(order)
        self._schedule_kiwoom_order_queue()
        return True

    def _schedule_kiwoom_order_queue(self) -> None:
        if self.kiwoom_order_timer.isActive() or not self._kiwoom_order_queue:
            return
        elapsed_ms = int((time_module.monotonic() - self._last_order_sent_at) * 1000)
        wait_ms = max(0, ORDER_INTERVAL_MS - elapsed_ms)
        self.kiwoom_order_timer.start(wait_ms)

    def _drain_kiwoom_order_queue(self) -> None:
        if not self._kiwoom_order_queue:
            return
        order = self._kiwoom_order_queue.pop(0)
        self._send_order_now(order)
        if self._kiwoom_order_queue:
            self._schedule_kiwoom_order_queue()

    def _send_order_now(self, order: KiwoomOrder) -> bool:
        if not self.logged_in or self.ocx is None or not self.account_no:
            return False
        screen_no = self._next_screen_no()
        args = [
            order.rqname,
            screen_no,
            self.account_no,
            order.order_type,
            order.code,
            order.quantity,
            order.price,
            order.hoga,
            order.original_order_no,
        ]
        try:
            result = self.ocx.dynamicCall(
                "SendOrder(QString, QString, QString, int, QString, int, int, QString, QString)",
                args,
            )
        except Exception as error:
            self._append_trade_log(f"[키움] 주문 요청 예외 {order.rqname}/{order.code}: {error}")
            return False
        self._last_order_sent_at = time_module.monotonic()
        if result != 0:
            self._append_trade_log(f"[키움] 주문 요청 실패 {order.rqname}/{order.code}: {result}")
            return False
        if order.meta:
            order.meta["screen_no"] = screen_no
        self._append_trade_log(f"[키움] 주문 요청] {order.rqname} {order.code} {order.quantity}주")
        return True

    def _on_buy_order_send_result(
        self, request: BuyOrderRequest, sent: bool
    ) -> None:
        stock = self.stocks.get(request.code)
        if stock is None:
            return

        if sent:
            stock["매매상태"] = BUY_SENT
            self._append_trade_log(
                f"[시장가 매수 전송] {request.code} {request.quantity}주"
            )
        else:
            stock["매매상태"] = BUY_FAILED
            stock["주문오류"] = "키움 시장가 주문 전송 실패"
            self._append_trade_log(
                f"[매수 전송 실패] {request.code} {request.quantity}주"
            )
        self._save_stocks_silently()
        self.refresh_all_tables()

    def on_buy_order_accepted(self, code: str, order_no: str) -> None:
        """키움 주문 접수 이벤트를 반영한다."""

        stock = self.stocks.get(code)
        if stock is None:
            return
        stock["매수주문번호"] = str(order_no)
        stock["매매상태"] = BUY_ACCEPTED
        self._append_trade_log(f"[매수 접수] {code} 주문번호 {order_no}")
        self._save_stocks_silently()
        self.refresh_all_tables()

    def _on_receive_chejan_data(self, gubun, item_cnt, fid_list) -> None:
        order_no = self._chejan(9203)
        code = self._normalize_code(self._chejan(9001))
        order_status = self._chejan(913)
        order_type_text = self._chejan(905)
        buy_sell = self._chejan(907)
        unfilled_qty = abs(parse_int(self._chejan(902)))
        fill_qty = abs(parse_int(self._chejan(911)))
        fill_price = abs(parse_int(self._chejan(910)))
        order_price = abs(parse_int(self._chejan(901)))
        if not code or not order_no:
            return
        if self._account_recovery_in_progress:
            self._recovery_event_during_sync = True

        is_buy = buy_sell == "2" or "매수" in order_type_text
        is_sell = buy_sell == "1" or "매도" in order_type_text
        is_cancel = "취소" in order_type_text
        meta = self._order_meta_by_no.get(order_no)
        if meta is None:
            meta = self._resolve_order_meta(code, is_buy, is_sell, order_price, is_cancel)
            self._order_meta_by_no[order_no] = meta

        if is_buy:
            if "접수" in order_status or "확인" in order_status:
                self.on_buy_order_accepted(code, order_no)
            if fill_qty > 0 or "체결" in order_status:
                self._apply_buy_chejan(code, order_no, meta, unfilled_qty, fill_qty, fill_price)
            return

        if is_sell:
            if is_cancel:
                if "확인" in order_status or unfilled_qty == 0:
                    self.confirm_sell_order_canceled(code)
                    self.request_account_balance_sync("매도 취소 확인")
                return
            if "접수" in order_status or "확인" in order_status:
                self._on_sell_order_accepted(code, order_no, meta)
            if fill_qty > 0 or "체결" in order_status:
                self._apply_sell_chejan(code, order_no, meta, unfilled_qty, fill_qty, fill_price)

    def _resolve_order_meta(
        self,
        code: str,
        is_buy: bool,
        is_sell: bool,
        order_price: int,
        is_cancel: bool,
    ) -> Dict[str, Any]:
        if is_buy:
            return self._pending_buy_by_code.pop(code, {"side": "buy", "code": code})
        if is_cancel:
            return {"side": "sell_cancel", "code": code}
        pending = self._pending_order_meta_by_code.setdefault(code, [])
        if pending:
            for index, item in enumerate(pending):
                if int(item.get("price", 0)) in {0, order_price}:
                    return pending.pop(index)
            return pending.pop(0)
        return {"side": "sell", "code": code, "item": "", "quantity": 0, "price": order_price}

    def _reported_cumulative_fill_qty(
        self,
        order_no: str,
        order_quantity: int,
        unfilled_quantity: int,
        event_fill_quantity: int,
    ) -> int:
        if order_quantity > 0:
            return max(0, order_quantity - unfilled_quantity)
        previous = self._order_meta_by_no.get(order_no, {}).get("_cum", 0)
        return int(previous) + int(event_fill_quantity)

    def _apply_buy_chejan(
        self,
        code: str,
        order_no: str,
        meta: Dict[str, Any],
        unfilled_qty: int,
        fill_qty: int,
        fill_price: int,
    ) -> None:
        stock = self.stocks.get(code)
        if stock is None:
            return
        order_qty = int(meta.get("quantity", stock.get("주문요청수량", 0)))
        cumulative = self._reported_cumulative_fill_qty(order_no, order_qty, unfilled_qty, fill_qty)
        previous = int(stock.get("체결누적수량", {}).get(order_no, 0))
        if cumulative <= previous:
            return
        stock.setdefault("체결누적수량", {})[order_no] = cumulative
        previous_holding = int(stock.get("보유수량", 0))
        newly_filled_quantity = cumulative - previous
        new_holding = previous_holding + newly_filled_quantity
        actual_fill_price = (
            fill_price
            or int(meta.get("decision_price", 0))
            or int(stock.get("평균매수가", 0))
        )
        previous_average = int(stock.get("평균매수가", 0))
        if previous_holding > 0 and previous_average > 0:
            total_cost = (
                previous_average * previous_holding
                + actual_fill_price * newly_filled_quantity
            )
            average_price = (total_cost + new_holding // 2) // new_holding
        else:
            average_price = actual_fill_price
        self.on_buy_fill(
            code,
            cumulative_quantity=new_holding,
            average_buy_price=average_price,
            buy_price=actual_fill_price,
            newly_filled_quantity=newly_filled_quantity,
            fully_filled=unfilled_qty == 0,
        )
        self.request_account_balance_sync("매수 체결")

    def _on_sell_order_accepted(self, code: str, order_no: str, meta: Dict[str, Any]) -> None:
        stock = self.stocks.get(code)
        if stock is None:
            return
        stock["활성매도주문번호"] = order_no
        stock["활성매도주문항목"] = str(meta.get("item", stock.get("활성매도주문항목", "")))
        stock["활성매도주문수량"] = int(meta.get("quantity", stock.get("활성매도주문수량", 0)))
        stock["활성매도주문가격"] = int(meta.get("price", stock.get("활성매도주문가격", 0)))
        stock["활성매도주문종류"] = "시장가" if meta.get("market") else "지정가"
        self._append_trade_log(
            f"[매도 접수] {code} {stock['활성매도주문항목']} 주문번호 {order_no}"
        )
        self._save_stocks_silently()

    def _apply_sell_chejan(
        self,
        code: str,
        order_no: str,
        meta: Dict[str, Any],
        unfilled_qty: int,
        fill_qty: int,
        fill_price: int,
    ) -> None:
        stock = self.stocks.get(code)
        if stock is None:
            return
        order_qty = int(meta.get("quantity", stock.get("활성매도주문수량", 0)))
        cumulative = self._reported_cumulative_fill_qty(order_no, order_qty, unfilled_qty, fill_qty)
        previous = int(stock.get("체결누적수량", {}).get(order_no, 0))
        new_fill = max(0, cumulative - previous)
        if new_fill <= 0:
            return
        stock.setdefault("체결누적수량", {})[order_no] = cumulative
        self.on_sell_fill(
            code,
            sell_item=str(meta.get("item", stock.get("활성매도주문항목", ""))),
            average_sell_price=fill_price or int(meta.get("price", 0)),
            sell_quantity=new_fill,
            trade_date=date.today().isoformat(),
            fully_filled=unfilled_qty == 0,
        )
        self.request_account_balance_sync("매도 체결")

    def _on_receive_msg(self, screen_no, rqname, trcode, message) -> None:
        if str(message).strip():
            self._append_trade_log(f"[키움] 서버 메시지 {rqname}: {message}")

    def _notify_trade_to_slack(
        self,
        *,
        code: str,
        stock: dict,
        side: str,
        price: int,
        quantity: int,
        fully_filled: bool,
    ) -> None:
        if price <= 0 or quantity <= 0:
            return
        name = str(stock.get("종목명") or stock.get("종목이름") or "").strip() or code
        fill_text = "전량체결" if fully_filled else "부분체결"
        message = f"[{side} {fill_text}] {code} {name} / {quantity}주 / {price:,}원"
        _send_slack_message(message)

    def on_sell_fill(
        self,
        code: str,
        *,
        sell_round: Optional[int] = None,
        sell_item: Optional[str] = None,
        average_sell_price: Optional[int] = None,
        sell_quantity: Optional[int] = None,
        trade_date: Optional[str] = None,
        fully_filled: bool = True,
    ) -> None:
        stock = self.stocks.get(code)
        if stock is None:
            return
        item = sell_item or (f"매도가{sell_round}" if sell_round else stock.get("활성매도주문항목", ""))
        quantity = abs(int(sell_quantity or 0))
        price = abs(int(average_sell_price or 0))
        if quantity <= 0:
            return
        stock["보유수량"] = max(0, int(stock.get("보유수량", 0)) - quantity)
        stock["주문가능수량"] = stock["보유수량"]
        current_round = int(sell_round or stock.get("매도차수", 1))
        fill_trade_date = trade_date or date.today().isoformat()
        if fully_filled:
            low_candidates = [
                int(stock.get("저점", 0)),
                int(stock.get("저점후보", 0)),
                int(stock.get("일중저가", 0)),
            ]
            valid_lows = [value for value in low_candidates if value > 0]
            if valid_lows:
                stock["저점"] = min(valid_lows)
                stock["저점후보"] = stock["저점"]
            stock["마지막매도일"] = fill_trade_date
            stock["저점갱신종료일"] = fill_trade_date
            if item.startswith("매도가"):
                index = parse_int(item) - 1
                if 0 <= index < 5:
                    stock["매도체결표시"][index] = True
            elif item in {"20일", "60일", "120일"}:
                stock["이평매도체결표시"][item] = True
            # 시뮬레이션과 동일하게 체결 항목의 종류와 관계없이
            # 완전 체결된 매도 주문 1건을 매도차수 1회로 소비한다.
            stock["매도차수"] = min(MAX_ROUND + 1, current_round + 1)
            stock["기준가"] = calculate_next_buy_reference_price(stock)
            if int(stock.get("매도차수", 1)) >= MAX_ROUND + 1:
                stock["매도차수6일"] = fill_trade_date
                self._register_finish_record(stock, fill_trade_date)
            stock["활성매도주문번호"] = ""
            stock["활성매도주문항목"] = ""
            stock["활성매도주문수량"] = 0
            stock["활성매도주문가격"] = 0
            stock["활성매도주문종류"] = ""
            stock["매도주문취소확인대기"] = False
            stock["손절시장가주문대기"] = False
            stock["평균손절취소후매도대기"] = False
            stock["평균손절시장가주문대기"] = False
        self._record_sell_summary_if_possible(
            stock=stock,
            sell_round=current_round,
            sell_item=item or f"매도차수{current_round}",
            average_sell_price=price,
            sell_quantity=quantity,
            trade_date=fill_trade_date,
        )
        self._append_trade_log(
            f"[매도 체결] {code} {item} / {price:,}원 / {quantity}주 / "
            f"잔량 {stock['보유수량']}주"
        )
        self._notify_trade_to_slack(
            code=code,
            stock=stock,
            side="매도",
            price=price,
            quantity=quantity,
            fully_filled=fully_filled,
        )
        if stock.get("매매상태") == COMPLETED_WATCH:
            pass
        elif stock["보유수량"] <= 0:
            stock["매매상태"] = HOLDING
        elif fully_filled:
            stock["활성매도계획순번"] = int(stock.get("활성매도계획순번", 0)) + 1
            self._submit_next_limit_sell(stock)
        self._save_stocks_silently()
        self.refresh_all_tables()

    def _record_sell_summary_if_possible(
        self,
        *,
        stock: dict,
        sell_round: int,
        sell_item: str,
        average_sell_price: int,
        sell_quantity: int,
        trade_date: str,
    ) -> None:
        if average_sell_price <= 0 or sell_quantity <= 0:
            return
        sequence = 1 + sum(
            1
            for row in self.summary_state["summary_display_dict"].values()
            if row.get("날짜") == trade_date and row.get("종목 코드") == stock["종목코드"]
        )
        record_id, record = make_sell_record(
            date_text=trade_date,
            stock=stock,
            sell_round=sell_round,
            sell_item=sell_item,
            average_sell_price=average_sell_price,
            sell_quantity=sell_quantity,
            sequence=sequence,
        )
        add_sell_record(self.summary_state, record_id, record)
        if (
            int(stock.get("매수차수", 1)) >= MAX_ROUND + 1
            and int(stock.get("매도차수", 1)) >= MAX_ROUND
            and int(stock.get("보유수량", 0)) <= 0
        ):
            records = self.summary_state["summary_accumulate_dict"].get(stock["종목코드"], [])
            completed = make_completed_record(
                date_text=trade_date,
                code=stock["종목코드"],
                name=stock.get("종목명", ""),
                records=records,
            )
            self.summary_state["completed_summary_dict"][stock["종목코드"]] = completed
            self.summary_state["summary_accumulate_dict"].pop(stock["종목코드"], None)
            stock["매매완료일"] = trade_date
            stock["완료이관대기"] = True
            save_stocks(STATE_PATH, self.stocks)
        self._save_summary_state()
        self.refresh_summary_table()

    def on_buy_fill(
        self,
        code: str,
        *,
        cumulative_quantity: int,
        average_buy_price: int,
        buy_price: Optional[int] = None,
        newly_filled_quantity: Optional[int] = None,
        fully_filled: bool,
    ) -> None:
        """키움 체결/잔고 이벤트의 누적 수량과 평균 매수가를 반영한다."""

        stock = self.stocks.get(code)
        if stock is None:
            return

        quantity = abs(int(cumulative_quantity))
        average_price = abs(int(average_buy_price))
        if quantity <= 0 or average_price <= 0:
            self._append_trade_log(f"[체결 무시] {code} 수량 또는 평균가 오류")
            return

        self._clear_upper_limit_buy_failure(stock)
        self._save_stocks_silently()
        was_trading = stock.get("매매상태") in TRADE_TABLE_STATES
        if was_trading and stock.get("활성매도주문번호"):
            self.cancel_active_sell_order(stock)

        buy_round = max(1, min(MAX_ROUND, int(stock.get("매수차수", 1))))
        actual_buy_price = abs(int(buy_price or average_price))
        previous_holding = int(stock.get("보유수량", 0))
        if newly_filled_quantity is None:
            new_buy_quantity = max(0, quantity - previous_holding)
        else:
            new_buy_quantity = abs(int(newly_filled_quantity))

        stock["매수수량"] = quantity
        stock["보유수량"] = quantity
        stock["주문가능수량"] = quantity
        stock["평균매수가"] = average_price
        round_index = buy_round - 1
        if 0 <= round_index < 5:
            round_quantities = stock.setdefault("매수차수수량", [0, 0, 0, 0, 0])
            round_costs = stock.setdefault("매수차수금액", [0, 0, 0, 0, 0])
            round_quantities += [0] * (5 - len(round_quantities))
            round_costs += [0] * (5 - len(round_costs))
            round_quantities[round_index] += new_buy_quantity
            round_costs[round_index] += actual_buy_price * new_buy_quantity
            if round_quantities[round_index] > 0:
                stock["매수가"][round_index] = (
                    round_costs[round_index] + round_quantities[round_index] // 2
                ) // round_quantities[round_index]
            stock["매수체결표시"][round_index] = True
        stock["매도가"] = build_sell_prices(
            average_price,
            str(stock.get("매매안") or stock.get("매도방법", "원안")),
        )
        stock["매도차수"] = 1
        stock["매도체결표시"] = [False, False, False, False, False]
        stock["이평매도체결표시"] = {"20일": False, "60일": False, "120일": False}
        if fully_filled:
            stock["매수차수"] = min(MAX_ROUND + 1, buy_round + 1)
        is_first_buy = not stock.get("최초매수일")
        if is_first_buy:
            today = date.today().isoformat()
            stock["최초매수일"] = today
            stock["저점갱신시작일"] = today
        stock["최근추가매수일"] = date.today().isoformat()
        if int(stock.get("일중저가", 0)) > 0:
            day_low = int(stock["일중저가"])
            previous_candidate = int(stock.get("저점후보", 0))
            stock["저점후보"] = (
                min(previous_candidate, day_low)
                if previous_candidate > 0
                else day_low
            )
            if is_first_buy or int(stock.get("저점", 0)) <= 0:
                stock["저점"] = day_low
            previous_reset_low = int(stock.get("리셋최저가", 0))
            if previous_reset_low <= 0 or day_low < previous_reset_low:
                stock["리셋최저가"] = day_low
                stock["리셋최저가일"] = date.today().isoformat()
        stock["기준가"] = calculate_next_buy_reference_price(stock)
        self._clear_active_sell_plan(stock)
        stock["매매상태"] = HOLDING if fully_filled else PARTIALLY_FILLED

        fill_text = "전량체결" if fully_filled else "부분체결"
        self._append_trade_log(
            f"[{fill_text}] {code} 보유 {quantity}주 / "
            f"매수가 {actual_buy_price:,}원 / 평균 {average_price:,}원"
        )
        trade_quantity = new_buy_quantity if new_buy_quantity > 0 else quantity
        self._notify_trade_to_slack(
            code=code,
            stock=stock,
            side="매수",
            price=actual_buy_price,
            quantity=trade_quantity,
            fully_filled=fully_filled,
        )
        self._save_stocks_silently()
        self.refresh_all_tables()

    def calculate_daily_sell_quantities(self, trading_date: str) -> None:
        """08:57~08:59 구간에 종목별 1회 주문 매도수량을 하루 1회 계산한다."""

        changed = False
        for stock in self.stocks.values():
            if stock.get("매매상태") not in TRADE_TABLE_STATES:
                continue
            if stock.get("감시중지", False):
                continue
            if stock.get("매도수량계산일") == trading_date:
                continue
            holding = int(stock.get("보유수량", 0))
            sell_round = max(1, min(5, int(stock.get("매도차수", 1))))
            if holding <= 0:
                continue
            if sell_round >= 5:
                quantities = [0, 0, 0, 0, holding]
            else:
                count = 6 - sell_round
                quantities = [0, 0, 0, 0, 0]
                remaining = holding
                for index in range(sell_round - 1, sell_round - 1 + count):
                    if index == sell_round - 1 + count - 1:
                        qty = remaining
                    else:
                        round_number = index + 1
                        ratio = sell_quantity_ratio(stock, round_number)
                        qty = min(
                            max(1, round_half_up(remaining * ratio)),
                            remaining,
                        )
                    quantities[index] = max(0, qty)
                    remaining -= qty
            stock["매도주문수량"] = quantities
            stock["1회매도수량"] = next((qty for qty in quantities if qty > 0), 0)
            stock["매도수량계산일"] = trading_date
            changed = True
            self._append_trade_log(
                f"[매도수량 계산] {stock['종목코드']} 매도차수 {sell_round} / "
                f"{[q for q in quantities if q > 0]}"
            )
        if changed:
            self._save_stocks_silently()
        self.refresh_trade_table()

    def prepare_daily_sell_plans(self, trading_date: str) -> None:
        """당일 매도수량을 계산하고 미체결 주문이 없는 종목의 다음 주문을 준비한다."""

        if self._sell_plan_create_date == trading_date:
            return
        self.calculate_daily_sell_quantities(trading_date)
        for code, stock in list(self.stocks.items()):
            if stock.get("매매상태") not in TRADE_TABLE_STATES:
                continue
            if stock.get("감시중지", False) or stock.get("복구확인필요", False):
                continue
            if stock.get("활성매도주문번호"):
                continue
            if stock.get("활성매도계획생성일") == trading_date:
                self._submit_next_limit_sell(stock)
            else:
                self.create_active_sell_plan(code, trading_date)
        self._sell_plan_create_date = trading_date
        self._save_stocks_silently()

    def create_active_sell_plan(self, code: str, trading_date: str) -> bool:
        stock = self.stocks.get(code)
        if stock is None or stock.get("매매상태") not in TRADE_TABLE_STATES:
            return False
        self.calculate_daily_sell_quantities(trading_date)
        plan = build_active_sell_plan(stock)
        stock["활성매도계획"] = plan["전체후보"]
        stock["지정가매도후보"] = plan["지정가후보"]
        stock["손절매도후보"] = plan["손절후보"]
        active_stop = plan.get("활성손절") or {}
        stock["활성손절항목"] = active_stop.get("항목", "")
        stock["활성손절가"] = int(active_stop.get("가격", 0) or 0)
        stock["활성매도계획순번"] = 0
        stock["활성매도계획생성일"] = trading_date
        stock["손절감시상태"] = "정상"
        stock["평균손절취소후매도대기"] = False
        stock["평균손절시장가주문대기"] = False
        self._append_trade_log(
            f"[매도계획 생성] {code} 지정가 {len(plan['지정가후보'])}개 / "
            f"손절감시 {len(plan['손절후보'])}개"
        )
        self._submit_next_limit_sell(stock)
        self._save_stocks_silently()
        return True

    def _clear_active_sell_plan(self, stock: dict) -> None:
        stock["활성매도계획"] = []
        stock["지정가매도후보"] = []
        stock["손절매도후보"] = []
        stock["활성손절항목"] = ""
        stock["활성손절가"] = 0
        stock["손절감시상태"] = "정상"
        stock["현재지정가매도후보"] = {}
        stock["취소대기매도후보"] = {}
        stock["활성매도주문번호"] = ""
        stock["활성매도주문항목"] = ""
        stock["활성매도주문수량"] = 0
        stock["활성매도주문가격"] = 0
        stock["활성매도주문종류"] = ""
        stock["취소요청주문번호"] = ""
        stock["매도주문취소확인대기"] = False
        stock["손절시장가주문대기"] = False
        stock["평균손절취소후매도대기"] = False
        stock["평균손절시장가주문대기"] = False

    def _submit_next_limit_sell(self, stock: dict) -> None:
        if stock.get("활성매도주문번호") or stock.get("매도주문취소확인대기"):
            return
        if self._is_upper_open_sell_blocked(stock):
            return
        limit_targets = list(stock.get("지정가매도후보", []))
        while int(stock.get("활성매도계획순번", 0)) < len(limit_targets):
            index = int(stock.get("활성매도계획순번", 0))
            target = limit_targets[index]
            if self._is_sell_target_filled(stock, target.get("항목", "")):
                stock["활성매도계획순번"] = index + 1
                continue
            quantity = self._sell_quantity_for_item(stock, target.get("항목", ""))
            if quantity <= 0:
                stock["활성매도계획순번"] = index + 1
                continue
            order_no = self.send_limit_sell_order(stock, target, quantity)
            if order_no:
                stock["현재지정가매도후보"] = target
                stock["활성매도주문번호"] = order_no
                stock["활성매도주문항목"] = target["항목"]
                stock["활성매도주문수량"] = quantity
                stock["활성매도주문가격"] = int(target["가격"])
                stock["활성매도주문종류"] = "지정가"
                self._save_stocks_silently()
            return

    @staticmethod
    def _is_upper_open_sell_blocked(stock: dict) -> bool:
        upper_limit = int(stock.get("상한가", 0))
        return (
            upper_limit > 0
            and int(stock.get("시가", 0)) == upper_limit
            and not bool(stock.get("상한가시가매도해제", False))
        )

    def _sell_quantity_for_item(self, stock: dict, item: str) -> int:
        holding = int(stock.get("보유수량", 0))
        if holding <= 0:
            return 0
        sell_round = max(1, min(5, int(stock.get("매도차수", 1))))
        quantities = stock.get("매도주문수량", [0] * 5)
        qty = int(quantities[sell_round - 1]) if sell_round - 1 < len(quantities) else 0
        return min(holding, qty if qty > 0 else holding)

    @staticmethod
    def _is_sell_target_filled(stock: dict, item: str) -> bool:
        if item.startswith("매도가"):
            index = parse_int(item) - 1
            marks = stock.get("매도체결표시", [False] * 5)
            return bool(marks[index]) if 0 <= index < len(marks) else False
        return bool(stock.get("이평매도체결표시", {}).get(item, False))

    def _process_sell_stop_watch(self, stock: dict) -> None:
        current_price = int(stock.get("현재가", 0))
        if self._process_average_loss_stop_watch(stock, current_price):
            return
        stop_price = int(stock.get("활성손절가", 0))
        if current_price <= 0 or stop_price <= 0:
            return
        if stock.get("매도주문취소확인대기"):
            return
        if stock.get("활성매도주문번호") and current_price <= int(stop_price * 1.01):
            self.cancel_active_sell_order(stock)
            stock["손절감시상태"] = "취소대기"
            self._save_stocks_silently()
            return
        if not stock.get("활성매도주문번호") and current_price <= stop_price:
            quantity = self._sell_quantity_for_item(stock, stock.get("활성손절항목", ""))
            if quantity > 0:
                self.send_market_sell_order(stock, quantity, stock.get("활성손절항목", ""))
                stock["손절감시상태"] = "시장가전송"
                self._save_stocks_silently()
            return
        if (
            not stock.get("활성매도주문번호")
            and stock.get("취소대기매도후보")
            and current_price >= int(stop_price * 1.02)
        ):
            target = stock.get("취소대기매도후보", {})
            quantity = self._sell_quantity_for_item(stock, target.get("항목", ""))
            order_no = self.send_limit_sell_order(stock, target, quantity)
            if order_no:
                stock["활성매도주문번호"] = order_no
                stock["활성매도주문항목"] = target.get("항목", "")
                stock["활성매도주문수량"] = quantity
                stock["활성매도주문가격"] = int(target.get("가격", 0))
                stock["현재지정가매도후보"] = target
                stock["취소대기매도후보"] = {}
                stock["손절감시상태"] = "정상"
                self._save_stocks_silently()

    def _process_average_loss_stop_watch(
        self,
        stock: dict,
        current_price: int,
    ) -> bool:
        if stock.get("매매상태") not in TRADE_TABLE_STATES:
            return False
        holding = int(stock.get("보유수량", 0))
        average_buy_price = int(stock.get("평균매수가", 0))
        if current_price <= 0 or holding <= 0 or average_buy_price <= 0:
            return False

        stop_price = int(average_buy_price * AVERAGE_LOSS_STOP_RATIO)
        stock["평균손절가"] = stop_price
        if current_price > stop_price and not stock.get("평균손절취소후매도대기"):
            return False

        if stock.get("평균손절시장가주문대기"):
            return True

        if stock.get("활성매도주문번호"):
            stock["평균손절취소후매도대기"] = True
            stock["손절감시상태"] = "35%손절 취소대기"
            if not stock.get("매도주문취소확인대기"):
                self.cancel_active_sell_order(stock, restore_after_cancel=False)
            self._save_stocks_silently()
            return True

        if stock.get("매도주문취소확인대기"):
            stock["평균손절취소후매도대기"] = True
            stock["손절감시상태"] = "35%손절 취소대기"
            self._save_stocks_silently()
            return True

        self._submit_average_loss_market_sell(stock)
        return True

    def _submit_average_loss_market_sell(self, stock: dict) -> bool:
        quantity = int(stock.get("주문가능수량", 0)) or int(stock.get("보유수량", 0))
        if quantity <= 0:
            return False

        stock["활성매도계획"] = []
        stock["지정가매도후보"] = []
        stock["손절매도후보"] = []
        stock["활성손절항목"] = ""
        stock["활성손절가"] = 0
        stock["현재지정가매도후보"] = {}
        stock["취소대기매도후보"] = {}
        order_no = self.send_market_sell_order(stock, quantity, AVERAGE_LOSS_STOP_ITEM)
        if not order_no:
            return False

        stock["평균손절취소후매도대기"] = False
        stock["평균손절시장가주문대기"] = True
        stock["손절시장가주문대기"] = True
        stock["손절감시상태"] = "35%손절 시장가전송"
        stock["매수차수"] = MAX_ROUND + 1
        stock["매도차수"] = MAX_ROUND + 1
        self._append_trade_log(
            f"[35%손절 시장가 매도] {stock['종목코드']} "
            f"현재가 {int(stock.get('현재가', 0)):,}원 / "
            f"평균가 {int(stock.get('평균매수가', 0)):,}원 / {quantity}주"
        )
        self._save_stocks_silently()
        return True

    def cancel_active_sell_order(
        self,
        stock: dict,
        *,
        restore_after_cancel: bool = True,
    ) -> bool:
        order_no = str(stock.get("활성매도주문번호", ""))
        if not order_no:
            return False
        stock["취소대기매도후보"] = (
            dict(stock.get("현재지정가매도후보", {}))
            if restore_after_cancel
            else {}
        )
        stock["취소요청주문번호"] = order_no
        stock["매도주문취소확인대기"] = True
        self._queue_kiwoom_order(
            KiwoomOrder(
                rqname="SELL_CANCEL",
                order_type=4,
                code=stock["종목코드"],
                quantity=max(1, int(stock.get("활성매도주문수량", 0))),
                price=0,
                hoga="00",
                original_order_no=order_no,
                meta={"side": "sell_cancel", "code": stock["종목코드"]},
            )
        )
        self._append_trade_log(f"[매도취소 요청] {stock['종목코드']} {order_no}")
        self._save_stocks_silently()
        return True

    def confirm_sell_order_canceled(self, code: str) -> None:
        stock = self.stocks.get(code)
        if stock is None:
            return
        stock["활성매도주문번호"] = ""
        stock["활성매도주문항목"] = ""
        stock["활성매도주문수량"] = 0
        stock["활성매도주문가격"] = 0
        stock["매도주문취소확인대기"] = False
        stock["취소요청주문번호"] = ""
        self._append_trade_log(f"[매도취소 확인] {code}")
        self._process_sell_stop_watch(stock)
        self._save_stocks_silently()

    def refresh_all_tables(self) -> None:
        if self._full_table_refresh_in_progress:
            self._full_table_refresh_requested = True
            return
        self._full_table_refresh_in_progress = True
        tables = [
            table
            for table in (
                getattr(self, "tableWidget_reg", None),
                getattr(self, "tableWidget_trade", None),
                getattr(self, "tableWidget_summary", None),
                getattr(self, "tableWidget_watch", None),
                getattr(self, "tableWidget_finish", None),
            )
            if table is not None
        ]
        for table in tables:
            table.setUpdatesEnabled(False)
        try:
            self.refresh_reg_table()
            self.refresh_trade_table()
            self.refresh_summary_table()
            self.refresh_watch_table()
            self.refresh_finish_table()
        finally:
            for table in tables:
                table.setUpdatesEnabled(True)
                table.viewport().update()
            self._full_table_refresh_in_progress = False
        if self._full_table_refresh_requested:
            self._full_table_refresh_requested = False
            QTimer.singleShot(0, self.refresh_all_tables)

    def _schedule_realtime_ui_refresh(self, code: str) -> None:
        """실시간 dict 갱신과 분리하여 화면 가격만 최대 0.5초마다 갱신한다."""

        if code:
            self._realtime_ui_codes.add(str(code).zfill(6))
        if not self.realtime_ui_timer.isActive():
            self.realtime_ui_timer.start()

    def _flush_realtime_ui_refresh(self) -> None:
        if self._full_table_refresh_in_progress:
            self.realtime_ui_timer.start()
            return
        codes = set(self._realtime_ui_codes)
        self._realtime_ui_codes.clear()
        if not codes:
            return
        self._refresh_realtime_table_prices(
            self.tableWidget_reg,
            RegColumn.CODE,
            RegColumn.CURRENT_PRICE,
            RegColumn.EXPECTED_CLOSE_PRICE,
            codes,
        )
        self._refresh_realtime_table_prices(
            self.tableWidget_trade,
            TradeColumn.CODE,
            TradeColumn.CURRENT_PRICE,
            TradeColumn.EXPECTED_CLOSE_PRICE,
            codes,
            low_column=TradeColumn.LOW_PRICE,
        )

    def _refresh_realtime_table_prices(
        self,
        table,
        code_column,
        current_column,
        expected_column,
        codes: set[str],
        *,
        low_column=None,
    ) -> None:
        table.setUpdatesEnabled(False)
        try:
            for row in range(table.rowCount()):
                code_item = table.item(row, int(code_column))
                code = code_item.text().strip() if code_item is not None else ""
                if code not in codes:
                    continue
                stock = self.stocks.get(code)
                if stock is None:
                    continue
                self._set_widget_price(
                    table, row, current_column, stock.get("현재가", 0)
                )
                self._set_widget_price(
                    table,
                    row,
                    expected_column,
                    stock.get("종가예상체결가", 0),
                )
                if low_column is not None:
                    self._set_widget_price(
                        table, row, low_column, stock.get("저점", 0)
                    )
        finally:
            table.setUpdatesEnabled(True)
            table.viewport().update()

    def refresh_reg_table(self) -> None:
        """매수 대기 종목을 dict 상태에 맞춰 다시 표시한다."""

        waiting_stocks = [
            stock
            for stock in self.stocks.values()
            if stock.get("매매상태") in REG_TABLE_STATES
        ]
        waiting_stocks = self._sort_reg_table_rows(waiting_stocks)
        table = self.tableWidget_reg
        table.setRowCount(len(waiting_stocks))

        for row, stock in enumerate(waiting_stocks):
            self._set_table_text(row, RegColumn.NUMBER, row + 1)
            self._set_table_text(row, RegColumn.CODE, stock["종목코드"])
            self._set_table_text(row, RegColumn.NAME, stock["종목명"])
            self._set_table_text(
                row, RegColumn.BREAK_HIGH, f'{float(stock.get("B.H", 0.5)):g}'
            )
            self._set_table_text(
                row,
                RegColumn.SELL_METHOD,
                stock.get("매매안") or stock.get("매도방법", "원안"),
            )
            self._set_table_text(row, RegColumn.SELL_ROUND, stock["매도차수"])
            self._set_table_price(row, RegColumn.BUY_AMOUNT, stock["매수금액"])
            self._set_table_price(
                row, RegColumn.REFERENCE_PRICE, stock["기준가"]
            )
            self._set_table_price(
                row, RegColumn.CURRENT_PRICE, stock["현재가"]
            )
            self._set_table_price(
                row, RegColumn.EXPECTED_CLOSE_PRICE, stock.get("종가예상체결가", 0)
            )
            self._set_table_price(row, RegColumn.DAY_20, stock.get("20일", 0))
            self._set_table_price(row, RegColumn.DAY_60, stock["60일"])
            self._set_table_price(row, RegColumn.DAY_120, stock["120일"])
            self._set_table_price(row, RegColumn.PREV_CLOSE, stock.get("전일종가", 0))
            self._set_table_price(row, RegColumn.UPPER_LIMIT, stock.get("상한가", 0))
            self._set_table_price(row, RegColumn.LOWER_LIMIT, stock.get("하한가", 0))

            code = stock["종목코드"]
            self._set_action_button(
                table,
                row,
                RegColumn.DELETE,
                "삭제",
                code,
                self.delete_stock,
            )

            pause_text = "시작" if stock.get("감시중지", False) else "중지"
            self._set_action_button(
                table,
                row,
                RegColumn.PAUSE,
                pause_text,
                code,
                self.toggle_monitoring,
            )

    def _sort_reg_table_rows(self, rows: List[dict]) -> List[dict]:
        column = self._reg_sort_column
        if column is None:
            return rows
        if column == RegColumn.NAME:
            value_getter = lambda stock: str(stock.get("종목명", "")).casefold()
        else:
            value_getter = lambda stock: str(
                stock.get("매매안") or stock.get("매도방법", "")
            ).casefold()
        return sorted(
            rows,
            key=lambda stock: (value_getter(stock), str(stock.get("종목코드", ""))),
            reverse=not self._reg_sort_ascending,
        )

    def refresh_trade_table(self) -> None:
        """최초 매수 체결이 발생한 종목을 매매 진행 테이블에 표시한다."""

        trading_stocks = [
            stock
            for stock in self.stocks.values()
            if stock.get("매매상태") in TRADE_TABLE_STATES
        ]
        trading_stocks = self._sort_trade_table_rows(trading_stocks)
        table = self.tableWidget_trade
        table.setRowCount(len(trading_stocks))

        for row, stock in enumerate(trading_stocks):
            self._set_widget_text(table, row, TradeColumn.NUMBER, row + 1)
            self._set_widget_text(
                table,
                row,
                TradeColumn.DATE,
                stock.get("최초매수일", "") or "--",
            )
            self._set_widget_text(
                table, row, TradeColumn.CODE, stock["종목코드"]
            )
            self._set_widget_text(table, row, TradeColumn.NAME, stock["종목명"])
            self._set_widget_text(
                table, row, TradeColumn.BREAK_HIGH, f'{float(stock.get("B.H", 0.5)):g}'
            )
            self._set_widget_text(
                table,
                row,
                TradeColumn.SELL_METHOD,
                stock.get("매매안") or stock.get("매도방법", "원안"),
            )
            self._set_widget_text(table, row, TradeColumn.BUY_ROUND, stock["매수차수"])
            self._set_widget_text(table, row, TradeColumn.SELL_ROUND, stock["매도차수"])
            self._set_widget_text(
                table, row, TradeColumn.BUY_QUANTITY, stock["매수수량"]
            )
            for column, key in (
                (TradeColumn.BUY_AMOUNT, "매수금액"),
                (TradeColumn.REFERENCE_PRICE, "기준가"),
                (TradeColumn.CURRENT_PRICE, "현재가"),
                (TradeColumn.EXPECTED_CLOSE_PRICE, "종가예상체결가"),
                (TradeColumn.LOW_PRICE, "저점"),
                (TradeColumn.AVERAGE_BUY_PRICE, "평균매수가"),
            ):
                self._set_widget_price(table, row, column, stock.get(key, 0))

            for index in range(5):
                self._set_widget_optional_price(
                    table,
                    row,
                    TradeColumn.BUY_PRICE_1 + index,
                    stock.get("매수가", [0] * 5)[index],
                    red=bool(stock.get("매수체결표시", [False] * 5)[index]),
                )
                self._set_widget_optional_price(
                    table,
                    row,
                    TradeColumn.SELL_PRICE_1 + index,
                    stock.get("매도가", [0] * 5)[index],
                    red=bool(stock.get("매도체결표시", [False] * 5)[index]),
                )

            self._set_widget_optional_price(
                table,
                row,
                TradeColumn.DAY_20,
                stock.get("20일", 0),
                red=bool(stock.get("이평매도체결표시", {}).get("20일", False)),
            )
            self._set_widget_optional_price(
                table,
                row,
                TradeColumn.DAY_60,
                stock.get("60일", 0),
                red=bool(stock.get("이평매도체결표시", {}).get("60일", False)),
            )
            self._set_widget_optional_price(
                table,
                row,
                TradeColumn.DAY_120,
                stock.get("120일", 0),
                red=bool(stock.get("이평매도체결표시", {}).get("120일", False)),
            )
            self._set_widget_optional_price(
                table, row, TradeColumn.PREV_CLOSE, stock.get("전일종가", 0)
            )
            self._set_widget_optional_price(
                table, row, TradeColumn.UPPER_LIMIT, stock.get("상한가", 0)
            )
            self._set_widget_optional_price(
                table, row, TradeColumn.LOWER_LIMIT, stock.get("하한가", 0)
            )

            code = stock["종목코드"]
            self._set_action_button(
                table,
                row,
                TradeColumn.DELETE,
                "삭제",
                code,
                self.delete_stock,
            )

            pause_text = "시작" if stock.get("감시중지", False) else "중지"
            self._set_action_button(
                table,
                row,
                TradeColumn.PAUSE,
                pause_text,
                code,
                self.toggle_monitoring,
            )

    def _sort_trade_table_rows(self, rows: List[dict]) -> List[dict]:
        column = self._trade_sort_column
        if column is None:
            return rows
        if column == TradeColumn.NAME:
            value_getter = lambda stock: str(stock.get("종목명", "")).casefold()
        elif column == TradeColumn.SELL_METHOD:
            value_getter = lambda stock: str(
                stock.get("매매안") or stock.get("매도방법", "")
            ).casefold()
        elif column == TradeColumn.BUY_ROUND:
            value_getter = lambda stock: int(stock.get("매수차수", 0))
        else:
            value_getter = lambda stock: int(stock.get("매도차수", 0))

        rows_with_value = []
        rows_without_value = []
        for stock in rows:
            value = value_getter(stock)
            if value in ("", None):
                rows_without_value.append(stock)
            else:
                rows_with_value.append(stock)
        rows_with_value.sort(
            key=value_getter,
            reverse=not self._trade_sort_ascending,
        )
        return rows_with_value + rows_without_value

    def refresh_summary_table(self) -> None:
        if not hasattr(self, "tableWidget_summary"):
            return
        records = list(self.summary_state.get("summary_display_dict", {}).values())
        table = self.tableWidget_summary
        table.setRowCount(len(records))
        for row, record in enumerate(records):
            values = (
                record.get("날짜", ""),
                record.get("종목 코드", ""),
                record.get("종목명", ""),
                record.get("매매안") or record.get("매도 방법", ""),
                record.get("매수 차수", ""),
                record.get("매도 차수", ""),
                format_won(record.get("평균 매수가", 0)),
                format_won(record.get("평균 매도가", 0)),
                record.get("매도 수", ""),
                f"{float(record.get('수익률', 0)) * 100:.2f}%",
                format_won(record.get("손익 금액", 0)),
            )
            for column, value in enumerate(values):
                self._set_widget_text(table, row, column, value)
            record_id = record.get("id", "")
            self._set_action_button(
                table,
                row,
                SummaryColumn.DELETE,
                "삭제",
                record_id,
                self.delete_summary_record,
            )

    def refresh_watch_table(self) -> None:
        if not hasattr(self, "tableWidget_watch"):
            return
        rows = [
            stock for stock in self.stocks.values()
            if bool(stock.get("watch등록", False))
        ]
        table = self.tableWidget_watch
        table.setRowCount(len(rows))
        for row, stock in enumerate(rows):
            self._set_widget_text(table, row, WatchColumn.CODE, stock["종목코드"])
            self._set_widget_text(table, row, WatchColumn.NAME, stock.get("종목명", ""))
            self._set_widget_text(
                table,
                row,
                WatchColumn.SELL_METHOD,
                stock.get("매매안") or stock.get("매도방법", "원안"),
            )
            self._set_widget_price(
                table,
                row,
                WatchColumn.LOW_PRICE,
                stock.get("리셋최저가", 0) or stock.get("저점", 0),
            )
            self._set_widget_price(table, row, WatchColumn.CURRENT_PRICE, stock.get("현재가", 0))
            self._set_widget_price(table, row, WatchColumn.HIGH_PRICE, stock.get("watch고가", 0))
            self._set_widget_text(table, row, WatchColumn.FEATURE, stock.get("watch특징", ""))
            code = stock["종목코드"]
            self._set_action_button(
                table,
                row,
                WatchColumn.DELETE,
                "삭제",
                code,
                self.delete_watch_record,
            )

    def refresh_finish_table(self) -> None:
        if not hasattr(self, "tableWidget_finish"):
            return
        records = list(
            self.summary_state.get("finish_display_dict", {}).values()
        )
        records.sort(
            key=lambda row: (str(row.get("날짜", "")), str(row.get("종목 코드", "")))
        )
        table = self.tableWidget_finish
        table.setRowCount(len(records))
        for row, record in enumerate(records):
            self._set_widget_text(table, row, FinishColumn.DATE, record.get("날짜", ""))
            self._set_widget_text(table, row, FinishColumn.CODE, record.get("종목 코드", ""))
            self._set_widget_text(table, row, FinishColumn.NAME, record.get("종목명", ""))

    def delete_summary_record(self, record_id: str) -> None:
        self.summary_state.get("summary_display_dict", {}).pop(record_id, None)
        self._save_summary_state()
        self.refresh_summary_table()

    def update_watch_after_close(self, trading_date: str) -> None:
        changed = False
        for stock in list(self.stocks.values()):
            if self._process_completed_watch_reset(stock):
                changed = True
        if changed:
            self.refresh_watch_table()
            self._save_stocks_silently()

    def delete_watch_record(self, code: str) -> None:
        stock = self.stocks.pop(code, None)
        if stock is None:
            return
        self._save_stocks_silently()
        self._update_real_registrations()
        self.refresh_watch_table()

    def _mark_completed_watch(self, stock: dict, trade_date: str) -> None:
        stock["watch등록"] = True
        stock["watch고가"] = int(stock.get("일중고가", 0)) or int(stock.get("현재가", 0))
        stock["watch특징"] = "매매 완료"
        stock["매매상태"] = COMPLETED_WATCH
        stock["보유수량"] = 0
        stock["주문가능수량"] = 0
        stock["매수수량"] = 0
        stock["매매완료일"] = trade_date
        stock["완료이관대기"] = False
        self._append_trade_log(
            f"[watch 등록] {stock['종목코드']} {stock.get('종목명', '')} 매매 완료"
        )

    def _register_finish_record(self, stock: dict, trade_date: str) -> bool:
        date_text = normalize_date_text(trade_date) or date.today().isoformat()
        code = str(stock.get("종목코드", "")).zfill(6)
        record_id = f"{date_text}|{code}"
        records = self.summary_state.setdefault("finish_display_dict", {})
        record = {
            "날짜": date_text,
            "종목 코드": code,
            "종목명": str(stock.get("종목명", "")),
        }
        if records.get(record_id) == record:
            return False
        records[record_id] = record
        return True

    def _infer_completion_date(self, stock: dict, fallback_date: str) -> str:
        saved_date = normalize_date_text(stock.get("매매완료일", ""))
        if saved_date:
            return saved_date
        code = str(stock.get("종목코드", "")).zfill(6)
        candidates = []
        for key in ("summary_display_dict", "completed_summary_dict"):
            for record in self.summary_state.get(key, {}).values():
                if str(record.get("종목 코드", "")).zfill(6) != code:
                    continue
                record_date = normalize_date_text(record.get("날짜", ""))
                if record_date:
                    candidates.append(record_date)
        for record in self.summary_state.get("summary_accumulate_dict", {}).get(code, []):
            if not isinstance(record, dict):
                continue
            record_date = normalize_date_text(record.get("날짜", ""))
            if record_date:
                candidates.append(record_date)
        return max(candidates) if candidates else fallback_date

    def _infer_sell_round_six_date(self, stock: dict, fallback_date: str) -> str:
        saved_date = normalize_date_text(stock.get("매도차수6일", ""))
        if saved_date:
            return saved_date
        return self._infer_completion_date(stock, fallback_date)

    @staticmethod
    def _is_final_completed_stock(stock: dict) -> bool:
        return (
            int(stock.get("매수차수", 1)) >= MAX_ROUND + 1
            and int(stock.get("매도차수", 1)) >= MAX_ROUND
            and int(stock.get("보유수량", 0)) <= 0
        )

    def _restore_premature_completion(self, stock: dict) -> tuple[bool, bool]:
        """매수차수 2~5 종목이 잘못 완료 처리된 저장 상태를 복원한다."""

        if int(stock.get("매수차수", 1)) >= MAX_ROUND + 1:
            return False, False
        code = str(stock.get("종목코드", "")).zfill(6)
        completion_date = normalize_date_text(stock.get("매매완료일", ""))
        stocks_changed = False
        summary_changed = False
        premature_marker = (
            bool(stock.get("완료이관대기", False))
            or (
                stock.get("매매상태") == COMPLETED_WATCH
                and stock.get("watch특징") == "매매 완료"
            )
            or bool(completion_date)
        )

        if not premature_marker:
            buy_round = int(stock.get("매수차수", 1))
            if 2 <= buy_round <= 5:
                reference_price = calculate_next_buy_reference_price(stock)
                if (
                    reference_price > 0
                    and int(stock.get("기준가", 0)) != reference_price
                ):
                    stock["기준가"] = reference_price
                    stocks_changed = True
            return stocks_changed, summary_changed

        if bool(stock.get("완료이관대기", False)):
            stock["완료이관대기"] = False
            stocks_changed = True
        if (
            stock.get("매매상태") == COMPLETED_WATCH
            and stock.get("watch특징") == "매매 완료"
        ):
            stock["매매상태"] = HOLDING
            stock["watch등록"] = False
            stock["watch고가"] = 0
            stock["watch특징"] = ""
            stocks_changed = True
        if stock.get("매매완료일"):
            stock["매매완료일"] = ""
            stocks_changed = True

        completed = self.summary_state.get("completed_summary_dict", {}).get(code)
        if completed is not None and (
            not completion_date
            or normalize_date_text(completed.get("날짜", "")) == completion_date
        ):
            self.summary_state["completed_summary_dict"].pop(code, None)
            summary_changed = True
            if code not in self.summary_state.get("summary_accumulate_dict", {}):
                restored_records = [
                    record
                    for record in self.summary_state.get("summary_display_dict", {}).values()
                    if str(record.get("종목 코드", "")).zfill(6) == code
                ]
                if restored_records:
                    restored_records.sort(
                        key=lambda row: (str(row.get("날짜", "")), str(row.get("id", "")))
                    )
                    self.summary_state.setdefault("summary_accumulate_dict", {})[code] = restored_records
        buy_round = int(stock.get("매수차수", 1))
        if stocks_changed and 2 <= buy_round <= 5:
            reference_price = calculate_next_buy_reference_price(stock)
            if reference_price > 0:
                stock["기준가"] = reference_price
        return stocks_changed, summary_changed

    def _sync_completed_finish_records(self, fallback_date: str) -> tuple[bool, bool]:
        stocks_changed = False
        summary_changed = False
        stored_trading_dates = self._stored_trading_dates(fallback_date)
        for stock in self.stocks.values():
            if int(stock.get("매도차수", 1)) >= MAX_ROUND + 1:
                sell_round_six_date = self._infer_sell_round_six_date(
                    stock, fallback_date
                )
                if stock.get("매도차수6일") != sell_round_six_date:
                    stock["매도차수6일"] = sell_round_six_date
                    stocks_changed = True
                expired = self._expired_after_five_trading_days(
                    sell_round_six_date,
                    fallback_date,
                    stored_trading_dates,
                )
                if not expired and self._register_finish_record(stock, sell_round_six_date):
                    summary_changed = True
            if not self._is_final_completed_stock(stock):
                repaired_stock, repaired_summary = self._restore_premature_completion(stock)
                stocks_changed = stocks_changed or repaired_stock
                summary_changed = summary_changed or repaired_summary
                continue
            completion_date = self._infer_completion_date(stock, fallback_date)
            if stock.get("매매완료일") != completion_date:
                stock["매매완료일"] = completion_date
                stocks_changed = True
            if stock.get("매매상태") != COMPLETED_WATCH and not stock.get("완료이관대기", False):
                stock["완료이관대기"] = True
                stocks_changed = True
        return stocks_changed, summary_changed

    def _stored_trading_dates(self, through_date: str) -> list[str]:
        dates = {
            normalize_date_text(value)
            for value in self.summary_state.get("retention_trading_dates", [])
            if normalize_date_text(value)
        }
        for stock in self.stocks.values():
            for row in stock.get("일봉종가", []):
                if not isinstance(row, dict):
                    continue
                date_text = normalize_date_text(row.get("날짜", ""))
                if date_text and date_text <= through_date:
                    dates.add(date_text)
        return sorted(dates)[-260:]

    def _known_trading_dates(self, trading_date: str) -> list[str]:
        dates = set(self._stored_trading_dates(trading_date))
        dates.add(trading_date)
        return sorted(dates)[-260:]

    @staticmethod
    def _expired_after_five_trading_days(
        record_date: str,
        trading_date: str,
        known_dates: list[str],
    ) -> bool:
        date_text = normalize_date_text(record_date)
        if not date_text:
            return False
        displayed_days = sum(
            1 for value in known_dates if date_text <= value <= trading_date
        )
        return displayed_days >= 6

    def _purge_expired_display_records(
        self,
        trading_date: str,
        known_dates: list[str],
    ) -> tuple[int, int]:
        finish_records = self.summary_state.setdefault("finish_display_dict", {})
        summary_records = self.summary_state.setdefault("summary_display_dict", {})
        expired_finish = [
            key for key, record in finish_records.items()
            if self._expired_after_five_trading_days(
                record.get("날짜", ""), trading_date, known_dates
            )
        ]
        expired_summary = [
            key for key, record in summary_records.items()
            if self._expired_after_five_trading_days(
                record.get("날짜", ""), trading_date, known_dates
            )
        ]
        for key in expired_finish:
            finish_records.pop(key, None)
        for key in expired_summary:
            summary_records.pop(key, None)
        return len(expired_finish), len(expired_summary)

    def process_completed_trades_after_close(self, trading_date: str) -> None:
        has_pending = any(
            bool(stock.get("완료이관대기", False))
            for stock in self.stocks.values()
        )
        if self._completion_close_process_date == trading_date and not has_pending:
            return

        stocks_changed, summary_changed = self._sync_completed_finish_records(
            trading_date
        )
        moved_count = 0
        for stock in self.stocks.values():
            if not bool(stock.get("완료이관대기", False)):
                continue
            if not self._is_final_completed_stock(stock):
                continue
            completion_date = self._infer_completion_date(stock, trading_date)
            self._mark_completed_watch(stock, completion_date)
            stocks_changed = True
            moved_count += 1

        known_dates = self._known_trading_dates(trading_date)
        if self.summary_state.get("retention_trading_dates", []) != known_dates:
            self.summary_state["retention_trading_dates"] = known_dates
            summary_changed = True
        finish_deleted, summary_deleted = self._purge_expired_display_records(
            trading_date, known_dates
        )
        summary_changed = summary_changed or finish_deleted > 0 or summary_deleted > 0
        self._completion_close_process_date = trading_date

        if stocks_changed:
            self._save_stocks_silently()
            self._update_real_registrations()
        if summary_changed:
            self._save_summary_state()
        if stocks_changed or summary_changed:
            self.refresh_all_tables()
        if moved_count or finish_deleted or summary_deleted:
            self._append_trade_log(
                f"[장후 완료 정리] 완료 이관 {moved_count}종목 / "
                f"완료표 삭제 {finish_deleted}건 / 요약표 삭제 {summary_deleted}건"
            )

    def cleanup_display_retention_for_trading_day(self, trading_date: str) -> None:
        """거래일 시작 후 표시 기간이 지난 완료·요약 행을 한 번 정리한다."""

        if self._retention_cleanup_date == trading_date:
            return
        known_dates = self._known_trading_dates(trading_date)
        changed = self.summary_state.get("retention_trading_dates", []) != known_dates
        if changed:
            self.summary_state["retention_trading_dates"] = known_dates
        finish_deleted, summary_deleted = self._purge_expired_display_records(
            trading_date, known_dates
        )
        changed = changed or finish_deleted > 0 or summary_deleted > 0
        self._retention_cleanup_date = trading_date
        if changed:
            self._save_summary_state()
            self.refresh_summary_table()
            self.refresh_finish_table()
        if finish_deleted or summary_deleted:
            self._append_trade_log(
                f"[표시기간 정리] 완료표 {finish_deleted}건 / "
                f"요약표 {summary_deleted}건 삭제"
            )

    def _process_completed_watch_reset(self, stock: dict) -> bool:
        if not bool(stock.get("watch등록", False)):
            return False
        if stock.get("매매상태") != COMPLETED_WATCH:
            return False
        low = int(stock.get("리셋최저가", 0)) or int(stock.get("저점", 0))
        high = int(stock.get("일중고가", 0)) or int(stock.get("현재가", 0))
        if low <= 0 or high < low * 2:
            return False
        code = stock["종목코드"]
        name = stock.get("종목명", "")
        self.stocks.pop(code, None)
        self._save_stocks_silently()
        self._update_real_registrations()
        self._append_trade_log(
            f"[watch 삭제] {code} {name} 리셋조건 충족 / "
            f"저점 {low:,}원 / 고가 {high:,}원"
        )
        return True

    def _load_summary_state(self) -> None:
        try:
            self.summary_state = load_summary_state(SUMMARY_STATE_PATH)
        except Exception as error:
            self.summary_state = empty_summary_state()
            self._append_trade_log(f"[요약 복구 실패] {error}")
        stocks_changed, summary_changed = self._sync_completed_finish_records(
            date.today().isoformat()
        )
        if stocks_changed:
            self._save_stocks_silently()
        if summary_changed:
            self._save_summary_state()
        self.refresh_summary_table()
        self.refresh_finish_table()

    def _save_summary_state(self) -> None:
        try:
            save_summary_state(SUMMARY_STATE_PATH, self.summary_state)
        except Exception as error:
            self._append_trade_log(f"[요약 저장 실패] {error}")

    def export_summary_csvs(self, trading_date: str) -> None:
        if self._summary_export_date == trading_date:
            return
        sell_count, daily_count, completed_count = export_daily_csvs(
            state=self.summary_state,
            date_text=trading_date,
            sell_result_path=SELL_RESULT_CSV_PATH,
            daily_result_path=DAILY_RESULT_CSV_PATH,
            completed_result_path=COMPLETED_RESULT_CSV_PATH,
        )
        self._summary_export_date = trading_date
        self._save_summary_state()
        self._append_trade_log(
            f"[CSV 저장] 매도 {sell_count}건 / 일일 {daily_count}건 / 완료 {completed_count}건"
        )

    def _set_action_button(
        self,
        table,
        row: int,
        column,
        text: str,
        action_key: str,
        handler: Callable[[str], None],
    ) -> None:
        """셀 버튼은 한 번만 만들고 이후 문구와 대상 키만 갱신한다."""

        button = table.cellWidget(row, int(column))
        if not isinstance(button, QPushButton):
            button = QPushButton(table)
            button.clicked.connect(
                lambda _checked=False, btn=button, callback=handler: callback(
                    str(btn.property("action_key") or "")
                )
            )
            table.setCellWidget(row, int(column), button)
        button.setProperty("action_key", str(action_key))
        if button.text() != str(text):
            button.setText(str(text))

    def _set_table_text(self, row: int, column: RegColumn, value) -> None:
        """숫자를 포함한 테이블 표시값을 문자열로 변환한다."""

        item = self.tableWidget_reg.item(row, int(column))
        if item is None:
            item = QTableWidgetItem()
            self.tableWidget_reg.setItem(row, int(column), item)
        item.setText(str(value))
        item.setTextAlignment(Qt.AlignCenter)

    def _set_table_price(self, row: int, column: RegColumn, value) -> None:
        """가격을 10,000원 형식의 문자열로 표시한다."""

        self._set_table_text(row, column, format_won(value))

    @staticmethod
    def _set_widget_text(table, row: int, column, value) -> None:
        item = table.item(row, int(column))
        if item is None:
            item = QTableWidgetItem()
            table.setItem(row, int(column), item)
        item.setText(str(value))
        item.setTextAlignment(Qt.AlignCenter)

    def _set_widget_price(self, table, row: int, column, value) -> None:
        self._set_widget_text(table, row, column, format_won(value))

    def _set_widget_optional_price(self, table, row: int, column, value, *, red: bool = False) -> None:
        display = format_won(value) if int(value or 0) > 0 else "--"
        item = table.item(row, int(column))
        if item is None:
            item = QTableWidgetItem()
            table.setItem(row, int(column), item)
        item.setText(display)
        item.setTextAlignment(Qt.AlignCenter)
        item.setForeground(Qt.red if red else Qt.black)

    def delete_stock(self, code: str) -> None:
        """종목 감시 상태와 관계없이 dict에서 삭제한다."""

        stock = self.stocks.pop(code, None)
        if stock is None:
            return

        # 키움 API 연결 후에는 이 위치에서 해당 종목 실시간 등록도 해제한다.
        self._save_stocks_silently()
        self.refresh_all_tables()
        self._update_real_registrations()
        self._append_reg_log(f"[삭제] {code} {stock.get('종목명', '')}")

    def toggle_monitoring(self, code: str) -> None:
        """종목별 감시 중지 상태를 전환한다."""

        stock = self.stocks.get(code)
        if stock is None:
            return

        restarting = bool(stock.get("감시중지", False))
        if restarting and stock.get("복구확인필요", False):
            reason = str(stock.get("복구오류", "계좌 상태 불일치"))
            answer = QMessageBox.question(
                self,
                "복구 상태 확인",
                f"{code} 종목은 복구 확인이 필요합니다.\n\n{reason}\n\n"
                "키움 HTS에서 보유수량과 미체결 주문을 확인했습니까?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if answer != QMessageBox.Yes:
                return
        stock["감시중지"] = not restarting
        if restarting and stock.get("복구확인필요", False):
            stock["복구확인필요"] = False
            stock["복구오류"] = ""
            self._append_reg_log(f"[복구 확인 완료] {code} 사용자가 감시를 다시 시작했습니다.")
        state_text = "중지" if stock["감시중지"] else "시작"
        self._save_stocks_silently()
        self.refresh_all_tables()
        self._update_real_registrations()
        self._append_reg_log(
            f"[감시 {state_text}] {code} {stock.get('종목명', '')}"
        )

    def save_stock_state(self) -> None:
        """현재 dict 전체를 사용자가 요청한 시점에만 저장한다."""

        try:
            save_stocks(STATE_PATH, self.stocks)
        except Exception as error:
            message = f"종목 상태를 저장하지 못했습니다.\n{error}"
            self._append_reg_log(f"[저장 실패] {error}")
            QMessageBox.critical(self, "저장 실패", message)
            return

        self._append_reg_log(
            f"[저장 완료] {len(self.stocks)}개 종목 / {STATE_PATH.name}"
        )

    def _load_saved_stocks(self) -> None:
        """프로그램 시작 시 마지막 수동 저장 상태를 복구한다."""

        try:
            self.stocks = load_stocks(STATE_PATH)
        except Exception as error:
            self.stocks = {}
            self._append_reg_log(f"[복구 실패] {error}")
            QMessageBox.warning(
                self,
                "복구 실패",
                f"저장된 종목 상태를 불러오지 못했습니다.\n{error}",
            )
        else:
            if self.stocks:
                self._append_reg_log(
                    f"[복구 완료] 마지막 저장 종목 {len(self.stocks)}개"
                )
        self.refresh_all_tables()

    def _show_registration_error(self, message: str) -> None:
        self._append_reg_log(f"[등록 실패] {message.replace(chr(10), ' / ')}")
        QMessageBox.warning(self, "종목 등록 실패", message)

    def _append_reg_log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.textEdit_reg_log.append(f"[{timestamp}] {message}")
        RUNTIME_LOGGER.info("[등록] %s", str(message).replace("\n", " / "))

    def _append_trade_log(self, message: str) -> None:
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.textEdit_trade_log.append(f"[{timestamp}] {message}")
        RUNTIME_LOGGER.info("[매매] %s", str(message).replace("\n", " / "))

    def closeEvent(self, event) -> None:
        self._save_registration_buy_amount()
        self._save_stocks_silently()
        self._save_summary_state()
        RUNTIME_LOGGER.info("사용자 또는 Windows 요청으로 메인 창 종료")
        super().closeEvent(event)


def main() -> int:
    """애플리케이션을 실행한다."""

    auto_start = "--auto-start" in sys.argv
    setup_runtime_logging()
    RUNTIME_LOGGER.info("F_method 실행 시작 / Python=%s", sys.version.replace("\n", " "))
    exit_code = 1
    try:
        app = QApplication.instance() or QApplication(sys.argv)
        window = FMainWindow()
        window.show()
        if auto_start:
            QTimer.singleShot(1000, window.start_strategy)
        exit_code = int(app.exec_())
        RUNTIME_LOGGER.info("Qt 이벤트 루프 정상 종료 / code=%s", exit_code)
        return exit_code
    except BaseException:
        exc_type, exc_value, exc_traceback = sys.exc_info()
        _write_crash_log("main 실행 중 예외", exc_type, exc_value, exc_traceback)
        raise
    finally:
        RUNTIME_LOGGER.info("F_method 프로세스 종료 단계 / code=%s", exit_code)


if __name__ == "__main__":
    sys.exit(main())
