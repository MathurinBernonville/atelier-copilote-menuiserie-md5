import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("DB_PATH", ROOT / "backend" / "copilote.db"))
RAW = ROOT / "data" / "raw"
# Date de référence des alertes. Surchargeable pour rejouer une démo.
TODAY = os.getenv("COPILOTE_TODAY")  # AAAA-MM-JJ, sinon date du jour
# Devis validés par Bruno : base séparée, pour qu'un `build_db` ne les efface jamais.
VALIDES_PATH = Path(os.getenv("VALIDES_PATH", DB_PATH.with_name(DB_PATH.stem + "_valides.db")))
