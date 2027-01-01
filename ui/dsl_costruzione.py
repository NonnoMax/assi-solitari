"""
Condizione «costruzione» del DSL del wizard: una sola regola a parametri al posto di una
condizione per ogni gioco. Qui non c'è nulla di Qt.

Il parametro è un elenco di voci separate da virgole o spazi:

* ``scende`` | ``sale`` | ``su_o_giu``: il verso (obbligatorio);
* ``stesso_seme`` | ``stesso_colore`` | ``colori_alterni`` | ``seme_diverso`` |
  ``rotazione:cfqp``: il vincolo di seme (senza, qualsiasi seme). Con la rotazione la
  carta mossa ha il seme che segue, nell'elenco, quello della carta che la riceve;
* ``passo:N``: di quanti valori (predefinito 1); ``passo:scelta`` lo lascia al parametro
  del gioco «passo»; ``passo:posto`` è il posto della pila di arrivo (1, 2, 3, …);
  ``passo:zona=<zona>`` è il valore della carta nella pila di stesso posto di quella zona;
* ``fino:V``: sopra una carta di valore V non va altro (base chiusa); ``fino_posto``: lo
  stesso, col valore uguale al posto della pila (Grandfather's Clock);
* ``stessa_posizione``: la pila di arrivo ha lo stesso posto di quella di partenza;
* ``sequenza:K.1.J.2``: i valori si susseguono in quest'ordine, al posto del verso (Jubilee);
* ``giro``: dopo il Re torna l'Asso (e viceversa); ``giro_salvo_base_asso``: lo stesso,
  tranne quando le basi partono dall'Asso (Four Seasons);
* ``massimo:N``: la pila di arrivo ha meno di N carte (basi che fanno il giro);
* ``base:V``: la pila di arrivo ha in fondo una carta di valore V (Devil's Grip);
* ``non_su:V``: su una carta di valore V non va nulla;
* ``blocco:<vincolo di seme>``: nelle sequenze spostate insieme vale questo vincolo al
  posto di quello con cui si posano (Whitehead).
"""
import re
from core.lingua import tr

ROSSI = ("c", "q")
_VERSI = ("scende", "sale", "su_o_giu")
_SEMI = ("stesso_seme", "stesso_colore", "colori_alterni", "seme_diverso")


def leggi(par: str) -> dict:
    """Le voci del parametro; ValueError se una non è valida o manca il verso."""
    voci = {"verso": "", "seme": "", "blocco": "", "passo": 1, "giro": "",
            "massimo": None, "base": "", "non_su": "", "fino": "",
            "fino_posto": False, "stessa_posizione": False,
            "sequenza": ""}
    for voce in re.split(r"[,;\s]+", str(par or "").strip()):
        if not voce:
            continue
        nome, _, valore = voce.partition(":")
        if voce in _VERSI:
            voci["verso"] = voce
        elif voce in _SEMI or re.fullmatch(r"rotazione:[cqfp]{4}", voce):
            voci["seme"] = voce
        elif nome == "blocco" and (valore in _SEMI or re.fullmatch(r"rotazione:[cqfp]{4}", valore)):
            voci["blocco"] = valore
        elif voce in ("giro", "giro_salvo_base_asso"):
            voci["giro"] = voce
        elif nome == "sequenza" and "." in valore:
            voci["sequenza"] = ".".join("1" if x == "A" else x for x in valore.upper().split("."))
        elif voce in ("fino_posto", "stessa_posizione"):
            voci[voce] = True
        elif nome == "passo" and (valore in ("scelta", "posto") or re.fullmatch(r"zona=\w+", valore)
                                  or valore.isdigit() and int(valore) > 0):
            voci["passo"] = int(valore) if valore.isdigit() else valore
        elif nome == "massimo" and valore.isdigit():
            voci["massimo"] = int(valore)
        elif nome in ("base", "non_su", "fino") and valore:
            voci[nome] = valore.upper()
        else:
            raise ValueError(tr("costruzione: voce «{voce}» non ammessa.", voce=voce))
    if not voci["verso"] and not voci["sequenza"]:
        raise ValueError(tr("costruzione: manca il verso (scende, sale o su_o_giu)."))
    return voci


def _seme(vincolo: str, da: str, a: str) -> str:
    """Espressione del vincolo di seme tra la carta mossa e quella che la riceve."""
    rossi = f"({da}[1] in {ROSSI!r}) "
    if vincolo.startswith("rotazione:"):
        giro = vincolo.split(":")[1]
        successivo = {s: giro[(i + 1) % len(giro)] for i, s in enumerate(giro)}
        return f"{da}[1] == {successivo!r}.get({a}[1])"
    return {"stesso_seme":    f"{da}[1] == {a}[1]",
            "stesso_colore":  rossi + f"== ({a}[1] in {ROSSI!r})",
            "colori_alterni": rossi + f"!= ({a}[1] in {ROSSI!r})",
            "seme_diverso":   f"{da}[1] != {a}[1]"}[vincolo]


def espressione(par: str, da: str, a: str, solo_coppia: bool = False) -> str | None:
    """
    Espressione Python della condizione, None se il parametro non è valido.
    Con ``solo_coppia`` (ordine dentro una sequenza, punteggio del look-ahead) si
    confrontano solo le due carte: non valgono le voci sulla pila di arrivo ``_pila_a``.
    """
    try:
        v = leggi(par)
    except ValueError:
        return None
    n = "len(self.VALORI)"
    passo = str(v["passo"])
    if passo == "scelta":
        passo = "self.PASSO"
    elif passo == "posto" or passo.startswith("zona="):
        if solo_coppia:
            return "False"      # il passo dipende dalla pila: tra due carte sole non vale
        passo = ("(_i_a + 1)" if passo == "posto"
                 else f"self._rango(self.{passo[5:]}[_i_a][0])")
    # differenza nel verso della costruzione: positiva quando si va avanti senza girare
    diff = (f"self._rango({a}) - self._rango({da})" if v["verso"] == "scende"
            else f"self._rango({da}) - self._rango({a})")
    if v["sequenza"]:
        ordine = v["sequenza"].split(".")
        precedente = dict(zip(ordine[1:], ordine))
        valore = f"{precedente!r}.get({da}[0]) == {a}[0]"
    elif v["verso"] == "su_o_giu":
        valore = (f"({diff}) % {n} in ({passo}, {n} - {passo})" if v["giro"]
                  else f"abs({diff}) == {passo}")
    elif v["giro"] == "giro":
        valore = f"({diff}) % {n} == {passo}"
    elif v["giro"]:
        valore = (f"({diff} == {passo} or (self._valore_base != 1 "
                  f"and ({diff}) % {n} == {passo}))")
    else:
        valore = f"{diff} == {passo}"
    parti = [valore]
    seme = (v["blocco"] or v["seme"]) if solo_coppia else v["seme"]
    if seme:
        parti.insert(0, _seme(seme, da, a))
    if v["non_su"]:
        parti.append(f"{a}[0] != {v['non_su']!r}")
    if not solo_coppia:
        if v["fino"]:
            parti.append(f"{a}[0] != {v['fino']!r}")
        if v["fino_posto"]:
            parti.append(f"self._rango({a}) != _i_a + 1")
        if v["stessa_posizione"]:
            parti.append("_i_a == _i_da")
        if v["massimo"] is not None:
            parti.append(f"len(_pila_a) < {v['massimo']}")
        if v["base"]:
            parti.append(f"_pila_a[0][0] == {v['base']!r}")
    return " and ".join(parti)


# ---------------------------------------------------------------------------
# Apertura delle basi: condizioni che guardano anche le altre pile della zona di arrivo
# ---------------------------------------------------------------------------
APERTURE = ("valore_delle_basi", "valore_basi_avviate", "seme_delle_basi", "base_unica",
            "base_in_sequenza", "apre_colonna_basi", "apre_a_colori", "osmosi", "colore_diverso",
            "ordine_comune", "prima_pila_vuota", "solo_carta_di_partenza", "apre_o_continua", "vuota_sotto_base")


def apertura(cond: str, par: str, da: str, a: str, zona_da: str, zona_a: str,
             basi_per_seme: bool) -> str | None:
    """
    Espressione Python di una condizione di apertura; None se il parametro non è valido.
    ``zona_a`` è la zona di arrivo (``basi_per_seme`` se è un dizionario per seme), ``zona_da``
    quella di partenza. Nel codice generato ``_i_a`` è il posto della pila di arrivo.
    """
    pile = f"self.{zona_a}.values()" if basi_per_seme else f"self.{zona_a}"
    avviate = f"for _p in {pile} if _p"
    rosso = f"[1] in {ROSSI!r}"
    stesso_valore = f"{a} is None and all(_p[0][0] == {da}[0] {avviate})"
    if cond == "ordine_comune":          # ogni valore allo stesso posto in tutte le basi (Genesis)
        return (f"all(_p[len(_pila_a)][0] == {da}[0] for _p in {pile} "
                f"if len(_p) > len(_pila_a))")
    if cond == "prima_pila_vuota":       # la prima pila libera, da sinistra
        return f"{a} is None and all(self.{zona_a}[:_i_a])"
    if cond == "solo_carta_di_partenza": # pila ridotta alla carta che la apre: vale come vuota
        return f"{a} is not None and len(_pila_a) == 1"
    if cond == "apre_o_continua":        # par = valore che apre una pila nuova (distribuzione)
        valore = str(par or "").strip().upper()
        if not valore:
            return None
        return (f"((all(self.{zona_a}[:_i_a]) if {a} is None else False) if {da}[0] == {valore!r} "
                f"else ({a} is not None and not any(self.{zona_a}[_i_a + 1:])))")
    if cond == "vuota_sotto_base":       # pila vuota: solo il valore sotto quello delle basi
        return f"{a} is None and (self._valore_base - self._rango({da})) % len(self.VALORI) == 1"
    if cond == "colore_diverso":
        return f"{a} is not None and ({da}{rosso}) != ({a}{rosso})"
    if cond == "valore_delle_basi":      # la prima base sceglie il valore di tutte
        return stesso_valore
    if cond == "valore_basi_avviate":    # come sopra, ma solo quando una base c'è già
        return f"{stesso_valore} and any({pile})"
    if cond == "seme_delle_basi":
        return f"{a} is None and all(_p[0][1] == {da}[1] {avviate})"
    if cond == "base_unica":             # nessun'altra pila comincia con la stessa carta
        return f"{a} is None and all(_p[0] != {da} {avviate})"
    if cond == "base_in_sequenza":       # un valore sotto quello con cui comincia la pila a sinistra
        return (f"{a} is None and _i_a > 0 and bool(self.{zona_a}[_i_a - 1]) "
                f"and self._rango(self.{zona_a}[_i_a - 1][0]) - self._rango({da}) == 1")
    if cond == "apre_colonna_basi":      # par = quante basi ha una colonna (Moojub)
        n = str(par or "").strip()
        if not (n.isdigit() and int(n) > 0):
            return None
        def seme_giusto(c):
            return (f"({c}[1] not in [_p[0][1] {avviate}] if _i_a < {n} "
                    f"else {c}[1] == self.{zona_a}[_i_a - {n}][0][1])")
        return (f"{a} is None and all(self.{zona_a}[:_i_a]) and {seme_giusto(da)} and not any("
                f"self._rango(_q[-1]) < self._rango({da}) and {seme_giusto('_q[-1]')} "
                f"for _q in self.{zona_da} if _q)")
    if cond == "apre_a_colori":          # par = «zona:valore,…» (Colours)
        basi = dict(v.partition(":")[::2] for v in re.split(r"[,;\s]+", str(par or "").strip()) if v)
        if zona_a not in basi and zona_a or not all(v.isdigit() for v in basi.values()):
            return None
        mia = int(basi.get(zona_a, 0))
        altre = ", ".join(f"(self.{z}, {(mia - int(v)) % 2 == 0})"
                          for z, v in basi.items() if z != zona_a)
        return (f"{a} is None and {da}[0] == {basi.get(zona_a, '')!r} and all("
                f"(({da}{rosso}) == (_p[0]{rosso})) == _u for _p, _u in ({altre},) if _p)")
    if cond == "osmosi":                 # pile una sotto l'altra, ognuna di un solo seme
        sopra = f"self.{zona_a}[_i_a - 1]"
        return (f"((all(self.{zona_a}[:_i_a]) and {da}[0] == self.{zona_a}[0][0][0] "
                f"and {da}[1] not in [_p[0][1] {avviate}]) if {a} is None else "
                f"({da}[1] == self.{zona_a}[_i_a][0][1] "
                f"and (_i_a == 0 or {da}[0] in [_c[0] for _c in {sopra}])))")
    return None
