"""O estudo da revisão espaçada: o que mostrar agora, na mesma ordem do Anki, e os números da página.

A fila de hoje: primeiro as que estão sendo aprendidas e já venceram; depois as revisões do dia, com as
novas espalhadas no meio; no fim, as que venceriam nos próximos 20 minutos. O dia de estudo vira às 4 horas.
"""

import random
from collections import Counter
from datetime import timedelta

from programa.regras import cartoes, memoria, preferencias, respostas
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.tempo import agora as agora_mesmo

ADIANTAR = timedelta(minutes=20)  # sem mais nada para estudar, mostra antes da hora as que vencem até aqui
DIAS_DA_PREVISAO = 30
# CROSS JOIN: o SQLite parte dos cartões, que são poucos, e não das centenas de milhares de questões.
_VALEM = "q.oculta = 0 AND q.situacao <> 'anulada' AND q.tipo <> 'discursiva' AND q.resposta IS NOT NULL"
ATIVAS = f"""FROM cartao c CROSS JOIN questao q ON q.codigo = c.questao
             WHERE {_VALEM} AND c.suspensa = 0"""


def _hoje(agora):
    return memoria.dia_de(agora).isoformat()


def _feitas_hoje(con, hoje):
    """Quantas novas estrearam e quantas revisões do dia já foram feitas: contam para os limites."""
    r = con.execute(
        "SELECT coalesce(sum(estreou), 0) AS novas, coalesce(sum(situacao = 'revisao' AND NOT estreou), 0) AS revisoes"
        " FROM cartao_resposta WHERE dia = ?", (hoje,)).fetchone()
    return r["novas"], r["revisoes"]


def fila(con, agora=None):
    """As questões de hoje, separadas e em ordem, já com os limites do dia."""
    agora = agora or agora_mesmo()
    hoje, p = _hoje(agora), preferencias.ler(con)
    novas_feitas, revisoes_feitas = _feitas_hoje(con, hoje)
    novas, revisar, aprendendo = [], [], []
    for r in con.execute(
        f"""SELECT c.questao, c.situacao, c.vence, c.dia, c.estreia, c.entrou_em {ATIVAS}
            AND (c.adiada IS NULL OR c.adiada <= ?) AND (c.estreia IS NULL OR c.dia <= ?)""", (hoje, hoje)):
        if r["estreia"] is None:
            novas.append((r["entrou_em"], r["questao"]))
        elif r["situacao"] == memoria.REVISAO:
            # Mais atrasada primeiro; no mesmo dia, uma ordem sorteada que não muda durante o dia.
            revisar.append((r["dia"], random.Random(f"{hoje}-{r['questao']}").random(), r["questao"]))
        else:
            aprendendo.append((cartoes._momento(r["vence"]), r["questao"]))
    novas = [q for _, q in sorted(novas)][: max(0, p["espacada.novas"] - novas_feitas)]
    todas_revisar = len(revisar)
    revisar = [q for _, _, q in sorted(revisar)][: max(0, p["espacada.revisoes"] - revisoes_feitas)]
    aprendendo.sort()
    return {"novas": novas, "revisar": revisar, "aprendendo": aprendendo, "novas_feitas": novas_feitas,
            "revisoes_feitas": revisoes_feitas, "seguradas": todas_revisar - len(revisar)}


def _escolher(f, agora):
    """(tipo, questão) da vez, ou (None, None)."""
    if f["aprendendo"] and f["aprendendo"][0][0] <= agora:
        return "aprendendo", f["aprendendo"][0][1]
    novas, revisar = f["novas"], f["revisar"]
    if novas and revisar:
        # As novas ficam espalhadas entre as revisões, na proporção do dia.
        parte_das_novas = f["novas_feitas"] / (f["novas_feitas"] + len(novas))
        parte_das_revisoes = f["revisoes_feitas"] / (f["revisoes_feitas"] + len(revisar))
        return ("novas", novas[0]) if parte_das_novas < parte_das_revisoes else ("revisar", revisar[0])
    if revisar:
        return "revisar", revisar[0]
    if novas:
        return "novas", novas[0]
    if f["aprendendo"] and f["aprendendo"][0][0] <= agora + ADIANTAR:
        return "aprendendo", f["aprendendo"][0][1]
    return None, None


def contagem(f):
    return {"novas": len(f["novas"]), "aprendendo": len(f["aprendendo"]), "revisar": len(f["revisar"])}


def para_hoje(con, agora=None):
    return sum(contagem(fila(con, agora)).values())


def proxima(con, agora=None):
    """A próxima questão. Sem nenhuma, diz quando volta a haver."""
    agora = agora or agora_mesmo()
    f = fila(con, agora)
    tipo, questao = _escolher(f, agora)
    saida = {"questao": questao, "tipo": tipo, "contagem": contagem(f), "feitas_hoje": f["novas_feitas"] + f["revisoes_feitas"]}
    if questao is None:
        if f["aprendendo"]:
            vence = f["aprendendo"][0][0]
            saida["volta_em"] = max(1, round((vence - agora).total_seconds() / 60))
        saida |= _depois(con, agora) | {"seguradas": f["seguradas"], "novas_esperando": _novas_esperando(con, agora)}
    return saida


def _novas_esperando(con, agora):
    """Novas que ficam para outro dia por causa do limite."""
    hoje = _hoje(agora)
    return con.execute(f"SELECT count(*) {ATIVAS} AND c.estreia IS NULL AND (c.adiada IS NULL OR c.adiada <= ?)", (hoje,)).fetchone()[0]


def _depois(con, agora):
    r = con.execute(f"SELECT max(c.dia, coalesce(c.adiada, '')) AS volta, count(*) AS quantas {ATIVAS} AND c.estreia IS NOT NULL"
                    " AND max(c.dia, coalesce(c.adiada, '')) > ? GROUP BY volta ORDER BY volta LIMIT 1", (_hoje(agora),)).fetchone()
    return {"proximo_dia": r["volta"] if r else None, "no_proximo_dia": r["quantas"] if r else 0}


def responder(con, codigo, alternativa, tempo=None, chave=None):
    """Responde na revisão espaçada. Devolve o resultado e as notas para escolher, com o prazo de cada uma."""
    with gravacao(con):
        novo = respostas.ja_enviada(con, chave, codigo)
        repetida = novo is not None
        if not repetida:
            if not cartoes.ver(con, codigo):
                raise ErroDeUso("Esta questão não está mais na revisão espaçada.", codigo="fora_da_revisao",
                                fazer="Siga para a próxima.")
            novo = respostas.registrar(con, codigo, alternativa, tempo, "revisao", chave=chave)
    r = con.execute("SELECT * FROM resposta WHERE id = ?", (novo,)).fetchone()
    saida = {"resposta": novo, "resultado": r["resultado"], "alternativa": r["alternativa"],
             "correta": con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0],
             "data": r["data"], "tempo": r["tempo"], "nota": None, "notas": cartoes.botoes(con, novo),
             "nao_fixa": bool(cartoes.ver(con, codigo)["nao_fixa"]) if cartoes.ver(con, codigo) else False}
    return saida | {"repetida": True} if repetida else saida


def avaliar(con, resposta, nota):
    cartao = cartoes.avaliar(con, resposta, nota)
    escolhida = next(b for b in cartoes.botoes(con, resposta) if b["escolhida"])
    return {"questao": cartao["questao"], "nota": nota, "nome": escolhida["nome"], "volta": escolhida["volta"],
            "suspensa": bool(cartao["suspensa"]), "nao_fixa": bool(cartao["nao_fixa"])}


# Página da revisão


def resumo(con, agora=None):
    agora = agora or agora_mesmo()
    f, p, hoje = fila(con, agora), preferencias.ler(con), memoria.dia_de(agora)
    totais = con.execute(
        f"""SELECT count(*) AS total, coalesce(sum(c.suspensa), 0) AS suspensas, coalesce(sum(c.nao_fixa), 0) AS nao_fixam,
                   coalesce(sum(c.estreia IS NULL AND NOT c.suspensa), 0) AS novas
            FROM cartao c CROSS JOIN questao q ON q.codigo = c.questao WHERE {_VALEM}""").fetchone()
    desde = (hoje - timedelta(days=29)).isoformat()
    lembradas = con.execute(
        "SELECT count(*) AS n, coalesce(sum(nota > 1), 0) AS certas FROM cartao_resposta WHERE situacao = 'revisao' AND dia >= ?",
        (desde,)).fetchone()
    fora = con.execute(
        f"""SELECT count(*) FROM (SELECT questao FROM (SELECT questao, resultado,
              row_number() OVER (PARTITION BY questao ORDER BY data DESC, id DESC) AS n FROM resposta WHERE resultado IN ('certa', 'errada'))
            WHERE n = 1 AND resultado = 'errada') u CROSS JOIN questao q ON q.codigo = u.questao
            WHERE {_VALEM} AND u.questao NOT IN (SELECT questao FROM cartao)""").fetchone()[0]
    return {
        "hoje": contagem(f), "feitas_hoje": f["novas_feitas"] + f["revisoes_feitas"], "seguradas": f["seguradas"],
        **{k: totais[k] for k in ("total", "suspensas", "nao_fixam", "novas")},
        "retencao": {"desejada": p["espacada.retencao"], "respostas": lembradas["n"],
                     "obtida": round(100 * lembradas["certas"] / lembradas["n"], 1) if lembradas["n"] else None},
        "previsao": previsao(con, agora), "erradas_de_fora": fora, "entrada": p["espacada.entrada"], "por_dia": p["espacada.novas"],
    } | _depois(con, agora)


def previsao(con, agora=None, dias=DIAS_DA_PREVISAO):
    """Quantas questões voltam em cada um dos próximos dias. As atrasadas contam hoje; as novas não entram."""
    hoje = memoria.dia_de(agora or agora_mesmo())
    fim = (hoje + timedelta(days=dias - 1)).isoformat()
    conta = Counter()
    for r in con.execute(f"SELECT max(c.dia, coalesce(c.adiada, '')) AS volta, count(*) AS n {ATIVAS} AND c.estreia IS NOT NULL GROUP BY volta"):
        if r["volta"] <= fim:
            conta[max(r["volta"], hoje.isoformat())] += r["n"]
    return [{"dia": d, "quantas": conta[d]} for d in ((hoje + timedelta(days=i)).isoformat() for i in range(dias))]


def trazer_erradas(con):
    """Põe na revisão as questões cuja última resposta foi errada e que ficaram de fora."""
    from programa.regras import revisao  # a revisão também usa este módulo

    fora = [q for q in revisao.pendentes(con) if not cartoes.ver(con, q)]
    if not fora:
        raise ErroDeUso("Todas as erradas já estão na revisão espaçada.", codigo="vazio")
    return cartoes.por(con, sorted(fora))


def situacao(con, questao, agora=None):
    """Como a questão está na revisão, em texto curto; None se ela não está."""
    c = cartoes.ver(con, questao)
    return _descrever(c, agora or agora_mesmo()) if c else None


def _descrever(c, agora):
    hoje = _hoje(agora)
    volta = None if c["estreia"] is None or c["suspensa"] else max(c["dia"], c["adiada"] or "")
    if c["suspensa"]:
        texto = "Suspensa"
    elif c["estreia"] is None:
        texto = "Nova na revisão"
    elif volta <= hoje:
        texto = "Volta hoje"
    else:
        a, m, d = volta.split("-")
        texto = f"Volta em {d}/{m}/{a}"
    return {"texto": texto, "volta": volta, "suspensa": bool(c["suspensa"]), "nao_fixa": bool(c["nao_fixa"]), "nova": c["estreia"] is None}


def situacoes(con, agora=None):
    """A situação de todas as questões da revisão: {código: {...}}."""
    agora = agora or agora_mesmo()
    return {c["questao"]: _descrever(c, agora) for c in con.execute(
        f"SELECT c.* FROM cartao c CROSS JOIN questao q ON q.codigo = c.questao WHERE {_VALEM}")}


# Opções, em texto como no Anki ("1m 10m 1d")

_UNIDADES = {"m": 1, "h": 60, "d": 1440}
CHAVES = ("entrada", "retencao", "novas", "revisoes", "passos", "passos_de_novo", "maximo", "limite_de_erros", "ao_passar_do_limite")


def ler_passos(texto):
    if not isinstance(texto, str):
        return texto
    passos = []
    for parte in texto.replace(",", " ").lower().split():
        numero, unidade = (parte[:-1], parte[-1]) if parte[-1] in _UNIDADES else (parte, "m")
        if not numero.isdigit():
            return None
        passos.append(int(numero) * _UNIDADES[unidade])
    return passos


def escrever_passos(minutos):
    def um(m):
        for letra, tamanho in (("d", 1440), ("h", 60)):
            if m % tamanho == 0:
                return f"{m // tamanho}{letra}"
        return f"{m}m"

    return " ".join(um(m) for m in minutos)


def configuracao(con):
    p = preferencias.ler(con)
    d = {c: p[f"espacada.{c}"] for c in CHAVES}
    return d | {"passos": escrever_passos(d["passos"]), "passos_de_novo": escrever_passos(d["passos_de_novo"]),
                "padrao": {c: escrever_passos(v) if c.startswith("passos") else v
                           for c, v in ((c, preferencias.PADRAO[f"espacada.{c}"]) for c in CHAVES)}}


def configurar(con, valores):
    if not isinstance(valores, dict) or not valores or any(c not in CHAVES for c in valores):
        raise ErroDeUso("Esta opção não existe.", codigo="preferencia")
    prontos = {f"espacada.{c}": ler_passos(v) if c.startswith("passos") else v for c, v in valores.items()}
    preferencias.guardar(con, prontos)
    return configuracao(con)


ACOES = {"por": cartoes.por, "tirar": cartoes.tirar, "suspender": cartoes.suspender, "adiar": cartoes.adiar, "recomecar": cartoes.recomecar,
         "voltar": lambda con, codigos: cartoes.suspender(con, codigos, False)}  # fmt: skip


def agir(con, acao, codigos):
    if acao not in ACOES:
        raise NaoEncontrado("Esta ação")
    return ACOES[acao](con, codigos)
