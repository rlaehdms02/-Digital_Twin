"""모든 테스트 공통 설정.

터미널에 SAFEEXIT_ADMIN_TOKEN 이 설정돼 있어도 테스트는 토큰 없이 돌도록
관리자 토큰을 비워 둔다. (토큰 검사 테스트는 test_admin_token.py 에서 따로 켠다)
"""
import pytest

import app.main as main


@pytest.fixture(autouse=True)
def no_admin_token(monkeypatch):
    monkeypatch.setattr(main, "ADMIN_TOKEN", "")
