"""Run inside the network-disabled worker only."""

import os
import socket
import ssl
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from services.api.discovery_worker import HOST, Unavailable, receive

assert os.getuid() == 10001 and [n for _, n in socket.if_nameindex()] == ["lo"]
assert not any("PASSWORD" in key or "TOKEN" in key for key in os.environ)
with socket.socket() as probe:
    probe.settimeout(1)
    assert probe.connect_ex(("192.0.2.1", 443)) != 0
key = ec.generate_private_key(ec.SECP256R1())
now = datetime.now(UTC)
name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, HOST)])


def exchange(host, status, body):
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .serial_number(1)
        .public_key(key.public_key())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(minutes=5))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), False)
        .sign(key, hashes.SHA256())
        .public_bytes(serialization.Encoding.PEM)
    )
    path = Path("/tmp/local.pem")
    path.write_bytes(
        cert
        + key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(path)
    a, b = socket.socketpair()

    def serve():
        try:
            with ctx.wrap_socket(a, server_side=True) as peer:
                peer.recv(1024)
                peer.sendall(
                    f"HTTP/1.1 {status} Test\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n".encode()
                    + body
                )
        except OSError:
            return

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    try:
        return receive(b, cert.decode())
    finally:
        t.join(3)


assert exchange(HOST, 200, b'{"jobs":[]}').body == b"[]"
for args, error in [
    ((HOST, 302, b""), Unavailable),
    ((HOST, 200, b"x" * 65537), Unavailable),
    (("wrong.invalid", 200, b"{}"), ssl.SSLCertVerificationError),
]:
    try:
        exchange(*args)
    except error:
        continue
    raise AssertionError("unsafe response accepted")
print("Worker boundary, TLS hostname, redirects and streamed cap passed")
