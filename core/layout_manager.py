# core/layout_manager.py

# =========================================================
# 🎴 CONFIG CARTE
# =========================================================

SEMI_GRAFICI = {
    "c": "♥",  # cuori
    "q": "♦",  # quadri
    "p": "♠",  # picche
    "f": "♣",  # fiori
    "j": "★",  # la carta jolly
}

SEMI_ROSSI = {"c", "q"}

# =========================================================
# 🧠 REGISTRY LAYOUT
# =========================================================

LAYOUT_REGISTRY = {}

def register_layout(tipo, builder):
    LAYOUT_REGISTRY[tipo] = builder


# =========================================================
# 🧠 LAYOUT MANAGER
# =========================================================

class LayoutManager:
    """
    Traduce snapshot logico → nodi UI.
    Qui avviene tutta la formattazione (stringhe carte, colori, ecc.).
    """

    def build(self, snapshot, width, height):
        zones = snapshot.get("zones", {})
        nodi = []
        # print("SNAP INVIATO :", snapshot)
        # print(">>> LayoutManager.build CHIAMATO")

        # =====================================================
        # TABLEAU
        # =====================================================
        if "tableau" in zones:
            zona = zones["tableau"]
            tipo = zona.get("type")
            data = zona.get("data", {})

            # print("TIPO:", tipo)
            # print("DATA KEYS:", data.keys())

            builder = LAYOUT_REGISTRY.get(tipo)

            # print("REGISTRY:", LAYOUT_REGISTRY.keys())

            if builder:
                # nodi.extend(builder(data, width, height))
                nodi.extend(builder(zona, width, height))
            else:
                print("!!! BUILDER NON TROVATO:", tipo)

            # =====================================================
            # 🎨 FORMATTA CARTE (PRIMA degli stack)
            # =====================================================
            self._format_nodi(nodi)

        # =====================================================
        # 🧩 WASTE (pozzo)
        # =====================================================
        if "waste" in zones:
            nodi += self._build_stack(
                zones["waste"].get("data", []),
                x=width - 100,
                y=120,
                spacing=18,
                scoperto=True
            )

        # =====================================================
        # 🧩 STOCK (tallone)
        # =====================================================
        if "stock" in zones:
            nodi += self._build_stack(
                zones["stock"].get("data", []),
                x=20,
                y=120,
                spacing=4,
                scoperto=False
            )

        return nodi

    # =========================================================
    # 🧩 STACK GENERICO
    # =========================================================
    def _build_stack(self, carte, x, y, spacing=10, scoperto=True):
        nodi = []

        for i, carta in enumerate(carte):
            nodo = {
                "carta": self._fmt_carta(carta) if scoperto else "##",
                "x": x,
                "y": y + i * spacing,
                "visibile": True,
                "cliccabile": False
            }

            if scoperto:
                nodo["colore"] = self._colore_carta(carta)

            nodi.append(nodo)

        return nodi

    # =========================================================
    # 🎴 FORMATTA CARTA
    # =========================================================
    def _fmt_carta(self, carta):
        if not carta:
            return ""

        # tuple ('7','c')
        if isinstance(carta, tuple):
            valore, seme = carta
            seme_grafico = SEMI_GRAFICI.get(str(seme).lower(), seme)
            return f"{valore}{seme_grafico}"

        # stringa "7c"
        if isinstance(carta, str) and len(carta) >= 2:
            valore = carta[:-1]
            seme = carta[-1].lower()
            seme_grafico = SEMI_GRAFICI.get(seme, seme)
            return f"{valore}{seme_grafico}"

        return str(carta)

    # =========================================================
    # 🎨 COLORE CARTA
    # =========================================================
    def _colore_carta(self, carta):
        if not carta:
            return None

        if isinstance(carta, tuple):
            return "red" if str(carta[1]).lower() in SEMI_ROSSI else "black"

        if isinstance(carta, str) and len(carta) >= 2:
            seme = carta[-1].lower()
            return "red" if seme in SEMI_ROSSI else "black"

        return None

    # =========================================================
    # 🔄 FORMATTAZIONE MASSIVA NODI
    # =========================================================
    def _format_nodi(self, nodi):
        """
        Converte tuple → stringhe e assegna colore.
        """
        for n in nodi:
            carta = n.get("carta")

            if isinstance(carta, tuple):
                n["colore"] = self._colore_carta(carta)
                n["carta"] = self._fmt_carta(carta)

