from __future__ import annotations

import sys
from copy import deepcopy
from pathlib import Path
from typing import Iterable

from PyQt5 import uic
from PyQt5.QtCore import QObject, QThread, Qt, QTimer, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import (
    QApplication,
    QDialog,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

import f_stock_search_logic as logic
from f_registration_settings import (
    load_buy_amount,
    save_buy_amount as save_shared_buy_amount,
)


BASE_DIR = Path(__file__).resolve().parent
UI_PATH = BASE_DIR / "F_STOCK_SEARCH.ui"


class StockSearchWorker(QObject):
    progress = pyqtSignal(int)
    log_message = pyqtSignal(str)
    succeeded = pyqtSignal(object, object)
    failed = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, current_dict: dict[str, dict[str, object]]) -> None:
        super().__init__()
        # The worker owns its copy. The GUI dictionary is replaced only after
        # the scan has completed, so the GUI and worker never mutate it together.
        self.working_dict = deepcopy(current_dict)

    @pyqtSlot()
    def run(self) -> None:
        try:
            result = logic.sync_reset_candidates(
                self.working_dict,
                logger=self.log_message.emit,
                progress_callback=self.progress.emit,
            )
            self.succeeded.emit(result, self.working_dict)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            self.finished.emit()


class FStockSearchDialog(QDialog):
    def __init__(self) -> None:
        super().__init__()
        uic.loadUi(str(UI_PATH), self)
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowSystemMenuHint
        )
        state = logic.load_state()
        self.dict1: dict[str, dict[str, object]] = state["dict1"]
        self.dict2: dict[str, dict[str, object]] = state["dict2"]
        self.today_codes: list[str] = list(state.get("today_codes", []))
        self.yesterday_codes: list[str] = list(state.get("yesterday_codes", []))
        self.last_search_trading_date = str(state.get("last_search_trading_date", ""))
        self._busy = False
        self._closing = False
        self._search_thread: QThread | None = None
        self._search_worker: StockSearchWorker | None = None
        self._dict1_sort_states: dict[str, tuple[str, bool]] = {}
        self._setup_tables()
        self._setup_search_progress()
        self._connect_signals()
        self._load_buy_amount()
        self.refresh_all_tables()

    def _setup_tables(self) -> None:
        self._setup_table(self.tableWidget_1, logic.DICT1_COLUMNS)
        self._setup_table(self.tableWidget_2, logic.DICT1_COLUMNS)
        self._setup_table(self.tableWidget_3, logic.DICT2_COLUMNS)
        if hasattr(self, "tableWidget_today"):
            self._setup_table(self.tableWidget_today, logic.DICT1_COLUMNS)
        if hasattr(self, "tableWidget_yesterday"):
            self._setup_table(self.tableWidget_yesterday, logic.DICT1_COLUMNS)

    @staticmethod
    def _setup_table(table: QTableWidget, columns: Iterable[str]) -> None:
        labels = list(columns)
        table.setColumnCount(len(labels))
        table.setHorizontalHeaderLabels(labels)
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSelectionMode(QTableWidget.SingleSelection)

    def _connect_signals(self) -> None:
        self.pushButton_SEARCH.clicked.connect(self.search_stocks)
        self.pushButton_SIMULATION.clicked.connect(self.run_simulations)
        self.pushButton_SAVE.clicked.connect(self.save_state)
        self.pushButton_END.clicked.connect(self.close)
        self.pushButton_cost.clicked.connect(self.save_buy_amount)
        if hasattr(self, "pushButton_add"):
            self.pushButton_add.clicked.connect(self.add_code_to_dict2)
        for table in (
            self.tableWidget_1,
            self.tableWidget_2,
            getattr(self, "tableWidget_today", None),
            getattr(self, "tableWidget_yesterday", None),
        ):
            if table is not None:
                table.horizontalHeader().sectionClicked.connect(
                    lambda section, target=table: self._on_dict1_header_clicked(
                        target, section
                    )
                )

    def _on_dict1_header_clicked(
        self,
        table: QTableWidget,
        section: int,
    ) -> None:
        if not 0 <= int(section) < len(logic.DICT1_COLUMNS):
            return
        column = logic.DICT1_COLUMNS[int(section)]
        if column not in {"등록 날짜", "종목명", "고점대비 하락률"}:
            return

        table_key = table.objectName()
        previous = self._dict1_sort_states.get(table_key)
        ascending = not previous[1] if previous and previous[0] == column else True
        self._dict1_sort_states[table_key] = (column, ascending)
        table.horizontalHeader().setSortIndicatorShown(True)
        table.horizontalHeader().setSortIndicator(
            int(section),
            Qt.AscendingOrder if ascending else Qt.DescendingOrder,
        )
        self.refresh_dict1_tables()

    def _sort_dict1_table_rows(
        self,
        table: QTableWidget,
        rows: list[dict[str, object]],
    ) -> list[dict[str, object]]:
        state = self._dict1_sort_states.get(table.objectName())
        if state is None:
            return rows
        column, ascending = state
        rows_with_value = []
        rows_without_value = []
        for row in rows:
            value = row.get(column, "")
            if value in ("", None):
                rows_without_value.append(row)
            else:
                rows_with_value.append(row)

        if column == "고점대비 하락률":
            value_getter = lambda row: (
                logic.to_float(row.get(column)),
                str(row.get("종목코드", "")),
            )
        else:
            value_getter = lambda row: (
                str(row.get(column, "")).casefold(),
                str(row.get("종목코드", "")),
            )
        rows_with_value.sort(key=value_getter, reverse=not ascending)
        return rows_with_value + rows_without_value

    def _load_buy_amount(self) -> None:
        amount = load_buy_amount()
        if amount > 0:
            self.lineEdit_cost.setText(f"{amount:,}")

    def save_buy_amount(self) -> None:
        text = self.lineEdit_cost.text().strip().replace(",", "")
        if not text.isdigit() or int(text) <= 0:
            QMessageBox.warning(
                self,
                "매수 금액 저장 실패",
                "매수 금액은 0보다 큰 정수로 입력해 주세요",
            )
            return
        try:
            save_shared_buy_amount(int(text))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "매수 금액 저장 실패", str(error))
            return
        amount = int(text)
        self.lineEdit_cost.setText(f"{amount:,}")
        self.log(f"매수 금액 저장 완료: {amount:,}원")

    def _setup_search_progress(self) -> None:
        self.searchProgressBar = QProgressBar(self)
        self.searchProgressBar.setGeometry(320, 790, 320, 23)
        self.searchProgressBar.setRange(0, 100)
        self.searchProgressBar.setValue(0)
        self.searchProgressBar.setFormat("탐색 대기")
        self.searchProgressBar.setAlignment(Qt.AlignCenter)

    def log(self, message: str) -> None:
        if self._closing:
            return
        self.textEdit_log.append(message)
        QApplication.processEvents()

    def closeEvent(self, event) -> None:
        if self._busy:
            event.ignore()
            QMessageBox.information(
                self,
                "작업 중",
                "종목탐색 또는 simulation이 진행 중입니다. 완료 후 종료해주세요.",
            )
            return
        self._closing = True
        event.accept()

    def search_stocks(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.searchProgressBar.setValue(0)
        self.searchProgressBar.setFormat("탐색 중 %p%")
        self.log("stocks_csv_adjusted 기준 종목탐색 시작")

        thread = QThread(self)
        worker = StockSearchWorker(self.dict1)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._update_search_progress)
        worker.log_message.connect(self.log)
        worker.succeeded.connect(self._on_search_succeeded)
        worker.failed.connect(self._on_search_failed)
        worker.finished.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        thread.finished.connect(self._on_search_thread_finished)
        thread.finished.connect(thread.deleteLater)
        self._search_thread = thread
        self._search_worker = worker
        thread.start()

    def _update_search_progress(self, percent: int) -> None:
        self.searchProgressBar.setValue(max(0, min(100, percent)))

    def _on_search_succeeded(
        self,
        result: logic.SyncResult,
        updated_dict: dict[str, dict[str, object]],
    ) -> None:
        try:
            self.dict1 = updated_dict
            self._prepare_search_buckets(result.latest_date)
            self.today_codes = logic.add_today_codes(self.today_codes, result.added_drop_codes)
            self.today_codes = logic.remove_codes(self.today_codes, result.removed_codes)
            self.yesterday_codes = logic.remove_codes(self.yesterday_codes, result.removed_codes)
            self._save_state_silently()
            self.refresh_all_tables()
            self.log(
                "탐색 완료 "
                f"(추가 {result.added_count} / 갱신 {result.updated_count} / "
                f"삭제 {result.removed_count})"
            )
            self.searchProgressBar.setValue(100)
            self.searchProgressBar.setFormat("탐색 완료 %p%")
        except Exception as exc:
            self._on_search_failed(str(exc))

    def _on_search_failed(self, message: str) -> None:
        self.searchProgressBar.setFormat("탐색 실패")
        self.log(f"[탐색 실패] {message}")

    def _on_search_thread_finished(self) -> None:
        self._search_worker = None
        self._search_thread = None
        self._set_busy(False)

    def run_simulations(self) -> None:
        self._set_busy(True)
        try:
            self.log("simulation 중")
            changed = logic.simulate_missing_rows(self.dict2, logger=self.log)
            self._save_state_silently()
            self.refresh_simulation_table()
            self.log(f"simulation 완료 ({changed}건)")
        finally:
            self._set_busy(False)

    def rerun_simulation(self, code: str) -> None:
        self._set_busy(True)
        try:
            if logic.rerun_simulation_row(code, self.dict2):
                self._save_state_silently()
                self.refresh_simulation_table()
                self.log(f"다시 simulation 완료 {code}")
        finally:
            self._set_busy(False)

    def save_state(self) -> None:
        self._save_state_silently()
        self.log("저장 완료")

    def _save_state_silently(self) -> None:
        logic.update_dict2_market_fields(self.dict1, self.dict2)
        logic.save_state(
            self.dict1,
            self.dict2,
            today_codes=self.today_codes,
            yesterday_codes=self.yesterday_codes,
            last_search_trading_date=self.last_search_trading_date,
        )

    def _prepare_search_buckets(self, current_date: str | None = None) -> None:
        current_date = current_date or logic.target_data_date().isoformat()
        (
            self.today_codes,
            self.yesterday_codes,
            self.last_search_trading_date,
        ) = logic.prepare_search_code_buckets(
            today_codes=self.today_codes,
            yesterday_codes=self.yesterday_codes,
            last_search_trading_date=self.last_search_trading_date,
            current_trading_date=current_date,
        )
        self.today_codes = logic.filtered_drop_codes(self.dict1, self.today_codes)
        self.yesterday_codes = logic.filtered_drop_codes(self.dict1, self.yesterday_codes)

    def add_code_to_dict2(self) -> None:
        code = logic.normalize_code(self.lineEdit.text())
        if not code:
            return
        row = logic.make_dict2_row_from_code(code)
        if row is None:
            self.log(f"[등록 실패] CSV 없음: {code}")
            return
        self.dict2.setdefault(code, row)
        if code in self.dict1:
            self.dict1[code]["이동됨"] = True
        self._save_state_silently()
        self.refresh_all_tables()
        self.log(f"등록 완료 {code}")

    def delete_dict1_row(self, code: str) -> None:
        code = logic.normalize_code(code)
        self.dict1.pop(code, None)
        self.today_codes = [item for item in self.today_codes if item != code]
        self.yesterday_codes = [item for item in self.yesterday_codes if item != code]
        self._save_state_silently()
        self.refresh_all_tables()

    def delete_dict2_row(self, code: str) -> None:
        code = logic.normalize_code(code)
        self.dict2.pop(code, None)
        if code in self.dict1:
            self.dict1[code]["이동됨"] = False
        self._save_state_silently()
        self.refresh_all_tables()

    def toggle_dict2_checked(self, code: str) -> None:
        code = logic.normalize_code(code)
        row = self.dict2.get(code)
        if row is None:
            return
        row["확인됨"] = not bool(row.get("확인됨", False))
        self._save_state_silently()
        self.refresh_simulation_table()

    def register_in_f_method(self, code: str) -> None:
        code = logic.normalize_code(code)
        row = self.dict2.get(code)
        if row is None:
            return
        if not logic.simulation_row_complete(row):
            QMessageBox.information(
                self,
                "종목 등록",
                "simulation 시행해 주세요",
            )
            return
        try:
            stock = logic.register_row_in_f_method(row, load_buy_amount())
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "종목 등록 실패", str(error))
            self.log(f"[f_method 등록 실패] {code}: {error}")
            return
        QMessageBox.information(
            self,
            "종목 등록",
            f"{code} {stock.get('종목명', '')} 등록 완료\n"
            f"매매안 {stock.get('매매안', '')} / "
            f"기준가 {int(stock.get('기준가', 0)):,}원 / "
            f"매수금액 {int(stock.get('매수금액', 0)):,}원",
        )
        self.log(
            f"[f_method 등록 완료] {code} / 매매안 {stock.get('매매안', '')} / "
            f"B.H {float(stock.get('B.H', 0)):g} / "
            f"기준가 {int(stock.get('기준가', 0)):,}원"
        )

    def move_to_dict2(self, code: str) -> None:
        if logic.move_to_dict2(code, self.dict1, self.dict2):
            self._save_state_silently()
            self.refresh_all_tables()

    def refresh_all_tables(self) -> None:
        self.refresh_dict1_tables()
        self.refresh_simulation_table()

    def refresh_dict1_tables(self) -> None:
        self._fill_dict1_table(
            self.tableWidget_1,
            self._sort_dict1_table_rows(
                self.tableWidget_1,
                logic.sorted_dict_rows(self.dict1),
            ),
        )
        self._fill_dict1_table(
            self.tableWidget_2,
            self._sort_dict1_table_rows(
                self.tableWidget_2,
                logic.filtered_drop_rows(self.dict1),
            ),
        )
        if hasattr(self, "tableWidget_today"):
            self._fill_dict1_table(
                self.tableWidget_today,
                self._sort_dict1_table_rows(
                    self.tableWidget_today,
                    logic.rows_by_codes(
                        self.dict1,
                        logic.filtered_drop_codes(self.dict1, self.today_codes),
                    ),
                ),
            )
        if hasattr(self, "tableWidget_yesterday"):
            self._fill_dict1_table(
                self.tableWidget_yesterday,
                self._sort_dict1_table_rows(
                    self.tableWidget_yesterday,
                    logic.rows_by_codes(
                        self.dict1,
                        logic.filtered_drop_codes(self.dict1, self.yesterday_codes),
                    ),
                ),
            )

    def refresh_simulation_table(self) -> None:
        logic.update_dict2_market_fields(self.dict1, self.dict2)
        rows = logic.sorted_dict_rows(self.dict2)
        table = self.tableWidget_3
        self._clear_table_contents(table)
        table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            code = str(row.get("종목코드", ""))
            best, worst = logic.best_worst_plan_names(row)
            for column_index, column_name in enumerate(logic.DICT2_COLUMNS):
                if column_name == "다시":
                    button = QPushButton("다시")
                    button.clicked.connect(
                        lambda _checked=False, stock_code=code: self.rerun_simulation(stock_code)
                    )
                    table.setCellWidget(row_index, column_index, button)
                elif column_name == "삭제":
                    button = QPushButton("삭제")
                    button.clicked.connect(
                        lambda _checked=False, stock_code=code: self.delete_dict2_row(stock_code)
                    )
                    table.setCellWidget(row_index, column_index, button)
                elif column_name == "확인":
                    button = QPushButton("확인")
                    button.clicked.connect(
                        lambda _checked=False, stock_code=code: self.toggle_dict2_checked(stock_code)
                    )
                    table.setCellWidget(row_index, column_index, button)
                elif column_name == "등록":
                    button = QPushButton("등록")
                    button.clicked.connect(
                        lambda _checked=False, stock_code=code: self.register_in_f_method(stock_code)
                    )
                    table.setCellWidget(row_index, column_index, button)
                else:
                    item = self._make_item(row.get(column_name, ""))
                    if column_name == "종목명" and bool(row.get("확인됨", False)):
                        item.setForeground(QColor("green"))
                    elif column_name in best:
                        item.setForeground(QColor("red"))
                    elif column_name in worst:
                        item.setForeground(QColor("blue"))
                    table.setItem(row_index, column_index, item)
        table.resizeColumnsToContents()

    def _fill_dict1_table(self, table: QTableWidget, rows: list[dict[str, object]]) -> None:
        self._clear_table_contents(table)
        table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            code = str(row.get("종목코드", ""))
            moved = bool(row.get("이동됨", False)) or code in self.dict2
            for column_index, column_name in enumerate(logic.DICT1_COLUMNS):
                if column_name == "삭제":
                    button = QPushButton("삭제")
                    button.clicked.connect(
                        lambda _checked=False, stock_code=code: self.delete_dict1_row(stock_code)
                    )
                    table.setCellWidget(row_index, column_index, button)
                elif column_name == "이동":
                    button = QPushButton("이동")
                    button.clicked.connect(
                        lambda _checked=False, stock_code=code: self.move_to_dict2(stock_code)
                    )
                    table.setCellWidget(row_index, column_index, button)
                else:
                    item = self._make_item(row.get(column_name, ""))
                    if column_name == "종목명" and moved:
                        item.setForeground(QColor("red"))
                    table.setItem(row_index, column_index, item)
        table.resizeColumnsToContents()

    @staticmethod
    def _clear_table_contents(table: QTableWidget) -> None:
        for row in range(table.rowCount()):
            for column in range(table.columnCount()):
                if table.cellWidget(row, column) is not None:
                    table.removeCellWidget(row, column)
        table.clearContents()

    @staticmethod
    def _make_item(value: object) -> QTableWidgetItem:
        if isinstance(value, int):
            text = f"{value:,}"
        elif isinstance(value, float):
            text = f"{value:.2f}"
        else:
            text = str(value)
        item = QTableWidgetItem(text)
        item.setTextAlignment(Qt.AlignCenter)
        return item

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        for button in (
            self.pushButton_SEARCH,
            self.pushButton_SIMULATION,
            self.pushButton_SAVE,
            self.pushButton_END,
        ):
            button.setEnabled(not busy)
        for table in (
            self.tableWidget_1,
            self.tableWidget_2,
            self.tableWidget_3,
            getattr(self, "tableWidget_today", None),
            getattr(self, "tableWidget_yesterday", None),
        ):
            if table is not None:
                table.setEnabled(not busy)


def main() -> int:
    auto_search = "--auto-search" in sys.argv
    app = QApplication(sys.argv)
    dialog = FStockSearchDialog()
    dialog.show()
    if auto_search:
        QTimer.singleShot(1000, dialog.search_stocks)
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
