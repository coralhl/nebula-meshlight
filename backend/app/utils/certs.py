"""Certificate helpers."""

import base64
import hashlib


def _decode_pem(pem: str) -> bytes:
    body = "".join(
        line.strip()
        for line in pem.splitlines()
        if line.strip() and not line.strip().startswith("-----")
    )
    return base64.b64decode(body)


def _read_tlv(data: bytes, offset: int) -> tuple[int, int, int, int]:
    """Read one DER TLV and return (tag, value_start, value_end, next_offset)."""
    if offset >= len(data):
        raise ValueError("Truncated DER element")
    tag = data[offset]
    offset += 1
    if offset >= len(data):
        raise ValueError("Truncated DER length")
    first = data[offset]
    offset += 1
    if first < 0x80:
        length = first
    else:
        num_bytes = first & 0x7F
        if num_bytes == 0 or offset + num_bytes > len(data):
            raise ValueError("Invalid DER length")
        length = int.from_bytes(data[offset : offset + num_bytes], "big")
        offset += num_bytes
    value_start = offset
    value_end = offset + length
    if value_end > len(data):
        raise ValueError("Truncated DER value")
    return tag, value_start, value_end, value_end


def _v2_fingerprint(raw: bytes) -> str:
    """Compute the Nebula v2 certificate fingerprint.

    SHA-256 is calculated over rawDetails (with DER tag and length),
    the curve byte, the public key and the signature.
    """
    tag, outer_start, outer_end, next_offset = _read_tlv(raw, 0)
    if tag != 0x30 or next_offset != len(raw):
        raise ValueError("Not a v2 certificate envelope")

    offset = outer_start
    raw_details = None
    curve = 0
    public_key = None
    signature = None

    while offset < outer_end:
        element_start = offset
        element_tag, value_start, value_end, offset = _read_tlv(raw, offset)
        if element_tag == 0xA0 and raw_details is None:
            raw_details = raw[element_start:value_end]
        elif element_tag == 0x81 and curve == 0:
            value = raw[value_start:value_end]
            if len(value) != 1:
                raise ValueError("Invalid curve encoding")
            curve = value[0]
        elif element_tag == 0x82 and public_key is None:
            public_key = raw[value_start:value_end]
        elif element_tag == 0x83 and signature is None:
            signature = raw[value_start:value_end]
        else:
            raise ValueError("Unexpected DER element in v2 certificate")

    if raw_details is None or public_key is None or signature is None:
        raise ValueError("Incomplete v2 certificate")

    material = raw_details + bytes([curve]) + public_key + signature
    return hashlib.sha256(material).hexdigest()


def cert_fingerprint(pem: str) -> str:
    """Return the Nebula certificate fingerprint.

    Supports v2 certificates (ASN.1 DER, default since Nebula 1.12) and
    legacy v1 certificates (protobuf, SHA-256 of raw cert bytes).
    """
    raw = _decode_pem(pem)
    if raw:
        try:
            return _v2_fingerprint(raw)
        except ValueError:
            pass
    return hashlib.sha256(raw).hexdigest()
