"""Integration tests using the downloaded Nebula binaries."""

import json
import subprocess
from pathlib import Path

import pytest

from app.utils import nebula as nebula_utils
from app.utils.certs import cert_fingerprint

BIN_DIR = Path(__file__).resolve().parent.parent / "bin"
CERT_BIN = BIN_DIR / "nebula-cert"

pytestmark = pytest.mark.skipif(
    not CERT_BIN.exists(), reason="nebula-cert binary is not downloaded"
)


def test_real_nebula_cert_ca_sign_and_fingerprint(monkeypatch, tmp_path):
    monkeypatch.setattr(nebula_utils, "NEBULA_CERT_BIN", str(CERT_BIN))
    monkeypatch.setattr(nebula_utils, "NEBULA_BIN", str(BIN_DIR / "nebula"))

    ca = nebula_utils.ca_init("binary-test-ca", 3650)
    ca_crt_path = tmp_path / "ca.crt"
    ca_crt_path.write_text(ca["crt"])
    printed_ca = json.loads(
        subprocess.run(
            [str(CERT_BIN), "print", "-json", "-path", str(ca_crt_path)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )[0]
    assert printed_ca["details"]["isCa"] is True
    assert cert_fingerprint(ca["crt"]) == printed_ca["fingerprint"]

    key_path = tmp_path / "host.key"
    pub_path = tmp_path / "host.pub"
    subprocess.run(
        [
            str(CERT_BIN),
            "keygen",
            "-out-key",
            str(key_path),
            "-out-pub",
            str(pub_path),
        ],
        check=True,
        capture_output=True,
    )

    signed = nebula_utils.sign_host_public_key(
        name="laptop-1",
        networks="10.50.0.2/16",
        public_key=pub_path.read_text(),
        duration_days=365,
        ca_crt=ca["crt"],
        ca_key=ca["key"],
        groups=["servers", "web"],
        unsafe_networks=["192.168.10.0/24", "0.0.0.0/1", "128.0.0.0/1"],
    )
    cert_path = tmp_path / "host.crt"
    cert_path.write_text(signed["crt"])
    printed = json.loads(
        subprocess.run(
            [str(CERT_BIN), "print", "-json", "-path", str(cert_path)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )[0]
    assert printed["details"]["name"] == "laptop-1"
    assert printed["details"]["networks"] == ["10.50.0.2/16"]
    assert printed["details"]["groups"] == ["servers", "web"]
    assert sorted(printed["details"]["unsafeNetworks"]) == sorted(
        ["192.168.10.0/24", "0.0.0.0/1", "128.0.0.0/1"]
    )
    assert cert_fingerprint(signed["crt"]) == printed["fingerprint"]
