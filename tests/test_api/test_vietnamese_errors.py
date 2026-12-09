"""BUG-11: error messages the API sends to people are Vietnamese, like the rest of the UI."""

import ast
import re
from pathlib import Path

from tests.test_api.test_live import live  # noqa: F401  (fixture)
from tests.test_api.test_showroom_e2e import ROOT, new_customer

APP = Path(__file__).resolve().parents[2] / "backend" / "app"
VIETNAMESE = re.compile(r"[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]", re.IGNORECASE)


def test_customer_without_linked_profile_gets_vietnamese_404(live):  # noqa: F811
    client, auth, *_ = live
    unlinked = new_customer(client, "chua-lien-ket")
    response = client.get(f"{ROOT}/customer/me", headers=unlinked)
    assert response.status_code == 404
    assert response.json() == {"detail": "Tài khoản chưa được liên kết với hồ sơ khách hàng."}
    # Staff opening the customer endpoint get a Vietnamese 403.
    forbidden = client.get(f"{ROOT}/customer/me", headers=auth["a"])
    assert forbidden.status_code == 403
    assert forbidden.json() == {"detail": "Chức năng này chỉ dành cho tài khoản khách hàng."}


def test_auth_errors_are_vietnamese(live):  # noqa: F811
    client, *_ = live
    anonymous = client.get(f"{ROOT}/customer/me")
    assert anonymous.status_code == 401
    assert anonymous.json() == {"detail": "Vui lòng đăng nhập để tiếp tục."}
    wrong = client.post("/api/v1/auth/login", json={"username": "khong-ton-tai", "password": "Sai mật khẩu 2026!"})
    assert wrong.status_code == 401
    assert wrong.json() == {"detail": "Tên đăng nhập hoặc mật khẩu không đúng."}


def _literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(part.value for part in node.values if isinstance(part, ast.Constant))
    return None


def test_no_english_http_error_details_left_in_the_app():
    english = []
    for path in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", None)) == "HTTPException"):
                continue
            details = [kw.value for kw in node.keywords if kw.arg == "detail"] + node.args[1:2]
            for detail in details:
                text = _literal(detail)
                if text and re.search(r"[A-Za-z]{3}", text) and not VIETNAMESE.search(text):
                    english.append(f"{path.relative_to(APP)}:{node.lineno} {text!r}")
    assert english == []
