"""
Le migrazioni del pacchetto non dipendono dal DEFAULT_AUTO_FIELD del progetto.

Un progetto con BigAutoField si vedeva chiedere una migrazione di flexport che
cambiava la chiave primaria di ogni tabella. Le chiavi dei modelli nascono
all'avvio: la prova gira in un processo con le sue impostazioni.
"""

import os
import subprocess
import sys
from pathlib import Path


def test_un_progetto_con_bigautofield_non_chiede_migrazioni_del_pacchetto():
    radice = Path(__file__).resolve().parent.parent
    esito = subprocess.run(
        [sys.executable, "-m", "django", "makemigrations", "flexport", "--check", "--dry-run"],
        cwd=radice,
        env={**os.environ, "DJANGO_SETTINGS_MODULE": "tests.settings_bigautofield", "PYTHONPATH": str(radice)},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert esito.returncode == 0, esito.stdout + esito.stderr
    assert "No changes detected" in esito.stdout
