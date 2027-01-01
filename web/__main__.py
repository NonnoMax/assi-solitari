"""Avvio della versione web: ``python -m web [--porta N] [--senza-browser]``."""
import sys

from web.server import main

if __name__ == "__main__":
    sys.exit(main())
