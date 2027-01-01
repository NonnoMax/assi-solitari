# Solitaire Analyzer

*[Leggi in italiano](README.it.md)*

**ACES: Analyze, Create, Experiment, Simulate.**

A free program that plays card solitaires thousands of times and tells you how often they can be won.
It comes with 368 ready-made games, you can play them by hand too, and a wizard lets you describe a
new solitaire without programming.

![Main window: list of games, parameters and statistics after an analysis](docs/source/_static/schermate/finestra_principale.en.png)

## What it does

* **Analyzes**: win rate, confidence interval and distribution of the cards left, on as many deals as you like.
* **Replays**: the won deal, the best and the worst one, move by move, on a drawn table.
* **Compares ways of playing**: 17 engines, from simple rules to Monte Carlo search, on the same decks.
* **Lets you play by hand**: with hints, undo and the reason why a move is not allowed.
* **Builds new solitaires**: in the wizard you describe the table, the deal and the moves; the program writes the game.

The program is in English and Italian. The language of the computer is used at first; change it in
**Options → Language**.

## Which version

| Version | Best for |
|---|---|
| [Web page](https://nonnomax.github.io/assi-solitari/) | trying, playing by hand, building a solitaire; nothing to download |
| Portable for Windows (10 or 11, 64-bit) | long analyses, all the functions |
| Portable for Linux, AppImage (64-bit) | long analyses, all the functions |
| Portable for Mac (macOS 14.4 or later, Apple or Intel) | long analyses, all the functions |

The files are on the [Releases](../../releases) page. Nothing gets installed: Python and the libraries are
inside, and to remove the program you delete its folder.

* **Windows**: extract the whole zip, then double-click `Avvia Analizzatore.bat`. Windows may warn you
  because the program is not signed: *More info* → *Run anyway*.
* **Linux, portable**: extract the archive and run `Avvia Analizzatore.sh`.
* **Linux, AppImage**: make the file executable and double-click it.
* **Mac**: extract the archive and, if the Mac blocks it, in Terminal type `xattr -dr com.apple.quarantine `, drag the folder in and
  press Enter; then double-click `Avvia Analizzatore.command`. The version for Intel processors has not
  been tried yet.

The program sends nothing on its own: your deals, notes and games stay on your computer or in your
browser. Artificial intelligence is optional: any chat can help you transcribe the rules of a new
solitaire, if you want.

## The guide

The full guide is in **Help → Documentation**, inside the program: first steps, statistics, comparison
of the engines, wizard, glossary.

## Running from the source code

You need Python 3.14.

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

On Windows create the environment with `py -3.14 -m venv .venv`; the commands are then `.venv\Scripts\pip` and
`.venv\Scripts\python`. On Linux, if the window does not open and the terminal mentions «xcb-cursor», run
`sudo apt install libxcb-cursor0`. With `main.py --web` the same
program opens in the browser, only on your computer.

To generate the guide (in `docs/build/html`, in English in `en/`):

```bash
.venv/bin/pip install -r docs/requirements.txt
cd docs && make html
```

**The code is in Italian**, names and comments included, and will stay so. The Glossary page of the guide
gives the English for the solitaire words.

## Reporting a problem, proposing a game

Reports and games are welcome, in English or Italian: see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

© 2026 NonnoMax. [GNU General Public License, version 3](LICENSE). Components by others, with their licenses:
[THIRD_PARTY.md](THIRD_PARTY.md).

The playing cards are in the public domain: by Byron Knoll and from *Public Domain and CC0 Playing Cards* by
AustinGabriel.
