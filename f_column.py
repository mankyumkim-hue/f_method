"""F_method 테이블 컬럼 정의와 UI 초기화 함수."""

from enum import IntEnum

from PyQt5.QtWidgets import QAbstractItemView, QHeaderView


class RegColumn(IntEnum):
    """1차 매수 대기 테이블(tableWidget_reg)의 컬럼 위치."""

    CODE = 0
    NAME = 1
    BREAK_HIGH = 2
    SELL_METHOD = 3
    SELL_ROUND = 4
    BUY_AMOUNT = 5
    REFERENCE_PRICE = 6
    CURRENT_PRICE = 7
    EXPECTED_CLOSE_PRICE = 8
    DAY_20 = 9
    DAY_60 = 10
    DAY_120 = 11
    PREV_CLOSE = 12
    UPPER_LIMIT = 13
    LOWER_LIMIT = 14
    DELETE = 15
    PAUSE = 16


REG_COLUMNS = (
    "종목 코드",
    "종목명",
    "B.H",
    "매매안",
    "매도 차수",
    "매수 금액",
    "기준가",
    "현재가",
    "예상체결가",
    "20일",
    "60일",
    "120일",
    "전일 종가",
    "상한가",
    "하한가",
    "삭제",
    "중지",
)


class TradeColumn(IntEnum):
    """매매 진행 테이블(tableWidget_trade)의 컬럼 위치."""

    CODE = 0
    NAME = 1
    BREAK_HIGH = 2
    SELL_METHOD = 3
    BUY_ROUND = 4
    SELL_ROUND = 5
    BUY_QUANTITY = 6
    BUY_AMOUNT = 7
    REFERENCE_PRICE = 8
    CURRENT_PRICE = 9
    EXPECTED_CLOSE_PRICE = 10
    LOW_PRICE = 11
    AVERAGE_BUY_PRICE = 12
    BUY_PRICE_1 = 13
    BUY_PRICE_2 = 14
    BUY_PRICE_3 = 15
    BUY_PRICE_4 = 16
    BUY_PRICE_5 = 17
    SELL_PRICE_1 = 18
    SELL_PRICE_2 = 19
    SELL_PRICE_3 = 20
    SELL_PRICE_4 = 21
    SELL_PRICE_5 = 22
    DAY_20 = 23
    DAY_60 = 24
    DAY_120 = 25
    PREV_CLOSE = 26
    UPPER_LIMIT = 27
    LOWER_LIMIT = 28
    DELETE = 29
    PAUSE = 30


class SummaryColumn(IntEnum):
    """매매 요약 테이블(tableWidget_summary)의 컬럼 위치."""

    DATE = 0
    CODE = 1
    NAME = 2
    SELL_METHOD = 3
    BUY_ROUND = 4
    SELL_ROUND = 5
    AVERAGE_BUY_PRICE = 6
    AVERAGE_SELL_PRICE = 7
    SELL_QUANTITY = 8
    PROFIT_RATE = 9
    PROFIT_AMOUNT = 10
    DELETE = 11


class WatchColumn(IntEnum):
    """특이 종목 테이블(tableWidget_watch)의 컬럼 위치."""

    CODE = 0
    NAME = 1
    SELL_METHOD = 2
    LOW_PRICE = 3
    CURRENT_PRICE = 4
    HIGH_PRICE = 5
    FEATURE = 6
    DELETE = 7


SUMMARY_COLUMNS = (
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
    "삭제",
)


WATCH_COLUMNS = (
    "종목 코드",
    "종목명",
    "매매안",
    "저점",
    "현재가",
    "고가",
    "특징",
    "삭제",
)


TRADE_COLUMNS = (
    "종목 코드",
    "종목명",
    "B.H",
    "매매안",
    "매수 차수",
    "매도 차수",
    "매수 수량",
    "매수 금액",
    "기준가",
    "현재가",
    "예상체결가",
    "저점",
    "평균 매수가",
    "매수가1",
    "매수가2",
    "매수가3",
    "매수가4",
    "매수가5",
    "매도가1",
    "매도가2",
    "매도가3",
    "매도가4",
    "매도가5",
    "20일",
    "60일",
    "120일",
    "전일 종가",
    "상한가",
    "하한가",
    "삭제",
    "중지",
)


def format_won(value) -> str:
    """정수 가격을 천 단위 구분기호가 있는 원화 문자열로 변환한다."""

    try:
        number = int(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{number:,}원"


def _setup_table(table, columns) -> None:
    """공통 테이블 표시 속성을 설정한다."""

    table.clear()
    table.setColumnCount(len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)

    header = table.horizontalHeader()
    header.setSectionResizeMode(QHeaderView.ResizeToContents)
    header.setStretchLastSection(False)


def setup_reg_table(table) -> None:
    """1차 매수 대기 테이블을 설정한다."""

    _setup_table(table, REG_COLUMNS)


def setup_trade_table(table) -> None:
    """매매 진행 테이블을 설정한다."""

    _setup_table(table, TRADE_COLUMNS)


def setup_summary_table(table) -> None:
    """매매 요약 테이블을 설정한다."""

    _setup_table(table, SUMMARY_COLUMNS)


def setup_watch_table(table) -> None:
    """특이 종목 테이블을 설정한다."""

    _setup_table(table, WATCH_COLUMNS)


def setup_main_window_ui(window) -> None:
    """메인 윈도우의 테이블과 출력 전용 위젯을 초기화한다."""

    setup_reg_table(window.tableWidget_reg)
    setup_trade_table(window.tableWidget_trade)
    if hasattr(window, "tableWidget_summary"):
        setup_summary_table(window.tableWidget_summary)
    if hasattr(window, "tableWidget_watch"):
        setup_watch_table(window.tableWidget_watch)

    if hasattr(window, "textEdit_summary"):
        window.textEdit_summary.setReadOnly(True)
    window.textEdit_reg_log.setReadOnly(True)
    window.textEdit_trade_log.setReadOnly(True)
