"""
core/archivio_partite.py
========================
Colonne, righe e riepiloghi del «Database Partite» come si leggono: gli stessi nella finestra
dell'applicazione (``ui/finestra_db_partite.py``) e nella pagina web (``web/archivio.py``).
I dati stanno in ``core/db_partite.py``. Qui non c'è nulla di Qt.
"""
from core import db_partite, percorsi
from core.lingua import testi, tr, trn

#: riepilogo di un piano: per ogni gioco il livello di look-ahead con più vittorie
COLONNE_PIANO = testi(("Gioco", "Mazzo", "Look-ahead", "Partite", "Vinte", "% vinte", "IC 95%", "Media",
                      "Mediana", "Tempo (s)", "Motore", "Seme", "Data"))
COLONNE_GIOCHI = testi(("Gioco", "Giocate a mano", "Vinte", "% vinte", "Salvate", "Analisi", "Ultima"))
COLONNE_MANO = testi(("Data", "Mazzo", "Esito", "Mosse", "Risultato"))
COLONNE_SALVATE = testi(("Nome", "Salvata il", "Mazzo", "Mosse", "Risultato", "Esito"))
COLONNE_ANALISI = testi(("Data", "Mazzo", "Look-ahead", "Partite", "Vinte", "% vinte", "IC 95%", "Media",
                        "Mediana", "Tempo (s)", "Motore", "Seme", "Piano", "Note"))


def _numero(valore, formato="{}") -> str:
    return "-" if valore is None else formato.format(valore)


def righe_analisi(voce: dict) -> list[tuple]:
    """Le righe di tabella di un'analisi, una per livello di look-ahead."""
    righe = []
    for s in voce["statistiche"]:
        ic = (f"{s['pct_min']:.1f}–{s['pct_max']:.1f}"
              if s.get("pct_min") is not None and s.get("pct_max") is not None else "-")
        righe.append((
            db_partite.data_leggibile(voce["data"]),
            db_partite.mazzo_leggibile(voce["parametri"].get("mazzo")) or "-",
            str(s.get("lookahead", "-")) + (f" · R{s['n_round']}" if s.get("ciclo_round") else "")
            + (" · " + tr("tutte vinte: ciclo fermato") if s.get("ciclo_fermato") else ""),
            _numero(s.get("n")),
            _numero(s.get("vinte")),
            _numero(s.get("pct_vinte"), "{:.1f}"),
            ic,
            _numero(s.get("media_tutte"), "{:.1f}"),
            _numero(s.get("mediana_tutte"), "{:g}"),
            _numero(s.get("tempo"), "{:.1f}"),
            str(s.get("motore") or "-"),
            str(s.get("seme") or voce["parametri"].get("_seme") or "-"),
            voce.get("piano") or "-",
            tr("interrotta") if voce["interrotta"] else "",
        ))
    return righe


def riga_migliore(voce: dict) -> dict | None:
    """Il livello di look-ahead di un'analisi con più vittorie (a parità, il look-ahead minore)."""
    def livello(s) -> int:
        try:
            return int(s.get("lookahead") or 0)
        except (TypeError, ValueError):
            return 0

    return max(voce["statistiche"], default=None, key=lambda s: (s.get("vinte") or 0, -livello(s)))


def righe_piano(voci: list[dict]) -> list[tuple]:
    """Le righe del riepilogo di un piano, una per gioco, dal livello migliore dell'analisi."""
    righe = []
    for voce in voci:
        s = riga_migliore(voce)
        if s is None:
            righe.append((voce["nome"],) + ("-",) * 11 + (db_partite.data_leggibile(voce["data"]),))
            continue
        base = righe_analisi({**voce, "statistiche": [s]})[0]      # Data … Seme, Piano, Note
        righe.append((voce["nome"],) + base[1:12] + (base[0],))
    return righe


def righe_giochi(voci: list[dict]) -> list[tuple]:
    """Le righe della tabella dei giochi, da ``db_partite.riepilogo``."""
    return [(v["nome"], v["giocate"], v["vinte"],
             f"{100 * v['vinte'] / v['giocate']:.1f}" if v["giocate"] else "-",
             v.get("salvate", 0), v["analisi"], db_partite.data_leggibile(v["ultima"]))
            for v in voci]


def righe_mano(partite: list[dict]) -> list[tuple]:
    return [(db_partite.data_leggibile(p["data"]), db_partite.mazzo_leggibile(p["mazzo"]) or "-",
             tr("Vinta") if p["vinta"] else tr("Non vinta"), p["mosse"], _numero(p["risultato"]))
            for p in partite]


def righe_salvate(salvate: list[dict]) -> list[tuple]:
    return [(v["titolo"], db_partite.data_leggibile(v["data"]), 
             db_partite.mazzo_leggibile(db_partite.nome_mazzo(len(v["carte"]))),
             v["mosse"], _numero(v["risultato"]), tr("Vinta") if v["vinta"] else "") for v in salvate]


def titolo_analisi(voce: dict) -> str:
    """Un'analisi in una riga, per sceglierla nella scheda Frequenze."""
    partite = max((s.get("n") or 0 for s in voce["statistiche"]), default=0)
    livelli = ", ".join(str(s.get("lookahead", "-")) + (f"·R{s['n_round']}" if s.get("ciclo_round") else "")
                        for s in voce["statistiche"])
    mazzo = db_partite.mazzo_leggibile(voce["parametri"].get("mazzo"))
    return (f"{db_partite.data_leggibile(voce['data'])}  ·  " + (f"{mazzo}  ·  " if mazzo else "")
            + trn("{n} partita", "{n} partite", partite) + f"  ·  look-ahead {livelli}"
            + ("  ·  " + tr("interrotta") if voce["interrotta"] else ""))


def totali(voci: list[dict], piano: str | None = None, dove: bool = True) -> str:
    """La riga di riepilogo in alto; `dove`: anche il percorso del file."""
    if piano and piano != db_partite.SENZA_PIANO:
        testo = tr("Piano «{piano}»  ·  Giochi: {giochi}  ·  per ogni gioco il livello di look-ahead con più "
                   "vittorie", piano=piano, giochi=len(voci))
    else:
        giocate, vinte, analisi, salvate = (sum(v.get(k, 0) for v in voci)
                                            for k in ("giocate", "vinte", "analisi", "salvate"))
        testo = tr("Giochi: {giochi}  ·  partite a mano: {giocate} (vinte {vinte})  ·  salvate: {salvate}  ·  "
                   "analisi automatiche: {analisi}", giochi=len(voci), giocate=giocate, vinte=vinte,
                   salvate=salvate, analisi=analisi)
    return testo + (f"  ·  {percorsi.mostra(db_partite.file_db())}" if dove else "")
