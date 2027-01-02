"""
web/menu.py
===========
La riga dei menu della pagina: opzioni di gioco, temi, testi di «Aiuto».

Le scelte del visitatore restano nel suo browser e arrivano con ogni richiesta (``opzioni``):
valgono al posto di quelle dell'applicazione solo per quella richiesta
(``core/impostazioni.py::solo_qui``), quindi ``impostazioni.json`` e ``tema.json`` non cambiano.
"""
from core import commenti, impostazioni, info_app, percorsi, semi
from core.lingua import LINGUE, traduci
from core.motori_bt import MOTORI, motori_confronto, sbircia_scarti, sbircia_tallone
from core.testo_scopo import scopo
from core.lingua import tr
from ui import palette
from web.rifiuto import Rifiuto

#: le altre scelte sì/no che la pagina ricorda: le caselle del gioco a mano
_CASELLE = ("riempi_vuoti", "mosse_obbligate", "effetti_carte")
_QUANTI_SEMI = (1, 2, 3)


def _effetti() -> dict:
    """«Effetti speciali»: nell'applicazione è una voce a sé del menu Opzioni."""
    return {"chiave": "effetti_carte", "voce": tr("Effetti speciali nella partita a mano"),
            "aiuto": tr("Le carte volano al loro posto all'inizio, con il doppio clic e quando si pescano dal "
                        "tallone; quelle che spariscono dal tavolo esplodono"),
            "valore": impostazioni.effetti_carte(),
            "acceso": tr("Effetti speciali accesi."), "spento": tr("Effetti speciali spenti.")}


def menu() -> dict:
    """Le voci del menu Opzioni con il valore scelto nell'applicazione, i temi e gli aiuti."""
    tema, colori = palette.leggi_scelta()
    return {
        "opzioni": [{"chiave": k, "voce": v[0], "aiuto": v[1], "valore": bool(impostazioni.valore(k)),
                     "acceso": impostazioni.descrivi(k, True), "spento": impostazioni.descrivi(k, False)}
                    for k, v in traduci(impostazioni.OPZIONI_GIOCO).items()] + [_effetti()],
        "semi": [{"chiave": semi.chiave(n), "titolo": semi.titolo(n), "voci": semi.voci(n),
                  "valore": impostazioni.valore(semi.chiave(n)) or ""} for n in _QUANTI_SEMI],
        "aiuto_semi": tr(semi.AIUTO),
        "tema": {"tema": tema, "colori": colori}, "temi": palette.TEMI, "colori": traduci(palette.COLORI),
        "controlli": traduci(palette.CONTROLLI),
        "motori": [{"id": m.id, "sigla": m.sigla, "nome": tr(m.nome), "breve": tr(m.breve), "profondita": m.usa_profondita,
                    "confronto": m.id in motori_confronto()} for m in MOTORI.values()],
        "sbircia": sbircia_tallone(), "sbircia_scarti": sbircia_scarti(), "scarica": info_app.SCARICA,
        "scopo": scopo(web=True), "autore": info_app.AUTORE, "anno": info_app.ANNO,
        "scrivi": commenti.per_la_pagina(),
        "dati": percorsi.con_tilde(percorsi.DATI),
    }


def opzioni(grezze) -> dict:
    """Le opzioni arrivate dalla pagina, solo quelle previste e con valori ammessi."""
    if grezze is None:
        return {}
    if not isinstance(grezze, dict):
        raise Rifiuto(tr("Opzioni non valide."))
    scelte = {k: grezze[k] for k in (*impostazioni.OPZIONI_GIOCO, *_CASELLE) if k in grezze}
    if not all(isinstance(v, bool) for v in scelte.values()):
        raise Rifiuto(tr("Opzioni non valide."))
    if "lingua" in grezze:
        if grezze["lingua"] not in LINGUE:
            raise Rifiuto(tr("Opzioni non valide."))
        scelte["lingua"] = grezze["lingua"]
    for n in _QUANTI_SEMI:
        k = semi.chiave(n)
        if k in grezze:
            if grezze[k] not in ("", *semi.combinazioni(n)):
                raise Rifiuto(tr("«{titolo}»: scelta non prevista.", titolo=semi.titolo(n)))
            scelte[k] = grezze[k]
    return scelte
