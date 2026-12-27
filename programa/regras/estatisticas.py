"""Estatísticas de tudo o que o usuário respondeu (paginas/estatisticas.md, com D1, D4 e D22 a D28),
a sequência da meta diária e o resumo de um dia (paginas/painel.md).

Nada é guardado: cada número sai das respostas, na hora (regra 7 do domínio, D25). O recorte é um
dicionário, conferido por `conferir`:

    {"periodo": "7" | "hoje" | "ontem" | "15" | "mes" | "mes_passado" | "6m" | "1a" | "tudo" | "intervalo",
     "de": "2026-12-01", "ate": "2026-12-20",   só no intervalo
     "nos": [12, 0],            matéria ou assunto (o ramo inteiro); 0 é "sem matéria"
     "bancas": ["…"],           a questão está em alguma prova dessas bancas
     "pastas": [1, 0] | None,   None: todas e as de fora de cadernos (D24); 0 é "fora de cadernos"
     "dificuldades": [0, 1, …, 5]}

O que conta: certas e erradas entram em resolvidas, acertos e erros. Discursiva feita (D4) e anulada
(D1) têm contador próprio e ficam fora dos percentuais. Matéria oculta some de tudo, menos da
configuração.
"""

import calendar
from collections import defaultdict
from datetime import date, timedelta

from programa.regras import cadernos, cartoes, preferencias
from programa.regras.banco import gravacao, marcas
from programa.regras.erros import ErroDeUso
from programa.regras.favoritas import PALAVRA_APAGAR
from programa.regras.filtro import DIFICULDADES
from programa.regras.tempo import agora

PERIODOS = {
    "hoje": "Hoje", "ontem": "Ontem", "7": "Últimos 7 dias", "15": "Últimos 15 dias", "mes": "Este mês",
    "mes_passado": "Mês passado", "6m": "Últimos 6 meses", "1a": "Último ano", "tudo": "Tudo",
    "intervalo": "Escolher as datas",
}  # fmt: skip
PERIODO_PADRAO = "7"
PONTUACOES = {"normal": "Normal: acertos ÷ resolvidas", "liquida": "Líquida: (acertos − erros) ÷ resolvidas"}
CONTAGENS = {"todas": "Todas as respostas", "ultima": "Só a última resposta de cada questão"}
META_PADRAO = 10
FORA = 0  # "fora de cadernos" na lista de pastas


def hoje():
    return agora().date()


def _dia(texto, campo):
    try:
        return date.fromisoformat(str(texto))
    except ValueError:
        raise ErroDeUso(f"A data {campo} não é válida.", fazer="Use o formato dia/mês/ano.", codigo="data") from None


def _meses_antes(dia, meses):
    ano, mes = divmod(dia.year * 12 + dia.month - 1 - meses, 12)
    return date(ano, mes + 1, min(dia.day, calendar.monthrange(ano, mes + 1)[1]))


def intervalo(recorte, hoje_=None):
    """(primeiro dia, último dia) do período; (None, None) em "tudo"."""
    h = hoje_ or hoje()
    p = recorte.get("periodo", PERIODO_PADRAO)
    if p == "tudo":
        return None, None
    if p == "intervalo":
        return recorte["de"], recorte["ate"]
    if p == "hoje":
        return h, h
    if p == "ontem":
        return h - timedelta(days=1), h - timedelta(days=1)
    if p in ("7", "15"):
        return h - timedelta(days=int(p) - 1), h
    if p == "mes":
        return h.replace(day=1), h
    if p == "mes_passado":
        fim = h.replace(day=1) - timedelta(days=1)
        return fim.replace(day=1), fim
    return _meses_antes(h, 6 if p == "6m" else 12) + timedelta(days=1), h


def conferir(recorte):
    """Recorte válido, com os padrões. Erro de uso explica o que está errado."""
    r = dict(recorte or {})
    saida = {"periodo": r.get("periodo") or PERIODO_PADRAO}
    if saida["periodo"] not in PERIODOS:
        raise ErroDeUso("Este período não existe.", codigo="periodo")
    if saida["periodo"] == "intervalo":
        de, ate = _dia(r.get("de"), "inicial"), _dia(r.get("ate"), "final")
        if de > ate:
            raise ErroDeUso("A data inicial vem depois da final.", fazer="Troque as datas de lugar.", codigo="datas")
        saida["de"], saida["ate"] = de, ate
    for campo in ("nos", "dificuldades"):
        valores = r.get(campo) or []
        if not isinstance(valores, list) or not all(type(v) is int and (v >= 0 or campo == "nos") for v in valores):
            raise ErroDeUso("O recorte não é válido.", codigo="recorte")
        if campo == "dificuldades" and any(v not in DIFICULDADES for v in valores):
            raise ErroDeUso("Esta dificuldade não existe.", codigo="recorte")
        saida[campo] = sorted(set(valores))
    bancas = r.get("bancas") or []
    if not isinstance(bancas, list) or not all(isinstance(b, str) for b in bancas):
        raise ErroDeUso("O recorte não é válido.", codigo="recorte")
    saida["bancas"] = sorted(set(bancas))
    pastas = r.get("pastas")
    if pastas is not None:
        if not isinstance(pastas, list) or not all(type(v) is int and v >= 0 for v in pastas):
            raise ErroDeUso("O recorte não é válido.", codigo="recorte")
        pastas = sorted(set(pastas))
    saida["pastas"] = pastas
    return saida


# Árvore, pesos e visibilidade


class _Arvore:
    """Os nós na ordem da árvore, com a matéria de cada um e o peso e a visibilidade das matérias."""

    def __init__(self, con):
        alfabetica = preferencias.ler(con, "ordem_arvore") == "alfabetica"
        self.pai, self.nome, filhos = {}, {}, defaultdict(list)
        for r in con.execute("SELECT id, pai, nome, chave, ordem FROM no"):
            self.pai[r["id"]], self.nome[r["id"]] = r["pai"], r["nome"]
            filhos[r["pai"]].append((r["chave"] if alfabetica else r["ordem"], r["id"]))
        self.filhos = {pai: [i for _, i in sorted(lista)] for pai, lista in filhos.items()}
        self.posicao = {}
        pilha = list(reversed(self.filhos.get(None, [])))
        while pilha:
            no = pilha.pop()
            self.posicao[no] = len(self.posicao)
            pilha += list(reversed(self.filhos.get(no, [])))
        self.peso, self.oculta = {}, set()
        for r in con.execute("SELECT no, peso, oculta FROM materia_estatistica"):
            self.peso[r["no"]] = r["peso"]
            if r["oculta"]:
                self.oculta.add(r["no"])

    def materia(self, no):
        while no is not None and self.pai.get(no) is not None:
            no = self.pai[no]
        return no if no in self.nome else None

    def ramo(self, no):
        lista, pilha = [], [no]
        while pilha:
            n = pilha.pop()
            if n in self.nome:
                lista.append(n)
                pilha += self.filhos.get(n, [])
        return lista

    def caminho(self, no):
        nomes = []
        while no is not None and no in self.nome:
            nomes.insert(0, self.nome[no])
            no = self.pai[no]
        return nomes

    def materias(self):
        return self.filhos.get(None, [])


def configuracao(con):
    """Pontuação, contagem e, por matéria, peso e visibilidade (D23)."""
    arvore = _Arvore(con)
    p = preferencias.ler(con)
    return {
        "pontuacao": p["estatisticas.pontuacao"],
        "contagem": p["estatisticas.contagem"],
        "materias": [
            {"no": m, "nome": arvore.nome[m], "peso": arvore.peso.get(m, 1), "oculta": m in arvore.oculta}
            for m in arvore.materias()
        ],
    }


def guardar_configuracao(con, pontuacao=None, contagem=None, materias=None):
    arvore = _Arvore(con)
    mudancas = {}
    if pontuacao is not None:
        if pontuacao not in PONTUACOES:
            raise ErroDeUso("Esta pontuação não existe.", codigo="pontuacao")
        mudancas["estatisticas.pontuacao"] = pontuacao
    if contagem is not None:
        if contagem not in CONTAGENS:
            raise ErroDeUso("Esta contagem não existe.", codigo="contagem")
        mudancas["estatisticas.contagem"] = contagem
    linhas = []
    for m in materias or []:
        if not isinstance(m, dict) or m.get("no") not in arvore.materias():
            raise ErroDeUso("Esta matéria não existe mais.", fazer="Abra a configuração de novo.", codigo="materia")
        peso = m.get("peso", 1)
        if type(peso) is not int or not 0 <= peso <= 10:
            raise ErroDeUso(
                f"O peso de {arvore.nome[m['no']]} precisa ser um número inteiro de 0 a 10.",
                fazer="Corrija o peso.", codigo="peso", campos=[f"peso-{m['no']}"],
            )
        linhas.append((m["no"], peso, int(bool(m.get("oculta")))))
    with gravacao(con):
        if mudancas:
            preferencias.guardar(con, mudancas)
        con.executemany(
            "INSERT INTO materia_estatistica (no, peso, oculta) VALUES (?, ?, ?)"
            " ON CONFLICT (no) DO UPDATE SET peso = excluded.peso, oculta = excluded.oculta",
            linhas,
        )
    return configuracao(con)


# O que conta


def _respostas(con, recorte, arvore, hoje_=None, contagem=None):
    """SQL das respostas do recorte (colunas id, questao, resultado, dia, no) e os valores."""
    partes, valores = ["r.resultado IN ('certa', 'errada', 'feita', 'anulada')"], []
    de, ate = intervalo(recorte, hoje_)
    if de is not None:
        # As duas primeiras comparações deixam o índice de data trabalhar; a terceira é a regra.
        partes.append("r.data >= ? AND r.data < ? AND substr(r.data, 1, 10) BETWEEN ? AND ?")
        valores += [de.isoformat(), (min(ate, date.max - timedelta(days=1)) + timedelta(days=1)).isoformat(), de.isoformat(), ate.isoformat()]
    if arvore.oculta:
        ocultos = [n for m in arvore.oculta for n in arvore.ramo(m)]
        partes.append(f"(q.no IS NULL OR q.no NOT IN ({marcas(ocultos)}))")
        valores += ocultos
    if recorte["nos"]:
        sql, mais = _nos_sql(recorte["nos"], arvore, "q.no")
        partes.append(f"({sql})")
        valores += mais
    if recorte["bancas"]:
        partes.append(
            "r.questao IN (SELECT qp.questao FROM questao_prova qp JOIN prova p ON p.id = qp.prova"
            f" WHERE p.banca IN ({marcas(recorte['bancas'])}))"
        )
        valores += recorte["bancas"]
    if recorte["dificuldades"]:
        partes.append(f"COALESCE(q.dificuldade, 0) IN ({marcas(recorte['dificuldades'])})")
        valores += recorte["dificuldades"]
    if recorte["pastas"] is not None:
        opcoes = []
        pastas = [p for p in recorte["pastas"] if p != FORA]
        if pastas:
            # A pasta leva junto as subpastas dela. PROVISORIO: ver DUVIDAS #41.
            opcoes.append(f"""r.caderno IN (SELECT c.id FROM caderno c JOIN pasta p ON p.id = c.pasta
                                            WHERE p.id IN ({marcas(pastas)}) OR p.mae IN ({marcas(pastas)}))""")
            valores += pastas + pastas
        if FORA in recorte["pastas"]:
            opcoes.append("r.caderno IS NULL")
        partes.append("(" + " OR ".join(opcoes or ["0"]) + ")")  # nenhuma pasta: nenhum resultado
    sql = f"""SELECT r.id, r.questao, r.resultado, r.data, substr(r.data, 1, 10) AS dia, q.no
              FROM resposta r JOIN questao q ON q.codigo = r.questao
              WHERE {" AND ".join(partes)}"""
    if (contagem or preferencias.ler(con, "estatisticas.contagem")) == "ultima":
        # Só a última resposta de cada questão, dentro do recorte. PROVISORIO: ver DUVIDAS #39.
        sql = f"""SELECT id, questao, resultado, data, dia, no FROM (
                    SELECT x.*, row_number() OVER (PARTITION BY questao ORDER BY data DESC, id DESC) AS n FROM ({sql}) x)
                  WHERE n = 1"""
    return sql, valores


def _vazio():
    return {"resolvidas": 0, "acertos": 0, "erros": 0, "feitas": 0, "anuladas": 0}


def _somar(conta, resultado, quantas):
    if resultado == "certa":
        conta["acertos"] += quantas
        conta["resolvidas"] += quantas
    elif resultado == "errada":
        conta["erros"] += quantas
        conta["resolvidas"] += quantas
    elif resultado == "feita":
        conta["feitas"] += quantas
    elif resultado == "anulada":
        conta["anuladas"] += quantas


def percentual(acertos, erros, pontuacao="normal"):
    """Normal: acertos ÷ resolvidas. Líquida: (acertos − erros) ÷ resolvidas, que pode ser negativa (D22)."""
    resolvidas = acertos + erros
    if not resolvidas:
        return None
    return round(100 * ((acertos - erros) if pontuacao == "liquida" else acertos) / resolvidas, 2)


def _com_percentual(conta, pontuacao):
    conta["percentual"] = percentual(conta["acertos"], conta["erros"], pontuacao)
    return conta


def geral(linhas, pontuacao="normal"):
    """Soma de (peso × acertos) ÷ soma de (peso × resolvidas); na líquida, acertos menos erros (D23).
    Peso 0 tira a matéria do geral."""
    em_cima = sum(l["peso"] * ((l["acertos"] - l["erros"]) if pontuacao == "liquida" else l["acertos"]) for l in linhas)
    embaixo = sum(l["peso"] * l["resolvidas"] for l in linhas)
    return round(100 * em_cima / embaixo, 2) if embaixo else None


def desempenho(con, recorte=None, hoje_=None):
    """Totais, o geral com os pesos e uma linha por matéria, com os assuntos dentro."""
    recorte = conferir(recorte)
    arvore = _Arvore(con)
    pontuacao = preferencias.ler(con, "estatisticas.pontuacao")
    sql, valores = _respostas(con, recorte, arvore, hoje_)
    por_no = defaultdict(_vazio)
    for r in con.execute(f"SELECT no, resultado, count(*) AS n FROM ({sql}) GROUP BY no, resultado", valores):
        _somar(por_no[r["no"] if r["no"] in arvore.nome else None], r["resultado"], r["n"])
    materias = {}
    for no, conta in por_no.items():
        materia = arvore.materia(no)
        linha = materias.setdefault(materia, {
            "no": materia or FORA, "nome": arvore.nome.get(materia, "Sem matéria"),
            "peso": arvore.peso.get(materia, 1), "ordem": arvore.posicao.get(materia, 10**9), **_vazio(), "assuntos": [],
        })
        for campo in _vazio():
            linha[campo] += conta[campo]
        if materia is not None:
            linha["assuntos"].append(_com_percentual({
                # A linha "Sem assunto" (questões presas na própria matéria) tem o número negativo,
                # para não se confundir com a matéria inteira.
                "no": no if no != materia else -materia, "nome": " › ".join(arvore.caminho(no)[1:]) or "Sem assunto",
                "ordem": arvore.posicao.get(no, 0), **conta,
            }, pontuacao))
    linhas = sorted(materias.values(), key=lambda l: l["ordem"])
    for l in linhas:
        l["assuntos"].sort(key=lambda a: a["ordem"])
        _com_percentual(l, pontuacao)
        # Só os que têm resolvidas, acertos ou erros: discursivas feitas não ganham linha de assunto vazia.
    totais = _vazio()
    for l in linhas:
        for campo in totais:
            totais[campo] += l[campo]
    totais["materias"] = sum(1 for l in linhas if l["no"] != FORA)
    totais["geral"] = geral(linhas, pontuacao)
    return {"recorte": _publico(recorte), "pontuacao": pontuacao, "contagem": preferencias.ler(con, "estatisticas.contagem"),
            "totais": totais, "linhas": linhas}


def _publico(recorte):
    saida = dict(recorte)
    for campo in ("de", "ate"):
        if campo in saida:
            saida[campo] = saida[campo].isoformat()
    return saida


MAXIMO_DE_DIAS = 3660  # dez anos num gráfico só


def evolucao(con, recorte=None, hoje_=None):
    """Acertos, erros e total por dia. Os dias sem estudo aparecem com zero, sem buraco."""
    recorte = conferir(recorte)
    arvore = _Arvore(con)
    sql, valores = _respostas(con, recorte, arvore, hoje_)
    por_dia = defaultdict(_vazio)
    for r in con.execute(f"SELECT dia, resultado, count(*) AS n FROM ({sql}) GROUP BY dia, resultado", valores):
        _somar(por_dia[r["dia"]], r["resultado"], r["n"])
    de, ate = intervalo(recorte, hoje_)
    if de is None:
        if not por_dia:
            return {"recorte": _publico(recorte), "dias": []}
        de, ate = date.fromisoformat(min(por_dia)), max(hoje_ or hoje(), date.fromisoformat(max(por_dia)))
    if (ate - de).days > MAXIMO_DE_DIAS:
        # Um ano digitado errado (0202, 9999) pediria um gráfico com centenas de milhares de dias vazios:
        # num intervalo assim, valem só os dias entre a primeira e a última resposta.
        if not por_dia:
            return {"recorte": _publico(recorte), "dias": []}
        de, ate = date.fromisoformat(min(por_dia)), date.fromisoformat(max(por_dia))
    pontuacao = preferencias.ler(con, "estatisticas.pontuacao")
    dias = []
    for n in range((ate - de).days + 1):
        dia = (de + timedelta(days=n)).isoformat()
        dias.append(_com_percentual({"dia": dia, **por_dia.get(dia, _vazio())}, pontuacao))
    return {"recorte": _publico(recorte), "dias": dias}


def atividades(con, recorte=None, hoje_=None):
    """Quanto foi respondido em cada matéria, sem falar de acerto: certas, erradas e discursivas feitas."""
    d = desempenho(con, recorte, hoje_)
    linhas = [{"no": l["no"], "nome": l["nome"], "total": l["resolvidas"] + l["feitas"], "ordem": l["ordem"]}
              for l in d["linhas"] if l["resolvidas"] + l["feitas"]]
    soma = sum(l["total"] for l in linhas)
    for l in linhas:
        l["parte"] = round(100 * l["total"] / soma, 2) if soma else 0
    return {"recorte": d["recorte"], "total": soma, "linhas": linhas}


def valores(con):
    """O que a barra de filtros oferece: matérias visíveis, bancas das questões respondidas, pastas."""
    arvore = _Arvore(con)
    materias = [{"valor": m, "rotulo": arvore.nome[m]} for m in arvore.materias() if m not in arvore.oculta]
    materias.append({"valor": FORA, "rotulo": "Sem matéria"})
    bancas = [r[0] for r in con.execute(
        """SELECT DISTINCT p.banca FROM prova p JOIN questao_prova qp ON qp.prova = p.id
           WHERE p.banca <> '' AND qp.questao IN (SELECT questao FROM resposta) ORDER BY p.banca""")]
    pastas = [{"valor": p["id"], "rotulo": p["nome"], "dentro": [{"valor": s["id"], "rotulo": s["nome"]} for s in p["dentro"]]}
              for p in cadernos.todas_as_pastas(con)]
    pastas.append({"valor": FORA, "rotulo": "Fora de cadernos", "dentro": []})
    # Respostas por faixa de dificuldade: as provas oficiais não trazem faixa, então quase tudo é "sem".
    por_faixa = dict(con.execute(
        """SELECT COALESCE(q.dificuldade, 0), count(*) FROM resposta r JOIN questao q ON q.codigo = r.questao
           WHERE r.resultado IN ('certa', 'errada', 'feita', 'anulada') GROUP BY 1""").fetchall())
    return {
        "periodos": [{"valor": v, "rotulo": r} for v, r in PERIODOS.items()],
        "materias": materias,
        "bancas": [{"valor": b, "rotulo": b} for b in bancas],
        "pastas": pastas,
        "dificuldades": [{"valor": v, "rotulo": r, "respostas": por_faixa.get(v, 0)} for v, r in DIFICULDADES.items()],
    }


# Caderno a partir da seleção


def codigos_da_selecao(con, recorte, nos, quais="todas", hoje_=None):
    """Questões das linhas marcadas, cada uma uma vez. "erradas": as que têm erro entre as respostas
    contadas."""
    if quais not in ("todas", "erradas"):
        raise ErroDeUso("Escolha entre todas e as erradas.", codigo="quais")
    if not isinstance(nos, list) or not nos or not all(type(n) is int for n in nos):
        raise ErroDeUso("Marque ao menos uma linha da tabela.", codigo="selecao")
    recorte = conferir(recorte)
    arvore = _Arvore(con)
    sql, valores = _respostas(con, recorte, arvore, hoje_)
    linha = _selecao_sql(nos, arvore)
    resultado = "AND resultado = 'errada'" if quais == "erradas" else "AND resultado IN ('certa', 'errada', 'feita')"
    return [r[0] for r in con.execute(
        f"SELECT DISTINCT questao FROM ({sql}) WHERE ({linha[0]}) {resultado} ORDER BY questao", valores + linha[1])]


def _nos_sql(nos, arvore, coluna="no"):
    """Condição das linhas marcadas: uma matéria ou um assunto leva tudo o que está dentro dele;
    um número negativo é a linha "Sem assunto" da matéria (só as questões presas nela mesma);
    0 é "Sem matéria". PROVISORIO: ver DUVIDAS #44."""
    ramo = sorted({n for no in nos if no > 0 for n in arvore.ramo(no)} | {-no for no in nos if no < 0})
    opcoes, valores = [], []
    if ramo:
        opcoes.append(f"{coluna} IN ({marcas(ramo)})")
        valores += ramo
    if FORA in nos:
        opcoes.append(f"{coluna} IS NULL OR {coluna} NOT IN (SELECT id FROM no)")
    return " OR ".join(opcoes or ["0"]), valores


def _selecao_sql(nos, arvore):
    return _nos_sql(nos, arvore)


def previa_do_caderno(con, recorte, nos, quais="todas", hoje_=None):
    return {"questoes": len(codigos_da_selecao(con, recorte, nos, quais, hoje_))}


def gerar_caderno(con, recorte, nos, quais, nome, pasta, hoje_=None):
    if pasta is None:
        raise ErroDeUso("Escolha a pasta do caderno.", codigo="pasta", campos=["pasta"])
    codigos = codigos_da_selecao(con, recorte, nos, quais, hoje_)
    if not codigos:
        raise ErroDeUso("Nenhuma questão com estas linhas.", codigo="vazio")
    caderno = cadernos.de_codigos(con, nome, codigos, pasta)
    return {"caderno": caderno, "questoes": len(codigos)}


def planilha(linhas):
    """As linhas marcadas da tabela numa planilha (.xlsx)."""
    from io import BytesIO

    from openpyxl import Workbook

    if not isinstance(linhas, list) or not linhas:
        raise ErroDeUso("Marque ao menos uma linha da tabela.", codigo="selecao")
    livro = Workbook()
    folha = livro.active
    folha.title = "Desempenho"
    folha.append(["Matéria", "Assunto", "Resolvidas", "Acertos", "Erros", "Percentual"])
    for x in linhas:
        if not isinstance(x, dict):
            continue
        p = x.get("percentual")
        folha.append([str(x.get("materia", ""))[:300], str(x.get("assunto", ""))[:300], int(x.get("resolvidas") or 0),
                      int(x.get("acertos") or 0), int(x.get("erros") or 0), None if p is None else float(p)])
    folha.column_dimensions["A"].width = 40
    folha.column_dimensions["B"].width = 50
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()


# Meta diária e sequência


def meta(con, dia=None):
    """A meta que valia no dia (D28): a última escolhida até ele."""
    dia = (dia or hoje()).isoformat()
    linha = con.execute("SELECT valor FROM meta_diaria WHERE desde <= ? ORDER BY desde DESC LIMIT 1", (dia,)).fetchone()
    return linha[0] if linha else META_PADRAO


def mudar_meta(con, valor, hoje_=None):
    if type(valor) is not int or not 1 <= valor <= 200:
        raise ErroDeUso("A meta diária vai de 1 a 200 acertos.", fazer="Escolha outro número.", codigo="meta", campos=["meta"])
    with gravacao(con):
        con.execute("INSERT INTO meta_diaria (desde, valor) VALUES (?, ?) ON CONFLICT (desde) DO UPDATE SET valor = excluded.valor",
                    ((hoje_ or hoje()).isoformat(), valor))
    return valor


def _metas(con):
    return [(date.fromisoformat(r[0]), r[1]) for r in con.execute("SELECT desde, valor FROM meta_diaria ORDER BY desde")]


def sequencia(con, de, ate, hoje_=None):
    """Cada dia de `de` a `ate`, com os acertos, a meta daquele dia e se ela foi cumprida, e quantos dias
    seguidos a meta está cumprida até hoje (ou até ontem, se hoje ainda não)."""
    de, ate = _dia(de, "inicial"), _dia(ate, "final")
    if de > ate or (ate - de).days > 400:
        raise ErroDeUso("O período do calendário não é válido.", codigo="datas")
    h = hoje_ or hoje()
    metas = _metas(con)

    def meta_de(dia):
        valor = META_PADRAO
        for desde, v in metas:
            if desde <= dia:
                valor = v
        return valor

    acertos = _acertos_por_dia(con, h)
    dias, dia = [], de
    while dia <= ate:
        a = acertos.get(dia.isoformat(), 0)
        m = meta_de(dia)
        dias.append({"dia": dia.isoformat(), "acertos": a, "meta": m, "cumprida": a >= m, "hoje": dia == h, "futuro": dia > h})
        dia += timedelta(days=1)
    seguidos, dia = 0, h
    if acertos.get(h.isoformat(), 0) < meta_de(h):
        dia = h - timedelta(days=1)  # hoje ainda pode cumprir: a sequência conta até ontem
    while acertos.get(dia.isoformat(), 0) >= meta_de(dia):
        seguidos += 1
        dia -= timedelta(days=1)
    return {"dias": dias, "seguidos": seguidos, "meta": meta_de(h)}


def _acertos_por_dia(con, hoje_):
    recorte = conferir({"periodo": "tudo"})
    sql, valores = _respostas(con, recorte, _Arvore(con), hoje_)
    return {r[0]: r[1] for r in con.execute(f"SELECT dia, count(*) FROM ({sql}) WHERE resultado = 'certa' GROUP BY dia", valores)}


def acertos_de_hoje(con, hoje_=None):
    sql, valores = _respostas(con, conferir({"periodo": "hoje"}), _Arvore(con), hoje_)
    return con.execute(f"SELECT count(*) FROM ({sql}) WHERE resultado = 'certa'", valores).fetchone()[0]


def comemoracao(con, antes, hoje_=None):
    """Se a resposta que acabou de entrar cumpriu a meta de hoje, diz isso, para a tela comemorar."""
    m = meta(con, hoje_)
    depois = acertos_de_hoje(con, hoje_)
    return {"meta": m, "acertos": depois} if antes < m <= depois else None


def dia(con, data, hoje_=None):
    """Resumo de um dia: os mesmos números das estatísticas, só daquele dia."""
    d = _dia(data, "do dia")
    resumo = desempenho(con, {"periodo": "intervalo", "de": d.isoformat(), "ate": d.isoformat()}, hoje_)
    m = meta(con, d)
    return {"dia": d.isoformat(), "anterior": (d - timedelta(days=1)).isoformat(),
            "seguinte": None if d >= (hoje_ or hoje()) else (d + timedelta(days=1)).isoformat(),
            "meta": m, "cumprida": resumo["totais"]["acertos"] >= m, "totais": resumo["totais"],
            "linhas": resumo["linhas"], "pontuacao": resumo["pontuacao"]}


# Apagar histórico (D27)


def _questoes_dos_nos(con, nos):
    sql, valores = _nos_sql(nos, _Arvore(con))
    return f"SELECT codigo FROM questao WHERE {sql}", valores


def _conferir_nos(nos):
    if not isinstance(nos, list) or not nos or not all(type(n) is int for n in nos):
        raise ErroDeUso("Marque ao menos uma matéria ou assunto.", codigo="selecao")


def previa_de_apagar(con, nos):
    """Quantas respostas sairiam, antes de pedir a confirmação."""
    _conferir_nos(nos)
    sql, valores = _questoes_dos_nos(con, nos)
    return {"respostas": con.execute(f"SELECT count(*) FROM resposta WHERE questao IN ({sql})", valores).fetchone()[0]}


def apagar_historico(con, nos, confirmacao):
    """Apaga as respostas das matérias e dos assuntos marcados, sem volta. Confirmação digitada no lugar
    da senha (D27). Os cadernos ficam, com essas questões sem resposta."""
    _conferir_nos(nos)
    if (confirmacao or "").strip().upper() != PALAVRA_APAGAR:
        raise ErroDeUso(
            f"Para apagar, digite {PALAVRA_APAGAR} no campo de confirmação.",
            preservado="Nada foi apagado.", codigo="confirmacao", campos=["confirmacao"],
        )
    sql, valores = _questoes_dos_nos(con, nos)
    with gravacao(con):
        na_revisao = [r[0] for r in con.execute(f"SELECT questao FROM cartao WHERE questao IN ({sql})", valores)]
        apagadas = con.execute(f"DELETE FROM resposta WHERE questao IN ({sql})", valores).rowcount
        cartoes.refazer(con, na_revisao)
    return {"apagadas": apagadas}

