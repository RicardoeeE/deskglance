"""Que no falte ninguna traducción, que ninguna pierda un dato por el camino y que las fichas quepan en su fila."""
import ast
import re
import unittest
from pathlib import Path

import contexto  # noqa: F401
from deskglance import app, i18n
from deskglance.ui import battery_card, cerebro_card

SRC = Path(i18n.__file__).parent


def texts_in_code() -> set[str]:
    """Todos los textos literales que se pasan a t(), también los de `t("a" if x else "b")`."""
    found = set()
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "t" and node.args:
                arg = node.args[0]
                options = [arg.body, arg.orelse] if isinstance(arg, ast.IfExp) else [arg]
                found |= {o.value for o in options if isinstance(o, ast.Constant)}
    return found


class Translations(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("es")

    def test_every_text_is_translated(self):
        dynamic = {label for label, *_ in app.LAYOUTS.values()} | set(app.CARD_LABELS.values())
        dynamic |= set(battery_card.SOURCES.values()) | set(i18n.LANGUAGES.values())
        dynamic |= set(cerebro_card.MODOS) | {n for n, _ in cerebro_card.RAPIDOS}
        self.assertGreater(len(texts_in_code()), 80)
        self.assertEqual(sorted((texts_in_code() | dynamic) - set(i18n.EN)), [])

    def test_placeholders_survive(self):
        for es, en in i18n.EN.items():
            self.assertEqual(sorted(re.findall(r"{(\w+)}", es)), sorted(re.findall(r"{(\w+)}", en)), es)

    def test_formats_follow_the_language(self):
        i18n.set_language("es")
        self.assertEqual((i18n.t("Nada conectado"), i18n.pct(76), i18n.dec("1.5")), ("Nada conectado", "76 %", "1,5"))
        i18n.set_language("en")
        self.assertEqual((i18n.t("Nada conectado"), i18n.pct(76), i18n.dec("1.5")), ("Nothing connected", "76%", "1.5"))

    def test_user_data_is_not_translated(self):
        i18n.set_language("en")
        self.assertEqual(i18n.t("Nothing Ear (a)"), "Nothing Ear (a)")


if __name__ == "__main__":
    unittest.main()
