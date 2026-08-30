"""종목 상태 생성과 가격 호가 보정."""

import math
from typing import Any, Dict


WAITING = "매수대기"
BUY_QUEUED = "매수주문대기"
BUY_SENT = "매수주문전송"
BUY_ACCEPTED = "매수주문접수"
PARTIALLY_FILLED = "부분체결"
HOLDING = "보유중"
BUY_FAILED = "매수주문실패"
COMPLETED_WATCH = "매매완료"


def get_krx_tick_size(price: int) -> int:
    """일반 주식의 가격대별 호가 단위를 반환한다."""

    if price < 2_000:
        return 1
    if price < 5_000:
        return 5
    if price < 20_000:
        return 10
    if price < 50_000:
        return 50
    if price < 200_000:
        return 100
    if price < 500_000:
        return 500
    return 1_000


def floor_to_krx_tick(price: int) -> int:
    """가격을 해당 가격대의 호가 단위로 내림한다."""

    if price <= 0:
        return 0
    tick_size = get_krx_tick_size(price)
    return int(math.floor(price / tick_size) * tick_size)


def ceil_to_krx_tick(price: int) -> int:
    """가격을 해당 가격대의 호가 단위로 올림한다."""

    if price <= 0:
        return 0
    tick_size = get_krx_tick_size(price)
    return int(math.ceil(price / tick_size) * tick_size)


def create_stock(
    *,
    code: str,
    name: str,
    round_number: int,
    buy_amount: int,
    reference_price: int,
    current_price: int,
    price_date: str,
    sell_method: str = "원안",
    break_high: float = 0.5,
) -> Dict[str, Any]:
    """신규 감시 종목 dict를 생성한다."""

    return {
        "종목코드": code,
        "종목명": name,
        "B.H": float(break_high),
        "매매안": sell_method,
        "매도방법": sell_method,
        "매수차수": 1,
        "매도차수": round_number,
        "보유수량": 0,
        "매수수량": 0,
        "주문가능수량": 0,
        "매수금액": buy_amount,
        "기준가": reference_price,
        "현재가": current_price,
        "저점": 0,
        "저점후보": 0,
        "마지막매도일": "",
        "리셋최저가": 0,
        "리셋최저가일": "",
        "최초매수일": "",
        "최근추가매수일": "",
        "저점갱신시작일": "",
        "저점갱신종료일": "",
        "저점갱신중": False,
        "시가": 0,
        "종가예상체결가": 0,
        "일중저가": 0,
        "일중고가": 0,
        "평균매수가": 0,
        "매수가": [0, 0, 0, 0, 0],
        "매수차수수량": [0, 0, 0, 0, 0],
        "매수차수금액": [0, 0, 0, 0, 0],
        "매도가": [0, 0, 0, 0, 0],
        "매수체결표시": [False, False, False, False, False],
        "매도체결표시": [False, False, False, False, False],
        "이평매도체결표시": {
            "20일": False,
            "60일": False,
            "120일": False,
        },
        "1회매도수량": 0,
        "매도주문수량": [0, 0, 0, 0, 0],
        "활성매도계획": [],
        "활성매도계획생성일": "",
        "활성매도계획순번": 0,
        "미체결매도주문": [],
        "지정가매도후보": [],
        "손절매도후보": [],
        "활성손절항목": "",
        "활성손절가": 0,
        "손절감시상태": "정상",
        "평균손절가": 0,
        "평균손절취소후매도대기": False,
        "평균손절시장가주문대기": False,
        "취소대기매도후보": {},
        "현재지정가매도후보": {},
        "매도주문취소확인대기": False,
        "손절시장가주문대기": False,
        "매도수량계산일": "",
        "활성매도주문번호": "",
        "활성매도주문항목": "",
        "활성매도주문수량": 0,
        "활성매도주문가격": 0,
        "활성매도주문종류": "",
        "취소요청주문번호": "",
        "체결누적수량": {},
        "20일": 0,
        "60일": 0,
        "120일": 0,
        "전일종가": 0,
        "상한가": 0,
        "하한가": 0,
        "가격제한기준일": "",
        "상한가시가매도대기": False,
        "상한가시가매도해제": False,
        "watch등록": False,
        "watch고가": 0,
        "watch특징": "",
        "매매완료일": "",
        "매도차수6일": "",
        "완료이관대기": False,
        "일봉종가": [],
        "과거종가": [],
        "매매상태": WAITING,
        "감시중지": False,
        "가격기준일": price_date,
        "가격출처": "pykrx",
        "실시간기준일": "",
        "이평계산일": "",
        "매수판정일": "",
        "매수판정시간": "",
        "매수판정시가": 0,
        "매수판정가격": 0,
        "상한가매수실패대기": False,
        "상한가매수실패일": "",
        "상한가매수실패시가": 0,
        "상한가매수실패가격": 0,
        "상한가매수다음날요청일": "",
        "주문요청수량": 0,
        "매수주문번호": "",
        "주문오류": "",
        "복구확인필요": False,
        "복구오류": "",
    }


def normalize_stock(code: str, raw: Dict[str, Any]) -> Dict[str, Any]:
    """저장 파일에서 읽은 종목을 현재 데이터 형식으로 보정한다."""

    stock = create_stock(
        code=str(raw.get("종목코드", code)).zfill(6),
        name=str(raw.get("종목명", "")),
        round_number=int(raw.get("매도차수", raw.get("차수", 1))),
        buy_amount=int(raw.get("매수금액", 0)),
        reference_price=int(raw.get("기준가", 0)),
        current_price=int(raw.get("현재가", 0)),
        price_date=str(raw.get("가격기준일", "")),
    )
    stock.update(raw)
    stock["종목코드"] = str(stock["종목코드"]).zfill(6)
    try:
        stock["B.H"] = float(stock.get("B.H", 0.5))
    except (TypeError, ValueError):
        stock["B.H"] = 0.5
    trade_plan = str(
        stock.get("매매안") or stock.get("매도방법", "원안") or "원안"
    )
    stock["매매안"] = trade_plan
    stock["매도방법"] = trade_plan
    stock["매수차수"] = int(raw.get("매수차수", stock.get("매수차수", 1)))
    stock["매도차수"] = int(raw.get("매도차수", raw.get("차수", stock["매도차수"])))
    stock.pop("차수", None)
    stock["매수수량"] = int(stock["매수수량"])
    stock["보유수량"] = int(raw.get("보유수량", stock["매수수량"]))
    stock["주문가능수량"] = int(stock.get("주문가능수량", 0))
    stock["복구확인필요"] = bool(stock.get("복구확인필요", False))
    stock["복구오류"] = str(stock.get("복구오류", ""))
    stock["매수금액"] = int(stock["매수금액"])
    stock["기준가"] = int(stock["기준가"])
    stock["현재가"] = int(stock["현재가"])
    stock["저점"] = int(stock.get("저점", 0))
    stock["저점후보"] = int(stock.get("저점후보", 0))
    if stock["저점후보"] <= 0:
        stock["저점후보"] = stock["저점"]
    stock["마지막매도일"] = str(stock.get("마지막매도일", ""))
    stock["리셋최저가"] = int(stock.get("리셋최저가", 0))
    stock["리셋최저가일"] = str(stock.get("리셋최저가일", ""))
    stock["최초매수일"] = str(stock.get("최초매수일", ""))
    stock["최근추가매수일"] = str(stock.get("최근추가매수일", ""))
    stock["저점갱신시작일"] = str(stock.get("저점갱신시작일", ""))
    stock["저점갱신종료일"] = str(stock.get("저점갱신종료일", ""))
    stock["저점갱신중"] = bool(stock.get("저점갱신중", False))
    stock["시가"] = int(stock.get("시가", 0))
    stock["종가예상체결가"] = int(stock.get("종가예상체결가", 0))
    stock["일중저가"] = int(stock.get("일중저가", 0))
    stock["일중고가"] = int(stock.get("일중고가", 0))
    stock["평균매수가"] = int(stock.get("평균매수가", 0))
    stock["1회매도수량"] = int(stock.get("1회매도수량", 0))
    stock["20일"] = int(stock.get("20일", 0))
    stock["60일"] = int(stock.get("60일", 0))
    stock["120일"] = int(stock.get("120일", 0))
    stock["전일종가"] = int(stock.get("전일종가", 0))
    stock["상한가"] = int(stock.get("상한가", 0))
    stock["하한가"] = int(stock.get("하한가", 0))
    stock["가격제한기준일"] = str(stock.get("가격제한기준일", ""))
    stock["상한가시가매도대기"] = bool(stock.get("상한가시가매도대기", False))
    stock["상한가시가매도해제"] = bool(stock.get("상한가시가매도해제", False))
    stock["매매완료일"] = str(stock.get("매매완료일", ""))
    stock["매도차수6일"] = str(stock.get("매도차수6일", ""))
    stock["완료이관대기"] = bool(stock.get("완료이관대기", False))
    stock["활성매도계획생성일"] = str(stock.get("활성매도계획생성일", ""))
    stock["활성매도계획순번"] = int(stock.get("활성매도계획순번", 0))
    stock["활성손절항목"] = str(stock.get("활성손절항목", ""))
    stock["활성손절가"] = int(stock.get("활성손절가", 0))
    stock["손절감시상태"] = str(stock.get("손절감시상태", "정상"))
    stock["평균손절가"] = int(stock.get("평균손절가", 0))
    stock["평균손절취소후매도대기"] = bool(
        stock.get("평균손절취소후매도대기", False)
    )
    stock["평균손절시장가주문대기"] = bool(
        stock.get("평균손절시장가주문대기", False)
    )
    stock["매도주문취소확인대기"] = bool(
        stock.get("매도주문취소확인대기", False)
    )
    stock["손절시장가주문대기"] = bool(stock.get("손절시장가주문대기", False))
    stock["매도수량계산일"] = str(stock.get("매도수량계산일", ""))
    stock["활성매도주문번호"] = str(stock.get("활성매도주문번호", ""))
    stock["활성매도주문항목"] = str(stock.get("활성매도주문항목", ""))
    stock["활성매도주문수량"] = int(stock.get("활성매도주문수량", 0))
    stock["활성매도주문가격"] = int(stock.get("활성매도주문가격", 0))
    stock["활성매도주문종류"] = str(stock.get("활성매도주문종류", ""))
    stock["취소요청주문번호"] = str(stock.get("취소요청주문번호", ""))
    stock["체결누적수량"] = dict(stock.get("체결누적수량", {}))
    stock["watch등록"] = bool(stock.get("watch등록", False))
    stock["watch고가"] = int(stock.get("watch고가", 0))
    stock["watch특징"] = str(stock.get("watch특징", ""))
    daily_closes = []
    for row in stock.get("일봉종가", []):
        if not isinstance(row, dict):
            continue
        date_text = str(row.get("날짜", ""))
        close_price = int(row.get("종가", 0))
        if date_text and close_price > 0:
            daily_closes.append({"날짜": date_text, "종가": close_price})
    daily_closes.sort(key=lambda item: item["날짜"])
    stock["일봉종가"] = daily_closes[-160:]
    stock["주문요청수량"] = int(stock.get("주문요청수량", 0))
    stock["매수판정시가"] = int(stock.get("매수판정시가", 0))
    stock["매수판정가격"] = int(stock.get("매수판정가격", 0))
    stock["상한가매수실패대기"] = bool(stock.get("상한가매수실패대기", False))
    stock["상한가매수실패일"] = str(stock.get("상한가매수실패일", ""))
    stock["상한가매수실패시가"] = int(stock.get("상한가매수실패시가", 0))
    stock["상한가매수실패가격"] = int(stock.get("상한가매수실패가격", 0))
    stock["상한가매수다음날요청일"] = str(stock.get("상한가매수다음날요청일", ""))
    stock["감시중지"] = bool(stock["감시중지"])
    stock["과거종가"] = [
        int(value) for value in stock.get("과거종가", []) if int(value) > 0
    ][-119:]
    stock["매수가"] = [int(value) for value in stock.get("매수가", [])][:5]
    stock["매수차수수량"] = [
        int(value) for value in stock.get("매수차수수량", [])
    ][:5]
    stock["매수차수금액"] = [
        int(value) for value in stock.get("매수차수금액", [])
    ][:5]
    stock["매도가"] = [int(value) for value in stock.get("매도가", [])][:5]
    stock["매수가"] += [0] * (5 - len(stock["매수가"]))
    stock["매수차수수량"] += [0] * (5 - len(stock["매수차수수량"]))
    stock["매수차수금액"] += [0] * (5 - len(stock["매수차수금액"]))
    stock["매도가"] += [0] * (5 - len(stock["매도가"]))
    stock["매수체결표시"] = [
        bool(value) for value in stock.get("매수체결표시", [])
    ][:5]
    stock["매도체결표시"] = [
        bool(value) for value in stock.get("매도체결표시", [])
    ][:5]
    stock["매수체결표시"] += [False] * (5 - len(stock["매수체결표시"]))
    stock["매도체결표시"] += [False] * (5 - len(stock["매도체결표시"]))
    ma_sell_filled = stock.get("이평매도체결표시", {})
    if not isinstance(ma_sell_filled, dict):
        ma_sell_filled = {}
    stock["이평매도체결표시"] = {
        "20일": bool(ma_sell_filled.get("20일", False)),
        "60일": bool(ma_sell_filled.get("60일", False)),
        "120일": bool(ma_sell_filled.get("120일", False)),
    }
    stock["매도주문수량"] = [
        int(value) for value in stock.get("매도주문수량", [])
    ][:5]
    stock["매도주문수량"] += [0] * (5 - len(stock["매도주문수량"]))
    stock["활성매도계획"] = list(stock.get("활성매도계획", []))
    stock["미체결매도주문"] = list(stock.get("미체결매도주문", []))
    stock["지정가매도후보"] = list(stock.get("지정가매도후보", []))
    stock["손절매도후보"] = list(stock.get("손절매도후보", []))
    stock["취소대기매도후보"] = stock.get("취소대기매도후보", {})
    if not isinstance(stock["취소대기매도후보"], dict):
        stock["취소대기매도후보"] = {}
    stock["현재지정가매도후보"] = stock.get("현재지정가매도후보", {})
    if not isinstance(stock["현재지정가매도후보"], dict):
        stock["현재지정가매도후보"] = {}
    return stock
