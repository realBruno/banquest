"""Raio-X da banca: o que mais cai nas provas que estão no programa, por matéria e assunto, ano a ano.

As contas usam as questões objetivas das provas escolhidas (banca, órgão, cargo e anos), sem repetir a que
aparece em mais de uma prova. As anuladas contam: caíram na prova. A matéria e o assunto de quase todas
foram dados pelo próprio programa; por isso o resultado diz quantas têm assunto. PROVISORIO: ver DUVIDAS #56
"""

import json
import random
from collections import Counter, OrderedDict, defaultdict
from functools import lru_cache

from programa.regras import cadernos
from programa.regras.erros import ErroDeUso
from programa.regras.filtro import _Arvore
from programa.regras.texto import chave as chave_do_texto

chave = lru_cache(maxsize=60000)(chave_do_texto)  # os mesmos órgãos e cargos, a cada mudança do recorte

ANOS_NA_TABELA = 10
NOMES_NA_LISTA = 60
_QUESTOES = """FROM prova p JOIN questao_prova qp ON qp.prova = p.id JOIN questao q ON q.codigo = qp.questao
               WHERE p.id IN (SELECT value FROM json_each(?)) AND q.oculta = 0 AND q.tipo <> 'discursiva'"""
_COM_INDICE = """CROSS JOIN questao q INDEXED BY questao_raio_x ON q.codigo = qp.questao
                 WHERE q.oculta = 0 AND q.tipo <> 'discursiva'"""
QUAIS = {"nao_resolvidas": "Só as que ainda não resolvi", "erradas": "Só as que errei por último", "todas": "Todas"}


def valores(con):
    """As bancas que têm provas, das com mais provas para as com menos, e os anos."""
    bancas = [dict(r) for r in con.execute(
        """SELECT banca AS nome, count(*) AS provas, min(ano) AS de, max(ano) AS ate FROM prova
           WHERE excluida_em IS NULL AND banca <> '' AND EXISTS (SELECT 1 FROM questao_prova qp WHERE qp.prova = prova.id)
           GROUP BY banca ORDER BY provas DESC, banca""")]
    return {"bancas": bancas, "quais": QUAIS}


def nomes(con, campo, trecho, recorte):
    """Os órgãos ou os cargos que existem no resto do recorte, para escolher numa lista."""
    if campo not in ("orgao", "cargo"):
        raise ErroDeUso("O recorte do raio-X não é válido.", codigo="recorte")
    r = conferir({**(recorte if isinstance(recorte, dict) else {}), campo: ""})
    procurado = chave(_texto(trecho, campo))
    palavras = procurado.split()
    quantas = Counter(p[campo] for p in _provas(con, r) if p[campo])
    achados = [(nome, n, chave(nome)) for nome, n in quantas.items()]
    achados = [x for x in achados if all(p in x[2] for p in palavras)]
    achados.sort(key=lambda x: (not x[2].startswith(procurado), -x[1], x[2]) if palavras else (-x[1], x[2]))
    return {"total": len(achados), "nomes": [{"nome": nome, "provas": n} for nome, n, _ in achados[:NOMES_NA_LISTA]]}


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
    for c in ("orgao", "cargo"):  # escolhido na lista: vale o nome inteiro, e não as palavras dele
        saida[f"{c}_exato"] = bool(saida[c]) and r.get(f"{c}_exato") is True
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
        if r[f"{campo}_exato"]:
            achadas = [p for p in achadas if p[campo] == r[campo]]
        elif palavras:
            achadas = [p for p in achadas if all(x in chave(p[campo]) for x in palavras)]
    return achadas


_guardados = OrderedDict()  # o que entrou na conta -> o resultado dela
GUARDADOS = 12


def _estado(con):
    """Um número para cada coisa que muda a conta. Só lê índices: custa pouco perto de contar tudo de novo."""
    questoes = con.execute(
        """SELECT count(*), sum(no), sum(no * codigo), sum(oculta), sum(tipo = 'discursiva')
           FROM questao INDEXED BY questao_raio_x WHERE codigo > 0""").fetchone()
    provas = con.execute("SELECT count(*) FROM questao_prova").fetchone()
    respostas = con.execute("SELECT count(*), max(id), total((resultado = 'certa') * id) FROM resposta").fetchone()
    return tuple(questoes) + tuple(provas) + tuple(respostas)


def montar(con, recorte):
    r = conferir(recorte)
    provas = [tuple(p) for p in _provas(con, r)]
    arvore = _Arvore(con)
    nomes_da_arvore = tuple((n, arvore.pai[n], arvore.nome[n]) for n in arvore.nome)
    marca = (json.dumps(r, sort_keys=True), hash(tuple(provas)), hash(nomes_da_arvore), _estado(con))
    if marca not in _guardados:
        _guardados[marca] = _montar(con, r, provas, arvore)
        while len(_guardados) > GUARDADOS:
            _guardados.popitem(last=False)
    return _guardados[marca]


def adiantar(con):
    """Faz a conta com que a tela abre, a da banca com mais provas, quando ela demoraria."""
    if con.execute("SELECT count(*) FROM questao_prova").fetchone()[0] > 100_000:
        montar(con, {"banca": valores(con)["bancas"][0]["nome"]})


def _montar(con, r, provas, arvore):
    ids = json.dumps([p[0] for p in provas])
    ano_de = {p[0]: p[3] for p in provas}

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

    # Uma volta só pelas questões das provas; depois, as que estão em mais de uma prova são descontadas.
    todas_provas, vezes, total, por_ano = set(), 0, 0, defaultdict(int)
    for no, prova, n in con.execute(
        f"""SELECT q.no, qp.prova, count(*) FROM json_each(?) j CROSS JOIN questao_prova qp ON qp.prova = j.value
            {_COM_INDICE} GROUP BY qp.prova, q.no""", (ids,)):
        ano = ano_de[prova]
        materia, assunto = onde(no)
        for d in (nos[materia, None], nos[materia, assunto]) if assunto is not None else (nos[materia, None],):
            d["provas"].add(prova)
            d["vezes"] += n
            d["questoes"] += n
            d["anos"][ano] += n
        todas_provas.add(prova)
        vezes += n
        total += n
        por_ano[ano] += n
        com_assunto += n if assunto is not None else 0
    for no, em in con.execute(
        f"""SELECT q.no, qp.provas FROM (SELECT x.questao, group_concat(x.prova) AS provas FROM json_each(?) j
                CROSS JOIN questao_prova x ON x.prova = j.value GROUP BY x.questao HAVING count(*) > 1) qp {_COM_INDICE}""", (ids,)):
        nos_anos = Counter(ano_de[int(p)] for p in em.split(","))
        sobra = sum(nos_anos.values()) - 1
        materia, assunto = onde(no)
        for d in (nos[materia, None], nos[materia, assunto]) if assunto is not None else (nos[materia, None],):
            d["questoes"] -= sobra
            for ano, n in nos_anos.items():
                d["anos"][ano] -= n - 1
        total -= sobra
        com_assunto -= sobra if assunto is not None else 0
        for ano, n in nos_anos.items():
            por_ano[ano] -= n - 1
    respondidas = {}
    for resposta, no, resultado, prova in con.execute(
        """SELECT r.id, q.no, r.resultado, qp.prova FROM resposta r CROSS JOIN questao q ON q.codigo = r.questao CROSS JOIN questao_prova qp ON qp.questao = r.questao
           WHERE r.resultado IN ('certa', 'errada') AND q.oculta = 0 AND q.tipo <> 'discursiva'"""):
        if prova in ano_de:
            respondidas[resposta] = (no, resultado == "certa")
    for no, certa in respondidas.values():
        def feito(d, certa=certa):
            d["certas"] += certa
            d["feitas"] += 1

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
        "recorte": r, "questoes": total, "provas": len(todas_provas), "orgaos": len({p[1] for p in provas if p[0] in todas_provas}),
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
