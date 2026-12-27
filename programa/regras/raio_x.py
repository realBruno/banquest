"""Raio-X da banca: o que mais cai nas provas que estão no programa, por matéria e assunto, ano a ano.

As contas usam as questões objetivas das provas escolhidas (banca, órgão, cargo e anos), sem repetir a que
aparece em mais de uma prova. As anuladas contam: caíram na prova. A matéria e o assunto de quase todas
foram dados pelo próprio programa; por isso o resultado diz quantas têm assunto. PROVISORIO: ver DUVIDAS #56
"""

import json
import random
from collections import defaultdict

from programa.regras import cadernos
from programa.regras.erros import ErroDeUso
from programa.regras.filtro import _Arvore
from programa.regras.texto import chave

ANOS_NA_TABELA = 10
_QUESTOES = """FROM prova p JOIN questao_prova qp ON qp.prova = p.id JOIN questao q ON q.codigo = qp.questao
               WHERE p.id IN (SELECT value FROM json_each(?)) AND q.oculta = 0 AND q.tipo <> 'discursiva'"""
QUAIS = {"nao_resolvidas": "Só as que ainda não resolvi", "erradas": "Só as que errei por último", "todas": "Todas"}


def valores(con):
    """As bancas que têm provas, das com mais questões para as com menos, e os anos."""
    bancas = [dict(r) for r in con.execute(
        """SELECT p.banca AS nome, count(DISTINCT p.id) AS provas, count(DISTINCT qp.questao) AS questoes, min(p.ano) AS de, max(p.ano) AS ate
           FROM prova p JOIN questao_prova qp ON qp.prova = p.id WHERE p.excluida_em IS NULL AND p.banca <> ''
           GROUP BY p.banca ORDER BY questoes DESC, p.banca""")]
    return {"bancas": bancas, "quais": QUAIS}


def _texto(valor, nome):
    if valor in (None, ""):
        return ""
    if not isinstance(valor, str):
        raise ErroDeUso("O recorte do raio-X não é válido.", codigo="recorte", campos=[nome])
    return valor


def conferir(recorte):
    r = recorte if isinstance(recorte, dict) else {}
    saida = {c: _texto(r.get(c), c).strip() for c in ("banca", "orgao", "cargo")}
    for c in ("de", "ate"):
        v = r.get(c)
        if v is not None and type(v) is not int:
            raise ErroDeUso("O ano não é válido.", codigo="recorte", campos=[c])
        saida[c] = v
    if saida["de"] and saida["ate"] and saida["de"] > saida["ate"]:
        raise ErroDeUso("O primeiro ano vem depois do último.", fazer="Troque os anos.", codigo="recorte", campos=["de"])
    return saida


def _provas(con, r):
    """As provas do recorte. Órgão e cargo: todas as palavras, em qualquer ordem, sem ligar para acentos."""
    sql, v = "SELECT id, orgao, cargo, ano FROM prova WHERE excluida_em IS NULL", []
    for parte, valor in (("banca = ?", r["banca"]), ("ano >= ?", r["de"]), ("ano <= ?", r["ate"])):
        if valor:
            sql, v = f"{sql} AND {parte}", [*v, valor]
    achadas = con.execute(sql, v).fetchall()
    for campo in ("orgao", "cargo"):
        palavras = chave(r[campo]).split()
        if palavras:
            achadas = [p for p in achadas if all(x in chave(p[campo]) for x in palavras)]
    return achadas


def montar(con, recorte):
    r = conferir(recorte)
    provas = _provas(con, r)
    ids = json.dumps([p["id"] for p in provas])
    ano_de = {p["id"]: p["ano"] for p in provas}
    arvore = _Arvore(con)

    def novo():
        return {"questoes": 0, "provas": set(), "vezes": 0, "anos": defaultdict(int), "certas": 0, "feitas": 0}

    nos, com_assunto = defaultdict(novo), 0
    lugar = {}

    def onde(no):
        """(matéria, assunto logo abaixo dela) de um nó. O que está fundo na árvore conta no assunto de cima."""
        if no not in lugar:
            materia, acima = arvore.materia(no) if no is not None else None, no
            while acima is not None and acima != materia and arvore.pai.get(acima) != materia:
                acima = arvore.pai[acima]
            lugar[no] = (materia, acima if acima != materia else None)
        return lugar[no]

    def somar(no, fazer):
        materia, assunto = onde(no)
        fazer(nos[materia, None])
        if assunto is not None:
            fazer(nos[materia, assunto])

    todas_provas, vezes = set(), 0
    for no, prova, n in con.execute(f"SELECT q.no, p.id, count(*) {_QUESTOES} GROUP BY q.no, p.id", (ids,)):
        def na_prova(d, prova=prova, n=n):
            d["provas"].add(prova)
            d["vezes"] += n

        somar(no, na_prova)
        todas_provas.add(prova)
        vezes += n
    total, por_ano = 0, defaultdict(int)
    for no, n in con.execute(f"SELECT no, count(*) FROM (SELECT DISTINCT q.codigo, q.no {_QUESTOES}) GROUP BY no", (ids,)):
        somar(no, lambda d, n=n: d.__setitem__("questoes", d["questoes"] + n))
        total += n
        com_assunto += n if onde(no)[1] is not None else 0
    for no, ano, n in con.execute(f"SELECT no, ano, count(*) FROM (SELECT DISTINCT q.codigo, q.no, p.ano {_QUESTOES}) GROUP BY no, ano", (ids,)):
        def no_ano(d, ano=ano, n=n):
            d["anos"][ano] += n

        somar(no, no_ano)
        por_ano[ano] += n
    for no, certas, feitas in con.execute(
        f"""SELECT q.no, sum(r.resultado = 'certa'), count(*) FROM resposta r JOIN questao q ON q.codigo = r.questao
            WHERE r.resultado IN ('certa', 'errada') AND r.questao IN (SELECT qp.questao {_QUESTOES}) GROUP BY q.no""", (ids,)):
        def feito(d, certas=certas, feitas=feitas):
            d["certas"] += certas
            d["feitas"] += feitas

        somar(no, feito)

    anos = sorted(por_ano)[-ANOS_NA_TABELA:]

    def linha(no, d, de):
        return {
            "id": no or 0, "nome": arvore.nome[no] if no else "Sem matéria", "questoes": d["questoes"],
            "parte": round(100 * d["questoes"] / de, 1) if de else 0.0, "provas": len(d["provas"]),
            "por_prova": round(d["vezes"] / len(d["provas"]), 1) if d["provas"] else 0.0,
            "anos": [round(100 * d["anos"][a] / por_ano[a], 1) if d["anos"][a] else 0 for a in anos],
            "acerto": round(100 * d["certas"] / d["feitas"], 1) if d["feitas"] else None, "respostas": d["feitas"],
        }

    ordem = lambda x: (-x["questoes"], chave(x["nome"]))  # noqa: E731
    linhas = []
    for (materia, assunto), d in nos.items():
        if assunto is not None:
            continue
        filhas = [linha(a, x, d["questoes"]) for (m, a), x in nos.items() if m == materia and a is not None]
        linhas.append(linha(materia, d, total) | {"assuntos": sorted(filhas, key=ordem)})
    linhas.sort(key=ordem)
    return {
        "recorte": r, "questoes": total, "provas": len(todas_provas), "orgaos": len({p["orgao"] for p in provas if p["id"] in todas_provas}),
        "de": min((ano_de[p] for p in todas_provas), default=None), "ate": max((ano_de[p] for p in todas_provas), default=None),
        "por_prova": round(vezes / len(todas_provas), 1) if todas_provas else 0.0,
        "com_assunto": com_assunto, "sem_materia": nos[None, None]["questoes"] if (None, None) in nos else 0,
        "anos": [{"ano": a, "questoes": por_ano[a]} for a in anos], "linhas": linhas,
    }


def _codigos(con, recorte, no, quais):
    if quais not in QUAIS:
        raise ErroDeUso("Esta escolha não existe.", codigo="quais")
    ids = json.dumps([p["id"] for p in _provas(con, conferir(recorte))])
    sql, v = f"SELECT DISTINCT q.codigo {_QUESTOES} AND q.situacao <> 'anulada' AND q.resposta IS NOT NULL", [ids]
    if no:
        arvore = _Arvore(con)
        if no not in arvore.nome:
            raise ErroDeUso("Esta matéria não existe mais.", codigo="no")
        sql, v = f"{sql} AND q.no IN (SELECT value FROM json_each(?))", [*v, json.dumps(arvore.ramo(no))]
    if quais == "nao_resolvidas":
        sql += " AND q.codigo NOT IN (SELECT questao FROM resposta)"
    elif quais == "erradas":
        from programa.regras.revisao import PENDENTES

        sql += f" AND q.codigo IN ({PENDENTES})"
    return [r[0] for r in con.execute(f"{sql} ORDER BY q.codigo", v)]


def quantas(con, recorte, no, quais):
    return {"total": len(_codigos(con, recorte, no, quais))}


def caderno(con, recorte, no, quais, quantidade, nome, pasta=None):
    """Caderno com questões sorteadas do recorte. Sem matéria escolhida, a divisão entre as matérias sai do
    próprio sorteio: a que cai mais vem mais."""
    codigos = _codigos(con, recorte, no, quais)
    if not codigos:
        raise ErroDeUso("Nenhuma questão para este caderno.", fazer="Escolha “Todas” ou outro recorte.", codigo="vazio")
    if type(quantidade) is not int or quantidade < 1:
        raise ErroDeUso("Escolha quantas questões o caderno vai ter.", codigo="quantidade", campos=["quantidade"])
    if quantidade < len(codigos):
        codigos = random.sample(codigos, quantidade)
    return {"caderno": cadernos.de_codigos(con, nome, codigos, pasta), "questoes": len(codigos)}
