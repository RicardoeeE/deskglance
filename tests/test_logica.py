"""Lo que se puede comprobar sin hardware ni ventanas: cálculos, protocolo y traducción de datos."""
import time
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import contexto  # noqa: F401
from deskglance.history import History
from deskglance.model import DeviceBattery
from deskglance.providers import bt_pnp, cerebro, claude_usage, logitech_hidpp

H = 3600


def mouse(percent, **kw):
    return DeviceBattery("Ratón", percent, True, "raton", "prueba", "m1", **kw)


class TimeLeft(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "historial.csv"
        self.h = History(self.path)
        self.now = datetime.now().timestamp()

    def tearDown(self):
        self.dir.cleanup()

    def feed(self, *samples):
        for hours_ago, percent, *charging in samples:
            self.h.record(mouse(percent, charging=bool(charging)), now=self.now - hours_ago * H)

    def test_steady_discharge(self):
        self.feed((8, 90), (6, 80), (4, 70), (2, 60), (0, 50))  # 5 puntos por hora: al 50 % le quedan 10 h
        self.assertAlmostEqual(self.h.estimate_remaining_s("m1", self.now) / H, 10, places=1)

    def test_only_counts_since_the_last_charge(self):
        self.feed((20, 30), (10, 100, True), (4, 100), (2, 90), (0, 80))
        self.assertAlmostEqual(self.h.estimate_remaining_s("m1", self.now) / H, 16, places=1)

    def test_says_nothing_without_enough_data(self):
        self.feed((1, 90), (0, 80))
        self.assertIsNone(self.h.estimate_remaining_s("m1", self.now))

    def test_survives_a_broken_row(self):
        self.feed((4, 70), (2, 60), (0, 50))
        with self.path.open("a", encoding="utf-8") as f:
            f.write("a medias,\n")
        self.assertIsNotNone(History(self.path).estimate_remaining_s("m1", self.now))


class FakeReceiver:
    """Un receptor de mentira: contesta a cada petición con los reports que se le digan."""

    def __init__(self, *reports):
        self.sent, self.reports = [], list(reports)

    def write(self, report):
        self.sent.append(report)

    def read(self, _timeout):
        return self.reports.pop(0) if self.reports else None


def reply(index, feature, function, *data, sw=logitech_hidpp.SOFTWARE_ID):
    return bytes([0x11, index, feature, (function << 4) | sw, *data]).ljust(20, b"\0")


class Hidpp(unittest.TestCase):
    def test_battery_by_percentage(self):
        dev = FakeReceiver(reply(1, 0, 0, 6), reply(1, 6, 1, 34, 4, 0))
        self.assertEqual(logitech_hidpp.Hidpp(dev, 1).battery(), (34, False, False))
        self.assertEqual(dev.sent[0][:6], bytes([0x11, 1, 0, 0x0D, 0x10, 0x04]))  # ¿dónde tienes la 0x1004?

    def test_ignores_replies_meant_for_others(self):
        other = reply(1, 0, 0, 9, sw=0x01)  # lo que preguntó G HUB
        dev = FakeReceiver(other, reply(2, 0, 0, 9), reply(1, 0, 0, 6))
        self.assertEqual(logitech_hidpp.Hidpp(dev, 1).feature(0x1004), 6)

    def test_silent_device_is_no_data(self):
        self.assertEqual(logitech_hidpp.Hidpp(FakeReceiver(), 1).battery(), (None, None, False))

    def test_voltage_curve(self):
        v = logitech_hidpp.voltage_to_percent
        self.assertEqual((v(4300), v(4186), v(3811), v(3400)), (100, 100, 50, 0))
        points = [v(mv) for mv in range(3400, 4300, 10)]
        self.assertEqual(points, sorted(points))


class Bluetooth(unittest.TestCase):
    def test_mac_from_instance_id(self):
        self.assertEqual(bt_pnp._mac(r"BTHENUM\DEV_001122AABBCC\7&1"), "001122AABBCC")
        self.assertEqual(bt_pnp._mac(r"BTHENUM\{0000111E}_VID\7&0&001122AABBCC_C00000000"), "001122AABBCC")
        self.assertIsNone(bt_pnp._mac(r"USB\VID_046D&PID_C539\6&1"))


class TaskCard(unittest.TestCase):
    def test_contract(self):
        now = datetime(2026, 1, 15, 20, 0, tzinfo=timezone.utc)
        iso = lambda **kw: (now + timedelta(**kw)).isoformat()  # noqa: E731
        m = cerebro.from_contract({"abierto": {"que": "Maqueta", "grupo": "Proyecto", "desde": iso(minutes=-42)},
                                   "siguiente": {"titulo": "Cena", "inicio": iso(minutes=30)}}, now)
        self.assertEqual((m["abierto"]["min"], m["siguiente"]["en_min"]), (42, 30))

    def test_empty_data_is_fine(self):
        self.assertNotIn("abierto", cerebro.from_contract({}, datetime.now()))

    def test_refuses_any_other_computer(self):
        with self.assertRaises(ValueError):
            cerebro.cerebro_url("http://example.com/widget.json")


class ClaudeUsage(unittest.TestCase):
    def test_reads_only_what_is_new_and_counts_once(self):
        def line(mid, tokens):
            ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            return json.dumps({"type": "assistant", "cwd": "C:/Dev/demo", "timestamp": ts, "message": {
                "id": mid, "model": "claude-opus-5-5", "usage": {"input_tokens": tokens, "output_tokens": 0}}},
                separators=(",", ":")) + "\n"
        with tempfile.TemporaryDirectory() as d:
            chat = Path(d) / "demo" / "chat.jsonl"
            chat.parent.mkdir()
            chat.write_text(line("msg_1", 100) * 3, encoding="utf-8")  # una respuesta en tres líneas
            p = claude_usage.ClaudeUsageProvider(Path(d))
            self.assertEqual(p.poll().metrics["window"]["tokens"], 100)
            with chat.open("a", encoding="utf-8") as f:
                f.write(line("msg_2", 50) + '{"type":"assistant","a medias')
            self.assertEqual(p.poll().metrics["window"]["tokens"], 150)

    def test_real_reset_from_the_app_wins(self):
        # Al llegar al límite, la app apunta la hora real de reinicio: manda sobre la estimación local.
        reset = time.time() + 3600
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as app:
            f = Path(app) / "cuenta" / "carpeta" / "local_x.json"
            f.parent.mkdir(parents=True)
            f.write_text('{"planLimit":{"limit":"five_hour","resetsAt":%d}}' % (reset * 1000), encoding="utf-8")
            w = claude_usage.ClaudeUsageProvider(Path(d), app_dirs=[Path(app)]).poll().metrics["window"]
            self.assertAlmostEqual(w["end"], reset, delta=1)
            self.assertAlmostEqual(w["start"], reset - 5 * 3600, delta=1)
            self.assertTrue(w["limit"])
            # Un límite semanal no cambia la ventana.
            f.write_text('{"planLimit":{"limit":"seven_day","resetsAt":%d}}' % (reset * 1000), encoding="utf-8")
            self.assertIsNone(claude_usage.ClaudeUsageProvider(Path(d), app_dirs=[Path(app)]).poll().metrics["window"])

    def test_after_a_known_reset_the_next_window_starts_there(self):
        now = time.time()
        reset = int(now) - 1800  # se reinició hace media hora; hay mensajes de antes y de después
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as app:
            f = Path(app) / "cuenta" / "carpeta" / "local_x.json"
            f.parent.mkdir(parents=True)
            f.write_text('{"planLimit":{"limit":"five_hour","resetsAt":%d}}' % (reset * 1000), encoding="utf-8")
            p = claude_usage.ClaudeUsageProvider(Path(d), app_dirs=[Path(app)])
            p._msgs = {b"a": (reset - 3600, "Opus", "p", 500, "c", "Chats", ""),
                       b"b": (now - 600, "Opus", "p", 70, "c", "Chats", "")}
            w = p._metrics(now)["window"]
            self.assertGreaterEqual(w["start"], reset)
            self.assertEqual(w["tokens"], 70)
            self.assertFalse(w["limit"])

    def test_no_conversations(self):
        with tempfile.TemporaryDirectory() as d:
            r = claude_usage.ClaudeUsageProvider(Path(d)).poll()
        self.assertIsNone(r.error)
        self.assertEqual(r.metrics["chats"], [])


if __name__ == "__main__":
    unittest.main()
