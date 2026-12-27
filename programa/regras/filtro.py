"""Filtro de questões: critérios em várias dimensões, total, prévia, quantidades, geração de caderno e
filtros salvos (paginas/filtro.md, com as decisões D6 e D10 a D13).

Os critérios são um dicionário. Valores da mesma dimensão somam (OU); dimensões diferentes
restringem (E). Os dados da prova (banca, órgão e cargo, ano, carreira...) valem juntos para uma
mesma prova: a questão entra se alguma prova dela atende a todos eles. PROVISORIO: ver DUVIDAS #31.

    {"formato": "objetivas" | "proprias" | "discursivas",
     "nos": [12],                       matéria ou assunto: o ramo inteiro
     "bancas": ["…"], "orgaos": ["…"], "cargos": [["órgão", "cargo"]], "anos": [2024],
     "carreiras": [], "escolaridades": [], "formacoes": [], "regioes": [],
     "grupos": [3, 0],                  grupos de favoritas; 0 é "sem grupo"
     "termos": ["…"],                   palavras do enunciado e das alternativas
     "tipos": ["multipla", "certo_errado"], "respostas": ["C", "E"], "dificuldades": [0, 1, …, 5],
     "solucoes": ["com", "sem"],        comentário da solução (D8)
     "excluir": ["anuladas", …], "somente": ["anotadas", "favoritas"]}
"""

import json
import random
from collections import defaultdict

from programa.regras import busca, cadernos
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.tempo import carimbo
from programa.regras.texto import chave, uma_linha

FORMATOS = {"objetivas": "Objetivas", "proprias": "Objetivas próprias", "discursivas": "Discursivas"}
DA_PROVA = {"bancas": "banca", "anos": "ano", "carreiras": "carreira", "escolaridades": "escolaridade",
            "formacoes": "formacao", "regioes": "regiao"}  # fmt: skip
LISTAS_DE_TEXTO = ("bancas", "orgaos", "carreiras", "escolaridades", "formacoes", "regioes", "termos")
TIPOS = {"multipla": "Múltipla escolha", "certo_errado": "Certo ou errado"}
RESPOSTAS = {"C": "Gabarito certo", "E": "Gabarito errado"}
DIFICULDADES = {1: "Muito fácil", 2: "Fácil", 3: "Média", 4: "Difícil", 5: "Muito difícil", 0: "Sem dificuldade"}
SOLUCOES = {"com": "Com comentário da solução", "sem": "Sem comentário da solução"}
EXCLUSOES = {
    "anuladas": "Sem as anuladas", "desatualizadas": "Sem as desatualizadas", "sem_materia": "Sem as que não têm matéria",
    "proprias": "Sem as próprias", "acertadas": "Sem as acertadas", "erradas": "Sem as erradas",
    "resolvidas": "Sem as resolvidas", "nao_resolvidas": "Sem as não resolvidas",
}  # fmt: skip
EXCLUSOES_DISCURSIVAS = {"resolvidas": "Sem as feitas", "nao_resolvidas": "Sem as não feitas"}
SOMENTE = {"anotadas": "Só as anotadas", "favoritas": "Só as favoritas"}
TAMANHO_DO_NOME = 120
# As questões cuja última resposta teve o resultado pedido. A lista é feita uma vez por consulta.
_ULTIMA = """(SELECT questao FROM (SELECT questao, resultado,
               row_number() OVER (PARTITION BY questao ORDER BY data DESC, id DESC) AS n FROM resposta)
             WHERE n = 1 AND resultado = '{}')"""


def _lista(valor, nome):
    if valor is None:
        return []
    if not isinstance(valor, list):
        raise ErroDeUso("O filtro não é válido.", codigo="filtro", campos=[nome])
    return valor


def conferir(criterios):
    """Os critérios limpos e sem repetição. Recusa o que não é do filtro."""
    if not isinstance(criterios, dict):
        raise ErroDeUso("O filtro não é válido.", codigo="filtro")
    formato = criterios.get("formato") or "objetivas"
    if not isinstance(formato, str) or formato not in FORMATOS:
        raise ErroDeUso("O formato do filtro não é válido.", codigo="filtro")
    limpo = {"formato": formato}

    def unicos(nome, aceitar):
        vistos = []
        for v in _lista(criterios.get(nome), nome):
            v = aceitar(v)
            if v is None:
                raise ErroDeUso("O filtro não é válido.", codigo="filtro", campos=[nome])
            if v not in vistos:
                vistos.append(v)
        if vistos:
            limpo[nome] = vistos

    texto = lambda v: uma_linha(v) or None if isinstance(v, str) else None  # noqa: E731
    inteiro = lambda v: v if type(v) is int else None  # noqa: E731
    de = lambda opcoes: lambda v: v if isinstance(v, (str, int)) and v in opcoes else None  # noqa: E731
    unicos("nos", inteiro)
    for nome in LISTAS_DE_TEXTO:
        unicos(nome, texto)
    unicos("cargos", lambda v: [uma_linha(v[0]), uma_linha(v[1])] if isinstance(v, list) and len(v) == 2 and all(isinstance(x, str) and x.strip() for x in v) else None)
    unicos("anos", inteiro)
    unicos("grupos", inteiro)
    unicos("tipos", de(TIPOS))
    unicos("respostas", de(RESPOSTAS))
    unicos("dificuldades", de(DIFICULDADES))
    unicos("solucoes", de(SOLUCOES))
    unicos("excluir", de(EXCLUSOES))
    unicos("somente", de(SOMENTE))
    for termo in limpo.get("termos", []):
        busca.conferir_termo(termo)
    return limpo


def ativos(criterios):
    """Quantos valores estão escolhidos (o formato não conta)."""
    return sum(len(v) for k, v in criterios.items() if k != "formato")


class _Arvore:
    """Os nós, para achar o ramo e a matéria de cada um."""

    def __init__(self, con):
        self.pai, self.nome, self.ordem, self.filhos = {}, {}, {}, defaultdict(list)
        for r in con.execute("SELECT id, pai, nome, ordem FROM no ORDER BY ordem, id"):
            self.pai[r["id"]], self.nome[r["id"]], self.ordem[r["id"]] = r["pai"], r["nome"], r["ordem"]
            self.filhos[r["pai"]].append(r["id"])

    def ramo(self, no):
        lista, pilha = [], [no]
        while pilha:
            n = pilha.pop()
            if n in self.nome:
                lista.append(n)
                pilha += self.filhos.get(n, [])
        return lista

    def materia(self, no):
        while no is not None and self.pai.get(no) is not None:
            no = self.pai[no]
        return no

    def caminho(self, no):
        nomes = []
        while no is not None and no in self.nome:
            nomes.insert(0, self.nome[no])
            no = self.pai[no]
        return nomes


def _onde(con, criterios, sem=None, arvore=None):
    """WHERE (sobre `questao q`) e os valores, para os critérios já conferidos."""
    c = criterios
    partes, valores = ["q.oculta = 0"], []

    def junta(sql, *v):
        partes.append(sql)
        valores.extend(v)

    formato = c.get("formato", "objetivas")
    if formato == "discursivas":
        junta("q.tipo = 'discursiva'")
    else:
        junta("q.tipo IN ('multipla', 'certo_errado')")
        if formato == "proprias":
            junta("q.origem = 'propria'")
    if c.get("nos"):
        arvore = arvore or _Arvore(con)
        ramo = sorted({n for no in c["nos"] for n in arvore.ramo(no)})
        junta("q.no IN (SELECT value FROM json_each(?))", json.dumps(ramo))
    # Os dados da prova valem juntos, numa mesma prova.
    da_prova, valores_da_prova = [], []
    for nome, coluna in DA_PROVA.items():
        if c.get(nome):
            da_prova.append(f"p.{coluna} IN (SELECT value FROM json_each(?))")
            valores_da_prova.append(json.dumps(c[nome]))
    if c.get("orgaos") or c.get("cargos"):
        ou = []
        if c.get("orgaos"):
            ou.append("p.orgao IN (SELECT value FROM json_each(?))")
            valores_da_prova.append(json.dumps(c["orgaos"]))
        if c.get("cargos"):
            ou.append("EXISTS (SELECT 1 FROM json_each(?) j WHERE j.value ->> 0 = p.orgao AND j.value ->> 1 = p.cargo)")
            valores_da_prova.append(json.dumps(c["cargos"]))
        da_prova.append("(" + " OR ".join(ou) + ")")
    if da_prova:
        junta(
            "q.codigo IN (SELECT qp.questao FROM prova p JOIN questao_prova qp ON qp.prova = p.id"
            " WHERE p.excluida_em IS NULL AND " + " AND ".join(da_prova) + ")",
            *valores_da_prova,
        )
    if c.get("grupos"):
        ids = [g for g in c["grupos"] if g]
        ou = []
        if ids:
            ou.append("grupo IN (SELECT value FROM json_each(?))")
            valores.append(json.dumps(ids))
        if 0 in c["grupos"]:
            ou.append("grupo IS NULL")
        partes.append("q.codigo IN (SELECT questao FROM favorita WHERE " + " OR ".join(ou) + ")")
    if c.get("termos"):
        sql, v = busca.condicao(c["termos"])
        junta(sql, *v)
    if c.get("tipos"):
        junta("q.tipo IN (SELECT value FROM json_each(?))", json.dumps(c["tipos"]))
    if c.get("respostas"):
        # D10: gabarito certo e gabarito errado somam.
        junta("q.tipo = 'certo_errado' AND q.resposta IN (SELECT value FROM json_each(?))", json.dumps(c["respostas"]))
    if c.get("dificuldades"):
        faixas = [d for d in c["dificuldades"] if d]
        ou = []
        if faixas:
            ou.append("q.dificuldade IN (SELECT value FROM json_each(?))")
            valores.append(json.dumps(faixas))
        if 0 in c["dificuldades"]:
            ou.append("q.dificuldade IS NULL")
        partes.append("(" + " OR ".join(ou) + ")")
    if c.get("solucoes") and len(c["solucoes"]) == 1:
        tem = "q.codigo IN (SELECT questao FROM comentario WHERE texto <> '')"
        junta(tem if c["solucoes"] == ["com"] else f"NOT {tem}")
    excluir = set(c.get("excluir", []))
    if "anuladas" in excluir:
        junta("q.situacao <> 'anulada'")
    if "desatualizadas" in excluir:
        junta("q.desatualizada = 0")
    if "sem_materia" in excluir:
        junta("q.no IS NOT NULL")
    if "proprias" in excluir:
        junta("q.origem <> 'propria'")
    if "resolvidas" in excluir:
        junta("q.codigo NOT IN (SELECT questao FROM resposta)")
    if "nao_resolvidas" in excluir:
        junta("q.codigo IN (SELECT questao FROM resposta)")
    # PROVISORIO: ver DUVIDAS #32 (acertada e errada pela última resposta, como na revisão, D29)
    if "acertadas" in excluir:
        junta(f"q.codigo NOT IN {_ULTIMA.format('certa')}")
    if "erradas" in excluir:
        junta(f"q.codigo NOT IN {_ULTIMA.format('errada')}")
    somente = set(c.get("somente", []))
    if "anotadas" in somente:
        junta("q.codigo IN (SELECT questao FROM anotacao)")
    if "favoritas" in somente:
        junta("q.codigo IN (SELECT questao FROM favorita)")
    if sem:
        junta("q.codigo NOT IN (SELECT value FROM json_each(?))", json.dumps(sorted(set(sem))))
    return " AND ".join(partes), valores


_ORDEM = "q.codigo DESC"  # as mais novas primeiro; o caderno depois segue a organização escolhida


def contar(con, criterios, sem=None):
    onde, valores = _onde(con, conferir(criterios), sem)
    return con.execute(f"SELECT count(*) FROM questao q WHERE {onde}", valores).fetchone()[0]


def posicionar(con, onde, valores, posicao=0, vizinha_de=None, sentido=1):
    """Total e uma questão do resultado, das mais novas para as mais antigas.

    Com `vizinha_de`, a próxima (sentido 1) ou a anterior (-1) a essa questão, mesmo que ela tenha
    saído do resultado (respondida na prévia com "sem as resolvidas", por exemplo)."""
    total = con.execute(f"SELECT count(*) FROM questao q WHERE {onde}", valores).fetchone()[0]
    linha = None
    if vizinha_de is not None:
        if type(vizinha_de) is not int or sentido not in (1, -1):
            raise ErroDeUso("Pedido de navegação inválido.", codigo="navegacao")
        comparar, ordem = ("<", "DESC") if sentido == 1 else (">", "ASC")
        linha = con.execute(
            f"SELECT q.codigo FROM questao q WHERE {onde} AND q.codigo {comparar} ? ORDER BY q.codigo {ordem} LIMIT 1", (*valores, vizinha_de)
        ).fetchone()
    if linha:
        posicao = con.execute(f"SELECT count(*) FROM questao q WHERE {onde} AND q.codigo > ?", (*valores, linha[0])).fetchone()[0]
    else:
        if vizinha_de is not None:  # passou do fim (ou do começo): fica na ponta
            posicao = total - 1 if sentido == 1 else 0
        posicao = min(max(int(posicao or 0), 0), max(total - 1, 0))
        linha = con.execute(f"SELECT q.codigo FROM questao q WHERE {onde} ORDER BY {_ORDEM} LIMIT 1 OFFSET ?", (*valores, posicao)).fetchone()
    return {"total": total, "posicao": posicao, "codigo": linha[0] if linha else None}


def previa(con, criterios, posicao=0, sem=None, vizinha_de=None, sentido=1):
    """Total e o código da questão na posição pedida (0 é a primeira) ou ao lado de outra."""
    criterios = conferir(criterios)
    onde, valores = _onde(con, criterios, sem)
    return posicionar(con, onde, valores, posicao, vizinha_de, sentido) | {"ativos": ativos(criterios)}


def codigos(con, criterios, sem=None):
    onde, valores = _onde(con, conferir(criterios), sem)
    return [r[0] for r in con.execute(f"SELECT q.codigo FROM questao q WHERE {onde} ORDER BY {_ORDEM}", valores)]


# Valores das dimensões


def _distintos(con, coluna, onde="", valores=()):
    return [
        r[0]
        for r in con.execute(
            f"SELECT DISTINCT {coluna} FROM prova WHERE excluida_em IS NULL AND {coluna} <> '' {onde} ORDER BY {coluna} COLLATE NOCASE",
            valores,
        )
    ]


def valores(con, dimensao, pai=None, trecho=""):
    """Valores para escolher numa dimensão. `trecho` (3 letras ou mais) dá uma lista plana."""
    procurado = chave(trecho or "")
    if procurado and len(procurado) < 3:
        procurado = ""
    acha = (lambda nome: procurado in chave(nome)) if procurado else (lambda nome: True)
    if dimensao == "anos":
        anos = [r[0] for r in con.execute("SELECT DISTINCT ano FROM prova WHERE excluida_em IS NULL ORDER BY ano DESC")]
        return [{"valor": a, "nome": str(a)} for a in anos if acha(str(a))]
    if dimensao in DA_PROVA:
        return [{"valor": v, "nome": v} for v in _distintos(con, DA_PROVA[dimensao]) if acha(v)]
    if dimensao == "orgaos":
        if pai is not None:
            return [{"valor": [pai, c], "nome": c} for c in _distintos(con, "cargo", "AND orgao = ?", (pai,))]
        if procurado:
            achados = [{"valor": o, "nome": o, "filhos": True} for o in _distintos(con, "orgao") if acha(o)]
            for r in con.execute("SELECT DISTINCT orgao, cargo FROM prova WHERE excluida_em IS NULL ORDER BY cargo COLLATE NOCASE, orgao COLLATE NOCASE"):
                if acha(r["cargo"]):
                    achados.append({"valor": [r["orgao"], r["cargo"]], "nome": r["cargo"], "acima": r["orgao"]})
            return achados
        return [{"valor": o, "nome": o, "filhos": True} for o in _distintos(con, "orgao")]
    if dimensao == "grupos":
        lista = [{"valor": r["id"], "nome": r["nome"]} for r in con.execute("SELECT id, nome FROM grupo WHERE excluido_em IS NULL ORDER BY chave")]
        return [g for g in lista + [{"valor": 0, "nome": "Sem grupo"}] if acha(g["nome"])]
    raise NaoEncontrado("Esta dimensão do filtro")


def termo(con, formato, texto):
    """Quantas questões têm o termo, no formato escolhido. Zero também é resposta (D12)."""
    texto = busca.conferir_termo(texto)
    return {"termo": texto, "total": contar(con, {"formato": formato, "termos": [texto]})}


# Resumo: quantidades e dificuldade


def quantidades(con, criterios, organizacao="hierarquia", sem=None):
    """Linhas da tabela de quantidades. `hierarquia` e `relevancia`: uma linha por matéria (com os
    assuntos dentro); `assuntos`: uma linha por assunto, do mais frequente ao menos."""
    if organizacao not in ("hierarquia", "relevancia", "assuntos"):
        raise ErroDeUso("Organização da tabela desconhecida.", codigo="organizacao")
    criterios = conferir(criterios)
    arvore = _Arvore(con)
    onde, valores_ = _onde(con, criterios, sem, arvore)
    por_no = {r[0]: r[1] for r in con.execute(f"SELECT q.no, count(*) FROM questao q WHERE {onde} GROUP BY q.no", valores_)}
    total = sum(por_no.values())
    if organizacao == "assuntos":
        linhas = [{"id": n or 0, "nome": " › ".join(arvore.caminho(n)) if n else "Sem matéria", "total": t} for n, t in por_no.items()]
        linhas.sort(key=lambda x: (-x["total"], chave(x["nome"])))
        return {"total": total, "linhas": linhas}
    por_materia = defaultdict(lambda: {"total": 0, "assuntos": defaultdict(int)})
    for n, t in por_no.items():
        m = arvore.materia(n) if n else None
        por_materia[m]["total"] += t
        if n and n != m:
            filho = n
            while arvore.pai.get(filho) != m:
                filho = arvore.pai[filho]
            por_materia[m]["assuntos"][filho] += t
    linhas = []
    for m, d in por_materia.items():
        assuntos = [{"id": a, "nome": arvore.nome[a], "total": t} for a, t in d["assuntos"].items() if a != m]
        assuntos.sort(key=lambda x: (arvore.ordem[x["id"]], x["id"]) if organizacao == "hierarquia" else (-x["total"], chave(x["nome"])))
        linhas.append({"id": m or 0, "nome": arvore.nome[m] if m else "Sem matéria", "total": d["total"], "assuntos": assuntos})
    if organizacao == "hierarquia":
        linhas.sort(key=lambda x: (x["id"] == 0, arvore.ordem.get(x["id"], 0), x["id"]))
    else:
        linhas.sort(key=lambda x: (-x["total"], chave(x["nome"])))
    return {"total": total, "linhas": linhas}


def dificuldade(con, criterios, sem=None):
    """D6: a média usa só as questões com faixa e diz quantas ficaram de fora."""
    onde, valores_ = _onde(con, conferir(criterios), sem)
    r = con.execute(
        f"SELECT count(q.dificuldade), avg(q.dificuldade), count(*) - count(q.dificuldade) FROM questao q WHERE {onde}", valores_
    ).fetchone()
    media = round(r[1], 2) if r[1] is not None else None
    return {"com_faixa": r[0], "sem_faixa": r[2], "media": media, "faixa": DIFICULDADES[round(media)] if media else None}


def faixas(con, criterios, sem=None):
    """Quantas questões há em cada faixa de dificuldade (0 = sem faixa), com os outros filtros e sem o de
    dificuldade. As provas oficiais não trazem faixa: ela só existe quando o usuário a escolhe (D6)."""
    c = dict(conferir(criterios))
    c["dificuldades"] = []
    onde, valores_ = _onde(con, c, sem)
    contas = dict(con.execute(f"SELECT COALESCE(q.dificuldade, 0), count(*) FROM questao q WHERE {onde} GROUP BY 1", valores_).fetchall())
    return {str(f): contas.get(f, 0) for f in DIFICULDADES}


# Geração


def _escolher(con, lista, quantas, escolha):
    if quantas >= len(lista):
        return list(lista)
    if escolha == "recentes":
        anos = {}
        for lote in [lista[i : i + 900] for i in range(0, len(lista), 900)]:
            for r in con.execute(
                f"""SELECT q.codigo, COALESCE(p.ano, 0) FROM questao q LEFT JOIN prova p ON p.id = q.prova_ref
                    WHERE q.codigo IN ({",".join("?" * len(lote))})""",
                lote,
            ):
                anos[r[0]] = r[1]
        return sorted(lista, key=lambda c: (-anos.get(c, 0), -c))[:quantas]
    return random.sample(lista, quantas)


def gerar(con, criterios, nome, pasta=None, quantidades_=None, organizacao="hierarquia", escolha="acaso", quantidade=None, sem=None):
    """Cria o caderno com o resultado do filtro e devolve {caderno, codigos}.

    `quantidades_`: {id da linha: quantas}, como na tabela de quantidades (0 é "sem matéria").
    `quantidade`: corte simples do total. `sem`: questões já usadas na série (D13), que não se repetem.
    """
    criterios = conferir(criterios)
    if not ativos(criterios) and criterios["formato"] != "proprias":
        raise ErroDeUso("Escolha ao menos um critério antes de gerar o caderno.", codigo="sem_filtro")
    if escolha not in ("acaso", "recentes"):
        raise ErroDeUso("Forma de escolha desconhecida.", codigo="escolha")
    arvore = _Arvore(con)
    onde, valores_ = _onde(con, criterios, sem, arvore)
    linhas = [(r[0], r[1]) for r in con.execute(f"SELECT q.codigo, q.no FROM questao q WHERE {onde} ORDER BY {_ORDEM}", valores_)]
    if not linhas:
        raise ErroDeUso("O filtro não tem questões.", fazer="Mude os critérios.", codigo="vazio")
    if quantidades_:
        if not isinstance(quantidades_, dict):
            raise ErroDeUso("As quantidades não são válidas.", codigo="quantidades")
        grupos = defaultdict(list)
        for codigo, no in linhas:
            if organizacao == "assuntos":
                grupos[no or 0].append(codigo)
            else:
                grupos[(arvore.materia(no) if no else None) or 0].append(codigo)
        escolhidas = []
        for linha, quantas in quantidades_.items():
            if type(quantas) is not int or quantas < 0:
                raise ErroDeUso("As quantidades precisam ser números inteiros.", codigo="quantidades")
            if not str(linha).isdecimal():
                raise ErroDeUso("As quantidades não são válidas.", codigo="quantidades")
            escolhidas += _escolher(con, grupos.get(int(linha), []), quantas, escolha)
    else:
        todas = [c for c, _ in linhas]
        if quantidade is not None and (type(quantidade) is not int or quantidade < 1):
            raise ErroDeUso("A quantidade precisa ser um número maior que zero.", codigo="quantidade")
        escolhidas = _escolher(con, todas, quantidade, escolha) if quantidade else todas
    if not escolhidas:
        raise ErroDeUso("As quantidades somam zero.", fazer="Escreva quantas questões quer.", codigo="vazio")
    origem = [{"tipo": "filtro", "criterios": criterios}]
    caderno = cadernos.de_codigos(con, nome, escolhidas, pasta, "materia", origem=origem)
    lugar = con.execute("SELECT c.nome, p.nome FROM caderno c JOIN pasta p ON p.id = c.pasta WHERE c.id = ?", (caderno,)).fetchone()
    return {"caderno": caderno, "codigos": escolhidas, "nome": lugar[0], "pasta": lugar[1]}


def da_prova(con, prova):
    """O filtro que leva às questões da prova: ano e cargo, sem as próprias (simulados.md)."""
    p = con.execute("SELECT orgao, cargo, ano FROM prova WHERE id = ?", (prova,)).fetchone()
    if not p:
        raise NaoEncontrado("Esta prova")
    return {"formato": "objetivas", "anos": [p["ano"]], "cargos": [[p["orgao"], p["cargo"]]], "excluir": ["proprias"]}


def descrever(con, criterios):
    """Os critérios em palavras, para a aba de configurações do caderno e para a lista ativa."""
    c = conferir(criterios)
    arvore = None
    partes = [FORMATOS[c["formato"]]]
    if c.get("nos"):
        arvore = _Arvore(con)
        partes.append("Matéria e assunto: " + ", ".join(" › ".join(arvore.caminho(n)) or "(apagado)" for n in c["nos"]))
    rotulos = {"bancas": "Banca", "anos": "Ano", "carreiras": "Carreira", "escolaridades": "Escolaridade", "formacoes": "Formação", "regioes": "Região", "orgaos": "Órgão"}
    for k, rotulo in rotulos.items():
        if c.get(k):
            partes.append(f"{rotulo}: " + ", ".join(str(v) for v in c[k]))
    if c.get("cargos"):
        partes.append("Cargo: " + ", ".join(f"{cg} ({o})" for o, cg in c["cargos"]))
    if c.get("grupos"):
        nomes = {r["id"]: r["nome"] for r in con.execute("SELECT id, nome FROM grupo")}
        partes.append("Favoritas: " + ", ".join(nomes.get(g, "Sem grupo") if g else "Sem grupo" for g in c["grupos"]))
    if c.get("termos"):
        partes.append("Enunciado: " + ", ".join(f"“{t}”" for t in c["termos"]))
    for k, nomes in (("tipos", TIPOS), ("respostas", RESPOSTAS), ("dificuldades", DIFICULDADES), ("solucoes", SOLUCOES)):
        if c.get(k):
            partes.append(", ".join(nomes[v] for v in c[k]))
    for k in c.get("excluir", []):
        partes.append((EXCLUSOES_DISCURSIVAS if c["formato"] == "discursivas" else EXCLUSOES).get(k, EXCLUSOES[k]))
    for k in c.get("somente", []):
        partes.append(SOMENTE[k])
    return "Filtro: " + "; ".join(partes)


# Filtros salvos (sem limite de número, D36)


def _nome(valor):
    nome = uma_linha(valor or "")
    if not nome:
        raise ErroDeUso("Dê um nome ao filtro.", codigo="nome", campos=["nome"])
    if len(nome) > TAMANHO_DO_NOME:
        raise ErroDeUso(f"O nome passa de {TAMANHO_DO_NOME} letras.", codigo="nome", campos=["nome"])
    return nome


def _repetido(con, nome, fora=None):
    if con.execute("SELECT 1 FROM filtro_salvo WHERE chave = ? AND id IS NOT ?", (chave(nome), fora)).fetchone():
        raise ErroDeUso(f"Já existe um filtro chamado “{nome}”.", fazer="Escolha outro nome.", codigo="nome_repetido", campos=["nome"])


def salvar(con, nome, criterios):
    nome = _nome(nome)
    criterios = conferir(criterios)
    if not ativos(criterios):
        raise ErroDeUso("Escolha ao menos um critério antes de salvar.", codigo="sem_filtro")
    with gravacao(con):
        _repetido(con, nome)
        agora = carimbo()
        novo = con.execute(
            "INSERT INTO filtro_salvo (nome, chave, criterios, criado_em, alterado_em) VALUES (?, ?, ?, ?, ?)",
            (nome, chave(nome), json.dumps(criterios, ensure_ascii=False), agora, agora),
        ).lastrowid
    return {"id": novo, "nome": nome}


def salvos(con):
    return [
        {"id": r["id"], "nome": r["nome"], "criterios": json.loads(r["criterios"]), "alterado_em": r["alterado_em"]}
        for r in con.execute("SELECT * FROM filtro_salvo ORDER BY chave")
    ]


def _salvo(con, filtro):
    linha = con.execute("SELECT * FROM filtro_salvo WHERE id = ?", (filtro,)).fetchone()
    if not linha:
        raise NaoEncontrado("Este filtro")
    return linha


def carregar(con, filtro):
    linha = _salvo(con, filtro)
    return {"id": linha["id"], "nome": linha["nome"], "criterios": json.loads(linha["criterios"])}


def renomear(con, filtro, nome):
    _salvo(con, filtro)
    nome = _nome(nome)
    with gravacao(con):
        _repetido(con, nome, fora=filtro)
        con.execute("UPDATE filtro_salvo SET nome = ?, chave = ?, alterado_em = ? WHERE id = ?", (nome, chave(nome), carimbo(), filtro))
    return {"id": filtro, "nome": nome}


def excluir(con, filtro):
    linha = _salvo(con, filtro)
    with gravacao(con):
        con.execute("DELETE FROM filtro_salvo WHERE id = ?", (filtro,))
    return {"nome": linha["nome"]}


def planilha(linhas, total):
    """A tabela de quantidades numa planilha (.xlsx): matéria, encontradas, percentual e quantas vão."""
    from io import BytesIO

    from openpyxl import Workbook

    if not isinstance(linhas, list):
        raise ErroDeUso("A tabela não é válida.", codigo="planilha")
    livro = Workbook()
    folha = livro.active
    folha.title = "Quantidades"
    folha.append(["Matéria ou assunto", "Encontradas", "Percentual", "No caderno"])
    encontradas = sum(int(x.get("total") or 0) for x in linhas if isinstance(x, dict)) or 1
    for x in linhas:
        if isinstance(x, dict):
            folha.append([str(x.get("nome", ""))[:300], int(x.get("total") or 0), round(100 * int(x.get("total") or 0) / encontradas, 2), int(x.get("quantidade") or 0)])
    folha.append(["Total", sum(int(x.get("total") or 0) for x in linhas if isinstance(x, dict)), 100, int(total or 0)])
    folha.column_dimensions["A"].width = 60
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()
