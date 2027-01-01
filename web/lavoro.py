"""
web/lavoro.py
=============
Un'analisi o un replay in un processo a parte, avviato dal server (``web/server.py``):
il server resta pronto, e fermare un'analisi non tocca le altre.

Sull'ingresso arriva una riga JSON ``{"gioco", "params", "area", "file", "opzioni"}`` (``file`` solo
per un gioco in prova dal wizard, che non è installato; ``opzioni``: le scelte della pagina; con
``confronto`` i ``params`` sono le scelte di ``web/confronto.py``); poi, se serve, la riga ``stop``. Quando l'ingresso si chiude il server non c'è più e il processo finisce subito.
Sull'uscita va una riga JSON ``[nome, dati]`` per ogni notizia (``core/esecuzione.py``).
Nella pagina senza server :func:`svolgi` si chiama direttamente (``web/nel_browser.py``).
"""
import json
import os
import sys
import threading
import time

#: secondi tra due notizie sull'avanzamento
PASSO_PROGRESSO = 0.15


def svolgi(richiesta: dict, manda, fermo=lambda: False):
    """L'analisi o il replay della richiesta; ogni notizia va a ``manda(nome, dati)``."""
    from core import giochi_installati, impostazioni
    from core.esecuzione import Esecuzione
    from core.motori_bt import giocabile_dai_motori
    from core.catalogo_giochi import classe_del_gioco
    from core.resoconto import colonne_del_gioco, righe_statistica
    from web import tavolo

    if richiesta.get("file"):
        modulo = giochi_installati.esegui(richiesta["file"])
    else:
        modulo = giochi_installati.modulo(richiesta["gioco"])
    # nel browser il processo è uno solo: una prova può avere lo stesso nome di un gioco installato
    giochi_installati.registra_tavolo(modulo)
    params = richiesta["params"]
    if richiesta.get("confronto"):
        from web import confronto
        with impostazioni.solo_qui(richiesta.get("opzioni") or {}):
            confronto.gioca(modulo, params, manda, fermo)
        manda("fine", {"interrotta": fermo()})
        return
    if params.get("_mazzo_fisso"):
        params["_mazzo_fisso"] = [tuple(c) for c in params["_mazzo_fisso"]]
    colonne = [(c, f) for c, _, f in
               colonne_del_gioco(modulo.GIOCO_INFO, giocabile_dai_motori(classe_del_gioco(modulo)))]
    snapshots = []
    ultimo = 0.0
    fallito = False

    def emetti(nome, *a):
        nonlocal ultimo, fallito
        if nome == "progresso":
            ora = time.monotonic()
            if a[0] >= a[1] or ora - ultimo >= PASSO_PROGRESSO:
                ultimo = ora
                manda("progresso", a)
        elif nome == "riga":
            manda("riga", a)
        elif nome == "riga_stat":
            if params.get("_mazzo_fisso"):
                return              # il replay non tocca le statistiche
            dati = a[0]
            celle = []
            for chiave, formato in colonne:
                v = dati.get(chiave)
                try:
                    celle.append("-" if v is None else formato.format(v))
                except (ValueError, TypeError):
                    celle.append(str(v))
            manda("stat", {"celle": celle, "dati": dati})
            for riga in righe_statistica(dati):
                manda("riga", riga)
        elif nome == "distribuzione":
            manda("serie", {"label": a[0], "dati": sorted(a[1].items()), "colore": a[2]})
        elif nome == "mazzo_vinto":
            d = a[0]
            manda("notevole", {"tipo": d[0], "mazzo": d[1], "lk": d[2],
                               "n_round": d[4] if len(d) > 4 else None})
        elif nome == "partita":
            snapshots.append(a[0])
        elif nome == "errore":
            fallito = True
            manda("errore", a[0])

    with impostazioni.solo_qui(richiesta.get("opzioni") or {}):
        Esecuzione(modulo, params, emetti, fermo).esegui()
        if snapshots and not fallito:       # qui dentro: i nomi dei contatori sono nella lingua della pagina
            manda("tavolo", tavolo.prepara(snapshots, *richiesta.get("area") or (900, 600)))
    if not fallito:
        manda("fine", {"interrotta": fermo()})


def main() -> int:
    # quello che stampano i giochi non deve mescolarsi alle notizie
    uscita = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    sys.stdout = sys.stderr if sys.stderr is not None else open(os.devnull, "w")
    ingresso = open(0, encoding="utf-8", closefd=False)
    richiesta = json.loads(ingresso.readline())
    fermato = threading.Event()

    def ascolta():
        for riga in ingresso:
            if riga.strip() == "stop":
                fermato.set()
        os._exit(1)                 # ingresso chiuso: il server non c'è più

    threading.Thread(target=ascolta, daemon=True).start()

    def manda(nome, dati=None):
        uscita.write(json.dumps([nome, dati], ensure_ascii=False, default=str) + "\n")
        uscita.flush()

    svolgi(richiesta, manda, fermato.is_set)
    uscita.flush()
    os._exit(0)                     # senza aspettare il thread fermo sull'ingresso


if __name__ == "__main__":
    main()
