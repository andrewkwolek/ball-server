import asyncio
import json
import datetime
import hashlib
import os
from pathlib import Path
import signal
import tempfile

from aiohttp import web
from aioquic.asyncio import serve, QuicConnectionProtocol
from aioquic.h3.connection import H3Connection
from aioquic.h3.events import HeadersReceived, WebTransportStreamDataReceived
from aioquic.quic.configuration import QuicConfiguration
from aioquic.quic.events import ProtocolNegotiated
from aiortc import RTCPeerConnection, RTCSessionDescription, VideoStreamTrack
from av import VideoFrame
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from server.simulation import Simulator


class BouncingBallTrack(VideoStreamTrack):
    def __init__(self, sim: Simulator):
        super().__init__()
        self._sim = sim

    async def recv(self) -> VideoFrame:
        pts, time_base = await self.next_timestamp()
        img = self._sim.ball.render()
        frame = VideoFrame.from_ndarray(img, format="rgb24")
        frame.pts, frame.time_base = pts, time_base
        return frame


class WebTransportProtocol(QuicConnectionProtocol):
    sim: Simulator = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._http = None
        self._session_id = None
        self._stream_buf = bytearray()
        self._pc = None

    def quic_event_received(self, event):
        if isinstance(event, ProtocolNegotiated):
            self._http = H3Connection(self._quic, enable_webtransport=True)
        if self._http:
            for h3_event in self._http.handle_event(event):
                if isinstance(h3_event, HeadersReceived):
                    self._session_id = h3_event.stream_id
                    self._http.send_headers(h3_event.stream_id, [
                                            (b":status", b"200")])
                    self.transmit()
                    asyncio.create_task(self._send_telemetry())
                elif isinstance(h3_event, WebTransportStreamDataReceived):
                    self._stream_buf.extend(h3_event.data)
                    if h3_event.stream_ended:
                        asyncio.create_task(
                            self._handle_offer(h3_event.stream_id))

    async def _handle_offer(self, stream_id):
        params = json.loads(self._stream_buf.decode("utf-8"))
        self._pc = RTCPeerConnection()
        self._pc.addTrack(BouncingBallTrack(self.sim))

        await self._pc.setRemoteDescription(RTCSessionDescription(sdp=params["sdp"], type=params["type"]))
        answer = await self._pc.createAnswer()
        await self._pc.setLocalDescription(answer)

        response = json.dumps({"sdp": self._pc.localDescription.sdp,
                              "type": self._pc.localDescription.type}).encode("utf-8")
        self._http._quic.send_stream_data(stream_id, response, end_stream=True)
        self.transmit()

    async def _send_telemetry(self):
        q = self.sim.subscribe()
        try:
            while True:
                payload = await q.get()
                self._http.send_datagram(self._session_id, payload)
                self.transmit()
        finally:
            self.sim.unsubscribe(q)


def generate_cert():
    cert_path = os.environ.get("CERT_PATH")
    key_path = os.environ.get("KEY_PATH")

    if cert_path and key_path and os.path.exists(cert_path) and os.path.exists(key_path):
        with open(cert_path, "rb") as f:
            cert_der = x509.load_pem_x509_certificate(
                f.read()).public_bytes(serialization.Encoding.DER)
        return cert_path, key_path, hashlib.sha256(cert_der).hexdigest()

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.UTC)

    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(days=13))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost")]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )

    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )

    # Write to temporary files that aioquic can read
    tmpdir = tempfile.mkdtemp(prefix="wt_certs_")
    cert_path = os.path.join(tmpdir, "cert.pem")
    key_path = os.path.join(tmpdir, "key.pem")

    with open(cert_path, "wb") as f:
        f.write(cert_pem)
    with open(key_path, "wb") as f:
        f.write(key_pem)

    cert_der = cert.public_bytes(serialization.Encoding.DER)
    hash_hex = hashlib.sha256(cert_der).hexdigest()

    return cert_path, key_path, hash_hex


async def main():
    cert_path, key_path, cert_hash = generate_cert()

    # 1. Start Simulation
    sim = Simulator()
    sim.start()
    WebTransportProtocol.sim = sim

    # 2. Start HTTP Server
    app = web.Application()
    html_template = Path("client/index.html").read_text()
    html_content = html_template.replace(
        "__CERT_HASH_HEX__", cert_hash).replace("__WT_PORT__", "4433")
    app.router.add_get(
        "/", lambda r: web.Response(content_type="text/html", text=html_content))
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", 4000).start()

    # 3. Start WebTransport Server
    quic_config = QuicConfiguration(
        alpn_protocols=["h3"], is_client=False, max_datagram_frame_size=65536)

    quic_config.load_cert_chain(cert_path, key_path)

    await serve("0.0.0.0", 4433, configuration=quic_config, create_protocol=WebTransportProtocol)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    await stop_event.wait()
    print("\nShutting down gracefully...")

    await sim.stop()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nShutting down gracefully...")
