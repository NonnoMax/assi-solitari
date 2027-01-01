class EngineCallbacks:
    def __init__(
        self,
        partita=None,
        stat=None,
        progresso=None,
        distribuzione=None,
        mazzo_vinto=None,
        fine=None,
        stop=None,
    ):
        self.partita = partita
        self.stat = stat
        self.progresso = progresso
        self.distribuzione = distribuzione
        self.mazzo_vinto = mazzo_vinto
        self.fine = fine
        self.stop = stop or (lambda: False)