"""
core/output_config.py
=====================

Helper per dichiarare la configurazione dell'output di ogni solitario all'interno di GIOCO_INFO["output"].

Utilizzo tipico in un gioco: from core.output_config import OutputConfigBuilder

    GIOCO_INFO = {
        "nome": "Orologio",
        "input": [...],

        "output": (
            OutputConfigBuilder()
            target_valore(0, "Vittoria")
            istogramma("Carte rimaste", "Frequenza")
            metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
            build()

        )

    }

Il dizionario prodotto da .build() viene letto da:
  - ui/main_window.py  → configura il grafico e i pulsanti
  - ui/output_panel.py → decide quali colonne mostrare in Statistiche e come colorare l'istogramma

"""
from core.lingua import testi, tr


# ---------------------------------------------------------------------------
# Metriche disponibili — chiave interna → (intestazione colonna, formato)
# ---------------------------------------------------------------------------
_METRICHE_DISPONIBILI = testi({
    "lookahead":  ("Look-ahead",  "{}"),
    "n_round":    ("Ribaltamenti", "{}"),
    "n":          ("Partite",     "{}"),
    "tempo":      ("Tempo (s)",   "{:.2f}"),
    "vinte":      ("Vinte",       "{}"),
    "pct_vinte":  ("% Vinte",     "{:.1f}%"),
    "media":      ("Media",       "{:.1f}"),
    "std":        ("Std",         "{:.2f}"),
    "vmin":       ("Min",         "{}"),
    "vmax":       ("Max",         "{}"),
    # Metriche aggiunte automaticamente (vedi _METRICHE_AUTOMATICHE)
    "pct_min":       ("IC95 min", "{:.1f}%"),
    "pct_max":       ("IC95 max", "{:.1f}%"),
    "media_tutte":   ("Media tutte", "{:.1f}"),
    "mediana_tutte": ("Mediana tutte", "{:g}"),
    "partite_2pt":   ("Partite ±2pt", "{}"),
    "solo_qui":      ("Solo qui", "{}"),
    "solo_prec":     ("Solo prec.", "{}"),
    "entrambi":      ("Entrambi", "{}"),
    "p_mcnemar":     ("p McNemar",        "{:.3g}"),
    "seme":          ("Seme",             "{}"),
    "motore":        ("Motore",           "{}"),
    "memoria_mb":    ("Memoria MB",       "{:.0f}"),
})

# Spiegazione di ogni colonna, mostrata come suggerimento sull'intestazione
DESCRIZIONI_METRICHE = testi({
    "lookahead": "Livello di look-ahead (- nei giochi deterministici)",
    "n_round": "Numero massimo di ribaltamenti del pozzo (o ridistribuzioni) consentiti nelle partite del livello",
    "n": "Partite giocate",
    "tempo": "Tempo impiegato per il livello, in secondi",
    "vinte": "Partite vinte",
    "pct_vinte": "Percentuale di partite vinte",
    "pct_min": "Estremo inferiore dell'intervallo di confidenza al 95% "
               "della % vinte (Wilson)",
    "pct_max": "Estremo superiore dell'intervallo di confidenza al 95% "
               "della % vinte (Wilson)",
    "media": "Media del risultato sulle sole partite perse",
    "std": "Deviazione standard del risultato sulle sole partite perse",
    "vmin": "Risultato minimo tra le partite perse",
    "vmax": "Risultato massimo tra le partite perse",
    "media_tutte": "Media del risultato su tutte le partite "
                   "(le vinte contano 0)",
    "mediana_tutte": "Mediana del risultato su tutte le partite "
                     "(le vinte contano 0)",
    "partite_2pt": "Partite necessarie perché la % vinte abbia un margine "
                   "di ±2 punti al 95%, stimate dalla % osservata",
    "solo_qui": "Mazzi vinti da questo livello ma non dal precedente",
    "solo_prec": "Mazzi vinti dal livello precedente ma non da questo",
    "entrambi": "Mazzi vinti da questo livello e dal precedente",
    "p_mcnemar": "p del test di McNemar sui mazzi vinti da uno solo dei due "
                 "livelli: sotto 0.05 la differenza è significativa",
    "seme": "Seme dei mazzi: rimettilo nel campo Seme per ripetere "
            "la stessa analisi",
    "motore": "Sigla del motore di backtracking che ha giocato l'analisi "
              "(campo Motore; GIO = il motore standard). Vuota nei giochi "
              "che non possono usare i motori",
    "memoria_mb": "Picco della memoria usata dal programma durante il livello, "
                  "in MB (su Linux il picco del solo livello; altrove il picco "
                  "dall'avvio del programma)",
})

# Metriche che la tabella mostra anche se il gioco non le dichiara in
# .metriche(...): chiave → chiave dopo cui inserirla (None = in fondo).
# Così i giochi esistenti hanno le nuove colonne senza modifiche.
# - pct_min/pct_max: intervallo di confidenza di Wilson al 95%, solo se il
#   gioco mostra pct_vinte;
# - media_tutte/mediana_tutte: carte rimaste su tutte le partite (vittorie
#   comprese), solo se il gioco mostra media;
# - partite_2pt: partite necessarie per un margine di ±2 punti sulla % vinte;
# - solo_qui/solo_prec/entrambi/p_mcnemar: confronto appaiato col livello di
#   look-ahead precedente (vuoto nei giochi D_ e al primo livello);
# - seme: seme dei mazzi, per ripetere la stessa analisi;
# - motore: sigla del motore BT usato (giochi S_ del wizard), per confrontare
#   due analisi con lo stesso seme e motori diversi;
# - memoria_mb: picco della memoria del programma durante il livello.
_METRICHE_AUTOMATICHE = {
    "pct_min":       ("pct_vinte", "pct_vinte"),
    "pct_max":       ("pct_vinte", "pct_min"),
    "media_tutte":   ("media", None),
    "mediana_tutte": ("media", None),
    "partite_2pt":   ("pct_vinte", None),
    "solo_qui":      ("pct_vinte", None),
    "solo_prec":     ("pct_vinte", None),
    "entrambi":      ("pct_vinte", None),
    "p_mcnemar":     ("pct_vinte", None),
    "n_round":       (None, "lookahead"),
    "seme":          (None, None),
    "motore":        (None, "seme"),
    "memoria_mb":    (None, "tempo"),
}

# Colonne del confronto appaiato tra livelli di look-ahead (inutili nei D_)
METRICHE_CONFRONTO = ("solo_qui", "solo_prec", "entrambi", "p_mcnemar")


def _con_metriche_automatiche(chiavi: list) -> list:
    """
    Aggiunge a ``chiavi`` le metriche di ``_METRICHE_AUTOMATICHE`` non già
    presenti, ciascuna se il gioco mostra la metrica da cui dipende.
    """
    risultato = list(chiavi)
    for chiave, (richiede, dopo) in _METRICHE_AUTOMATICHE.items():
        if chiave in risultato:
            continue
        if richiede is not None and richiede not in risultato:
            continue
        if dopo is not None and dopo in risultato:
            risultato.insert(risultato.index(dopo) + 1, chiave)
        else:
            risultato.append(chiave)
    return risultato

# Colonne sempre presenti (non rimovibili)
_COLONNE_FISSE = ["lookahead", "n", "tempo"]


class OutputConfig:
    """
    Oggetto di configurazione prodotto da OutputConfigBuilder.
    Accessibile come dizionario tramite il metodo .as_dict()
    oppure direttamente con gli attributi pubblici.
    """

    def __init__(self, data: dict):
        self._data = data

    # Accesso diretto agli attributi principali
    @property
    def vittoria(self):
        """Valore numerico di vittoria (None se il gioco non ha vittoria)."""
        return self._data.get("vittoria")

    @property
    def vittoria_label(self) -> str:
        """Etichetta testuale del valore di vittoria."""
        return self._data.get("vittoria_label", "Vittoria")

    @property
    def asse_x(self) -> str:
        return self._data.get("asse_x", "Risultato")

    @property
    def asse_y(self) -> str:
        return self._data.get("asse_y", "Frequenza")

    @property
    def metriche(self) -> list:
        """Lista ordinata delle chiavi metriche da mostrare in tabella."""
        return self._data.get("metriche", list(_METRICHE_DISPONIBILI.keys()))

    @property
    def colonne_tabella(self) -> list:
        """
        Lista di tuple (chiave, intestazione, formato) per le colonne
        della tabella Statistiche, nell'ordine dichiarato (intestazioni nella lingua in uso).
        """
        result = []
        for chiave in _con_metriche_automatiche(self.metriche):
            if chiave in _METRICHE_DISPONIBILI:
                intestazione, fmt = _METRICHE_DISPONIBILI[chiave]
                result.append((chiave, tr(intestazione), fmt))
        return result

    @property
    def tableau(self) -> str:
        """
        Restituisce la descrizione del layout visivo del gioco.
        Ritorna una stringa vuota se non definita.
        """
        return self._data.get("tableau", "")

    def as_dict(self) -> dict:
        return dict(self._data)

    def __repr__(self):
        return f"OutputConfig({self._data})"


class OutputConfigBuilder:
    """
    Builder fluent per costruire la configurazione output di un solitario.
    Metodi concatenabili:

        target_valore(valore, label)    → definisce vittoria
        istogramma(asse_x, asse_y)      → etichette del grafico
        metriche(``*chiavi``)               → colonne tabella statistiche
        build()                         → restituisce OutputConfig

    """

    def __init__(self):
        self._data = {
            "vittoria":       None,
            "vittoria_label": "Vittoria",
            "asse_x":         "Risultato",
            "asse_y":         "Frequenza",
            "metriche":       list(_METRICHE_DISPONIBILI.keys()),
        }

    def target_valore(self, valore, label: str = "Vittoria") -> "OutputConfigBuilder":
        """
        Definisce il valore numerico che gioca() restituisce in caso di vittoria.
        Passa valore=None per giochi senza vittoria (es. D_Ferroviere).

        Args:
            valore: il valore restituito da gioca() che indica vittoria
            label:  etichetta mostrata nel tooltip del grafico e nel log
        """
        self._data["vittoria"] = valore
        self._data["vittoria_label"] = label
        return self

    def istogramma(self, asse_x: str, asse_y: str = "Frequenza") -> "OutputConfigBuilder":
        """
        Imposta le etichette degli assi del grafico a barre nel tab Frequenze.

        Args:
            asse_x: titolo dell'asse orizzontale (es. "Carte rimaste")
            asse_y: titolo dell'asse verticale   (es. "Frequenza")
        """
        self._data["asse_x"] = asse_x
        self._data["asse_y"] = asse_y
        return self

    def metriche(self, *chiavi: str) -> "OutputConfigBuilder":
        """
        Specifica quali colonne mostrare nella tabella Statistiche,
        nell'ordine desiderato. Le colonne fisse (lookahead, n, tempo)
        vengono sempre antepposte automaticamente.

        Chiavi valide: vinte, pct_vinte, media, std, vmin, vmax (più quelle
        di _METRICHE_AUTOMATICHE, che la tabella aggiunge comunque da sola)

        Esempio:
            .metriche("vinte", "pct_vinte", "media", "std")
        """
        sconosciute = [k for k in chiavi if k not in _METRICHE_DISPONIBILI]
        if sconosciute:
            raise ValueError(
                f"Metriche sconosciute: {sconosciute}. "
                f"Disponibili: {list(_METRICHE_DISPONIBILI.keys())}"
            )
        # Le colonne fisse sono sempre presenti e sempre prime
        ordinate = _COLONNE_FISSE + [k for k in chiavi if k not in _COLONNE_FISSE]
        self._data["metriche"] = ordinate
        return self

    def tableau(self, layout: str) -> "OutputConfigBuilder":
        """
        Definisce la struttura del tableau umano da rappresentare nel log.
        """
        self._data["tableau"] = layout
        return self

    def build(self) -> OutputConfig:
        """Costruisce e restituisce l'oggetto OutputConfig."""
        return OutputConfig(dict(self._data))


# ---------------------------------------------------------------------------
# Config di default — usata dai giochi che non specificano nulla
# ---------------------------------------------------------------------------
DEFAULT_OUTPUT_CONFIG = (
    OutputConfigBuilder()
    .target_valore(0, "Vittoria")
    .istogramma("Risultato", "Frequenza")
    .metriche("vinte", "pct_vinte", "media", "std", "vmin", "vmax")
    .build()
)
