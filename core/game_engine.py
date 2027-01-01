# core/game_engine.py

import itertools
import random
import time
import inspect
from statistics import mean, stdev

from core import memoria
from core.lingua import testi, tr
from core.statistiche import (
    intervallo_wilson, partite_per_margine, mcnemar, mediana, valuta_soglie, ALFA,
)

# =========================================================
# RESULT OBJECT
# =========================================================

class GameResult:
    def __init__(self, vinto: bool, valore: int, extra=None):
        self.vinto = vinto
        self.valore = valore
        self.extra = extra or {}

    def __repr__(self):
        return f"GameResult(vinto={self.vinto}, valore={self.valore})"


def _normalize_result(res, vittoria):
    if isinstance(res, GameResult):
        return res

    if isinstance(res, tuple):
        valore = res[0]
        return GameResult(
            vinto=(valore == vittoria),
            valore=valore,
            extra={"raw": res}
        )

    return GameResult(
        vinto=(res == vittoria),
        valore=res
    )


# =========================================================
# HELPERS
# =========================================================

def _chiama_gioca(gioco, stop_flag, callback_partita, in_replay: bool):
    fn = gioco.gioca
    params = set(inspect.signature(fn).parameters)
    kwargs = {}

    if 'stop_check' in params:
        kwargs['stop_check'] = stop_flag

    if 'callback_snapshot' in params:
        kwargs['callback_snapshot'] = callback_partita if in_replay else None

    if 'callback_partita' in params:
        kwargs['callback_partita'] = callback_partita if in_replay else None

    if 'callback_log' in params:
        kwargs['callback_log'] = None
    if 'callback_riga' in params:
        kwargs['callback_riga'] = None

    if 'mazzo' in params:
        kwargs['mazzo'] = list(getattr(gioco, '_mazzo_orig',
                                       getattr(gioco, 'mazzo', [])))

    if 'lookahead' in params and 'mazzo' in params:
        kwargs['lookahead'] = getattr(gioco, 'LOOKAHEAD', 2)

    if 'giocatore_inizia' in params:
        kwargs['giocatore_inizia'] = 0

    return fn(**kwargs)


def _costruisci_gioco(game_class, semi, valori, lookahead, mazzo_fisso, n_round, params=None):
    init_params = set(inspect.signature(game_class.__init__).parameters) - {'self'}
    kwargs = {}

    if 'semi' in init_params:
        kwargs['semi'] = semi
    elif 'SEMI' in init_params:
        kwargs['SEMI'] = semi

    if 'valori' in init_params:
        kwargs['valori'] = valori
    elif 'VALORI' in init_params:
        kwargs['VALORI'] = valori

    if 'lookahead' in init_params:
        kwargs['lookahead'] = lookahead

    if 'mazzo_fisso' in init_params:
        kwargs['mazzo_fisso'] = mazzo_fisso

    if 'ok_mostra' in init_params:
        kwargs['ok_mostra'] = False

    if 'callback_log' in init_params:
        kwargs['callback_log'] = None

    if 'n_round' in init_params:
        kwargs['n_round'] = n_round

    # Ogni altro parametro di __init__ con lo stesso nome di un input di
    # GIOCO_INFO riceve il valore scelto nella GUI (es. carte_pescate).
    for chiave in init_params - set(kwargs):
        if params and chiave in params and not chiave.startswith('_'):
            kwargs[chiave] = params[chiave]

    gioco = game_class(**kwargs)
    from core.opzioni_arresto import applica
    applica(gioco, params)      # soglie di arresto scelte nella pagina del gioco
    return gioco


def _leggi_vittoria(game_class) -> int:
    globali_modulo = getattr(game_class.__init__, '__globals__', {})
    info = globali_modulo.get('GIOCO_INFO', {})
    out = info.get('output')
    if out:
        return getattr(out, 'vittoria', 0)
    return 0


def _is_deterministico(game_class) -> bool:
    globali_modulo = getattr(game_class.__init__, '__globals__', {})
    info = globali_modulo.get('GIOCO_INFO', {})

    if info:
        input_list = info.get('input', [])
        chiavi = [p.get('chiave') for p in input_list if isinstance(p, dict)]
        return 'lookahead_max' not in chiavi

    params = inspect.signature(game_class.__init__).parameters
    return 'lookahead' not in params


# =========================================================
# GAME ENGINE
# =========================================================

class GameEngine:

    def __init__(self, game_class, semi, valori, deterministico=None):
        self.game_class     = game_class
        self.semi           = semi
        self.valori         = valori
        self._vittoria      = _leggi_vittoria(game_class)
        self.deterministico = deterministico if deterministico is not None \
                              else _is_deterministico(game_class)

    # -----------------------------------------------------

    def _genera_mazzi(self, n, mazzo_fisso, generator_fn=None, seme=None, stop_flag=None):
        """
        Genera ``n`` mazzi mescolati. Con ``seme`` i mazzi sono riproducibili:
        il mescolamento predefinito usa ``random.Random(seme)``; un
        ``generator_fn`` del gioco usa il modulo ``random`` globale, che
        ``run`` ha già inizializzato con lo stesso seme. Con ``stop_flag`` si
        ferma alla richiesta di stop (100000 mazzi chiedono più di un secondo,
        un milione più di dieci): l'analisi poi non gioca nessuna partita.
        """
        if mazzo_fisso:
            return [list(mazzo_fisso)]

        rng = random.Random(seme) if seme is not None else random
        mazzi = []
        for i in range(n):
            if stop_flag and i % 500 == 0 and stop_flag():
                break
            if generator_fn:
                mazzi.append(generator_fn())
            else:
                m = list(itertools.product(self.valori, self.semi))
                rng.shuffle(m)
                mazzi.append(m)
        return mazzi

    # -----------------------------------------------------

    def _emit_final_snapshot(self, gioco, result, callback_partita):
        if not callback_partita or not hasattr(gioco, "_build_snapshot"):
            return

        try:
            if result.vinto:
                label = tr("Vinto!")
            else:
                label = tr("Perso ({n} resti)", n=result.valore)

            callback_partita(gioco._build_snapshot(label))

        except Exception:
            pass

    # -----------------------------------------------------

    def _statistiche_livello(self, esiti, durata, lk_key) -> dict:
        """
        Riga della scheda Statistiche per un livello di look-ahead.

        Oltre alle metriche storiche (media/std/min/max sulle sole sconfitte)
        contiene l'intervallo di Wilson al 95% della % di vittorie
        (``pct_min``/``pct_max``), media e mediana su tutte le partite
        (vittorie comprese col loro valore, 0 per convenzione) e le partite
        necessarie per un margine di ±2 punti (``partite_2pt``).
        """
        n_es  = len(esiti)
        v     = self._vittoria
        vinte = esiti.count(v) if v is not None else 0

        # sconfitte = partite non vinte (valore diverso dalla vittoria)
        sconfitte = [x for x in esiti if x != v]
        numerici  = [x for x in esiti if isinstance(x, (int, float))]

        if v is not None:
            pct_min, pct_max = intervallo_wilson(vinte, n_es)
            partite_2pt = partite_per_margine(vinte, n_es, 2.0)
        else:
            pct_min = pct_max = partite_2pt = None

        return {
            'lookahead': lk_key,
            'n': n_es,
            'tempo': durata,
            'vinte': vinte,
            'pct_vinte': 100 * vinte / n_es,
            'pct_min': pct_min,
            'pct_max': pct_max,
            # media/std/min/max calcolati sulle sole sconfitte
            # (escludono le vittorie per non distorcere i valori)
            'media': mean(sconfitte) if sconfitte else 0,
            'std':   stdev(sconfitte) if len(sconfitte) > 1 else 0,
            'vmin':  min(sconfitte) if sconfitte else None,
            'vmax':  max(sconfitte) if sconfitte else None,
            # su tutte le partite: le vittorie valgono il loro valore (0)
            'media_tutte':   mean(numerici) if numerici else None,
            'mediana_tutte': mediana(numerici),
            'partite_2pt':   partite_2pt,
        }

    @staticmethod
    def _confronto_appaiato(vinte_prec, vinte_qui) -> dict:
        """
        Confronto mazzo per mazzo tra il livello precedente e questo:
        quanti mazzi vince solo questo livello, solo il precedente, tutti e
        due, e il p del test di McNemar sui casi discordanti. Se un livello è
        stato fermato a metà si confrontano solo i mazzi giocati da entrambi.
        """
        coppie = list(zip(vinte_prec, vinte_qui))
        solo_qui  = sum(1 for a, b in coppie if b and not a)
        solo_prec = sum(1 for a, b in coppie if a and not b)
        entrambi  = sum(1 for a, b in coppie if a and b)
        p, metodo = mcnemar(solo_prec, solo_qui)
        if solo_qui == solo_prec:
            esito = testi("nessuna differenza")
        elif p < ALFA:
            esito = testi("migliora (significativo)") if solo_qui > solo_prec \
                else testi("peggiora (significativo)")
        else:
            esito = testi("differenza non significativa")
        return {
            'solo_qui':  solo_qui,
            'solo_prec': solo_prec,
            'entrambi':  entrambi,
            'nessuno':   len(coppie) - solo_qui - solo_prec - entrambi,
            'p_mcnemar': p,
            'metodo_mcnemar': metodo,
            'esito_confronto': esito,
        }

    # -----------------------------------------------------

    def _aggiorna_notevoli(self, notevoli, val, mazzo_orig, lk, n_round=None):
        v = self._vittoria

        # Prima partita vinta trovata - salva anche lk con cui è stata vinta
        if val == v and notevoli['vinta'][1] is None:
            notevoli['vinta'] = [val, mazzo_orig, lk, n_round]

        # Migliore sconfitta (valore più basso tra le partite non vinte)
        if val != v:
            if val < notevoli['migliore'][0]:
                notevoli['migliore'] = [val, mazzo_orig, lk, n_round]

        # Peggiore sconfitta (valore più alto tra le partite non vinte)
        if val != v and val > notevoli['peggiore'][0]:
            notevoli['peggiore'] = [val, mazzo_orig, lk, n_round]

    @staticmethod
    def _dati_notevole(tipo, notevoli, lk, ciclo_nr) -> tuple:
        """Tupla del mazzo notevole: (tipo, mazzo, lk); nel ciclo sui ribaltamenti
        anche la storia (None) e n_round, per rigiocarlo con gli stessi ribaltamenti."""
        voce = notevoli[tipo]
        if ciclo_nr:
            return (tipo, voce[1], lk, None, voce[3])
        return (tipo, voce[1], lk)

    # -----------------------------------------------------

    @staticmethod
    def seme_casuale() -> int:
        """Seme scelto a caso (positivo, comodo da riscrivere a mano)."""
        return random.SystemRandom().randrange(1, 1_000_000_000)

    def run(
        self,
        params,
        callback_partita=None,
        callback_stat=None,
        callback_progresso=None,
        callback_distribuzione=None,
        callback_mazzo_vinto=None,
        callback_fine=None,
        stop_flag=None,
        generator_fn=None,
    ):
        """
        Gioca ``params['n_partite']`` mazzi per ogni livello di look-ahead.

        ``params['_seme']`` (facoltativo, intero) rende l'analisi
        riproducibile: i mazzi e ogni uso del modulo ``random`` durante
        l'analisi partono da quel seme. Senza, il seme è scelto a caso; in
        entrambi i casi è riportato in ogni riga di ``callback_stat``
        (chiave ``seme``). Lo stato del modulo ``random`` è ripristinato alla
        fine. Nel replay (``_mazzo_fisso``) il seme non si usa.

        I giochi ``S_`` del wizard seguono le opzioni «Sbircia il tallone» e «Sbircia
        gli scarti» (menu Opzioni, ``core/motori_bt.py::copri_tallone``), lette
        all'avvio.

        ``params['_motore']`` (facoltativo, id di ``core.motori_bt.MOTORI``, campo
        «Motore» dei parametri) fa giocare questa analisi a un gioco ``S_`` del wizard
        con quel motore di backtracking invece di quello del gioco, senza toccare
        né la classe né il file (``core.motori_bt.classe_con_motore``). Nei giochi
        che possono usare i motori ogni riga di ``callback_stat`` ha la chiave
        ``motore`` (la sigla del motore usato, es. «BTR»).
        """
        if hasattr(self.game_class, "_carte_tallone") and hasattr(self.game_class, "_valuta"):
            from core.motori_bt import copri_tallone, sbircia_scarti, sbircia_tallone
            copri_tallone(self.game_class)
            self.game_class.SBIRCIA_TALLONE = sbircia_tallone()
            self.game_class.SBIRCIA_SCARTI = sbircia_scarti()

        classe_gioco = self.game_class
        self._motore = None
        if not self.deterministico:
            from core.motori_bt import classe_con_motore, giocabile_dai_motori, motore_della_classe
            if giocabile_dai_motori(classe_gioco):
                if params.get('_motore'):
                    self.game_class = classe_con_motore(classe_gioco, params['_motore'])
                self._motore = motore_della_classe(self.game_class)
        try:
            return self._run_con_seme(params, callback_partita, callback_stat,
                                      callback_progresso, callback_distribuzione,
                                      callback_mazzo_vinto, callback_fine, stop_flag,
                                      generator_fn)
        finally:
            self.game_class = classe_gioco

    def _run_con_seme(self, params, callback_partita, callback_stat,
                      callback_progresso, callback_distribuzione,
                      callback_mazzo_vinto, callback_fine, stop_flag, generator_fn):
        """Inizializza il modulo ``random`` col seme dell'analisi e gioca."""
        if params.get('_mazzo_fisso'):
            return self._run(params, None, callback_partita, callback_stat,
                             callback_progresso, callback_distribuzione,
                             callback_mazzo_vinto, callback_fine, stop_flag,
                             generator_fn)

        seme = params.get('_seme')
        seme = int(seme) if seme not in (None, '') else self.seme_casuale()
        stato_random = random.getstate()
        random.seed(seme)
        try:
            return self._run(params, seme, callback_partita, callback_stat,
                             callback_progresso, callback_distribuzione,
                             callback_mazzo_vinto, callback_fine, stop_flag,
                             generator_fn)
        finally:
            random.setstate(stato_random)

    def _run(self, params, seme, callback_partita, callback_stat,
             callback_progresso, callback_distribuzione,
             callback_mazzo_vinto, callback_fine, stop_flag, generator_fn):

        n           = int(params.get('n_partite', 100))
        n_round     = int(params.get('n_round', 1))
        mazzo_fisso = params.get('_mazzo_fisso', None)
        in_replay   = bool(mazzo_fisso)

        if self.deterministico:
            lk_range = [1]
            lk_max   = 1
        else:
            lk_max   = int(params.get('lookahead_max', 1))
            # Nel replay si rigioca solo il livello con cui il mazzo è stato
            # trovato: giocare anche i livelli precedenti mescolerebbe nella
            # scheda Partita le mosse di più partite.
            lk_range = [lk_max] if in_replay else range(1, lk_max + 1)

        # Ciclo sui ribaltamenti: con ``n_round_max`` maggiore di ``n_round`` l'analisi
        # si ripete per ogni valore da ``n_round`` a ``n_round_max`` sugli stessi mazzi.
        # Nel replay si rigioca solo il valore con cui il mazzo è stato trovato.
        nr_max = int(params.get('n_round_max') or n_round)
        nr_range = (list(range(n_round, nr_max + 1))
                    if not in_replay and nr_max > n_round else [n_round])
        ciclo_nr = len(nr_range) > 1
        ha_n_round = 'n_round' in params
        # Nel piano d'analisi il ciclo si ferma al primo valore di n_round con cui
        # (al massimo look-ahead) si vincono tutte le partite: i successivi sarebbero uguali.
        ferma_al_100 = bool(params.get('_ferma_al_100')) and ciclo_nr

        # Ciclo sulle soglie (giochi a punti, attributo ``SOGLIA``): si gioca puntando
        # alla soglia più alta, così di ogni partita si conoscono i punti e le stesse
        # partite valgono per tutte le soglie. Le altre statistiche restano riferite
        # alla soglia del gioco.
        ufficiale = getattr(self.game_class, 'SOGLIA', None)
        soglie = []
        if ufficiale is not None and params.get('soglia_a') and not in_replay:
            da, a = int(params.get('soglia_da', 1)), int(params['soglia_a'])
            soglie = list(range(da, a + 1, max(1, int(params.get('soglia_passo', 1)))))
            puntata = max([ufficiale] + soglie)

        mazzi = self._genera_mazzi(n, mazzo_fisso, generator_fn, seme, stop_flag)

        hist_vittorie = {}
        hist_tempi    = {}
        hist_carte    = {}   # {lk: {valore: conteggio}} per giochi non-deterministici

        notevoli = {
            'vinta':    [None, None],
            'migliore': [float('inf'), None],
            'peggiore': [-1, None],
        }

        esiti_ultimo = []
        vinte_prec   = None   # vittorie per mazzo del livello precedente

        # Un solo ciclo sulle coppie (ribaltamenti, look-ahead): sugli stessi mazzi
        livelli = [(nr, lk) for nr in nr_range for lk in lk_range]
        n_lk = len(lk_range)
        lk_sufficiente = False
        ferma_lk1 = not self.deterministico and not in_replay and n_lk > 1 and not soglie

        for i_liv, (n_round, lk) in enumerate(livelli):
            if n_lk > 1 and i_liv % n_lk == 0:
                vinte_prec = None   # il confronto appaiato è tra livelli dello stesso n_round
                lk_sufficiente = False

            if stop_flag and stop_flag():
                break

            # Un look-ahead ha vinto tutte le partite: i livelli successivi sono inutili
            # (solo giochi S_, non nel replay). Si passa al prossimo n_round.
            if lk_sufficiente:
                if callback_progresso:
                    callback_progresso((i_liv + 1) * len(mazzi), len(mazzi) * len(livelli))
                continue
            esiti = []
            punti = []                 # punti di ogni partita, per il ciclo sulle soglie
            memoria.azzera_picco()     # il picco della memoria è quello del livello
            t0 = time.perf_counter()

            for idx, mazzo in enumerate(mazzi):

                if stop_flag and stop_flag():
                    break

                gioco = _costruisci_gioco(
                    self.game_class, self.semi, self.valori, lk, mazzo, n_round, params
                )

                if soglie:
                    gioco.SOGLIA = puntata
                raw = _chiama_gioca(gioco, stop_flag, callback_partita, in_replay)

                result = _normalize_result(raw, self._vittoria)

                assert isinstance(result, GameResult)

                val = result.valore
                if soglie:
                    punti.append(puntata - val)
                    val = max(0, ufficiale - punti[-1])
                esiti.append(val)

                # Accumula distribuzione carte per lookahead corrente
                if not in_replay and (not self.deterministico or ciclo_nr):
                    lk_bucket = hist_carte.setdefault((lk, n_round), {})
                    lk_bucket[val] = lk_bucket.get(val, 0) + 1

                if in_replay:
                    self._emit_final_snapshot(gioco, result, callback_partita)

                if not mazzo_fisso:
                    mo = list(getattr(gioco, '_mazzo_orig', mazzo))
                    self._aggiorna_notevoli(notevoli, val, mo, lk, n_round)

                if callback_progresso:
                    callback_progresso(
                        idx + 1 + i_liv * len(mazzi),
                        len(mazzi) * len(livelli)
                    )

            durata = time.perf_counter() - t0
            vinte  = esiti.count(self._vittoria)
            lk_key = lk if not self.deterministico else '-'

            hist_vittorie[(lk_key, n_round)] = vinte
            hist_tempi[(lk_key, n_round)]    = round(durata, 2)
            esiti_ultimo          = esiti

            if callback_stat and esiti:
                riga = self._statistiche_livello(esiti, durata, lk_key)
                riga['seme'] = seme
                if soglie:
                    riga['soglie'] = valuta_soglie(punti, soglie)
                    riga['soglia_gioco'] = ufficiale
                if ha_n_round:
                    riga['n_round'] = n_round
                if ciclo_nr:
                    riga['ciclo_round'] = True
                if self._motore is not None:
                    from core.motori_bt import MOTORI
                    riga['motore'] = MOTORI[self._motore].sigla
                misura = memoria.processo_mb()
                riga['memoria_mb'] = misura[1] if misura else None

                # Confronto appaiato con il livello precedente: i mazzi sono
                # gli stessi, quindi si confrontano mazzo per mazzo.
                vinte_qui = [v == self._vittoria for v in esiti]
                if ((not self.deterministico or ciclo_nr) and vinte_prec is not None
                        and self._vittoria is not None):
                    riga.update(self._confronto_appaiato(vinte_prec, vinte_qui))
                    if n_lk == 1:
                        riga['confronto_su'] = 'ribaltamenti'
                vinte_prec = vinte_qui

                if ferma_lk1 and vinte == len(mazzi) and self._vittoria is not None:
                    lk_sufficiente = True
                    riga['lk_sufficiente'] = True   # vinte tutte con questo look-ahead: oltre è inutile
                    if ferma_al_100 and i_liv < len(livelli) - 1:
                        riga['ciclo_fermato'] = True
                        callback_stat(riga)
                        if callback_progresso:
                            callback_progresso(len(mazzi) * len(livelli), len(mazzi) * len(livelli))
                        break
                if (ferma_al_100 and i_liv % n_lk == n_lk - 1 and vinte == len(mazzi)
                        and self._vittoria is not None and i_liv < len(livelli) - 1):
                    riga['ciclo_fermato'] = True    # tutte vinte: i ribaltamenti successivi non si giocano
                    callback_stat(riga)
                    if callback_progresso:
                        callback_progresso(len(mazzi) * len(livelli), len(mazzi) * len(livelli))
                    break

                callback_stat(riga)

        if callback_distribuzione and not mazzo_fisso:

            if not self.deterministico or ciclo_nr:
                # Una serie per ogni livello di lookahead (e, nel ciclo sui
                # ribaltamenti, per ogni valore di n_round), con colori distinti.
                # L'istogramma mostra la distribuzione delle carte rimaste
                # (stesso formato dei giochi D_*) separato per serie.
                _COLORI_LK = ['#5b9bd5', '#e8a838', '#5dcaa5', '#e05c5c', '#a07cc5',
                              '#7ec8c8', '#d98ab3', '#9bbf5a', '#c9a27a', '#8aa0b8']
                for i, chiave_s in enumerate(sorted(hist_carte)):
                    lk_k, nr_k = chiave_s
                    if self.deterministico:
                        label = f'R {nr_k}'
                    elif ciclo_nr:
                        label = f'LK {lk_k} · R {nr_k}'
                    else:
                        label = f'LK {lk_k}'
                    colore = _COLORI_LK[i % len(_COLORI_LK)]
                    callback_distribuzione(label, hist_carte[chiave_s], colore)

            else:
                dist = {}
                for e in esiti_ultimo:
                    dist[e] = dist.get(e, 0) + 1

                callback_distribuzione(
                    getattr(self.game_class, '__name__', 'Gioco'),
                    dist,
                    ''
                )

        if not mazzo_fisso and callback_mazzo_vinto:
            if notevoli['vinta'][1] is not None:
                lk_v = notevoli['vinta'][2] if len(notevoli['vinta']) > 2 else 1
                callback_mazzo_vinto(self._dati_notevole('vinta', notevoli, lk_v, ciclo_nr))

            if notevoli['migliore'][1] is not None:
                lk_m = notevoli['migliore'][2] if len(notevoli['migliore']) > 2 else 1
                callback_mazzo_vinto(self._dati_notevole('migliore', notevoli, lk_m, ciclo_nr))

            if notevoli['peggiore'][1] is not None:
                lk_p = notevoli['peggiore'][2] if len(notevoli['peggiore']) > 2 else 1
                callback_mazzo_vinto(self._dati_notevole('peggiore', notevoli, lk_p, ciclo_nr))

        if callback_fine:
            callback_fine()