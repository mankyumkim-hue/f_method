"""키움 주문 연결 전에도 검증 가능한 순차 주문 큐."""

from collections import deque
from dataclasses import dataclass
import time
from typing import Callable, Deque, Optional

from PyQt5.QtCore import QObject, QTimer


@dataclass(frozen=True)
class BuyOrderRequest:
    code: str
    quantity: int
    decision_price: int
    decision_date: str


class SequentialBuyOrderQueue(QObject):
    """첫 주문은 즉시, 이후 주문은 지정 간격으로 순차 전송한다."""

    def __init__(
        self,
        *,
        interval_ms: int,
        sender: Callable[[BuyOrderRequest], bool],
        on_result: Optional[Callable[[BuyOrderRequest, bool], None]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.interval_ms = max(1, int(interval_ms))
        self.sender = sender
        self.on_result = on_result
        self._queue: Deque[BuyOrderRequest] = deque()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._send_next)
        self._sending = False
        self._last_sent_at = 0.0

    def enqueue(self, request: BuyOrderRequest) -> None:
        self._queue.append(request)
        if not self._sending:
            self._sending = True
            elapsed_ms = (time.monotonic() - self._last_sent_at) * 1000
            wait_ms = max(0, self.interval_ms - int(elapsed_ms))
            if self._last_sent_at == 0.0 or wait_ms == 0:
                self._send_next()
            else:
                self._timer.start(wait_ms)

    def clear(self) -> None:
        self._queue.clear()
        self._timer.stop()
        self._sending = False

    def pending_count(self) -> int:
        return len(self._queue)

    def _send_next(self) -> None:
        if not self._queue:
            self._sending = False
            return

        request = self._queue.popleft()
        ok = False
        try:
            ok = bool(self.sender(request))
        finally:
            self._last_sent_at = time.monotonic()
            if self.on_result is not None:
                self.on_result(request, ok)

        if self._queue:
            self._timer.start(self.interval_ms)
        else:
            self._sending = False
