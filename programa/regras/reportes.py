"""Reportes: as questões em que o usuário viu algo errado (pedido dele em 28/12/2026).

Cada questão tem no máximo um reporte aberto; reportar de novo troca o que estava escrito. Reportar não muda a
questão. Depois da correção, o reporte é marcado como resolvido, com o que foi feito, e fica no histórico.
"""

import json

from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.tempo import carimbo
from programa.regras.texto import limpar, uma_linha

MOTIVOS = {
    "resposta": "A resposta parece errada",
    "texto": "Texto cortado, trocado ou com letras erradas",
    "figura": "Figura faltando ou errada",
    "classificacao": "Matéria ou assunto errado",
    "outro": "Outro problema",
}
MAIOR_TEXTO = 5000

_ABERTO = "resolvido_em IS NULL"
_CAMPOS = "id, questao, motivos, texto, criado_em, resolvido_em, solucao"


def _como_dict(linha):
    return dict(linha) | {"motivos": json.loads(linha["motivos"])}


def _texto(valor, nome):
    if valor is not None and not isinstance(valor, str):
        raise ErroDeUso(f"{nome} não é válido.", codigo="texto")
    texto = limpar(valor or "").strip()
    if len(texto) > MAIOR_TEXTO:
        raise ErroDeUso(f"{nome} passa de {MAIOR_TEXTO} letras.", fazer="Escreva um texto mais curto.", codigo="texto")
    return texto


def aberto(con, questao):
    """O reporte da questão que ainda espera correção, ou None."""
    linha = con.execute(f"SELECT {_CAMPOS} FROM reporte WHERE questao = ? AND {_ABERTO}", (questao,)).fetchone()
    return _como_dict(linha) if linha else None


def quantos(con):
    return con.execute(
        f"SELECT count(*) FROM reporte r CROSS JOIN questao q ON q.codigo = r.questao WHERE r.{_ABERTO} AND q.oculta = 0").fetchone()[0]


def reportar(con, questao, motivos, texto=None):
    if not isinstance(motivos, list) or any(m not in MOTIVOS for m in motivos if isinstance(m, str)) or not all(isinstance(m, str) for m in motivos):
        raise ErroDeUso("O motivo não é válido.", codigo="motivo")
    texto = _texto(texto, "O texto")
    if not motivos and not texto:
        raise ErroDeUso("Falta dizer o que parece errado.", fazer="Marque um motivo ou escreva o que você viu.", codigo="motivo")
    escolhidos = json.dumps([m for m in MOTIVOS if m in motivos])  # sempre na mesma ordem, sem repetir
    with gravacao(con):
        if not con.execute("SELECT 1 FROM questao WHERE codigo = ?", (questao,)).fetchone():
            raise NaoEncontrado("Esta questão")
        con.execute(
            f"""INSERT INTO reporte (questao, motivos, texto, criado_em) VALUES (?, ?, ?, ?)
                ON CONFLICT (questao) WHERE {_ABERTO} DO UPDATE SET motivos = excluded.motivos, texto = excluded.texto""",
            (questao, escolhidos, texto, carimbo()))
    return aberto(con, questao)


def retirar(con, questao):
    """O usuário desistiu do reporte. Os já resolvidos ficam no histórico."""
    with gravacao(con):
        con.execute(f"DELETE FROM reporte WHERE questao = ? AND {_ABERTO}", (questao,))


def _obter(con, reporte):
    linha = con.execute(f"SELECT {_CAMPOS} FROM reporte WHERE id = ?", (reporte,)).fetchone()
    if not linha:
        raise NaoEncontrado("Este reporte")
    return linha


def resolver(con, reporte, solucao=None):
    """Marca como resolvido, com o que foi feito na questão (pode ser "estava certa")."""
    solucao = _texto(solucao, "O que foi feito")
    with gravacao(con):
        if _obter(con, reporte)["resolvido_em"]:
            raise ErroDeUso("Este reporte já estava resolvido.", fazer="Atualize a página.", codigo="resolvido")
        con.execute("UPDATE reporte SET resolvido_em = ?, solucao = ? WHERE id = ?", (carimbo(), solucao, reporte))
    return _como_dict(_obter(con, reporte))


def reabrir(con, reporte):
    with gravacao(con):
        r = _obter(con, reporte)
        if r["resolvido_em"] and aberto(con, r["questao"]):
            raise ErroDeUso("Esta questão já tem outro reporte aberto.", fazer="Use o que está aberto.", codigo="aberto")
        con.execute("UPDATE reporte SET resolvido_em = NULL, solucao = NULL WHERE id = ?", (reporte,))
    return _como_dict(_obter(con, reporte))


def listar(con, resolvidos=False):
    """Os abertos, do mais antigo ao mais novo; os resolvidos, do mais novo ao mais antigo."""
    ordem = "r.resolvido_em DESC, r.id DESC" if resolvidos else "r.criado_em, r.id"
    linhas = con.execute(
        f"""SELECT r.*, q.enunciado, p.id AS prova_id, p.banca, p.orgao, p.cargo, p.ano, p.nome AS prova_nome, qp.numero
            FROM reporte r CROSS JOIN questao q ON q.codigo = r.questao
            LEFT JOIN questao_prova qp ON qp.questao = q.codigo
              AND qp.prova = COALESCE(NULLIF(q.prova_ref, 0), (SELECT min(prova) FROM questao_prova WHERE questao = q.codigo))
            LEFT JOIN prova p ON p.id = qp.prova
            WHERE q.oculta = 0 AND r.resolvido_em IS {"NOT NULL" if resolvidos else "NULL"}
            ORDER BY {ordem}""")  # fmt: skip
    return [{
        "id": r["id"], "questao": r["questao"], "motivos": json.loads(r["motivos"]), "texto": r["texto"],
        "criado_em": r["criado_em"], "resolvido_em": r["resolvido_em"], "solucao": r["solucao"],
        "inicio": uma_linha(r["enunciado"])[:140], "numero": r["numero"], "prova_id": r["prova_id"], "prova_nome": r["prova_nome"],
        "prova": " · ".join(str(x) for x in (r["banca"], r["orgao"], r["cargo"], r["ano"]) if x) if r["prova_id"] else "Questão própria",
    } for r in linhas]  # fmt: skip


def ver(con):
    return {"motivos": MOTIVOS, "abertos": listar(con), "resolvidos": listar(con, resolvidos=True)}
