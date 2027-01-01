"""
tools/confronta_bt.py
=====================
Confronto dei motori di ricerca (``core/motori_bt.py``) a parità di gioco e di mazzi.

Ogni combinazione motore × profondità gioca **gli stessi mazzi** (mescolati con
semi 0, 1, 2… a partire da ``--seme``): le differenze nei risultati vengono solo dal
motore. Per ogni combinazione: vittorie, risultato medio (0 = vittoria, di solito
le carte rimaste), risultato medio delle partite perse, mosse, posizioni esplorate
per mossa, tempo; e il confronto mazzo per mazzo con la prima combinazione
(il riferimento): su quanti mazzi fa meglio, uguale, peggio.

Vale per i giochi S_ generati dal wizard (quelli con ``_valuta`` e le funzioni di
mossa standard); la stessa funzione :func:`confronta` è usata dalla finestra
Strumenti → «Confronta motori BT…» (``ui/finestra_confronto_bt.py``).

Uso:
    .venv/bin/python -m tools.confronta_bt S_Coppie_wiz
    .venv/bin/python -m tools.confronta_bt S_Klondike_wiz --motori gioco,bt_rollout,montecarlo \\
        --profondita 1,2,3 --partite 50 --seme 0 [--csv file.csv]
    .venv/bin/python -m tools.confronta_bt --elenco          # motori e giochi confrontabili
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import random
import statistics
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import percorsi                                        # noqa: E402
from core.motori_bt import MOTORI, regole_casuali, sigla         # noqa: E402
from core.statistiche import ALFA, mcnemar                          # noqa: E402
from core.lingua import tr


def _partita():
    # import ritardato: core.partita_mano carica i motori e il glossario delle regole
    from core import partita_mano
    return partita_mano


def confrontabile(modulo) -> bool:
    """Il gioco si può giocare con i motori: gioco S_ del wizard."""
    from core.motori_bt import giocabile_dai_motori
    return giocabile_dai_motori(_partita().classe_del_gioco(modulo))


def giochi_confrontabili(giochi: dict) -> dict:
    return {n: m for n, m in giochi.items() if confrontabile(m)}


def mazzi(modulo, partite: int, seme: int = 0, scelta_mazzo: str | None = None) -> list:
    """I mazzi del confronto: lo stesso mazzo ordinato mescolato con semi consecutivi."""
    base = sorted(_partita().nuova_partita(modulo, None, scelta_mazzo)._mazzo_orig)
    risultato = []
    for i in range(partite):
        m = list(base)
        random.Random(seme + i).shuffle(m)
        risultato.append(m)
    return risultato


def combinazioni(motori: list[str], profondita: list[int]) -> list[tuple[str, int | None]]:
    """(motore, profondità); i motori che non usano la profondità una volta sola."""
    out = []
    for m in motori:
        if MOTORI[m].usa_profondita:
            out += [(m, p) for p in profondita]
        else:
            out.append((m, None))
    return out


def confronta(modulo, motori: list[str], profondita: list[int], partite: int, seme: int = 0,
              scelta_mazzo: str | None = None, avanzamento=None, stop=None,
              sbircia: bool | None = None, sbircia_scarti: bool | None = None,
              misura_memoria: bool = False, elenco: list | None = None,
              parametri: dict | None = None) -> list[dict]:
    """Gioca ogni mazzo con ogni combinazione e restituisce una riga per partita.

    I mazzi si giocano uno alla volta con tutte le combinazioni, così anche un
    confronto fermato a metà mette a confronto gli stessi mazzi.
    `avanzamento(fatte, totali, riga)` è chiamata dopo ogni partita; `stop()` vera
    ferma il confronto (la partita in corso non conta). `sbircia`, `sbircia_scarti`:
    «Sbircia il tallone» e «Sbircia gli scarti» (None: le opzioni generali).

    Memoria di ogni partita (``memoria_mb``): con `misura_memoria` il picco misurato
    con tracemalloc (2–3 volte più lento), se no la stima di quanto occupano alla
    fine la memoria e le posizioni viste del motore (``core/memoria.py``)."""
    from core.memoria import Picco, stima_mb
    from core.motori_bt import sbircia_scarti as opzione_scarti, sbircia_tallone
    if sbircia is None:
        sbircia = sbircia_tallone()
    if sbircia_scarti is None:
        sbircia_scarti = opzione_scarti()
    from ui.gioco_automatico import GiocatoreAutomatico
    gp = _partita()
    casuali = regole_casuali(gp.config_wizard(modulo))
    # `elenco`: mazzi dati (un mazzo notevole), con i parametri con cui rigiocarli
    if elenco is None:
        elenco = mazzi(modulo, partite, seme, scelta_mazzo)
    combo = combinazioni(motori, profondita)
    totali, fatte, righe = len(elenco) * len(combo), 0, []
    for i, mazzo in enumerate(elenco):
        for motore, prof in combo:
            if stop and stop():
                return righe
            gioco = gp.nuova_partita(modulo, list(mazzo), scelta_mazzo, parametri)
            giocatore = GiocatoreAutomatico(gioco, prof or 1, motore, casuali, sbircia, sbircia_scarti)
            t = time.perf_counter()
            if misura_memoria:
                with Picco() as picco:
                    esito = giocatore.gioca_fino_alla_fine(stop)
                memoria = picco.mb
            else:
                esito = giocatore.gioca_fino_alla_fine(stop)
            durata = time.perf_counter() - t
            if not misura_memoria:
                strutture = [giocatore.viste]
                for m in giocatore.memorie.values():   # la memoria dei mondi a parte
                    strutture.append(m.get("__mondi__", {}))
                    strutture.append({k: v for k, v in m.items() if k != "__mondi__"})
                memoria = stima_mb(*strutture)
            if esito["fermata"]:
                return righe
            riga = {"mazzo": i, "seme": seme + i, "motore": motore,
                    "profondita": prof, "risultato": esito["risultato"],
                    "vinta": esito["vinta"], "mosse": esito["mosse"],
                    "esplorate": esito["esplorate"], "sbircia": sbircia,
                    "sbircia_scarti": sbircia_scarti, "memoria_mb": round(memoria, 3),
                    "memoria_misurata": misura_memoria,
                    "secondi": round(durata, 3)}
            righe.append(riga)
            fatte += 1
            if avanzamento:
                avanzamento(fatte, totali, riga)
    return righe


def etichetta(motore: str, prof) -> str:
    return tr(MOTORI[motore].nome) + (tr(" · profondità {prof}", prof=prof) if prof else "")


def riepilogo(righe: list[dict]) -> list[dict]:
    """Una voce per combinazione, nell'ordine in cui compaiono; il confronto mazzo
    per mazzo è con la prima (il riferimento), solo sui mazzi giocati da entrambe."""
    gruppi: dict[tuple, list[dict]] = {}
    for r in righe:
        gruppi.setdefault((r["motore"], r["profondita"]), []).append(r)
    if not gruppi:
        return []
    chiavi = list(gruppi)
    rif = {r["mazzo"]: r["risultato"] for r in gruppi[chiavi[0]]}
    out = []
    for k in chiavi:
        g = gruppi[k]
        perse = [r["risultato"] for r in g if not r["vinta"]]
        mosse = sum(r["mosse"] for r in g)
        meglio = pari = peggio = 0
        for r in g:
            if r["mazzo"] in rif:
                d = r["risultato"] - rif[r["mazzo"]]
                meglio += d < 0
                pari += d == 0
                peggio += d > 0
        out.append({
            "motore": k[0], "profondita": k[1], "nome": etichetta(*k),
            "partite": len(g),
            "vinte": sum(r["vinta"] for r in g),
            "perc_vinte": 100.0 * sum(r["vinta"] for r in g) / len(g),
            "risultato_medio": statistics.fmean(r["risultato"] for r in g),
            "risultato_sd": statistics.pstdev([r["risultato"] for r in g]) if len(g) > 1 else 0.0,
            "medio_perse": statistics.fmean(perse) if perse else 0.0,
            "mosse_medie": mosse / len(g),
            "esplorate_per_mossa": sum(r["esplorate"] for r in g) / max(1, mosse),
            "secondi_partita": statistics.fmean(r["secondi"] for r in g),
            "memoria_media": statistics.fmean(r.get("memoria_mb", 0.0) for r in g),
            "memoria_max": max(r.get("memoria_mb", 0.0) for r in g),
            "meglio": meglio, "pari": pari, "peggio": peggio,
            "riferimento": k == chiavi[0],
        })
    return out


def migliore_voce(voci: list[dict]) -> dict | None:
    """La combinazione da preferire: più vittorie, poi risultato medio più basso,
    poi meno secondi a partita."""
    return min(voci, key=lambda v: (-v["vinte"], round(v["risultato_medio"], 6),
                                    v["secondi_partita"]), default=None)


def confronto_vittorie(righe: list[dict], a: tuple, b: tuple) -> tuple[int, int, float]:
    """(vinte solo da a, vinte solo da b, p di McNemar) sui mazzi giocati da entrambe."""
    va = {r["mazzo"]: r["vinta"] for r in righe if (r["motore"], r["profondita"]) == a}
    vb = {r["mazzo"]: r["vinta"] for r in righe if (r["motore"], r["profondita"]) == b}
    comuni = va.keys() & vb.keys()
    solo_a = sum(va[m] and not vb[m] for m in comuni)
    solo_b = sum(vb[m] and not va[m] for m in comuni)
    return solo_a, solo_b, mcnemar(solo_a, solo_b)[0]


def mazzi_completi(righe: list[dict], n_combo: int) -> list[dict]:
    """Le sole partite dei mazzi giocati da tutte le combinazioni, così i confronti
    sono alla pari anche se il lavoro è stato fermato a metà."""
    per_mazzo: dict = {}
    for r in righe:
        per_mazzo.setdefault(r["mazzo"], []).append(r)
    return [r for rr in per_mazzo.values() if len(rr) == n_combo for r in rr]


# ── piano di confronto: più giochi, un solo report ────────────────────

def confronta_piano(giochi: dict, motori: list[str], profondita: list[int], partite: int,
                    seme: int = 0, inizio_gioco=None, avanzamento=None, stop=None,
                    **opzioni) -> list[dict]:
    """:func:`confronta` su ogni gioco di `giochi` ({nome: modulo}), uno dopo l'altro.

    `inizio_gioco(i, n, nome)` è chiamata quando comincia il gioco i-esimo (da 1);
    `avanzamento(fatte, totali)` conta le partite di tutto il piano. Un gioco che dà
    errore non ferma gli altri. Restituisce una voce {nome, righe, errore} per ogni
    gioco cominciato; le righe sono solo quelle dei mazzi completi."""
    n_combo = len(combinazioni(motori, profondita))
    per_gioco = partite * n_combo
    totali = per_gioco * len(giochi)
    esiti = []
    for i, (nome, modulo) in enumerate(giochi.items()):
        if stop and stop():
            break
        if inizio_gioco:
            inizio_gioco(i + 1, len(giochi), nome)
        righe: list[dict] = []

        def avanza(fatte, _totali, riga, base=i * per_gioco, righe=righe):
            righe.append(riga)
            if avanzamento:
                avanzamento(base + fatte, totali)

        errore = ""
        try:
            confronta(modulo, motori, profondita, partite, seme, avanzamento=avanza, stop=stop,
                      **opzioni)
        except Exception as e:                 # noqa: BLE001 — finisce nel report
            errore = f"{type(e).__name__}: {e}"
        esiti.append({"nome": nome, "righe": mazzi_completi(righe, n_combo), "errore": errore})
    return esiti


#: un motore proposto non è spuntato in partenza se è più lento del modello di tante volte
LENTEZZA_MASSIMA = 10


def proposte_motori(esiti: list[dict]) -> list[dict]:
    """I giochi del piano in cui il motore migliore non è il motore standard, con quanto
    lo batte: base per scegliere il motore predefinito di ogni gioco.

    `p_vinte` è il test di McNemar sulle vittorie, `p_risultato` lo stesso test sui mazzi
    finiti meglio o peggio (serve nei giochi che non si vincono quasi mai). Il migliore è
    scelto fra molte combinazioni sugli stessi mazzi, quindi per dirlo `sicuro` la soglia
    ALFA si divide per il loro numero (Bonferroni). `consigliato` = sicuro e non troppo lento."""
    proposte = []
    for e in esiti:
        voci = riepilogo(e["righe"])
        top = migliore_voce(voci)
        modelli = [v for v in voci if v["motore"] == "gioco"]
        if top is None or not modelli or top["motore"] == "gioco":
            continue
        rif = min(modelli, key=lambda v: abs((v["profondita"] or 0) - (top["profondita"] or 0)))
        a, b = (top["motore"], top["profondita"]), (rif["motore"], rif["profondita"])
        esito = {k: {r["mazzo"]: r["risultato"] for r in e["righe"]
                     if (r["motore"], r["profondita"]) == k} for k in (a, b)}
        comuni = esito[a].keys() & esito[b].keys()
        meglio = sum(esito[a][m] < esito[b][m] for m in comuni)
        peggio = sum(esito[a][m] > esito[b][m] for m in comuni)
        p_vinte = confronto_vittorie(e["righe"], a, b)[2]
        p_risultato = mcnemar(meglio, peggio)[0] if meglio > peggio else 1.0
        prove = max(1, len(voci) - len(modelli))
        sicuro = min(p_vinte, p_risultato) * prove < ALFA
        lentezza = top["secondi_partita"] / max(rif["secondi_partita"], 1e-6)
        proposte.append({"nome": e["nome"], "top": top, "modello": rif, "meglio": meglio,
                         "peggio": peggio, "p_vinte": p_vinte, "p_risultato": p_risultato,
                         "sicuro": sicuro, "lentezza": lentezza,
                         "consigliato": sicuro and lentezza <= LENTEZZA_MASSIMA})
    return proposte


def report_piano(esiti: list[dict], giochi: list[str], motori: list[str], profondita: list[int],
                 partite: int, seme: int, dettagli: str = "", fermato: bool = False) -> str:
    """Il report unico (Markdown) di :func:`confronta_piano`: scelta migliore per ogni
    gioco, classifica dei motori su tutti i giochi, tabella completa di ogni gioco."""
    out = ["# Piano confronto motori BT", "",
           tr("- Giochi: {n_giochi}", n_giochi=len(giochi)),
           tr("- Mazzi per gioco: {partite} (semi {seme}–{seme2})",
              partite=partite, seme=seme, seme2=seme + partite - 1),
           tr("- Motori e profondità: ")
           + ", ".join(sigla(m, p) for m, p in combinazioni(motori, profondita))]
    if dettagli:
        out.append(tr("- Opzioni: {dettagli}", dettagli=dettagli))
    if fermato:
        out += ["", tr("**Piano fermato prima della fine: i risultati sono parziali.**")]

    out += ["", "## " + tr("Scelta migliore per gioco"), "",
            tr("| Gioco | Mazzi | Migliore | % vinte | Risultato medio | Motore standard, % vinte "
               "| Differenza |"), "|---|--:|---|--:|--:|--:|---|"]
    classifica: dict[tuple, list[dict]] = {}
    for e in esiti:
        voci = riepilogo(e["righe"])
        top = migliore_voce(voci)
        if top is None:
            motivo = e["errore"] or tr("nessun mazzo completato")
            out.append(f"| {e['nome']} | 0 | — | — | — | — | {motivo.replace('|', '/')} |")
            continue
        for v in voci:
            classifica.setdefault((v["motore"], v["profondita"]), []).append(
                {**v, "primo": v is top})
        modelli = [v for v in voci if v["motore"] == "gioco"]
        perc_modello, giudizio = "—", "—"
        if modelli:
            rif = min(modelli, key=lambda v: abs((v["profondita"] or 0) - (top["profondita"] or 0)))
            perc_modello = f"{rif['perc_vinte']:.1f}"
            if top["motore"] == "gioco":
                giudizio = tr("il modello è il migliore")
            else:
                p = confronto_vittorie(e["righe"], (top["motore"], top["profondita"]),
                                       (rif["motore"], rif["profondita"]))[2]
                giudizio = tr("significativa") if p < ALFA else tr("può essere dovuta al caso")
        if e["errore"]:
            giudizio += tr(" (interrotto: {errore})", errore=e['errore']).replace("|", "/")
        out.append(f"| {e['nome']} | {top['partite']} | {sigla(top['motore'], top['profondita'])} "
                   f"| {top['perc_vinte']:.1f} | {top['risultato_medio']:.2f} | {perc_modello} "
                   f"| {giudizio} |")
    mancanti = [g for g in giochi if g not in {e["nome"] for e in esiti}]
    if mancanti:
        out += ["", tr("Giochi non cominciati: ") + ", ".join(mancanti) + "."]

    if classifica:
        out += ["", "## " + tr("Classifica dei motori su tutti i giochi"), "",
                tr("| Motore | Giochi in cui è il migliore | Giochi provati | % vinte media "
                   "| Secondi per partita |"), "|---|--:|--:|--:|--:|"]
        medie = [(k, sum(v["primo"] for v in vv), len(vv),
                  statistics.fmean(v["perc_vinte"] for v in vv),
                  statistics.fmean(v["secondi_partita"] for v in vv))
                 for k, vv in classifica.items()]
        for k, primi, n, perc, secondi in sorted(medie, key=lambda x: (-x[1], -x[3], x[4])):
            out.append(f"| {sigla(*k)} {tr(MOTORI[k[0]].nome)} | {primi} | {n} | {perc:.1f} "
                       f"| {secondi:.2f} |")

    for e in esiti:
        voci = riepilogo(e["righe"])
        if voci:
            out += ["", f"## {e['nome']}", "", "```", tabella_testo(voci), "```"]
    out += ["", tr("Risultato: 0 = vittoria, più basso è meglio. La sigla dopo il punto è la "
                   "profondità (look-ahead)."), ""]
    return "\n".join(out)


def report_del_piano(piano: dict, esiti: list[dict], fermato: bool) -> str:
    """:func:`report_piano` con le scelte del piano come le tengono la finestra e la pagina web."""
    o = piano["opzioni"]
    dettagli = ", ".join((
        tr("tallone sbirciato") if o["sbircia"] else tr("tallone coperto"),
        tr("scarti ricordati") if o["sbircia_scarti"] else tr("scarti non ricordati"),
        tr("memoria: picco misurato") if o["misura_memoria"] else tr("memoria: stima")))
    return report_piano(esiti, list(piano["giochi"]), piano["motori"], piano["profondita"],
                        piano["partite"], piano["seme"], dettagli, fermato)


def csv_del_piano(esiti: list[dict]) -> str:
    """Una riga per partita di tutti i giochi ('' se non ce ne sono)."""
    righe = [{"gioco": e["nome"], **r} for e in esiti for r in e["righe"]]
    if not righe:
        return ""
    f = io.StringIO(newline="")
    _scrivi_righe(righe, f)
    return f.getvalue()


def nome_del_piano() -> str:
    """Il nome dei file di un piano, senza estensione."""
    return f"piano_confronto_{datetime.now():%Y%m%d_%H%M%S}"


def salva_piano(piano: dict, esiti: list[dict], fermato: bool) -> tuple[str, str]:
    """Scrive report e CSV nella cartella dei piani di confronto; restituisce (testo, percorso del report)."""
    testo, partite = report_del_piano(piano, esiti, fermato), csv_del_piano(esiti)
    cartella = percorsi.cartella("piani_confronto")
    os.makedirs(cartella, exist_ok=True)
    base = os.path.join(cartella, nome_del_piano())
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write(testo)
    if partite:
        with open(base + ".csv", "w", newline="", encoding="utf-8") as f:
            f.write(partite)
    return testo, base + ".md"


def tabella_testo(voci: list[dict]) -> str:
    righe = [f"{tr('Motore'):58s} {tr('partite'):>7s} {tr('vinte'):>7s} {tr('ris.medio'):>9s} {tr('medio perse'):>11s} "
             f"{tr('mosse'):>6s} {tr('pos/mossa'):>9s} {tr('s/partita'):>9s} {'MB':>6s}  {tr('meglio/pari/peggio')}"]
    for v in voci:
        confronto = tr("riferimento") if v["riferimento"] else f"{v['meglio']}/{v['pari']}/{v['peggio']}"
        righe.append(f"{v['nome'][:58]:58s} {v['partite']:7d} {v['perc_vinte']:6.1f}% "
                     f"{v['risultato_medio']:9.2f} {v['medio_perse']:11.2f} {v['mosse_medie']:6.0f} "
                     f"{v['esplorate_per_mossa']:9.0f} {v['secondi_partita']:9.2f} "
                     f"{v['memoria_media']:6.2f}  {confronto}")
    return "\n".join(righe)


def scrivi_csv(righe: list[dict], percorso: str):
    """Una riga per partita."""
    with open(percorso, "w", newline="", encoding="utf-8") as f:
        _scrivi_righe(righe, f)


def _scrivi_righe(righe: list[dict], f):
    """Le righe in CSV; con più giochi (piano di confronto) la prima colonna è il gioco."""
    campi = (["gioco"] if righe and "gioco" in righe[0] else []) + ["mazzo", "seme", "motore", "profondita", "risultato", "vinta", "mosse",
             "esplorate", "secondi", "memoria_mb", "memoria_misurata", "sbircia", "sbircia_scarti"]
    w = csv.DictWriter(f, fieldnames=campi, delimiter=";")
    w.writeheader()
    for r in righe:
        w.writerow({k: r.get(k) for k in campi})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Confronta i motori BT sugli stessi mazzi.")
    ap.add_argument("gioco", nargs="?", help="nome del gioco (es. S_Coppie_wiz)")
    ap.add_argument("--motori", default="", help="id separati da virgola (predefinito: tutti)")
    ap.add_argument("--profondita", default="", help="es. 1,2,3 (predefinito: quella del gioco)")
    ap.add_argument("--partite", type=int, default=20)
    ap.add_argument("--seme", type=int, default=0, help="seme del primo mazzo")
    ap.add_argument("--mazzo", default=None, help="«40 carte» o «52 carte» per i giochi che lo chiedono")
    ap.add_argument("--sbircia", choices=("si", "no"), default=None,
                    help="«Sbircia il tallone» (predefinito: l'opzione del menu Opzioni)")
    ap.add_argument("--sbircia-scarti", choices=("si", "no"), default=None,
                    help="«Sbircia gli scarti» (predefinito: l'opzione del menu Opzioni)")
    ap.add_argument("--misura-memoria", action="store_true",
                    help="picco di memoria misurato con tracemalloc (2–3 volte più lento); "
                         "senza: stima della memoria del motore a fine partita")
    ap.add_argument("--csv", default=None, help="file CSV con una riga per partita")
    ap.add_argument("--elenco", action="store_true", help="elenca motori e giochi confrontabili")
    a = ap.parse_args(argv)

    from ui.game_list import scopri_giochi
    giochi, _ = scopri_giochi()
    adatti = giochi_confrontabili(giochi)
    if a.elenco or not a.gioco:
        print("Motori:")
        for m in MOTORI.values():
            print(f"  {m.sigla} {m.id:18s} {m.nome}\n  {'':22s} {m.breve}")
        print("\nGiochi confrontabili:", ", ".join(sorted(adatti)))
        return 0
    if a.gioco not in adatti:
        print(f"{a.gioco}: non è un gioco S_ del wizard (confrontabili: {', '.join(sorted(adatti))})")
        return 1
    modulo = adatti[a.gioco]
    motori = [m.strip() for m in a.motori.split(",") if m.strip()] or list(MOTORI)
    sconosciuti = [m for m in motori if m not in MOTORI]
    if sconosciuti:
        print("Motori sconosciuti:", ", ".join(sconosciuti), "— vedi --elenco")
        return 1
    if a.profondita:
        prof = [int(p) for p in a.profondita.split(",")]
    else:
        lk = next((p for p in modulo.GIOCO_INFO.get("input", []) if p.get("chiave") == "lookahead_max"), {})
        prof = [int(lk.get("default", 2))]

    def avanza(fatte, totali, riga):
        print(f"\r{fatte}/{totali} partite", end="", flush=True)

    sbircia = None if a.sbircia is None else a.sbircia == "si"
    scarti = None if a.sbircia_scarti is None else a.sbircia_scarti == "si"
    righe = confronta(modulo, motori, prof, a.partite, a.seme, a.mazzo, avanza, sbircia=sbircia,
                      sbircia_scarti=scarti, misura_memoria=a.misura_memoria)
    print()
    print(f"{a.gioco}: {a.partite} mazzi (semi {a.seme}–{a.seme + a.partite - 1}), "
          "risultato 0 = vittoria, più basso è meglio\n")
    print(tabella_testo(riepilogo(righe)))
    percorso = a.csv or os.path.join(percorsi.cartella("confronti_bt"), f"confronto_bt_{a.gioco}.csv")
    os.makedirs(os.path.dirname(os.path.abspath(percorso)), exist_ok=True)
    scrivi_csv(righe, percorso)
    print(f"\nPartite una per una: {percorso}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
