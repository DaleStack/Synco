import pytest
from types import SimpleNamespace
from fastapi import HTTPException
from core.security import (
    hash_password,
    verify_password,
    get_current_user,
    get_current_staff,
    get_current_admin,
)


def test_password_hashing_and_verification():
    hashed = hash_password("my-secret-pass")
    assert hashed != "my-secret-pass"
    assert verify_password("my-secret-pass", hashed) is True
    assert verify_password("wrong-pass", hashed) is False


def test_get_current_user_valid_and_invalid(db_session, seed_base_data):
    req_ok = SimpleNamespace(session={"user_id": 1})
    user = get_current_user(req_ok, db_session)
    assert user.username == "admin"

    req_empty = SimpleNamespace(session={})
    with pytest.raises(HTTPException) as exc:
        get_current_user(req_empty, db_session)
    assert exc.value.status_code == 401

    req_deleted = SimpleNamespace(session={"user_id": 999})
    with pytest.raises(HTTPException) as exc:
        get_current_user(req_deleted, db_session)
    assert exc.value.status_code == 401
    assert req_deleted.session == {}


def test_rbac_role_checks(seed_base_data):
    admin = seed_base_data["admin"]
    staff = seed_base_data["staff"]

    assert get_current_staff(staff) == staff
    assert get_current_staff(admin) == admin
    assert get_current_admin(admin) == admin

    with pytest.raises(HTTPException) as exc:
        get_current_admin(staff)
    assert exc.value.status_code == 403