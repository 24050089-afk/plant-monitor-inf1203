"""Authenticated ESP32 connection. USB and LAN use the same command vocabulary."""
import hmac
import secrets
import socket
import threading
import time
from pathlib import Path

KEY_FILE = Path(__file__).resolve().parents[1] / ".esp32-key"
PORT = 8768


def mac(key, message):
    return hmac.digest(key, message, "sha256").hex().encode("ascii")


class WifiPort:
    def __init__(self, sock, key):
        self.sock = sock
        self.key = key
        self.buffer = bytearray()
        self.guard = threading.Lock()
        self.tx = self.rx = 0
        self.is_open = False
        self.sock.settimeout(0.25)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        challenge = secrets.token_hex(16).encode("ascii")
        self.sock.sendall(challenge + b"\n")
        answer = self._line(time.monotonic() + 2)
        nonce, _, proof = answer.partition(b" ")
        self.session = challenge + b"|" + nonce
        if (len(nonce) != 32 or not all(c in b"0123456789abcdef" for c in nonce)
                or not hmac.compare_digest(proof, mac(key, b"HELLO|" + self.session))):
            raise ConnectionError("ESP32 không vượt qua xác thực")
        self.is_open = True
        self.last_ping = 0

    def _line(self, deadline):
        while time.monotonic() < deadline:
            if b"\n" in self.buffer:
                line, _, self.buffer = self.buffer.partition(b"\n")
                return bytes(line)
            if len(self.buffer) > 512:
                raise ConnectionError("Gói ESP32 quá dài")
            try:
                chunk = self.sock.recv(512)
            except socket.timeout:
                if self.is_open and time.monotonic() - self.last_ping >= 0.65:
                    self.write(b"PING\n")
                continue
            if not chunk:
                raise ConnectionError("ESP32 đã ngắt Wi-Fi")
            self.buffer.extend(chunk)
        raise TimeoutError("ESP32 không phản hồi qua Wi-Fi")

    def _tag(self, direction, number, line):
        return mac(self.key, b"|".join((direction, self.session, str(number).encode(), line)))

    def write(self, data):
        line = data.removesuffix(b"\n")
        if not line or len(line) > 48 or b"\n" in line or b"\r" in line:
            raise ValueError("Lệnh ESP32 không hợp lệ")
        with self.guard:
            if not self.is_open:
                raise ConnectionError("Đã ngắt Wi-Fi")
            self.tx += 1
            try:
                self.sock.sendall(self._tag(b"P", self.tx, line) + b" " + line + b"\n")
            except OSError:
                self.close()
                raise
            self.last_ping = time.monotonic()
        return len(data)

    def readline(self):
        try:
            frame = self._line(time.monotonic() + 3.5)
            proof, _, line = frame.partition(b" ")
            self.rx += 1
            if not line or not hmac.compare_digest(proof, self._tag(b"E", self.rx, line)):
                raise ConnectionError("Phản hồi ESP32 không hợp lệ")
            return line
        except OSError:
            self.close()
            raise

    def close(self):
        self.is_open = False
        self.sock.close()


def accept_board(host, key_file=KEY_FILE, port=PORT):
    if not host or host in ("0.0.0.0", "::"):
        raise ValueError("Chưa xác định IP Wi-Fi của máy tính")
    key = key_file.read_bytes().strip()
    if len(key) != 64 or not all(c in b"0123456789abcdef" for c in key):
        raise ValueError("Chạy lại setup-wifi.cmd để ghép nối ESP32")
    with socket.socket() as server:
        server.bind((host, port))
        server.listen(1)
        while True:
            sock, _ = server.accept()
            try:
                return WifiPort(sock, key)
            except OSError:
                sock.close()
