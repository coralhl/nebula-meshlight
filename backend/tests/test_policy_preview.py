"""Tests for read-only policy impact preview."""

from sqlalchemy import event

from app import models
from app.utils.crypto import encrypt_secret


def _create_network(
    client,
    headers,
    session_factory,
    name="office",
    cidr="10.50.0.0/16",
):
    with session_factory() as session:
        ca = models.CA(
            name=f"{name}-ca",
            crt="ca-crt",
            key_encrypted=encrypt_secret("ca-key"),
            fingerprint=f"{name}-fp",
        )
        session.add(ca)
        session.commit()
        ca_id = ca.id
    resp = client.post(
        "/api/v1/networks",
        json={
            "name": name,
            "cidr": cidr,
            "ca_id": ca_id,
            "dns_domain": f"{name}.nebula",
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _create_group(client, headers, network_id, name):
    resp = client.post(
        f"/api/v1/networks/{network_id}/groups",
        json={"name": name},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _create_peer(
    session_factory, network_id, name, ip, group_ids=(), status="active"
):
    with session_factory() as session:
        groups = (
            session.query(models.Group)
            .filter(models.Group.id.in_(list(group_ids)))
            .all()
            if group_ids
            else []
        )
        peer = models.Node(
            name=name,
            ip=ip,
            dns_name=name,
            network_id=network_id,
            status=status,
            public_key=f"pub-{name}",
            groups=groups,
        )
        session.add(peer)
        session.commit()
        return peer.id


def _policy_body(name, **overrides):
    body = {
        "name": name,
        "description": None,
        "enabled": True,
        "source_group_id": None,
        "destination_type": "peer_group",
        "dest_group_id": None,
        "resource_id": None,
        "resource_group_id": None,
        "proto": "tcp",
        "ports": ["443"],
    }
    body.update(overrides)
    return body


def _create_policy(client, headers, network_id, body):
    resp = client.post(
        f"/api/v1/networks/{network_id}/policies",
        json=body,
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _preview(client, headers, network_id, payload):
    return client.post(
        f"/api/v1/networks/{network_id}/policies/preview",
        json=payload,
        headers=headers,
    )


def _pairs(links):
    return {
        (item["source_peer_id"], item["target_type"], item["target_id"])
        for item in links
    }


def _state_version(session_factory, network_id):
    with session_factory() as session:
        return session.get(models.Network, network_id).state_version


def _policy_count(session_factory, network_id):
    with session_factory() as session:
        return (
            session.query(models.Policy)
            .filter(models.Policy.network_id == network_id)
            .count()
        )


def test_preview_create_added_links_no_persistence_or_writes(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_network(client, headers, session_factory)
    web_group = _create_group(client, headers, network_id, "web")
    db_group = _create_group(client, headers, network_id, "db")

    web1 = _create_peer(session_factory, network_id, "web1", "10.50.0.11", [web_group])
    db1 = _create_peer(session_factory, network_id, "db1", "10.50.0.12", [db_group])
    db2 = _create_peer(session_factory, network_id, "db2", "10.50.0.13", [db_group])
    _create_peer(
        session_factory,
        network_id,
        "pending-web",
        "10.50.0.14",
        [web_group],
        status="pending",
    )

    version_before = _state_version(session_factory, network_id)
    with session_factory() as session:
        audit_before = session.query(models.AuditEvent).count()

    write_statements = []
    engine = session_factory.kw["bind"]

    def capture_writes(conn, cursor, statement, parameters, context, executemany):
        verb = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else ""
        if verb in {"INSERT", "UPDATE", "DELETE", "COMMIT", "ROLLBACK"}:
            write_statements.append(statement)

    event.listen(engine, "before_cursor_execute", capture_writes)
    try:
        resp = _preview(
            client,
            headers,
            network_id,
            {
                "mode": "create",
                "policy": _policy_body(
                    "web-to-db",
                    source_group_id=web_group,
                    dest_group_id=db_group,
                    ports=["443", "80"],
                ),
            },
        )
    finally:
        event.remove(engine, "before_cursor_execute", capture_writes)

    assert resp.status_code == 200, resp.text
    assert write_statements == []
    data = resp.json()
    assert data["mode"] == "create"
    assert data["source_label"] == "web"
    assert data["destination_label"] == "db"
    assert data["resources"] == []
    assert data["removed_links"] == []
    assert data["total_links_after"] == 2
    assert _pairs(data["added_links"]) == {
        (web1, "peer", db1),
        (web1, "peer", db2),
    }
    assert [link["target_name"] for link in data["added_links"]] == ["db1", "db2"]
    for link in data["added_links"]:
        assert link["source_peer_name"] == "web1"
        assert link["proto"] == "tcp"
        assert link["ports"] == ["80", "443"]
        assert link["via_peer_id"] is None
    assert [peer["name"] for peer in data["affected_peers"]] == [
        "db1",
        "db2",
        "web1",
    ]

    assert _policy_count(session_factory, network_id) == 0
    assert _state_version(session_factory, network_id) == version_before
    with session_factory() as session:
        assert session.query(models.AuditEvent).count() == audit_before


def test_preview_update_dest_group_disable_ports_and_row_untouched(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_network(client, headers, session_factory)
    web_group = _create_group(client, headers, network_id, "web")
    db_group = _create_group(client, headers, network_id, "db")
    other_group = _create_group(client, headers, network_id, "other")

    web1 = _create_peer(session_factory, network_id, "web1", "10.50.0.11", [web_group])
    db1 = _create_peer(session_factory, network_id, "db1", "10.50.0.12", [db_group])
    other1 = _create_peer(
        session_factory, network_id, "other1", "10.50.0.13", [other_group]
    )

    created = _create_policy(
        client,
        headers,
        network_id,
        _policy_body(
            "web-to-db",
            source_group_id=web_group,
            dest_group_id=db_group,
            ports=["443"],
        ),
    )
    policy_id = created["id"]
    version_before = _state_version(session_factory, network_id)

    moved = _preview(
        client,
        headers,
        network_id,
        {
            "mode": "update",
            "policy_id": policy_id,
            "policy": _policy_body(
                "web-to-db",
                source_group_id=web_group,
                dest_group_id=other_group,
            ),
        },
    )
    assert moved.status_code == 200, moved.text
    moved_data = moved.json()
    assert _pairs(moved_data["added_links"]) == {(web1, "peer", other1)}
    assert _pairs(moved_data["removed_links"]) == {(web1, "peer", db1)}
    assert moved_data["total_links_after"] == 1
    assert moved_data["source_label"] == "web"
    assert moved_data["destination_label"] == "other"

    disabled = _preview(
        client,
        headers,
        network_id,
        {
            "mode": "update",
            "policy_id": policy_id,
            "policy": _policy_body(
                "web-to-db",
                enabled=False,
                source_group_id=web_group,
                dest_group_id=db_group,
            ),
        },
    )
    assert disabled.status_code == 200, disabled.text
    disabled_data = disabled.json()
    assert disabled_data["added_links"] == []
    assert _pairs(disabled_data["removed_links"]) == {(web1, "peer", db1)}
    assert disabled_data["total_links_after"] == 0

    ports_only = _preview(
        client,
        headers,
        network_id,
        {
            "mode": "update",
            "policy_id": policy_id,
            "policy": _policy_body(
                "web-to-db",
                source_group_id=web_group,
                dest_group_id=db_group,
                ports=["8443"],
            ),
        },
    )
    assert ports_only.status_code == 200, ports_only.text
    ports_data = ports_only.json()
    assert ports_data["added_links"] == []
    assert ports_data["removed_links"] == []
    assert ports_data["total_links_after"] == 1

    with session_factory() as session:
        row = session.get(models.Policy, policy_id)
        assert row.name == "web-to-db"
        assert row.enabled is True
        assert row.dest_group_id == db_group
        assert row.ports == ["443"]
        assert (
            session.query(models.Policy)
            .filter(models.Policy.network_id == network_id)
            .count()
            == 1
        )
    assert _state_version(session_factory, network_id) == version_before


def test_preview_delete_keeps_links_granted_by_overlapping_policy(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_network(client, headers, session_factory)
    web_group = _create_group(client, headers, network_id, "web")
    db_group = _create_group(client, headers, network_id, "db")
    db1_group = _create_group(client, headers, network_id, "db1-only")

    web1 = _create_peer(session_factory, network_id, "web1", "10.50.0.11", [web_group])
    db1 = _create_peer(
        session_factory, network_id, "db1", "10.50.0.12", [db_group, db1_group]
    )
    db2 = _create_peer(session_factory, network_id, "db2", "10.50.0.13", [db_group])

    wide = _create_policy(
        client,
        headers,
        network_id,
        _policy_body("wide", source_group_id=web_group, dest_group_id=db_group),
    )
    narrow = _create_policy(
        client,
        headers,
        network_id,
        _policy_body("narrow", source_group_id=web_group, dest_group_id=db1_group),
    )
    version_before = _state_version(session_factory, network_id)

    delete_wide = _preview(
        client,
        headers,
        network_id,
        {"mode": "delete", "policy_id": wide["id"]},
    )
    assert delete_wide.status_code == 200, delete_wide.text
    wide_data = delete_wide.json()
    assert wide_data["mode"] == "delete"
    assert wide_data["source_label"] == "web"
    assert wide_data["destination_label"] == "db"
    assert wide_data["added_links"] == []
    assert _pairs(wide_data["removed_links"]) == {(web1, "peer", db2)}
    assert wide_data["total_links_after"] == 1
    assert {peer["id"] for peer in wide_data["affected_peers"]} == {web1, db2}

    delete_narrow = _preview(
        client,
        headers,
        network_id,
        {"mode": "delete", "policy_id": narrow["id"]},
    )
    assert delete_narrow.status_code == 200, delete_narrow.text
    narrow_data = delete_narrow.json()
    assert narrow_data["added_links"] == []
    assert narrow_data["removed_links"] == []
    assert narrow_data["total_links_after"] == 2

    # Creating another policy for an already reachable pair adds no pair.
    overlap_create = _preview(
        client,
        headers,
        network_id,
        {
            "mode": "create",
            "policy": _policy_body(
                "also-db",
                source_group_id=web_group,
                dest_group_id=db1_group,
                proto="udp",
                ports=["53"],
            ),
        },
    )
    assert overlap_create.status_code == 200, overlap_create.text
    assert overlap_create.json()["added_links"] == []
    assert overlap_create.json()["total_links_after"] == 2

    assert _policy_count(session_factory, network_id) == 2
    assert _state_version(session_factory, network_id) == version_before


def test_preview_resource_and_resource_group_targets(
    client, user_headers, session_factory
):
    headers = user_headers["admin"]
    network_id = _create_network(client, headers, session_factory)
    src_group = _create_group(client, headers, network_id, "src")

    gw = _create_peer(session_factory, network_id, "gw", "10.50.0.2", [src_group])
    web1 = _create_peer(session_factory, network_id, "web1", "10.50.0.3", [src_group])
    _create_peer(
        session_factory,
        network_id,
        "pending-src",
        "10.50.0.4",
        [src_group],
        status="pending",
    )

    rg = client.post(
        f"/api/v1/networks/{network_id}/resource-groups",
        json={"name": "lan-rg"},
        headers=headers,
    )
    assert rg.status_code == 201, rg.text
    rg_id = rg.json()["id"]

    def create_resource(name, value, enabled=True):
        resp = client.post(
            f"/api/v1/networks/{network_id}/resources",
            json={
                "name": name,
                "kind": "cidr",
                "value": value,
                "via_peer_id": gw,
                "resource_group_ids": [rg_id],
                "enabled": enabled,
            },
            headers=headers,
        )
        assert resp.status_code == 201, resp.text
        return resp.json()

    lan_a = create_resource("lan-a", "192.168.1.0/24")
    lan_b = create_resource("lan-b", "192.168.2.0/24")

    disabled_resource = client.post(
        f"/api/v1/networks/{network_id}/resources",
        json={
            "name": "lan-off",
            "kind": "cidr",
            "value": "192.168.9.0/24",
            "via_peer_id": gw,
            "enabled": False,
        },
        headers=headers,
    )
    assert disabled_resource.status_code == 201, disabled_resource.text
    disabled_id = disabled_resource.json()["id"]

    single = _preview(
        client,
        headers,
        network_id,
        {
            "mode": "create",
            "policy": _policy_body(
                "src-to-lan-a",
                source_group_id=src_group,
                destination_type="resource",
                resource_id=lan_a["id"],
                ports=["8080"],
            ),
        },
    )
    assert single.status_code == 200, single.text
    single_data = single.json()
    assert single_data["destination_label"] == "lan-a"
    assert single_data["resources"] == [
        {"id": lan_a["id"], "name": "lan-a", "value": "192.168.1.0/24"}
    ]
    assert _pairs(single_data["added_links"]) == {(web1, "resource", lan_a["id"])}
    assert single_data["added_links"][0]["via_peer_id"] == gw
    assert single_data["added_links"][0]["target_name"] == "lan-a"
    assert single_data["added_links"][0]["proto"] == "tcp"
    assert single_data["added_links"][0]["ports"] == ["8080"]
    assert {peer["id"] for peer in single_data["affected_peers"]} == {web1, gw}
    assert single_data["total_links_after"] == 1

    group_preview = _preview(
        client,
        headers,
        network_id,
        {
            "mode": "create",
            "policy": _policy_body(
                "src-to-rg",
                source_group_id=src_group,
                destination_type="resource_group",
                resource_group_id=rg_id,
                proto="any",
                ports=["any"],
            ),
        },
    )
    assert group_preview.status_code == 200, group_preview.text
    group_data = group_preview.json()
    assert group_data["destination_label"] == "lan-rg"
    assert [item["name"] for item in group_data["resources"]] == ["lan-a", "lan-b"]
    assert _pairs(group_data["added_links"]) == {
        (web1, "resource", lan_a["id"]),
        (web1, "resource", lan_b["id"]),
    }
    for link in group_data["added_links"]:
        assert link["proto"] == "any"
        assert link["ports"] == ["any"]
        assert link["via_peer_id"] == gw
    assert {peer["id"] for peer in group_data["affected_peers"]} == {web1, gw}
    assert group_data["total_links_after"] == 2

    disabled_preview = _preview(
        client,
        headers,
        network_id,
        {
            "mode": "create",
            "policy": _policy_body(
                "src-to-disabled",
                source_group_id=src_group,
                destination_type="resource",
                resource_id=disabled_id,
            ),
        },
    )
    assert disabled_preview.status_code == 200, disabled_preview.text
    assert disabled_preview.json()["added_links"] == []
    assert disabled_preview.json()["total_links_after"] == 0


def test_preview_validation_rbac_no_step_up_and_no_audit(
    client, user_headers, session_factory
):
    admin_headers = user_headers["admin"]
    no_step_up_headers = {
        key: value
        for key, value in admin_headers.items()
        if key.lower() != "x-step-up-token"
    }
    network_id = _create_network(client, admin_headers, session_factory)
    other_network_id = _create_network(
        client, admin_headers, session_factory, name="branch", cidr="10.60.0.0/16"
    )
    web_group = _create_group(client, admin_headers, network_id, "web")
    other_group = _create_group(client, admin_headers, other_network_id, "other-net")
    _create_peer(session_factory, network_id, "web1", "10.50.0.11", [web_group])

    candidate = _policy_body("candidate", source_group_id=web_group)

    invalid_payloads = [
        {"mode": "create"},
        {"mode": "create", "policy": candidate, "policy_id": 0},
        {"mode": "update", "policy_id": 1},
        {"mode": "update", "policy": candidate},
        {"mode": "delete"},
        {"mode": "delete", "policy_id": 0},
        {"mode": "bogus", "policy": candidate},
        {"mode": "delete", "policy_id": 1, "extra": True},
    ]
    for payload in invalid_payloads:
        resp = _preview(client, admin_headers, network_id, payload)
        assert resp.status_code == 422, (payload, resp.text)

    missing_update = _preview(
        client,
        admin_headers,
        network_id,
        {"mode": "update", "policy_id": 99999, "policy": candidate},
    )
    assert missing_update.status_code == 404
    assert missing_update.json()["code"] == "policy_not_found"

    missing_delete = _preview(
        client, admin_headers, network_id, {"mode": "delete", "policy_id": 99999}
    )
    assert missing_delete.status_code == 404
    assert missing_delete.json()["code"] == "policy_not_found"

    missing_network = _preview(
        client,
        admin_headers,
        99999,
        {"mode": "create", "policy": candidate},
    )
    assert missing_network.status_code == 404

    foreign_source = _preview(
        client,
        admin_headers,
        network_id,
        {
            "mode": "create",
            "policy": _policy_body("foreign-src", source_group_id=other_group),
        },
    )
    assert foreign_source.status_code == 400
    assert foreign_source.json()["code"] == "group_not_in_network"

    foreign_resource = _preview(
        client,
        admin_headers,
        network_id,
        {
            "mode": "create",
            "policy": _policy_body(
                "foreign-res", destination_type="resource", resource_id=99999
            ),
        },
    )
    assert foreign_resource.status_code == 400
    assert foreign_resource.json()["code"] == "resource_not_in_network"

    existing = _create_policy(client, admin_headers, network_id, candidate)
    duplicate_create = _preview(
        client, no_step_up_headers, network_id, {"mode": "create", "policy": candidate}
    )
    assert duplicate_create.status_code == 409
    assert duplicate_create.json()["code"] == "policy_name_conflict"

    self_rename_update = _preview(
        client,
        no_step_up_headers,
        network_id,
        {"mode": "update", "policy_id": existing["id"], "policy": candidate},
    )
    assert self_rename_update.status_code == 200, self_rename_update.text

    # Read-only viewer with network access can preview without step-up, cannot write.
    with session_factory() as session:
        viewer = session.query(models.User).filter_by(username="viewer").one()
        session.add(
            models.UserNetworkPermission(
                user_id=viewer.id, network_id=network_id
            )
        )
        session.commit()
        policy_audit_before = (
            session.query(models.AuditEvent)
            .filter(models.AuditEvent.action.like("policy.%"))
            .count()
        )

    viewer_headers = user_headers["user"]
    viewer_preview = _preview(
        client,
        viewer_headers,
        network_id,
        {"mode": "delete", "policy_id": existing["id"]},
    )
    assert viewer_preview.status_code == 200, viewer_preview.text
    assert _pairs(viewer_preview.json()["removed_links"]) == set()

    viewer_create = client.post(
        f"/api/v1/networks/{network_id}/policies",
        json=_policy_body("viewer-write", source_group_id=web_group),
        headers=viewer_headers,
    )
    assert viewer_create.status_code == 403

    with session_factory() as session:
        policy_audit_after = (
            session.query(models.AuditEvent)
            .filter(models.AuditEvent.action.like("policy.%"))
            .count()
        )
    assert policy_audit_after == policy_audit_before
