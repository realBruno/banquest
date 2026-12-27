"""Gabarito colado ou digitado: entender o texto, comparar com a prova e aplicar.

Aceita "1 A", "1-A", "1) A", uma linha de números seguida de uma linha de letras, ou só as
letras em ordem. Nada é completado por conta própria: o que não bate é mostrado.
"""

import re

from programa.regras import provas, respostas
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso
from programa.regras.texto import sem_acento

ANULADA = "X"
SITUACOES = ("preliminar", "definitivo")

_PEDACO = re.compile(r"\d+|[^\W\d_]+|[*#]")
_PALAVRAS = {
    **dict.fromkeys(("anulada", "anulado", "anuladas", "nula", "nulo", "anul"), ANULADA),
    **dict.fromkeys(("certo", "certa", "correto", "correta"), "C"),
    **dict.fromkeys(("errado", "errada", "incorreto", "incorreta"), "E"),
}
_ENFEITE = {
    "questao", "questoes", "gabarito", "gabaritos", "resposta", "respostas", "letra", "alternativa", "item",
    "itens", "numero", "oficial", "preliminar", "definitivo", "prova", "de", "da", "do",
}  # fmt: skip


# "036 - T": a FCC deu o ponto a todos os candidatos; vale como anulada.
_PARA_TODOS = re.compile(r"(?<=\d)(\s*[-–—]\s*)T\b")


def sem_para_todos(texto):
    return _PARA_TODOS.sub(rf"\1{ANULADA}", texto)


def _pedacos(texto):
    """Sequência de ("n", número), ("r", resposta) e ("?", trecho que não deu para entender)."""
    for achado in _PEDACO.finditer(texto):
        pedaco = achado.group()
        simples = sem_acento(pedaco).lower()
        if pedaco.isdigit():
            yield "n", int(pedaco)
        elif pedaco in "*#":
            yield "r", ANULADA
        elif simples in _PALAVRAS:
            yield "r", _PALAVRAS[simples]
        elif simples in _ENFEITE and not (pedaco.isupper() and len(pedaco) == 2):
            continue
        elif re.fullmatch(r"[A-FX]+", pedaco.upper()):
            for letra in pedaco.upper():
                yield "r", letra
        else:
            yield "?", pedaco


def entender(texto):
    pedacos = list(_pedacos(sem_para_todos(texto or "")))
    estranhos = [v for t, v in pedacos if t == "?"]
    pedacos = [p for p in pedacos if p[0] != "?"]
    saida = {"respostas": {}, "em_ordem": None, "conflitos": [], "estranhos": estranhos}
    if not any(t == "n" for t, _ in pedacos):
        saida["em_ordem"] = [v for _, v in pedacos]
        return saida
    # Grupos de números seguidos de respostas: "1 A 2 B" ou "1 2 3" e, embaixo, "A B C".
    i = 0
    conflitos = set()
    while i < len(pedacos):
        numeros, letras = [], []
        while i < len(pedacos) and pedacos[i][0] == "n":
            numeros.append(pedacos[i][1])
            i += 1
        while i < len(pedacos) and pedacos[i][0] == "r":
            letras.append(pedacos[i][1])
            i += 1
        if len(numeros) != len(letras):
            estranhos.append(" ".join(map(str, numeros + letras)))
            continue
        for n, letra in zip(numeros, letras):
            if saida["respostas"].setdefault(n, letra) != letra:
                conflitos.add(n)
    for n in conflitos:
        del saida["respostas"][n]
    saida["conflitos"] = sorted(conflitos)
    return saida


def cruzar(texto, itens):
    """Liga as respostas lidas às questões.

    `itens` é uma lista de (identificação, número, tipo) na ordem da prova.
    """
    lido = entender(texto)
    objetivas = [i for i in itens if i[2] != "discursiva"]
    contagem = {}
    for _, n, _ in objetivas:
        contagem[n] = contagem.get(n, 0) + 1
    ligadas = {}
    if lido["em_ordem"] is not None:
        letras = lido["em_ordem"]
        for (quem, _, _), letra in zip(objetivas, letras):
            ligadas[quem] = letra
        faltam = [n for _, n, _ in objetivas[len(letras):]]
        sobram = len(letras) - len(objetivas) if len(letras) > len(objetivas) else 0
        total = len(letras)
        repetidos = []
    else:
        repetidos = sorted({n for n, vezes in contagem.items() if vezes > 1 and n is not None})
        for quem, n, _ in objetivas:
            if n in lido["respostas"] and contagem[n] == 1:
                ligadas[quem] = lido["respostas"][n]
        faltam = sorted({n for n in contagem if n is not None and n not in lido["respostas"]})
        sobram = sorted(set(lido["respostas"]) - set(contagem))
        total = len(lido["respostas"])
    return {
        "ligadas": ligadas,
        "lidas": total,
        "questoes": len(objetivas),
        "em_ordem": lido["em_ordem"] is not None,
        "faltam": faltam,
        "sobram": sobram,
        "repetidos": repetidos,
        "conflitos": lido["conflitos"],
        "estranhos": lido["estranhos"][:20],
    }


def com_resposta(atual, letra):
    """Resposta e situação depois de receber a letra. Anulada guarda a resposta que já tinha."""
    if letra == ANULADA:
        return atual["resposta"], "anulada"
    return letra, "valida"


# Prova já gravada


def _itens_da_prova(con, prova, parte):
    onde = " AND qp.parte = ?" if parte else ""
    return con.execute(
        f"""SELECT q.codigo, qp.numero, q.tipo, q.resposta, q.situacao
            FROM questao_prova qp JOIN questao q ON q.codigo = qp.questao
            WHERE qp.prova = ?{onde} ORDER BY qp.ordem""",
        (prova, parte) if parte else (prova,),
    ).fetchall()


class _Desistir(Exception):
    pass


def comparar(con, prova, texto, parte=None):
    """O que mudaria na prova, sem gravar nada."""
    resultado = {}
    try:
        with gravacao(con):
            resultado = _aplicar(con, prova, texto, parte)
            raise _Desistir
    except _Desistir:
        pass
    return resultado


def aplicar(con, prova, texto, situacao, parte=None):
    """Troca o gabarito e corrige de novo as respostas antigas (D2)."""
    if situacao not in SITUACOES:
        raise ErroDeUso("Diga se o gabarito é preliminar ou definitivo.", codigo="gabarito")
    with gravacao(con):
        resultado = _aplicar(con, prova, texto, parte)
        if not resultado["aplicadas"]:
            raise ErroDeUso(
                "Nenhuma resposta do texto corresponde a uma questão da prova.",
                preservado="O gabarito da prova continua como estava.",
                fazer="Confira o texto e tente de novo.",
                codigo="gabarito",
            )
        con.execute("UPDATE prova SET gabarito = ? WHERE id = ?", (situacao, prova))
    return resultado


def _aplicar(con, prova, texto, parte):
    provas.obter(con, prova)
    itens = _itens_da_prova(con, prova, parte)
    por_codigo = {r["codigo"]: r for r in itens}
    cruzado = cruzar(texto, [(r["codigo"], r["numero"], r["tipo"]) for r in itens])
    ligadas = cruzado.pop("ligadas")
    letras = {}
    for codigo, letra in con.execute(
        "SELECT a.questao, a.letra FROM alternativa a JOIN questao_prova qp ON qp.questao = a.questao WHERE qp.prova = ?",
        (prova,),
    ):
        letras.setdefault(codigo, set()).add(letra)
    mudancas, nao_servem, aplicadas = [], [], 0
    for codigo, letra in ligadas.items():
        q = por_codigo[codigo]
        validas = {"C", "E"} if q["tipo"] == "certo_errado" else letras.get(codigo, set())
        if letra != ANULADA and letra not in validas:
            nao_servem.append({"numero": q["numero"], "resposta": letra})
            continue
        aplicadas += 1
        resposta, situacao = com_resposta(q, letra)
        if (resposta, situacao) != (q["resposta"], q["situacao"]):
            con.execute("UPDATE questao SET resposta = ?, situacao = ? WHERE codigo = ?", (resposta, situacao, codigo))
            mudancas.append(
                {
                    "codigo": codigo,
                    "numero": q["numero"],
                    "antes": ANULADA if q["situacao"] == "anulada" else q["resposta"],
                    "depois": letra,
                    "tipo": q["tipo"],
                    "outras_provas": con.execute(
                        "SELECT count(*) - 1 FROM questao_prova WHERE questao = ?", (codigo,)
                    ).fetchone()[0],
                }
            )
    mudaram = respostas.recalcular(con, [m["codigo"] for m in mudancas])
    for m in mudancas:
        m["respostas_alteradas"] = mudaram.get(m["codigo"], 0)
    return {
        **cruzado,
        "aplicadas": aplicadas,
        "nao_servem": nao_servem,
        "mudancas": mudancas,
        "respostas_alteradas": sum(mudaram.values()),
    }
