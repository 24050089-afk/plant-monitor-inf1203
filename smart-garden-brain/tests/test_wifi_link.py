import hmac
import socket
import threading
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plant_monitor.wifi_link import WifiPort
from plant_monitor.control import Controller
from plant_monitor.brain import Brain, Config
from plant_monitor.monitor_protocol import parse_device_event, parse_telemetry


class WirelessTest(unittest.TestCase):
    key = b"ab" * 32

    def sign(self, text):
        return hmac.digest(self.key, text, "sha256").hex().encode()

    def connect(self, valid=True):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            self.board = socket.create_connection(listener.getsockname(), timeout=2)
            self.addCleanup(self.board.close)
            pc, _ = listener.accept()
            self.addCleanup(pc.close)
        self.reader = self.board.makefile("rb")
        self.addCleanup(self.reader.close)

        def respond():
            nonce = b"2" * 32
            self.session = self.reader.readline().strip() + b"|" + nonce
            proof = self.sign(b"HELLO|" + self.session) if valid else b"0" * 64
            self.board.sendall(nonce + b" " + proof + b"\n")

        thread = threading.Thread(target=respond)
        thread.start()
        try:
            return WifiPort(pc, self.key)
        finally:
            thread.join(timeout=2)

    def frame(self, number, line):
        header = b"E|" + self.session + b"|" + str(number).encode() + b"|"
        return self.sign(header+line) + b" " + line + b"\n"

    def test_invalid_board(self):
        with self.assertRaises(ConnectionError):
            self.connect(False)

    def test_roundtrip_and_link_loss(self):
        device = self.connect()
        control = Controller(Brain(Config()))
        control.attach(device, 7)
        for n, line in enumerate([b"SOIL_PIN,7", b"ALL_OFF", b"HELLO", b"START"], 1):
            tag = self.sign(b"P|" + self.session + b"|" + str(n).encode() + b"|" + line)
            self.assertEqual(self.reader.readline(), tag + b" " + line + b"\n")
        frames = self.frame(1,b'{"type":"hello","device":"plant_monitor","version":1,"nutrient":true,"soil_gpio":7}')
        frames += self.frame(2,b'{"type":"motor","state":"off"}')
        frames += self.frame(3,b'{"type":"telemetry","soil_adc":1962}')
        self.board.sendall(frames[:17])
        self.board.sendall(frames[17:])
        for _ in range(2):
            control.receive_event(parse_device_event(device.readline()))
        control.on_sensor(parse_telemetry(device.readline()))
        self.assertTrue(control.ready)
        self.assertEqual(control.device_status()["nutrient_state"], "off")
        self.assertEqual(control.brain.sensor["soil_adc"],1962)
        control.manual_pulse("nutrient")
        self.assertTrue(self.reader.readline().endswith(b" NUTRIENT,255\n"))
        self.board.shutdown(socket.SHUT_RDWR)
        with self.assertRaises(OSError):
            device.readline()
        control.detach()
        self.assertFalse(control.ready)
        self.assertIsNone(control.timer)
        self.assertEqual(control.mode, "manual")

    def test_duplicate_or_modified_frame_disconnects(self):
        for bad in (b"duplicate",b"modified"):
            link = self.connect()
            frame = self.frame(1,b"first")
            self.board.sendall(frame + (frame if bad==b"duplicate" else self.frame(2,b"next").replace(b"next",b"fake")))
            self.assertEqual(link.readline(),b"first")
            with self.assertRaises(ConnectionError):
                link.readline()
            self.assertFalse(link.is_open)
