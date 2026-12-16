"""Graba el GIF, el vídeo y las capturas del README a partir del modo demo (scripts/demo.py).

    python scripts/grabar_demo.py [ruta\\a\\ffmpeg.exe]    -> docs/img: portada, capturas, GIF y, con
    ffmpeg, MP4. La portada, el GIF y el MP4 salen en inglés (-en) y en español (-es)

Le pide a Windows la imagen de cada tarjeta por separado (PrintWindow) y las coloca sobre un fondo liso en la
posición que les ha dado la rejilla. Así nunca sale el escritorio ni las ventanas de quien graba.

Herramienta de documentación: necesita Pillow. deskglance no la usa ni la necesita (ADR-0002).
"""
from __future__ import annotations

import subprocess
import sys
import time
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageGrab

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from deskglance import demo  # noqa: E402
from deskglance.demo import app_mod  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "docs" / "img"
FPS = 10
PAD, CAPTION_H = 28, 64
BG_DARK, BG_LIGHT = (38, 52, 72), (196, 210, 226)
LANGS = ("en", "es")
CAPTIONS = {  # clave: (inglés, español)
    "": ("", ""),
    "live": ("Live data, right on your desktop", "Datos en vivo, en el propio escritorio"),
    "expand": ("One click opens a card and the others make room", "Un clic abre una tarjeta y las demás le hacen sitio"),
    "detail": ("Every card has more to tell", "Cada tarjeta tiene más que contar"),
    "back": ("Close them and everything goes back to its place", "Al recogerlas, todo vuelve a su sitio"),
    "start": ("Start a task: two taps, so it never happens by accident",
              "Empezar una tarea: dos toques, para no hacerlo sin querer"),
    "theme": ("Light or dark, it follows Windows", "Claro u oscuro, sigue a Windows"),
    "end": ("DeskGlance · put your empty desktop to work", "DeskGlance · dale uso al espacio libre del escritorio"),
}
HERO = {
    "en": (["Put your empty", "desktop to work"], ["Battery, system, Claude usage and what", "you are doing, where the wallpaper was."]),
    "es": (["Dale uso al", "espacio libre", "del escritorio"], ["Baterías, sistema, uso de Claude y lo que", "estás haciendo, donde solo había un fondo."]),
}


@lru_cache
def rounded(size: tuple[int, int], radius: int) -> Image.Image:
    """Máscara de esquinas redondeadas, dibujada al cuádruple para que el borde salga suave."""
    big = Image.new("L", (size[0] * 4, size[1] * 4), 0)
    ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius * 4, fill=255)
    return big.resize(size, Image.LANCZOS)


class Recorder:
    def __init__(self, app) -> None:
        self.app = app
        self.frames: list[tuple[Image.Image, bool, str]] = []  # imagen, ¿tema claro?, clave del rótulo
        self.caption = ""
        self.recording = True
        self.click: tuple[float, float, float] | None = None  # x, y en pantalla y momento
        right = app_mod.desktop.work_area()[2]
        # Hueco para 2 columnas y 744 px de alto: lo que ocupan en 1920x1080 con dos tarjetas desplegadas.
        self.x1 = right - 24 + PAD
        self.x0 = right - 24 - 2 * 344 - 12 - PAD
        self.y0, self.y1 = 24 - PAD, 24 + 744 + PAD

    def grab(self) -> Image.Image:
        light = self.app.palette.name == "claro"
        img = Image.new("RGB", (self.x1 - self.x0, self.y1 - self.y0 + CAPTION_H), BG_LIGHT if light else BG_DARK)
        for card in self.app.cards.values():
            shot = ImageGrab.grab(window=card.hwnd()).convert("RGB")
            img.paste(shot, (card.winfo_x() - self.x0, card.winfo_y() - self.y0), rounded(shot.size, 9))
        d = ImageDraw.Draw(img)
        if self.click and time.time() - self.click[2] < 0.6:
            x, y = self.click[0] - self.x0, self.click[1] - self.y0
            d.ellipse((x - 15, y - 15, x + 15, y + 15), outline=(255, 255, 255), width=4)
        return img

    def tick(self) -> None:
        t = time.perf_counter()
        if not self.recording:
            return
        self.frames.append((self.grab(), self.app.palette.name == "claro", self.caption))
        self.app.after(max(1, round(1000 / FPS - (time.perf_counter() - t) * 1000)), self.tick)

    def mark(self, card, x: float, y: float) -> None:
        self.click = (card.winfo_x() + x, card.winfo_y() + y, time.time())


def main() -> None:
    """Una grabación por idioma, cada una en su proceso: la interfaz sale entera en ese idioma."""
    if "--solo" in sys.argv:
        record(sys.argv[sys.argv.index("--solo") + 1])
        return
    for lang in LANGS:
        subprocess.run([sys.executable, __file__, *sys.argv[1:2], "--solo", lang], check=True)


def record(lang: str) -> None:
    app_mod.ctypes.windll.shcore.SetProcessDpiAwareness(2)
    app_mod.theme.current = lambda: app_mod.theme.DARK
    app = demo.make_app(lang)
    rec = Recorder(app)
    claude, chats, cerebro = app.cards["claude"], app.cards["claude_chats"], app.cards["cerebro"]

    def say(text):
        rec.caption = text

    def toggle(card, text):
        say(text)
        rec.mark(card, 60, 26)
        card.toggle_expanded()

    def tap(key, x, y, text):
        say(text)
        rec.mark(cerebro, x, y)
        cerebro._act(key)

    def palette(pal, text):
        say(text)
        app_mod.theme.current = lambda: pal
        app.palette = pal
        for card in app.cards.values():
            card.retheme()

    def shot(name):
        if lang == "es":  # las capturas sueltas son para la documentación, que está en español
            rec.grab().crop((0, 0, rec.x1 - rec.x0, rec.y1 - rec.y0)).save(OUT / name, optimize=True)

    def later():
        """Para la portada: la misma tarea, 42 minutos después."""
        rec.recording = False
        demo.running["desde"] -= timedelta(minutes=42)
        for w in app.wakers:
            w.set()

    steps = [
        (1.5, lambda: (say("live"), rec.tick())),
        (4.5, lambda: shot("demo-oscuro.png")),
        (5.0, lambda: toggle(claude, "expand")),
        (8.5, lambda: toggle(chats, "detail")),
        (11.5, lambda: shot("demo-desplegado.png")),
        (12.0, lambda: (toggle(claude, "back"), toggle(chats, "back"))),
        (14.5, lambda: tap("empezar:0", 25, 128, "start")),
        (15.8, lambda: tap("empezar:0", 25, 128, "start")),
        (18.0, lambda: shot("demo-en-marcha.png")),
        (19.5, lambda: palette(app_mod.theme.LIGHT, "theme")),
        (21.5, lambda: shot("demo-claro.png")),
        (23.0, lambda: palette(app_mod.theme.DARK, "end")),
        (25.5, later),
        (27.0, lambda: hero(app, lang)),
        (28.5, app.destroy),
    ]
    for at, fn in steps:
        app.after(int(at * 1000), fn)
    app.mainloop()
    save([captioned(*f, LANGS.index(lang)) for f in rec.frames], f"demo-{lang}")
    print(f"{lang}: {len(rec.frames)} fotogramas")


def captioned(img: Image.Image, light: bool, key: str, lang: int) -> Image.Image:
    img = img.copy()
    ImageDraw.Draw(img).text((PAD, img.height - CAPTION_H + 12), CAPTIONS[key][lang],
                             font=ImageFont.truetype("segoeui.ttf", 21), fill=(20, 30, 44) if light else (235, 240, 248))
    return img


def hero(app, only: str) -> None:
    """Portada de 1280x640 (la medida que pide GitHub para redes): el escritorio a la izquierda, libre; las tarjetas, a la derecha."""
    w, h = 1280, 640
    shots = {k: ImageGrab.grab(window=c.hwnd()).convert("RGB") for k, c in app.cards.items()}
    base = Image.new("RGB", (w, h))
    px = base.load()
    for y in range(h):
        for x in range(w):
            t = (x / w + y / h) / 2
            px[x, y] = tuple(round(a + (b - a) * t) for a, b in zip((17, 24, 45), (44, 74, 104)))
    glow = Image.new("RGB", (w, h))  # dos luces suaves, como un fondo de pantalla
    g = ImageDraw.Draw(glow)
    g.ellipse((-180, 330, 460, 900), fill=(40, 70, 140))
    g.ellipse((760, -260, 1420, 300), fill=(30, 110, 120))
    glow = glow.filter(ImageFilter.GaussianBlur(140))
    base = Image.blend(base, Image.eval(glow, lambda v: min(255, v * 2)), 0.35)
    x1, x2, y0 = 536, 892, 74
    place = [("cerebro", x1, y0), ("claude", x1, y0 + 252), ("baterias", x2, y0), ("sistema", x2, y0 + 126),
             ("claude_chats", x2, y0 + 252)]
    shadow = Image.new("L", (w, h), 0)
    for k, x, y in place:
        ImageDraw.Draw(shadow).rounded_rectangle((x, y + 8, x + shots[k].width, y + 8 + shots[k].height), 12, fill=120)
    base.paste((4, 8, 18), (0, 0), shadow.filter(ImageFilter.GaussianBlur(14)))
    for k, x, y in place:
        base.paste(shots[k], (x, y), rounded(shots[k].size, 9))
    for lang, (title, sub) in [(only, HERO[only])]:
        img = base.copy()
        d = ImageDraw.Draw(img)
        big, mid, small = (ImageFont.truetype(f, n) for f, n in (("seguisb.ttf", 54), ("segoeui.ttf", 21), ("seguisb.ttf", 23)))
        y = 320 - (34 + 28 + 64 * len(title) + 22 + 30 * len(sub)) // 2
        d.text((56, y), "DeskGlance", font=small, fill=(184, 216, 107))
        y += 62
        for line in title:
            d.text((54, y), line, font=big, fill=(255, 255, 255))
            y += 64
        y += 22
        for line in sub:
            d.text((56, y), line, font=mid, fill=(190, 203, 222))
            y += 30
        img.save(OUT / f"hero-{lang}.png", optimize=True)


def save(frames: list[Image.Image], name: str) -> None:
    w, h = frames[0].size
    if sys.argv[1] != "--solo":
        ff = subprocess.Popen([sys.argv[1], "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                               "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                               "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                               str(OUT / f"{name}.mp4")], stdin=subprocess.PIPE)
        for f in frames:
            ff.stdin.write(f.tobytes())
        ff.stdin.close()
        if ff.wait():
            sys.exit("ffmpeg falló")
    small = [f.resize((w * 4 // 5, h * 4 // 5), Image.LANCZOS) for f in frames[::2]]
    # Una sola paleta para todo el GIF (de un fotograma oscuro y uno claro): sin parpadeo de colores.
    both = Image.new("RGB", (small[0].width * 2, small[0].height))
    both.paste(small[len(small) // 3], (0, 0))
    both.paste(small[int(len(small) * 0.85)], (small[0].width, 0))
    pal = both.quantize(255)
    gif = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in small]
    gif[0].save(OUT / f"{name}.gif", save_all=True, append_images=gif[1:], duration=2000 // FPS, loop=0, optimize=True)


if __name__ == "__main__":
    main()
