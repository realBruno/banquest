"""Coleta de provas e gabaritos nos sites oficiais das bancas (PLANO-MAIS-QUESTOES.md)."""

import os
from pathlib import Path

IDENTIFICADOR = "plataforma-estudo-fontes"


def pasta_padrao():
    """Os PDFs baixados ficam fora da pasta de dados: não entram na cópia de segurança."""
    escolhida = os.environ.get("PLATAFORMA_ESTUDO_FONTES")
    if escolhida:
        return Path(escolhida)
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / IDENTIFICADOR
