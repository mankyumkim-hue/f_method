# F Method

키움 OpenAPI+ 기반 자동매매, 종목 검색 및 시뮬레이션 도구입니다.

## 실행 환경

- Windows
- 키움 OpenAPI+가 설치된 32비트 Python 환경
- PyQt5 ActiveX 지원 환경

```powershell
python -m pip install -r requirements.txt
python f_method.py
```

자동 실행 관리자는 다음과 같이 실행합니다.

```powershell
python f_auto.py
```

Slack 알림을 사용하려면 `F_METHOD_SLACK_WEBHOOK_URL` 환경변수에 새 Webhook URL을 설정하세요.
개인 상태 JSON, 거래 결과, 로그 및 CSV 데이터는 저장소에 포함하지 않습니다.

> 실제 주문을 전송할 수 있는 프로그램입니다. 모의투자 환경에서 충분히 검증한 후 사용하세요.

