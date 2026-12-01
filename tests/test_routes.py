from datetime import datetime, timedelta
from unittest.mock import patch

from core.models import (
    ActivityLog,
    ChatMessage,
    ChatSession,
    Member,
    MemberStatus,
    Transaction,
)


# --- 1. Authentication & Redirects ---


def test_login_redirects_by_role_and_logout(client):
    # Invalid credentials stay on login page with error message
    bad = client.post(
        "/login",
        data={"username": "admin", "password": "wrongpassword"},
        follow_redirects=False,
    )
    assert bad.status_code == 200
    assert "Invalid username or password" in bad.text

    # Staff login -> /chat
    staff_res = client.post(
        "/login",
        data={"username": "staff", "password": "staff123"},
        follow_redirects=False,
    )
    assert staff_res.status_code == 303
    assert staff_res.headers["location"] == "/chat"

    # Logout clears session -> /login
    out = client.get("/logout", follow_redirects=False)
    assert out.status_code == 303
    assert out.headers["location"] == "/login"

    # Protected page now rejects unauthenticated request
    assert client.get("/chat", follow_redirects=False).status_code == 401

    # Admin login -> /admin/dashboard
    admin_res = client.post(
        "/login",
        data={"username": "admin", "password": "admin123"},
        follow_redirects=False,
    )
    assert admin_res.status_code == 303
    assert admin_res.headers["location"] == "/admin/dashboard"


# --- 2. Global Error Handler (HTML vs API JSON) ---


def test_global_error_handler_html_and_json(client):
    # Browser 404 -> monochrome Synco HTML page
    html_404 = client.get("/this-route-does-not-exist")
    assert html_404.status_code == 404
    assert "text/html" in html_404.headers["content-type"]
    assert "Synco" in html_404.text
    assert "/this-route-does-not-exist" in html_404.text

    # API 404 -> JSON payload
    api_404 = client.get("/api/does-not-exist")
    assert api_404.status_code == 404
    assert api_404.headers["content-type"].startswith("application/json")
    assert "detail" in api_404.json()


# --- 3. Page RBAC Enforcement ---


def test_page_rbac_blocks_staff_and_allows_admin(admin_client, staff_client):
    admin_only_pages = [
        "/admin/dashboard",
        "/admin/logs",
        "/settings/users",
        "/settings/subscriptions",
        "/settings/archives",
    ]
    for path in admin_only_pages:
        assert staff_client.get(path).status_code == 403
        assert admin_client.get(path).status_code == 200

    # Shared staff pages
    for path in ["/chat", "/members", "/settings/profile", "/settings/accessibility"]:
        assert staff_client.get(path).status_code == 200


# --- 4. HITL Admin Action Execution (api_admin.py) ---


def test_hitl_execute_action_rbac_approve_and_reject(
    db_session, admin_client, staff_client
):
    m1 = Member(
        name="Kei",
        status=MemberStatus.active,
        subscription_end_date=datetime.now() + timedelta(days=15),
    )
    m2 = Member(
        name="Toni",
        status=MemberStatus.active,
        subscription_end_date=datetime.now() + timedelta(days=15),
    )
    session = ChatSession(user_id=1, title="HITL Test")
    db_session.add_all([m1, m2, session])
    db_session.flush()

    msg = ChatMessage(
        session_id=session.id,
        role="assistant",
        content='<card>{"type": "confirmation", "action": "delete", "name": "Kei"}</card>',
    )
    db_session.add(msg)
    db_session.commit()

    # Staff cannot execute HITL actions
    denied = staff_client.post(
        "/api/admin/execute-action",
        json={"action": "delete", "target": "Kei", "decision": "approve"},
    )
    assert denied.status_code == 403

    # Admin approves archival (soft delete) & rewrites persisted card JSON
    approved = admin_client.post(
        "/api/admin/execute-action",
        json={
            "action": "delete",
            "target": "Kei",
            "decision": "approve",
            "session_id": session.id,
        },
    )
    assert approved.status_code == 200

    db_session.expire_all()
    assert db_session.get(Member, m1.id).status == MemberStatus.cancelled
    assert '"type": "confirmation_approved"' in db_session.get(ChatMessage, msg.id).content
    assert db_session.query(ActivityLog).filter_by(action="DELETE").count() == 1

    # Admin rejects action -> target member stays Active
    rejected = admin_client.post(
        "/api/admin/execute-action",
        json={"action": "suspend", "target": "Toni", "decision": "reject"},
    )
    assert rejected.status_code == 200
    db_session.expire_all()
    assert db_session.get(Member, m2.id).status == MemberStatus.active


# --- 5. Chat API, <card> Parsing & Session Isolation (api_chat.py) ---


def test_chat_send_card_parsing_and_session_management(
    db_session, admin_client, staff_client
):
    fake_reply = (
        "Done! Registered Eik.\n"
        '<card>```json\n{"name": "Eik", "plan": "Daily Pass", "status": "Expiring Soon"}\n```</card>'
    )

    with patch("routes.api_chat.process_chat_message", return_value=fake_reply):
        res = staff_client.post(
            "/api/chat",
            json={"message": "Register Eik for a Daily Pass right now please"},
        )

    assert res.status_code == 200
    body = res.json()
    session_id = body["session_id"]

    # Card stripped from response text and parsed cleanly into card_data
    assert "<card>" not in body["message"]
    assert len(body["card_data"]) == 1
    assert body["card_data"][0]["name"] == "Eik"
    assert body["title"].endswith("...")

    # Raw <card> text is still persisted in DB for reload rendering
    saved_assistant = (
        db_session.query(ChatMessage)
        .filter_by(session_id=session_id, role="assistant")
        .first()
    )
    assert "<card>" in saved_assistant.content

    # Pin & Rename work for owner
    pin_res = staff_client.patch(f"/api/chat/sessions/{session_id}/pin")
    assert pin_res.status_code == 200
    assert pin_res.json()["is_pinned"] is True

    rename_res = staff_client.patch(
        f"/api/chat/sessions/{session_id}/rename", json={"title": "Morning Check-ins"}
    )
    assert rename_res.status_code == 200
    assert rename_res.json()["title"] == "Morning Check-ins"

    # Empty title rejected
    assert (
        staff_client.patch(
            f"/api/chat/sessions/{session_id}/rename", json={"title": "   "}
        ).status_code
        == 400
    )

    # Cross-user isolation: Admin cannot pin or delete Staff's private session
    assert admin_client.patch(f"/api/chat/sessions/{session_id}/pin").status_code == 404
    assert admin_client.delete(f"/api/chat/sessions/{session_id}").status_code == 404

    # Owner deletes session -> messages cascade-delete
    del_res = staff_client.delete(f"/api/chat/sessions/{session_id}")
    assert del_res.status_code == 200
    db_session.expire_all()
    assert db_session.query(ChatMessage).filter_by(session_id=session_id).count() == 0


# --- 6. Members API, Smart Status & Soft-Delete RBAC (api_members.py) ---


def test_members_lifecycle_smart_status_and_archive_rbac(
    db_session, admin_client, staff_client
):
    # Staff registers Daily Pass -> smart status sets Expiring Soon
    r1 = staff_client.post(
        "/api/members", json={"name": "Lam", "tier": "Daily Pass"}
    )
    assert r1.status_code == 200

    # Duplicate active member rejected
    dup = staff_client.post(
        "/api/members", json={"name": "Lam", "tier": "Daily Pass"}
    )
    assert dup.status_code == 400

    db_session.expire_all()
    lam = db_session.query(Member).filter_by(name="Lam").first()
    assert lam.status == MemberStatus.expiring_soon

    # Staff cannot archive, view archives, or restore
    assert staff_client.delete(f"/api/members/{lam.id}").status_code == 403
    assert (
        staff_client.get("/api/members/list?status_filter=Archived").status_code == 403
    )
    assert staff_client.post(f"/api/members/{lam.id}/restore").status_code == 403

    # Admin archives (soft delete) -> hidden from normal list, visible in Archived
    assert admin_client.delete(f"/api/members/{lam.id}").status_code == 200
    assert admin_client.get("/api/members/list").json()["total"] == 0
    archived_list = admin_client.get("/api/members/list?status_filter=Archived").json()
    assert archived_list["total"] == 1
    assert archived_list["items"][0]["name"] == "Lam"

    # Admin restores -> status transitions to Expired so they can renew
    assert admin_client.post(f"/api/members/{lam.id}/restore").status_code == 200
    db_session.expire_all()
    assert db_session.get(Member, lam.id).status == MemberStatus.expired

    # CSV export includes headers and member row
    csv_res = staff_client.get("/api/members/export")
    assert csv_res.status_code == 200
    assert "ID,Name,Status,Expiration Date,Latest Tier" in csv_res.text
    assert "Lam" in csv_res.text


# --- 7. Financial Logs & System Config (api_system.py) ---


def test_financial_logs_and_system_config_rbac(db_session, admin_client, staff_client):
    d1 = datetime(2026, 11, 20, 10, 0, 0)
    d2 = datetime(2026, 11, 21, 14, 0, 0)

    db_session.add_all(
        [
            Transaction(tier_purchased="Daily Pass", amount=100.0, transaction_date=d1),
            Transaction(
                tier_purchased="30-Day Monthly", amount=1000.0, transaction_date=d1
            ),
            Transaction(tier_purchased="Daily Pass", amount=100.0, transaction_date=d2),
        ]
    )
    db_session.commit()

    # Staff blocked from all financial log and config endpoints
    assert staff_client.get("/api/logs?log_type=daily").status_code == 403
    assert staff_client.get("/api/logs/2026-11-20/summary").status_code == 403
    assert staff_client.get("/api/system/config").status_code == 403

    # Admin daily & monthly aggregation (DB-agnostic Python grouping)
    daily = admin_client.get("/api/logs?log_type=daily").json()
    assert len(daily) == 2
    assert daily[0] == {"period": "2026-11-21", "tx_count": 1, "revenue": 100.0}
    assert daily[1] == {"period": "2026-11-20", "tx_count": 2, "revenue": 1100.0}

    monthly = admin_client.get("/api/logs?log_type=monthly").json()
    assert monthly == [{"period": "2026-11", "tx_count": 3, "revenue": 1200.0}]

    # Tier breakdown summary
    summary = admin_client.get("/api/logs/2026-11-20/summary").json()
    assert summary["total_revenue"] == 1100.0
    assert summary["breakdown"][0]["tier"] == "30-Day Monthly"

    # System config upsert
    put_res = admin_client.put(
        "/api/system/config",
        json={"configs": [{"key": "expiring_days", "value": "3"}]},
    )
    assert put_res.status_code == 200
    cfg = admin_client.get("/api/system/config").json()
    assert cfg["gym_name"] == "LCD HydroGym"
    assert cfg["expiring_days"] == "3"


# --- 8. Users & Subscriptions Edge Cases (api_users.py, api_subscriptions.py) ---


def test_users_and_subscriptions_edge_cases(admin_client, staff_client):
    # Admin cannot delete their own account (id=1)
    self_del = admin_client.delete("/api/users/1")
    assert self_del.status_code == 400

    # Staff can change their own password, but wrong current password fails
    bad_pw = staff_client.put(
        "/api/users/me/password",
        json={"current_password": "wrong", "new_password": "newpassword123"},
    )
    assert bad_pw.status_code == 400

    good_pw = staff_client.put(
        "/api/users/me/password",
        json={"current_password": "staff123", "new_password": "newpassword123"},
    )
    assert good_pw.status_code == 200

    # Staff can list plans, but cannot create plans
    assert staff_client.get("/api/subscriptions").status_code == 200
    assert (
        staff_client.post(
            "/api/subscriptions",
            json={"name": "VIP", "price": 2000.0, "duration_days": 30},
        ).status_code
        == 403
    )

    # Admin creates plan; duplicate name rejected
    ok = admin_client.post(
        "/api/subscriptions",
        json={"name": "15-Day Pass", "price": 550.0, "duration_days": 15},
    )
    assert ok.status_code == 200
    dup = admin_client.post(
        "/api/subscriptions",
        json={"name": "15-Day Pass", "price": 550.0, "duration_days": 15},
    )
    assert dup.status_code == 400