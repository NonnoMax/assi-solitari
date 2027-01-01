# Analizzatore Solitari

*[Read this in English](README.md)*

**ASSI: Analizza, Simula, Sperimenta, Inventa.**

Un programma gratuito che gioca migliaia di partite di un solitario e dice quanto spesso riesce. Ha 368
giochi pronti, si può giocare anche a mano, e con il wizard si descrive un solitario nuovo senza
programmare.

![Finestra principale: elenco dei giochi, parametri e statistiche dopo un'analisi](docs/source/_static/schermate/finestra_principale.png)

## Che cosa fa

* **Analizza**: percentuale di vittorie, intervallo di confidenza e distribuzione delle carte rimaste, su quante partite vuoi.
* **Rigioca**: la partita vinta, la migliore e la peggiore, mossa per mossa, su un tavolo disegnato.
* **Confronta i modi di giocare**: 17 motori, dalle regole semplici alla ricerca Monte Carlo, sugli stessi mazzi.
* **Fa giocare a mano**: con suggerimenti, annulla e il motivo per cui una mossa è vietata.
* **Costruisce solitari nuovi**: nel wizard descrivi il tavolo, la distribuzione e le mosse; il gioco lo scrive il programma.

Il programma è in italiano e in inglese. All'inizio usa la lingua del computer; si cambia in
**Opzioni → Lingua**.

## Quale versione

| Versione | Adatta per |
|---|---|
| [Pagina web](https://nonnomax.github.io/assi-solitari/) | provare, giocare a mano, costruire un solitario; niente da scaricare |
| Portatile per Windows (10 o 11, a 64 bit) | analisi lunghe, tutte le funzioni |
| Portatile per Linux, AppImage (a 64 bit) | analisi lunghe, tutte le funzioni |
| Portatile per Mac (macOS 14.4 o successivo, Apple o Intel) | analisi lunghe, tutte le funzioni |

I file sono nella pagina [Releases](../../releases). Non si installa nulla: Python e le librerie sono già
dentro, e per togliere il programma si cancella la sua cartella.

* **Windows**: estrai tutto lo zip, poi doppio clic su `Avvia Analizzatore.bat`. Windows può avvisare
  perché il programma non è firmato: *Ulteriori informazioni* → *Esegui comunque*.
* **Linux, portatile**: estrai l'archivio e avvia `Avvia Analizzatore.sh`.
* **Linux, AppImage**: rendi il file eseguibile e fai doppio clic.
* **Mac**: estrai l'archivio e, se il Mac blocca l'avvio, in Terminale scrivi `xattr -dr com.apple.quarantine `, trascina la cartella e
  premi Invio; poi doppio clic su `Avvia Analizzatore.command`. La versione per processore Intel non è
  ancora stata provata.

Il programma non manda niente da solo: partite, note e giochi restano sul tuo computer o nel tuo browser.
L'intelligenza artificiale è facoltativa: una chat qualsiasi può aiutarti a trascrivere le regole di un
solitario nuovo, se vuoi.

## La guida

La guida completa è in **Aiuto → Documentazione**, dentro il programma: primi passi, statistiche, confronto
dei motori, wizard, glossario.

## Partire dal codice

Serve Python 3.14.

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

Su Windows l'ambiente si crea con `py -3.14 -m venv .venv`; i comandi sono poi `.venv\Scripts\pip` e
`.venv\Scripts\python`. Su Linux, se la finestra non si apre e il terminale nomina «xcb-cursor», serve
`sudo apt install libxcb-cursor0`. Con `main.py --web` lo stesso
programma si apre nel browser, solo su questo computer.

Per generare la guida (in `docs/build/html`, in inglese in `en/`):

```bash
.venv/bin/pip install -r docs/requirements.txt
cd docs && make html
```

**Il codice è in italiano**, nomi e commenti compresi, e resta così.

## Segnalare un problema, proporre un gioco

Segnalazioni e giochi sono benvenuti, in italiano o in inglese: vedi [CONTRIBUTING.it.md](CONTRIBUTING.it.md).

## Licenza

© 2026 NonnoMax. [GNU General Public License, versione 3](LICENSE). Componenti di altri, con le loro licenze:
[THIRD_PARTY.md](THIRD_PARTY.md).

Le carte da gioco sono di pubblico dominio: di Byron Knoll e da *Public Domain and CC0 Playing Cards* di
AustinGabriel.
