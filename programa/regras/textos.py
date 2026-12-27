"""Textos associados: um só registro, usado por várias questões (D9)."""

import re

from programa.regras.texto import sem_marcas


def resumo(texto, tamanho=160):
    """Começo do texto, em uma linha, para as listas."""
    corrido = re.sub(r"\s+", " ", sem_marcas(texto)).strip()
    return corrido if len(corrido) <= tamanho else corrido[: tamanho - 1].rstrip() + "…"


def apagar_sem_uso(con):
    con.execute(
        "DELETE FROM texto_associado WHERE NOT EXISTS"
        " (SELECT 1 FROM questao WHERE questao.texto = texto_associado.id)"
    )
