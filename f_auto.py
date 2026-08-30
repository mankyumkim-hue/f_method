from __future__ import annotations

import json
import ctypes
import os
import socket
import subprocess
import time
import urllib.request
from ctypes import wintypes
from datetime import datetime, time as dt_time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PYTHON_EXE = os.environ.get(
    "F_METHOD_PYTHON_EXE",
    r"C:\Users\mmlov\anaconda3\envs\kiwoom_32\python.exe",
)
F_METHOD_PY = BASE_DIR / "f_method.py"
MAKE_KIWOOM_ALL_DATA_PY = BASE_DIR.parent / "data" / "make_kiwoom_all_data.py"
F_STOCK_SEARCH_PY = BASE_DIR / "f_stock_search" / "f_stock_search.py"
RESTART_REQUEST_PATH = BASE_DIR / "f_method_restart_request.json"
COMMUNICATION_RESTART_EXIT_CODE = 106
MARKET_MONITOR_END = dt_time(15, 41, 0)
RESTART_WINDOW_SECONDS = 10 * 60
MAX_RESTARTS_IN_WINDOW = 3
NETWORK_STABLE_SUCCESSES = 3
NETWORK_RECHECK_SECONDS = 5
POPUP_EXIT_TIMEOUT_SECONDS = 10
AUTO_LOG_DIR = BASE_DIR / "logs"
SLACK_WEBHOOK_URL = os.environ.get("F_METHOD_SLACK_WEBHOOK_URL", "").strip()

COMMUNICATION_POPUP_KEYWORDS = (
    "통신 연결이 종료", "통신연결이 종료", "통신이 종료", "통신 종료",
    "서버와의 연결", "연결이 끊", "접속이 종료", "통신 단절",
)
PROTECTED_POPUP_KEYWORDS = (
    "주문", "비밀번호", "인증서", "공동인증", "로그인", "계좌비밀번호",
)


def is_weekday(target: datetime) -> bool:
    return target.weekday() < 5


def send_slack(message: str) -> None:
    if not SLACK_WEBHOOK_URL:
        return
    try:
        payload = json.dumps({"text": message}).encode("utf-8")
        request = urllib.request.Request(
            SLACK_WEBHOOK_URL, data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            response.read()
    except Exception:
        pass


def write_auto_log(message: str) -> None:
    try:
        AUTO_LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_path = AUTO_LOG_DIR / f"f_auto_{datetime.now():%Y%m%d}.log"
        with log_path.open("a", encoding="utf-8") as stream:
            stream.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {message}\n")
    except OSError:
        pass


def is_vscode_running() -> bool:
    try:
        output = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process -Filter \"name='Code.exe'\" | Measure-Object | Select-Object -ExpandProperty Count"],
            text=True, timeout=20,
        )
        return int(output.strip() or "0") > 0
    except Exception:
        return False


def run_command(command: list[str], *, cwd: str | None = None) -> subprocess.Popen:
    return subprocess.Popen(command, cwd=cwd, shell=False)


def run_f_method() -> subprocess.Popen:
    return run_command([PYTHON_EXE, str(F_METHOD_PY), "--auto-start"], cwd=str(BASE_DIR))


def is_python_process_running(script_name: str) -> bool:
    command = [
        "powershell", "-NoProfile", "-Command",
        (f"$processes = Get-CimInstance Win32_Process -Filter \"name='python.exe'\"; "
         f"$count = @($processes | Where-Object {{ $_.CommandLine -like '*{script_name}*' }}).Count; "
         "Write-Output $count"),
    ]
    try:
        output = subprocess.check_output(command, text=True, timeout=20)
        return int(output.strip() or "0") > 0
    except Exception:
        return False


def get_python_process_id(script_name: str) -> int | None:
    command = [
        "powershell", "-NoProfile", "-Command",
        (f"$processes = Get-CimInstance Win32_Process -Filter \"name='python.exe'\"; "
         f"$processes | Where-Object {{ $_.CommandLine -like '*{script_name}*' }} | "
         "Select-Object -First 1 -ExpandProperty ProcessId"),
    ]
    try:
        output = subprocess.check_output(command, text=True, timeout=20).strip()
        return int(output) if output else None
    except Exception:
        return None


def stop_python_script(script_name: str) -> None:
    command = [
        "powershell", "-NoProfile", "-Command",
        (f"$processes = Get-CimInstance Win32_Process -Filter \"name='python.exe'\"; "
         f"$processes | Where-Object {{ $_.CommandLine -like '*{script_name}*' }} | "
         "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"),
    ]
    try:
        subprocess.check_output(command, text=True, timeout=20)
    except Exception:
        pass


def terminate_process(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    try:
        process.terminate()
        process.wait(timeout=10)
    except Exception:
        try:
            process.kill()
        except Exception:
            pass


def wait_until(target: dt_time, *, now: datetime | None = None) -> None:
    del now
    while datetime.now().time() < target:
        time.sleep(1)


def clear_restart_request() -> None:
    try:
        RESTART_REQUEST_PATH.unlink(missing_ok=True)
    except Exception:
        pass


def read_restart_request() -> dict | None:
    try:
        value = json.loads(RESTART_REQUEST_PATH.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def write_restart_request(reason: str, *, error_code: int = -106) -> None:
    request = {
        "reason": reason,
        "error_code": error_code,
        "requested_at": datetime.now().isoformat(timespec="seconds"),
        "supervisor_pid": os.getpid(),
    }
    temporary_path = RESTART_REQUEST_PATH.with_suffix(".tmp")
    try:
        temporary_path.write_text(
            json.dumps(request, ensure_ascii=False, indent=2), encoding="utf-8",
        )
        temporary_path.replace(RESTART_REQUEST_PATH)
    except OSError as error:
        write_auto_log(f"재시작 요청 저장 실패: {error}")


def terminate_process_id(process_id: int) -> None:
    try:
        subprocess.run(
            ["taskkill", "/PID", str(process_id), "/T", "/F"],
            check=False, capture_output=True, timeout=15,
        )
    except Exception as error:
        write_auto_log(f"프로세스 강제 종료 실패 / PID={process_id}: {error}")


def _get_window_text(user32, window_handle: int) -> str:
    length = user32.GetWindowTextLengthW(window_handle)
    buffer = ctypes.create_unicode_buffer(max(length + 1, 2))
    user32.GetWindowTextW(window_handle, buffer, len(buffer))
    return buffer.value.strip()


def find_and_close_communication_popup(process_id: int | None) -> dict | None:
    """Close only a communication-loss dialog owned by the monitored process."""

    if os.name != "nt" or not process_id:
        return None
    user32 = ctypes.windll.user32
    windows: list[int] = []
    enum_callback_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HWND, wintypes.LPARAM,
    )

    @enum_callback_type
    def collect_window(window_handle, _lparam):
        owner_pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(window_handle, ctypes.byref(owner_pid))
        if owner_pid.value == process_id and user32.IsWindowVisible(window_handle):
            windows.append(window_handle)
        return True

    user32.EnumWindows(collect_window, 0)
    for window_handle in windows:
        class_buffer = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(window_handle, class_buffer, len(class_buffer))
        if class_buffer.value != "#32770":
            continue

        child_handles: list[int] = []

        @enum_callback_type
        def collect_child(child_handle, _lparam):
            child_handles.append(child_handle)
            return True

        user32.EnumChildWindows(window_handle, collect_child, 0)
        title = _get_window_text(user32, window_handle)
        child_texts = [_get_window_text(user32, child) for child in child_handles]
        combined_text = " ".join([title, *child_texts]).strip()
        if not any(keyword in combined_text for keyword in COMMUNICATION_POPUP_KEYWORDS):
            continue
        if any(keyword in combined_text for keyword in PROTECTED_POPUP_KEYWORDS):
            continue

        clicked = False
        for child_handle, child_text in zip(child_handles, child_texts):
            child_class = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(child_handle, child_class, len(child_class))
            if child_class.value.lower() == "button" and child_text in ("확인", "OK", "&OK"):
                user32.PostMessageW(child_handle, 0x00F5, 0, 0)  # BM_CLICK
                clicked = True
                break
        if not clicked:
            user32.PostMessageW(window_handle, 0x0010, 0, 0)  # WM_CLOSE

        return {
            "handle": int(window_handle),
            "title": title,
            "message": combined_text,
            "action": "확인 버튼 자동 클릭" if clicked else "통신 팝업 자동 닫기",
        }
    return None


def network_is_available() -> bool:
    for host, port in (("www.kiwoom.com", 443), ("1.1.1.1", 443)):
        try:
            with socket.create_connection((host, port), timeout=3):
                return True
        except OSError:
            continue
    return False


def wait_for_stable_network(end_time: dt_time) -> bool:
    successes = 0
    while datetime.now().time() < end_time:
        if network_is_available():
            successes += 1
            if successes >= NETWORK_STABLE_SUCCESSES:
                return True
        else:
            successes = 0
        time.sleep(NETWORK_RECHECK_SECONDS)
    return False


def monitor_and_restart_f_method(
    process: subprocess.Popen | None, *, end_time: dt_time = MARKET_MONITOR_END,
) -> subprocess.Popen | None:
    restart_history: list[float] = []
    monitoring_existing_process = process is None
    monitored_pid = get_python_process_id("f_method.py") if process is None else process.pid
    popup_handled_at: float | None = None

    while datetime.now().time() < end_time:
        if popup_handled_at is None:
            popup = find_and_close_communication_popup(monitored_pid)
            if popup:
                popup_handled_at = time.monotonic()
                popup_message = (
                    f"키움 통신 종료 팝업 자동 처리 / PID={monitored_pid} / "
                    f"제목={popup['title']!r} / 내용={popup['message']!r} / "
                    f"처리={popup['action']}"
                )
                print(popup_message)
                write_auto_log(popup_message)
                send_slack(popup_message)

        if monitoring_existing_process:
            process_stopped = not is_python_process_running("f_method.py")
            exit_code = None
        else:
            exit_code = process.poll() if process is not None else None
            process_stopped = exit_code is not None

        if not process_stopped:
            if (
                popup_handled_at is not None
                and time.monotonic() - popup_handled_at >= POPUP_EXIT_TIMEOUT_SECONDS
                and monitored_pid is not None
            ):
                message = (
                    "통신 팝업 처리 후에도 f_method.py가 종료되지 않아 "
                    f"해당 프로세스만 강제 종료합니다. PID={monitored_pid}"
                )
                print(message)
                write_auto_log(message)
                send_slack(message)
                write_restart_request("kiwoom_communication_loss")
                terminate_process_id(monitored_pid)
            time.sleep(2)
            continue

        request = read_restart_request()
        communication_exit = exit_code == COMMUNICATION_RESTART_EXIT_CODE
        communication_request = bool(
            request and request.get("reason") == "kiwoom_communication_loss"
        )
        if not communication_exit and not communication_request:
            send_slack(f"f_method.py가 예기치 않게 종료되었습니다. 종료 코드: {exit_code}")
            return process

        now_monotonic = time.monotonic()
        restart_history = [
            started_at for started_at in restart_history
            if now_monotonic - started_at < RESTART_WINDOW_SECONDS
        ]
        if len(restart_history) >= MAX_RESTARTS_IN_WINDOW:
            message = "키움 통신 종료가 10분 안에 3회 발생하여 자동 재시작을 중단합니다."
            print(message)
            send_slack(message)
            return process

        error_code = request.get("error_code") if request else exit_code
        print(f"키움 통신 종료({error_code}) 감지. 네트워크 안정화를 기다립니다.")
        send_slack(f"키움 통신 종료({error_code}) 감지. 안전 재시작을 준비합니다.")
        if not wait_for_stable_network(end_time):
            send_slack("장중 종료 시각까지 네트워크가 안정되지 않아 재시작하지 못했습니다.")
            return process

        clear_restart_request()
        process = run_f_method()
        monitoring_existing_process = False
        monitored_pid = process.pid
        popup_handled_at = None
        restart_history.append(time.monotonic())
        print(f"f_method.py 재시작 완료 (최근 10분 {len(restart_history)}회)")
        send_slack("f_method.py를 다시 실행했습니다. 키움 로그인 및 계좌 복구를 시작합니다.")
        time.sleep(2)

    return process


def main() -> None:
    now = datetime.now()
    if not is_weekday(now):
        print("주말이므로 자동 실행을 건너뜁니다.")
        return

    target_time = dt_time(8, 30, 0)
    if now.time() < target_time:
        wait_until(target_time, now=now)

    if not is_vscode_running():
        send_slack("VS Code를 실행해 주세요.")
        print("VS Code가 실행 중이지 않습니다. 중단합니다.")
        return

    clear_restart_request()
    if is_python_process_running("f_method.py"):
        print("f_method.py가 이미 실행 중입니다. 기존 프로세스를 감시합니다.")
        f_method_proc = None
    else:
        print("f_method.py 실행")
        f_method_proc = run_f_method()

    print("감시 시작")
    send_slack("감시 시작")
    f_method_proc = monitor_and_restart_f_method(f_method_proc)

    print("f_method 종료")
    send_slack("감시 종료")
    terminate_process(f_method_proc)
    stop_python_script("f_method.py")

    wait_until(dt_time(17, 1, 0))
    print("make_kiwoom_all_data.py 실행")
    send_slack("종목 데이터 갱신 중")
    make_data_proc = run_command(
        [PYTHON_EXE, str(MAKE_KIWOOM_ALL_DATA_PY)], cwd=str(BASE_DIR.parent / "data"),
    )

    elapsed = 0
    while elapsed < 90 * 60:
        if make_data_proc.poll() is not None:
            break
        time.sleep(30)
        elapsed += 30

    print("업데이트 완료 후 1분 대기")
    time.sleep(60)
    print("f_stock_search 실행")
    send_slack("후보 종목 검색 중")
    run_command(
        [PYTHON_EXE, str(F_STOCK_SEARCH_PY), "--auto-search"],
        cwd=str(BASE_DIR / "f_stock_search"),
    )


if __name__ == "__main__":
    main()
