"""F_method 테이블 컬럼 정의와 UI 초기화 함수."""

from enum import IntEnum

from PyQt5.QtWidgets import QAbstractItemView, QHeaderView


class RegColumn(IntEnum):
    """1차 매수 대기 테이블(tableWidget_reg)의 컬럼 위치."""

    NUMBER = 0
    CODE = 1
    NAME = 2
    BREAK_HIGH = 3
    SELL_METHOD = 4
    SELL_ROUND = 5
    BUY_AMOUNT = 6
    REFERENCE_PRICE = 7
    CURRENT_PRICE = 8
    EXPECTED_CLOSE_PRICE = 9
    DAY_20 = 10
    DAY_60 = 11
    DAY_120 = 12
    PREV_CLOSE = 13
    UPPER_LIMIT = 14
    LOWER_LIMIT = 15
    DELETE = 16
    PAUSE = 17


REG_COLUMNS = (
    "번호",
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

    NUMBER = 0
    DATE = 1
    CODE = 2
    NAME = 3
    BREAK_HIGH = 4
    SELL_METHOD = 5
    BUY_ROUND = 6
    SELL_ROUND = 7
    BUY_QUANTITY = 8
    BUY_AMOUNT = 9
    REFERENCE_PRICE = 10
    CURRENT_PRICE = 11
    EXPECTED_CLOSE_PRICE = 12
    LOW_PRICE = 13
    AVERAGE_BUY_PRICE = 14
    BUY_PRICE_1 = 15
    BUY_PRICE_2 = 16
    BUY_PRICE_3 = 17
    BUY_PRICE_4 = 18
    BUY_PRICE_5 = 19
    SELL_PRICE_1 = 20
    SELL_PRICE_2 = 21
    SELL_PRICE_3 = 22
    SELL_PRICE_4 = 23
    SELL_PRICE_5 = 24
    DAY_20 = 25
    DAY_60 = 26
    DAY_120 = 27
    PREV_CLOSE = 28
    UPPER_LIMIT = 29
    LOWER_LIMIT = 30
    DELETE = 31
    PAUSE = 32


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


class FinishColumn(IntEnum):
    """매매 완료 테이블(tableWidget_finish)의 컬럼 위치."""

    DATE = 0
    CODE = 1
    NAME = 2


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


FINISH_COLUMNS = (
    "날짜",
    "종목 코드",
    "종목명",
)


TRADE_COLUMNS = (
    "번호",
    "날짜",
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


def setup_finish_table(table) -> None:
    """매매 완료 종목 테이블을 설정한다."""

    _setup_table(table, FINISH_COLUMNS)


def setup_main_window_ui(window) -> None:
    """메인 윈도우의 테이블과 출력 전용 위젯을 초기화한다."""

    setup_reg_table(window.tableWidget_reg)
    setup_trade_table(window.tableWidget_trade)
    if hasattr(window, "tableWidget_summary"):
        setup_summary_table(window.tableWidget_summary)
    if hasattr(window, "tableWidget_watch"):
        setup_watch_table(window.tableWidget_watch)
    if hasattr(window, "tableWidget_finish"):
        setup_finish_table(window.tableWidget_finish)

    if hasattr(window, "textEdit_summary"):
        window.textEdit_summary.setReadOnly(True)
    window.textEdit_reg_log.setReadOnly(True)
    window.textEdit_trade_log.setReadOnly(True)
