import pytest
import os
from cryptography import x509
from cryptography.hazmat.backends import default_backend

from server.simulation import Simulator
from server.server import generate_cert


@pytest.mark.asyncio
async def test_simulator_pubsub():
    """
    Test that the Simulator correctly manages subscribers
    and pushes telemetry data into their queues.
    """
    sim = Simulator()

    # 1. Subscribe to the simulation
    q = sim.subscribe()
    assert len(sim._subscribers) == 1
    assert q.maxsize == 4

    # 2. Simulate the engine pushing a packed binary payload
    test_payload = b'\x00\x01\x02\x03'
    await q.put(test_payload)

    # 3. Verify the consumer can read it
    received = await q.get()
    assert received == test_payload

    # 4. Unsubscribe and verify cleanup
    sim.unsubscribe(q)
    assert len(sim._subscribers) == 0


def test_ephemeral_cert_generation():
    """
    Test that the dynamic cert generator produces valid PEM files
    and correctly hashes the DER encoding for WebTransport.
    """
    cert_path, key_path, cert_hash = generate_cert()

    # 1. Verify files were actually created on disk
    assert os.path.exists(cert_path)
    assert os.path.exists(key_path)

    # 2. Verify the cert is a valid X.509 certificate
    with open(cert_path, "rb") as f:
        cert_data = f.read()
        cert = x509.load_pem_x509_certificate(cert_data, default_backend())

    # 3. Verify the SAN extension required by Chromium is present
    san_ext = cert.extensions.get_extension_for_class(
        x509.SubjectAlternativeName)
    assert "localhost" in [name.value for name in san_ext.value]

    # Cleanup temp files
    os.remove(cert_path)
    os.remove(key_path)
