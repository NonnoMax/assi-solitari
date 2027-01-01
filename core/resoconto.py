"""
core/resoconto.py
=================
Come si raccontano i risultati di un'analisi: righe del Log e colonne della tabella
Statistiche. Senza interfaccia: serve all'applicazione e alla versione web.
"""
from core.lingua import tr, trn
from core.output_config import METRICHE_CONFRONTO
from core.statistiche import MINIMO_SIGNIFICATIVO


def colonne_del_gioco(info: dict, con_motore: bool) -> list:
    """Le colonne ``(chiave, titolo, formato)`` che hanno senso per il gioco."""
    colonne = info["output"].colonne_tabella
    chiavi = [p.get("chiave") for p in info.get("input", []) if isinstance(p, dict)]
    if "n_round" not in chiavi:
        colonne = [c for c in colonne if c[0] != "n_round"]
        if "lookahead_max" not in chiavi:
            # Gioco deterministico senza ribaltamenti: un solo livello, niente confronto
            colonne = [c for c in colonne if c[0] not in METRICHE_CONFRONTO]
    if not con_motore:
        # Il gioco non può usare i motori BT: colonna sempre vuota
        colonne = [c for c in colonne if c[0] != "motore"]
    return colonne


def _ribaltamenti(n: int) -> str:
    return trn("{n} ribaltamento", "{n} ribaltamenti", n)


def righe_statistica(dati: dict) -> list[tuple[str, str]]:
    """
    Riassume nel Log la riga di statistiche di un livello: % vinte con
    intervallo di confidenza, media e mediana su tutte le partite, partite
    necessarie per ±2 punti e, dal secondo livello di look-ahead, il
    confronto appaiato col livello precedente (test di McNemar).
    """
    righe = []

    def aggiungi(testo, tag):
        righe.append((testo, tag))

    lk = dati.get("lookahead", "-")
    if isinstance(lk, int):
        etichetta = f"LK {lk}"
    else:
        etichetta = tr("Risultati") if lk in ("-", None) else str(lk)
    nr = dati.get("n_round")
    ciclo_nr = bool(dati.get("ciclo_round")) and nr is not None
    if ciclo_nr:   # ciclo sui ribaltamenti: ogni riga è un valore di n_round
        suffisso = _ribaltamenti(nr)
        etichetta = suffisso if lk in ("-", None) else f"{etichetta} · {suffisso}"
    if dati.get("pct_min") is not None:
        riga = tr("{livello}: {vinte}/{n} vinte = {pct:.1f}% (IC 95%: {minimo:.1f}–{massimo:.1f}%)",
                  livello=etichetta, vinte=dati.get("vinte", 0), n=dati.get("n", 0),
                  pct=dati.get("pct_vinte", 0), minimo=dati["pct_min"], massimo=dati["pct_max"])
    else:
        riga = f"{etichetta}: " + trn("{n} partita", "{n} partite", dati.get("n", 0))
    if dati.get("media_tutte") is not None:
        riga += tr("; su tutte le partite media {media:.1f}, mediana {mediana:g}",
                   media=dati["media_tutte"], mediana=dati["mediana_tutte"])
    aggiungi(riga + "\n", "info")
    if dati.get("partite_2pt") is not None:
        aggiungi("   " + tr("Partite necessarie per ±2 punti: {n}", n=dati["partite_2pt"]) + "\n", "muted")
    if dati.get("memoria_mb") is not None:
        tempo = dati.get("tempo")
        memoria = tr("memoria del programma (picco): {mb:.0f} MB", mb=dati["memoria_mb"])
        if isinstance(tempo, (int, float)):
            memoria = tr("Tempo {secondi:.1f} s, {memoria}", secondi=tempo, memoria=memoria)
        aggiungi(f"   {memoria}\n", "muted")
    if dati.get("soglie"):
        righe.extend(righe_soglie(etichetta, dati))
    if "esito_confronto" in dati:
        qui = etichetta
        if dati.get("confronto_su") == "ribaltamenti" and ciclo_nr:
            # il confronto è col valore di ribaltamenti precedente, a parità di livello
            prec = _ribaltamenti(nr - 1)
        elif isinstance(lk, int):
            prec = f"LK {lk - 1}" + (f" · {suffisso}" if ciclo_nr else "")
        else:
            prec = tr("il livello precedente")
        metodo = tr("binomiale esatto") if dati.get("metodo_mcnemar") == "esatto" else tr("chi quadro")
        aggiungi(
            "   " + tr("Confronto con {prec} sugli stessi mazzi: vinti solo da {qui} {solo_qui}, solo da {prec} "
                       "{solo_prec}, da entrambi {entrambi}, da nessuno {nessuno} — McNemar ({metodo}) "
                       "p = {p:.3g}: {esito}", prec=prec, qui=qui, solo_qui=dati["solo_qui"],
                       solo_prec=dati["solo_prec"], entrambi=dati["entrambi"], nessuno=dati["nessuno"],
                       metodo=metodo, p=dati["p_mcnemar"], esito=tr(dati["esito_confronto"])) + "\n",
            "win" if dati["esito_confronto"].startswith("migliora") else "muted")
    return righe


def righe_soglie(etichetta: str, dati: dict) -> list[tuple[str, str]]:
    """Tabella del ciclo sulle soglie di un livello di statistiche."""
    out = []

    def aggiungi(testo, tag):
        out.append((testo, tag))

    righe = dati["soglie"]
    aggiungi("   " + tr("Vittorie per soglia, {livello} (le altre statistiche usano la soglia del gioco, {soglia}):",
                        livello=etichetta, soglia=dati["soglia_gioco"]) + "\n", "info")
    for r in righe:
        if not r["vinte"]:          # oltre nessuno vince: basta dirlo una volta
            aggiungi("   " + tr("Da {soglia} punti in su: mai vinta.", soglia=r["soglia"]) + "\n", "muted")
            break
        if r["significativa"]:
            nota = tr("significativa")
        elif r["partite_servono"]:
            nota = tr("non significativa: servono circa {n} partite", n=r["partite_servono"])
        else:
            nota = tr("non valutabile: sempre vinta")
        aggiungi(
            "   " + tr("{soglia:>5} punti: {vinte:>7} vinte = {pct:6.2f}% (IC 95%: {minimo:.2f}–{massimo:.2f}%)  {nota}",
                       soglia=r["soglia"], vinte=r["vinte"], pct=r["pct"], minimo=r["pct_min"],
                       massimo=r["pct_max"], nota=nota) + "\n",
            "win" if r["significativa"] else "muted")
    buone = [r["soglia"] for r in righe if r["significativa"]]
    if buone:
        fine = tr("Statistica significativa da {da} a {a} punti (almeno {n} vittorie e {n} sconfitte).",
                  da=min(buone), a=max(buone), n=MINIMO_SIGNIFICATIVO)
    else:
        fine = tr("Nessuna soglia ha una statistica significativa (almeno {n} vittorie e {n} sconfitte).",
                  n=MINIMO_SIGNIFICATIVO)
    aggiungi(f"   {fine}\n", "info")
    return out
