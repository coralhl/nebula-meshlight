"""Tests for server-side audit log filtering before pagination."""

from datetime import datetime, timedelta, timezone
from typing import Any

from app import crud, models

BASE_TIME = datetime(2026, 3, 1, 12, 0, 0, tzinfo=timezone.utc)


def _event(
    *,
    username: str | None = "alice",
    action: str = "peer.update",
    object_type: str = "peer",
    created_at: datetime | None = None,
    network_id: int | None = None,
    object_id: int | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "username": username,
        "action": action,
        "object_type": object_type,
        "created_at": created_at if created_at is not None else BASE_TIME,
        "network_id": network_id,
        "object_id": object_id,
        "details": details,
    }


def _seed(session_factory, rows: list[dict[str, Any]]) -> list[int]:
    with session_factory() as session:
        events = [models.AuditEvent(**row) for row in rows]
        session.add_all(events)
        session.flush()
        ids = [event.id for event in events]
        session.commit()
        return ids


def _query(client, headers, **params) -> tuple[int, list[int]]:
    resp = client.get(
        "/api/v1/audit-events", params=params, headers=headers
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    return body["total"], [item["id"] for item in body["items"]]


def test_q_matches_fields_case_insensitively_and_ignores_blank(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    ids = _seed(
        session_factory,
        [
            _event(
                username="Alice",
                action="peer.update",
                object_type="peer",
                details={"hostname": "Edge-Gateway-1"},
            ),
            _event(
                username="bob",
                action="policy.delete",
                object_type="policy",
                details={"name": "Office-Rules"},
            ),
            _event(
                username="carol",
                action="auth.login",
                object_type="session",
                details={"method": "Password"},
            ),
        ],
    )

    assert _query(client, headers, q="ALICE") == (1, [ids[0]])
    assert _query(client, headers, q="alice") == (1, [ids[0]])
    assert _query(client, headers, q="POLICY.DELETE") == (1, [ids[1]])
    assert _query(client, headers, q="POLICY") == (1, [ids[1]])
    assert _query(client, headers, q="SESSION") == (1, [ids[2]])
    assert _query(client, headers, q="office-rules") == (1, [ids[1]])
    assert _query(client, headers, q="EDGE-GATEWAY") == (1, [ids[0]])
    assert _query(client, headers, q="password") == (1, [ids[2]])
    assert _query(client, headers, q="no-such-substring") == (0, [])
    assert _query(client, headers, q="") == (3, [ids[2], ids[1], ids[0]])
    assert _query(client, headers, q="   ") == (3, [ids[2], ids[1], ids[0]])


def test_q_treats_like_wildcards_literally(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    ids = _seed(
        session_factory,
        [
            _event(
                username="pctuser",
                details={"usage": "100% full"},
            ),
            _event(
                username="numuser",
                details={"usage": "1000 full"},
            ),
            _event(
                username="underuser",
                details={"label": "a_b"},
            ),
            _event(
                username="plainuser",
                details={"label": "axb"},
            ),
            _event(
                username="slashuser",
                details={"path": "dir\\sub"},
            ),
        ],
    )

    assert _query(client, headers, q="100%") == (1, [ids[0]])
    assert _query(client, headers, q="%") == (1, [ids[0]])
    assert _query(client, headers, q="1000") == (1, [ids[1]])
    assert _query(client, headers, q="_") == (1, [ids[2]])
    assert _query(client, headers, q="a_b") == (1, [ids[2]])
    assert _query(client, headers, q="\\") == (1, [ids[4]])


def test_filtered_pagination_total_and_non_overlapping_pages(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    rows = [
        _event(
            details={"marker": "needle-marker", "index": i},
            created_at=BASE_TIME + timedelta(minutes=min(i, 5)),
        )
        for i in range(8)
    ]
    rows.extend(
        _event(
            username="other",
            action="auth.login",
            details={"marker": "different"},
            created_at=BASE_TIME + timedelta(days=1, minutes=i),
        )
        for i in range(4)
    )
    ids = _seed(session_factory, rows)
    # Same created_at for i=5, 6, 7 -> tie broken by id.desc().
    expected = list(reversed(ids[:8]))

    total1, page1 = _query(
        client, headers, q="needle-marker", limit=3, offset=0
    )
    total2, page2 = _query(
        client, headers, q="needle-marker", limit=3, offset=3
    )
    total3, page3 = _query(
        client, headers, q="needle-marker", limit=3, offset=6
    )

    assert total1 == total2 == total3 == 8
    assert page1 == expected[0:3]
    assert page2 == expected[3:6]
    assert page3 == expected[6:8]
    assert not set(page1) & set(page2)
    assert not set(page1) & set(page3)
    assert not set(page2) & set(page3)
    assert page1 + page2 + page3 == expected


def test_changes_only_excludes_auth_actions_with_correct_total(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    _seed(
        session_factory,
        [
            _event(action="auth.login", object_type="user"),
            _event(action="peer.update", object_type="peer"),
            _event(action="auth.step_up", object_type="user"),
            _event(action="policy.delete", object_type="policy"),
            _event(action="auth.login", object_type="user"),
            _event(action="peer.update", object_type="peer"),
            _event(action="auth.step_up", object_type="user"),
        ],
    )

    total_all, all_ids = _query(client, headers, limit=100)
    assert total_all == 7 and len(all_ids) == 7

    total_explicit_false, _ = _query(client, headers, changes_only=False)
    assert total_explicit_false == 7

    total_p1, page1 = _query(client, headers, changes_only=True, limit=2)
    total_p2, page2 = _query(
        client, headers, changes_only=True, limit=2, offset=2
    )
    assert total_p1 == total_p2 == 3
    assert len(page1) == 2 and len(page2) == 1
    assert not set(page1) & set(page2)

    resp = client.get(
        "/api/v1/audit-events",
        params={"changes_only": True, "limit": 100},
        headers=headers,
    )
    assert resp.status_code == 200
    actions = {item["action"] for item in resp.json()["items"]}
    assert actions == {"peer.update", "policy.delete"}


def test_exact_filters_combine_with_q_changes_only_and_network(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    ids = _seed(
        session_factory,
        [
            _event(
                username="alice",
                action="peer.update",
                object_type="peer",
                network_id=101,
                details={"name": "node-alpha"},
            ),
            _event(
                username="alice",
                action="peer.update",
                object_type="peer",
                network_id=102,
                details={"name": "node-alpha"},
            ),
            _event(
                username="bob",
                action="peer.update",
                object_type="peer",
                network_id=101,
                details={"name": "node-alpha"},
            ),
            _event(
                username="alice",
                action="policy.delete",
                object_type="policy",
                network_id=101,
                details={"name": "alpha-policy"},
            ),
            _event(
                username="alice",
                action="auth.login",
                object_type="peer",
                network_id=101,
                details={"name": "alpha-login"},
            ),
            _event(
                username="alice",
                action="peer.update",
                object_type="policy",
                network_id=101,
                details={"name": "alpha-other-type"},
            ),
        ],
    )

    total, found = _query(
        client,
        headers,
        network_id=101,
        action="peer.update",
        object_type="peer",
        username="alice",
        q="ALPHA",
        changes_only=True,
    )
    assert (total, found) == (1, [ids[0]])

    # Exact username/action filters keep their original semantics.
    assert _query(client, headers, username="alice") == (
        5,
        [ids[5], ids[4], ids[3], ids[1], ids[0]],
    )
    assert _query(client, headers, action="peer.update", network_id=102) == (
        1,
        [ids[1]],
    )


def test_date_bounds_inclusive_utc_normalization_and_invalid_range(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    ids = _seed(
        session_factory,
        [
            _event(created_at=datetime(2026, 3, 1, 10, 0, 0)),
            _event(
                created_at=datetime(
                    2026, 3, 1, 12, 0, 0, tzinfo=timezone.utc
                )
            ),
            _event(created_at=datetime(2026, 3, 1, 14, 0, 0)),
            _event(created_at=datetime(2026, 3, 1, 16, 0, 0)),
        ],
    )

    assert _query(
        client,
        headers,
        date_from="2026-03-01T11:00:00Z",
        date_to="2026-03-01T15:00:00Z",
    ) == (2, [ids[2], ids[1]])

    # Inclusive on both endpoints.
    assert _query(
        client,
        headers,
        date_from="2026-03-01T12:00:00Z",
        date_to="2026-03-01T14:00:00Z",
    ) == (2, [ids[2], ids[1]])

    # Only one bound provided.
    assert _query(client, headers, date_from="2026-03-01T14:00:00Z") == (
        2,
        [ids[3], ids[2]],
    )
    assert _query(client, headers, date_to="2026-03-01T12:00:00Z") == (
        2,
        [ids[1], ids[0]],
    )

    # Non-UTC offset and naive datetimes both normalize to UTC.
    assert _query(
        client, headers, date_from="2026-03-01T13:00:00+02:00"
    ) == (3, [ids[3], ids[2], ids[1]])
    assert _query(
        client,
        headers,
        date_from="2026-03-01T15:00:00+03:00",
        date_to="2026-03-01T16:00:00+02:00",
    ) == (2, [ids[2], ids[1]])
    assert _query(
        client, headers, date_from="2026-03-01T11:00:00"
    ) == (3, [ids[3], ids[2], ids[1]])

    for params in (
        {
            "date_from": "2026-03-01T15:00:00Z",
            "date_to": "2026-03-01T14:00:00Z",
        },
        {
            "date_from": "2026-03-01T15:00:00",
            "date_to": "2026-03-01T14:00:00Z",
        },
        {
            "date_from": "2026-03-01T17:00:00+02:00",
            "date_to": "2026-03-01T14:00:00Z",
        },
    ):
        resp = client.get(
            "/api/v1/audit-events", params=params, headers=headers
        )
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "invalid_date_range"
        assert body["detail"] == (
            "date_from must be less than or equal to date_to"
        )


def test_q_max_length_and_direct_crud_compatibility(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    _seed(session_factory, [_event()])

    resp = client.get(
        "/api/v1/audit-events", params={"q": "x" * 129}, headers=headers
    )
    assert resp.status_code == 422

    with session_factory() as db:
        items, total = crud.audit.list_events(db, limit=10, offset=0)
        assert total == 1 and len(items) == 1


def test_filters_endpoint_values_and_admin_auth(
    client, user_headers, session_factory
):
    _seed(
        session_factory,
        [
            _event(username="bob", action="peer.update", object_type="peer"),
            _event(
                username="alice",
                action="auth.login",
                object_type="session",
            ),
            _event(
                username="carol",
                action="policy.delete",
                object_type="policy",
            ),
            _event(username="bob", action="peer.update", object_type="peer"),
            _event(username=None, action="peer.create", object_type="peer"),
            _event(username="", action="peer.delete", object_type="peer"),
        ],
    )

    unauthenticated = client.get("/api/v1/audit-events/filters")
    assert unauthenticated.status_code == 401

    forbidden = client.get(
        "/api/v1/audit-events/filters", headers=user_headers["user"]
    )
    assert forbidden.status_code == 403

    resp = client.get(
        "/api/v1/audit-events/filters", headers=user_headers["admin"]
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "actions": [
            "auth.login",
            "peer.create",
            "peer.delete",
            "peer.update",
            "policy.delete",
        ],
        "object_types": ["peer", "policy", "session"],
        "usernames": ["alice", "bob", "carol"],
    }

    # Existing list endpoint auth behavior is unchanged.
    assert client.get("/api/v1/audit-events").status_code == 401
    assert (
        client.get(
            "/api/v1/audit-events",
            params={"q": "alice"},
            headers=user_headers["user"],
        ).status_code
        == 403
    )
