"""Graba el GIF, el vídeo y las capturas del README a partir del modo demo (scripts/demo.py).

    python scripts/grabar_demo.py [ruta\\a\\ffmpeg.exe]    -> docs/img/demo.gif, capturas y, con ffmpeg, demo.mp4

Le pide a Windows la imagen de cada tarjeta por separado (PrintWindow) y las coloca sobre un fondo liso en la
posición que les ha dado la rejilla. Así nunca sale el escritorio ni las ventanas de quien graba.

Herramienta de documentación: necesita Pillow. halo-desk no la usa ni la necesita (ADR-0002).
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageGrab

import demo
from demo import app_mod

OUT = Path(__file__).resolve().parent.parent / "docs" / "img"
FPS = 10
PAD, CAPTION_H = 28, 64
BG_DARK, BG_LIGHT = (38, 52, 72), (196, 210, 226)


class Recorder:
    def __init__(self, app) -> None:
        self.app = app
        self.frames: list[Image.Image] = []
        self.caption = ""
        self.click: tuple[float, float, float] | None = None  # x, y en pantalla y momento
        self.font = ImageFont.truetype("segoeui.ttf", 21)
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
            mask = Image.new("L", shot.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, shot.width - 1, shot.height - 1), 9, fill=255)
            img.paste(shot, (card.winfo_x() - self.x0, card.winfo_y() - self.y0), mask)
        d = ImageDraw.Draw(img)
        if self.click and time.time() - self.click[2] < 0.6:
            x, y = self.click[0] - self.x0, self.click[1] - self.y0
            d.ellipse((x - 15, y - 15, x + 15, y + 15), outline=(255, 255, 255), width=4)
        d.text((PAD, img.height - CAPTION_H + 12), self.caption, font=self.font,
               fill=(20, 30, 44) if light else (235, 240, 248))
        return img

    def tick(self) -> None:
        self.frames.append(self.grab())
        self.app.after(int(1000 / FPS), self.tick)

    def mark(self, card, x: float, y: float) -> None:
        self.click = (card.winfo_x() + x, card.winfo_y() + y, time.time())


def main() -> None:
    app_mod.ctypes.windll.shcore.SetProcessDpiAwareness(2)
    app_mod.theme.current = lambda: app_mod.theme.DARK
    app = demo.make_app()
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
        rec.grab().crop((0, 0, rec.x1 - rec.x0, rec.y1 - rec.y0)).save(OUT / name, optimize=True)

    steps = [
        (1.5, lambda: (say("Widgets fijos en el escritorio de Windows, con datos en vivo"), rec.tick())),
        (4.5, lambda: shot("demo-oscuro.png")),
        (5.0, lambda: toggle(claude, "Un clic despliega una tarjeta y las demás se recolocan solas")),
        (8.5, lambda: toggle(chats, "Cada tarjeta enseña más detalle al desplegarse")),
        (11.5, lambda: shot("demo-desplegado.png")),
        (12.0, lambda: (toggle(claude, "Al recogerlas, todo vuelve a su sitio"), toggle(chats, rec.caption))),
        (14.5, lambda: tap("empezar:0", 25, 128, "Empezar una tarea: dos toques, para no hacerlo sin querer")),
        (15.8, lambda: tap("empezar:0", 25, 128, rec.caption)),
        (18.0, lambda: shot("demo-en-marcha.png")),
        (19.5, lambda: palette(app_mod.theme.LIGHT, "Sigue el tema claro u oscuro de Windows")),
        (21.5, lambda: shot("demo-claro.png")),
        (23.0, lambda: palette(app_mod.theme.DARK, "halo-desk · Python y la API de Windows, sin librerías de terceros")),
        (25.5, app.destroy),
    ]
    for at, fn in steps:
        app.after(int(at * 1000), fn)
    app.mainloop()
    save(rec.frames)


def save(frames: list[Image.Image]) -> None:
    w, h = frames[0].size
    if len(sys.argv) > 1:
        ff = subprocess.Popen([sys.argv[1], "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                               "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                               "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                               str(OUT / "demo.mp4")], stdin=subprocess.PIPE)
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
    gif[0].save(OUT / "demo.gif", save_all=True, append_images=gif[1:], duration=2000 // FPS, loop=0, optimize=True)
    print(f"{len(frames)} fotogramas")


if __name__ == "__main__":
    main()
