<div align="center">

<img src="docs/img/hero-en.png" alt="DeskGlance: put your empty desktop to work. Cards with battery, system, Claude usage and the current task" width="860">

### [Download for Windows 11](https://github.com/RicardoeeE/deskglance/releases)

Free beta · nothing to install · your data stays on your PC

**English** · [Español](README.es.md)

![Windows 11](https://img.shields.io/badge/Windows-11-0078D4)
![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-2ea44f)
![No telemetry](https://img.shields.io/badge/telemetry-none-2ea44f)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

</div>

## Why

The desktop is the biggest screen space I own, and it was doing nothing: a wallpaper and a few icons. My phone and my iPad already use that
space to tell me things at a glance. My PC did not.

So I set one rule: it has to **live on the desktop, like a folder does, not be one more window**. It never covers what you are doing, never steals
the keyboard and never shows up in the taskbar. Minimize what you have open, and the answers are there.

![The cards in motion: they expand, rearrange themselves and follow the Windows theme](docs/img/demo-en.gif)

<sub>Real cards, made-up data. <a href="docs/img/demo-en.mp4">Watch as MP4</a>.</sub>

## What it answers at a glance

| You wonder… | The card shows |
|---|---|
| Will my mouse last the afternoon? | Battery of the laptop, Bluetooth devices and **Logitech wireless gear, without G HUB** |
| Why is this slow? | CPU, memory, disk and network |
| How much Claude Code have I used? | Tokens in the 5-hour window, by model and by chat, and which chats are getting too long |
| What was I doing, and what comes next? | The task in progress, with its timer, and your next event |

Cards share one grid: same width, same gaps. Open one and the others make room. Light or dark follows Windows.

## Try it

1. Download **DeskGlance.exe** from the [latest beta](https://github.com/RicardoeeE/deskglance/releases) (Windows 11, nothing to install).
2. Open it and minimize your windows: the cards are on the desktop, top right.
3. Right-click any card for everything else: move them, hide the ones you don't want, **Start with Windows**, language, quit.

> The file is not signed, so Windows may say it comes from an unknown publisher. Each download is built by GitHub from this code, and its SHA-256
> is in the release notes. If you would rather not trust it, run it from source.

**From source**, with [Python 3.13](https://www.python.org/downloads/) and no packages to install:

```powershell
git clone https://github.com/RicardoeeE/deskglance
cd deskglance
python scripts\demo.py
```

That opens it with made-up data and leaves your settings alone. For your own data, run `pythonw scripts\deskglance.pyw`.

## Private by design

- No account, no cloud, no telemetry, no administrator rights.
- It only asks your devices for their battery. It never changes their settings.
- It reads Claude Code's local files for token counts, titles and agent descriptions. None of it leaves your computer.
- The task card gets its data from a separate app of mine on the same computer, which is not in this repo. Without it, hide that card from
  the menu; the rest works. To feed it yourself, see the [data format](docs/CONTRATO_WIDGET.md) (Spanish).

## Under the hood

Plain Python and the Windows API, with no third-party packages. Each data source runs on its own thread, so a sleeping mouse never freezes the
rest. It used 50 MB of memory and about 2 % of one core when I measured it, once, on my laptop.

Curious about how it asks a Logitech mouse for its battery, or how a window becomes part of the desktop? Read the
[code guide](docs/GUIA_CODIGO.md) and the [design decisions](docs/DECISIONES.md) (both in Spanish).

## Built with AI, and how

I had the idea, set the rules, chose between mock-ups and tested it with my own devices. **Claude Code wrote most of the code and the docs.**
Logitech readings were checked against G HUB, and start-up with a real reboot. Automated tests cover the maths, the Logitech protocol and the
translations. Nobody else has reviewed it yet.

## Known limits

- Tested on a single Windows 11 laptop. If something looks wrong on yours, [tell me](https://github.com/RicardoeeE/deskglance/issues/new?template=device.yml): it takes a minute.
- It is a beta: expect rough edges. English and Spanish only.
- Claude Code's file format is not public and may change.

## License

[MIT](LICENSE). Independent project, not affiliated with Logitech, Microsoft or Anthropic.
