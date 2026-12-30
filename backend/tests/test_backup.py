"""Tests for encrypted instance backup export/import."""

import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, update

from app import crud, models
from app.config import SECRET_KEY
from app.utils.backup_crypto import decrypt_archive, encrypt_archive
from app.utils.crypto import decrypt_secret, encrypt_secret
from app.utils.tokens import hash_token

PASSPHRASE = "correct horse battery staple"
CA_KEY = "super-secret-ca-private-key"
SETTINGS_SECRET = SECRET_KEY
TOTP_SECRET = "JBSWY3DPEHPK3PXP"


def _setup_instance(session_factory):
    now = datetime.now(timezone.utc)
    with session_factory() as session:
        admin = session.query(models.User).filter_by(username="admin").one()
        viewer = session.query(models.User).filter_by(username="viewer").one()
        ca = models.CA(
            name="corp-ca",
            crt="-----BEGIN NEBULA CERTIFICATE-----\nCA\n-----END NEBULA CERTIFICATE-----\n",
            key_encrypted=encrypt_secret(CA_KEY),
            fingerprint="ca-fp",
            valid_until=now + timedelta(days=3650),
        )
        session.add(ca)
        session.flush()
        network = models.Network(
            name="office",
            cidr="10.50.0.0/16",
            ca_id=ca.id,
            dns_domain="office.nebula",
        )
        session.add(network)
        session.flush()
        session.add(models.PeerCertBlocklist(
            network_id=network.id, fingerprint="blocked-fingerprint"
        ))
        group = models.Group(network_id=network.id, name="servers")
        session.add(group)
        session.flush()
        peer = models.Node(
            name="laptop",
            ip="10.50.0.2",
            dns_name="laptop",
            network_id=network.id,
            status="active",
            public_key="pub",
            cert="peer-cert",
            cert_fingerprint="peer-fp",
            agent_token_hash=hash_token("nbat_backup_peer"),
            groups=[group],
        )
        session.add(peer)
        session.flush()
        resource_group = models.ResourceGroup(
            network_id=network.id, name="apps"
        )
        session.add(resource_group)
        session.flush()
        resource = models.Resource(
            network_id=network.id,
            name="lan",
            kind="cidr",
            value="192.168.10.0/24",
            via_peer_id=peer.id,
            enabled=True,
        )
        session.add(resource)
        session.flush()
        session.add(models.ResourceGroupMember(
            resource_id=resource.id, resource_group_id=resource_group.id
        ))
        session.add(models.Policy(
            network_id=network.id,
            name="allow-lan",
            enabled=True,
            source_group_id=group.id,
            destination_type="resource",
            resource_id=resource.id,
            proto="tcp",
            ports=["443"],
        ))
        route = models.Route(
            network_id=network.id,
            name="internet",
            kind="exit",
            cidr=None,
            via_peer_id=peer.id,
            enabled=True,
        )
        session.add(route)
        session.flush()
        session.add(models.RouteGroup(route_id=route.id, group_id=group.id))
        session.add(models.DnsRecord(
            network_id=network.id, name="db", value="192.168.10.20"
        ))
        session.add(models.SetupKey(
            network_id=network.id,
            name="laptops",
            key_hash=hash_token("nbsk_backup_key"),
            default_group_id=group.id,
            reusable=False,
            expires_at=now + timedelta(hours=24),
            created_by_id=admin.id,
        ))
        session.add(models.UserNetworkPermission(
            user_id=viewer.id, network_id=network.id
        ))
        session.add(models.UserTotp(
            user_id=viewer.id,
            secret_encrypted=encrypt_secret(TOTP_SECRET),
            confirmed_at=now,
        ))
        session.add(models.UserRecoveryCode(
            user_id=viewer.id, code_hash=hash_token("recovery-hash")
        ))
        session.add(models.Invitation(
            token_hash=hash_token("nbinv_backup"),
            role="viewer",
            network_ids=[network.id],
            created_by_id=admin.id,
            expires_at=now + timedelta(hours=24),
        ))
        session.add(models.SystemSettings(
            id=1,
            external_url="https://vpn.example.com",
            default_setup_key_ttl_hours=48,
            agent_poll_interval_seconds=30,
            peer_cert_valid_days=180,
            secret_key_encrypted=encrypt_secret(SETTINGS_SECRET),
            access_token_expire_minutes=30,
        ))
        session.commit()
        return {
            "ca_key_encrypted": ca.key_encrypted,
            "ca_id": ca.id,
            "network_id": network.id,
            "peer_id": peer.id,
            "viewer_id": viewer.id,
        }


def _clear_to_bootstrap_admin(session_factory, admin_id: int):
    with session_factory() as session:
        crud.backup._clear_instance(session)
        session.add(models.User(
            id=admin_id,
            username="admin",
            password_hash="x",
            role="system_admin",
            is_admin=True,
        ))
        session.commit()


def _export(client, headers, passphrase=PASSPHRASE):
    resp = client.post(
        "/api/v1/backup/export",
        json={"passphrase": passphrase},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    return resp


def test_backup_status_permissions_and_step_up(client, user_headers, session_factory):
    ids = _setup_instance(session_factory)
    admin = user_headers["admin"]
    viewer = user_headers["user"]

    assert client.get("/api/v1/backup/status", headers=viewer).status_code == 403
    status = client.get("/api/v1/backup/status", headers=admin)
    assert status.status_code == 200
    body = status.json()
    assert body["format_version"] == 1
    assert body["instance_empty"] is False
    assert body["can_import"] is False
    assert body["counts"]["cas"] == 1
    assert body["counts"]["networks"] == 1
    assert body["counts"]["peers"] == 1
    assert body["counts"]["users"] == 2
    assert ids["ca_id"]

    no_step_up = {k: v for k, v in admin.items() if k != "X-Step-Up-Token"}
    assert client.post(
        "/api/v1/backup/export",
        json={"passphrase": PASSPHRASE},
        headers=no_step_up,
    ).status_code == 403
    assert client.post(
        "/api/v1/backup/export",
        json={"passphrase": "short"},
        headers=admin,
    ).status_code == 422
    assert client.post(
        "/api/v1/backup/export",
        json={"passphrase": PASSPHRASE},
        headers=viewer,
    ).status_code == 403


def test_export_encrypts_secrets_and_roundtrips_into_empty_instance(
    client, user_headers, session_factory
):
    ids = _setup_instance(session_factory)
    admin = user_headers["admin"]
    admin_id = client.get("/api/v1/auth/me", headers=admin).json()["id"]

    exported = _export(client, admin)
    assert exported.headers["content-type"] == "application/octet-stream"
    assert ".nmlbackup" in exported.headers["content-disposition"]
    blob = exported.content
    assert blob.startswith(b"NMLBACKUP")
    # Secrets and passphrase must not appear in plaintext.
    for needle in (CA_KEY, SETTINGS_SECRET, TOTP_SECRET, PASSPHRASE):
        assert needle.encode() not in blob

    payload = decrypt_archive(blob, PASSPHRASE)
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = set(archive.namelist())
        assert "manifest.json" in names
        assert "data/cas.json" in names
        assert "data/users.json" in names
        assert f"ca/{ids['ca_id']}.crt" in names
        assert f"ca/{ids['ca_id']}.key" in names
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["format"] == "nebula-meshlight-backup"
        assert manifest["format_version"] == 1
        assert manifest["counts"]["cas"] == 1
        assert manifest["counts"]["networks"] == 1
        assert archive.read(f"ca/{ids['ca_id']}.key").decode() == CA_KEY
        cas_meta = json.loads(archive.read("data/cas.json"))
        assert "crt" not in cas_meta[0] and "key" not in cas_meta[0]
        settings = json.loads(archive.read("data/system_settings.json"))
        assert settings[0]["secret_key"] == SETTINGS_SECRET
        totp = json.loads(archive.read("data/user_totp.json"))
        assert totp[0]["secret"] == TOTP_SECRET
        assert "secret_encrypted" not in totp[0]

    with session_factory() as session:
        event = (
            session.query(models.AuditEvent)
            .filter_by(action="backup.export")
            .one()
        )
        assert event.details == {"format_version": 1}
        assert PASSPHRASE not in json.dumps(event.details or {})

    # Non-empty instance rejects import even with valid archive/passphrase.
    assert client.post(
        "/api/v1/backup/import",
        files={"file": ("backup.nmlbackup", blob)},
        data={"passphrase": "wrong-passphrase"},
        headers=admin,
    ).status_code == 409  # non-empty check comes first

    non_empty = client.post(
        "/api/v1/backup/import",
        files={"file": ("backup.nmlbackup", blob)},
        data={"passphrase": PASSPHRASE},
        headers=admin,
    )
    assert non_empty.status_code == 409
    assert non_empty.json()["code"] == "instance_not_empty"

    # Prepare an empty target instance that keeps only the bootstrap admin.
    _clear_to_bootstrap_admin(session_factory, admin_id)
    status = client.get("/api/v1/backup/status", headers=admin).json()
    assert status["can_import"] is True
    assert status["counts"]["users"] == 1

    no_step_up = {k: v for k, v in admin.items() if k != "X-Step-Up-Token"}
    assert client.post(
        "/api/v1/backup/import",
        files={"file": ("backup.nmlbackup", blob)},
        data={"passphrase": PASSPHRASE},
        headers=no_step_up,
    ).status_code == 403

    wrong = client.post(
        "/api/v1/backup/import",
        files={"file": ("backup.nmlbackup", blob)},
        data={"passphrase": "wrong-passphrase"},
        headers=admin,
    )
    assert wrong.status_code == 400
    assert wrong.json()["code"] == "backup_decrypt_failed"

    corrupted_blob = blob[:-1] + bytes([blob[-1] ^ 0xFF])
    corrupted = client.post(
        "/api/v1/backup/import",
        files={"file": ("backup.nmlbackup", corrupted_blob)},
        data={"passphrase": PASSPHRASE},
        headers=admin,
    )
    assert corrupted.status_code == 400
    assert corrupted.json()["code"] == "backup_decrypt_failed"

    # Validly encrypted archive with a malformed structure is rejected.
    bogus_zip = io.BytesIO()
    with zipfile.ZipFile(bogus_zip, "w") as archive:
        archive.writestr("manifest.json", json.dumps({"format": "wrong"}))
    malformed = encrypt_archive(bogus_zip.getvalue(), PASSPHRASE)
    invalid = client.post(
        "/api/v1/backup/import",
        files={"file": ("bad.nmlbackup", malformed)},
        data={"passphrase": PASSPHRASE},
        headers=admin,
    )
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "invalid_backup"

    imported = client.post(
        "/api/v1/backup/import",
        files={"file": ("backup.nmlbackup", blob)},
        data={"passphrase": PASSPHRASE},
        headers=admin,
    )
    assert imported.status_code == 200, imported.text
    body = imported.json()
    assert body["imported"]["cas"] == 1
    assert body["imported"]["networks"] == 1
    assert body["imported"]["peers"] == 1
    assert body["imported"]["users"] == 2

    with session_factory() as session:
        ca = session.get(models.CA, ids["ca_id"])
        assert ca.name == "corp-ca"
        assert decrypt_secret(ca.key_encrypted) == CA_KEY
        assert ca.key_encrypted != ids["ca_key_encrypted"]
        network = session.get(models.Network, ids["network_id"])
        assert network.name == "office"
        assert network.dns_domain == "office.nebula"
        peer = session.get(models.Node, ids["peer_id"])
        assert peer.name == "laptop"
        assert [g.name for g in peer.groups] == ["servers"]
        assert [
            item.fingerprint
            for item in session.query(models.PeerCertBlocklist).all()
        ] == ["blocked-fingerprint"]
        assert session.query(models.Resource).count() == 1
        assert session.query(models.Policy).count() == 1
        assert session.query(models.Route).count() == 1
        assert session.query(models.RouteGroup).count() == 1
        assert session.query(models.DnsRecord).count() == 1
        assert session.query(models.SetupKey).count() == 1
        assert session.query(models.ResourceGroupMember).count() == 1
        assert session.query(models.Invitation).count() == 1
        viewer = session.get(models.User, ids["viewer_id"])
        assert viewer.username == "viewer"
        assert viewer.network_ids == [ids["network_id"]]
        totp = session.query(models.UserTotp).filter_by(user_id=viewer.id).one()
        assert decrypt_secret(totp.secret_encrypted) == TOTP_SECRET
        assert session.query(models.UserRecoveryCode).filter_by(user_id=viewer.id).count() == 1
        settings = session.get(models.SystemSettings, 1)
        assert settings.external_url == "https://vpn.example.com"
        assert settings.default_setup_key_ttl_hours == 48
        assert decrypt_secret(settings.secret_key_encrypted) == SETTINGS_SECRET
        audit = (
            session.query(models.AuditEvent)
            .filter_by(action="backup.import")
            .one()
        )
        assert audit.username == "admin"
        assert audit.user_id is None
        assert PASSPHRASE not in json.dumps(audit.details or {})

    # Session/API still works after restore; status reflects restored data.
    status = client.get("/api/v1/backup/status", headers=admin).json()
    assert status["instance_empty"] is False
    assert status["counts"]["cas"] == 1
