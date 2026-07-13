"""F_method 공통 설정값."""

from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
UI_PATH = BASE_DIR / "F_method.ui"
STATE_PATH = BASE_DIR / "f_stocks.json"
SUMMARY_STATE_PATH = BASE_DIR / "f_trade_summary_state.json"
LOG_DIR = BASE_DIR / "logs"
SELL_RESULT_CSV_PATH = BASE_DIR / "종목별 매도 결과.csv"
DAILY_RESULT_CSV_PATH = BASE_DIR / "일일 매매 결과.csv"
COMPLETED_RESULT_CSV_PATH = BASE_DIR / "종목별 매매 완료 결과.csv"

MIN_ROUND = 1
MAX_ROUND = 5
PRICE_LOOKBACK_DAYS = 220

BUY_DECISION_TIME = "15:29:40"
ORDER_INTERVAL_MS = 400
DAILY_MA_UPDATE_START_TIME = "08:57:00"
DAILY_MA_UPDATE_END_TIME = "15:35:00"
DAILY_MA_REQUEST_INTERVAL_MS = 500
SUMMARY_EXPORT_TIME = "15:40:00"
