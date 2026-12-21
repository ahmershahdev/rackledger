import hashlib
import ipaddress
import json
import re
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from werkzeug.serving import make_server

from rackledger.app import create_app
from rackledger.config import load


class TransportSecurityTests(unittest.TestCase):
    def test_local_https_and_secure_session(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
            stamp = datetime.now(timezone.utc)
            certificate = (
                x509.CertificateBuilder()
                .subject_name(name)
                .issuer_name(name)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(stamp - timedelta(minutes=1))
                .not_valid_after(stamp + timedelta(minutes=10))
                .add_extension(
                    x509.SubjectAlternativeName(
                        [
                            x509.DNSName("localhost"),
                            x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                        ]
                    ),
                    critical=False,
                )
                .sign(key, hashes.SHA256())
            )
            cert_path, key_path = directory / "cert.pem", directory / "key.pem"
            cert_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
            key_path.write_bytes(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )
            conf = load()
            conf.set_override("database_url", "sqlite:///" + (directory / "test.db").as_posix())
            conf.set_override("secret_key", "s" * 64)
            conf.set_override("secure_cookies", True)
            conf.set_override("demo", False)
            conf.set_override(
                "tokens",
                json.dumps(
                    {
                        hashlib.sha256(b"fixture").hexdigest(): {
                            "project": "tls",
                            "actor": "test",
                            "roles": ["member"],
                        },
                    }
                ),
            )
            app = create_app(conf)
            server = make_server("127.0.0.1", 0, app, ssl_context=(str(cert_path), str(key_path)))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            endpoint = f"https://127.0.0.1:{server.server_port}"
            try:
                with requests.Session() as client:
                    client.verify = str(cert_path)
                    login = client.get(endpoint + "/login", timeout=5)
                    self.assertEqual(200, login.status_code)
                    self.assertIn("Secure", login.headers["Set-Cookie"])
                    self.assertIn("HttpOnly", login.headers["Set-Cookie"])
                    self.assertIn("SameSite=Strict", login.headers["Set-Cookie"])
                    csrf = re.search(r'name="csrf" value="([^"]+)"', login.text).group(1)
                    self.assertEqual(
                        403,
                        client.post(
                            endpoint + "/login",
                            data={
                                "token": "fixture",
                                "csrf": csrf,
                            },
                            headers={"Referer": "https://foreign.example/"},
                            timeout=5,
                        ).status_code,
                    )
                    self.assertEqual(
                        403,
                        client.post(
                            endpoint + "/login",
                            data={
                                "token": "fixture",
                                "csrf": csrf,
                            },
                            headers={"Referer": "https://[bad"},
                            timeout=5,
                        ).status_code,
                    )
                    self.assertEqual(
                        403,
                        client.post(
                            endpoint + "/login",
                            data={
                                "token": "fixture",
                                "csrf": csrf,
                            },
                            headers={
                                "Origin": "https://foreign.example",
                                "Referer": endpoint + "/login",
                            },
                            timeout=5,
                        ).status_code,
                    )
                    result = client.post(
                        endpoint + "/login",
                        data={
                            "token": "fixture",
                            "csrf": csrf,
                        },
                        headers={"Origin": endpoint, "Referer": endpoint + "/login"},
                        timeout=5,
                    )
                    self.assertEqual(200, result.status_code)
                    self.assertIn("Project tls", result.text)
                    self.assertEqual(
                        200,
                        client.get(
                            endpoint + "/v1/servers",
                            headers={
                                "X-Auth-Token": "fixture",
                            },
                            timeout=5,
                        ).status_code,
                    )
                    with self.assertRaises(requests.exceptions.SSLError):
                        requests.get(endpoint + "/healthz", timeout=5)
            finally:
                server.shutdown()
                thread.join()
                server.server_close()
                app.extensions["db"].engine.dispose()
