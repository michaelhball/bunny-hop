"""TLS transport and local menu-bar control pipe for the bundled Mac app."""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

if __package__:
    from .bunny_hop import Deck, Handler, ThreadingHTTPServer
else:
    from bunny_hop import Deck, Handler, ThreadingHTTPServer

DATA = Path.home() / "Library/Application Support/bunny hop"
PORT = 47832


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


class Devices:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.invite = ""
        self.deadline = 0
        saved = json.loads(path.read_text()) if path.exists() else {}
        self.hashes = dict.fromkeys(saved, "Android phone") if isinstance(saved, list) else saved

    @property
    def phone(self):
        with self.lock:
            return next(iter(self.hashes.values()), "")

    def save(self, phones):
        atomic_write(self.path, json.dumps(phones).encode())
        self.hashes = phones

    def issue(self):
        with self.lock:
            if self.hashes:
                raise ValueError("Disconnect the paired phone first.")
            self.invite = secrets.token_urlsafe(32)
            self.deadline = time.monotonic() + 180
            return self.invite

    def redeem(self, value, model=""):
        with self.lock:
            if not self.invite or time.monotonic() >= self.deadline or not hmac.compare_digest(value, self.invite.encode()):
                return None
            self.invite = ""
            token = secrets.token_urlsafe(32)
            self.save({hashlib.sha256(token.encode()).hexdigest(): model or "Android phone"})
            return token

    def accepts(self, token, model=""):
        with self.lock:
            digest = hashlib.sha256(token).hexdigest()
            if digest not in self.hashes:
                return False
            # Keep the first returning authorized phone when upgrading a legacy
            # installation with several pairings. A single pairing survives as-is.
            if len(self.hashes) > 1 or (model and model != self.hashes[digest]):
                self.save({digest: model or self.hashes[digest]})
            return True

    def revoke(self):
        with self.lock:
            self.save({})
            self.invite = ""


class LANHandler(Handler):
    def model(self):
        name = self.headers.get("X-Bunny-Hop-Model", "").strip()
        return name if re.fullmatch(r"[ -~]{1,64}", name) else ""

    def authorized(self):
        value = self.headers.get("Authorization", "")
        return value.startswith("Bearer ") and self.server.devices.accepts(value[7:].encode(), self.model())

    def do_POST(self):
        if self.path != "/pair":
            return super().do_POST()
        self.close_connection = True
        value = self.headers.get("Authorization", "")
        token = self.server.devices.redeem(value[5:].encode(), self.model()) if value.startswith("Pair ") else None
        if not token:
            return self.reply(401, {"error": "Pairing code expired or already used. Show a new QR code on the Mac."})
        self.reply(200, {"token": token})
        if self.server.on_pair:
            self.server.on_pair()


class LANServer(ThreadingHTTPServer):
    def __init__(self, address, context, devices, deck):
        self.context, self.devices, self.deck = context, devices, deck
        self.on_pair = None
        self.slots = threading.BoundedSemaphore(32)
        super().__init__(address, LANHandler)

    def verify_request(self, request, address):
        # A forwarded Android debugging connection arrives from loopback.
        return not ipaddress.IPv4Address(address[0]).is_loopback

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            return self.close_request(request)
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            request.settimeout(8)
            with self.context.wrap_socket(request, server_side=True) as tls:
                super().process_request_thread(tls, address)
        except (OSError, ssl.SSLError):
            request.close()
        finally:
            self.slots.release()


def identity(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    identity_file = root / "identity.pem"
    if not identity_file.exists():
        with tempfile.TemporaryDirectory(dir=root) as temp:
            crt, key = Path(temp, "cert.pem"), Path(temp, "key.pem")
            subprocess.run(["/usr/bin/openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                            "-sha256", "-days", "3650", "-subj", "/CN=bunny hop", "-keyout", key,
                            "-out", crt], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            atomic_write(identity_file, crt.read_bytes() + key.read_bytes())
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20")
    context.load_cert_chain(identity_file)
    cert = identity_file.read_text().split("-----END CERTIFICATE-----")[0] + "-----END CERTIFICATE-----"
    return context, hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert)).hexdigest()


def lan_addresses(config):
    """Read assigned addresses on active Mac Ethernet and Wi-Fi interfaces."""
    networks = {}
    for block in re.split(r"\n(?=\S)", config):
        header = re.match(r"(en\d+): flags=\w+<([^>]+)>", block)
        if not header or not {"UP", "RUNNING"} <= set(header[2].split(",")):
            continue
        if re.search(r"^\s*status:\s+inactive\s*$", block, re.MULTILINE):
            continue
        for value in re.findall(r"^\s+inet ([\d.]+)\s", block, re.MULTILINE):
            ip = ipaddress.IPv4Address(value)
            if not (ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_reserved):
                networks.setdefault(value, header[1])
    return networks


def pairing_networks(devices, fingerprint):
    try:
        result = subprocess.run(["/sbin/ifconfig", "-a", "inet"], capture_output=True,
                                text=True, check=True, timeout=3)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Could not read the Mac’s local network addresses. Try pairing again.") from exc
    networks = lan_addresses(result.stdout)
    if not networks:
        raise ValueError("Connect this Mac to Wi-Fi or Ethernet, then open pairing again.")
    invite = devices.issue()
    return [{"interface": interface, "host": host, "link": "bunnyhop://pair?" + urlencode(
                dict(host=host, port=PORT, fp=fingerprint, invite=invite))}
            for host, interface in networks.items()]


def emit(**event):
    print(json.dumps(event), flush=True)


def main():
    os.umask(0o077)
    context, fingerprint = identity(DATA)
    devices = Devices(DATA / "devices.json")
    deck = Deck(None, "iTerm" if Path("/Applications/iTerm.app").exists() else "Terminal", None)
    with LANServer(("0.0.0.0", PORT), context, devices, deck) as server:
        server.on_pair = lambda: emit(paired=True, phone=devices.phone)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        emit(ready=True, phone=devices.phone)
        try:
            for command in sys.stdin:
                try:
                    if command.strip() == "pair":
                        emit(networks=pairing_networks(devices, fingerprint))
                    elif command.strip() == "revoke":
                        devices.revoke()
                        emit(ready=True, phone="")
                    elif command.strip() == "status":
                        emit(ready=True, phone=devices.phone)
                    elif command.strip() == "cancel":
                        with devices.lock:
                            devices.invite = ""
                except (OSError, ValueError) as exc:
                    emit(error=str(exc))
        finally:
            server.shutdown()
            deck.focus.close()
            deck.mac_apps.close()


if __name__ == "__main__":
    main()
