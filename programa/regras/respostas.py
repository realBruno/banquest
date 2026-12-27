"""Respostas: o registro do que o usuário marcou e o resultado recalculado.

A resolução (resolucao.py), a troca de gabarito, a exclusão de prova e a cópia de
segurança dependem destas regras.
"""

import re

from programa.regras import cartoes
from programa.regras.banco import em_lotes, gravacao, marcas
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.tempo import carimbo

# Resultado de uma resposta conforme a questão está agora.
_RESULTADO = """
CASE
  WHEN q.situacao = 'anulada' THEN 'anulada'
  WHEN q.tipo = 'discursiva' THEN 'feita'
  WHEN q.resposta IS NULL THEN 'sem_gabarito'
  WHEN q.resposta = resposta.alternativa THEN 'certa'
  ELSE 'errada'
END
"""


def conferir_chave(chave):
    """A chave vem do aparelho: letras, números e hífen, de 8 a 64."""
    if chave is not None and (not isinstance(chave, str) or not re.fullmatch(r"[A-Za-z0-9-]{8,64}", chave)):
        raise ErroDeUso("O pedido chegou com uma identificação inválida.", fazer="Tente de novo.", codigo="chave")
    return chave


def ja_enviada(con, chave, questao):
    """A resposta que já entrou com esta chave (o aparelho reenviou sem saber que tinha chegado), ou None."""
    if conferir_chave(chave) is None:
        return None
    linha = con.execute("SELECT id, questao FROM resposta WHERE chave = ?", (chave,)).fetchone()
    if linha and linha["questao"] != questao:
        raise ErroDeUso("O pedido chegou com uma identificação já usada.", fazer="Tente de novo.", codigo="chave")
    return linha["id"] if linha else None


def registrar(con, questao, alternativa, tempo=None, origem="previa", data=None, nota=None, caderno=None, chave=None):
    """Grava uma resposta. `nota`: a nota pessoal de 0 a 10 da discursiva feita (D4). `caderno`: onde foi
    dada; as de fora de cadernos ficam sem. `chave`: identificação dada pelo aparelho, única (veja ja_enviada)."""
    conferir_chave(chave)
    q = con.execute("SELECT * FROM questao WHERE codigo = ?", (questao,)).fetchone()
    if not q:
        raise NaoEncontrado("Esta questão")
    if q["situacao"] == "anulada":
        raise ErroDeUso("Esta questão foi anulada e não aceita resposta.", codigo="anulada")
    if q["tipo"] == "discursiva":
        alternativa, resultado = None, "feita"
    else:
        if q["resposta"] is None:
            raise ErroDeUso(
                "Esta questão ainda está sem gabarito e não pode ser resolvida.",
                fazer="Informe o gabarito na página da prova.",
                codigo="sem_gabarito",
            )
        validas = ("C", "E") if q["tipo"] == "certo_errado" else [
            r[0] for r in con.execute("SELECT letra FROM alternativa WHERE questao = ?", (questao,))
        ]
        if alternativa not in validas:
            raise ErroDeUso("Esta alternativa não existe na questão.", codigo="alternativa")
        resultado = "certa" if alternativa == q["resposta"] else "errada"
    if nota is not None and (q["tipo"] != "discursiva" or type(nota) is not int or not 0 <= nota <= 10):
        raise ErroDeUso("A nota vai de 0 a 10 e só vale para a discursiva.", codigo="nota")
    if tempo is not None and (type(tempo) is not int or tempo < 0):
        tempo = None
    data = data or carimbo()
    with gravacao(con):
        cursor = con.execute(
            "INSERT INTO resposta (questao, alternativa, resultado, data, tempo, origem, nota, caderno, chave)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (questao, alternativa, resultado, data, tempo, origem, nota, caderno, chave),
        )
        cartoes.anotar(con, questao, cursor.lastrowid, resultado, data)
    return cursor.lastrowid


def recalcular(con, questoes):
    """Corrige de novo as respostas antigas (D2). Devolve quantas mudaram, por questão."""
    mudaram = {}
    with gravacao(con):
        for lote in em_lotes(questoes):
            linhas = con.execute(
                f"""SELECT resposta.id, resposta.questao, {_RESULTADO} AS novo
                    FROM resposta JOIN questao q ON q.codigo = resposta.questao
                    WHERE resposta.questao IN ({marcas(lote)})
                      AND resposta.resultado <> {_RESULTADO}""",
                lote,
            ).fetchall()
            con.executemany(
                "UPDATE resposta SET resultado = ? WHERE id = ?", [(r["novo"], r["id"]) for r in linhas]
            )
            for r in linhas:
                mudaram[r["questao"]] = mudaram.get(r["questao"], 0) + 1
        cartoes.refazer(con, list(mudaram))
    return mudaram


def totais(con, questoes=None):
    """Conta as respostas por resultado. Anuladas e discursivas têm contador próprio (D1, D4)."""
    contagem = {"certa": 0, "errada": 0, "anulada": 0, "sem_gabarito": 0, "feita": 0}
    if questoes is None:
        lotes = [None]
    else:
        lotes = em_lotes(questoes)
    for lote in lotes:
        onde = "" if lote is None else f"WHERE questao IN ({marcas(lote)})"
        for r in con.execute(
            f"SELECT resultado, count(*) FROM resposta {onde} GROUP BY resultado", lote or ()
        ):
            contagem[r[0]] += r[1]
    return contagem
