"""
core/generatore_gioco.py
========================
Il wizard senza finestra: dalla configurazione di un gioco (zone, distribuzione, mosse, fine
partita, tavolo) al codice Python completo, con l'elenco di ciò che resta da fare. Senza Qt:
lo usano la finestra (``ui/wizard_scaffold.py``) e chi non ne ha una.

:class:`GeneratoreGioco` legge la configurazione solo da ``_meta``, ``_righe``, ``_elementi``,
``_builder_orig`` e ``_analisi``: la finestra li prende dai suoi campi,
:class:`GeneratoreDaConfigurazione` da un dizionario nel formato di :meth:`GeneratoreGioco._snap`.

Dopo una modifica: ``tools.regressione_wizard`` (docs/sviluppo/wizard.md).
"""

import json
import re
import textwrap

import core.geometria as _geo
from core.elementi_designer import Elemento, zone_degli_elementi
from core.geometria import (LATI_PREDEFINITI, disposizione as disposizione_zona, leggi_disposizione,
                            leggi_lati, misura as misura_cornice, quadro_figura, spazi_ventagli, versi_figura, VERSI_FIGURA,
                            ripartisci as ripartisci_lati)
from core.vocabolario_wizard import (BT_MODELLI, JOLLY, LAYOUT_TIPI, SEMI_WIZARD, TIPI_DISPOSIZIONE, TIPI_MULTI,
                                     _RISULTATI, carte_tolte, nome_wizard, valore_carta, valori_in_punti)
from core.lingua import tr, trn
from ui import dsl_costruzione
from ui import dsl_vincoli


#: `fuori_serie(zona:…)`: come si seguono le carte di una serie (testo della docstring e prova
#: sulla carta `c` di posto `j`; `s` è la serie). «sale» ha un calcolo suo.
_SERIE = {
    "": ("dello stesso seme", "c[1] == s[0][1] and "),
    "sale": ("", ""),
    "colori_alterni": ("a colori alterni",
                       "(c[1] in ('c', 'q')) == ((s[0][1] in ('c', 'q')) ^ (j % 2 == 1)) and "),
    "qualsiasi_seme": ("di qualsiasi seme", ""),
}


class GeneratoreGioco:
    """Scrive il codice di un gioco dalla sua configurazione."""

    #: disegno del gioco da cui è stato esportato il wizard: {"nome", "codice"} o None
    _builder_orig: dict | None = None
    #: note dell'analisi importata (fonte, assunzioni…) o None
    _analisi: dict | None = None

    # ------------------------------------------------------------------
    # Da dove si legge la configurazione
    # ------------------------------------------------------------------

    def _meta(self, chiave: str):
        """Un campo dei metadati, con le chiavi di ``_snap()["meta"]``."""
        raise NotImplementedError

    def _righe(self, quali: str) -> list[dict]:
        """Copie delle righe di «params», «zone», «mosse», «fine» o «distrib»."""
        raise NotImplementedError

    def _elementi(self) -> list[Elemento]:
        """Gli elementi del Designer tavolo."""
        raise NotImplementedError

    # ------------------------------------------------------------------
    @staticmethod
    def _regola_ribalta(m: dict) -> bool:
        """True se la regola ribalta il pozzo nel tallone (ricicla_*) o rimescola e
        ridistribuisce le carte (effetto mescola/ridistribuisci): ogni volta è un ribaltamento."""
        return ((m["da"] == "tallone" and m["effetto"].startswith("ricicla"))
                or m["effetto"] in ("mescola", "ridistribuisci"))

    def _snap(self) -> dict:
        """La configurazione completa: quella dell'annulla, della riga WIZARD-CONFIG e dell'analisi."""
        meta = {k: self._meta(k) for k in (
            "nome", "desc", "bt", "motore", "m40", "m52", "mazzo_def", "doppio", "n_mazzi", "gioc",
            "vit_val", "vit_lbl", "asse_x", "asse_y", "metriche", "layout")}
        meta["semi"] = "".join(self._get_semi_usati())
        if self._get_senza():
            meta["senza"] = ",".join(self._get_senza())
        if self._get_senza_carte():
            per_valore = {}
            for v, s in self._get_senza_carte():
                per_valore[v] = per_valore.get(v, "") + s
            meta["senza"] = ",".join(self._get_senza() + [f"{'A' if v == '1' else v}:{s}" for v, s in per_valore.items()])
        if self._get_forza():
            meta["forza"] = ",".join(f"{'A' if v == '1' else v}={n}" for v, n in self._get_forza().items())
        if self._meta("genere"):
            meta["genere"] = self._meta("genere")
        if self._get_jolly():
            meta["jolly"] = self._get_jolly()
        meta["risultato"] = self._get_risultato()
        meta["usa_builder_orig"] = bool(self._builder_orig) and self._meta("usa_builder_orig")
        return {
            **{quali: self._righe(quali) for quali in ("params", "zone", "mosse", "fine", "distrib")},
            # copie: le proprietà dei widget e le caselle delle assunzioni cambiano
            "designer": json.loads(json.dumps([i.to_dict() for i in self._elementi()])),
            "builder_originale": self._builder_orig,
            "analisi": json.loads(json.dumps(self._analisi)),
            "meta": meta,
        }

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Gestione selezione BT
    # ------------------------------------------------------------------

    def _bt_corrente(self) -> dict:
        idx = self._meta("bt")
        return BT_MODELLI[idx] if 0 <= idx < len(BT_MODELLI) else BT_MODELLI[0]

    def _get_nome(self):
        """Nome del gioco installato: D_/S_ secondo il modello BT, e il suffisso _wiz."""
        return nome_wizard(self._meta("nome"), self._bt_corrente()["lk"])

    def _get_nome_key(self):
        """Chiave del layout e "type" dello snapshot: il nome del file in minuscolo."""
        return self._get_nome().lower()

    def _get_nome_classe(self):
        """Nome della classe in CamelCase, senza prefisso D_/S_ (es. S_Tre_a_tre → TreATre)."""
        import re
        base = re.sub(r"^[DS]_", "", self._get_nome())
        parti = [p for p in re.split(r"[^A-Za-z0-9]+", base) if p]
        nome = "".join(p[0].upper() + p[1:] for p in parti) or "Gioco"
        return nome if not nome[0].isdigit() else "Gioco" + nome

    def _get_valori_import(self):
        h40, h52 = self._meta("m40"), self._meta("m52")
        if h40 and h52: return "VALORI40, VALORI52"
        return "VALORI40" if h40 else "VALORI52"

    def _get_doppio_mazzo(self): return self._meta("doppio")

    def _get_semi_usati(self) -> list:
        """Semi del mazzo scritti nel campo «Semi» (c q f p), nell'ordine standard."""
        testo = self._meta("semi").lower()
        scelti = [x for x in SEMI_WIZARD if x in testo]
        return scelti or list(SEMI_WIZARD)
    def _get_senza(self) -> list:
        """Valori tolti dal mazzo, scritti nel campo «Senza»."""
        return carte_tolte(self._meta("senza"))[0]

    def _get_senza_carte(self) -> list:
        """Carte tolte solo in alcuni semi del mazzo («J:cq» nel campo «Senza»)."""
        semi = self._get_semi_usati()
        return [c for c in carte_tolte(self._meta("senza"))[1] if c[1] in semi]

    def _get_forza(self) -> dict:
        """Valori in punti diversi dal rango (campo «Valori in punti»), per le regole coi punti."""
        return valori_in_punti(self._meta("forza"))

    def _get_jolly(self) -> int:
        """Quanti jolly si aggiungono al mazzo (campo «Jolly»)."""
        try:
            return min(8, max(0, int(self._meta("jolly") or 0)))
        except (TypeError, ValueError):
            return 0

    def _get_n_giocatori(self): return self._meta("gioc")

    def _carte_del_mazzo(self) -> int | None:
        """Carte del mazzo del gioco; None se c'è la scelta 40/52 o il mazzo doppio."""
        if self._get_ha_scelta():
            return None
        if self._get_doppio_mazzo():
            return 2 * 12 * 4   # due mazzi da 52 senza assi
        valori = 10 if self._get_valori_default() == "VALORI40" else 13
        valori -= len(self._get_senza())
        return ((valori * len(self._get_semi_usati()) - len(self._get_senza_carte()))
                * self._meta("n_mazzi") + self._get_jolly())

    def _carte_distribuite(self, distrib: list) -> int | None:
        """Carte date dai passi della distribuzione; None se non si sa contarle."""
        pile = {z["nome"]: z.get("n", 1) for z in self._get_tableau_spec()["zone"]}
        tot = 0
        for d in distrib:
            n, k = int(d["carte"]), pile.get(d["zona"], 1)
            if d["schema"] in ("a_giro", "n_carte"):
                tot += n
            elif d["schema"] == "per_pila":
                tot += n * k
            elif d["schema"] == "scala":
                tot += sum(n + i for i in range(k))
            elif d["schema"] in ("assi", "re"):
                # un asso (o un re) per seme (o per pila) tolto dal mazzo; il mazzo senza assi non ne ha
                tot += 0 if self._get_doppio_mazzo() else (
                    k if self._genere_zona(d["zona"]) == "multi" else len(self._get_semi_usati()))
            elif d["schema"] == "prima_carta":
                tot += len(self._get_semi_usati()) if d.get("scelte", "").strip() == "tutte" else 1
            elif d["schema"] == "re_sulle_prime":
                tot += min(n, k)
            elif d["schema"] in ("per_pila_distinte", "fino_a"):
                tot += n * k            # il «becco» conta le altre tre: la sua carta sta nella pila
            elif d["schema"] == "becco":
                tot += 3
            elif d["schema"] in ("in_fondo", "di_mezzo", "in_base", "al_massimo", "mazzi_in_fila"):
                pass                    # sposta carte già date
            elif d["schema"] == "quante":
                tot += sum(int(v) for v in self._zone_elenco(d.get("scelte", "")) if v.isdigit())
            elif d["schema"] == "scelte" and all(re.fullmatch(r"[\w-]+:(\w|\*)", v)
                                                for v in self._zone_elenco(d.get("scelte", ""))):
                tot += len(self._zone_elenco(d.get("scelte", "")))
            elif d["schema"] == "piramide":
                tot += n * (n + 1) // 2
            elif d["schema"] == "tripeaks":
                tot += sum(_geo.lunghezze_tripeaks(n))
            else:
                return None
        return tot

    def _carte_dei_resto(self) -> list[tuple[int, int | None]]:
        """(posizione, carte) dei passi «resto» della distribuzione: il mazzo meno le carte date
        dai passi che li precedono; None se non si sa contarle."""
        mazzo = self._carte_del_mazzo()
        if mazzo is None and not self._get_doppio_mazzo():
            # scelta 40/52: si conta sul mazzo predefinito
            mazzo = ((10 if self._get_valori_default() == "VALORI40" else 13)
                     * len(self._get_semi_usati()) * self._meta("n_mazzi"))
        passi, quante = self._get_distrib(), []
        for i, passo in enumerate(passi):
            if passo["schema"] == "resto":
                date = self._carte_distribuite([d for d in passi[:i] if d["schema"] != "resto"])
                quante.append((i, mazzo - date if mazzo is not None and date is not None else None))
        return quante

    def _get_risultato(self) -> str:
        """Il risultato di una partita come scritto nella sezione Output."""
        return self._meta("risultato").strip() or "carte_rimaste"

    def _espr_risultato(self) -> str:
        """Espressione Python del risultato; ValueError se il testo non è valido."""
        testo = self._get_risultato()
        mt = re.fullmatch(r"(\w+)(?:\(([^)]*)\))?\s*(?:-\s*(\d+))?", testo)
        if not mt:
            raise ValueError(tr("Risultato «{testo}» non valido: usa {elenco}, "
                                "con un eventuale « - N».", testo=testo, elenco=', '.join(_RISULTATI)))
        tipo, arg, meno = mt.group(1), mt.group(2) or "", mt.group(3)
        zone = self._zone_elenco(arg)
        basi = {}
        if tipo in ("fuori_base", "fuori_fila", "somma_cime", "punti_poker", "punti_cribbage",
                    "punti_mancanti", "fuori_serie"):
            basi = dict(z.partition(":")[::2] for z in zone)
            zone = list(basi)
        note = [z for z in zone if z not in self._zone_per_nome()]
        if note:
            raise ValueError(tr("Risultato «{testo}»: la zona «{note}» non è nel Tableau Spec.",
                                testo=testo, note=note[0]))
        if tipo == "carte_rimaste" and not arg:
            espr = "self._carte_rimaste()"
        elif tipo == "carte_in" and zone:
            parti = []
            for z in zone:
                g = self._genere_zona(z)
                parti.append({"singola": f"len(self.{z})",
                              "multi": f"sum(len(_p) for _p in self.{z})",
                              "basi": f"sum(len(_p) for _p in self.{z}.values())",
                              "piramide": f"sum(_c is not None for _r in self.{z} for _c in _r)",
                              }.get(g, "0"))
            espr = " + ".join(parti)
        elif tipo == "contatore" and len(zone) == 1:
            espr = f"self.{zone[0]}"
        elif (tipo == "fuori_base" and zone and all(basi.values())
                and all(self._genere_zona(z) == "multi" for z in zone)):
            espr = "len(self._mazzo_orig)" + "".join(
                f" - sum(len(_p) for _p in self.{z} if _p and _p[0][0] == {valore_carta(basi[z])!r})"
                for z in zone)
        elif (tipo == "fuori_serie" and zone and all(self._genere_zona(z) == "multi" for z in zone)
                and len(set(basi.values())) == 1 and set(basi.values()) <= _SERIE.keys()):
            pile = " + ".join(f"self.{z}" for z in zone)
            espr = f"self._fuori_serie({pile})"
            if any(basi.values()):     # conta tutto il mazzo, anche le carte ancora da posare
                espr = f"len(self._mazzo_orig) - sum(map(len, {pile})) + {espr}"
        elif tipo == "fuori_riga" and self._righe_del_seme() and zone == [self._righe_del_seme()[0]]:
            espr = "self._fuori_riga()"
        elif tipo == "fuori_fila" and len(zone) == 1 and basi[zone[0]].isdigit():
            espr = f"self._fuori_fila(self.{zone[0]}, {basi[zone[0]]})"
        elif tipo == "somma_cime" and len(zone) == 1 and basi[zone[0]].isdigit():
            z = zone[0]
            espr = (f"abs(sum(self._rango(_p[-1]) for _p in self.{z} if _p) - {basi[z]}) "
                    f"+ sum(not _p for _p in self.{z})")
        elif tipo == "fuori_torre" and len(zone) == 1:
            espr = f"self._fuori_torre(self.{zone[0]})"
        elif tipo == "punti_poker" and len(zone) == 1 and re.fullmatch(r"\d+d?", basi[zone[0]]):
            espr = f"max(0, self.SOGLIA - self._punti_poker(self.{zone[0]}))"
        elif tipo == "punti_cribbage" and len(zone) == 2 and basi[zone[0]].isdigit():
            espr = f"max(0, self.SOGLIA - self._punti_cribbage(self.{zone[0]}, self.{zone[1]}))"
        elif tipo == "punti_mancanti" and len(zone) == 1 and basi[zone[0]].isdigit():
            espr = f"max(0, self.SOGLIA - self.{zone[0]})"
        elif tipo == "coperte_o_fuori_posto" and len(zone) == 1:
            z = zone[0]
            coperto = (f"self.{z}_coperte[_i] > self.{z}_scoperte_sotto[_i] or "
                       if z in self._zone_scoperte_sotto() else "")
            altrove = "".join(f" + (len(self.{x['nome']}) > 1)" for x in self._get_tableau_spec()["zone"]
                              if x["tipo"] == "pila_coperta")
            espr = (f"sum(1 for _i, _p in enumerate(self.{z}) if {coperto}"
                    f"any(self._posto_della_carta(_c, len(self.{z})) != _i for _c in _p)){altrove}")
        elif tipo == "fuori_labirinto" and len(zone) == 1:
            espr = f"self._fuori_labirinto(self.{zone[0]})"
        elif tipo == "coperte" and zone:
            parti = []
            for z in zone:
                if z in self._zone_scoperte_sotto():
                    parti.append(f"sum(_c - _s for _c, _s in zip(self.{z}_coperte, self.{z}_scoperte_sotto))")
                elif z in self._zone_coperte():
                    parti.append(f"sum(self.{z}_coperte)")
                else:
                    parti.append(f"len(self.{z})")
            espr = " + ".join(parti)
        elif tipo == "fuori_posto" and len(zone) == 1:
            z = zone[0]
            espr = (f"sum(1 for _i, _p in enumerate(self.{z}) "
                    f"if any(self._posto_della_carta(_c, len(self.{z})) != _i for _c in _p))")
        else:
            raise ValueError(tr("Risultato «{testo}» non valido: usa {elenco}, "
                                "con un eventuale « - N».", testo=testo, elenco=', '.join(_RISULTATI)))
        return f"max(0, {espr} - {meno})" if meno else espr

    def _get_valori_default(self):
        if self._get_ha_scelta():
            return "VALORI40" if self._meta("mazzo_def") == "40 carte" else "VALORI52"
        return "VALORI40" if self._meta("m40") else "VALORI52"

    def _get_ha_scelta(self): return self._meta("m40") and self._meta("m52")

    def _get_tableau_spec(self):
        """
        Zone del tavolo: quelle della scheda Tavolo, più le zone disegnate nel
        Designer che non hanno una riga con lo stesso nome.
        """
        zone = self._righe("zone")
        nomi = {z["nome"] for z in zone}
        zone += [z for z in zone_degli_elementi(self._elementi()) if z["nome"] not in nomi]
        return {"layout": LAYOUT_TIPI[self._meta("layout")], "zone": zone}

    # ------------------------------------------------------------------
    # Generatori di blocchi di codice
    # ------------------------------------------------------------------

    def _genera_params_block(self):
        lines = []
        for d in self._righe("params"):
            tipo = d["tipo"]
            if d["chiave"] == "lookahead_max":
                continue   # lo aggiunge _genera_codice() se il modello BT usa il look-ahead
            if tipo == "intero":
                lines.append(f'        {{"chiave": "{d["chiave"]}", "etichetta": "{d["etichetta"]}",'
                             f' "tipo": "intero", "min": {d["min"]}, "max": {d["max"]}, "default": {d["default"]}}},')
            elif tipo == "booleano":
                lines.append(f'        {{"chiave": "{d["chiave"]}", "etichetta": "{d["etichetta"]}",'
                             f' "tipo": "booleano", "default": {d["default"]}}},')
            else:
                opts = ', '.join(f'"{o}"' for o in d["opzioni"])
                lines.append(f'        {{"chiave": "{d["chiave"]}", "etichetta": "{d["etichetta"]}",'
                             f' "tipo": "scelta", "opzioni": [{opts}], "default": "{d["default"]}"}},')
        return "\n".join(lines) if lines else "        # nessun parametro"

    def _genera_builder_output(self):
        vit_val   = self._meta("vit_val").strip() or "0"
        vit_val   = "None" if vit_val.lower() == "none" else vit_val
        vit_label = self._meta("vit_lbl").strip() or "Vittoria"
        asse_x    = self._meta("asse_x").strip() or "Risultato"
        asse_y    = self._meta("asse_y").strip() or "Frequenza"
        metriche  = ", ".join(f'"{m}"' for m, scelta in self._meta("metriche").items() if scelta)
        b = (f'        OutputConfigBuilder()\n'
             f'        .target_valore({vit_val}, "{vit_label}")\n'
             f'        .istogramma("{asse_x}", "{asse_y}")\n')
        if metriche:
            b += f'        .metriche({metriche})\n'
        b += '        .tableau("Rendering grafico - vedi tableau_spec")\n'
        b += '        .build()'
        return b

    def _genera_tableau_spec_block(self):
        spec_json = json.dumps(self._get_tableau_spec(), indent=4, ensure_ascii=False)
        spec_json = spec_json.replace('"sistemate": true', '"sistemate": True')   # è codice Python
        return "\n".join("    " + l for l in spec_json.split("\n"))

    def _pile_secondo_mazzo(self, z) -> str | None:
        """Con il mazzo a scelta (40/52) una zona riempita con posto_della_carta ha
        una pila per posto: il numero di pile segue il mazzo (Strigoli 36 o 48 posti,
        Edvige 9 o 12). Espressione Python, o None se il numero è fisso."""
        if not self._get_ha_scelta() or not any(
                m["a"] == "posto_della_carta(zona)" and m["a_zona"] == z["nome"]
                for m in self._get_mosse_dsl()):
            return None
        valori = 10 if self._get_valori_default() == "VALORI40" else 13
        n = int(z.get("n", 7))
        if n == len(self._get_semi_usati()) * (valori - 1):
            return "len(self.SEMI) * (len(self.VALORI) - 1)"
        if n == valori - 1:
            return "len(self.VALORI) - 1"
        return None

    def _genera_init_attrs(self):
        lines = []
        for z in self._get_tableau_spec()["zone"]:
            n, t = z["nome"], z["tipo"]
            if t in ("pila", "pila_coperta", "scarti"):
                lines.append(f"        self.{n}: list = []  # pila singola"
                             + (" (carte uscite dal gioco)" if t == "scarti" else ""))
            elif t in self._TIPI_MULTI:
                quante = self._pile_secondo_mazzo(z) or str(z.get('n', 7))
                lines.append(f"        self.{n}: list = [[] for _ in range({quante})]"
                             f"  # {z.get('n', 7)} pile"
                             + (" con il mazzo predefinito" if quante != str(z.get('n', 7)) else ""))
                if n in self._zone_coperte():
                    lines.append(f"        self.{n}_coperte: list = [0] * len(self.{n})"
                                 f"  # quante carte coperte in fondo a ogni pila")
                if n in self._zone_alternate():
                    lines.append(f"        self.{n}_viste: list = [()] * len(self.{n})"
                                 f"  # posti delle carte date scoperte in mezzo alle coperte")
                if n in self._zone_scoperte_sotto():
                    lines.append(f"        self.{n}_scoperte_sotto: list = [0] * len(self.{n})"
                                 f"  # delle prime _coperte, quante sono scoperte (posate sotto)")
            elif t in ("piramide", "tripeaks"):
                lines.append(f"        self.{n}: list = []  # lista di liste [{t}]")
            elif t == "circolare":
                lines.append(f"        self.{n}: list = []  # lista carte disposte in cerchio")
            elif t == "griglia_righe":
                lines.append(f"        self.{n}: dict = {{s: [] for s in semi}}  # dict seme->lista")
            elif t == "slot_singolo":
                lines.append(f"        self.{n} = None  # carta singola o None")
            elif t == "basi_seme":
                lines.append(f"        self.{n}: dict = {{s: [] for s in semi}}  # basi per seme")
            elif t == "contatore":
                if n in self._contatori_punti():
                    lines.append(f"        self.{n}: int = {self._contatori_punti()[n][0]}  # contatore di punti")
                else:
                    lines.append(f"        self.{n}: int = 0  # contatore")
            elif t == "carta_pensata":
                lines.append(f"        self.{n} = None  # carta pensata (non è una carta del tavolo)")
        for g in self._attributi_stato()[1]:
            if g.startswith(("_serviti_", "_semi_riga")):
                lines.append(f"        self.{g} = ()  # "
                             + ("pile che hanno già avuto la carta di questo giro" if g != "_semi_riga"
                                else "seme scelto per ogni riga"))
            elif g == "_conosciute":
                lines.append("        self._conosciute = 0  # carte in fondo al tallone che chi gioca ha già visto")
            else:
                lines.append(f"        self.{g} = 0  # ribaltamenti del pozzo o ridistribuzioni")
        if self._serve_rng():
            lines.append("        # Caso ripetibile: lo stesso mazzo dà sempre la stessa partita (replay)")
            lines.append("        self._rng = random.Random(repr(self._mazzo_orig))")
        if self._usa("sale_dalla_base"):
            lines.append("        self._valore_base = 1  # valore da cui partono le basi (prima_carta)")
        if self._usa("pescata_intera"):
            lines.append("        self._ultima_pescata = ()  # carte dell'ultima pescata")
        if self._zona_uscite() == "_uscite":
            lines.append("        self._uscite: list = []  # carte uscite dal gioco (eliminate)")
        return "\n".join(lines) if lines else "        pass"

    def _passo_esilio(self):
        """(mazzetti, tredicesimo, esiliate) del passo di distribuzione «esilio», o None."""
        for d in self._get_distrib():
            if d["schema"] == "esilio" and ">" in d.get("scelte", ""):
                a, _, b = d["scelte"].partition(">")
                return d["zona"], a.strip(), b.strip()
        return None

    def _genera_distribuzione(self):
        """Codice della distribuzione iniziale, dai passi della sezione «Distribuzione iniziale»."""
        passi = self._get_distrib()
        if not passi:
            return ("        # DA COMPLETARE: distribuire le carte di m nelle zone\n"
                    "        # (sezione «Distribuzione iniziale» vuota).")
        zone = self._zone_per_nome()
        L = ["        # ── Distribuzione iniziale ──",
             "        # Il mazzo è in mano coperto: _carte[0] è la carta di sopra, la prima data.",
             "        # Le carte date una alla volta su una pila finiscono una sopra l'altra.",
             "        _carte = list(m)",
             "        _pos = 0"]
        for d in passi:
            z, schema, n, cop = d["zona"], d["schema"], d["carte"], d["coperte"]
            genere = self._genere_zona(z)
            L.append(f"        # {z}: {schema}" + (f" ({n})" if schema != "resto" else "")
                     + (f", coperte: {cop}" if cop != "nessuna" else ""))
            if z not in zone:
                L.append(f"        # DA COMPLETARE: la zona «{z}» non è nel tableau_spec")
                continue
            scelte = [v for v in re.split(r"[,;\s]+", d.get("scelte", "")) if v]
            if schema == "scelte" and scelte and genere in ("singola", "multi", "basi", "piramide"):
                chieste = []
                for voce in scelte:
                    valore, due_punti, seme = voce.partition(":")
                    intervallo = re.fullmatch(r"(\d+)-(\d+)", valore)  # «2-10»: un valore a caso tra i ranghi
                    chieste.append((None if valore.lower() == "a_caso"   # «a_caso»: qualunque valore
                                    else (int(intervallo[1]), int(intervallo[2])) if intervallo
                                    else valore_carta(valore),
                                    "" if seme == "*" else seme, not due_punti))
                if any(c[0] is None or isinstance(c[0], tuple) for c in chieste):
                    # il rango dell'intervallo è il posto del valore nel mazzo (Asso = 1)
                    uguale = ("(_v is None or (_v[0] <= self._rango(_carte[_j]) <= _v[1] "
                              "if isinstance(_v, tuple) else _carte[_j][0] == _v))")
                else:
                    uguale = "_carte[_j][0] == _v"
                posa = {"singola": [f"        self.{z}.extend(_scelte)"],
                        "multi": [f"        for _i, _c in enumerate(_scelte):  # una per pila",
                                  f"            self.{z}[_i % len(self.{z})].append(_c)"],
                        "basi": [f"        for _c in _scelte:",
                                 f"            self.{z}[_c[1]].append(_c)"],
                        "piramide": ["        _carte[_pos:_pos] = _scelte  # in cima: le prime date"]}
                L += ["        _scelte = []  # carte precise, tolte dal mazzo mescolato",
                      f"        for _v, _s, _tutte in {chieste!r}:",
                      "            _j = _pos",
                      "            while _j < len(_carte):",
                      f"                if {uguale} and _s in ('', _carte[_j][1]):",
                      "                    _scelte.append(_carte.pop(_j))",
                      "                    if not _tutte:",
                      "                        break",
                      "                else:",
                      "                    _j += 1"] + posa[genere]
            elif schema == "quante" and scelte and genere == "multi":
                L += [f"        for _p, _q in zip(self.{z}, {tuple(int(v) for v in scelte)!r}):",
                      "            _p.extend(_carte[_pos:_pos + _q])",
                      "            _pos += _q"]
                if cop != "nessuna":
                    meno = " - 1" if cop in ("tranne_ultima", "alternate") else ""
                    L += [f"        self.{z}_coperte = [max(len(_p){meno}, 0) for _p in self.{z}]"]
                    if cop == "alternate":
                        L += [f"        self.{z}_viste = [tuple(range(len(_p) - 1, -1, -2)) for _p in self.{z}]"
                              "  # dalla cima, una sì e una no",
                              f"        self._scopri_{z}()"]
            elif schema == "di_mezzo" and len(scelte) == 1 and ">" in scelte[0] and genere == "multi":
                valore, _, altra = scelte[0].partition(">")
                L += [f"        for _p in self.{z}:  # con {n} carte di quel valore, quella di mezzo si scambia",
                      f"            _j = [_i for _i, _c in enumerate(_p) if _c[0] == {valore_carta(valore)!r}]",
                      f"            if len(_j) == {n} and self.{altra}:",
                      f"                _p[_j[{n} // 2]], self.{altra}[-1] = self.{altra}[-1], _p[_j[{n} // 2]]"]
            elif schema == "in_base" and ">" in ",".join(scelte) and genere == "multi":
                voci, _, verso = ",".join(scelte).partition(">")
                carte = sorted({(valore_carta(v.partition(":")[0]), v.partition(":")[2])  # ordinate: codice stabile
                                for v in voci.split(",") if v})
                L += [f"        for _p in self.{z}:  # le carte di partenza vanno subito sulle basi",
                      f"            while _p and _p[-1] in {tuple(carte)!r}:",
                      f"                next(_b for _b in self.{verso} if not _b).append(_p.pop())",
                      "                if _pos < len(_carte):",
                      "                    _p.append(_carte[_pos])",
                      "                    _pos += 1"]
            elif schema == "con_basi" and len(scelte) == 2 and genere == "multi":
                asso, re_ = scelte
                L += ["        _riga = {}  # seme -> riga delle sue basi, decisa dalla prima carta che ci va",
                      "        _k = 0",
                      "        while _pos < len(_carte):",
                      "            _c = _carte[_pos]",
                      "            _pos += 1",
                      f"            _i = _k % len(self.{z})",
                      "            _s, _r = _c[1], self._rango(_c)",
                      "            _base = None",
                      f"            for _b, _passo, _primo in ((self.{asso}[_s], 1, 1), (self.{re_}[_s], -1, len(self.VALORI))):",
                      "                if _base is None and (_r == _primo if not _b else _r == self._rango(_b[-1]) + _passo):",
                      "                    _base = _b",
                      "            if _base is not None:  # colonne di 6: agli estremi le pietre angolari",
                      "                if _i % 6 in (0, 5):",
                      "                    if _s not in _riga:  # prende la prima riga libera",
                      "                        _riga[_s] = next(_x for _x in range(1, 5) if _x not in _riga.values())",
                      "                elif _riga.get(_s, _i % 6) != _i % 6 or (_s not in _riga and _i % 6 in _riga.values()):",
                      "                    _base = None",
                      "                else:",
                      "                    _riga[_s] = _i % 6",
                      "            if _base is not None:",
                      "                _base.append(_c)  # il mazzetto non si salta: avrà la carta successiva",
                      "            else:",
                      f"                self.{z}[_i].append(_c)",
                      "                _k += 1",
                      "        self._righe_semi = _riga  # per disegnare le basi sulla loro riga"]
            elif schema == "doppio" and genere == "multi":
                L += ["        _prime, _altre = [], []  # la prima copia di ogni carta va sul tavolo",
                      "        for _c in _carte[_pos:]:",
                      "            (_altre if _c in _prime else _prime).append(_c)",
                      "        random.Random(repr(m)).shuffle(_altre)  # il secondo mazzo, per conto suo",
                      f"        for _i, _c in enumerate(_prime):",
                      f"            self.{z}[_i % len(self.{z})].append(_c)",
                      "        _carte[_pos:] = _prime + _altre",
                      "        _pos += len(_prime)"]
            elif schema == "mazzi_in_fila":
                L += ["        # I mazzi si usano uno dopo l'altro: si separano le copie di ogni carta, a caso",
                      "        # (sempre allo stesso modo per lo stesso mazzo); quelle già date sono del primo.",
                      "        _caso, _posti = random.Random(repr(m)), {}",
                      "        for _j, _c in enumerate(_carte[_pos:]):",
                      "            _posti.setdefault(_c, []).append(_j)",
                      "        _mazzo_di = {}",
                      "        for _c, _js in _posti.items():",
                      "            _caso.shuffle(_js)",
                      "            _mazzo_di.update((_j, m.count(_c) - _k) for _k, _j in enumerate(_js))",
                      "        _resto = _carte[_pos:]",
                      "        _carte[_pos:] = [_resto[_j] for _j in sorted(range(len(_resto)), key=lambda _j: (_mazzo_di[_j], _j))]"]
            elif schema == "al_massimo" and scelte and genere == "multi":
                L += [f"        _valori, _quante = {tuple(valore_carta(v) for v in scelte)!r}, 0",
                      f"        for _p in self.{z}:  # al massimo {n} carte di quei valori: le altre in fondo al mazzo",
                      "            for _j in range(len(_p)):",
                      f"                while (_p[_j][0] in _valori and _quante >= {n}",
                      "                       and any(_c[0] not in _valori for _c in _carte[_pos:])):",
                      "                    _carte.append(_p[_j])",
                      "                    _p[_j] = _carte[_pos]",
                      "                    _pos += 1",
                      "                _quante += _p[_j][0] in _valori"]
            elif schema == "esilio" and len(scelte) == 1 and ">" in scelte[0] and genere == "multi":
                L += [f"        self._con_esilio(_carte[_pos:])",
                      "        _pos = len(_carte)"]
            elif schema == "al_posto" and genere == "multi":
                L += [f"        for _c in _carte[_pos:]:  # ogni carta nella pila del suo valore",
                      f"            _i = self._posto_della_carta(_c, len(self.{z}))",
                      "            if _i is not None:",
                      f"                self.{z}[_i].append(_c)",
                      "        _pos = len(_carte)"]
            elif schema == "in_fondo" and scelte and genere == "multi":
                L += [f"        for _p in self.{z}:  # ordinamento stabile: False viene prima",
                      f"            _p.sort(key=lambda _c: _c[0] not in {tuple(valore_carta(v) for v in scelte)!r})"]
            elif schema == "per_pila_distinte" and genere == "multi":
                L += [f"        for _p in self.{z}:",
                      f"            while len(_p) < {n} and _pos < len(_carte):",
                      "                _c = _carte[_pos]",
                      "                _pos += 1",
                      "                _doppia = any(_x[0] == _c[0] for _x in _p)",
                      "                _altre = any(_y[0] not in {_x[0] for _x in _p} for _y in _carte[_pos:])",
                      "                if _doppia and _altre:",
                      "                    _carte.append(_c)  # torna in fondo al mazzo",
                      "                else:",
                      "                    _p.append(_c)"]
            elif schema == "fino_a" and genere == "multi":
                L += [f"        for _r in range({n}):  # a giro, finché ogni pila ha {n} carte",
                      f"            for _p in self.{z}:",
                      f"                if len(_p) < {n} and _pos < len(_carte):",
                      "                    _p.append(_carte[_pos])",
                      "                    _pos += 1"]
            elif schema == "becco" and genere == "multi" and len(scelte) == 1:
                L += ["        _c = _carte[_pos]  # il becco: fissa il valore delle basi",
                      "        _pos += 1",
                      f"        self.{z}[0].append(_c)",
                      "        self._valore_base = self._rango(_c)",
                      "        _j = _pos",
                      "        while _j < len(_carte):  # le altre dello stesso valore vanno sulle basi",
                      "            if _carte[_j][0] == _c[0]:",
                      "                _x = _carte.pop(_j)",
                      f"                self.{scelte[0]}[_x[1]].append(_x)",
                      "            else:",
                      "                _j += 1"]
            elif (schema == "n_carte" and genere == "singola" and len(scelte) == 1
                    and ">" in scelte[0]):
                valore, _, verso = scelte[0].partition(">")
                posto = (f"self.{verso}[_c[1]]" if self._genere_zona(verso) == "basi"
                         else f"next(_p for _p in self.{verso} if not _p)")
                L += [f"        while len(self.{z}) < {n} and _pos < len(_carte):",
                      "            _c = _carte[_pos]",
                      "            _pos += 1",
                      f"            if _c[0] == {valore_carta(valore)!r}:",
                      f"                {posto}.append(_c)  # non entra nella pila",
                      "            else:",
                      f"                self.{z}.append(_c)"]
            elif schema == "in_fila" and genere in ("singola", "multi"):
                dove = f"self.{z}" if genere == "singola" else f"self.{z}[0]"
                L += [f"        {dove}.extend(_carte[_pos:])  # in fila: la prima carta in fondo",
                      "        _pos = len(_carte)"]
            elif schema == "piramide" and genere == "piramide":
                L += [f"        for _r in range(1, {n} + 1):  # riga _r con _r carte",
                      f"            self.{z}.append(list(_carte[_pos:_pos + _r]))",
                      "            _pos += _r"]
            elif schema == "tripeaks" and genere == "piramide":
                L += [f"        for _r in range({n} - 1):  # tre picchi: la fila _r ha 3 * (_r + 1) carte",
                      f"            self.{z}.append(list(_carte[_pos:_pos + 3 * (_r + 1)]))",
                      "            _pos += 3 * (_r + 1)",
                      f"        self.{z}.append(list(_carte[_pos:_pos + 3 * ({n} - 1) + 1]))  # la base è condivisa",
                      f"        _pos += 3 * ({n} - 1) + 1"]
            elif schema == "prima_carta" and genere == "basi":
                if scelte == ["tutte"]:
                    L += ["        for _c in [_c for _c in _carte[_pos:] if _c[0] == _carte[_pos][0]][1:]:",
                          f"            if not self.{z}[_c[1]] and _c[1] != _carte[_pos][1]:  # le altre dello stesso valore",
                          "                _carte.remove(_c)",
                          f"                self.{z}[_c[1]].append(_c)"]
                L += ["        _c = _carte[_pos]  # la prima carta va sulla base del suo seme",
                      "        _pos += 1",
                      f"        self.{z}[_c[1]].append(_c)",
                      "        self._valore_base = self._rango(_c)  # le basi partono da questo valore"]
            elif schema == "assi" and genere == "multi":
                L += ["        self._assi_aggiunti = 0  # assi che il mazzo non ha (mazzo senza assi)",
                      f"        for _i, _p in enumerate(self.{z}):  # un asso per pila, semi a giro",
                      "            _s = self.SEMI[_i % len(self.SEMI)]",
                      "            _asso = next((_c for _c in _carte[_pos:] if _c == (self.VALORI[0], _s)), None)",
                      "            if _asso is not None:",
                      "                _carte.remove(_asso)",
                      "            else:",
                      "                _asso = (self.VALORI[0], _s)  # mazzo senza assi: l'asso si aggiunge",
                      "                self._assi_aggiunti += 1",
                      "            _p.append(_asso)"]
            elif schema == "re_sulle_prime" and genere == "multi":
                L += [f"        for _i in range(min({n}, len(self.{z}))):  # un re sulle prime pile",
                      "            _re = next((_c for _c in _carte[_pos:] if _c[0] == self.VALORI[-1]), None)",
                      "            if _re is not None:",
                      "                _carte.remove(_re)",
                      f"                self.{z}[_i].append(_re)"]
            elif genere == "singola":
                if schema == "resto":
                    # Le carte rimaste in mano si posano così come sono: la prossima carta
                    # del mazzo resta in cima (l'ultima della lista è la cima della pila).
                    L += [f"        self.{z}.extend(reversed(_carte[_pos:]))  # in cima la prossima carta del mazzo",
                          "        _pos = len(_carte)"]
                else:
                    if schema != "n_carte":
                        L.append(f"        # «{schema}» vale per le zone a più pile: qui {n} carte")
                    L += [f"        self.{z}.extend(_carte[_pos:_pos + {n}])", f"        _pos += {n}"]
            elif genere == "multi":
                if schema == "resto":
                    L += [f"        for _i, _c in enumerate(_carte[_pos:]):  # una carta per pila a giro",
                          f"            self.{z}[_i % len(self.{z})].append(_c)",
                          "        _pos = len(_carte)"]
                elif schema == "a_giro":
                    L += [f"        for _i in range({n}):  # una carta per pila, a giro",
                          f"            self.{z}[_i % len(self.{z})].append(_carte[_pos + _i])",
                          f"        _pos += {n}"]
                else:
                    quante = f"{n} + _i" if schema == "scala" else f"{n}"
                    L += [f"        for _i in range(len(self.{z})):",
                          f"            self.{z}[_i].extend(_carte[_pos:_pos + {quante}])",
                          f"            _pos += {quante}"]
                if cop != "nessuna":
                    meno = " - 1" if cop in ("tranne_ultima", "alternate") else ""
                    L += [f"        self.{z}_coperte = [max(len(_p){meno}, 0) for _p in self.{z}]"]
                    if cop == "alternate":
                        L += [f"        self.{z}_viste = [tuple(range(len(_p) - 1, -1, -2)) for _p in self.{z}]"
                              "  # dalla cima, una sì e una no",
                              f"        self._scopri_{z}()"]
            elif genere == "basi" and schema in ("assi", "re"):
                quale = "self.VALORI[0]" if schema == "assi" else "self.VALORI[-1]"
                L += [f"        for _s in self.{z}:  # {'l\'asso' if schema == 'assi' else 'il re'} di ogni seme va sulla sua base",
                      f"            _asso = next((_c for _c in _carte[_pos:] if _c == ({quale}, _s)), None)",
                      f"            if _asso is not None:",
                      f"                _carte.remove(_asso)",
                      f"                self.{z}[_s].append(_asso)"]
            else:
                L.append(f"        # DA COMPLETARE: distribuire nella zona «{z}» ({zone[z]['tipo']})")
        if not any(d["schema"] in ("resto", "in_fila", "con_basi", "esilio", "al_posto") for d in passi):
            L.append("        # Le carte non distribuite restano fuori dal gioco.")
        for z in dict.fromkeys(self._vincoli(m).get("re_in_fondo") for m in self._get_mosse_dsl()):
            if z:       # anche alla distribuzione i Re scoperti in cima vanno sotto la pila
                L += [f"        for _i, _p in enumerate(self.{z}):  # un Re scoperto va sotto la sua pila",
                      "            while len(_p) > 1 and _p[-1][0] == 'K' and any(_c[0] != 'K' for _c in _p):",
                      "                _p.insert(0, _p.pop())"]
                if z in self._zone_coperte():
                    L.append(f"                self.{z}_coperte[_i] = min(self.{z}_coperte[_i] + 1, len(_p) - 1)")
        for a in self._attributi_vincoli():
            if a.startswith("_da_sistemare_"):
                L.append(f"        self.{a} = self._carte_rimaste()")
        if self._righe_del_seme():
            z, valori = self._righe_del_seme()
            L.append(f"        self._semi_riga = ('',) * (len(self.{z}) // {len(valori)})  # ancora da scegliere")
        L += ["        " + r for r in self._aggiorna_uscite()]
        if self._zona_pensata() != "_pensata":
            L.append("        self._pensa()  # la prima carta pensata")
        for m in self._get_mosse_dsl():
            if m.get("effetto") == "gira_sotto":
                z = m["a_zona"]
                L += ["        # Si scopre la carta in cima all'ultima pila: da lì si comincia",
                      f"        self._corrente = len(self.{z}) - 1",
                      f"        self.{z}_coperte[-1] -= 1"]
                break
        return "\n".join(L)

    def _genera_build_snapshot(self):
        nome_key = self._get_nome_key()
        zone = self._get_tableau_spec()["zone"]
        lines = [
            '    def _build_snapshot(self, label: str = "") -> dict:',
            '        """Snapshot nel formato zones/tableau/type per il replay.',
            '        Ogni valore e una copia indipendente (deep copy) per il replay corretto.',
            '        """',
            '        return {',
            '            "zones": {',
            '                "tableau": {',
            f'                    "type": "{nome_key}",',
            '                    "data": {',
        ]
        for z in zone:
            n, t = z["nome"], z["tipo"]
            if t == "basi_seme":
                lines.append(f'                        "{n}": {{s: list(v) for s, v in getattr(self, "{n}", {{}}).items()}},')
            elif t == "contatore" and z.get("conta") == "carte_rimaste":
                lines.append(f'                        "{n}": self._carte_rimaste(),')
            elif t == "contatore" and z.get("conta") == "carte_uscite":
                lines.append(f'                        "{n}": len(self._mazzo_orig) - self._carte_rimaste(),')
            elif t == "contatore":
                lines.append(f'                        "{n}": getattr(self, "{n}", 0),')
                if n == self._contatore_detto():
                    # il valore detto con l'ultima carta girata (il contatore conta le carte):
                    # è quello che il tavolo mostra, «Asso» e non «11»
                    lines.append(f'                        "{n}_detto": ({{"1": "Asso"}}.get(_v := self.VALORI['
                                 f'(self.{n} - 1) % {self._ciclo_conteggio()}], _v) if self.{n} else ""),')
            elif t in ("slot_singolo", "carta_pensata"):
                lines.append(f'                        "{n}": getattr(self, "{n}", None),')
            elif t in self._TIPI_MULTI:
                lines.append(f'                        "{n}": [list(c) for c in getattr(self, "{n}", [])],')
                if n in self._zone_coperte():
                    lines.append(f'                        "{n}_coperte": list(self.{n}_coperte),')
                if n in self._zone_girate():
                    lines.append(f'                        "{n}_girate": self.{n}_girate,')
                if n in self._zone_scoperte_sotto():
                    lines.append(f'                        "{n}_scoperte_sotto": list(self.{n}_scoperte_sotto),')
            elif t in ("piramide", "tripeaks"):
                lines.append(f'                        "{n}": [list(riga) for riga in getattr(self, "{n}", [])],')
            elif t == "circolare":
                lines.append(f'                        "{n}": list(getattr(self, "{n}", [])),')
            elif t == "griglia_righe":
                lines.append(f'                        "{n}": {{s: [list(slot) for slot in riga] for s, riga in getattr(self, "{n}", {{}}).items()}},')
            else:
                lines.append(f'                        "{n}": list(getattr(self, "{n}", [])),')
        lines += ['                    },', '                },',
                  '            },', '            "mossa": label,', '        }']
        return "\n".join(lines)

    def _scale_minime(self, zone: list, disegnate: dict) -> tuple[float, float]:
        """Scale orizzontale e verticale sotto le quali, nella rigiocata, due zone
        disegnate separate si sovrapporrebbero: le distanze del Designer si scalano
        con la finestra, le carte (48×64) no."""
        carta_w, carta_h, stacco = 48, 64, 20

        def ingombro(z, it):
            """(pile affiancate, file) della zona; None dove non si può dire."""
            tipo = z["tipo"]
            n = int(z.get("n") or it.props.get("n") or 1)
            if tipo == "basi_seme":
                semi = len(self._get_semi_usati())
                return (1, semi) if it.h > it.w * 1.5 else (semi, 1)
            if tipo == "colonne":
                return n, 1                      # in altezza: almeno una carta
            if tipo == "righe":
                return None, n
            if disposizione_zona(z)[0] == "trapunta":
                nc = max(1, int(it.props.get("n_cols", 8)))
                passo = (carta_w + carta_h) / 2 + 3     # celle quadrate incastrate
                largo = (nc - 1) * passo + carta_h
                return largo / (carta_w + 4), -(-n // nc) * passo / carta_h
            if it.tipo == "griglia":
                nc = max(1, int(it.props.get("n_cols", 4)))
                return nc, max(1, int(it.props.get("n_rows", -(-n // nc))))
            if tipo in ("pila", "pila_coperta", "scarti", "slot_singolo", "carta_pensata"):
                return 1, 1
            return None, None

        sx = sy = 0.0
        for za in zone:
            a = disegnate.get(za["nome"])
            if a is None:
                continue
            pile, file = ingombro(za, a)
            for zb in zone:
                b = disegnate.get(zb["nome"])
                if b is None or b is a:
                    continue
                affiancate = a.y < b.y + b.h and b.y < a.y + a.h
                incolonnate = a.x < b.x + b.w and b.x < a.x + a.w
                if pile and affiancate and a.x + a.w <= b.x:
                    sx = max(sx, (pile * (carta_w + 4) + stacco) / (b.x - a.x))
                if file and incolonnate and a.y + a.h <= b.y:
                    sy = max(sy, (file * carta_h + 8) / (b.y - a.y))
        # oltre 4 il tavolo diventerebbe enorme: meglio una piccola sovrapposizione
        return round(min(sx, 4.0), 2), round(min(sy, 4.0), 2)

    def _genera_builder_layout(self):
        """La funzione disegna_tavolo() del gioco (tab Builder)."""
        if self._builder_orig and self._meta("usa_builder_orig"):
            return self._genera_builder_originale()
        zone     = self._get_tableau_spec()["zone"]
        # Zone disegnate nel Designer (stesso nome): la loro posizione viene da lì
        designer = {it.nome: it for it in self._elementi()}
        disegnate = {z["nome"]: designer[z["nome"]] for z in zone if z["nome"] in designer}
        auto = [z for z in zone if z["nome"] not in disegnate]

        origine = ("le zone sono nelle posizioni del Designer tavolo"
                   if disegnate else "disposizione automatica; personalizzare x/y")
        lines = [
            f'def disegna_tavolo(zona, width, height):',
            f'    """Builder layout per {self._get_nome()} ({origine})."""',
            f'    data = zona.get("data", {{}})',
            f'    nodi = []',
            f'    CARD_W, CARD_H = 48, 64',
            f'    GAP_X   = 14',
            f'    margin_x = max(int(width * 0.04), 16)',
            f'    margin_y = 30',
            f'    col_w    = CARD_W + GAP_X',
        ]
        if disegnate:
            bx = min(it.x for it in disegnate.values())
            by = min(it.y for it in disegnate.values())
            bw = max(1, max(it.x + it.w for it in disegnate.values()) - bx)
            bh = max(1, max(it.y + it.h for it in disegnate.values()) - by)
            sx_min, sy_min = self._scale_minime(zone, disegnate)
            # Le zone senza posizione nel Designer vanno sotto: si lascia loro spazio
            riserva = ("0" if not auto else
                       "(CARD_H + 24) * %d" % (1 + sum(z["tipo"] == "colonne" for z in auto)))
            lines += [
                f'    # Area del Designer tavolo (in pixel del Designer), scalata sul tavolo',
                f'    BB_X, BB_Y, BB_W, BB_H = {bx}, {by}, {bw}, {bh}',
                f'    _sc = max(0.2, min((width - 2 * margin_x) / BB_W,',
                f'                       (height - 2 * margin_y - {riserva}) / BB_H))',
                f'    # mai così stretto che due zone si sovrappongano (si scorre il tavolo)',
                f'    _sx, _sy = max(_sc, {sx_min}), max(_sc, {sy_min})',
                f'    _y_auto = margin_y + int(BB_H * _sy) + 24   # zone non disegnate',
            ]
        else:
            lines.append(f'    _y_auto = margin_y')
        lines.append('')

        # Zone disposte a stella (campo Disposizione «stella:N»): anelli concentrici
        # con lo stesso centro, nel rettangolo che le contiene tutte nel Designer
        stelle = {z["nome"]: disposizione_zona(z)[1] for z in zone
                  if z["tipo"] in TIPI_DISPOSIZIONE and disposizione_zona(z)[0] == "stella"}
        if stelle:
            anello_max = max(stelle.values())
            lines += [
                f'    # ── stella: anelli concentrici fino all\'anello {anello_max} (core/geometria.py) ──',
                f'    from core.geometria import stella_in_rettangolo as _stella, misura_stella as _misura_stella',
            ]
            nella = [disegnate[n] for n in stelle if n in disegnate]
            if nella:
                sx = min(it.x for it in nella)
                sy = min(it.y for it in nella)
                sw = max(it.x + it.w for it in nella) - sx
                sh = max(it.y + it.h for it in nella) - sy
                lines += [
                    f'    _stella_x0 = margin_x + int(({sx} - BB_X) * _sx)',
                    f'    _stella_y0 = margin_y + int(({sy} - BB_Y) * _sy)',
                    f'    _stella_w, _stella_h = int({sw} * _sc), int({sh} * _sc)',
                    f'    # la stella non si schiaccia: almeno le carte affiancate con il loro spazio',
                    f'    _stella_w, _stella_h = (max(_stella_w, int(_misura_stella({anello_max}, CARD_W, CARD_H)[0])),',
                    f'                            max(_stella_h, int(_misura_stella({anello_max}, CARD_W, CARD_H)[1])))',
                ]
            else:
                lines += [
                    f'    _stella_w, _stella_h = (int(_v) for _v in _misura_stella({anello_max}, CARD_W, CARD_H))',
                    f'    _stella_x0, _stella_y0 = margin_x, _y_auto',
                    f'    _y_auto += _stella_h + 24',
                ]
            lines.append('')

        # Pile di una zona multipla: in orizzontale, tranne «righe» (in verticale)
        n_pile = {"basi_seme": 4}
        col = 0
        riga2 = 0   # zone a colonne già disposte sotto la prima fila
        for z in zone:
            n, t, lbl = z["nome"], z["tipo"], z.get("etichetta", z["nome"])
            lines.append(f'    # ── {n} ({t}) ──')
            it = disegnate.get(n)
            np_ = n_pile.get(t, z.get("n", 7 if t == "colonne" else 4 if t in ("righe", "griglia") else 5))
            if it is not None:
                verticale = t in ("righe", "file_aperte")
                lines += [
                    f'    _{n}_x0 = margin_x + int(({it.x} - BB_X) * _sx)',
                    f'    _{n}_y0 = margin_y + int(({it.y} - BB_Y) * _sy)',
                    f'    _{n}_w, _{n}_h = int({it.w} * _sc), int({it.h} * _sc)',
                ]
                if it.tipo == "griglia":
                    # Pile disposte su più righe, come le disegna il Designer
                    nc = max(1, int(it.props.get("n_cols", 4)))
                    nr = max(1, int(it.props.get("n_rows", 1)))
                    if self._pile_secondo_mazzo(z) == "len(self.SEMI) * (len(self.VALORI) - 1)":
                        # una riga per seme: le colonne seguono il mazzo scelto (9 o 12 posti)
                        lines += [f'    _{n}_nc = max(1, len(data.get("{n}", [])) // {nr})   # pile per riga']
                    else:
                        lines += [f'    _{n}_nc = {nc}   # pile per riga']
                    lines += [f'    _{n}_dx, _{n}_dy = max(_{n}_w // _{n}_nc, CARD_W + 4), 0',
                              f'    _{n}_dr = max(_{n}_h // {nr}, CARD_H + 4)   # passo tra le righe']
                elif verticale:
                    lines.append(f'    _{n}_dx, _{n}_dy = 0, max(_{n}_h // {np_}, CARD_H // 2)')
                    lines.append(f'    _{n}_nc, _{n}_dr = {np_}, 0   # una sola fila')
                else:
                    lines.append(f'    _{n}_dx, _{n}_dy = max(_{n}_w // {np_}, CARD_W + 4), 0')
                    lines.append(f'    _{n}_nc, _{n}_dr = {np_}, 0   # una sola fila')
            else:
                # Disposizione automatica: prima fila da sinistra, colonne sotto
                y0 = (f'_y_auto + CARD_H + 24 + {riga2} * (CARD_H + 24)' if t == "colonne"
                      else '_y_auto')
                if t in ("piramide", "tripeaks", "griglia_righe", "file_aperte"):
                    x0 = 'margin_x'
                else:
                    x0 = f'margin_x + {col} * col_w'
                if t == "file_aperte":
                    # Una fila sotto l'altra, larghe quanto il tavolo
                    lines += [
                        f'    _{n}_x0, _{n}_y0 = {x0}, {y0}',
                        f'    _{n}_w, _{n}_h = width - 2 * margin_x, {np_} * (CARD_H + 12)',
                        f'    _{n}_dx, _{n}_dy = 0, CARD_H + 12',
                        f'    _{n}_nc, _{n}_dr = {np_}, 0',
                    ]
                else:
                    lines += [
                        f'    _{n}_x0, _{n}_y0 = {x0}, {y0}',
                        f'    _{n}_w, _{n}_h = {np_} * col_w, CARD_H',
                        f'    _{n}_dx, _{n}_dy = col_w, 0',
                        f'    _{n}_nc, _{n}_dr = {np_}, 0   # una sola fila',
                    ]
            raw_default = '{}' if t == 'basi_seme' else '[]'
            lines.append(f'    {n}_raw = data.get("{n}", {raw_default})')
            disp = disposizione_zona(z)[0] if t in TIPI_DISPOSIZIONE else ""

            if disp == "figura":
                # ogni pila al suo posto della figura, con la sua inclinazione
                insieme = [(disposizione_zona(zb)[1], disegnate[zb["nome"]]) for zb in zone
                           if disposizione_zona(zb)[0] == "figura" and zb["nome"] in disegnate]
                ventagli = []           # (dx, dy, spazio) delle pile che si aprono in un verso
                if versi_figura(z):
                    in_figura = [zb for zb in zone if disposizione_zona(zb)[0] == "figura"]
                    spazi = spazi_ventagli([(disposizione_zona(zb)[1], versi_figura(zb)) for zb in in_figura],
                                           64 / 48)[in_figura.index(z)]
                    ventagli = [(*VERSI_FIGURA.get(v, (0, 0)), 99 if s is None else round(s, 2))
                                for v, s in zip(versi_figura(z), spazi)]
                qx, qy, qw, _ = quadro_figura([p for posti, _ in insieme for p in posti], 64 / 48)
                sinistra = min(b.x for _, b in insieme)
                centro = (sinistra + max(b.x + b.w for _, b in insieme)) / 2
                cima = min(b.y for _, b in insieme)
                if t == "basi_seme":
                    pile = (f'list({n}_raw.values()) if isinstance({n}_raw, dict) '
                            f'else list({n}_raw or [])')
                elif t in ("pila", "pila_coperta", "scarti"):
                    pile = f'[list({n}_raw or [])]'
                else:
                    pile = f'{n}_raw if isinstance({n}_raw, list) else []'
                lines += [
                    f'    _{n}_lst = {pile}',
                    f'    _{n}_cop = data.get("{n}_coperte", [0] * len(_{n}_lst))',
                    f'    _fig_x0 = margin_x + int(({centro} - BB_X) * _sx) - int({qx + qw / 2:.4f} * CARD_W)',
                    f'    _fig_y0 = margin_y + int(({cima} - BB_Y) * _sy) - int({qy:.4f} * CARD_W)',
                ]
                posti_f = list(disposizione_zona(z)[1])
                stesa = t in ("pila", "scarti") and len(posti_f) > 1
                lines += [f'    for _ci, (_x, _y, _a) in enumerate({posti_f!r}):']
                if stesa:       # la carta in cima al primo posto, poi quelle sotto
                    lines += [f'        _p = _{n}_lst[0] if _{n}_lst else []',
                              f'        _pila = [_p[-1 - _ci]] if _ci < len(_p) else []',
                              f'        _nc   = 0']
                else:
                    lines += [
                        f'        _pila = _{n}_lst[_ci] if _ci < len(_{n}_lst) else []',
                        f'        _pila = _pila if isinstance(_pila, list) else [_pila]',
                        f'        _nc   = _{n}_cop[_ci] if isinstance(_{n}_cop, list) and _ci < len(_{n}_cop) else 0']
                lines += [
                    *([f'        _nc   = len(_pila)'] if t == "pila_coperta" else []),
                    f'        _top  = _pila[-1] if _pila else None',
                    f'        _cor  = _a % 180 == 90',
                    f'        nodi.append({{',
                    f'            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,',
                    f'            "x":          _fig_x0 + int(_x * CARD_W) - (CARD_H if _cor else CARD_W) // 2,',
                    f'            "y":          _fig_y0 + int(_y * CARD_W) - (CARD_W if _cor else CARD_H) // 2,',
                    f'            "coricata":   _cor,',
                    f'            "angolo":     0 if _a % 90 == 0 else _a,',
                    f'            "visibile":   True,',
                    f'            "cliccabile": _top is not None,',
                    f'            "vuoto":      _top is None,',
                    f'            "depth":      len(_pila),',
                    f'            "carte":      len(_pila),',
                    f'        }})',
                ]
                if ventagli:            # le pile che si aprono verso destra o verso il basso
                    lines += [
                        f'        _dx, _dy, _spazio = {ventagli!r}[_ci]',
                        f'        if _dx or _dy:          # centrate sul posto, senza coprire altre pile',
                        f'            _primo, _salti = nodi.pop(), max(1, len(_pila) - 1)',
                        f'            _passo = min(16, _spazio * CARD_W / _salti)',
                        f'            if _dx:',
                        f'                _passo = max(4, min(_passo, 2 * (_primo["x"] - margin_x - CARD_W - 8) / _salti))',
                        f'            _meta = _passo * (len(_pila) - 1) / 2 if _pila else 0',
                        f'            for _j, _c in enumerate(_pila or [None]):',
                        f'                nodi.append(dict(_primo, carta="##" if _c is not None and _j < _nc else _c,',
                        f'                                 x=_primo["x"] + int(_dx * (_passo * _j - _meta)),',
                        f'                                 y=_primo["y"] + int(_dy * (_passo * _j - _meta)), carte=0))',
                    ]
                elif t == "colonne":    # sotto la cima, le altre carte della colonna a ventaglio
                    lines += [
                        f'        _primo = nodi.pop()',
                        f'        for _j, _c in enumerate(_pila or [None]):',
                        (f'            nodi.append(dict(_primo, carta="##" if _c is not None and _j in data["{n}_girate"][_ci] else _c,'
                         if n in self._zone_girate() else
                         f'            nodi.append(dict(_primo, carta="##" if _c is not None and _j < _nc else _c,'),
                        f'                             y=_primo["y"] + 16 * _j, carte=0))',
                    ]

            elif disp == "stella":
                # Pile sull'anello della stella: di ogni pila si vede la cima, con il numero di carte
                singola = t not in TIPI_MULTI      # pila sola (il centro): lista di carte
                n_pos = 1 if singola else int(z.get("n", 8))
                if t == "basi_seme":        # una pila per seme
                    singola, n_pos = False, 4
                    lines += [f'    if isinstance({n}_raw, dict):',
                              f'        {n}_raw = [{n}_raw.get(_s, []) for _s in ("c", "q", "f", "p")]']
                lines += [
                    (f'    _{n}_lst = [{n}_raw if isinstance({n}_raw, list) else []]' if singola else
                     f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []'),
                    f'    _{n}_cop = data.get("{n}_coperte", [0] * len(_{n}_lst))',
                    f'    for _ci, (_x, _y) in enumerate(_stella({stelle[n]}, {n_pos}, {max(stelle.values())},',
                    f'                                           _stella_x0, _stella_y0, _stella_w, _stella_h,',
                    f'                                           CARD_W, CARD_H)):',
                    f'        _pila = _{n}_lst[_ci] if _ci < len(_{n}_lst) else []',
                    f'        _nc   = _{n}_cop[_ci] if isinstance(_{n}_cop, list) and _ci < len(_{n}_cop) else 0',
                    f'        _top  = _pila[-1] if _pila else None',
                    f'        nodi.append({{',
                    f'            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,',
                    f'            "x":          int(_x),',
                    f'            "y":          int(_y),',
                    f'            "visibile":   True,',
                    f'            "cliccabile": _top is not None,',
                    f'            "vuoto":      _top is None,',
                    f'            "depth":      len(_pila),',
                    f'            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila',
                    f'        }})',
                ]

            elif disp == "celle":
                # Ogni pila al suo posto della griglia: si vede la cima
                posti = list(disposizione_zona(z)[1])
                # una zona disegnata dentro un'altra «celle» (il Sultano tra le basi) usa
                # la sua origine e la sua griglia di posti, come nella partita a mano
                origine_x, origine_y, griglia = f"_{n}_x0", f"_{n}_y0", posti
                it = disegnate.get(n)
                madri = [] if it is None else [
                    (b, zb) for zb in zone
                    for b in [disegnate.get(zb["nome"])]
                    if b is not None and b is not it and disposizione_zona(zb)[0] == "celle"
                    and it.w * it.h < b.w * b.h and it.x >= b.x and it.y >= b.y
                    and it.x + it.w <= b.x + b.w and it.y + it.h <= b.y + b.h]
                if madri:
                    madre, z_madre = max(madri, key=lambda m: m[0].w * m[0].h)
                    origine_x = f"margin_x + int(({madre.x} - BB_X) * _sx)"
                    origine_y = f"margin_y + int(({madre.y} - BB_Y) * _sy)"
                    griglia = list(disposizione_zona(z_madre)[1])
                x_min, y_min = min(x for x, _ in griglia), min(y for _, y in griglia)
                posti = [(x - x_min, y - y_min) for x, y in posti]
                # la griglia di posti è centrata sul riquadro disegnato, come nella partita a
                # mano: il passo delle carte non segue la scala, e zone centrate l'una
                # sull'altra (la T di Toni) devono restare in colonna
                riquadro = madri and max(madri, key=lambda m: m[0].w * m[0].h)[0] or it
                if riquadro is not None:
                    larghe = max(x for x, _ in griglia) - x_min
                    origine_x = (f"margin_x + int(({riquadro.x + riquadro.w / 2} - BB_X) * _sx)"
                                 f" - int(({larghe} * (CARD_W + GAP_X) + CARD_W) / 2)")
                # le pile come lista: le basi per seme arrivano come {seme: pila}, una
                # pila singola come lista di carte
                if t == "basi_seme":
                    pile = (f'list({n}_raw.values()) if isinstance({n}_raw, dict) '
                            f'else list({n}_raw or [])')
                elif t in ("pila", "pila_coperta", "scarti"):
                    pile = f'[list({n}_raw or [])]'
                else:
                    pile = f'{n}_raw if isinstance({n}_raw, list) else []'
                lines += [
                    f'    _{n}_lst = {pile}',
                    f'    _{n}_cop = data.get("{n}_coperte", [0] * len(_{n}_lst))',
                    f'    for _ci, (_x, _y) in enumerate({posti!r}):',
                    f'        _pila = _{n}_lst[_ci] if _ci < len(_{n}_lst) else []',
                    f'        _pila = _pila if isinstance(_pila, list) else [_pila]',
                    f'        _nc   = _{n}_cop[_ci] if isinstance(_{n}_cop, list) and _ci < len(_{n}_cop) else 0',
                    f'        _top  = _pila[-1] if _pila else None',
                    f'        nodi.append({{',
                    f'            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,',
                    f'            "x":          {origine_x} + int(_x * (CARD_W + GAP_X)),',
                    f'            "y":          {origine_y} + int(_y * (CARD_H + 4)),',
                    f'            "visibile":   True,',
                    f'            "cliccabile": _top is not None,',
                    f'            "vuoto":      _top is None,',
                    f'            "depth":      len(_pila),',
                    f'            "carte":      len(_pila),',
                    f'        }})',
                ]

            elif disp == "trapunta":
                # Carte in piedi e coricate a scacchiera, su celle quadrate incastrate
                it = disegnate.get(n)
                colonne = max(1, int((it.props.get("n_cols") if it else 0)
                                     or (z.get("forma") or {}).get("colonne") or 8))
                lines += [
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    _{n}_passo = (CARD_W + CARD_H) // 2 + 3',
                    f'    _{n}_largo = {colonne - 1} * _{n}_passo + CARD_H',
                    f'    _{n}_sx = _{n}_x0 + max(0, ({"_" + n + "_w" if it else "_" + n + "_largo"} - _{n}_largo) // 2)',
                    f'    for _ci, _pila in enumerate(_{n}_lst):',
                    f'        _riga, _col = divmod(_ci, {colonne})',
                    f'        _coricata = (_riga + _col) % 2 == 1',
                    f'        _top = _pila[-1] if _pila else None',
                    f'        nodi.append({{',
                    f'            "carta":      _top,',
                    f'            "x":          _{n}_sx + _col * _{n}_passo + (0 if _coricata else (CARD_H - CARD_W) // 2),',
                    f'            "y":          _{n}_y0 + _riga * _{n}_passo + ((CARD_H - CARD_W) // 2 if _coricata else 0),',
                    f'            "coricata":   _coricata,',
                    f'            "visibile":   True,',
                    f'            "cliccabile": _top is not None,',
                    f'            "vuoto":      _top is None,',
                    f'            "depth":      len(_pila),',
                    f'            "carte":      len(_pila),',
                    f'        }})',
                ]

            elif disp == "triangolo" and t == "griglia":
                # File sempre più corte e centrate: di ogni pila si vede la cima
                n_pos = int(z.get("n", 10))
                lunga = next(k for k in range(1, n_pos + 1) if k * (k + 1) // 2 >= n_pos)
                lines += [
                    f'    from core.geometria import posti_triangolo as _triangolo',
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    _{n}_cop = data.get("{n}_coperte", [0] * len(_{n}_lst))',
                    f'    _{n}_sx = _{n}_x0 + max(0, (_{n}_w - {lunga} * (CARD_W + GAP_X)) // 2)',
                    f'    for _ci, (_x, _riga) in enumerate(_triangolo({n_pos})):',
                    f'        _pila = _{n}_lst[_ci] if _ci < len(_{n}_lst) else []',
                    f'        _nc   = _{n}_cop[_ci] if isinstance(_{n}_cop, list) and _ci < len(_{n}_cop) else 0',
                    f'        _top  = _pila[-1] if _pila else None',
                    f'        nodi.append({{',
                    f'            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,',
                    f'            "x":          _{n}_sx + int(_x * (CARD_W + GAP_X)),',
                    f'            "y":          _{n}_y0 + _riga * (CARD_H + 4),',
                    f'            "visibile":   True,',
                    f'            "cliccabile": _top is not None,',
                    f'            "vuoto":      _top is None,',
                    f'            "depth":      len(_pila),',
                    f'            "carte":      len(_pila),',
                    f'        }})',
                ]

            elif disp == "due_colonne" and t == "griglia":
                # La prima metà delle pile in una colonna a destra, l'altra a sinistra
                meta = (int(z.get("n", 12)) + 1) // 2
                lines += [
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    for _ci, _pila in enumerate(_{n}_lst):',
                    f'        _top = _pila[-1] if _pila else None',
                    f'        nodi.append({{"carta": _top, "x": _{n}_x0 + (max(0, _{n}_w - CARD_W) if _ci < {meta} else 0),',
                    f'                     "y": _{n}_y0 + (_ci % {meta}) * (CARD_H + 6), "visibile": True,',
                    f'                     "cliccabile": _top is not None, "vuoto": _top is None,',
                    f'                     "depth": len(_pila), "carte": len(_pila)}})',
                ]

            elif disp == "specchio" and t == "righe":
                # File a coppie ai lati del centro: le pari si aprono verso sinistra, le dispari
                # verso destra; il dorso o la carta scoperta secondo i conteggi delle coperte
                lines += [
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    _{n}_cop = data.get("{n}_coperte", [0] * len(_{n}_lst))',
                    f'    _{n}_mezzo = _{n}_x0 + max(_{n}_w // 2, 6 * 20 + CARD_W)',
                    f'    for _ci, _fila in enumerate(_{n}_lst):',
                    f'        _verso = -1 if _ci % 2 == 0 else 1',
                    f'        _x = _{n}_mezzo + _verso * int(CARD_W * 0.7) - (CARD_W if _verso < 0 else 0)',
                    f'        _y = _{n}_y0 + (_ci // 2) * (CARD_H + 6)',
                    f'        _nc = _{n}_cop[_ci] if isinstance(_{n}_cop, list) and _ci < len(_{n}_cop) else 0',
                    f'        if not _fila:',
                    f'            nodi.append({{"carta": None, "x": _x, "y": _y, "visibile": True,',
                    f'                         "cliccabile": False, "vuoto": True, "depth": 0}})',
                    f'        for _k, _carta in enumerate(_fila):',
                    f'            nodi.append({{"carta": "##" if _k < _nc else _carta, "x": _x + _verso * _k * 20,',
                    f'                         "y": _y, "visibile": True, "cliccabile": _k == len(_fila) - 1,',
                    f'                         "vuoto": False, "depth": _k}})',
                ]

            elif disp == "serpente":
                # Carte affiancate senza sovrapporsi; al bordo si scende e si torna indietro
                n_file = z.get("n", 1)
                lines += [
                    f'    from core.geometria import serpente as _serpente, altezza_serpente as _alt_serpente',
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    _{n}_larga = max(_{n}_w, width - _{n}_x0 - margin_x, CARD_W)',
                    f'    _yf = _{n}_y0',
                    f'    for _fi in range({n_file}):',
                    f'        _fila = _{n}_lst[_fi] if _fi < len(_{n}_lst) else []',
                    f'        if not _fila:',
                    f'            nodi.append({{"carta": None, "x": _{n}_x0, "y": _yf, "visibile": True,',
                    f'                         "cliccabile": False, "vuoto": True, "depth": 0}})',
                    f'        for _k, (_carta, (_x, _y)) in enumerate(zip(_fila, _serpente(len(_fila), _{n}_x0, _yf,',
                    f'                                                                     _{n}_larga, CARD_W, CARD_H))):',
                    f'            nodi.append({{',
                    f'                "carta":      _carta,',
                    f'                "x":          int(_x),',
                    f'                "y":          int(_y),',
                    f'                "visibile":   True,',
                    f'                "cliccabile": True,',
                    f'                "vuoto":      False,',
                    f'                "depth":      _k,',
                    f'                "carte":      len(_fila) if _k == len(_fila) - 1 else 0,',
                    f'            }})',
                    f'        _yf += int(_alt_serpente(max(1, len(_fila)), _{n}_larga, CARD_W, CARD_H)) + 12',
                ]
                if it is None:
                    lines.append(f'    _y_auto = _yf + 12')

            elif t in ("pila", "pila_coperta", "scarti"):
                # La pila coperta mostra il dorso finché ha carte
                dorso = f'"##" if _{n}_lst else None' if t == "pila_coperta" else f"_{n}_top"
                lines += [
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    _{n}_top = _{n}_lst[-1] if _{n}_lst else None',
                    f'    nodi.append({{',
                    f'        "carta":      {dorso},',
                    f'        "x":          _{n}_x0,',
                    f'        "y":          _{n}_y0,',
                    f'        "visibile":   True,',
                    f'        "cliccabile": False,',
                    f'        "vuoto":      _{n}_top is None,',
                    f'        "depth":      len(_{n}_lst),',
                    f'        "carte":      len(_{n}_lst),   # numero di carte (opzione del tavolo)',
                    f'    }})',
                ]
                col += 1

            elif t == "basi_seme":
                if it is not None and it.h > it.w * 1.5:   # alta e stretta: basi in colonna
                    lines.append(f'    _{n}_nc, _{n}_dr, _{n}_dx = 1, CARD_H + 6, 0')
                lines += [
                    f'    _semi_ord_{n} = ["c", "q", "f", "p"]',
                    f'    for _i, _s in enumerate(_semi_ord_{n}):',
                    f'        _p = {n}_raw.get(_s, []) if isinstance({n}_raw, dict) \\',
                    f'            else ({n}_raw[_i] if _i < len({n}_raw) else [])',
                    f'        _c = _p[-1] if _p else None',
                    f'        nodi.append({{',
                    f'            "carta":      _c,',
                    f'            "x":          _{n}_x0 + (_i % _{n}_nc) * _{n}_dx,',
                    f'            "y":          _{n}_y0 + (_i // _{n}_nc) * _{n}_dr + _i * _{n}_dy,',
                    f'            "visibile":   True,',
                    f'            "cliccabile": False,',
                    f'            "vuoto":      _c is None,',
                    f'            "depth":      len(_p),',
                    f'            "carte":      len(_p),',
                    f'        }})',
                ]
                col += 4

            elif t == "colonne":
                # Colonne a ventaglio sotto la prima fila; le carte coperte di dorso ("##")
                n_cols = z.get("n", 7)
                lines += [
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    _{n}_cop = data.get("{n}_coperte", [0] * len(_{n}_lst))',
                    f'    _{n}_sot = data.get("{n}_scoperte_sotto", [])   # scoperte posate sotto le coperte',
                    f'    for _ci in range({n_cols}):',
                    f'        _col = _{n}_lst[_ci] if _ci < len(_{n}_lst) else []',
                    f'        _nc  = _{n}_cop[_ci] if _ci < len(_{n}_cop) else 0',
                    f'        _ns  = _{n}_sot[_ci] if _ci < len(_{n}_sot) else 0',
                    f'        _x   = _{n}_x0 + (_ci % _{n}_nc) * _{n}_dx',
                    f'        if not _col:',
                    f'            nodi.append({{"carta": None, "x": _x, "y": _{n}_y0 + (_ci // _{n}_nc) * _{n}_dr, "visibile": True,',
                    f'                         "cliccabile": False, "vuoto": True, "depth": 0}})',
                    f'        _y = _{n}_y0 + (_ci // _{n}_nc) * _{n}_dr',
                    f'        for _k, _carta in enumerate(_col):',
                    (f'            _coperta = _k in data["{n}_girate"][_ci]' if n in self._zone_girate() else
                     f'            _coperta = _ns <= _k < _nc'),
                    f'            nodi.append({{',
                    f'                "carta":      "##" if _coperta else _carta,',
                    f'                "x":          _x,',
                    f'                "y":          _y,',
                    f'                "visibile":   True,',
                    f'                "cliccabile": True,',
                    f'                "vuoto":      False,',
                    f'                "depth":      _k,',
                    f'                "carte":      len(_col) if _k == len(_col) - 1 else 0,',
                    f'            }})',
                    f'            _y += 8 if _coperta else 40   # il valore della carta resta leggibile',
                ]
                riga2 += 1

            elif t in ("righe", "griglia"):
                n_cols = z.get("n", 4)
                lines += [
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    for _ci in range({n_cols}):',
                    f'        _col = _{n}_lst[_ci] if _ci < len(_{n}_lst) else []',
                    f'        _top = _col[-1] if _col else None',
                    f'        nodi.append({{',
                    f'            "carta":      _top,',
                    f'            "x":          _{n}_x0 + (_ci % _{n}_nc) * _{n}_dx,',
                    f'            "y":          _{n}_y0 + (_ci // _{n}_nc) * _{n}_dr + _ci * _{n}_dy,',
                    f'            "visibile":   True,',
                    f'            "cliccabile": _top is not None,',
                    f'            "vuoto":      _top is None,',
                    f'            "depth":      len(_col),',
                    f'            "carte":      len(_col),',
                    f'        }})',
                ]
                col += n_cols

            elif t == "flauto_di_pan":
                n_pile = z.get("n", 5)
                lines += [
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    for _pi in range({n_pile}):',
                    f'        _pila = _{n}_lst[_pi] if _pi < len(_{n}_lst) else []',
                    f'        _top  = _pila[-1] if _pila else None',
                    f'        nodi.append({{',
                    f'            "carta":    _top,',
                    f'            "x":        _{n}_x0 + (_pi % _{n}_nc) * _{n}_dx,',
                    f'            "y":        _{n}_y0 + (_pi // _{n}_nc) * _{n}_dr,',
                    f'            "visibile": True,',
                    f'            "vuoto":    _top is None,',
                    f'            "depth":    len(_pila),',
                    f'            "carte":    len(_pila),',
                    f'        }})',
                ]
                col += n_pile

            elif t == "tripeaks":
                lines += [
                    f'    # -- {n} (tripeaks): tre picchi con la base condivisa (core/geometria.py) --',
                    f'    from core.geometria import posti_tripeaks as _posti_tp, libera_tripeaks as _libera_tp',
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    _{n}_nr = len(_{n}_lst)   # file',
                    f'    _{n}_xp = _posti_tp(_{n}_nr) if _{n}_nr else {{}}',
                    f'    _{n}_larga = 3 * (_{n}_nr - 1) + 1 if _{n}_nr else 1   # carte affiancate nella base',
                    f'    _{n}_px = max(CARD_W // 2, min(col_w, (width - _{n}_x0 - margin_x - CARD_W) // max(1, _{n}_larga - 1)))',
                    f'    _{n}_py = CARD_H // 2',
                    f'    for _r, _riga in enumerate(_{n}_lst):',
                    f'        for _c, _carta in enumerate(_riga):',
                    f'            # coperta (girata) finché un\'altra carta la copre',
                    f'            _libera = _carta is not None and _libera_tp(_{n}_lst, _r, _c)',
                    f'            nodi.append({{',
                    f'                "carta":    ("##" if not _libera else _carta) if _carta is not None else None,',
                    f'                "x":        _{n}_x0 + int(_{n}_xp[(_r, _c)] * _{n}_px),',
                    f'                "y":        _{n}_y0 + _r * _{n}_py,',
                    f'                "visibile": _carta is not None,',
                    f'                "vuoto":    _carta is None,',
                    f'                "riga":     _r,',
                    f'                "col":      _c,',
                    f'                "depth":    0,',
                    f'            }})',
                ]

            elif t == "piramide":
                lines += [
                    f'    # -- {n} ({t}): struttura triangolare --',
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    _{n}_nr = max((len(_r) for _r in _{n}_lst), default=1)   # carte della fila più larga',
                    # carte affiancate se c'è posto nel tavolo, se no un po' sovrapposte
                    f'    _{n}_px = max(CARD_W // 2, min(col_w, (width - _{n}_x0 - margin_x - CARD_W) // max(1, _{n}_nr - 1)))',
                    f'    _{n}_py = CARD_H // 2',
                    f'    for _r, _riga in enumerate(_{n}_lst):',
                    f'        _xr = _{n}_x0 + (_{n}_nr - len(_riga)) * _{n}_px // 2   # fila centrata',
                    f'        for _c, _carta in enumerate(_riga):',
                    f'            nodi.append({{',
                    f'                "carta":    _carta if _carta is not None else None,',
                    f'                "x":        _xr + _c * _{n}_px,',
                    f'                "y":        _{n}_y0 + _r * _{n}_py,',
                    f'                "visibile": _carta is not None,',
                    f'                "vuoto":    _carta is None,',
                    f'                "riga":     _r,',
                    f'                "col":      _c,',
                    f'                "depth":    0,',
                    f'            }})',
                ]

            elif t == "circolare":
                n_pos = z.get("n", 12)
                lines += [
                    f'    import math as _math',
                    *(['    from core.geometria import posto_in_cerchio as _posto_cerchio']
                      if disp in ("orologio", "ore") else []),
                    f'    _{n}_lst  = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    _cx_{n}   = _{n}_x0 + _{n}_w // 2' if it is not None else f'    _cx_{n}   = width // 2',
                    f'    _cy_{n}   = _{n}_y0 + _{n}_h // 2' if it is not None else f'    _cy_{n}   = _y_auto + 80',
                    (f'    _raggio_{n} = max(min(_{n}_w, _{n}_h) // 2 - CARD_H // 2, CARD_H)' if it is not None
                     else f'    _raggio_{n} = min(width, 200) // 3'),
                    f'    for _ci in range({n_pos}):',
                    (f'        _cs, _sn = _posto_cerchio(_ci, {n_pos}, True)   # ore dell\'orologio, l\'ultima al centro'
                     if disp == "orologio" else
                     f'        _cs, _sn = _posto_cerchio(_ci, {n_pos}, "ore")   # le ore: la prima è l\'una'
                     if disp == "ore" else
                     f'        _ang  = 2 * _math.pi * _ci / {n_pos} - _math.pi / 2'),
                    f'        _pila = _{n}_lst[_ci] if _ci < len(_{n}_lst) else None',
                    f'        # pila (lista di carte, se ne vede la cima) o carta sola',
                    f'        _carta = (_pila[-1] if _pila else None) if isinstance(_pila, list) else _pila',
                ]
                if n in self._zone_coperte():
                    # la carta in cima è coperta se sta tra le coperte e non tra le scoperte posate sotto
                    lines += [
                        f'        _nc = data.get("{n}_coperte", [])',
                        f'        _ns = data.get("{n}_scoperte_sotto", [])',
                        f'        if _carta is not None and _ci < len(_nc) and \\',
                        f'                (_ns[_ci] if _ci < len(_ns) else 0) <= len(_pila) - 1 < _nc[_ci]:',
                        f'            _carta = "##"',
                    ]
                lines += [
                    f'        nodi.append({{',
                    f'            "carta":    _carta,',
                    (f'            "x":        int(_cx_{n} + _raggio_{n} * _cs) - 24,' if disp in ("orologio", "ore") else
                     f'            "x":        int(_cx_{n} + _raggio_{n} * _math.cos(_ang)) - 24,'),
                    (f'            "y":        int(_cy_{n} + _raggio_{n} * _sn) - 32,' if disp in ("orologio", "ore") else
                     f'            "y":        int(_cy_{n} + _raggio_{n} * _math.sin(_ang)) - 32,'),
                    f'            "visibile": True,',
                    f'            "vuoto":    _carta is None,',
                    f'            "depth":    len(_pila) if isinstance(_pila, list) else 0,',
                    f'            "carte":    len(_pila) if isinstance(_pila, list) else 0,',
                    f'        }})',
                ]

            elif t == "cornice":
                # Pile lungo i lati di un rettangolo (core/geometria.py): di ogni pila si vede la cima.
                # La ripartizione delle pile sui lati si decide qui, sulla forma della zona.
                n_pos = int(z.get("n", 16))
                lati_z = z.get("lati") or LATI_PREDEFINITI
                if it is not None:
                    lati = ripartisci_lati(n_pos, lati_z, it.w, it.h)
                else:
                    lati = ripartisci_lati(n_pos, lati_z)
                    larghe, alte = misura_cornice(lati)
                    lines += [f'    _{n}_w, _{n}_h = {larghe} * col_w, {alte} * (CARD_H + 12)']
                if disp == "arco":
                    # le pile su un arco che riempie la zona (core/geometria.py)
                    lines += [
                        f'    from core.geometria import arco_in_rettangolo as _arco',
                        f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                        f'    _{n}_cop = data.get("{n}_coperte", [0] * len(_{n}_lst))',
                        f'    for _ci, (_x, _y) in enumerate(_arco({n_pos}, _{n}_x0, _{n}_y0, _{n}_w, _{n}_h,',
                        f'                                         CARD_W, CARD_H)):',
                    ]
                else:
                    lines += [
                        f'    from core.geometria import cornice_in_rettangolo as _cornice',
                        f'    _{n}_lati = {lati!r}   # lati e pile di ciascuno, nell\'ordine delle pile',
                        f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                        f'    _{n}_cop = data.get("{n}_coperte", [0] * len(_{n}_lst))',
                        f'    for _ci, (_x, _y) in enumerate(_cornice(_{n}_lati, _{n}_x0, _{n}_y0, _{n}_w, _{n}_h,',
                        f'                                            CARD_W, CARD_H)):',
                    ]
                lines += [
                    f'        _pila = _{n}_lst[_ci] if _ci < len(_{n}_lst) else []',
                    f'        _nc   = _{n}_cop[_ci] if _ci < len(_{n}_cop) else 0',
                    f'        _top  = _pila[-1] if _pila else None',
                    f'        nodi.append({{',
                    f'            "carta":      "##" if _top is not None and _nc >= len(_pila) else _top,',
                    f'            "x":          int(_x),',
                    f'            "y":          int(_y),',
                    f'            "visibile":   True,',
                    f'            "cliccabile": _top is not None,',
                    f'            "vuoto":      _top is None,',
                    f'            "depth":      len(_pila),',
                    f'            "conta":      len(_pila),   # il tavolo mostra quante carte ha la pila',
                    f'        }})',
                ]

            elif t == "file_aperte":
                # File di carte tutte scoperte, sovrapposte quanto serve per stare nella larghezza
                n_file = z.get("n", 1)
                lines += [
                    f'    _{n}_lst = {n}_raw if isinstance({n}_raw, list) else []',
                    f'    for _fi in range({n_file}):',
                    f'        _fila = _{n}_lst[_fi] if _fi < len(_{n}_lst) else []',
                    f'        _yf = _{n}_y0 + _fi * max(_{n}_dy, CARD_H + 8)',
                    f'        _px = min(col_w, max(8, (max(_{n}_w, CARD_W) - CARD_W) // max(1, len(_fila) - 1)))',
                    f'        if not _fila:',
                    f'            nodi.append({{"carta": None, "x": _{n}_x0, "y": _yf, "visibile": True,',
                    f'                         "cliccabile": False, "vuoto": True, "depth": 0}})',
                    f'        for _k, _carta in enumerate(_fila):',
                    f'            nodi.append({{',
                    f'                "carta":      _carta,',
                    f'                "x":          _{n}_x0 + _k * _px,',
                    f'                "y":          _yf,',
                    f'                "visibile":   True,',
                    f'                "cliccabile": True,',
                    f'                "vuoto":      False,',
                    f'                "depth":      _k,',
                    f'                "carte":      len(_fila) if _k == len(_fila) - 1 else 0,',
                    f'            }})',
                ]
                if it is None:
                    lines.append(f'    _y_auto += {n_file} * (CARD_H + 12) + 12')

            elif t == "griglia_righe":
                lines += [
                    f'    _{n}_dict = {n}_raw if isinstance({n}_raw, dict) else {{}}',
                    f'    _semi_ord_{n} = ["c", "q", "f", "p"]',
                    f'    for _ri, _s in enumerate(_semi_ord_{n}):',
                    f'        _riga = _{n}_dict.get(_s, [])',
                    f'        for _ci, _slot in enumerate(_riga):',
                    f'            _carta  = _slot[0] if isinstance(_slot, (list, tuple)) else _slot',
                    f'            _coperta = bool(_slot[1]) if isinstance(_slot, (list, tuple)) and len(_slot) > 1 else False',
                    f'            nodi.append({{',
                    f'                "carta":    _carta,',
                    f'                "x":        _{n}_x0 + _ci * col_w,',
                    f'                "y":        _{n}_y0 + _ri * 70,',
                    f'                "visibile": not _coperta,',
                    f'                "vuoto":    _carta is None,',
                    f'                "depth":    0,',
                    f'            }})',
                ]

            elif t in ("slot_singolo", "carta_pensata"):
                lines += [
                    f'    _{n}_carta = {n}_raw if isinstance({n}_raw, (list, tuple)) else None',
                    f'    nodi.append({{',
                    f'        "carta":    _{n}_carta,',
                    f'        "x":        _{n}_x0,',
                    f'        "y":        _{n}_y0,',
                    f'        "visibile": True,',
                    f'        "vuoto":    _{n}_carta is None,',
                    f'        "depth":    0,',
                    f'    }})',
                ]
                col += 1

            elif t == "contatore":
                lines += [
                    # numero detto a voce (Carcerato): il valore detto, non le carte girate
                    f'    _{n}_v = data.get("{n}_detto") or ({n}_raw if isinstance({n}_raw, int) else 0)',
                    f'    nodi.append({{',
                    f'        "tipo":       "contatore",',
                    f'        "label":      "{lbl}",',
                    f'        "valore":     _{n}_v,',
                    f'        "x":          _{n}_x0,',
                    f'        "y":          _{n}_y0,',
                    f'        "visibile":   True,',
                    f'        "cliccabile": False,',
                    f'    }})',
                ]
                # disegnato dentro una disposizione «figura»: sta tra le sue carte, che
                # si misurano in carte e non con la scala del Designer
                it = disegnate.get(n)
                insieme = [(disposizione_zona(zb)[1], disegnate[zb["nome"]], zb["tipo"]) for zb in zone
                           if disposizione_zona(zb)[0] == "figura" and zb["nome"] in disegnate]
                if it is not None and insieme:
                    x0 = min(b.x for _, b, _ in insieme)
                    x1 = max(b.x + b.w for _, b, _ in insieme)
                    y0 = min(b.y for _, b, _ in insieme)
                    y1 = max(b.y + b.h for _, b, _ in insieme)
                    mx, my = it.x + it.w / 2, it.y + it.h / 2
                    if x0 <= mx <= x1 and y0 <= my <= y1:
                        qx, qy, qw, qh = quadro_figura([p for posti, _, _ in insieme for p in posti], 64 / 48)
                        if any(tipo == "colonne" for _, _, tipo in insieme):
                            qh += 1.5       # come nella partita a mano
                        cx = (mx - (x0 + x1) / 2) / (x1 - x0) * qw
                        cy = (my - y0) / (y1 - y0) * qh
                        lines += [
                            f'    nodi[-1]["x"] = margin_x + int(({(x0 + x1) / 2} - BB_X) * _sx) + int({cx:.4f} * CARD_W) - 45',
                            f'    nodi[-1]["y"] = margin_y + int(({y0} - BB_Y) * _sy) + int({cy:.4f} * CARD_W) - 40',
                        ]
                col += 1

            lines.append('')

        lines += [
            '    return nodi',
        ]
        return "\n".join(lines)

    def _genera_builder_originale(self) -> str:
        """Il disegno del tavolo del gioco esportato, copiato com'è."""
        from core.scheda_gioco import come_disegno
        return come_disegno(self._builder_orig["codice"]).rstrip("\n")

    # ------------------------------------------------------------------
    # Generazione codice dal DSL mosse
    # ------------------------------------------------------------------

    def _get_mosse_dsl(self) -> list[dict]:
        """Le regole del DSL, coi vincoli (dopo la barra del parametro) a parte."""
        mosse = []
        for m in self._righe("mosse"):
            m["param"], m["vincoli"] = dsl_vincoli.dividi(m.get("param"))
            mosse.append(m)
        return mosse

    @staticmethod
    def _genera_in_tondo(ordinarie: list) -> list:
        """Metodi per il vincolo «in_tondo»: le mosse delle regole che precedono quella
        vincolata e il controllo che girino soltanto in tondo."""
        return [
            "    def _mosse_ordinarie(self, stato) -> list:",
            "        mosse = []",
            *ordinarie,
            "        return mosse", "",
            "    def _solo_in_tondo(self, mosse, massimo: int = 200) -> bool:",
            '''        """True se si possono solo fare spostamenti che girano in tondo: da questa''',
            "        posizione e da quelle che ne seguono nessuna mossa migliora il risultato e ognuna",
            '''        si può rifare al contrario. Oltre `massimo` posizioni si risponde False."""''',
            "        inizio, risultato = self._salva(), self._risultato()",
            "        viste, da_fare = {self._chiave_posizione()}, [inizio]",
            "        try:",
            "            while da_fare:",
            "                posizione = da_fare.pop()",
            "                self._ripristina(posizione)",
            "                chiave = self._chiave_posizione()",
            "                for _m in self._mosse_ordinarie(None):",
            "                    self._applica_mossa(None, _m)",
            "                    if self._risultato() < risultato:",
            "                        return False  # si progredisce",
            "                    nuova, dopo = self._chiave_posizione(), self._salva()",
            "                    for _r in self._mosse_ordinarie(None):",
            "                        self._applica_mossa(None, _r)",
            "                        torna = self._chiave_posizione() == chiave",
            "                        self._ripristina(dopo)",
            "                        if torna:",
            "                            break",
            "                    else:",
            "                        return False  # mossa senza ritorno: non è un giro a vuoto",
            "                    if nuova not in viste:",
            "                        if len(viste) >= massimo:",
            "                            return False",
            "                        viste.add(nuova)",
            "                        da_fare.append(dopo)",
            "                    self._ripristina(posizione)",
            "            return True",
            "        finally:",
            "            self._ripristina(inizio)", "",
        ]

    def _vincoli(self, m: dict) -> dict:
        try:
            return dsl_vincoli.leggi(m.get("vincoli"))
        except ValueError:
            return {}

    def _attributi_vincoli(self) -> list[str]:
        """Contatori dei vincoli: usi delle regole, turni e ultima regola che ha posato."""
        nomi, zone_arrivo = [], []
        for m in self._get_mosse_dsl():
            nome, voci = m["nome"].replace("-", "_"), self._vincoli(m)
            if "volte" in voci:
                nomi.append(f"_usi_{nome}")
            if "punti_volte" in voci:
                nomi.append(f"_usi_{nome}")
            nomi += [f"_usi_{r}" for r in dsl_vincoli.regole_citate(voci)]
            if "restano_giri" in voci:  # di solito c'è già: è il contatore di quella regola
                nomi.append(f"_giri_{voci['restano_giri']}")
            if "turno" in voci:
                nomi.append(f"_turno_{nome}")
            if "a_vuoto" in voci:
                nomi += [f"_giro_{voci['a_vuoto']}", f"_vuoti_{nome}"]
            if "in_serie" in voci:
                nomi.append("_serie")
            if "mai_di_fila" in voci:
                nomi.append(f"_ultima_{m['a_zona']}")
            for chiave, attr in (("a_rotazione", "_prossima_"), ("una_per_giro", "_serviti_"),
                                 ("progresso", "_da_sistemare_")):
                if chiave in voci:
                    nomi.append(attr + nome)
            if "dopo_carta" in voci:
                nomi.append(f"_uscita_{dsl_vincoli.valori_di(voci['dopo_carta'])[0]}")
            if "riga_del_seme" in voci:
                nomi.append("_semi_riga")
            if m["effetto"] == "scivola":
                nomi.append(f"_verso_{nome}")
            if self._sotto_al_tallone(m):
                nomi.append("_conosciute")
        return list(dict.fromkeys(nomi))

    # ------------------------------------------------------------------
    # Avventure con le carte: punti vita, arma, stanze
    # ------------------------------------------------------------------

    def _contatori_punti(self) -> dict:
        """{contatore: (partenza, massimo o None)} per i contatori «punti(partenza:massimo)»."""
        out = {}
        for z in self._get_tableau_spec()["zone"]:
            mt = re.fullmatch(r"punti\((\d+)(?::(\d+))?\)", str(z.get("conta", "")).replace(" ", ""))
            if z["tipo"] == "contatore" and mt:
                out[z["nome"]] = (int(mt[1]), int(mt[2]) if mt[2] else None)
        return out

    def _punti_vita(self) -> str | None:
        """Il contatore che a 0 fa perdere (fine «punti_a_zero»), o None: con i punti vita ogni
        mossa costa o rende qualcosa e le mosse sono obbligate, e la partita si valuta così."""
        return next((f["zona"] for f in self._get_fine_dsl() if f["tipo"] == "punti_a_zero"
                     and f["esito"] == "sconfitta" and f["zona"] in self._contatori_punti()), None)

    def _usa_forza(self) -> bool:
        """Serve il valore in punti delle carte."""
        return bool(self._punti_vita()) or any({"punti", "deboli"} & set(self._vincoli(m))
                                               for m in self._get_mosse_dsl())

    def _sotto_al_tallone(self, m: dict) -> bool:
        """La regola rimette carte già viste in fondo al tallone (solo nei giochi coi punti vita)."""
        return (m["a"] == "sotto(zona)" and bool(self._punti_vita())
                and self._zone_per_nome().get(m["a_zona"], {}).get("tipo") == "pila_coperta")

    def _righe_punti(self, m: dict, voci: dict) -> list[str]:
        """Dopo la mossa: i punti che dà o toglie la carta appena posata (vincolo «punti»)."""
        contatore, _, quanto = voci["punti"].partition("=")
        if contatore not in self._contatori_punti():
            return []
        massimo = self._contatori_punti()[contatore][1]
        genere = self._genere_zona(m["a_zona"])
        pila = (f"self.{self._zona_uscite()}" if m["a"] == "fuori_gioco" else
                f"self.{m['a_zona']}" if genere == "singola" else f"self.{m['a_zona']}[mossa[3]]")
        una = m["da"] in ("cima(zona)", "ogni_carta(zona)", "esposta(zona)", "ogni_pila(zona)", "pozzo")
        if quanto == "-differenza":
            punti = f"max(0, self._forza({pila}[-1]) - self._forza({pila}[0]))"
        elif quanto[1:] == "valore":
            punti = (f"self._forza({pila}[-1])" if una else
                     f"sum(map(self._forza, {pila}[-mossa[2]:]))")
        else:
            punti = quanto[1:]
        conto = (f"max(0, self.{contatore} - {punti})" if quanto[0] == "-" else
                 f"self.{contatore} + {punti}" if massimo is None else
                 f"min({massimo}, self.{contatore} + {punti})")
        riga = f"self.{contatore} = {conto}"
        if "punti_volte" in voci:
            return [f"if self._usi_{m['nome'].replace('-', '_')} <= {voci['punti_volte']}:  # poi non ha più effetto",
                    f"    {riga}"]
        return [riga]

    def _regole_avventura(self) -> dict:
        """Le regole di un gioco coi punti vita divise per quello che fanno: «arma» (la carta ne
        sostituisce un'altra), «con_arma» (toglie la differenza), «danno», «cura»."""
        out = {}
        for m in self._get_mosse_dsl():
            contatore, _, quanto = self._vincoli(m).get("punti", "").partition("=")
            che = ("arma" if m["effetto"] == "sostituisce" else
                   None if contatore != self._punti_vita() else
                   {"-differenza": "con_arma", "-valore": "danno", "+valore": "cura"}.get(quanto))
            if che and self._genere_zona(m["da_zona"]) in ("singola", "multi"):
                out.setdefault(che, m)
        if "con_arma" in out and self._genere_zona(out["con_arma"]["a_zona"]) not in ("singola", "multi"):
            del out["con_arma"]
        return out

    def _metodi_avventura(self) -> list[str]:
        """_forza() e, nei giochi coi punti vita, i metodi per l'arma e per i testi della partita a mano."""
        if not self._usa_forza():
            return []
        righe = ["    def _forza(self, carta) -> int:",
                 '        """Il valore in punti della carta: il suo rango, se non ne ha uno suo."""',
                 "        return FORZA.get(carta[0]) or self._rango(carta)", ""]
        vita, regole = self._punti_vita(), self._regole_avventura()
        if not vita:
            return righe
        con_arma = regole.get("con_arma")
        if con_arma:
            z = con_arma["a_zona"]
            pila = f"self.{z}" if self._genere_zona(z) == "singola" else f"self.{z}[0]"
            meno = {"pari": "", "meno": " - 1", "scelta": " - (not self.PARI)"}.get(
                self._vincoli(con_arma).get("deboli"))
            righe += ["    def _arma(self) -> tuple:",
                      f'        """(valore della prima carta di {z}, la carta più alta contro cui vale ancora)."""',
                      f"        pila = {pila}",
                      "        if not pila:",
                      "            return 0, 0",
                      "        if len(pila) == 1:" if meno is not None else "        if pila:",
                      "            return self._forza(pila[0]), self._forza_massima"]
            if meno is not None:
                righe.append(f"        return self._forza(pila[0]), self._forza(pila[-1]){meno}")
            etichetta = self._zone_per_nome()[z].get("etichetta") or z
            righe += ["", "    def _etichetta_zona(self, nome: str) -> str:",
                      '        """Il nome scritto sopra una zona («» = quello di sempre): l\'arma dice quanto vale."""',
                      "        valore, limite = self._arma()",
                      f"        if nome != {z!r} or not valore:",
                      '            return ""',
                      "        if limite == self._forza_massima:",
                      f'            return tr("{{zona}}: {{n}}", zona=tr({etichetta!r}), n=valore)',
                      f'        return tr("{{zona}}: {{n}}, vale solo fino a {{limite}}", zona=tr({etichetta!r}), n=valore, limite=limite)',
                      ""]
        nomi = tuple(dict.fromkeys(m["nome"].replace("-", "_") for m in self._get_mosse_dsl()
                                   if m["effetto"] == "sostituisce" or "punti" in self._vincoli(m)))
        etichetta = self._zone_per_nome()[vita].get("etichetta") or vita
        righe += self._metodo_testo_mossa(vita, etichetta, nomi)
        return righe

    def _metodo_testo_mossa(self, vita: str, etichetta: str, nomi: tuple) -> list[str]:
        """_testo_mossa(): la carta, la regola e i punti che restano."""
        zone = {m["nome"].replace("-", "_"): m["da_zona"] for m in self._get_mosse_dsl()
                if m["nome"].replace("-", "_") in nomi
                and m["da"] in ("cima(zona)", "ogni_pila(zona)") and self._genere_zona(m["da_zona"]) in ("singola", "multi")}
        if not zone:
            return []
        generi = {self._genere_zona(z) for z in zone.values()}
        pila = "getattr(self, zona)"
        if generi == {"multi"}:
            pila += "[mossa[1]]"
        elif len(generi) == 2:
            pila = "(getattr(self, zona) if mossa[1] is None else getattr(self, zona)[mossa[1]])"
        return ["    def _testo_mossa(self, mossa) -> str:",
                '        """Che cosa fa una mossa permessa e con quanti punti si resta («» = nessun testo suo)."""',
                f"        zona = {zone!r}.get(mossa[0])",
                "        if zona is None:",
                '            return ""',
                f"        carta, prima, salvato = {pila}[-1], self.{vita}, self._salva()",
                "        self._applica_mossa(None, mossa)",
                f"        dopo = self.{vita}",
                "        self._ripristina(salvato)",
                "        cambio = f\"{dopo - prima:+d}\".replace(\"-\", \"−\") if dopo != prima else \"=\"",
                '        return tr("{carta}: {regola}, {cambio}  →  {zona} {n}", carta=nome_carta(carta),',
                f'                  regola=tr(mossa[0].replace("_", " ")), cambio=cambio, zona=tr({etichetta!r}), n=dopo)',
                ""]

    def _righe_punteggio_vita(self) -> list[str]:
        """_punteggio() di un gioco coi punti vita: la vita, l'arma e quello che resta da affrontare."""
        vita, regole = self._punti_vita(), self._regole_avventura()
        righe = ["    #: pesi di _punteggio: carta tolta, arma, quanto conta che sia già usata; poi le carte",
                 "    #: ancora da giocare: arma, cura, danno",
                 "    PESI = (5.0, 1.3, 0.8, 1.4, 1.1, 0.55)",
                 "",
                 "    def _punteggio(self) -> float:",
                 '        """Quanto è buona la posizione per il look-ahead: i punti che restano, l\'arma e quanto',
                 "        vale ancora, le carte scoperte da giocare. Una carta tolta vale poco: se valesse molto",
                 '        non converrebbe mai lasciare da parte le carte cattive."""',
                 f"        if self.{vita} <= 0:",
                 "            return -1000 - self._risultato()",
                 "        if self._risultato() == 0:",
                 f"            return 1000 + self.{vita}",
                 "        p_carta, p_arma, p_uso, p_armi, p_cure, p_danni = self.PESI"]
        if "con_arma" in regole:
            righe += ["        arma, limite = self._arma()",
                      f"        voto = (self.{vita} - p_carta * self._risultato()",
                      "                + p_arma * arma * (limite / self._forza_massima) ** p_uso)"]
        else:
            righe.append(f"        voto = self.{vita} - p_carta * self._risultato()")
        casi, zone = [], []
        for che, espr in (("arma", "voto += p_armi * v"), ("cura", "voto += p_cure * v"),
                          ("danno", "voto -= p_danni * max(0, v - (arma if v <= limite else 0))"
                           if "con_arma" in regole else "voto -= p_danni * v")):
            if che in regole:
                m = regole[che]
                casi.append((m["da_zona"], self._vincoli(m).get("semi", "".join(self._get_semi_usati())), espr))
                zone.append(m["da_zona"])
        for z in dict.fromkeys(zone):
            pile = f"self.{z}" if self._genere_zona(z) == "multi" else f"(self.{z},)"
            righe += [f"        for p in {pile}:", "            if not p:", "                continue",
                      "            v = self._forza(p[-1])"]
            for i, (_, semi, espr) in enumerate([c for c in casi if c[0] == z]):
                righe += [f"            {'elif' if i else 'if'} p[-1][1] in {semi!r}:", f"                {espr}"]
        return righe + ["        return voto", ""]

    #: contatori dei vincoli da cui dipendono le mosse possibili: due posizioni con le stesse
    #: carte ma con questi diversi non sono la stessa posizione
    _NELLA_CHIAVE = ("_prossima_", "_serviti_", "_da_sistemare_", "_uscita_", "_semi_riga", "_verso_",
                    "_conosciute")

    def _primo_posto(self):
        """Il rango a cui spetta il primo posto (vincolo «primo_posto», se no l'Asso)."""
        for m in self._get_mosse_dsl():
            valore = self._vincoli(m).get("primo_posto")
            if valore:
                return f"self._rango(({dsl_vincoli.valori_di(valore)[0]!r}, ''))"
        return 1

    def _righe_del_seme(self) -> tuple[str, tuple] | None:
        """(zona, valori delle colonne) del vincolo «riga_del_seme», o None se non c'è."""
        for m in self._get_mosse_dsl():
            valori = self._vincoli(m).get("riga_del_seme")
            if valori:
                return m["a_zona"], dsl_vincoli.valori_di(valori)
        return None

    def _aggiorna_uscite(self) -> list[str]:
        """Righe che segnano i valori usciti dal tallone (vincolo «dopo_carta»)."""
        talloni = [z["nome"] for z in self._get_tableau_spec()["zone"] if z["tipo"] == "pila_coperta"]
        dentro = " + ".join(f"self.{t}" for t in talloni) or "[]"
        return [f"self.{a} = self.{a} or sum(_c[0] == {a[len('_uscita_'):]!r} for _c in {dentro}) "
                f"< sum(_c[0] == {a[len('_uscita_'):]!r} for _c in self._mazzo_orig)"
                for a in self._attributi_vincoli() if a.startswith("_uscita_")]

    def _dopo_mossa(self, m: dict) -> list[str]:
        """Righe da eseguire dopo una mossa della regola, per i vincoli."""
        nome, voci = m["nome"].replace("-", "_"), self._vincoli(m)
        attr, righe = self._attributi_vincoli(), []
        if f"_usi_{nome}" in attr:
            righe.append(f"self._usi_{nome} += 1")
        if "turno" in voci:
            righe.append(f"self._turno_{nome} = (self._turno_{nome} + 1) % {voci['turno']}")
        if f"_giro_{nome}" in attr:
            righe.append(f"self._giro_{nome} = True")
        if "a_vuoto" in voci:
            usata = voci["a_vuoto"]
            righe += ["if mossa[1] == 'ricicla':  # conta i giri di seguito senza colpi",
                      f"    self._vuoti_{nome} = 0 if self._giro_{usata} else self._vuoti_{nome} + 1",
                      f"    self._giro_{usata} = False"]
        if "_serie" in attr:
            righe.append(f"self._serie = {'in_serie' in voci}")
        if "punti" in voci:
            righe += self._righe_punti(m, voci)
        if self._sotto_al_tallone(m):
            righe.append(f"self._conosciute = min(len(self.{m['a_zona']}), self._conosciute + mossa[2])")
        righe += [f"self._usi_{r} = 0" for r in voci.get("azzera", "").split("+") if r]
        righe += [f"self._prossima_{r} = 0  # si riparte dalla prima pila"
                  for r in voci.get("azzera", "").split("+") if f"_prossima_{r}" in attr]
        za = m["a_zona"]
        if "a_rotazione" in voci:
            righe.append(f"self._prossima_{nome} = (mossa[3] + 1) % len(self.{za})")
        if "una_per_giro" in voci:
            righe += [f"self._serviti_{nome} = tuple(sorted((*self._serviti_{nome}, mossa[3])))",
                      f"if len(self._serviti_{nome}) == len(self.{za}):",
                      f"    self._serviti_{nome} = ()  # tutte servite: comincia un altro giro"]
        if "progresso" in voci:
            righe.append(f"self._da_sistemare_{nome} = self._carte_rimaste()")
        if "riga_del_seme" in voci:
            n = len(dsl_vincoli.valori_di(voci["riga_del_seme"]))
            righe += [f"_r = mossa[3] // {n}  # la carta messa a posto sceglie il seme della riga",
                      f"self._semi_riga = (*self._semi_riga[:_r], self.{za}[mossa[3]][-1][1], *self._semi_riga[_r + 1:])"]
        if "doppia_a_posto" in voci and self._righe_del_seme() and m["a"] == "fuori_gioco":
            z, valori = self._righe_del_seme()
            righe += ["_c = self.scarti[-1]  # la riga della carta uguale, se era libera, prende il suo seme",
                      f"_r = next(_i for _i, _p in enumerate(self.{z}) if _p and _p[-1] == _c "
                      f"and self._suo_posto(_c, _i)) // {len(valori)}",
                      "self._semi_riga = (*self._semi_riga[:_r], _c[1], *self._semi_riga[_r + 1:])"]
        if "ponte" in voci:
            righe += [f"_p = self.{za}[mossa[3]]  # la carta di mezzo va a posto con lei",
                      f"_p.insert(len(_p) - mossa[2], self.{voci['ponte']}[mossa[3]].pop())"]
        if f"_ultima_{m['a_zona']}" in attr:
            righe.append(f"self._ultima_{m['a_zona']} = {nome!r}")
        if "porta" in voci:
            tallone = next((z["nome"] for z in self._get_tableau_spec()["zone"]
                            if z["tipo"] == "pila_coperta"), "tallone")
            righe += [f"while len(self.{m['a_zona']}[mossa[3]]) < {voci['porta']} and self.{tallone}:",
                      f"    self.{m['a_zona']}[mossa[3]].append(self.{tallone}.pop())"]
        if "riempi_da_destra" in voci and self._genere_zona(m["da_zona"]) == "multi":
            z = m["da_zona"]
            cop = z in self._zone_coperte()
            righe += ["_i = mossa[1]  # la pila rimasta vuota prende le carte scoperte di quella a destra",
                      f"while _i + 1 < len(self.{z}) and not self.{z}[_i] and self.{z}[_i + 1]:",
                      f"    _p, _n = self.{z}[_i + 1], {f'self.{z}_coperte[_i + 1]' if cop else 0}",
                      f"    self.{z}[_i].extend(_p[_n:])",
                      "    del _p[_n:]"]
            if cop:
                righe += [f"    self.{z}_coperte[_i], self.{z}_coperte[_i + 1] = 0, max(len(_p) - 1, 0)"]
            righe.append("    _i += 1  # se anche quella è rimasta vuota, si continua")
        if "re_in_fondo" in voci:
            z = voci["re_in_fondo"]
            righe += [f"for _i, _p in enumerate(self.{z}):  # un Re scoperto va sotto la sua pila",
                      "    while len(_p) > 1 and _p[-1][0] == 'K' and any(_c[0] != 'K' for _c in _p):",
                      "        _p.insert(0, _p.pop())"]
            if z in self._zone_coperte():
                righe.append(f"        self.{z}_coperte[_i] = min(self.{z}_coperte[_i] + 1, len(_p) - 1)")
        return ["            " + r for r in righe]

    def _get_fine_dsl(self) -> list[dict]:
        return self._righe("fine")

    # ------------------------------------------------------------------
    # Informazioni sulle zone, usate da tutti i generatori
    # ------------------------------------------------------------------

    # Zone formate da una lista di pile (la circolare resta una lista piatta di carte)
    _TIPI_MULTI = ("colonne", "righe", "griglia", "flauto_di_pan", "circolare", "cornice", "file_aperte")
    # Condizioni che costruiscono sequenze sul tavolo (usate dal punteggio del look-ahead)
    _COND_COSTRUZIONE = ("scende", "scende_stesso_seme", "colore_alterno_scende",
                         "scende_seq_stesso_seme", "colore_alterno_scende_circolare",
                         "stesso_seme_adiacente_circolare", "costruzione")
    # Regola d'ordine delle carte dentro una sequenza, quando è diversa da quella
    # con cui la sequenza si posa: si posa su qualsiasi seme, si sposta solo se dello stesso seme
    _COND_ORDINE_SEQUENZA = {"scende_seq_stesso_seme": "scende_stesso_seme"}

    def _zone_per_nome(self) -> dict:
        return {z["nome"]: z for z in self._get_tableau_spec()["zone"]}

    def _get_distrib(self) -> list[dict]:
        return self._righe("distrib")

    def _riempi_per_pescare(self) -> list[str]:
        """Zone a più pile da cui si pesca solo se nessuna pila è vuota."""
        return list(dict.fromkeys(
            m["a_zona"] for m in self._get_mosse_dsl()
            if "nessuna_pila_vuota" in (m["condizione"], m.get("condizione2"))
            and self._genere_zona(m["a_zona"]) == "multi"))

    def _zone_coperte(self) -> list[str]:
        """Zone a più pile che ricevono carte coperte nella distribuzione."""
        zone = self._zone_per_nome()
        return [d["zona"] for d in self._get_distrib()
                if d["coperte"] != "nessuna" and d["zona"] in zone
                and zone[d["zona"]]["tipo"] in self._TIPI_MULTI]

    def _zone_alternate(self) -> list[str]:
        """Zone a più pile con le carte date a una coperta e una scoperta (Trillium)."""
        return list(dict.fromkeys(d["zona"] for d in self._get_distrib()
                                  if d["coperte"] == "alternate" and d["zona"] in self._zone_coperte()))

    def _zone_bloccate(self) -> dict:
        """Zone con pile che un'altra pila blocca: {zona: (vincolo, valore)}, dai vincoli
        «bloccata_da» (Flipper) e «sovrapposte» (Guardian)."""
        bloccate = {}
        for m in self._get_mosse_dsl():
            for vincolo in ("bloccata_da", "sovrapposte"):
                valore = self._vincoli(m).get(vincolo)
                for z in (m["da_zona"], m["a_zona"]) if valore else ():
                    if z != valore and self._genere_zona(z) == "multi" and (
                            vincolo == "bloccata_da" or self._zone_per_nome()[z].get("n") ==
                            sum(int(v) for v in valore.split("+"))):
                        bloccate[z] = (vincolo, valore)
        return bloccate

    def _zone_girate(self) -> list[str]:
        """Zone in cui le carte a faccia in giù non sono solo le prime dal fondo: le dice
        la proprietà <zona>_girate, per il disegno del tavolo."""
        return list(dict.fromkeys([*self._zone_alternate(), *self._zone_bloccate()]))

    def _metodi_girate(self) -> list[str]:
        """Le proprietà <zona>_girate e i metodi _scopri_<zona> delle carte alternate."""
        L = []
        for z in self._zone_alternate():
            L += [f"    def _scopri_{z}(self):",
                  "        # Sotto una carta appena scoperta può essercene una già scoperta: si aggiunge a lei.",
                  f"        for _i, _c in enumerate(self.{z}_coperte):",
                  f"            while _c and _c - 1 in self.{z}_viste[_i]:",
                  "                _c -= 1",
                  f"            self.{z}_coperte[_i] = _c", ""]
        for z in self._zone_girate():
            cop = f"self.{z}_coperte[_i]" if z in self._zone_coperte() else "0"
            viste = f" if _j not in self.{z}_viste[_i]" if z in self._zone_alternate() else ""
            vincolo, valore = self._zone_bloccate().get(z, ("", ""))
            tutte = {"bloccata_da": f"_j == len(_p) - 1 and bool(self.{valore}[_i])",
                     "sovrapposte": f"any(self.{z}[_k] for _k in "
                                    f"{dsl_vincoli.pile_sopra(valore) if vincolo == 'sovrapposte' else ()!r}[_i])"
                     }.get(vincolo)
            L += ["    @property",
                  f"    def {z}_girate(self) -> list:",
                  '        """Per ogni pila, i posti (dal fondo) delle carte a faccia in giù."""',
                  f"        return [tuple(_j for _j in range({cop}){viste})"
                  if tutte is None else
                  f"        return [tuple(_j for _j in range(len(_p)) if "
                  + ("" if cop == "0" else f"_j < {cop} or ") + f"{tutte})",
                  f"                for _i, _p in enumerate(self.{z})]", ""]
        return L

    def _zone_scoperte_sotto(self) -> list[str]:
        """Zone coperte che ricevono carte scoperte sotto la pila (effetto «scambia_cima»,
        Edvige): self.<zona>_scoperte_sotto conta, delle prime <zona>_coperte carte dal
        fondo, quante sono in realtà scoperte (coperte le carte di indice da
        _scoperte_sotto a _coperte escluso)."""
        coperte = self._zone_coperte()
        return list(dict.fromkeys(m["a_zona"] for m in self._get_mosse_dsl()
                                  if m.get("effetto") in ("scambia_cima", "gira_sotto") and m.get("a_zona") in coperte))

    def _genere_zona(self, nome: str) -> str:
        """'multi' (lista di pile), 'basi' (dict seme -> pila), 'singola' (una lista) o ''."""
        z = self._zone_per_nome().get(nome)
        if z is None:
            return ""
        if z["tipo"] in self._TIPI_MULTI:
            return "multi"
        if z["tipo"] == "basi_seme":
            return "basi"
        if z["tipo"] in ("pila", "pila_coperta", "scarti"):
            return "singola"
        if z["tipo"] in ("piramide", "tripeaks"):
            return "piramide"
        if z["tipo"] == "carta_pensata":
            return "pensata"
        return ""

    def _zona_pensata(self) -> str:
        """La zona carta_pensata (Ferroviere); «_pensata» se non c'è."""
        return next((z["nome"] for z in self._get_tableau_spec()["zone"]
                     if z["tipo"] == "carta_pensata"), "_pensata")

    def _contatore_detto(self) -> str | None:
        """Il contatore del numero detto a voce: quello confrontato con la carta, cioè il
        primo contatore mosse(…) con la fine «coincidenza» (Carcerato), o il contatore
        dell'opzione «contato:<contatore>» di una mossa (Hit or Miss). None se non c'è."""
        contatori = self._contatori_mosse()
        for m in self._get_mosse_dsl():
            contato = self._vincoli(m).get("contato")
            if contato in contatori:
                return contato
        if any(f.get("tipo") == "coincidenza" for f in self._get_fine_dsl()):
            return next(iter(contatori), None)
        return None

    def _ciclo_conteggio(self) -> str:
        """Dopo quanti numeri il conteggio detto a voce ricomincia: «3» con la fine
        «coincidenza» sulla zona «banco:3» (Uno, Due, Tre), altrimenti tutta la serie dei valori."""
        for f in self._get_fine_dsl():
            ciclo = str(f.get("zona", "")).partition(":")[2]
            if f.get("tipo") == "coincidenza" and ciclo.isdigit() and int(ciclo) > 0:
                return ciclo
        return "len(self.VALORI)"

    def _contatori_mosse(self, conteggio: str = "mosse") -> dict:
        """{contatore: regola} per i contatori che contano le mosse di una regola
        (o, con conteggio="ribaltamenti", i ribaltamenti del pozzo che fa)."""
        out = {}
        for z in self._get_tableau_spec()["zone"]:
            mt = re.fullmatch(rf"{conteggio}\((\w+)\)", str(z.get("conta", "")).strip())
            if z["tipo"] == "contatore" and mt:
                out[z["nome"]] = mt.group(1)
        return out

    def _usa(self, cond: str) -> bool:
        """True se una regola usa la condizione (come prima o seconda)."""
        return any(cond in (m["condizione"], m.get("op") and m.get("condizione2"))
                   for m in self._get_mosse_dsl())

    def _regole_casuali(self) -> list[str]:
        """Regole il cui esito dipende sempre dal caso: il look-ahead non le esplora. Il
        ribaltamento del pozzo è casuale solo con «Con rimescolamento» (_ricicli_pozzo)."""
        return [m["nome"].replace("-", "_") for m in self._get_mosse_dsl()
                if m["effetto"] in ("mescola", "ridistribuisci")]

    #: effetti che ribaltano il pozzo nel tallone finito il tallone
    _EFFETTI_RICICLO = ("ricicla_tallone", "ricicla_tallone_n", "ricicla_illimitato")

    def _ricicli_pozzo(self) -> list[dict]:
        """Regole che pescano dal tallone e, finito, ci ribaltano il pozzo: hanno l'opzione
        «Con rimescolamento» (parametro rimescola del gioco; predefinito acceso se la
        regola ha l'opzione «mescola»)."""
        return [m for m in self._get_mosse_dsl()
                if m["da"] == "tallone" and m["effetto"] in self._EFFETTI_RICICLO]

    def _capovolgi_pozzo(self) -> list[dict]:
        """Regole che capovolgono tutta una pila nel tallone coperto (Orologio: gli scarti
        tornano tallone): anche loro con «Con rimescolamento». Raccogliere più zone o
        una zona a più pile è una ridistribuzione, non un ribaltamento del pozzo."""
        zone = self._zone_per_nome()
        return [m for m in self._get_mosse_dsl()
                if m["effetto"] == "capovolgi" and m["da"].startswith("tutta")
                and len(self._zone_elenco(m["da_zona"])) == 1
                and self._genere_zona(self._zone_elenco(m["da_zona"])[0]) == "singola"
                and zone.get(m["a_zona"], {}).get("tipo") == "pila_coperta"]

    def _con_rimescola(self) -> bool:
        """Il gioco ha il parametro «Con rimescolamento»."""
        return bool(self._ricicli_pozzo() or self._capovolgi_pozzo())

    def _ha_casuali(self) -> bool:
        """Il gioco ha mosse che possono dipendere dal caso (metodo _casuale)."""
        return bool(self._regole_casuali()) or self._con_rimescola()

    def _serve_rng(self) -> bool:
        return self._ha_casuali() or self._zona_pensata() != "_pensata"

    # ------------------------------------------------------------------
    # Condizioni
    # ------------------------------------------------------------------

    # Condizioni che confrontano due carte: valgono anche dentro una sequenza
    _COND_A_COPPIE = ("adiacente_rango", "adiacente_rango_circolare", "stesso_seme", "stesso_valore", "seme_o_valore",
                      "somma_target", "somma_target_variabile", "colore_alterno_scende",
                      "stesso_seme_sale", "scende", "scende_stesso_seme", "scende_seq_stesso_seme",
                      "minore", "non_maggiore", "colore_alterno_scende_circolare",
                      "stesso_seme_adiacente_circolare", "costruzione")

    # Condizioni che guardano il rango o il colore: false se una delle due carte è un jolly
    _COND_SENZA_JOLLY = (set(_COND_A_COPPIE) - {"stesso_seme", "stesso_valore", "seme_o_valore"}) | {
        "colore_diverso", "sale_dalla_base", "vuota_sotto_base", "ordine_comune", "superata_stesso_seme"}

    def _espr_condizione(self, cond: str, par: str, da: str = "_da_carta",
                         a: str = "_a_carta", zd: str = "", za: str = "") -> str | None:
        """Espressione Python di una condizione; None se il wizard non sa scriverla.
        zd = zona da cui parte la carta, za = zona di arrivo (per le condizioni che guardano
        le altre carte)."""
        if cond == "tallone_vuoto":
            tallone = next((z["nome"] for z in self._get_tableau_spec()["zone"]
                            if z["tipo"] == "pila_coperta"), "tallone") if self is not None else "tallone"
            return f"not self.{tallone}"
        if cond == "a_turno":
            return (f"len(_pila_a) == min(map(len, self.{za})) "
                    f"and all(len(_p) > len(_pila_a) for _p in self.{za}[:_i_a])")
        if cond == "jolly":
            return f"({da}[1] == {JOLLY[1]!r} or {a} is not None and {a}[1] == {JOLLY[1]!r})"
        if self is not None and self._get_jolly() and cond in self._COND_SENZA_JOLLY and da != "None":
            # il jolly non ha rango né colore: ogni confronto con una carta normale è falso
            self_senza = self._espr_senza_jolly(cond, par, da, a, zd, za)
            return None if self_senza is None else (
                f"{da}[1] != {JOLLY[1]!r} and ({a} is None or {a}[1] != {JOLLY[1]!r}) and ({self_senza})")
        return GeneratoreGioco._espr_senza_jolly(self, cond, par, da, a, zd, za)

    def _espr_senza_jolly(self, cond: str, par: str, da: str, a: str, zd: str, za: str) -> str | None:
        """La condizione tra due carte normali (vedi _espr_condizione)."""
        if cond in dsl_costruzione.APERTURE:
            return dsl_costruzione.apertura(
                cond, par, da, a, zd, za,
                self is not None and self._genere_zona(za) == "basi")
        if cond == "costruzione":
            solo_coppia = da.startswith("_s")   # ordine in una sequenza o punteggio del look-ahead
            espr = dsl_costruzione.espressione(par, da, a, solo_coppia)
            return None if espr is None else f"{a} is not None and {espr}"
        pensata = self._zona_pensata() if self is not None else "_pensata"
        espr = {
            "sempre":                 "True",
            "adiacente_rango":        f"abs(self._rango({da}) - self._rango({a})) == 1",
            "adiacente_rango_circolare": (f"(self._rango({da}) - self._rango({a})) "
                                          f"% len(self.VALORI) in (1, len(self.VALORI) - 1)"),
            "stesso_seme":            f"{da}[1] == {a}[1]",
            "stesso_valore":          f"{da}[0] == {a}[0]",
            "seme_o_valore":          f"({da}[1] == {a}[1] or {da}[0] == {a}[0])",
            "somma_target":           f"self._rango({da}) + self._rango({a}) == {GeneratoreGioco._par_numero(par)}",
            "somma_target_variabile": f"self._rango({da}) + self._rango({a}) == len(self.VALORI)",
            "re_singolo":             f"{da}[0] == self.VALORI[-1]",
            "colore_alterno_scende":  f"self._colore_alterno_e_scende({da}, {a})",
            "stesso_seme_sale":       f"{da}[1] == {a}[1] and self._rango({da}) == self._rango({a}) + 1",
            "zona_vuota":             f"{a} is None",
            "re_su_vuota":            f"{a} is None and {da}[0] == self.VALORI[-1]",
            "asso_su_vuota":          f"{a} is None and {da}[0] == self.VALORI[0]",
            "esposta_libera":         f"self._e_esposta({da})",
            "scende":                 f"self._rango({da}) == self._rango({a}) - 1",
            "scende_stesso_seme":     f"{da}[1] == {a}[1] and self._rango({da}) == self._rango({a}) - 1",
            "scende_seq_stesso_seme": f"self._rango({da}) == self._rango({a}) - 1",
            "valori_elenco":          f"{da}[0] in {tuple(GeneratoreGioco._valori_elenco(par))!r}",
            "uguale_pensata":         f"{da} == self.{pensata}",
            "pescata_intera":         "bool(self._ultima_pescata) and tuple(_pila_da) == self._ultima_pescata",
            "superata_stesso_seme":   f"self._superata({da}, _pila_da, self.{zd or 'zona_da'})",
            "minore":                 f"self._rango({da}) < self._rango({a})",
            "non_maggiore":           f"{a} is None or self._rango({da}) <= self._rango({a})",
            "colore_alterno_scende_circolare": f"self._colore_alterno_circolare({da}, {a})",
            "sale_dalla_base":        (f"(self._rango({da}) == self._valore_base if {a} is None else "
                                       f"({da}[1] == {a}[1] and self._rango({da}) == "
                                       f"self._rango({a}) % len(self.VALORI) + 1))"),
            "nessuna_altra_mossa":    "True",
            "stesso_seme_adiacente_circolare": (f"{da}[1] == {a}[1] and (self._rango({da}) - self._rango({a})) "
                                                f"% len(self.VALORI) in (1, len(self.VALORI) - 1)"),
            "non_carta_di_partenza":  "len(_pila_da) > 1",
        }.get(cond)
        if espr is None:
            return None
        # Le condizioni che leggono la carta di destinazione falliscono se è vuota
        if a in espr and not espr.startswith(f"{a} is None") and f"if {a} is None" not in espr:
            espr = f"{a} is not None and {espr}"
        return espr

    def _genera_check_condizione(self, m: dict, da: str = "_da_carta",
                                 a: str = "_a_carta") -> tuple[str, list[str]]:
        """Condizione completa della mossa (con l'eventuale seconda) e note DA COMPLETARE."""
        note, parti = [], []
        conds = [m["condizione"]]
        if m.get("op") in ("o", "e"):
            conds.append(m.get("condizione2", "sempre"))
        for c in conds:
            e = self._espr_condizione(c, m["param"], da, a, self._zone_elenco(m["da_zona"])[0]
                                      if m.get("da_zona") else "",
                                      self._zone_elenco(m["a_zona"])[0] if m.get("a_zona") else "")
            if e is None:
                note.append(f"condizione «{c}» da scrivere a mano")
                e = "True"
            parti.append(e)
        if len(parti) == 1:
            return parti[0], note
        unione = " or " if m["op"] == "o" else " and "
        return unione.join(f"({p})" for p in parti), note

    def _genera_ordinata(self, m: dict) -> tuple[str, list[str]]:
        """Regola con cui le carte di una sequenza devono seguirsi (dalla mossa stessa)."""
        conds = [m["condizione"]]
        if m.get("op") in ("o", "e"):
            conds.append(m.get("condizione2", "sempre"))
        if self._vincoli(m).get("ordine"):  # le carte si seguono con un'altra regola
            conds = [self._vincoli(m)["ordine"]]
        coppie = [c for c in conds if c in self._COND_A_COPPIE]
        if not coppie:
            return "True", ["la sequenza non ha una regola d'ordine: indicare una condizione "
                            "tra due carte (es. colore_alterno_scende)"]
        parti = [self._espr_condizione(self._COND_ORDINE_SEQUENZA.get(c, c), m["param"],
                                       "_s[_j + 1]", "_s[_j]") for c in coppie]
        return " or ".join(f"({p})" for p in parti), []

    # ------------------------------------------------------------------
    # Mosse
    # ------------------------------------------------------------------

    def _genera_sorgenti(self, m: dict, i: str) -> tuple[list[str], list[str]]:
        """Codice che riempie _sorgenti con terne (indice, pila, numero di carte)."""
        da, z = m["da"], m["da_zona"] or "zona_da"
        genere = self._genere_zona(z)
        coperte = z in self._zone_coperte()
        note = []
        if da in ("cima(zona)", "pozzo"):
            if genere == "singola":
                return [f"{i}_sorgenti = [(None, self.{z}, 1)] if self.{z} else []"], note
            if genere == "multi":
                note.append(f"«{da}» su una zona a più pile: usare ogni_pila({z})")
            elif genere == "basi":
                note.append(f"«{da}» su basi_seme: usare base_del_seme({z})")
            else:
                note.append(f"zona «{z}» non definita nel tableau_spec")
            return [f"{i}_sorgenti = []"], note
        if da == "ogni_pila(zona)":
            if genere != "multi":
                note.append(f"ogni_pila richiede una zona a più pile, «{z}» non lo è")
                return [f"{i}_sorgenti = []"], note
            scoperta = f" and len(_p) > self.{z}_coperte[_i]" if coperte else ""
            if m.get("effetto") == "gira_sotto":
                # solo la carta scoperta in cima alla pila corrente
                return [f"{i}_sorgenti = [(self._corrente, self.{z}[self._corrente], 1)]"
                        f" if len(self.{z}[self._corrente]) > self.{z}_coperte[self._corrente] else []"], note
            return [f"{i}_sorgenti = [(_i, _p, 1) for _i, _p in enumerate(self.{z}) if _p{scoperta}]"], note
        if da == "sequenza(zona)":
            if genere != "multi":
                note.append(f"sequenza richiede una zona a più pile, «{z}» non lo è")
                return [f"{i}_sorgenti = []"], note
            inizio = f"self.{z}_coperte[_i]" if coperte else "0"
            nome = m["nome"].replace("-", "_")
            par = str(m.get("param", "")).strip()
            libere = re.fullmatch(r"libere\((.*)\)", par.lower())
            if libere:
                zl = [x for x in self._zone_elenco(libere.group(1))]
                for x in zl:
                    if self._genere_zona(x) != "multi":
                        note.append(f"libere({x}): «{x}» non è una zona a più pile")
                vuote = " + ".join(f"sum(1 for _v in self.{x} if not _v)" for x in zl
                                   if self._genere_zona(x) == "multi") or "0"
                return [f"{i}# Ogni sequenza ordinata in fondo a una pila, anche solo in parte, lunga al",
                        f"{i}# massimo 1 + le pile vuote di: {', '.join(zl)}",
                        f"{i}_massimo = 1 + {vuote}",
                        f"{i}_sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.{z})",
                        f"{i}             for _j in range(max({inizio}, len(_p) - _massimo), len(_p))",
                        f"{i}             if self._ordinata_{nome}(_p[_j:])]"], note
            if par.lower() == "tutte":
                return [f"{i}# Ogni sequenza ordinata in fondo a una pila, anche solo in parte",
                        f"{i}_sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.{z})",
                        f"{i}             for _j in range({inizio}, len(_p))",
                        f"{i}             if self._ordinata_{nome}(_p[_j:])]"], note
            return [f"{i}# Strategia: si sposta la sequenza ordinata più lunga in fondo a ogni pila",
                    f"{i}# (così si scopre una carta o si svuota la pila). Per provare anche le",
                    f"{i}# sequenze più corte: for _j in range({inizio}, len(_p)) if self._ordinata_{nome}(_p[_j:])",
                    f"{i}_sorgenti = []",
                    f"{i}for _i, _p in enumerate(self.{z}):",
                    f"{i}    _j = next((_j for _j in range({inizio}, len(_p))",
                    f"{i}               if self._ordinata_{nome}(_p[_j:])), None)",
                    f"{i}    if _j is not None:",
                    f"{i}        _sorgenti.append((_i, _p, len(_p) - _j))"], note
        if da == "carta_e_sopra(zona)":
            if genere != "multi":
                note.append(f"carta_e_sopra richiede una zona a più pile, «{z}» non lo è")
                return [f"{i}_sorgenti = []"], note
            inizio = f"self.{z}_coperte[_i]" if coperte else "0"
            return [f"{i}# Ogni carta scoperta si muove con tutte quelle che la coprono",
                    f"{i}_sorgenti = [(_i, _p, len(_p) - _j) for _i, _p in enumerate(self.{z})",
                    f"{i}             for _j in range({inizio}, len(_p))]"], note
        if da == "base_del_seme(zona)":
            if genere != "basi":
                note.append(f"base_del_seme richiede una zona basi_seme, «{z}» non lo è")
                return [f"{i}_sorgenti = []"], note
            return [f"{i}_sorgenti = [(_s, _p, 1) for _s, _p in self.{z}.items() if _p]"], note
        note.append(f"sorgente «{da}» da scrivere a mano")
        return [f"{i}_sorgenti = []"], note

    def _genera_destinazioni(self, m: dict, i: str) -> tuple[list[str], list[str]]:
        """Codice che riempie _destinazioni con coppie (indice, pila) per la carta _da_carta."""
        a, z = m["a"], m["a_zona"] or "zona_a"
        genere = self._genere_zona(z)
        note = []
        if a == "fuori_gioco":
            return [f"{i}_destinazioni = [(None, self.{self._zona_uscite() or '_uscite'})]"], note
        if a == "sotto(zona)":
            if genere == "singola":
                return [f"{i}_destinazioni = [(None, self.{z})]"], note
            if genere == "multi":
                return [f"{i}_destinazioni = list(enumerate(self.{z}))"], note
            note.append(f"destinazione «sotto» su «{z}»: serve una zona pila o a più pile")
        if a in ("cima(zona)", "pozzo"):
            if genere == "singola":
                return [f"{i}_destinazioni = [(None, self.{z})]"], note
            note.append(f"destinazione «{a}» su «{z}»: usare ogni_pila o base_del_seme")
        elif a == "ogni_pila(zona)":
            if genere == "multi":
                return [f"{i}_destinazioni = list(enumerate(self.{z}))"], note
            note.append(f"ogni_pila richiede una zona a più pile, «{z}» non lo è")
        elif a == "base_del_seme(zona)":
            if genere == "basi":
                if self._get_jolly():       # il jolly non ha una base del suo seme
                    return [f"{i}_destinazioni = [(_da_carta[1], self.{z}[_da_carta[1]])] "
                            f"if _da_carta[1] in self.{z} else []"], note
                return [f"{i}_destinazioni = [(_da_carta[1], self.{z}[_da_carta[1]])]"], note
            note.append(f"base_del_seme richiede una zona basi_seme, «{z}» non lo è")
        elif a == "posto_della_carta(zona)":
            if genere == "multi":
                return [f"{i}_posto = self._posto_della_carta(_da_carta, len(self.{z}))",
                        f"{i}_destinazioni = [(_posto, self.{z}[_posto])] if _posto is not None else []"], note
            note.append(f"posto_della_carta richiede una zona a più pile, «{z}» non lo è")
        else:
            note.append(f"destinazione «{a}» da scrivere a mano")
        return [f"{i}_destinazioni = []"], note

    def _genera_accesso(self, lato: str, m: dict) -> str | None:
        """Espressione della pila sorgente ('da') o destinazione ('a') a partire da mossa[1]/mossa[3]."""
        z = m[f"{lato}_zona"] or f"zona_{lato}"
        idx = "_i_da" if lato == "da" else "_i_a"
        tipo = m[lato]
        if tipo == "fuori_gioco":
            return f"self.{self._zona_uscite() or '_uscite'}"
        if tipo in ("cima(zona)", "pozzo", "sotto(zona)") and self._genere_zona(z) == "singola":
            return f"self.{z}"
        if tipo == "sotto(zona)" and self._genere_zona(z) == "multi":
            return f"self.{z}[{idx}]"
        if tipo in ("ogni_pila(zona)", "sequenza(zona)", "carta_e_sopra(zona)",
                    "posto_della_carta(zona)") \
                and self._genere_zona(z) == "multi":
            return f"self.{z}[{idx}]"
        if tipo == "base_del_seme(zona)" and self._genere_zona(z) == "basi":
            return f"self.{z}[{idx}]"
        return None

    def _genera_metodo_pesca(self, m: dict) -> str:
        """Mossa dal tallone: pesca 1 o più carte, ribalta il pozzo quando il tallone è vuoto."""
        nome = m["nome"].replace("-", "_")
        t = m["da_zona"] or "tallone"
        p = m["a_zona"] or "pozzo"
        eff = m["effetto"]
        if self._genere_zona(t) == "singola" and self._genere_zona(p) == "multi":
            if eff == "compatta":
                return self._genera_metodo_compatta(m)
            if eff == "nuova_riga":
                return self._genera_metodo_nuova_riga(m)
            return self._genera_metodo_distribuisci(m)
        lines = [f"    def _mosse_{nome}(self, stato) -> list:",
                 f'        """Pesca CARTE_PESCATE carte da {t} a {p}; ribalta {p} quando {t} è vuoto."""']
        if self._genere_zona(t) != "singola" or self._genere_zona(p) != "singola":
            lines += [f"        # DA COMPLETARE: {t} e {p} devono essere zone pila",
                      "        return []", "",
                      f"    def _applica_{nome}(self, stato, mossa):",
                      "        return stato", ""]
            return "\n".join(lines)
        limite = {"ricicla_tallone": "self._giri_{n} < 1",
                  "ricicla_tallone_n": "self._giri_{n} < self.N_ROUND",
                  "ricicla_illimitato": "self._giri_{n} < self.N_ROUND"}.get(eff)
        # «zona_vuota»: si pesca solo con la destinazione vuota (Orologio: prima le
        # carte pescate eliminano o vanno negli scarti, poi si pesca di nuovo)
        conds = [m["condizione"]] + ([m.get("condizione2", "sempre")] if m.get("op") in ("o", "e") else [])
        cond = f" and not self.{p}" if "zona_vuota" in conds else ""
        lines += [f"        # DA COMPLETARE: condizione «{c}» non vale per la pesca dal tallone"
                  for c in conds if c not in ("sempre", "zona_vuota", "nessuna_altra_mossa")]
        lines += [f"        if self.{t}{cond}:",
                  f"            return [('{nome}', 'pesca', min(self.CARTE_PESCATE, len(self.{t})), None)]"]
        if limite:
            cond_giri = "" if limite == "True" else f" and {limite.format(n=nome)}"
            lines += [f"        if self.{p}{cond_giri}:",
                      f"            return [('{nome}', 'ricicla', 0, None)]"]
        lines += ["        return []", "",
                  f"    def _applica_{nome}(self, stato, mossa):",
                  "        if mossa[1] == 'pesca':",
                  "            for _ in range(mossa[2]):",
                  f"                self.{p}.append(self.{t}.pop())"] + ([
                  f"            self._ultima_pescata = tuple(self.{p}[-mossa[2]:])"]
                  if self._usa("pescata_intera") else []) + [
                  "        else:",
                  f"            # Il pozzo si capovolge e va sotto il tallone: la prima carta scartata",
                  f"            # finisce in cima (il tallone qui è vuoto)",
                  f"            self.{t}[0:0] = self.{p}[::-1]",
                  f"            self.{p}.clear()"] + ([
                  "            if self.RIMESCOLA:  # «Con rimescolamento»",
                  f"                self._rng.shuffle(self.{t})  # il nuovo tallone si rimescola"]
                  if eff in self._EFFETTI_RICICLO else []) + [
                  f"            self._giri_{nome} += 1",
                  "        return stato", ""]
        return "\n".join(lines)

    def _genera_metodo_nuova_riga(self, m: dict) -> str:
        """Distribuisce una carta nella riga successiva di una griglia; i buchi restano."""
        nome = m["nome"].replace("-", "_")
        t, g = m["da_zona"] or "tallone", m["a_zona"]
        n = self._par_raccolta(m.get("param")).get("colonne", 8)
        return "\n".join([
            f"    def _mosse_{nome}(self, stato) -> list:",
            f'''        """Mosse legali: {nome} - una nuova riga di {n} carte in {g}"""''',
            f"        return [('{nome}', None, min(len(self.{t}), {n}), 0)] if self.{t} else []", "",
            f"    def _applica_{nome}(self, stato, mossa):",
            "        if not self._righe:  # la prima volta: le righe già date",
            f"            self._righe = max((_i // {n} + 1 for _i, _p in enumerate(self.{g}) if _p), default=0)",
            "        for _k in range(mossa[2]):",
            f"            self.{g}[self._righe * {n} + _k].append(self.{t}.pop())",
            "        self._righe += 1",
            "        return stato", ""])

    def _genera_metodo_cribbage(self, m: dict) -> str:
        """Conta una mano di cribbage (due mani e il crib con lo starter) e dà la successiva."""
        nome = m["nome"].replace("-", "_")
        crib, *mani = self._zone_elenco(m["da_zona"])
        contatore, quante = re.search(r"(\w+)\s*:\s*(\d+)", m["param"]).groups()
        tallone = next(z["nome"] for z in self._get_tableau_spec()["zone"] if z["tipo"] == "pila_coperta")
        uscite = self._zona_uscite() or "_uscite"
        tutte = " + ".join(f"self.{z}" for z in [crib, *mani])
        return "\n".join([
            f"    def _mosse_{nome}(self, stato) -> list:",
            f'''        """Mosse legali: {nome} - con 4 carte nel crib si gira lo starter e si contano i punti"""''',
            f"        return [('{nome}', None, 0, 0)] if len(self.{crib}) == 4 and self.{tallone} else []", "",
            f"    def _applica_{nome}(self, stato, mossa):",
            f"        starter = self.{tallone}.pop()",
            "        if self._rango(starter) == 11:  # his heels",
            f"            self.{contatore} += 2",
            f"        for mano in ({', '.join('self.' + z for z in mani)}):",
            f"            self.{contatore} += self._punti_mano(mano, starter, False)",
            f"        self.{contatore} += self._punti_mano(self.{crib}, starter, True)",
            f"        self.{uscite} += {tutte} + [starter]"]
            + [f"        self.{z}.clear()" for z in [crib, *mani]]
            + [f"        if len(self.{uscite}) // 13 < {quante} and len(self.{tallone}) >= {6 * len(mani) + 1}:"]
            + [f"            self.{z} += [self.{tallone}.pop() for _ in range(6)]" for z in mani]
            + ["        return stato", "",
               "    def _punti_mano(self, mano, starter, crib) -> int:",
               '''        """Punti di una mano di 4 carte con lo starter."""''',
               "        carte = list(mano) + [starter]",
               "        valori = [min(self._rango(c), 10) for c in carte]",
               "        totale = sum(2 for k in range(2, len(carte) + 1)",
               "                     for g in itertools.combinations(valori, k) if sum(g) == 15)",
               "        totale += sum(2 for a, b in itertools.combinations(carte, 2) if a[0] == b[0])",
               "        ranghi = [self._rango(c) for c in carte]",
               "        for k in range(len(carte), 2, -1):  # solo le scale più lunghe",
               "            scale = sum(sorted(g) == list(range(min(g), min(g) + k))",
               "                        for g in itertools.combinations(ranghi, k))",
               "            if scale:",
               "                totale += k * scale",
               "                break",
               "        if len({c[1] for c in mano}) == 1:  # colore: nel crib vale solo di 5",
               "            totale += 5 if starter[1] == mano[0][1] else 0 if crib else 4",
               "        return totale + sum(1 for c in mano if self._rango(c) == 11 and c[1] == starter[1])",
               ""])

    def _genera_metodo_cerca_reale(self, m: dict) -> str:
        """La ricerca del poker reale, una pila alla volta da sinistra: la pila girata
        perde le carte sopra la prima carta del poker (del seme fissato dalla prima
        trovata). Le pile che non hanno niente da scartare si saltano nella stessa mossa,
        così ogni mossa toglie carte da una pila sola (nella partita a mano si vede quale).
        Finito il giro le pile si raccolgono e si ridanno in una di meno."""
        nome, z = m["nome"].replace("-", "_"), m["da_zona"]
        valori = tuple(self._valori_elenco(m["param"]))
        leggibili = ", ".join("A" if v == "1" else v for v in valori)
        uscite = self._zona_uscite() or "_uscite"
        return "\n".join([
            f"    def _mosse_{nome}(self, stato) -> list:",
            f'''        """Mosse legali: {nome} - la ricerca nella prossima pila di {z}"""''',
            f"        return [('{nome}', None, 0, self._cercata)] if self._tolte < len(self.{z}) else []", "",
            f"    def _applica_{nome}(self, stato, mossa):",
            f"        quante = len(self.{z}) - self._tolte",
            "        while True:",
            f"            p = self.{z}[self._cercata]  # girata la pila, in cima c'è la prima carta data (indice 0)",
            f"            j = next((k for k, c in enumerate(p) if c[0] in {valori!r}",
            "                      and self._reale in (0, c[1])), len(p))",
            "            if j < len(p):",
            "                self._reale = p[j][1]  # la prima trovata fissa il seme",
            f"            self.{uscite} += p[:j]",
            "            del p[:j]",
            "            self._cercata += 1",
            "            if self._cercata == quante:  # finito il giro",
            "                self._cercata = 0",
            "                self._tolte += 1",
            "                if quante > 1:  # raccolte le pile (l'ultima sopra), si ridanno dall'alto in una di meno",
            f"                    mazzo = [c for p in self.{z} for c in p]",
            f"                    for p in self.{z}:",
            "                        p.clear()",
            "                    for k, c in enumerate(reversed(mazzo)):",
            f"                        self.{z}[k % (quante - 1)].append(c)",
            "                break",
            "            if j:  # questa pila ha scartato carte: la mossa finisce qui",
            "                break",
            "        return stato", "",
            "    def _suggerimento(self) -> str:",
            '''        """Che cosa fa la prossima mossa (riga di stato della partita a mano)."""''',
            f"        if self._tolte >= len(self.{z}):",
            "            return ''",
            f"        quante = len(self.{z}) - self._tolte",
            "        reale, i = self._reale, self._cercata",
            "        while i < quante:  # la pila che scarterà davvero: quelle senza scarti si saltano",
            f"            p = self.{z}[i]",
            f"            j = next((k for k, c in enumerate(p) if c[0] in {valori!r}",
            "                      and reale in (0, c[1])), len(p))",
            "            if j < len(p):",
            "                reale = p[j][1]",
            "            if j:",
            "                break",
            "            i += 1",
            "        seme = ({'c': '♥', 'q': '♦', 'f': '♣', 'p': '♠'}.get(self._reale, self._reale)",
            "                if self._reale else 'non ancora scelto (lo fissa la prima carta trovata)')",
            "        if i == quante:",
            "            fa = ('si raccolgono le pile e si ridanno in ' + str(quante - 1)) if quante > 1 \\",
            "                else 'la ricerca è finita'",
            "            return (f'Giro con {quante} {\"pile\" if quante > 1 else \"pila\"}: nelle pile rimaste non c\\'è niente da scartare, '",
            "                    f'{fa} (doppio clic o pulsante). Seme del poker reale: {seme}.')",
            "        return (f'Giro con {quante} {\"pile\" if quante > 1 else \"pila\"}: tocca alla pila {i + 1} da sinistra, si scartano '",
            f"                f'dall\\'alto le carte prima della prima tra {leggibili} del seme del poker '",
            "                f'reale (doppio clic sulla pila o pulsante). Seme del poker reale: {seme}.')",
            ""])

    def _genera_metodo_scambia_re(self, m: dict) -> str:
        """Elimina il Re; il quarto si scambia, una volta, con una carta ancora coperta."""
        nome, t = m["nome"].replace("-", "_"), m["da_zona"]
        valore, z = valore_carta(m["param"].strip()), m["a_zona"]
        uscite = self._zona_uscite() or "_uscite"
        return "\n".join([
            f"    def _mosse_{nome}(self, stato) -> list:",
            f'''        """Mosse legali: {nome} - il {valore} esce; la partita finisce quando ricompare quello nascosto"""''',
            f"        if not self.{t} or self.{t}[-1][0] != {valore!r} or \\",
            f"                self._scambiato and sum(c[0] == {valore!r} for c in self.{uscite}) == 3:",
            "            return []",
            f"        return [('{nome}', None, 1, 0)]", "",
            f"    def _applica_{nome}(self, stato, mossa):",
            f"        if not self._scambiato and sum(c[0] == {valore!r} for c in self.{uscite}) == 3:",
            f"            i = next((i for i in range(len(self.{z}))",
            f"                      if self.{z}_coperte[i] > self.{z}_scoperte_sotto[i]), None)",
            "            if i is not None:  # la carta coperta più in alto del primo mazzetto che ne ha",
            f"                p, j = self.{z}[i], self.{z}_coperte[i] - 1",
            f"                p[j], self.{t}[-1] = self.{t}[-1], p[j]",
            "                self._scambiato = 1",
            "                return stato",
            f"            if len(self.{t}) > 1:  # o quella sotto, al centro",
            f"                self.{t}[-2], self.{t}[-1] = self.{t}[-1], self.{t}[-2]",
            "                self._scambiato = 1",
            "                return stato",
            f"        self.{uscite}.append(self.{t}.pop())",
            "        return stato", ""])

    def _genera_metodo_semina(self, m: dict) -> str:
        """Raccoglie un mazzetto alla volta, dall'ultimo, e ne dà le carte una per mazzetto."""
        nome, z = m["nome"].replace("-", "_"), m["a_zona"]
        if self._par_raccolta(m.get("param")).get("vuoti_prima"):
            return "\n".join([
                f"    def _mosse_{nome}(self, stato) -> list:",
                f'''        """Mosse legali: {nome} - l'ultimo mazzetto di {z} si dà agli altri"""''',
                f"        for _i in range(len(self.{z}) - 1 - self._semina, 0, -1):",
                f"            if self.{z}[_i]:",
                f"                return [('{nome}', _i, len(self.{z}[_i]), 0)]",
                "        return []", "",
                f"    def _applica_{nome}(self, stato, mossa):",
                "        # Le carte vanno prima nei vuoti, poi una per mazzetto dal primo; il mazzetto",
                "        # raccolto non si usa più: ogni volta ce n'è uno di meno.",
                "        _i = mossa[1]",
                f"        self._semina = len(self.{z}) - _i",
                f"        _carte = self.{z}[_i][::-1]  # dalla cima",
                f"        self.{z}[_i].clear()",
                f"        _vuoti = [_p for _p in self.{z}[:_i] if not _p]",
                "        for _k, _c in enumerate(_carte):",
                f"            (_vuoti[_k] if _k < len(_vuoti) else self.{z}[(_k - len(_vuoti)) % _i]).append(_c)",
                "        return stato", ""])
        return "\n".join([
            f"    def _mosse_{nome}(self, stato) -> list:",
            f'''        """Mosse legali: {nome} - ridistribuisce il prossimo mazzetto di {z}"""''',
            f"        for _i in range(len(self.{z}) - 1 - self._semina, -1, -1):",
            f"            if len(self.{z}[_i]) > 1:  # un mazzetto di una carta resta dov'è",
            f"                return [('{nome}', _i, len(self.{z}[_i]), 0)]",
            "        return []", "",
            f"    def _applica_{nome}(self, stato, mossa):",
            "        _i = mossa[1]",
            f"        self._semina = len(self.{z}) - _i",
            f"        _carte = self.{z}[_i][::-1]  # dalla cima",
            f"        self.{z}[_i].clear()",
            "        for _k, _c in enumerate(_carte):",
            f"            self.{z}[(_i + _k) % len(self.{z})].append(_c)",
            "        return stato", ""])

    def _genera_metodo_scivola(self, m: dict) -> str:
        """In ogni riga della griglia le pile scivolano da un lato, senza cambiare riga."""
        nome, z = m["nome"].replace("-", "_"), m["a_zona"]
        opz = self._par_raccolta(m.get("param"))
        n = opz.get("righe")
        lines = [f"    def _mosse_{nome}(self, stato) -> list:",
                 f'''        """Mosse legali: {nome} - le righe di {z} scivolano di lato"""''']
        if not n or self._genere_zona(z) != "multi" or z in self._zone_coperte():
            return "\n".join(lines + [
                "        # DA COMPLETARE: scivola vuole una griglia di carte scoperte e il parametro righe:N",
                "        return []", "", f"    def _applica_{nome}(self, stato, mossa):",
                "        return stato", ""])
        versi = ("(1,)" if opz.get("destra") else "(0,)" if opz.get("sinistra")
                 else f"(self._verso_{nome}, 1 - self._verso_{nome})")
        return "\n".join(lines + [
            f"        for _destra in {versi}:" + ("  # a turno; l'altro lato se di qua non cambia nulla"
                                               if "_verso_" in versi else ""),
            "            if any(bool(_a) != bool(_b) and bool(_a) == bool(_destra)",
            f"                   for _r in range(0, len(self.{z}), {n})",
            f"                   for _a, _b in zip(self.{z}[_r:_r + {n}], self.{z}[_r + 1:_r + {n}])):",
            f"                return [('{nome}', None, 0, _destra)]  # c'è una carta con un vuoto da quel lato",
            "        return []", "",
            f"    def _applica_{nome}(self, stato, mossa):",
            f"        for _r in range(0, len(self.{z}), {n}):",
            f"            _riga = self.{z}[_r:_r + {n}]",
            "            _piene, _vuote = [_p for _p in _riga if _p], [_p for _p in _riga if not _p]",
            f"            self.{z}[_r:_r + {n}] = _vuote + _piene if mossa[3] else _piene + _vuote",
            f"        self._verso_{nome} = 1 - mossa[3]  # la prossima volta dall'altro lato",
            "        return stato", ""])

    def _genera_metodo_esilio(self, m: dict) -> str:
        """Raccoglie mazzetti, tredicesimo ed esiliate e li ridistribuisce con l'esilio."""
        nome = m["nome"].replace("-", "_")
        z, tredicesima, fuori = self._passo_esilio()
        altre = [x for x in self._zone_elenco(m["da_zona"]) if x not in (z, tredicesima)]
        lines = [f"    def _mosse_{nome}(self, stato) -> list:",
                 f'''        """Mosse legali: {nome} - nuova distribuzione di {z} e {tredicesima}"""''',
                 f"        return [('{nome}', None, 0, 0)] if self._giri_{nome} < self.N_ROUND else []", "",
                 f"    def _applica_{nome}(self, stato, mossa):",
                 f"        # Si raccolgono i mazzetti e si capovolge: prima il tredicesimo, poi a ritroso",
                 f"        _carte = list(self.{tredicesima})",
                 f"        for _p in reversed(self.{z}):",
                 "            _carte += _p",
                 "            _p.clear()",
                 f"        self.{tredicesima}.clear()"]
        for x in altre:
            lines += [f"        _carte += self.{x}", f"        self.{x}.clear()"]
        lines += ["        self._con_esilio(_carte)",
                  f"        self._giri_{nome} += 1",
                  "        return stato", ""]
        return "\n".join(lines)

    @staticmethod
    def _par_raccolta(par) -> dict:
        """Opzioni delle mosse che raccolgono carte: «giri:N» (al massimo N volte, parametro
        n_round), «inverso» (pile raccolte dall'ultima alla prima), «ordine» (ridistribuire
        senza mescolare), «per:N» (ridistribuire in mazzetti da N, gli altri restano vuoti),
        «ordine_libero:N» (dalla N-esima raccolta le pile si raccolgono nell'ordine che si vuole),
        «vuoti_a_caso» (con righe:N), «vuoti_prima» (semina), «destra», «sinistra» o «alterna»
        (scivola)."""
        testo = str(par or "").lower()
        opz = {k: int(v) for k, v in re.findall(r"\b(giri|per|righe|colonne|ordine_libero)\s*:\s*(\d+)", testo)}
        voci = re.split(r"[,;\s]+", testo)
        opz.update({k: True for k in ("inverso", "ordine", "mescola", "vuoti_a_caso", "vuoti_prima",
                                       "destra", "sinistra", "alterna") if k in voci})
        return opz

    def _giri_limitati(self, m: dict) -> bool:
        """La regola si può usare solo un certo numero di volte, contate in self._giri_<nome>."""
        return (m["effetto"] in ("ridistribuisci", "ruota", "esilio")
                or (m["effetto"] in ("capovolgi", "mescola")
                    and "giri" in self._par_raccolta(m.get("param"))))

    @staticmethod
    def _par_distribuzione(par) -> dict:
        """Opzioni della distribuzione dal tallone, es. «per_pila:2,lascia:8» o
        «ultime:8»: carte per pila, carte che restano nel tallone, e distribuzione
        ammessa solo con al massimo N carte nel tallone; «nei_vuoti:3»: una carta solo sulle
        pile vuote, quando sono almeno N; «porta:N»: carte solo alle pile che ne hanno meno
        di N, fino a N (Orologione)."""
        return {k: int(v) for k, v in
                re.findall(r"\b(per_pila|lascia|ultime|nei_vuoti|porta)\s*:\s*(\d+)", str(par or "").lower())}

    def _genera_metodo_distribuisci(self, m: dict) -> str:
        """Mossa dal tallone a una zona a più pile: una carta scoperta su ogni pila
        (o come dice il parametro, vedi _par_distribuzione)."""
        nome = m["nome"].replace("-", "_")
        t, p = m["da_zona"] or "tallone", m["a_zona"]
        conds = [m["condizione"]] + ([m.get("condizione2", "sempre")] if m.get("op") in ("o", "e") else [])
        note = [f"condizione «{c}» non vale per la distribuzione dal tallone"
                for c in conds if c not in ("sempre", "nessuna_pila_vuota", "nessuna_altra_mossa",
                                            "zona_vuota")]
        cond = f" and all(self.{p})" if "nessuna_pila_vuota" in conds else ""
        if "zona_vuota" in conds:       # si distribuisce solo se le pile di arrivo sono tutte vuote
            cond += f" and not any(self.{p})"
        opz = self._par_distribuzione(m.get("param"))
        if opz.get("porta"):            # si riempiono solo le pile con meno di N carte
            n = opz["porta"]
            lines = [f"    def _mosse_{nome}(self, stato) -> list:",
                     f'''        """Riporta a {n} carte, dal {t}, le pile di {p} che ne hanno meno."""''']
            lines += [f"        # DA COMPLETARE: {x}" for x in note]
            lines += [f"        _mancano = sum(max({n} - len(_p), 0) for _p in self.{p})",
                      f"        if _mancano and self.{t}{cond}:",
                      f"            return [('{nome}', 'distribuisci', min(len(self.{t}), _mancano), None)]",
                      "        return []", "",
                      f"    def _applica_{nome}(self, stato, mossa):",
                      "        _restano = mossa[2]",
                      f"        for _p in self.{p}:",
                      f"            while _restano and len(_p) < {n}:",
                      f"                _p.append(self.{t}.pop())",
                      "                _restano -= 1",
                      "        return stato", ""]
            return "\n".join(lines)
        per_pila, lascia = max(opz.get("per_pila", 1), 1), opz.get("lascia", 0)
        quante = "una carta scoperta" if per_pila == 1 else f"{per_pila} carte scoperte"
        testo = f"Distribuisce dal {t} {quante} su ogni pila di {p}"
        disponibili = f"len(self.{t})"
        if lascia:
            testo += f", lasciandone {lascia} nel {t}"
            disponibili += f" - {lascia}"
            cond += f" and len(self.{t}) > {lascia}"
        if "ultime" in opz:
            testo += f"; solo quando nel {t} restano al massimo {opz['ultime']} carte"
            cond += f" and len(self.{t}) <= {opz['ultime']}"
        salta = re.search(r"\bsalta\s*:\s*(\w+)\s*=\s*(\d+)", str(m.get("param") or ""))
        aperte = ""
        if salta and per_pila == 1:
            testo += f"; non sulle pile il cui posto in {salta[1]} ha già {salta[2]} carte"
            aperte = f"[_j for _j, _p in enumerate(self.{salta[1]}) if len(_p) < {salta[2]}]"
            cond += f" and any(len(_p) < {salta[2]} for _p in self.{salta[1]})"
        if opz.get("nei_vuoti") and per_pila == 1 and not aperte:
            testo += f"; solo sulle pile vuote, quando sono almeno {opz['nei_vuoti']}"
            aperte = f"[_j for _j, _p in enumerate(self.{p}) if not _p]"
            cond += f" and sum(not _p for _p in self.{p}) >= {opz['nei_vuoti']}"
        posti = f"len({aperte})" if aperte else f"len(self.{p})" if per_pila == 1 else f"{per_pila} * len(self.{p})"
        lines = [f"    def _mosse_{nome}(self, stato) -> list:",
                 f'        """{testo}."""']
        lines += [f"        # DA COMPLETARE: {n}" for n in note]
        indice = "_i" if per_pila == 1 else "_k % len(self.{})".format(p)
        lines += [f"        if self.{t}{cond}:",
                  f"            return [('{nome}', 'distribuisci', min({disponibili}, {posti}), None)]",
                  "        return []", "",
                  f"    def _applica_{nome}(self, stato, mossa):"]
        if aperte:
            lines.append(f"        for _i in {aperte}[:mossa[2]]:")
        elif per_pila == 1:
            lines.append("        for _i in range(mossa[2]):")
        else:
            lines += ["        for _k in range(mossa[2]):  # una carta per pila, a giro",
                      f"            _i = {indice}"]
        lines.append(f"            self.{p}[_i].append(self.{t}.pop())")
        extra = re.search(r"\bextra\s*:\s*(\d+)\s*>\s*(\w+)", str(m.get("param") or ""))
        if extra and self._genere_zona(extra[2]) == "singola":
            limite = ""
            if "salvo_ultimo" in str(m.get("param")):
                giri = [f"self._giri_{x['nome'].replace('-', '_')}" for x in self._get_mosse_dsl()
                        if x["da"] == "tutta(zona)" and self._giri_limitati(x)]
                if giri:
                    limite = f"if {giri[0]} < self.N_ROUND:  # non nell'ultimo giro"
            rientro = "        "
            if limite:
                lines.append(rientro + limite)
                rientro += "    "
            lines += [f"{rientro}for _ in range(min({extra[1]}, len(self.{t}))):",
                      f"{rientro}    self.{extra[2]}.append(self.{t}.pop())"]
        if m["effetto"] == "rimuovi_sequenza":
            cop = f"self.{p}_coperte[_i]" if p in self._zone_coperte() else "0"
            lines.append(f"            if self._rimuovi_sequenza(self.{p}[_i], {cop})"
                         + (":" if p in self._zone_coperte() else ":"))
            lines.append(f"                self.{p}_coperte[_i] = min(self.{p}_coperte[_i], "
                         f"max(len(self.{p}[_i]) - 1, 0))" if p in self._zone_coperte()
                         else "                pass  # sequenza completa: esce dal gioco")
        elif m["effetto"] not in ("nessuno", "scopri_sotto", "automatica"):
            lines.append(f"        # DA COMPLETARE: effetto «{m['effetto']}»")
        lines += ["        return stato", ""]
        return "\n".join(lines)

    def _genera_metodo_compatta(self, m: dict) -> str:
        """
        Le carte della griglia scorrono ai primi posti, in ordine di lettura, e i posti
        rimasti in fondo si riempiono dal tallone. La mossa c'è se c'è un buco prima di
        una carta, oppure un posto vuoto e il tallone non è finito.
        """
        nome = m["nome"].replace("-", "_")
        t, p = m["da_zona"] or "tallone", m["a_zona"]
        conds = [m["condizione"]] + ([m.get("condizione2", "sempre")] if m.get("op") in ("o", "e") else [])
        lines = [f"    def _mosse_{nome}(self, stato) -> list:",
                 f'        """Compatta {p} e riempie i posti in fondo con le carte di {t}."""']
        lines += [f"        # DA COMPLETARE: condizione «{c}» non vale per il compattamento"
                  for c in conds if c not in ("sempre", "nessuna_altra_mossa")]
        lines += [f"        _piene = [bool(_p) for _p in self.{p}]",
                  "        _buco = any(not _a and _b for _a, _b in zip(_piene, _piene[1:]))",
                  f"        if _buco or (self.{t} and not all(_piene)):",
                  f"            return [('{nome}', 'compatta', min(len(self.{t}), _piene.count(False)), None)]",
                  "        return []", "",
                  f"    def _applica_{nome}(self, stato, mossa):",
                  f"        _carte = [_c for _p in self.{p} for _c in _p]  # in ordine di lettura",
                  f"        for _i, _p in enumerate(self.{p}):",
                  "            _p.clear()",
                  "            if _i < len(_carte):",
                  "                _p.append(_carte[_i])",
                  f"            elif self.{t}:",
                  f"                _p.append(self.{t}.pop())",
                  "        return stato", ""]
        return "\n".join(lines)

    _SORGENTI_GRUPPO = ("coppia(zona)", "terna(zona)", "gruppo(zona)")

    @staticmethod
    def _par_numero(par, predefinito="13") -> str:
        """Parametro numerico di una condizione come espressione: «11», oppure «8|11»
        = 8 con il mazzo da 40 carte e 11 con quello da 52 (Otto con mazzo a scelta)."""
        # «colonne:N» (stessa_riga_o_colonna) può stare nello stesso parametro: non è il numero
        testo = re.sub(r"\bcolonne\s*:\s*\d+", "", str(par or "")).strip(" ,;") or predefinito
        if "|" in testo:
            a40, a52 = (t.strip() for t in testo.split("|", 1))
            return f"({a40} if len(self.VALORI) == 10 else {a52})"
        return testo

    @staticmethod
    def _colonne_griglia(par) -> int | None:
        """Larghezza della griglia dal parametro «colonne:N»; None se manca o è 0."""
        trovato = re.search(r"\bcolonne\s*:\s*(\d+)", str(par or "").lower())
        return int(trovato.group(1)) or None if trovato else None

    @staticmethod
    def _valori_elenco(par) -> list[str]:
        """Valori del parametro di valori_elenco: «J,Q,K», «J+Q+K» o «J Q K»."""
        return [v for v in re.split(r"[,+;\s]+", str(par or "").strip()) if v]

    @staticmethod
    def _zone_elenco(testo: str) -> list[str]:
        """Zone di una regola: una sola o più separate da virgola («tavolo, pescata»)."""
        return [z.strip() for z in str(testo or "").split(",") if z.strip()]

    def _espr_condizione_gruppo(self, cond: str, par: str) -> str | None:
        """Condizione su tutto il gruppo _g (lista di carte); None se il wizard non sa scriverla."""
        valori = "{_c[0] for _c in _g}"
        semi = "{_c[1] for _c in _g}"
        n = self._colonne_griglia(par)
        # _gr = ((posto, carta), ...) con posto = (zona, indice nella griglia, posizione)
        allineate = None if n is None else (
            "len({_p[0] for _p, _ in _gr}) == 1 and "
            f"(len({{_p[1] // {n} for _p, _ in _gr}}) == 1 "
            f"or len({{_p[1] % {n} for _p, _ in _gr}}) == 1)")
        return {
            "stessa_riga_o_colonna":  allineate,
            "jolly":                  f"any(_c[1] == {JOLLY[1]!r} for _c in _g)",
            "stesso_seme_senza_assi": f"len({semi}) == 1 and all(self._rango(_c) != 1 for _c in _g)",
            "sempre":                 "True",
            "stesso_valore":          f"len({valori}) == 1",
            "stesso_seme":            f"len({semi}) == 1",
            "seme_o_valore":          f"(len({valori}) == 1 or len({semi}) == 1)",
            "somma_target":           f"sum(self._rango(_c) for _c in _g) == {GeneratoreGioco._par_numero(par)}",
            "somma_target_variabile": "sum(self._rango(_c) for _c in _g) == len(self.VALORI)",
            "valori_elenco":          f"sorted(_c[0] for _c in _g) == {sorted(self._valori_elenco(par))!r}",
        }.get(cond)

    def _genera_metodo_gruppo(self, m: dict) -> str:
        """
        Mossa che elimina un gruppo di carte libere (coppia, terna o gruppo) prese
        dalle zone della regola: le mosse sono (nome, posti, n_carte, None), con
        posti = ((zona, indice della pila o None), ...).
        """
        nome = m["nome"].replace("-", "_")
        zone = self._zone_elenco(m["da_zona"])
        uscite = self._zona_uscite() or "_uscite"
        note, libere = [], []
        for z in zone:
            genere = self._genere_zona(z)
            tipo = self._zone_per_nome().get(z, {}).get("tipo")
            if genere == "multi":
                scoperta = f" and len(_p) > self.{z}_coperte[_i]" if z in self._zone_coperte() else ""
                libere += [f"        for _i, _p in enumerate(self.{z}):",
                           f"            if _p{scoperta}:",
                           f"                _libere.append((('{z}', _i, -1), _p[-1]))"]
                if tipo == "file_aperte":   # libere a tutti e due i capi
                    libere += [f"            if len(_p) > 1:",
                               f"                _libere.append((('{z}', _i, 0), _p[0]))"]
            elif genere == "piramide":
                libere += [f"        for _r, _riga in enumerate(self.{z}):",
                           f"            for _c, _x in enumerate(_riga):",
                           f"                if _x is not None and self._libera_piramide(self.{z}, _r, _c):",
                           f"                    _libere.append((('{z}', _r, _c), _x))"]
            elif genere == "singola" and tipo not in ("pila_coperta", "scarti"):
                libere += [f"        if self.{z}:",
                           f"            _libere.append((('{z}', None, -1), self.{z}[-1]))"]
            else:
                note.append(f"zona «{z}»: le carte libere si prendono solo da pile scoperte "
                            f"o zone a più pile")
        if not zone:
            note.append("indicare in «da zona» le zone da cui prendere le carte")

        conds = [m["condizione"]] + ([m.get("condizione2", "sempre")] if m.get("op") in ("o", "e") else [])
        parti = []
        for c in conds:
            # «nessuna_altra_mossa» la applica _mosse_da_stato
            e = "True" if c == "nessuna_altra_mossa" else self._espr_condizione_gruppo(c, m["param"])
            if e is None:
                note.append(f"condizione «{c}» non vale per un gruppo di carte")
                e = "True"
            parti.append(e)
        op = " or " if m.get("op") == "o" else " and "
        cond = parti[0] if len(parti) == 1 else op.join(f"({p})" for p in parti)

        # Con condizioni tutte obbligatorie («e») si restringe la ricerca: per valore o
        # seme si cercano i gruppi solo tra carte uguali, e valori_elenco fissa quante sono.
        tutte = m.get("op") != "o"
        chiave, filtro, n_fisso = "0", None, None
        if tutte and "stesso_valore" in conds:
            chiave = "_x[1][0]"
        elif tutte and ("stesso_seme" in conds or "stesso_seme_senza_assi" in conds):
            chiave = "_x[1][1]"
        if tutte and "valori_elenco" in conds:
            valori = self._valori_elenco(m["param"])
            filtro = f"_x[1][0] in {tuple(dict.fromkeys(valori))!r}"
            n_fisso = len(valori)
        elif tutte and conds[0] in ("somma_target", "somma_target_variabile"):
            target = "len(self.VALORI)" if conds[0] == "somma_target_variabile" else self._par_numero(m["param"])
            filtro = f"self._rango(_x[1]) < {target}"
        solo_chiave = tutte and set(conds) <= {"stesso_valore", "stesso_seme", "sempre"}
        if self._vincoli(m).get("di"):
            misure = f"({', '.join(self._vincoli(m)['di'].split('+'))},)"
        elif m["da"] == "coppia(zona)":
            misure = "(2,)"
        elif m["da"] == "terna(zona)":
            misure = "(3,)"
        elif n_fisso:
            misure = f"({n_fisso},)"
        elif solo_chiave:
            misure = "(len(_parte),) if len(_parte) >= 2 else ()"
        else:
            misure = "range(len(_parte), 1, -1) if len(_parte) <= 12 else (3, 2)"

        cond_txt = m["condizione"] + (f" {m['op']} {m['condizione2']}" if m.get("op") else "")
        lines = [f"    def _mosse_{nome}(self, stato) -> list:",
                 f'        """Mosse legali: {nome} - {m["da"].replace("(zona)", "")}({", ".join(zone)}) fuori dal gioco se {cond_txt}"""']
        lines += [f"        # DA COMPLETARE: {n}" for n in note]
        lines += ["        _libere = []  # (posto, carta) delle carte libere"] + libere
        if filtro:
            lines.append(f"        _libere = [_x for _x in _libere if {filtro}]")
        lines += ["        _parti = {}",
                  "        for _x in _libere:",
                  f"            _parti.setdefault({chiave}, []).append(_x)",
                  "        mosse = []",
                  "        for _parte in _parti.values():",
                  f"            for _n in {misure}:",
                  "                for _gr in itertools.combinations(_parte, _n):",
                  "                    _g = [_c for _, _c in _gr]",
                  f"                    if {cond}:",
                  f"                        mosse.append(('{nome}', tuple(_p for _p, _ in _gr), _n, None))"]
        if solo_chiave and m["da"] == "gruppo(zona)":
            lines[-6:-6] = ["        # Con sole condizioni di valore o seme il gruppo è formato da tutte",
                            "        # le carte libere uguali."]
        piramidi = tuple(z for z in zone if self._genere_zona(z) == "piramide")
        in_base = m["a"] == "base_del_seme(zona)" and self._genere_zona(m["a_zona"]) == "basi"
        if in_base:
            meta, dove = "_prese", f"aprono insieme la base in {m['a_zona']}"
        elif m["a"] == "cima(zona)" and self._genere_zona(m["a_zona"]) == "singola":
            meta, dove = f"self.{m['a_zona']}", f"vanno in {m['a_zona']}"
        else:
            meta, dove = f"self.{uscite}", "escono dal gioco"
        lines += ["        return mosse", "",
                  f"    def _applica_{nome}(self, stato, mossa):",
                  f"        # Le carte del gruppo {dove}.",
                  *(["        _prese = []"] if in_base else []),
                  "        for _z, _i, _pos in mossa[1]" + ("[1:]:  # la prima carta resta dov'è" if "tiene_una" in self._vincoli(m) else ":"),
                  "            _pila = getattr(self, _z) if _i is None else getattr(self, _z)[_i]"]
        if piramidi:
            lines += [f"            if _z in {piramidi!r}:  # nella piramide il posto resta vuoto",
                      f"                {meta}.append(_pila[_pos])",
                      "                _pila[_pos] = None",
                      "                continue"]
        lines += [f"            {meta}.append(_pila.pop(_pos))"]
        for z in zone:
            if z in self._zone_coperte():
                lines += [f"            if _z == '{z}':  # scopre la carta rimasta in cima",
                          f"                self.{z}_coperte[_i] = min(self.{z}_coperte[_i], max(len(_pila) - 1, 0))"]
        if in_base:
            lines += ["        _prese.sort(key=self._rango)  # sotto la più bassa: in cima resta quella da cui si scende",
                      "        for _c in _prese:",
                      f"            self.{m['a_zona']}[_c[1]].append(_c)"]
        if m["effetto"] not in ("nessuno", "elimina_coppia", "scopri_sotto", "automatica"):
            lines.append(f"        # DA COMPLETARE: effetto «{m['effetto']}»")
        lines += ["        return stato", ""]
        return "\n".join(lines)

    def _genera_metodo_mossa(self, m: dict) -> str:
        """Genera _mosse_<nome>() e _applica_<nome>(); le mosse sono (nome, i_da, n_carte, i_a)."""
        if m["effetto"] == "scambia_re":
            return self._genera_metodo_scambia_re(m)
        if m["da"] == "tallone":
            return self._genera_metodo_pesca(m)
        if m["da"] in self._SORGENTI_GRUPPO:
            return self._genera_metodo_gruppo(m)
        if m["da"] in ("ogni_carta(zona)", "esposta(zona)"):
            return self._genera_metodo_carta(m)
        if m["da"] == "tutta(zona)":
            return self._genera_metodo_tutta(m)
        nome = m["nome"].replace("-", "_")
        da_z, a_z = m["da_zona"] or "zona_da", m["a_zona"] or "zona_a"
        stessa_zona = da_z == a_z and self._genere_zona(da_z) == "multi"

        sorgenti, note = self._genera_sorgenti(m, "        ")
        destinazioni, n2 = self._genera_destinazioni(m, "            ")
        cond, n3 = self._genera_check_condizione(m)
        note += n2 + n3
        lines = []

        if m["da"] == "sequenza(zona)":
            ordine, n4 = self._genera_ordinata(m)
            note += n4
            lines += [f"    def _ordinata_{nome}(self, _s) -> bool:",
                      '        """True se ogni carta della sequenza segue la precedente."""',
                      f"        return all({ordine} for _j in range(len(_s) - 1))", ""]

        cond_txt = m["condizione"] + (f" {m['op']} {m['condizione2']}" if m.get("op") else "")
        lines += [f"    def _mosse_{nome}(self, stato) -> list:",
                  f'        """Mosse legali: {nome} - {m["da"]}({da_z}) -> {m["a"]}({a_z}) se {cond_txt}"""']
        lines += [f"        # DA COMPLETARE: {n}" for n in note]
        lines += ["        mosse = []"] + sorgenti + [
            "        for _i_da, _pila_da, _k in _sorgenti:",
            "            _da_carta = _pila_da[-_k]",
        ] + destinazioni + [
            "            for _i_a, _pila_a in _destinazioni:",
        ]
        if stessa_zona and dsl_vincoli.DI_POSTO & set(self._vincoli(m)):
            # nei vuoti di una griglia il posto conta: spostare la carta sola cambia la posizione
            lines += ["                if _i_a == _i_da:",
                      "                    continue"]
        elif stessa_zona and m["effetto"] != "gira_sotto":
            lines += ["                if _i_a == _i_da:",
                      "                    continue",
                      "                # Spostare un'intera pila su una pila vuota non cambia nulla",
                      "                if not _pila_a and _k == len(_pila_da):",
                      "                    continue"]
        lines += ["                _a_carta = None  # la carta esce dal gioco o va sotto: non va su un'altra"
                  if m["a"] in ("fuori_gioco", "sotto(zona)") else
                  "                _a_carta = _pila_a[-1] if _pila_a else None",
                  f"                if {cond}:",
                  f"                    mosse.append(('{nome}', _i_da, _k, _i_a))",
                  "        return mosse", ""]

        # Applicazione
        acc_da, acc_a = self._genera_accesso("da", m), self._genera_accesso("a", m)
        lines += [f"    def _applica_{nome}(self, stato, mossa):",
                  "        _, _i_da, _k, _i_a = mossa"]
        if acc_da is None:
            lines += ["        # DA COMPLETARE: togliere le carte dalla sorgente", "        return stato", ""]
            return "\n".join(lines)
        lines += [f"        _pila_da = {acc_da}",
                  "        _carte = _pila_da[-_k:]",
                  "        del _pila_da[-_k:]"]
        eff = m["effetto"]
        a_coperte = a_z in self._zone_coperte()
        if acc_a is not None and eff == "gira_sotto":
            lines += [f"        _pila_a = {acc_a}",
                      "        _pila_a[0:0] = _carte  # sotto la pila",
                      f"        self.{a_z}_scoperte_sotto[_i_a] += 1",
                      f"        self.{a_z}_coperte[_i_a] += 1",
                      f"        if self.{a_z}_coperte[_i_a] - self.{a_z}_scoperte_sotto[_i_a] > 0:",
                      f"            self.{a_z}_coperte[_i_a] -= 1  # si scopre la carta in cima",
                      "        self._corrente = _i_a  # da qui si prosegue"]
        elif acc_a is not None and eff == "scambia_cima":
            lines += [f"        _pila_a = {acc_a}",
                      "        _pila_a[0:0] = _carte  # sotto la pila",
                      "        _pila_da.append(_pila_a.pop())  # la carta che era in cima torna da dove veniva"]
            if a_coperte:
                # la carta posata è scoperta: se ha preso il posto di tutta la pila
                # (Strigoli) la pila non ha più carte coperte; con mazzetti più alti
                # (Edvige) va scoperta sotto le coperte: il conteggio dal fondo resta
                # com'è e le scoperte posate sotto crescono
                lines.append(f"        if len(_pila_a) == len(_carte): self.{a_z}_coperte[_i_a] = 0")
                lines.append(f"        self.{a_z}_scoperte_sotto[_i_a] = min(self.{a_z}_scoperte_sotto[_i_a]"
                             f" + len(_carte), self.{a_z}_coperte[_i_a])  # scoperte, sotto le coperte")
        elif acc_a is not None and eff == "elimina_coppia":
            lines += [f"        _pila_a = {acc_a}",
                      "        _carte.append(_pila_a.pop())   # esce anche la carta su cui va",
                      f"        self.{self._zona_uscite()}.extend(_carte)"]
            if a_coperte:
                lines.append(f"        self.{a_z}_coperte[_i_a] = min(self.{a_z}_coperte[_i_a],"
                             f" max(len(_pila_a) - 1, 0))")
        elif acc_a is not None and m["a"] == "sotto(zona)":
            # Il mucchietto va sotto la pila così com'è: la sua carta di sopra tocca il fondo
            lines.append(f"        {acc_a}[0:0] = _carte  # sotto la pila (l'inizio della lista è il fondo)")
            if a_coperte:
                lines.append(f"        self.{a_z}_coperte[_i_a] += len(_carte)  # vanno sotto coperte")
        elif acc_a is not None:
            if eff == "sostituisce":
                lines += [f"        self.{self._zona_uscite()}.extend({acc_a})  # quello che c'era esce dal gioco",
                          f"        {acc_a}.clear()"]
                if a_coperte:
                    lines.append(f"        self.{a_z}_coperte[_i_a] = 0")
            lines.append(f"        {acc_a}.extend(_carte)")
            if eff == "rimuovi_sequenza":
                cop = f"self.{a_z}_coperte[_i_a]" if a_coperte else "0"
                lines.append(f"        if self._rimuovi_sequenza({acc_a}, {cop})"
                             + (":" if a_coperte else ":  # sequenza completa: esce dal gioco"))
                if a_coperte:
                    lines.append(f"            self.{a_z}_coperte[_i_a] = min(self.{a_z}_coperte[_i_a],"
                                 f" max(len({acc_a}) - 1, 0))")
                else:
                    lines.append("            pass")
        else:
            lines.append("        # DA COMPLETARE: dove vanno le carte tolte (ora escono dal gioco)")
        if da_z in self._zone_coperte() and eff != "gira_sotto":
            lines += ["        # Scopre la carta rimasta in cima, se era coperta",
                      f"        self.{da_z}_coperte[_i_da] = min(self.{da_z}_coperte[_i_da],"
                      f" max(len(_pila_da) - 1, 0))"]
        if eff == "libera_sopra":
            lines.append("        self._libera_sopra_piramide(_i_da)")
        elif eff.startswith("ricicla"):
            lines.append(f"        # DA COMPLETARE: l'effetto «{eff}» vale solo per le regole "
                         f"con sorgente «tallone»")
        elif eff not in ("nessuno", "scopri_sotto", "scarta_in_pozzo", "segna_vuoto",
                         "elimina_coppia", "rimuovi_sequenza", "scambia_cima", "gira_sotto",
                         "obbligatoria", "automatica", "sostituisce"):
            lines.append(f"        # DA COMPLETARE: effetto «{eff}»")
        lines += ["        return stato", ""]
        return "\n".join(lines)

    def _accesso_pila(self, z: str, i: str) -> str:
        """Espressione della pila di indice i (None per le pile singole) della zona z."""
        return f"self.{z}" if self._genere_zona(z) == "singola" else f"self.{z}[{i}]"

    def _genera_posa(self, m: dict, rientro: str = "        ") -> list[str]:
        """Codice che posa le carte di _carte nella destinazione della regola (pila _i_a)."""
        a, z, eff = m["a"], m["a_zona"], m["effetto"]
        uscite = self._zona_uscite() or "_uscite"
        if a == "fuori_gioco":
            return [f"{rientro}self.{uscite}.extend(_carte)"]
        acc = self._genera_accesso("a", m)
        if acc is None:
            return [f"{rientro}# DA COMPLETARE: dove vanno le carte (ora escono dal gioco)",
                    f"{rientro}self.{uscite}.extend(_carte)"]
        if eff == "elimina_coppia":
            return [f"{rientro}_carte.append({acc}.pop())   # esce anche la carta su cui va",
                    f"{rientro}self.{uscite}.extend(_carte)"]
        if a == "sotto(zona)":
            return [f"{rientro}{acc}[0:0] = _carte  # sotto la pila"]
        return [f"{rientro}{acc}.extend(_carte)"]

    def _genera_metodo_carta(self, m: dict) -> str:
        """
        Mossa di una carta qualsiasi di una pila (ogni_carta) o di una carta libera della
        piramide (esposta): le mosse sono (nome, (pila, posizione), 1, i_a).
        Con parametro «+N»/«-N» la condizione confronta la carta con quella N posti più in
        là nella stessa pila (Serpentone: la carta due posti dopo).
        """
        nome = m["nome"].replace("-", "_")
        z = m["da_zona"] or "zona_da"
        genere = self._genere_zona(z)
        if m["condizione"] == "tra_uguali" and genere == "multi":
            prima = str(m.get("param", "")).strip()
            sinistra = f"(self.{prima}[-1:] if _j == 0 else [_p[_j - 1]])" if prima else "_p[max(_j - 1, 0):_j]"
            uscite = self._zona_uscite() or "_uscite"
            return "\n".join([
                f"    def _mosse_{nome}(self, stato) -> list:",
                f'''        """Mosse legali: {nome} - carte tra due dello stesso valore o seme in {z}"""''',
                "        mosse = []",
                f"        for _i, _p in enumerate(self.{z}):",
                "            for _j in range(len(_p)):",
                f"                _a = {sinistra}",
                "                for _k in (1, 2):",
                "                    if _a and _j + _k < len(_p):",
                "                        _b = _p[_j + _k]",
                "                        if _a[0][0] == _b[0] or _a[0][1] == _b[1]:",
                f"                            mosse.append(('{nome}', (_i, _j), _k, None))",
                "        return mosse", "",
                f"    def _applica_{nome}(self, stato, mossa):",
                "        _, (_i, _j), _k, _ = mossa",
                f"        self.{uscite}.extend(self.{z}[_i][_j:_j + _k])",
                f"        del self.{z}[_i][_j:_j + _k]",
                "        return stato", ""])
        if m["condizione"] == "blocco_somma" and genere == "multi":
            somme = tuple(int(v) for v in re.findall(r"\d+", str(m.get("param", ""))))
            uscite = self._zona_uscite() or "_uscite"
            return "\n".join([
                f"    def _mosse_{nome}(self, stato) -> list:",
                f'''        """Mosse legali: {nome} - carte vicine di {z} con somma in {somme}"""''',
                "        mosse = []",
                f"        for _i, _p in enumerate(self.{z}):",
                "            for _j in range(len(_p) - 1):",
                "                _somma = min(self._rango(_p[_j]), 10)",
                "                for _k in range(_j + 1, len(_p)):",
                "                    _somma += min(self._rango(_p[_k]), 10)",
                f"                    if _somma in {somme!r}:",
                f"                        mosse.append(('{nome}', (_i, _j), _k - _j + 1, None))",
                "        return mosse", "",
                f"    def _applica_{nome}(self, stato, mossa):",
                "        _, (_i, _j), _k, _ = mossa",
                f"        self.{uscite}.extend(self.{z}[_i][_j:_j + _k])",
                f"        del self.{z}[_i][_j:_j + _k]",
                "        return stato", ""])
        note = []
        if m["da"] == "esposta(zona)" and genere != "piramide":
            note.append(f"esposta richiede una zona piramide, «{z}» non lo è")
        if genere == "singola":
            sorgenti = [f"        _sorgenti = [(None, self.{z}, _j) for _j in range(len(self.{z}))]"]
        elif genere == "multi":
            primo = f"self.{z}_coperte[_i]" if z in self._zone_coperte() else "0"
            sorgenti = [f"        _sorgenti = [(_i, _p, _j) for _i, _p in enumerate(self.{z})",
                        f"                     for _j in range({primo}, len(_p))]"]
        elif genere == "piramide":
            sorgenti = [f"        _sorgenti = [(_r, _riga, _c) for _r, _riga in enumerate(self.{z})",
                        f"                     for _c in range(len(_riga))",
                        f"                     if _riga[_c] is not None and self._libera_piramide(self.{z}, _r, _c)]"]
        else:
            note.append(f"zona «{z}» non adatta a {m['da']}")
            sorgenti = ["        _sorgenti = []"]
        destinazioni, n2 = self._genera_destinazioni(m, "            ")
        cond, n3 = self._genera_check_condizione(m)
        note += n2 + n3
        par = str(m.get("param", "")).strip()
        parte = re.fullmatch(r"([+-]\d+)(m?)", par)
        scarto = int(parte[1]) if parte else None
        di_mezzo = bool(parte and parte[2])   # «+2m»: esce la carta di mezzo, non quella scelta
        if scarto is not None:
            a_carta = [f"                _jj = _j + ({scarto})  # la carta da confrontare, nella stessa pila",
                       "                _a_carta = _pila_da[_jj] if 0 <= _jj < len(_pila_da) else None"]
        elif m["a"] in ("fuori_gioco", "sotto(zona)"):
            a_carta = ["                _a_carta = None"]
        else:
            a_carta = ["                _a_carta = _pila_a[-1] if _pila_a else None"]
        lines = [f"    def _mosse_{nome}(self, stato) -> list:",
                 f'        """Mosse legali: {nome} - {m["da"]}({z}) -> {m["a"]}({m["a_zona"]})"""']
        lines += [f"        # DA COMPLETARE: {n}" for n in note]
        lines += ["        mosse = []"] + sorgenti + [
            "        for _i_da, _pila_da, _j in _sorgenti:",
            "            _da_carta = _pila_da[_j]",
        ] + destinazioni + [
            "            for _i_a, _pila_a in _destinazioni:",
        ] + a_carta + [
            f"                if {cond}:",
            f"                    mosse.append(('{nome}', (_i_da, _j), 1, _i_a))",
            "        return mosse", "",
            f"    def _applica_{nome}(self, stato, mossa):",
            "        _, (_i_da, _j), _k, _i_a = mossa",
            f"        _pila_da = {self._accesso_pila(z, '_i_da')}",
        ]
        if genere == "piramide":
            lines += ["        _carte = [_pila_da[_j]]",
                      "        _pila_da[_j] = None  # il posto resta vuoto: si liberano le carte sopra"]
        else:
            lines += ["        _carte = [_pila_da.pop(_j + 1)]  # esce la carta di mezzo tra le due"
                      if di_mezzo else "        _carte = [_pila_da.pop(_j)]"]
            if z in self._zone_coperte():
                lines.append(f"        self.{z}_coperte[_i_da] = min(self.{z}_coperte[_i_da], max(len(_pila_da) - 1, 0))")
        lines += self._genera_posa(m)
        if m["effetto"] == "porta_al_posto" and scarto and genere == "multi":
            # tolta la carta in _j, quelle dopo sono scalate di un posto
            if scarto > 0:
                lines += [f"        # La carta che era {scarto} posti più in là prende il posto di quella uscita",
                          f"        _pila_da.insert(_j, _pila_da.pop(_j + {scarto - 1}))"]
            else:
                lines += [f"        # La carta che era {-scarto} posti prima prende il posto di quella uscita",
                          f"        _pila_da.insert(_j - 1, _pila_da.pop(_j - {-scarto}))"]
        lines += ["        return stato", ""]
        return "\n".join(lines)

    def _genera_metodo_ruota(self, m: dict) -> str:
        """«Mescola» del Crescent: in ogni pila della zona la carta in fondo va in cima.
        Una sola mossa (nome, None, 0, None), al massimo N_ROUND volte."""
        nome = m["nome"].replace("-", "_")
        za = m["a_zona"] or (self._zone_elenco(m["da_zona"]) or ["zona_a"])[0]
        note = []
        if self._genere_zona(za) != "multi":
            note.append(f"ruota richiede una zona a più pile, «{za}» non lo è")
        cond, n3 = self._genera_check_condizione({**m, "condizione": m["condizione"]}, "None", "None")
        note += n3
        lines = [f"    def _mosse_{nome}(self, stato) -> list:",
                 f'        """Mosse legali: {nome} - in ogni pila di {za} la carta in fondo va in cima"""']
        lines += [f"        # DA COMPLETARE: {n}" for n in note]
        lines += [f"        if self._giri_{nome} >= self.N_ROUND or not any(len(_p) > 1 for _p in self.{za}):",
                  "            return []",
                  "        _pila_da = None",
                  f"        if {cond}:" if cond not in ("True", "") else "        if True:",
                  f"            return [('{nome}', None, 0, None)]",
                  "        return []", "",
                  f"    def _applica_{nome}(self, stato, mossa):",
                  f"        for _p in self.{za}:",
                  "            if len(_p) > 1:",
                  "                _p.append(_p.pop(0))  # la carta in fondo va in cima",
                  f"        self._giri_{nome} += 1",
                  "        return stato", ""]
        return "\n".join(lines)

    @staticmethod
    def _righe_ordine_libero(nome: str, z: str, opz: dict, limitata: bool) -> list[str]:
        """Righe che moltiplicano la raccolta per gli ordini in cui si possono prendere le pile."""
        i = "        "
        out = []
        if limitata and opz["ordine_libero"] > 1:
            out.append(f"        if self._giri_{nome} + 1 < {opz['ordine_libero']}:")
            out.append("            return mosse  # ordine fisso")
        giro = "reversed(range(len(self.{z})))" if opz.get("inverso") else "range(len(self.{z}))"
        return out + [
            f"{i}_piene = [_i for _i in {giro.format(z=z)} if self.{z}[_i]]",
            f"{i}if len(_piene) <= 4:",
            f"{i}    _ordini = list(itertools.permutations(_piene))",
            f"{i}else:  # troppi ordini per provarli tutti: si comincia da una pila qualsiasi, nei due versi",
            f"{i}    _ordini = [tuple(_v[_k:] + _v[:_k]) for _v in (_piene, _piene[::-1]) for _k in range(len(_v))]",
            f"{i}mosse = [('{nome}', _o, _m[2], _m[3]) for _m in mosse for _o in _ordini]"]

    def _genera_metodo_tutta(self, m: dict) -> str:
        """
        Mossa di tutte le carte di una o più zone insieme: ricicli (capovolgi), il mazzo
        rimescolato (mescola) o la ridistribuzione nelle pile (ridistribuisci, al massimo
        N_ROUND volte). Le mosse sono (nome, None, n_carte, i_a).
        """
        nome = m["nome"].replace("-", "_")
        zone = self._zone_elenco(m["da_zona"])
        eff, a, za = m["effetto"], m["a"], m["a_zona"]
        if eff == "ruota":
            return self._genera_metodo_ruota(m)
        if eff == "scivola":
            return self._genera_metodo_scivola(m)
        if eff == "semina":
            return self._genera_metodo_semina(m)
        if eff == "cribbage":
            return self._genera_metodo_cribbage(m)
        if eff == "cerca_reale":
            return self._genera_metodo_cerca_reale(m)
        if eff == "esilio" and self._passo_esilio():
            return self._genera_metodo_esilio(m)
        note = []
        raccolta = []
        opz = self._par_raccolta(m.get("param"))
        verso = "reversed(self.{z})" if opz.get("inverso") else "self.{z}"
        for z in zone:
            g = self._genere_zona(z)
            if g == "singola":
                raccolta.append(f"list(self.{z})")
            elif g == "multi" and opz.get("colonne"):
                n = opz["colonne"]
                raccolta.append(f"[_c for _k in range({n}) for _p in self.{z}[_k::{n}] for _c in _p]")
            elif g == "multi":
                raccolta.append(f"[_c for _p in {verso.format(z=z)} for _c in _p]")
            else:
                note.append(f"tutta({z}): serve una pila o una zona a più pile")
        if not zone:
            note.append("indicare in «da zona» le zone da cui prendere le carte")
        ridistr = eff == "ridistribuisci"
        if ridistr:
            if self._genere_zona(za) != "multi":
                note.append(f"ridistribuisci richiede una destinazione a più pile, «{za}» non lo è")
            destinazioni = ["        _destinazioni = [(None, None)]  # una sola mossa: tutte le pile"]
        else:
            destinazioni, n2 = self._genera_destinazioni(m, "        ")
            note += n2
        cond, n3 = self._genera_check_condizione(m)
        note += n3
        limitata = self._giri_limitati(m)
        if limitata:
            cond = f"({cond}) and self._giri_{nome} < self.N_ROUND"
        if ridistr and opz.get("righe") and self._genere_zona(za) == "multi":
            n = opz["righe"]
            return "\n".join([
                f"    def _mosse_{nome}(self, stato) -> list:",
                f'''        """Mosse legali: {nome} - ridistribuisce le carte fuori fila di {za}"""''',
                f"        if self._giri_{nome} >= self.N_ROUND:",
                "            return []",
                f"        return [('{nome}', None, 0, 0)]", "",
                f"    def _applica_{nome}(self, stato, mossa):",
                f"        # Restano le sequenze che partono dal 2 a inizio riga; le altre carte si",
                "        # mescolano e si ridistribuiscono "
                + ("nei posti liberi, con i vuoti a caso." if opz.get("vuoti_a_caso")
                   else "lasciando un vuoto dopo ogni sequenza."),
                f"        _g, _ferme, _carte = self.{za}, [], []",
                f"        for _r in range(0, len(_g), {n}):",
                "            _k = 0",
                f"            while (_k < {n} and _g[_r + _k] and self._rango(_g[_r + _k][-1]) == _k + 2",
                "                   and _g[_r + _k][-1][1] == _g[_r][-1][1]):",
                "                _k += 1",
                "            _ferme.append(_k)",
                f"            for _i in range(_r + _k, _r + {n}):",
                "                _carte += _g[_i]",
                "                _g[_i].clear()",
                "        self._rng.shuffle(_carte)",
                *([f"        _posti = [_riga * {n} + _j for _riga, _k in enumerate(_ferme) for _j in range(_k, {n})]",
                   "        for _i in self._rng.sample(_posti, len(_carte)):  # i vuoti restano a caso",
                   "            _g[_i].append(_carte.pop())"] if opz.get("vuoti_a_caso") else [
                  "        for _riga, _k in enumerate(_ferme):",
                  f"            for _i in range(_riga * {n} + _k + 1, (_riga + 1) * {n}):",
                  "                if _carte:",
                  "                    _g[_i].append(_carte.pop())"]),
                f"        self._giri_{nome} += 1",
                "        return stato", ""])
        libero = (opz.get("ordine_libero") and len(zone) == 1 and not opz.get("colonne")
                  and self._genere_zona(zone[0]) == "multi")
        pila_da = f"self.{zone[0]}" if zone and self._genere_zona(zone[0]) == "singola" else "_carte"
        lines = [f"    def _mosse_{nome}(self, stato) -> list:",
                 f'        """Mosse legali: {nome} - tutte le carte di {", ".join(zone)} -> {a}({za})"""']
        lines += [f"        # DA COMPLETARE: {n}" for n in note]
        lines += [f"        _carte = {' + '.join(raccolta) or '[]'}",
                  "        if not _carte:",
                  "            return []",
                  f"        _pila_da = {pila_da}",
                  "        _da_carta = _carte[-1]",
                  "        mosse = []"] + destinazioni + [
                  "        for _i_a, _pila_a in _destinazioni:",
                  ("            _a_carta = None" if ridistr or a in ("fuori_gioco", "sotto(zona)") else
                   "            _a_carta = _pila_a[-1] if _pila_a else None"),
                  f"            if {cond}:",
                  f"                mosse.append(('{nome}', None, len(_carte), _i_a))",
                  *(self._righe_ordine_libero(nome, zone[0], opz, limitata) if libero else []),
                  "        return mosse", "",
                  f"    def _applica_{nome}(self, stato, mossa):",
                  "        _, _, _k, _i_a = mossa",
                  "        _carte = []"]
        for z in zone:
            g = self._genere_zona(z)
            if g == "singola":
                lines += [f"        _carte += self.{z}", f"        self.{z}.clear()"]
            elif g == "multi":
                if opz.get("colonne"):
                    n = opz["colonne"]
                    lines += [f"        for _k in range({n}):  # colonna per colonna",
                              f"            for _p in self.{z}[_k::{n}]:",
                              "                _carte += _p", "                _p.clear()"]
                    if any(x["effetto"] == "nuova_riga" for x in self._get_mosse_dsl()):
                        lines.append("        self._righe = 0")
                else:
                    pile = verso.format(z=z)
                    if libero:
                        lines.append("        # mossa[1] = l'ordine scelto per raccogliere le pile")
                        pile = f"([self.{z}[_i] for _i in mossa[1]] if mossa[1] else {pile})"
                    lines += [f"        for _p in {pile}:", "            _carte += _p",
                              "            _p.clear()"]
                if z in self._zone_coperte():
                    lines.append(f"        self.{z}_coperte = [0] * len(self.{z})")
                if z in self._zone_scoperte_sotto():
                    lines.append(f"        self.{z}_scoperte_sotto = [0] * len(self.{z})")
        if eff == "capovolgi":
            lines.append("        _carte.reverse()  # si capovolgono: la prima posata torna in cima")
            if any(x["nome"] == m["nome"] for x in self._capovolgi_pozzo()):
                lines += ["        if self.RIMESCOLA:  # «Con rimescolamento»",
                          "            self._rng.shuffle(_carte)  # il nuovo tallone si rimescola"]
        elif eff == "mescola" or (ridistr and not opz.get("ordine")):
            lines.append("        self._rng.shuffle(_carte)")
        if ridistr and opz.get("per"):
            per = opz["per"]
            lines += [f"        for _p in self.{za}:",
                      "            _p.clear()",
                      f"        for _i, _c in enumerate(_carte):  # mazzetti da {per}, dal primo",
                      f"            self.{za}[min(_i // {per}, len(self.{za}) - 1)].append(_c)"]
        elif ridistr:
            lines += [f"        for _p in self.{za}:",
                      "            _p.clear()",
                      "        for _i, _c in enumerate(_carte):  # una carta per pila, a giro",
                      f"            self.{za}[_i % len(self.{za})].append(_c)"]
        else:
            lines += self._genera_posa(m)
        if limitata:
            lines.append(f"        self._giri_{nome} += 1")
        lines += ["        return stato", ""]
        return "\n".join(lines)


    def _genera_condizione_fine(self, f_dict: dict) -> str:
        """Genera l'espressione booleana per una condizione di fine."""
        tipo = f_dict["tipo"]
        zona = f_dict.get("zona", "")
        if tipo == "coincidenza":
            zona = zona.partition(":")[0]    # «banco:3»: il conteggio fa il giro dopo 3 (Un Due Tre)

        def vuota(nome):
            genere = self._genere_zona(nome)
            if genere == "piramide":
                return f"all(_c is None for _r in self.{nome} for _c in _r)"
            return f"not any(self.{nome})" if genere == "multi" else f"not self.{nome}"

        exprs = {
            "zona_vuota":         vuota(zona or "tableau"),
            "tutte_zone_vuote":   "(" + " and ".join(
                vuota(z["nome"]) for z in self._get_tableau_spec()["zone"]
                if z["tipo"] not in ("basi_seme", "contatore", "scarti")
                and not z.get("sistemate")) + ")",
            # Per n_carte_rimaste il campo "zona" contiene il numero di carte
            "n_carte_rimaste":    f"self._carte_rimaste() <= {zona or 0}",
            # Su basi senza seme (zona segnata o partita dagli assi) valgono tutte le sistemate
            "basi_complete":      ("self._carte_rimaste() == 0"
                                   if zona in self._zone_segnate() + self._basi_multi() else
                                   f"all(len(b) == len(self.VALORI) for b in self.{zona}.values())"
                                   if zona else "False"),
            "risultato_zero":     "self._risultato() == 0",
            "nessuna_mossa":      "not mosse_totali",
            "punti_a_zero":       f"self.{zona} <= 0" if zona in self._contatori_punti() else "False",
            "tallone_esaurito":   f"not self.{zona} and not mosse_totali" if zona else "not mosse_totali",
            "quarto_re":          (f"(self.{zona}[self._corrente][-1][0] == 'K' and "
                                   f"self.{zona}_scoperte_sotto[-1] == 3)"
                                   if zona in self._zone_scoperte_sotto() and self._usa_gira_sotto()
                                   else "False"),
            "coincidenza":        (f"(bool(self.{zona}) and self.{zona}[-1][0] == "
                                   f"self.VALORI[(self.{next(iter(self._contatori_mosse()))} - 1) % {self._ciclo_conteggio()}])"
                                   if zona and self._contatori_mosse() else "False"),
        }
        return exprs.get(tipo, "False")

    _EFFETTI_USCITA = ("elimina_coppia", "rimuovi_sequenza", "sostituisce",
                       "cribbage", "cerca_reale", "scambia_re")

    def _usa_passo_scelta(self) -> bool:
        return any("passo:scelta" in str(m.get("param", "")) for m in self._get_mosse_dsl())

    def _zone_segnate(self) -> list[str]:
        """Zone segnate come «sistemate» nella scheda Tavolo."""
        return [z["nome"] for z in self._get_tableau_spec()["zone"] if z.get("sistemate")]

    def _basi_multi(self) -> list[str]:
        """Zone a più pile che partono dagli assi: sono basi, le loro carte sono sistemate."""
        return list(dict.fromkeys(d["zona"] for d in self._get_distrib()
                                  if d["schema"] == "assi" and self._genere_zona(d["zona"]) == "multi"))

    def _usa_gira_sotto(self) -> bool:
        return any(m.get("effetto") == "gira_sotto" for m in self._get_mosse_dsl())

    def _zona_uscite(self) -> str | None:
        """
        Dove vanno le carte che escono dal gioco (eliminazioni, sequenze complete):
        la prima zona «scarti», altrimenti l'attributo interno _uscite. None se
        nessuna regola fa uscire carte.
        """
        scarti = next((z["nome"] for z in self._get_tableau_spec()["zone"]
                       if z["tipo"] == "scarti"), None)
        if scarti:
            return scarti
        if any(m["effetto"] in self._EFFETTI_USCITA or m["a"] == "fuori_gioco"
               or m["da"] in self._SORGENTI_GRUPPO for m in self._get_mosse_dsl()):
            return "_uscite"
        return None

    def _attributi_stato(self) -> tuple[list[str], list[str]]:
        """(attributi che formano la posizione, contatori dei giri del tallone)."""
        attr = [z["nome"] for z in self._get_tableau_spec()["zone"]]
        attr += [f"{z}_coperte" for z in dict.fromkeys(self._zone_coperte())]
        attr += [f"{z}_scoperte_sotto" for z in self._zone_scoperte_sotto()]
        if self._zona_uscite() == "_uscite":
            attr.append("_uscite")
        if self._usa("pescata_intera"):
            attr.append("_ultima_pescata")
        giri = [f"_giri_{m['nome'].replace('-', '_')}" for m in self._get_mosse_dsl()
                if (m["da"] == "tallone" and m["effetto"] in
                    ("ricicla_tallone", "ricicla_tallone_n", "ricicla_illimitato"))
                or self._giri_limitati(m)]
        effetti = {m["effetto"] for m in self._get_mosse_dsl()}
        giri += [a for e, a in (("nuova_riga", "_righe"), ("semina", "_semina"), ("cerca_reale", "_tolte"), ("cerca_reale", "_reale"), ("cerca_reale", "_cercata"),
                                ("scambia_re", "_scambiato"), ("gira_sotto", "_corrente")) if e in effetti]
        return attr, list(dict.fromkeys(giri + self._attributi_vincoli()))

    def _genera_gioca_da_dsl(self) -> str:
        """Genera i metodi delle mosse, gli helper e gioca() dal DSL."""
        mosse    = self._get_mosse_dsl()
        fini     = self._get_fine_dsl()
        vittorie = [f for f in fini if f["esito"] == "vittoria"]
        sconfitte= [f for f in fini if f["esito"] == "sconfitta"]

        lines = [
            "    def _rango(self, carta) -> int:",
            "        # Rango numerico: posizione del valore nel mazzo (Asso = 1, Re = len(VALORI)).",
            "        if carta is None: return 0",
            "        ranghi = self.__dict__.get('_ranghi')",
            "        if ranghi is None:  # tabella calcolata una volta sola: è chiamata molto spesso",
            "            ranghi = self._ranghi = {v: i + 1 for i, v in enumerate(self.VALORI)}",
            ("        return ranghi.get(carta[0], -100)  # il jolly: lontano da ogni altra carta" if self._get_jolly()
             else "        return ranghi.get(carta[0], 0)"),
            "",
            "    def _colore_alterno_e_scende(self, da, a) -> bool:",
            "        # Colori alterni (cuori e quadri rossi) e rango che scende di 1.",
            "        if da is None or a is None: return False",
            "        rossi = {'c', 'q'}",
            "        return (da[1] in rossi) != (a[1] in rossi) and self._rango(da) == self._rango(a) - 1",
            "",
        ]
        lines += self._metodi_girate()
        lines += self._metodi_avventura()
        # Helper da completare a mano: solo se una regola li usa
        if any("esposta_libera" in (m["condizione"], m.get("op") and m.get("condizione2"))
               for m in mosse):
            lines += ["    def _e_esposta(self, carta) -> bool:",
                      "        # DA COMPLETARE: True se la carta non è coperta da altre (piramide, griglia).",
                      "        return True", ""]
        esilio = self._passo_esilio()
        if esilio:
            z, tredicesima, fuori = esilio
            lines += [
                "    def _con_esilio(self, carte) -> None:",
                '        """Una carta per mazzetto a giro; quella col valore del mazzetto va tra le esiliate."""',
                f"        pile = self.{z} + [self.{tredicesima}]",
                "        k = 0",
                "        for c in carte:",
                "            if self._rango(c) == k % len(pile) + 1:",
                f"                self.{fuori}.append(c)  # il mazzetto riceve la carta successiva",
                "            else:",
                "                pile[k % len(pile)].append(c)",
                "                k += 1",
                f"        self.{z}_coperte = [max(len(p) - 1, 0) for p in self.{z}]",
                "",
            ]
        if any(m["effetto"] == "rimuovi_sequenza" for m in mosse):
            lines += ["    def _rimuovi_sequenza(self, pila: list, coperte: int = 0) -> int:",
                      "        # Se la pila finisce con una sequenza completa scoperta (dal Re all'Asso,",
                      "        # stesso seme) la toglie: esce dal gioco. Restituisce le carte tolte.",
                      "        n = len(self.VALORI)",
                      "        if len(pila) - n < coperte or len(pila) < n:",
                      "            return 0",
                      "        coda = pila[-n:]",
                      "        if all(c[1] == coda[0][1] for c in coda) and \\",
                      "                [self._rango(c) for c in coda] == list(range(n, 0, -1)):",
                      "            del pila[-n:]",
                      f"            self.{self._zona_uscite()}.extend(coda)",
                      "            return n",
                      "        return 0", ""]
        if any(m["effetto"] == "libera_sopra" for m in mosse):
            lines += ["    def _libera_sopra_piramide(self, idx):",
                      "        # Nella piramide generata le carte si liberano da sole: il posto tolto",
                      "        # resta None e _libera_piramide() lo vede.",
                      "        pass", ""]
        if any(z["tipo"] == "piramide" for z in self._get_tableau_spec()["zone"]):
            lines += ["    @staticmethod",
                      "    def _libera_piramide(piramide, r, c) -> bool:",
                      "        # Libera: nell'ultima riga, o con i due posti sotto (r+1, c) e (r+1, c+1) vuoti.",
                      "        if r + 1 >= len(piramide):",
                      "            return True",
                      "        sotto = piramide[r + 1]",
                      "        return sotto[c] is None and sotto[c + 1] is None", ""]
        if any(z["tipo"] == "tripeaks" for z in self._get_tableau_spec()["zone"]):
            lines += ["    @staticmethod",
                      "    def _libera_piramide(piramide, r, c) -> bool:",
                      "        # TriPeaks: la carta (r, c) è libera se i due posti della fila sotto che la coprono",
                      "        # sono vuoti; l'ultima fila (la base) è sempre libera.",
                      "        file = len(piramide)",
                      "        if r + 1 >= file:",
                      "            return True",
                      "        picco, k = divmod(c, r + 1)",
                      "        a = picco * (r + 2) + k if r + 2 < file else picco * (file - 1) + k",
                      "        return piramide[r + 1][a] is None and piramide[r + 1][a + 1] is None", ""]
        if self._usa("superata_stesso_seme"):
            lines += ["    def _rango_alto(self, carta) -> int:",
                      "        # Rango con l'Asso più alto del Re.",
                      "        r = self._rango(carta)",
                      "        return len(self.VALORI) + 1 if r == 1 else r",
                      "",
                      "    def _superata(self, carta, pila, zona) -> bool:",
                      "        # Un'altra carta libera della zona ha lo stesso seme e valore più alto.",
                      "        return any(p and p is not pila and p[-1][1] == carta[1]",
                      "                   and self._rango_alto(p[-1]) > self._rango_alto(carta) for p in zona)", ""]
        if self._usa("colore_alterno_scende_circolare"):
            lines += ["    def _colore_alterno_circolare(self, da, a) -> bool:",
                      "        # Colori alterni e rango che scende di 1; l'Asso va sul Re.",
                      "        if da is None or a is None: return False",
                      "        rossi = {'c', 'q'}",
                      "        n = len(self.VALORI)",
                      "        return (da[1] in rossi) != (a[1] in rossi) and \\",
                      "            self._rango(da) == (self._rango(a) - 2) % n + 1", ""]
        if any(m["a"] == "posto_della_carta(zona)" for m in mosse) or \
                any(d["schema"] == "al_posto" for d in self._get_distrib()) or \
                re.match(r"\s*(coperte_o_)?fuori_posto\(", self._get_risultato()):
            lines += ["    def _posto_della_carta(self, carta, n_pile):",
                      "        # Pila che spetta alla carta: con una pila per seme e valore i semi sono in",
                      "        # fila (pile 0..k-1 il primo seme…); altrimenti la pila i è del valore i+1.",
                      f"        r = self._rango(carta) - {self._primo_posto()}",
                      *(["        if r < 0:", "            return None"]
                        if self._primo_posto() != 1 or self._get_jolly() else []),
                      "        if n_pile >= len(self.SEMI) * (len(self.VALORI) - 1):",
                      "            k = n_pile // len(self.SEMI)",
                      "            return self.SEMI.index(carta[1]) * k + r if r < k else None",
                      "        return r if r < n_pile else None", ""]
        if self._zona_pensata() != "_pensata":
            zp = self._zona_pensata()
            sistemate = [z["nome"] for z in self._get_tableau_spec()["zone"]
                         if z["tipo"] in ("scarti", "basi_seme") or z.get("sistemate")]
            lines += ["    def _pensa(self):",
                      "        # Pensa a caso una carta tra quelle del mazzo non ancora sistemate.",
                      "        fuori = set()"]
            for z in sistemate:
                lines.append(f"        fuori.update(self.{z})" if self._genere_zona(z) == "singola"
                             else f"        fuori.update(_c for _p in self.{z}.values() for _c in _p)")
            if self._zona_uscite() == "_uscite":
                lines.append("        fuori.update(self._uscite)")
            lines += ["        possibili = [c for c in self._mazzo_orig if c not in fuori]",
                      f"        self.{zp} = self._rng.choice(possibili) if possibili else None", ""]

        talloni = {m["nome"].replace("-", "_"): m["da_zona"] for m in mosse}
        filtrate = set()
        for m in mosse:
            lines.append(self._genera_metodo_mossa(m))
            nome = m["nome"].replace("-", "_")
            filtro = dsl_vincoli.filtro(nome, m, self._vincoli(m), self._genere_zona, talloni,
                                        lambda z: self._zone_per_nome().get(z, {}).get("n", 0))
            if filtro:
                lines += filtro
                filtrate.add(nome)

        nomi_m = [m["nome"].replace("-", "_") for m in mosse]
        elenco = []
        ordinarie, vincolate = None, []     # per il vincolo «in_tondo»
        aperte = False      # obbligatorie «in_alternativa» in attesa della regola seguente
        chiusura = ["        if _obbligate:  # mossa obbligatoria: se si può, è l'unica",
                    "            return _obbligate"]
        for m, nm in zip(mosse, nomi_m):
            chiama = f"self._mosse_{nm}(stato)"
            if nm in filtrate:
                chiama = f"self._ammesse_{nm}({chiama})"
            dopo_le_altre = "nessuna_altra_mossa" in (m["condizione"], m.get("op") and m.get("condizione2"))
            if dopo_le_altre and "in_tondo" in self._vincoli(m):
                if ordinarie is None:       # le regole fin qui stanno in _mosse_ordinarie
                    ordinarie, elenco = elenco, []
                vincolate.append((chiama, "in_alternativa" in self._vincoli(m)))
            elif dopo_le_altre:
                elenco += ["        if not mosse:  # solo se le regole precedenti non hanno mosse",
                           f"            mosse += {chiama}"]
            elif m["effetto"] == "obbligatoria" or "unica" in self._vincoli(m):
                elenco.append(f"        _obbligate += {chiama}  # a scelta" if aperte
                              else f"        _obbligate = {chiama}")
                aperte = "in_alternativa" in self._vincoli(m)
                if not aperte:
                    elenco += chiusura
            else:
                elenco.append(f"        mosse += {chiama}")
        if aperte:
            elenco += chiusura
        contatori = self._contatori_mosse()
        applica = []
        for m, nm in zip(mosse, nomi_m):
            applica += [f"        {'if' if not applica else 'elif'} tipo == '{nm}':",
                        f"            stato = self._applica_{nm}(stato, mossa)"]
            applica += self._dopo_mossa(m)
            for c, r in contatori.items():
                if r != nm:
                    continue
                if m["da"] == "tallone" and m["effetto"].startswith("ricicla"):
                    applica += ["            if mossa[1] != 'ricicla':  # il riciclo non è una carta girata",
                                f"                self.{c} += 1  # contatore mosse({nm})"]
                else:
                    applica.append(f"            self.{c} += 1  # contatore mosse({nm})")
            for c, r in self._contatori_mosse("ribaltamenti").items():
                if r != nm or not self._regola_ribalta(m):
                    continue
                if m["effetto"] in ("mescola", "ridistribuisci"):
                    applica.append(f"            self.{c} += 1  # contatore ribaltamenti({nm})")
                else:
                    applica += ["            if mossa[1] == 'ricicla':  # il pozzo si ribalta",
                                f"                self.{c} += 1  # contatore ribaltamenti({nm})"]
        applica += ["        " + r for r in self._aggiorna_uscite()]
        applica += [f"        self._scopri_{z}()" for z in self._zone_alternate()]
        if "_conosciute" in self._attributi_vincoli():
            sotto = next(m["a_zona"] for m in mosse if self._sotto_al_tallone(m))
            applica.append(f"        self._conosciute = min(self._conosciute, len(self.{sotto}))")
        if self._zona_pensata() != "_pensata":
            applica.append("        self._pensa()  # dopo ogni mossa si pensa una carta nuova")
        if self._ha_casuali():
            ricicli = tuple(dict.fromkeys(m["nome"].replace("-", "_") for m in self._ricicli_pozzo()))
            capovolti = tuple(dict.fromkeys(m["nome"].replace("-", "_") for m in self._capovolgi_pozzo()))
            lines += [
                "    def _casuale(self, mossa) -> bool:",
                '        """La mossa ha un esito a caso (il look-ahead e i motori non la esplorano):',
                '        le regole che mescolano e, con «Con rimescolamento», il ribaltamento del pozzo."""',
                "        if not (isinstance(mossa, tuple) and mossa):",
                "            return False",
                "        return " + " or ".join(
                    ([f"mossa[0] in {tuple(self._regole_casuali())!r}"] if self._regole_casuali() else [])
                    + ([f"(self.RIMESCOLA and mossa[0] in {ricicli!r} and mossa[1] == 'ricicla')"]
                       if ricicli else [])
                    + ([f"(self.RIMESCOLA and mossa[0] in {capovolti!r})"] if capovolti else [])),
                "",
            ]
        if ordinarie is not None:
            lines += self._genera_in_tondo(ordinarie)
            # il controllo costa: si fa solo se c'è una mossa vincolata da sbloccare
            elenco = ["        mosse = self._mosse_ordinarie(stato)",
                      f"        _dopo = {vincolate[0][0]}",
                      *[r for (_, scelta), (c, _) in zip(vincolate, vincolate[1:])
                        for r in ([f"        _dopo += {c}  # a scelta"] if scelta else
                                  ["        if not _dopo:", f"            _dopo = {c}"])],
                      "        if _dopo and (not mosse or self._solo_in_tondo(mosse)):",
                      "            mosse += _dopo", *elenco]
        lines += [
            "    def _mosse_da_stato(self, stato) -> list:",
            "        # Tutte le mosse legali, nell'ordine delle regole: è l'ordine di priorità.",
            *([f"        if self.{self._punti_vita()} <= 0:", "            return []  # la partita è persa"]
              if self._punti_vita() else []),
            *([] if ordinarie is not None else ["        mosse = []"]),
        ] + elenco + [
            "        return mosse", "",
            "    def _applica_mossa(self, stato, mossa):",
            "        # Esegue la mossa con il metodo della sua regola.",
            "        tipo = mossa[0]",
        ] + applica + [
            "        return stato", "",
        ]

        # Salvataggio della posizione: serve a non ripetere posizioni già viste
        # e al look-ahead. Copie scritte per tipo di zona: molto più veloci di deepcopy.
        attr, giri = self._attributi_stato()
        zone = self._zone_per_nome()

        def copia(a: str, espr: str) -> str:
            genere = self._genere_zona(a) if a in zone else ""
            if genere in ("multi", "piramide"):
                return f"[list(_p) for _p in {espr}]"
            if genere == "basi":
                return f"{{_s: list(_p) for _s, _p in {espr}.items()}}"
            if a in giri or a == "_ultima_pescata" or (
                    a in zone and zone[a]["tipo"] in ("contatore", "slot_singolo", "carta_pensata")):
                return espr
            if a.endswith(("_coperte", "_scoperte_sotto")) or a == "_uscite" or (a in zone and zone[a]["tipo"] in ("pila", "pila_coperta", "circolare", "scarti")):
                return f"list({espr})"
            return f"copy.deepcopy({espr})"

        def chiave(a: str) -> str:
            genere = self._genere_zona(a) if a in zone else ""
            if genere in ("multi", "piramide"):
                return f"tuple(map(tuple, self.{a}))"
            if a == "_ultima_pescata" or (a in zone and zone[a]["tipo"] == "carta_pensata"):
                return f"self.{a}"
            if genere == "basi":
                return f"tuple(tuple(_p) for _p in self.{a}.values())"
            if a.endswith(("_coperte", "_scoperte_sotto")) or a == "_uscite" or (a in zone and zone[a]["tipo"] in ("pila", "pila_coperta", "circolare", "scarti")):
                return f"tuple(self.{a})"
            if a in zone and zone[a]["tipo"] in ("contatore", "slot_singolo"):
                return f"self.{a}"
            return f"repr(self.{a})"

        lines += ["    def _salva(self) -> dict:",
                  '        """Copia della posizione, per provare una mossa e tornare indietro."""',
                  "        return {"]
        lines += [f"            {a!r}: {copia(a, f'self.{a}')}," for a in attr + giri]
        # Lo stato del generatore casuale fa parte della posizione: provare una mossa
        # (mescola, ridistribuisci, carta pensata) e tornare indietro non deve cambiare
        # le carte che usciranno davvero.
        con_rng = self._serve_rng()
        if con_rng:
            lines += ["            '_rng': self._rng.getstate(),"]
        lines += ["        }", "",
                  "    def _ripristina(self, salvato: dict):"]
        lines += [f"        self.{a} = {copia(a, f'salvato[{a!r}]')}" for a in attr + giri]
        if con_rng:
            lines += ["        self._rng.setstate(salvato['_rng'])"]
        if not (attr + giri) and not con_rng:
            lines += ["        pass"]
        # Coi punti vita contano anche gli usi delle regole; gli scarti no: sono le altre carte
        in_chiave = self._NELLA_CHIAVE + (("_usi_",) if self._punti_vita() else ())
        attr_chiave = [a for a in attr if not (self._punti_vita() and zone.get(a, {}).get("tipo") == "scarti")]
        lines += ["",
                  "    def _chiave_posizione(self) -> tuple:",
                  '        """Identifica la posizione (senza i contatori dei giri del tallone)."""',
                  "        return (" + " ".join([f"{chiave(a)}," for a in attr_chiave]
                                                + [f"self.{a}," for a in giri if a.startswith(in_chiave)])
                  + ")", ""]

        vit_expr = " or ".join(self._genera_condizione_fine(f) for f in vittorie) or "False"
        sco_expr = " or ".join(self._genera_condizione_fine(f) for f in sconfitte) or "False"

        # Sistemate: le carte nelle basi e quelle uscite dal gioco (scarti, eliminate)
        sistemate = [f"sum(len(p) for p in self.{z['nome']}.values())"
                     for z in self._get_tableau_spec()["zone"] if z["tipo"] == "basi_seme"]
        sistemate += [f"len(self.{z['nome']})"
                      for z in self._get_tableau_spec()["zone"] if z["tipo"] == "scarti"]
        # Basi a più pile (zone che partono dagli assi, es. le 8 basi della Stella):
        # gli assi aggiunti a un mazzo che non li ha non sono carte del mazzo
        basi_multi = self._basi_multi()
        sistemate += [f"sum(len(p) for p in self.{z})" for z in basi_multi]
        sistemate += [f"len(self.{z})" if self._genere_zona(z) == "singola"
                      else f"sum(len(p) for p in self.{z})"
                      for z in self._zone_segnate() if z not in basi_multi]
        if basi_multi:
            sistemate.append("- self._assi_aggiunti")
        if self._zona_uscite() == "_uscite":
            sistemate.append("len(self._uscite)")
        if sistemate:
            rimaste = [f"        return len(self._mazzo_orig) - ({' + '.join(sistemate).replace('+ -', '-')})"]
        elif not self._get_risultato().startswith("carte_rimaste"):
            rimaste = ["        return self._risultato()  # nessuna zona di carte sistemate: vale il risultato"]
        else:
            rimaste = ["        # DA COMPLETARE: contare le carte non ancora sistemate (nessuna zona",
                       "        # basi_seme o scarti, e nessuna regola che elimini carte).",
                       "        return len(self._mazzo_orig)"]
        if self._get_risultato().startswith("fuori_serie"):
            coperte = {z: f"self.{z}_coperte" for z in self._zone_coperte()}
            arg = [z.partition(":")[0] for z in
                   self._zone_elenco(self._get_risultato().partition("(")[2].split(")")[0])]
            sale = ":sale" in self._get_risultato()
            vincolo, prova = next((v for k, v in _SERIE.items()
                                   if k and k != "sale" and f":{k}" in self._get_risultato()), _SERIE[""])
            salta = " + ".join(coperte.get(z, f"[0] * len(self.{z})") for z in arg)
            lines += [
                "    def _fuori_serie(self, pile) -> int:",
                '        """Carte fuori dalle serie che cominciano dall\'Asso in fondo alla pila e salgono',
                '        nello stesso seme: 0 solo quando sono tutte complete, fino al Re."""',
                "        fuori = 0",
                f"        for p, inizio in zip(pile, {salta}):",
                "            n = 0",
                "            while not inizio and n < len(p) and p[n][1] == p[0][1] and self._rango(p[n]) == n + 1:",
                "                n += 1",
                "            fuori += len(p) - n",
                "        return fuori",
                "",
            ] if sale else [
                "    def _fuori_serie(self, pile) -> int:",
                f'        """Carte fuori da una serie completa Re→Asso scoperta e {vincolo}."""',
                f"        coperte, n, fuori = {salta}, len(self.VALORI), 0",
                "        for p, inizio in zip(pile, coperte):",
                "            i = inizio",
                "            while i < len(p):",
                "                s = p[i:i + n]",
                f"                if len(s) == n and all({prova}self._rango(c) == n - j",
                "                                       for j, c in enumerate(s)):",
                "                    i += n",
                "                else:",
                "                    i, fuori = i + 1, fuori + 1",
                "            fuori += inizio",
                "        return fuori",
                "",
            ]
        risultato = self._get_risultato()
        if self._righe_del_seme():
            z, valori = self._righe_del_seme()
            n = len(valori)
            lines += [
                "    def _a_posto(self, i) -> bool:",
                f'        """La carta in cima alla pila i di {z} è nella colonna del suo valore e nella riga',
                '        del suo seme (il seme di ogni riga si sceglie giocando)."""',
                f"        p = self.{z}[i]",
                f"        return bool(p) and p[-1][0] == {valori!r}[i % {n}] and p[-1][1] == self._semi_riga[i // {n}]",
                "",
                "    def _suo_posto(self, c, i) -> bool:",
                '        """La pila i è nella colonna del valore di c, in una riga del suo seme o che può prenderlo."""',
                f"        r, k = divmod(i, {n})",
                f"        return {valori!r}[k] == c[0] and (self._semi_riga[r] == c[1] or",
                "                                       not self._semi_riga[r] and c[1] not in self._semi_riga)",
                "",
                "    def _fuori_riga(self) -> int:",
                f'        """Posti di {z} senza la loro carta, con i semi migliori per le righe ancora libere."""',
                f"        giuste = [{{s: sum(bool(p) and p[-1] == (v, s) for p, v in zip(self.{z}[r * {n}:(r + 1) * {n}], {valori!r}))",
                "                   for s in self.SEMI} for r in range(len(self._semi_riga))]",
                f"        return len(self.{z}) - max(sum(g[s] for g, s in zip(giuste, semi))",
                "                                      for semi in itertools.permutations(self.SEMI, len(giuste))",
                "                                      if all(not f or f == s for f, s in zip(self._semi_riga, semi)))",
                "",
            ]
        if risultato.startswith("fuori_torre"):
            lines += [
                "    def _fuori_torre(self, pile) -> int:",
                '        """Carte fuori dalla torre più alta: dal valore massimo in giù."""',
                "        massimo = max(map(self._rango, self._mazzo_orig))",
                "        alta = 0",
                "        for p in pile:",
                "            if p and self._rango(p[0]) == massimo:",
                "                k = 1",
                "                while k < len(p) and self._rango(p[k]) < self._rango(p[k - 1]):",
                "                    k += 1",
                "                alta = max(alta, k)",
                "        return len(self._mazzo_orig) - alta",
                "",
            ]
        if risultato.startswith("punti_"):
            lines += [
                "    def _linee(self, griglia) -> list:",
                '        """Carte di ogni riga e di ogni colonna della griglia quadrata."""',
                "        n = round(len(griglia) ** 0.5)",
                "        posti = [range(r * n, r * n + n) for r in range(n)] + [range(c, n * n, n) for c in range(n)]",
            ] + ([
                "        posti += [range(0, n * n, n + 1), range(n - 1, n * n - 1, n - 1)]  # le due diagonali",
            ] if re.search(r"punti_poker\([^)]*:\d+d\b", risultato) else []) + [
                "        return [[griglia[i][-1] for i in linea if griglia[i]] for linea in posti]",
                "",
            ]
        if risultato.startswith("punti_poker"):
            lines += [
                "    def _punti_poker(self, griglia) -> int:",
                '        """Punti americani delle mani di poker di righe e colonne (l\'Asso chiude anche le scale)."""',
                "        totale = 0",
                "        for mano in self._linee(griglia):",
                "            quante = sorted((sum(c[0] == v for c in mano) for v in {c[0] for c in mano}), reverse=True)",
                "            ranghi = sorted(self._rango(c) for c in mano)",
                "            colore = len(mano) == 5 and len({c[1] for c in mano}) == 1",
                "            reale = ranghi == [1, 10, 11, 12, 13]",
                "            scala = len(mano) == 5 and len(set(ranghi)) == 5 and (ranghi[4] - ranghi[0] == 4 or reale)",
                "            if scala and colore:",
                "                totale += 100 if reale else 75",
                "            elif quante[:1] == [4]:",
                "                totale += 50",
                "            elif quante[:2] == [3, 2]:",
                "                totale += 25",
                "            elif colore:",
                "                totale += 20",
                "            elif scala:",
                "                totale += 15",
                "            elif quante[:1] == [3]:",
                "                totale += 10",
                "            elif quante[:2] == [2, 2]:",
                "                totale += 5",
                "            elif quante[:1] == [2]:",
                "                totale += 2",
                "        return totale",
                "",
            ]
        if risultato.startswith("punti_cribbage"):
            lines += [
                "    def _punti_cribbage(self, griglia, starter) -> int:",
                '        """Punti del cribbage di righe e colonne, ciascuna con lo starter."""',
                "        extra = list(starter[-1:])",
                "        totale = 2 if extra and self._rango(extra[0]) == 11 else 0",
                "        for linea in self._linee(griglia):",
                "            mano = linea + extra",
                "            valori = [min(self._rango(c), 10) for c in mano]",
                "            for k in range(2, len(mano) + 1):",
                "                totale += 2 * sum(sum(g) == 15 for g in itertools.combinations(valori, k))",
                "            totale += 2 * sum(a[0] == b[0] for a, b in itertools.combinations(mano, 2))",
                "            ranghi = [self._rango(c) for c in mano]",
                "            for k in range(len(mano), 2, -1):  # solo le scale più lunghe",
                "                scale = sum(sorted(g) == list(range(min(g), min(g) + k))",
                "                            for g in itertools.combinations(ranghi, k))",
                "                if scale:",
                "                    totale += k * scale",
                "                    break",
                "            if len(linea) == 4 and len({c[1] for c in linea}) == 1:",
                "                totale += 5 if extra and extra[0][1] == linea[0][1] else 4",
                "            totale += sum(1 for c in linea if extra and self._rango(c) == 11 and c[1] == extra[0][1])",
                "        return totale",
                "",
            ]
        if self._get_risultato().startswith("fuori_fila"):
            lines += [
                "    def _fuori_fila(self, griglia, n) -> int:",
                '        """Carte non in fila (stesso seme, dal 2 in poi) all\'inizio della loro riga."""',
                "        a_posto = 0",
                "        for r in range(0, len(griglia), n):",
                "            k = 0",
                "            while (k < n and griglia[r + k] and self._rango(griglia[r + k][-1]) == k + 2",
                "                   and griglia[r + k][-1][1] == griglia[r][-1][1]):",
                "                k += 1",
                "            a_posto += k",
                "        return len(self._mazzo_orig) - len(self.SEMI) - a_posto",
                "",
            ]
        if self._get_risultato().startswith("fuori_labirinto"):
            lines += [
                "    def _fuori_labirinto(self, griglia) -> int:",
                '        """Carte non in serie Asso→Donna, seme per seme, nell\'ordine di lettura."""',
                "        carte, serie = [p[-1] for p in griglia if p], len(self.VALORI) - 1",
                "        a_posto = sum(1 for i, c in enumerate(carte)",
                "                      if (self._rango(c) == 1 and (i == 0 or self._rango(carte[i - 1]) == serie))",
                "                      or (i and c[1] == carte[i - 1][1]",
                "                          and self._rango(c) == self._rango(carte[i - 1]) + 1))",
                "        return (len(self._mazzo_orig) - len(self.SEMI) - a_posto",
                "                + (not griglia[0]) + (not griglia[-1]))",
                "",
            ]
        lines += [
            "    def _carte_rimaste(self) -> int:",
            '        """Carte non ancora sistemate (0 = tutte sistemate)."""',
        ] + rimaste + [""]
        lines += [
            "    def _risultato(self) -> int:",
            f'        """Risultato della partita, 0 = vittoria: {self._get_risultato()}."""',
            f"        return {self._espr_risultato()}" + (
                f" + (self.{self._punti_vita()} <= 0)  # chi perde conta anche la carta che lo ha battuto"
                if self._punti_vita() else ""),
            "",
            "    def _esito(self, mosse_totali) -> str | None:",
            '        """None se la partita continua; finita (una condizione di fine, o nessuna',
            "        mossa) è «vittoria» con risultato 0, come in gioca(), se no «sconfitta».",
            '        mosse_totali = le mosse legali, per «nessuna mossa»."""',
            f"        if not ({vit_expr}) and not ({sco_expr}) and mosse_totali:",
            "            return None",
            "        return 'vittoria' if self._risultato() == 0 else 'sconfitta'",
            ""]

        lookahead = self._bt_corrente()["id"] == "lookahead_regole"
        frammento = [r for r in self._bt_corrente()["gioca_frammento"].splitlines() if r.strip()]
        guida_bt = (["            # Modello BT scelto - per usarlo al posto della scelta qui sotto:"]
                    + ["            # " + r.strip().lstrip("# ") for r in frammento]
                    if self._bt_corrente()["id"] not in ("nessuno", "lookahead_regole") else [])

        if lookahead:
            coperte = [f"sum(self.{z}_coperte)" for z in dict.fromkeys(self._zone_coperte())]
            punteggio = "-100 * self._risultato()" + "".join(f" - 10 * {c}" for c in coperte)
            talloni = [n for n, z in self._zone_per_nome().items() if z["tipo"] == "pila_coperta"]
            # Regola di costruzione: mosse tra pile della stessa zona a più pile con una
            # condizione «scende…». Le carte già in ordine valgono un po' nel punteggio,
            # così il look-ahead preferisce costruire sequenze piuttosto che pescare.
            costruzioni = {}
            for m in self._get_mosse_dsl():
                z = m["a_zona"]
                if (z and z == m["da_zona"] and self._genere_zona(z) == "multi"
                        and m["condizione"] in self._COND_COSTRUZIONE and z not in costruzioni):
                    # Contano le coppie che si possono spostare insieme (Spider 2 e 4 semi:
                    # solo quelle dello stesso seme; contare anche le altre fa giocare peggio)
                    cond = self._COND_ORDINE_SEQUENZA.get(m["condizione"], m["condizione"])
                    costruzioni[z] = self._espr_condizione(cond, m["param"], "_su", "_sotto")
            ordine = []
            for z, espr in costruzioni.items():
                prima = f"max(c, 0) + 1" if z in self._zone_coperte() else "1"
                pile = f"zip(self.{z}, self.{z}_coperte)" if z in self._zone_coperte() else f"((p, 0) for p in self.{z})"
                ordine += [
                    f"        for p, c in {pile}:",
                    f"            for i in range({prima}, len(p)):",
                    "                _sotto, _su = p[i - 1], p[i]",
                    f"                if {espr}:",
                    "                    n += 1",
                ]
            if ordine:
                punteggio += " + 2 * self._ordine()"
            # Se si pesca solo senza pile vuote, da fermi si riempiono le pile vuote
            vuote_zone = self._riempi_per_pescare()
            pile_vuote = " + ".join(f"sum(not p for p in self.{z})" for z in vuote_zone)
            tallone = " + ".join(f"len(self.{n})" for n in talloni) or "0"
            vita = self._punti_vita()
            lines += self._righe_punteggio_vita() if vita else [
                "    def _punteggio(self) -> int:",
                '        """Valutazione della posizione per il look-ahead: più alta è meglio.',
                "        Conta soprattutto le carte sistemate" + (", poi le carte coperte." if coperte else "."),
                '        Si può raffinare (es. colonne vuote, carte libere nel tallone)."""',
                f"        return {punteggio}",
                "",
            ]
            lines += ([
                "    def _pile_vuote(self) -> int:",
                '        """Pile vuote che impediscono di distribuire dal tallone."""',
                f"        return {pile_vuote}",
                "",
            ] if pile_vuote else []) + ([
                "    def _ordine(self) -> int:",
                '        """Coppie di carte scoperte già in ordine secondo la regola di costruzione."""',
                "        n = 0",
            ] + ordine + [
                "        return n",
                "",
            ] if ordine else []) + [
                "    def _carte_tallone(self) -> int:",
                '        """Carte ancora nei talloni coperti: se cambiano, la partita è andata avanti."""',
                f"        return max(0, {tallone} - self._conosciute)" if "_conosciute" in giri else
                f"        return {tallone}",
                "",
                "    def _valuta(self, profondita: int, viste: set, memo: dict) -> int:",
                '        """Miglior punteggio raggiungibile da qui in al più `profondita` mosse."""',
                "        chiave = (self._chiave_posizione(), profondita)",
                "        if chiave in memo:",
                "            return memo[chiave]",
            ] + ([
                "        mosse = self._mosse_da_stato(None) if profondita > 0 else []",
                "        # una mossa va fatta per forza: vale la posizione a cui si arriva, non quella di ora",
                "        migliore = float('-inf') if mosse else self._punteggio()",
                "        if mosse:",
                "            salvato = self._salva()",
                "            for mossa in mosse:",
            ] if vita else [
                "        migliore = self._punteggio()",
                "        if profondita > 0 and self._risultato() > 0:",
                "            salvato = self._salva()",
                "            for mossa in self._mosse_da_stato(None):",
            ]) + ([
                "                if self._casuale(mossa):",
                "                    continue  # mossa a caso: il look-ahead non la esplora",
            ] if self._ha_casuali() else []) + [
                "                self._applica_mossa(None, mossa)",
                "                k = self._chiave_posizione()",
                "                if k not in viste:",
                "                    viste.add(k)",
                "                    migliore = max(migliore, self._valuta(profondita - 1, viste, memo))",
                "                    viste.discard(k)",
                "                self._ripristina(salvato)",
                *(["        if migliore == float('-inf'):  # solo mosse a caso o già viste",
                   "            migliore = self._punteggio()"] if vita else []),
                "        memo[chiave] = migliore",
                "        return migliore",
                "",
                "    def _piu_vicina(self, mosse: list, valore: int, viste: set, memo: dict):",
                '        """Tra mosse che valgono `valore`, quella che lo raggiunge in meno mosse',
                "        (a parità la prima). Senza, un miglioramento che resta a portata qualunque",
                '        cosa si faccia viene rimandato per sempre: vince sempre la prima mossa."""',
                "        salvato = self._salva()",
                "        scelta, distanza = mosse[0], None",
                "        for mossa in mosse:",
            ] + ([
                "            if self._casuale(mossa):",
                "                continue  # mossa a caso: il suo esito non si conosce prima",
            ] if self._ha_casuali() else []) + [
                "            self._applica_mossa(None, mossa)",
                "            chiave = self._chiave_posizione()",
                "            viste.add(chiave)",
                "            d = next((d for d in range(self.LOOKAHEAD)",
                "                      if self._valuta(d, viste, memo) >= valore), self.LOOKAHEAD)",
                "            viste.discard(chiave)",
                "            self._ripristina(salvato)",
                "            if distanza is None or d < distanza:",
                "                scelta, distanza = mossa, d",
                "        return scelta",
                "",
            ]
            riempi = pile_vuote != ""
            scelta_righe = [
                "            # Scelta con look-ahead: per ogni mossa che porta a una posizione",
                "            # mai vista, il miglior punteggio raggiungibile in LOOKAHEAD mosse.",
                "            # A parità vince la prima nell'ordine delle regole. Se nessuna",
                "            # mossa porta a una posizione nuova la partita è bloccata.",
                "            # Da PESCA_DOPO mosse senza un nuovo record: se una mossa supera il",
                "            # record ci si va per la strada più corta; se si è fermi si pesca dal",
                "            # tallone (se si può) invece di spostare carte a vuoto.",
                "            # Dopo STALLO mosse senza record la partita è bloccata.",
                "            scelta, valore, pesca = None, None, None",
                "            pari = []  # le mosse che valgono quanto la migliore",
                "            attuale, tallone = self._punteggio(), self._carte_tallone()",
            ] + ([
                "            # Per pescare non ci devono essere pile vuote: se no, si riempiono.",
                "            vuote, riempie = self._pile_vuote(), None",
                "            riempiendo = riempiendo if vuote else False",
            ] if riempi else []) + [
                "            salvato = self._salva()",
                "            for mossa in mosse_totali:",
                "                stato = self._applica_mossa(stato, mossa)",
                "                chiave = self._chiave_posizione()",
                "                if chiave not in viste:",
                "                    if pesca is None and self._carte_tallone() != tallone:",
                "                        pesca = mossa",
            ] + ([
                "                    if riempie is None and self._pile_vuote() < vuote:",
                "                        riempie = mossa",
            ] if riempi else []) + [
                "                    viste.add(chiave)",
            ] + ([
                "                    # l'esito di una mossa a caso non si conosce prima: vale",
                "                    # la posizione di partenza (il look-ahead non la esplora)",
                "                    if self._casuale(mossa):",
                "                        v = attuale",
                "                    else:",
                "                        v = self._valuta(self.LOOKAHEAD - 1, viste, memo)",
            ] if self._ha_casuali() else [
                "                    v = self._valuta(self.LOOKAHEAD - 1, viste, memo)",
            ]) + [
                "                    viste.discard(chiave)",
                "                    if valore is None or v > valore:",
                "                        scelta, valore, pari = mossa, v, []",
                "                    if v == valore:",
                "                        pari.append(mossa)",
                "                self._ripristina(salvato)",
                "            if scelta is None:",
                "                break  # nessuna mossa utile: partita bloccata",
                "            # fermo: nessuna mossa migliora la posizione o, dopo GIRO_A_VUOTO mosse,",
                "            # nessuna supera il record (si gira tra posizioni che non portano avanti)",
                "            fermo = stallo >= self.PESCA_DOPO and (valore <= attuale or",
                "                                                   (stallo >= self.GIRO_A_VUOTO and valore <= record))",
                "            if stallo >= self.PESCA_DOPO and valore > record and len(pari) > 1:",
                "                scelta = self._piu_vicina(pari, valore, viste, memo)",
            ] + ([
                "            # Una volta cominciato, si riempiono tutte le pile vuote e poi si pesca:",
                "            # altrimenti la mossa dopo svuoterebbe di nuovo la pila appena riempita.",
                "            if riempiendo and pesca is not None:",
                "                scelta, riempiendo = pesca, False",
                "            elif fermo and pesca is not None:",
                "                scelta = pesca",
                "            elif (valore <= attuale or riempiendo or fermo) and riempie is not None and tallone:",
                "                scelta, riempiendo = riempie, True",
                "            else:",
                "                riempiendo = False",
            ] if riempi else [
                "            if fermo and pesca is not None:",
                "                scelta = pesca",
            ]) + [
                "            stato = self._applica_mossa(stato, scelta)",
                "            viste.add(self._chiave_posizione())",
                "            if self._punteggio() > record:",
                "                record, stallo = self._punteggio(), 0",
                "            else:",
                "                stallo += 1",
                "                if stallo >= self.STALLO:",
                "                    break  # si gira a vuoto: partita bloccata",
            ]
        else:
            scelta_righe = [
                "            # Scelta: la prima mossa, in ordine di priorità, che porta a una",
                "            # posizione mai vista. Così la partita non gira a vuoto: un giro del",
                "            # tallone senza progressi riporta a una posizione già vista e finisce.",
            ] + guida_bt + [
                "            scelta = None",
                "            salvato = self._salva()",
                "            for mossa in mosse_totali:",
                "                stato = self._applica_mossa(stato, mossa)",
                "                chiave = self._chiave_posizione()",
                "                if chiave not in viste:",
                "                    viste.add(chiave)",
                "                    scelta = mossa",
                "                    break",
                "                self._ripristina(salvato)",
                "            if scelta is None:",
                "                break  # nessuna mossa utile: partita bloccata",
            ]

        lines += [
            "    def gioca(self, stop_check=None, callback_snapshot=None):",
            '        """Esegue una partita ed emette uno snapshot per ogni mossa."""',
            "        def emit(label=''):",
            "            if callback_snapshot:",
            "                callback_snapshot(self._build_snapshot(label))",
            "",
            "        stato = None  # i metodi generati dal DSL lavorano direttamente su self.*",
            "        emit('Inizio')",
            "        viste = {self._chiave_posizione()}",
            "        interrotta = False  # fermata con STOP",
        ] + (["        memo = {}  # valutazioni del look-ahead, valide per tutta la partita",
               "        record, stallo = self._punteggio(), 0  # miglior punteggio e mosse senza migliorarlo"]
              + (["        riempiendo = False  # si stanno riempiendo le pile vuote per poter pescare"]
                 if self._riempi_per_pescare() else [])
              if lookahead else []) + [
            "",
            "        for _ in range(10_000):  # limite di sicurezza",
            "            if stop_check and stop_check():",
            "                interrotta = True",
            "                break",
            "",
            "            mosse_totali = self._mosse_da_stato(stato)",
            f"            if {vit_expr}:  # vittoria",
            "                break",
            f"            if {sco_expr}:  # sconfitta",
            "                break",
            "",
        ] + scelta_righe + [
            "            emit(str(scelta))",
            "",
            "        # Esito: anche con STOP la partita vale per il suo risultato,",
            "        # ma non risulta mai vinta se non è finita.",
            "        rimaste = self._risultato()",
            "        if interrotta and rimaste == 0:",
            "            rimaste = 1  # fermata prima della fine: non è una vittoria",
            ("        emit('VITTORIA!' if rimaste == 0 else f'Perso: {rimaste} carte rimaste')"
             if self._get_risultato() == "carte_rimaste" else
             "        emit('VITTORIA!' if rimaste == 0 else f'Perso: risultato {rimaste}')"),
            "        return GameResult(rimaste == 0, rimaste)",
        ]
        return "\n".join(lines)



    def _genera_mosse_block(self) -> str:
        """Serializza le regole DSL come commento nel codice generato."""
        mosse = self._get_mosse_dsl()
        fini  = self._get_fine_dsl()
        if not mosse:
            return ""
        lines = ["    # ── DSL MOSSE (generato dal wizard) ────────────────────────────"]
        for m in mosse:
            cond = m["condizione"] + (f" {m['op']} {m['condizione2']}" if m.get("op") else "")
            par = f"  PAR {m['param']}" if m["param"] else ""
            lines.append(f"    # MOSSA {m['nome']:20} "
                         f"{m['da']}({m['da_zona']}) -> {m['a']}({m['a_zona']})"
                         f"  SE {cond}{par}  EFF {m['effetto']}")
        lines.append("    # ── Fine partita ───────────────────────────────────────────")
        for f in fini:
            lines.append(f"    # {f['esito'].upper():12} se {f['tipo']}({f['zona']})")
        return "\n".join(lines) + "\n"



    # ------------------------------------------------------------------
    # Generazione codice gioco principale
    # ------------------------------------------------------------------

    def _genera_codice(self):
        """Codice del gioco, con in fondo la configurazione del wizard (per «Esporta in Wizard»)."""
        from core import scheda_gioco
        from ui.esporta_wizard import riga_configurazione
        motore = self._meta("motore")
        blocco = ""
        if motore != "gioco":
            from core.motori_bt import blocco as blocco_motore
            blocco = blocco_motore(self._get_nome_classe(), motore, self._regole_casuali()) + "\n\n"
        try:
            tavolo = scheda_gioco.blocco_disegno(self._genera_builder_layout())
        except Exception as e:      # il resto del codice si vede comunque
            tavolo = f"# DA COMPLETARE: disegno del tavolo non generato ({e!r})\n"
        return (self._genera_codice_base().rstrip("\n") + "\n\n\n" + tavolo + "\n\n" + blocco +
                "# Configurazione del wizard: «Esporta in Wizard» (menu contestuale della lista\n"
                "# dei giochi) la rilegge per intero. Non serve al gioco.\n"
                + riga_configurazione(self._snap()) + "\n")

    def _genera_codice_base(self):
        nome         = self._get_nome()
        nome_key     = self._get_nome_key()
        valori_imp   = self._get_valori_import()
        valori_def   = self._get_valori_default()
        ha_scelta    = self._get_ha_scelta()
        params_block = self._genera_params_block()
        builder_out  = self._genera_builder_output()
        spec_block   = self._genera_tableau_spec_block()
        build_snap   = self._genera_build_snapshot()
        init_attrs   = self._genera_init_attrs()
        classe       = self._get_nome_classe()
        distribuzione = self._genera_distribuzione()

        desc = self._meta("desc").strip()
        # json.dumps produce un letterale Python valido anche con virgolette e barre nel testo
        if "\n" in desc:
            righe = desc.split("\n")
            desc_fmt = ("(\n" + "\n".join(
                f"        {json.dumps(r + ('' if i == len(righe) - 1 else chr(10)), ensure_ascii=False)}"
                for i, r in enumerate(righe)) + "\n    )")
        else:
            desc_fmt = json.dumps(desc, ensure_ascii=False)

        scelta_param = (
            '        {"chiave": "mazzo", "etichetta": "Tipo mazzo", "tipo": "scelta",'
            f' "opzioni": ["40 carte", "52 carte"], "default": "{self._meta("mazzo_def")}"}},\n'
        ) if ha_scelta else ""

        valori_riga = (
            '    valori = VALORI40 if params.get("mazzo") == "40 carte" else VALORI52'
            if ha_scelta else f'    valori = {valori_def}'
        )

        # Doppio mazzo (es. S_Stella: 2x52 senza Assi)
        doppio_mazzo   = self._get_doppio_mazzo()
        n_giocatori    = self._get_n_giocatori()
        doppio_comment = "    # Mazzo doppio: VALORI_NO_ASSI x SEMI x 2\n" if doppio_mazzo else ""
        doppio_import  = "\nVALORI_NO_ASSI = [v for v in VALORI52 if v != '1']" if doppio_mazzo else ""
        # Mazzo su misura: più copie del mazzo e/o solo alcuni semi (es. Spider 1 seme)
        n_mazzi, semi_usati = self._meta("n_mazzi"), self._get_semi_usati()
        n_jolly = self._get_jolly()
        senza_carte = tuple(self._get_senza_carte())
        su_misura = (n_mazzi != 1 or semi_usati != SEMI_WIZARD or n_jolly or senza_carte) and not doppio_mazzo
        # con «J:cq» nel campo «Senza» mancano solo alcune carte di quel valore
        prodotto = ("[c for c in itertools.product(valori, SEMI_USATI) if c not in SENZA_CARTE]" if senza_carte
                    else "list(itertools.product(valori, SEMI_USATI))")
        piu_jolly = " + [JOLLY] * N_JOLLY" if n_jolly and su_misura else ""
        senza = tuple(self._get_senza())
        filtro_gui = "    valori = [v for v in valori if v not in SENZA]\n" if senza else ""
        filtro = "        valori = [v for v in valori if v not in SENZA]  # mazzo ridotto\n" if senza else ""
        costanti_mazzo = doppio_import + (
            f"\nSENZA = {senza!r}  # valori tolti dal mazzo" if senza else "") + (
            f"\nSENZA_CARTE = {senza_carte!r}  # carte tolte dal mazzo" if senza_carte and su_misura else "") + (
            f"\nFORZA = {self._get_forza()!r}  # valori in punti diversi dal rango" if self._usa_forza() else "") + (
            f"\nSEMI_USATI = {semi_usati!r}  # semi delle carte del mazzo"
            f"\nN_MAZZI = {n_mazzi}  # copie del mazzo mescolate insieme" if su_misura else "") + (
            f"\nJOLLY = {JOLLY!r}  # la carta jolly: non ha seme, colore né rango"
            f"\nN_JOLLY = {n_jolly}  # jolly aggiunti al mazzo" if piu_jolly else "")
        if doppio_mazzo:
            doppio_shuffle = ("            m = list(itertools.product(VALORI_NO_ASSI, semi)) * 2\n"
                              "            random.shuffle(m)\n")
        elif su_misura:
            doppio_shuffle = (f"            m = {prodotto} * N_MAZZI{piu_jolly}\n"
                              "            random.shuffle(m)\n")
        else:
            doppio_shuffle = ("            m = list(itertools.product(valori, semi))\n"
                              "            random.shuffle(m)\n")

        # Giocatori multipli
        multi_gioc = n_giocatori > 1
        gioc_attrs = (
            "        self.giocatore     = 0  # indice giocatore corrente\n"
            f"        self.n_giocatori   = {n_giocatori}\n"
            f"        n_per_gioc = len(m) // {n_giocatori}\n"
            f"        self.carte = [list(m[i*n_per_gioc:(i+1)*n_per_gioc]) for i in range({n_giocatori})]\n"
            "        self.pozzo = []\n"
        ) if multi_gioc else ""
        gioc_arg = ", giocatore_inizia=0" if multi_gioc else ""
        gioc_comment = "    # Gioco multi-giocatore: self.carte[i] = mano del giocatore i\n" if multi_gioc else ""

        # Modello BT selezionato
        modello_bt   = self._bt_corrente()
        # I metodi del modello sono definiti senza rientro: vanno riportati dentro la classe
        metodo_bt    = textwrap.indent(modello_bt["metodo"], "    ") if modello_bt["metodo"] else ""
        frammento_bt = modello_bt["gioca_frammento"]
        riga_lk = next((p for p in self._righe("params")
                        if p["chiave"] == "lookahead_max"), None)
        lk_min, lk_max, lk_def = (riga_lk.get("min", 1), riga_lk["max"], riga_lk["default"]) \
            if riga_lk and riga_lk.get("max") else (1, 8, 2)
        if lk_max >= 999999:
            lk_max = 8      # riga senza un massimo scelto: oltre 8 livelli il look-ahead è lentissimo
        lk_param     = (
            '        {"chiave": "lookahead_max", "etichetta": "Look-ahead Max",'
            f' "tipo": "intero", "min": {lk_min}, "max": {lk_max}, "default": {lk_def}}},\n'
        ) if modello_bt["lk"] else ""
        lk_init      = "        self.LOOKAHEAD = max(1, int(lookahead))\n        self.STALLO = 300  # mosse senza migliorare il punteggio prima di arrendersi\n        self.PESCA_DOPO = 3  # mosse senza migliorare prima di preferire il tallone\n        self.GIRO_A_VUOTO = 30  # mosse senza record: si pesca anche se una mossa migliora la posizione\n" if modello_bt["lk"] else ""
        if lk_init and self._punti_vita():
            lk_init = ("        self.LOOKAHEAD = max(1, int(lookahead))\n"
                       "        # le mosse sono obbligate e la partita finisce sempre: non serve arrendersi né forzare la pesca\n"
                       "        self.STALLO = self.PESCA_DOPO = self.GIRO_A_VUOTO = 10 ** 9\n")
        lk_arg       = ", lookahead=2" if modello_bt["lk"] else ""

        # Ribaltamenti del tallone limitati a N: il motore passa n_round dai parametri
        # (o le ridistribuzioni, effetto «ridistribuisci»)
        usa_nr = any((m["da"] == "tallone" and m["effetto"] in ("ricicla_tallone_n", "ricicla_illimitato"))
                     or self._giri_limitati(m) for m in self._get_mosse_dsl())
        # Pagina senza limite di giri: il limite è comunque un parametro, predefinito 3
        illimitato = any(m["da"] == "tallone" and m["effetto"] == "ricicla_illimitato"
                         for m in self._get_mosse_dsl())
        p_nr = next((p for p in self._righe("params") if p["chiave"] == "n_round"), None)
        ha_nr = p_nr is not None
        nr_def = 3 if illimitato else 2
        nr_etichetta = "Max ribaltamenti" if illimitato else "Ribaltamenti del tallone"
        nr_param = ('        {"chiave": "n_round", "etichetta": "' + nr_etichetta + '",'
                    ' "tipo": "intero", "min": 0, "max": 99, "default": 2},\n'
                    ) if usa_nr and not ha_nr else ""
        try:
            nr_def = int(p_nr["default"]) if ha_nr else nr_def
        except (TypeError, ValueError):
            pass
        if not ha_nr:
            chiesti = [self._par_raccolta(m["param"]).get("giri") for m in self._get_mosse_dsl()
                       if self._giri_limitati(m)]
            nr_def = next((g for g in chiesti if g is not None), nr_def)
            nr_param = nr_param.replace('"default": 2', f'"default": {nr_def}')
        nr_arg  = f", n_round={nr_def}" if usa_nr else ""
        nr_init = "        self.N_ROUND = int(n_round)  # ribaltamenti o ridistribuzioni consentiti\n" if usa_nr else ""

        # Carte per pescata: parametro carte_pescate, il «Par» della regola è il predefinito.
        # Solo per le pescate su una pila: la distribuzione dal tallone su più pile
        # (_genera_metodo_pesca) dà le carte secondo le pile e il parametro non farebbe niente
        pescate = [m for m in self._get_mosse_dsl() if m["da"] == "tallone"
                   and not self._par_distribuzione(m["param"])
                   and not (self._genere_zona(m["da_zona"] or "tallone") == "singola"
                            and self._genere_zona(m["a_zona"] or "pozzo") == "multi")]
        ha_cp = any(p["chiave"] == "carte_pescate" for p in self._righe("params"))
        cp_def = next((int(m["param"]) for m in pescate
                       if m["param"].isdigit() and int(m["param"]) > 0), 1)
        nr_param += ('        {"chiave": "carte_pescate", "etichetta": "Carte per pescata",'
                     f' "tipo": "intero", "min": 1, "max": 5, "default": {cp_def}}},\n'
                     ) if pescate and not ha_cp else ""
        nr_arg  += f", carte_pescate={cp_def}" if pescate else ""
        nr_init += ("        self.CARTE_PESCATE = max(1, int(carte_pescate))  # carte per pescata\n"
                    if pescate else "")

        # «Con rimescolamento»: il pozzo ribaltato nel tallone si mescola (parametro rimescola;
        # predefinito acceso se una regola di ribaltamento ha l'opzione «mescola»)
        if self._con_rimescola():
            p_rm = next((p for p in self._righe("params") if p["chiave"] == "rimescola"), None)
            if p_rm is not None:
                rm_def = str(p_rm.get("default")).strip().lower() in ("true", "1", "sì", "si", "vero")
            else:
                rm_def = any(self._par_raccolta(m.get("param")).get("mescola")
                             for m in self._ricicli_pozzo() + self._capovolgi_pozzo())
                nr_param += ('        {"chiave": "rimescola", "etichetta": "Con rimescolamento",'
                             f' "tipo": "booleano", "default": {rm_def}}},\n')
            nr_arg += f", rimescola={rm_def}"
            nr_init += "        self.RIMESCOLA = bool(rimescola)  # il pozzo si mescola quando torna tallone\n"

        # «passo:scelta» nella condizione «costruzione»: il passo è un parametro del gioco
        if self._usa_passo_scelta():
            if not any(p["chiave"] == "passo" for p in self._righe("params")):
                nr_param += ('        {"chiave": "passo", "etichetta": "Passo delle basi",'
                             ' "tipo": "intero", "min": 1, "max": 2, "default": 1},\n')
            nr_arg  += ", passo=1"
            nr_init += "        self.PASSO = int(passo)  # di quanti valori sale la costruzione\n"

        # «deboli:scelta»: se la carta può valere quanto l'ultima lo decide il parametro del gioco
        if any(self._vincoli(m).get("deboli") == "scelta" for m in self._get_mosse_dsl()):
            p_pari = next((p for p in self._righe("params") if p["chiave"] == "pari"), None)
            pari = bool(p_pari["default"]) if p_pari else True
            if p_pari is None:
                nr_param += ('        {"chiave": "pari", "etichetta": "Anche contro carte dello stesso valore",'
                             ' "tipo": "booleano", "default": True},\n')
            nr_arg  += f", pari={pari}"
            nr_init += "        self.PARI = bool(pari)  # la carta può valere quanto l'ultima della pila\n"
        if self._punti_vita() and self._regole_avventura().get("con_arma"):
            nr_init += "        self._forza_massima = max(map(self._forza, m))\n"

        # DSL mosse -> codice
        dsl_mosse_block = self._genera_mosse_block()
        dsl_gioca_block = self._genera_gioca_da_dsl()

        # Generator_fn: solo se mazzo dinamico (ha_scelta o doppio_mazzo)
        needs_gen = ha_scelta or doppio_mazzo or su_misura
        if needs_gen:
            if su_misura:
                genera_mazzo_block = (
                    "    def _genera_mazzo():\n"
                    f"        m = {prodotto} * N_MAZZI{piu_jolly}\n"
                    "        random.shuffle(m)\n"
                    "        return m\n\n"
                )
            elif doppio_mazzo:
                genera_mazzo_block = (
                    "    def _genera_mazzo():\n"
                    "        m = list(itertools.product(VALORI_NO_ASSI, SEMI)) * 2\n"
                    "        random.shuffle(m)\n"
                    "        return m\n\n"
                )
            else:
                genera_mazzo_block = (
                    "    def _genera_mazzo():\n"
                    "        m = list(itertools.product(valori, SEMI))\n"
                    "        random.shuffle(m)\n"
                    "        return m\n\n"
                )
            generator_fn_arg = "\n        generator_fn=_genera_mazzo,"
        else:
            genera_mazzo_block = ""
            generator_fn_arg   = ""

        # Basi a più pile che partono dagli assi (un asso per pila, semi a giro): con un
        # mazzo di meno di quattro semi il motore deve dare solo quelli, se no alcune
        # basi nascono con un seme che nel mazzo non c'è e restano ferme.
        con_basi = bool(self._basi_multi()) or any(
            z["tipo"] == "basi_seme" for z in self._get_tableau_spec()["zone"])
        semi_motore = ("SEMI_USATI" if su_misura and semi_usati != SEMI_WIZARD and con_basi
                       else "SEMI")

        # giochi a punti: la soglia è un attributo, che l'analisi può cambiare (ciclo sulle soglie)
        soglia = re.match(r"punti_\w+\([^):]*:(\d+)", self._get_risultato())
        soglia_attr = f"\n    SOGLIA = {soglia[1]}  # punti che servono per vincere\n" if soglia else ""

        genere = f'\n    "genere": {json.dumps(self._meta("genere"))},' if self._meta("genere") else ""
        testi_miei = self._punti_vita() and "return tr(" in dsl_gioca_block
        import_testi = ((", nome_carta" if "nome_carta(" in dsl_gioca_block else "")
                        + "\nfrom core.lingua import tr") if testi_miei else ""

        return f'''\
from core.output_config import OutputConfigBuilder
from core.game_engine import GameEngine, GameResult
from giochi.costanti import SEMI, {valori_imp}{import_testi}

import copy
import itertools
import random{costanti_mazzo}

GIOCO_INFO = {{
    "nome": "{nome}",{genere}
    "descrizione": {desc_fmt},
    "input": [
{scelta_param}{lk_param}{nr_param}{params_block}
    ],
    "output": (
{builder_out}
    ),
    "tableau_spec": {spec_block},
}}


class {classe}:
    """Logica di una singola partita a {nome}."""
{soglia_attr}
    def __init__(self, semi, valori{lk_arg}{nr_arg}{gioc_arg}, mazzo_fisso=None):
{filtro}        if mazzo_fisso:
            m = [tuple(c) for c in mazzo_fisso]
        else:
{doppio_shuffle}        self.SEMI        = semi
        self.VALORI      = valori
        self._mazzo_orig = list(m)
{lk_init}{nr_init}{gioc_comment}{gioc_attrs}
        # ── Stato del gioco (da tableau_spec) ────────────────────────
{init_attrs}
{distribuzione}

{build_snap}
{metodo_bt}
    # DSL mosse (commento riepilogativo)
{dsl_mosse_block}
{dsl_gioca_block}


# ---------------------------------------------------------------------------
# Interfaccia GUI - firma STANDARD
# ---------------------------------------------------------------------------

def gioca_n_partite_gui(
    params,
    callback_partita=None, callback_stat=None,
    callback_progresso=None, callback_distribuzione=None,
    callback_mazzo_vinto=None, callback_fine=None,
    stop_flag=None,
):
{valori_riga}
{filtro_gui}{genera_mazzo_block}    engine = GameEngine(game_class={classe}, semi={semi_motore}, valori=valori)
    engine.run(
        params=params,
        callback_partita=callback_partita,
        callback_stat=callback_stat,
        callback_progresso=callback_progresso,
        callback_distribuzione=callback_distribuzione,
        callback_mazzo_vinto=callback_mazzo_vinto,
        callback_fine=callback_fine,
        stop_flag=stop_flag,{generator_fn_arg}
    )
'''

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Fase A: «Cosa resta da fare»
    # ------------------------------------------------------------------

    def _limiti_configurazione(self) -> list[str]:
        """Problemi della configurazione che il codice generato non può risolvere da solo."""
        limiti = []
        nome = self._get_nome()
        if not nome.startswith(("D_", "S_")):
            limiti.append(tr("Il nome deve iniziare con D_ (deterministico) o S_ (strategico)."))
        elif nome.startswith("S_") and not self._bt_corrente()["lk"]:
            limiti.append(tr("Un gioco S_ ha delle scelte: serve un modello con look-ahead "
                             "(es. «Look-ahead sulle regole del wizard»), altrimenti il motore lo "
                             "tratta come deterministico."))
        elif nome.startswith("D_") and self._bt_corrente()["lk"]:
            limiti.append(tr("Il modello scelto usa il look-ahead, che serve solo a chi sceglie tra "
                             "più mosse: il nome dovrebbe iniziare con S_."))
        zone = self._zone_per_nome()
        mosse = self._get_mosse_dsl()
        nomi = [m["nome"] for m in mosse]
        for m in mosse:
            conds = [m["condizione"]] + ([m.get("condizione2")] if m.get("op") in ("o", "e") else [])
            if "stessa_riga_o_colonna" in conds:
                da = self._zone_elenco(m["da_zona"])
                if (m["da"] not in self._SORGENTI_GRUPPO or len(da) != 1
                        or zone.get(da[0], {}).get("tipo") != "griglia"
                        or self._colonne_griglia(m.get("param")) is None):
                    limiti.append(tr("Regola «{nome}»: la condizione «stessa_riga_o_colonna» vale "
                                     "solo per coppia, terna o gruppo presi da una zona griglia, con "
                                     "parametro «colonne:N» (la larghezza della griglia).", nome=m['nome']))
            if "costruzione" in conds:
                try:
                    voci = dsl_costruzione.leggi(m.get("param"))
                except ValueError as exc:
                    limiti.append(tr("Regola «{nome}»: {errore}", nome=m['nome'], errore=exc))
                else:
                    if (voci["giro"] == "giro_salvo_base_asso"
                            and not any(d["schema"] == "prima_carta" for d in self._get_distrib())):
                        limiti.append(tr("Regola «{nome}»: «giro_salvo_base_asso» richiede il passo "
                                         "di distribuzione «prima_carta», che fissa il valore delle basi.",
                                         nome=m['nome']))
            carta_per_carta = dsl_vincoli.CARTA_PER_CARTA & set(self._vincoli(m))
            if m["da"] == "tallone" and carta_per_carta and self._genere_zona(m["a_zona"]) == "multi":
                limiti.append(tr("Regola «{nome}»: con sorgente «tallone» si dà una carta a tutte le pile; "
                                 "il vincolo «{vincolo}» vale carta per carta: usa la sorgente cima(zona).",
                                 nome=m['nome'], vincolo=sorted(carta_per_carta)[0]))
            if m["effetto"] == "compatta" and (
                    m["da"] != "tallone" or m["a"] != "ogni_pila(zona)"
                    or zone.get(m["a_zona"], {}).get("tipo") != "griglia"
                    or zone.get(m["da_zona"], {}).get("tipo") != "pila_coperta"):
                limiti.append(tr("Regola «{nome}»: l'effetto «compatta» vale solo dal tallone "
                                 "(zona pila_coperta) a ogni_pila(zona) di una zona griglia.", nome=m['nome']))
        for m in mosse:
            if m["effetto"] != "porta_al_posto":
                continue
            if (m["da"] != "ogni_carta(zona)" or m["a"] != "fuori_gioco"
                    or zone.get(m["da_zona"], {}).get("tipo") != "file_aperte"
                    or not re.fullmatch(r"[+-]0*[1-9]\d*", str(m.get("param", "")).strip())):
                limiti.append(tr("Regola «{nome}»: l'effetto «porta_al_posto» vale solo con "
                                 "sorgente ogni_carta(zona) su una zona file_aperte, destinazione "
                                 "fuori_gioco e parametro +N o -N (N diverso da 0).", nome=m['nome']))
        for z in zone.values():
            if z.get("disposizione"):
                try:
                    tipo_d, anello = leggi_disposizione(z["disposizione"])
                except ValueError as exc:
                    limiti.append(tr("Zona «{nome}»: {errore}; si disegna nel modo normale.",
                                     nome=z['nome'], errore=exc))
                else:
                    # «serpente» non ha anelli (anello è None): il controllo vale solo per la stella
                    posti = 1 if tipo_d != "stella" or anello == 0 else max(9, 8 * anello)
                    if tipo_d == "stella" and z.get("n", 1) > posti:
                        limiti.append(tr("Zona «{nome}»: l'anello {anello} della stella ha "
                                         "{posti} posti, le pile in più non si vedono.",
                                         nome=z['nome'], anello=anello, posti=posti))
            if z["tipo"] == "cornice":
                try:
                    lati = leggi_lati(z.get("lati", ""))
                except ValueError as exc:
                    limiti.append(tr("Zona «{nome}»: lati «{lati}» non validi ({errore}): "
                                     "si usano tutti e quattro i lati.",
                                     nome=z['nome'], lati=z.get('lati'), errore=exc))
                    continue
                somma = sum(k or 0 for _, k in lati)
                if (all(k is not None for _, k in lati) and somma != z.get("n", 7)) or somma > z.get("n", 7):
                    limiti.append(tr("Zona «{nome}»: i lati «{lati}» danno {somma} pile, "
                                     "ma la zona ne ha {n}: le pile si ripartiscono da sole.",
                                     nome=z['nome'], lati=z.get('lati'), somma=somma, n=z.get('n', 7)))
        for n in sorted({n for n in nomi if nomi.count(n) > 1}):
            limiti.append(tr("Due regole si chiamano «{n}»: i loro metodi si sovrascrivono.", n=n))
        for n in nomi:
            if not n.replace("-", "_").isidentifier():
                limiti.append(tr("Il nome della regola «{n}» non è un identificatore Python valido.", n=n))
        for m in mosse:
            for lato in ("da", "a"):
                # Le sorgenti a gruppi possono elencare più zone separate da virgola
                elenco = (self._zone_elenco(m["da_zona"]) if lato == "da"
                          and m["da"] in self._SORGENTI_GRUPPO + ("tutta(zona)",)
                          else [m[f"{lato}_zona"]])
                for z in elenco:
                    if z and z not in zone:
                        limiti.append(tr("Regola «{nome}»: la zona «{z}» non è nel Tableau Spec.",
                                         nome=m['nome'], z=z))
        distrib = self._get_distrib()
        if not distrib:
            limiti.append(tr("La distribuzione iniziale è vuota: le carte non vanno in nessuna zona."))
        elif not any(d["schema"] in ("resto", "in_fila") for d in distrib):
            # Avvisa solo se avanzano davvero carte: FreeCell distribuisce tutto con a_giro
            date = self._carte_distribuite(distrib)
            mazzo = self._carte_del_mazzo()
            completa = any(d["schema"] in ("con_basi", "esilio") for d in distrib)  # danno tutto il mazzo
            if not completa and (date is None or mazzo is None or date < mazzo):
                avanzo = tr(" ({n} su {mazzo})", n=mazzo - date, mazzo=mazzo) if date is not None and mazzo else ""
                limiti.append(tr("Nessun passo «resto» nella distribuzione: le carte avanzate{avanzo} "
                                 "restano fuori dal gioco.", avanzo=avanzo))
        fini = self._get_fine_dsl()
        if not fini:
            limiti.append(tr("Nessuna condizione di fine: la partita finisce solo quando non ci sono "
                             "più mosse; è vinta se il risultato è 0."))
        for f in fini:
            if (f["tipo"] == "basi_complete" and zone.get(f["zona"], {}).get("tipo") != "basi_seme"
                    and f["zona"] not in self._zone_segnate() + self._basi_multi()):
                limiti.append(tr("basi_complete richiede una zona basi_seme: «{zona}» non lo è.", zona=f['zona']))
            if f["tipo"] == "coincidenza" and not self._contatori_mosse():
                limiti.append(tr("coincidenza richiede un contatore che conti le mosse, es. mosse(gira)."))
            if f["tipo"] not in ("zona_vuota", "tutte_zone_vuote", "n_carte_rimaste",
                                 "basi_complete", "nessuna_mossa", "tallone_esaurito", "coincidenza",
                                 "risultato_zero", "quarto_re", "punti_a_zero"):
                limiti.append(tr("La condizione di fine «{tipo}» va scritta a mano: "
                                 "il codice generato la considera sempre falsa.", tipo=f['tipo']))
        if (not any(z["tipo"] in ("basi_seme", "scarti") for z in zone.values())
                and not self._zone_segnate() and not self._basi_multi()
                and self._zona_uscite() is None and self._get_risultato() == "carte_rimaste"):
            limiti.append(tr("Nessuna carta lascia il gioco (niente basi_seme, scarti, destinazione "
                             "fuori_gioco o eliminazioni): il wizard non sa contare le carte rimaste. "
                             "Aggiungi una di queste, o scrivi _carte_rimaste() a mano."))
        for c, r in self._contatori_mosse().items():
            if r not in [n.replace("-", "_") for n in nomi]:
                limiti.append(tr("Il contatore «{c}» conta le mosse della regola «{r}», che non c'è.", c=c, r=r))
        ricicli = {m["nome"].replace("-", "_") for m in mosse if self._regola_ribalta(m)}
        for c, r in self._contatori_mosse("ribaltamenti").items():
            if r not in ricicli:
                limiti.append(tr("Il contatore «{c}» conta i ribaltamenti della regola «{r}», che non "
                                 "ribalta il pozzo (ricicla_tallone, ricicla_tallone_n, "
                                 "ricicla_illimitato) né rimescola (mescola, ridistribuisci).", c=c, r=r))
        for m in mosse:
            contatore = self._vincoli(m).get("punti", "").partition("=")[0]
            if contatore and contatore not in self._contatori_punti():
                limiti.append(tr("Regola «{nome}»: i punti vanno su un contatore «punti(partenza:massimo)»: "
                                 "«{contatore}» non lo è.", nome=m['nome'], contatore=contatore))
        for f in fini:
            if f["tipo"] == "punti_a_zero" and f["zona"] not in self._contatori_punti():
                limiti.append(tr("punti_a_zero richiede un contatore «punti(partenza:massimo)»: «{zona}» "
                                 "non lo è.", zona=f['zona']))
        try:
            self._espr_risultato()
        except ValueError as e:
            limiti.append(str(e))
        for z in zone.values():
            aggiornato = any(m["effetto"] == "cribbage" and m["param"].startswith(z["nome"] + ":") for m in mosse)
            if z["tipo"] == "contatore" and z.get("conta", "a_mano") == "a_mano" and not aggiornato:
                limiti.append(tr("Il contatore «{nome}» è «a_mano»: il codice generato lo lascia "
                                 "a 0. Scegli carte_rimaste o carte_uscite nella sua riga, o "
                                 "aggiornalo a mano.", nome=z['nome']))
        if self._bt_corrente()["id"] not in ("nessuno", "lookahead_regole"):
            limiti.append(tr("Il modello BT «{label}» è inserito nella classe, "
                             "ma gioca() sceglie ancora la prima mossa utile: collegarlo a mano "
                             "seguendo il commento in gioca().", label=tr(self._bt_corrente()['label'])))
        if self._get_n_giocatori() > 1:
            limiti.append(tr("Gioco a più giocatori: turni e mani vanno gestiti a mano."))
        respinte = [v for v in ((self._analisi or {}).get("verifiche") or [])
                    if not v.get("accettata", True) and not v.get("applicata")]
        if respinte:
            limiti.append(trn(
                "{n} assunzione dell'analisi non accettata: il gioco generato non è quello vero. "
                "Correggi zone, distribuzione o mosse, oppure chiedi a un'IA di rivedere l'analisi "
                "(scheda Assunzioni, «Correggi l'analisi con l'IA…»).",
                "{n} assunzioni dell'analisi non accettate: il gioco generato non è quello vero. "
                "Correggi zone, distribuzione o mosse, oppure chiedi a un'IA di rivedere l'analisi "
                "(scheda Assunzioni, «Correggi l'analisi con l'IA…»).", len(respinte)))
        # Pulsanti del Designer: l'azione è il nome di una regola delle mosse
        regole = {m["nome"].replace("-", "_") for m in self._righe("mosse")}
        for it in self._elementi():
            if it.tipo == "pulsante":
                azione = str(it.props.get("azione", "")).replace("-", "_")
                if azione not in regole:
                    limiti.append(tr("Il pulsante «{nome}» del Designer fa «{valore}», "
                                     "che non è una regola delle mosse: scrivi nella sua "
                                     "proprietà «azione» il nome di una regola.", nome=it.nome, valore=azione or '…'))
        return limiti

    def _problemi_descrizione(self, codice: str) -> list[str]:
        """Che cosa manca alla descrizione, confrontata con i parametri e il mazzo del gioco."""
        import ast
        from core import descrizione
        testo = self._meta("desc")
        if not descrizione.e_standard(testo):
            return [tr("la descrizione non è nel formato a voci (passo 1)")]
        try:
            input_ = next(v for n in ast.walk(ast.parse(codice)) if isinstance(n, ast.Dict)
                          for k, v in zip(n.keys, n.values)
                          if isinstance(k, ast.Constant) and k.value == "input")
            parametri = ast.literal_eval(input_)
        except (SyntaxError, StopIteration, ValueError):
            parametri = []
        carte = [self._carte_del_mazzo()]
        if carte == [None]:                # il gioco chiede quale mazzo usare
            carte = [((v - len(self._get_senza())) * len(self._get_semi_usati()) - len(self._get_senza_carte()))
                     * self._meta("n_mazzi") + self._get_jolly() for v in (10, 13)]
        return [f"descrizione: {p}" for p in descrizione.controlla(testo, parametri, carte)]

    def _da_completare_nel_codice(self, codice: str) -> list[tuple[int, str]]:
        """(riga, descrizione) per ogni «DA COMPLETARE» o «TODO» nel codice generato."""
        voci, metodo = [], ""
        for i, riga in enumerate(codice.splitlines(), 1):
            s = riga.strip()
            if s.startswith("def "):
                metodo = s[4:].split("(")[0]
            for marcatore in ("DA COMPLETARE", "TODO"):
                if f"# {marcatore}" in riga:
                    testo = riga.split(marcatore, 1)[1].lstrip(" :") or tr("da completare")
                    dove = tr(" (in {metodo})", metodo=metodo) if metodo else ""
                    voci.append((i, f"{testo}{dove}"))
                    break
        return voci
