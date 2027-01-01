"""
core/azioni_pulsante.py
=======================
Che cosa può fare un pulsante del Designer, senza Qt: le azioni che il wizard sa generare senza
una carta da trascinare, le zone che servono a ognuna, la regola e le zone nuove che ne nascono.
Le usano il riquadro «Configura il pulsante» dell'applicazione (``ui/dialogo_pulsante.py``) e
quello della pagina web (``web/statico/palette.js``).
"""
from dataclasses import dataclass

from core.configurazione_wizard import nome_libero
from core.elementi_designer import chiave_regola
from core.partita_mano import regola_a_pulsante
from core.lingua import testi

_PIU_PILE = ("colonne", "righe", "griglia", "circolare", "cornice", "flauto_di_pan", "file_aperte")
_UNA_PILA = ("pila", "scarti", "slot_singolo")


@dataclass(frozen=True)
class Ruolo:
    """Una zona che serve all'azione."""
    chiave: str
    etichetta: str
    tipi: tuple             # tipi di zona adatti; il primo è quello della zona nuova
    n: int = 0              # pile della zona nuova (0 = una pila sola)
    facoltativo: bool = False


@dataclass(frozen=True)
class Azione:
    chiave: str             # effetto della regola
    etichetta: str          # scritta sul pulsante
    regola: str             # nome della regola nuova
    spiegazione: str
    ruoli: tuple
    da: str                 # sorgente della regola
    a: str                  # destinazione
    da_ruoli: tuple         # ruoli che vanno in «da zona»
    a_ruolo: str            # ruolo di «a zona»
    a_mano: tuple           # che cosa resta da fare nei passi 3, 4 e 5
    param: str = ""         # parametro predefinito ({ruolo} = nome della zona scelta)
    aiuto_param: str = ""
    attesa: bool | None = None   # «solo senza altre mosse»: valore predefinito, None = non si sceglie


_LIMITE = testi("Il numero di volte è il parametro «n_round» del gioco (passo 1), aggiunto da solo.")

AZIONI = (
    Azione("ridistribuisci", testi("Ridistribuisci"), "ridistribuisci",
           testi("Raccoglie le carte delle pile, le mescola e le ridà una per pila a giro."),
           (Ruolo("zona", testi("Pile da ridistribuire"), _PIU_PILE, 8),
            Ruolo("extra", testi("Raccogli anche da"), _UNA_PILA, facoltativo=True)),
           "tutta(zona)", "ogni_pila(zona)", ("zona", "extra"), "zona",
           (testi("Passo 3: dare carte alle pile."), _LIMITE),
           aiuto_param=testi("facoltativo: per:3 (mazzetti da 3), ordine (senza mescolare), inverso"),
           attesa=True),
    Azione("ruota", testi("Mescola"), "mescola",
           testi("In ogni pila la carta in fondo va in cima."),
           (Ruolo("zona", testi("Pile da ruotare"), _PIU_PILE, 8),),
           "tutta(zona)", "ogni_pila(zona)", ("zona",), "zona",
           (testi("Passo 3: dare almeno due carte a una pila."), _LIMITE), attesa=False),
    Azione("semina", testi("Semina"), "semina",
           testi("Raccoglie un mazzetto alla volta, dall'ultimo, e ne dà le carte una per mazzetto."),
           (Ruolo("zona", testi("Mazzetti"), ("griglia",) + _PIU_PILE, 16),),
           "tutta(zona)", "ogni_pila(zona)", ("zona",), "zona",
           (testi("Passo 3: dare carte ai mazzetti."),),
           aiuto_param=testi("facoltativo: | vuote:<tallone> per riempire i mazzetti vuoti"),
           attesa=True),
    Azione("scivola", testi("Sterzata"), "sterzata",
           testi("In ogni riga della griglia le carte scivolano da un lato, senza cambiare riga."),
           (Ruolo("zona", testi("Griglia"), ("griglia",), 48),),
           "tutta(zona)", "ogni_pila(zona)", ("zona",), "zona",
           (testi("Passo 3: dare carte alla griglia."),),
           param="righe:8,alterna",
           aiuto_param=testi("righe:N (quante colonne ha la griglia), poi destra, sinistra o alterna"),
           attesa=True),
    Azione("esilio", testi("Raccogli e ridistribuisci"), "raccogli",
           testi("Raccoglie mazzetti, tredicesimo ed esiliate e li ridistribuisce con la regola "
              "dell'esilio (Leoni's Own)."),
           (Ruolo("zona", testi("Mazzetti"), ("griglia",) + _PIU_PILE, 12),
            Ruolo("tredicesima", testi("Tredicesimo mazzetto"), _UNA_PILA),
            Ruolo("esiliate", testi("Carte esiliate"), ("pila_coperta",))),
           "tutta(zona)", "ogni_pila(zona)", ("zona", "tredicesima", "esiliate"), "zona",
           (testi("Passo 3: un passo «esilio» sui mazzetti, con «scelte» = "
               "{tredicesima}>{esiliate}."), _LIMITE), attesa=True),
    Azione("compatta", testi("Compatta"), "compatta",
           testi("Le carte della griglia scorrono ai primi posti e i posti in fondo si riempiono "
              "dal tallone."),
           (Ruolo("tallone", testi("Tallone"), ("pila_coperta",)),
            Ruolo("griglia", testi("Griglia"), ("griglia",), 16)),
           "tallone", "ogni_pila(zona)", ("tallone",), "griglia",
           (testi("Passo 3: carte alla griglia e il resto al tallone."),
            testi("Passo 4: la regola che toglie le carte dalla griglia (es. le coppie)."))),
    Azione("cribbage", testi("Conta"), "conta",
           testi("Con 4 carte nel crib gira lo starter, conta i punti delle tre mani e dà la mano "
              "dopo (Cribbage)."),
           (Ruolo("crib", testi("Crib"), _UNA_PILA), Ruolo("mano1", testi("Prima mano"), _UNA_PILA),
            Ruolo("mano2", testi("Seconda mano"), _UNA_PILA), Ruolo("tallone", testi("Tallone"), ("pila_coperta",)),
            Ruolo("punti", testi("Contatore dei punti"), ("contatore",)),
            Ruolo("usate", testi("Carte già contate"), ("scarti",))),
           "tutta(zona)", "fuori_gioco", ("crib", "mano1", "mano2"), "usate",
           (testi("Passo 3: 6 carte alle due mani e il resto al tallone."),
            testi("Passo 4: le mosse dalle mani al crib.")),
           param="{punti}:4", aiuto_param=testi("contatore:numero di mani")),
    Azione("cerca_reale", testi("Cerca il poker reale"), "cerca",
           testi("Scarta da ogni pila le carte sopra la prima del poker reale, poi ridistribuisce "
              "in una pila di meno (Royal Flush)."),
           (Ruolo("zona", testi("Pile"), _PIU_PILE, 5), Ruolo("scarti", testi("Carte scartate"), ("scarti",))),
           "tutta(zona)", "fuori_gioco", ("zona",), "scarti",
           (testi("Passo 3: tutto il mazzo alle pile, schema «a_giro»."),),
           param="1+10+J+Q+K", aiuto_param=testi("i valori cercati")),
)


def azione(chiave: str) -> Azione | None:
    return next((a for a in AZIONI if a.chiave == chiave), None)


def proposta(a: Azione, zone: list, regola: dict | None = None) -> dict:
    """
    Le scelte da cui parte il riquadro. ``zone``: [(nome, tipo)] del passo 2; ``regola``: quella
    attuale del pulsante, da cui ripartire. {"ruoli": {chiave: {"adatte": [nomi], "scelta": nome |
    "" (nessuna) | None (zona nuova)}}, "attesa": bool, "param": str}
    """
    attuale = regola if regola and regola["effetto"] == a.chiave else None
    usate = [z for z in attuale["da_zona"].split(",") if z] if attuale else []
    ruoli, prese = {}, set()
    for ruolo in a.ruoli:
        adatte = [n for n, t in zone if t in ruolo.tipi]
        scelta = None
        if attuale:
            if ruolo.chiave == a.a_ruolo:
                scelta = attuale["a_zona"]
            elif ruolo.chiave in a.da_ruoli:
                i = a.da_ruoli.index(ruolo.chiave)
                scelta = usate[i] if i < len(usate) else None
        if scelta not in adatte:
            libere = [n for n in adatte if n not in prese]
            if ruolo.tipi == _UNA_PILA:     # una pila qualunque può servire ad altro
                libere = [n for n in libere if n == ruolo.chiave]
            scelta = "" if ruolo.facoltativo else (libere[0] if libere else None)
        prese.add(scelta)
        ruoli[ruolo.chiave] = {"adatte": adatte, "scelta": scelta}
    return {"ruoli": ruoli,
            "attesa": attuale["condizione"] == "nessuna_altra_mossa" if attuale else bool(a.attesa),
            # il parametro predefinito con i nomi delle zone si compone alla fine
            "param": attuale["param"] if attuale else ("" if "{" in a.param else a.param)}


def zone_doppie(scelte) -> bool:
    """La stessa zona è scelta per due ruoli."""
    nomi = [s for s in scelte if s]
    return len(nomi) != len(set(nomi))


def regola_del_pulsante(elemento: dict, mosse: list) -> int | None:
    """Il posto, tra le mosse, della regola che fa un pulsante."""
    chiave = chiave_regola(elemento.get("props", {}).get("azione", ""))
    return next((i for i, m in enumerate(mosse) if chiave_regola(m["nome"]) == chiave), None)


def componi(a: Azione, scelte: dict, attesa: bool, param: str, elemento: dict,
            zone: list, mosse: list, elementi: list) -> dict:
    """
    La regola e le zone che servono al pulsante ``elemento`` (del Designer) per fare l'azione.
    ``scelte``: {ruolo: nome | None (da creare) | "" (nessuna)}; ``zone``: nomi già usati;
    ``mosse``: le regole del gioco; ``elementi``: quelli del Designer.
    {"zone": righe nuove del passo 2, "regola": dict, "posto": della regola di prima da
    riscrivere, se era solo di questo pulsante, o None}
    """
    usate, nuove, nomi = set(zone), [], {}
    for ruolo in a.ruoli:
        nome = scelte.get(ruolo.chiave)
        if nome is None:
            nome = ruolo.chiave if ruolo.chiave != "zona" else "colonne"
            if nome in usate:
                nome = nome_libero(nome, usate)
            usate.add(nome)
            nuove.append({"nome": nome, "tipo": ruolo.tipi[0],
                          "etichetta": nome.replace("_", " ").title(), **({"n": ruolo.n} if ruolo.n else {})})
        nomi[ruolo.chiave] = nome
    posto = regola_del_pulsante(elemento, mosse)
    if posto is not None:
        chiave = chiave_regola(mosse[posto]["nome"])
        suoi = [e["nome"] for e in elementi if e["tipo"] == "pulsante"
                and chiave_regola(e.get("props", {}).get("azione", "")) == chiave]
        if not regola_a_pulsante(mosse[posto]) or suoi != [elemento["nome"]]:
            posto = None
    altre = {m["nome"] for i, m in enumerate(mosse) if i != posto}
    return {"zone": nuove, "posto": posto, "regola": {
        "nome": nome_libero(a.regola, altre) if a.regola in altre else a.regola,
        "da": a.da, "da_zona": ",".join(nomi[c] for c in a.da_ruoli if nomi[c]),
        "a": a.a, "a_zona": nomi[a.a_ruolo],
        "condizione": "nessuna_altra_mossa" if attesa else "sempre",
        "param": param.strip() or a.param.format(**nomi), "effetto": a.chiave}}
