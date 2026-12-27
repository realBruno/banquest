"""Peças de uma prova: blocos comuns gravados como provas separadas.

Fora da especificação: PLANO.md, "Etapa 8 (proposta)", parte 1, aprovada pelo usuário em 22/12/2026.

No Cebraspe, a prova de um cargo costuma ter um bloco comum a vários cargos ("Conhecimentos básicos",
"Para todos os cargos"…). As provas trazidas guardam esse bloco como uma prova à parte. Exemplo: na
PF 2025, a prova de Agente tem os itens 97 a 120, e os itens 1 a 60 e 61 a 96 estão em dois blocos.

Juntar liga as questões do bloco à prova do cargo, numa parte nova que lembra de onde veio
(`parte.peca`). A questão é a mesma, com o mesmo histórico. Separar desfaz.
"""

import re
from itertools import islice

from programa.regras import provas, referencias
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.texto import sem_acento

# Nome de bloco comum, e não de um cargo.
_BLOCO_COMUM = re.compile(r"^(conhecimentos|para (todos|os|o|as|a)\b|somente|bloco|parte comum|comum|prova (objetiva )?comum)")
_DEPOIS_DE_CARGO = re.compile(r"\bcargos?\b(.*)$")
_SEM_PESO = {"de", "da", "do", "das", "dos", "e", "o", "a", "os", "as", "para", "todos", "todas", "exceto", "ao", "area",
             "cargo", "cargos", "nivel", "superior", "medio", "especialidade", "em", "no", "na"}
MAXIMO_DE_OPCOES = 5
# Cargos que com certeza são de nível superior, e o que com certeza não é. "Técnico" fica de fora: há
# técnico de nível superior (Técnico em Assuntos Educacionais, na PF 2025).
_SUPERIOR = {"analista", "especialista", "auditor", "procurador", "delegado", "perito", "medico", "professor",
             "engenheiro", "advogado", "defensor", "juiz", "promotor", "psicologo", "enfermeiro", "contador",
             "economista", "arquiteto", "farmaceutico", "nutricionista", "odontologo", "cirurgiao", "dentista",
             "fisioterapeuta", "bibliotecario", "estatistico", "geologo", "biologo", "veterinario", "pedagogo"}
_NAO_SUPERIOR = {"auxiliar"}


def _palavras(texto):
    limpo = re.sub(r"[^a-z0-9 ]+", " ", sem_acento(texto or "").casefold())
    return [p for p in limpo.split() if p]


def _com_peso(palavras):
    return {p for p in palavras if p not in _SEM_PESO and not p.isdigit() and len(p) > 1}


def bloco_comum(cargo):
    return bool(_BLOCO_COMUM.match(" ".join(_palavras(cargo))))


def _nota(bloco, alvo):
    """Quanto o nome do bloco combina com o cargo da prova: 3 mesmo cargo, 2 o bloco cita o cargo,
    1 o bloco não diz para quem é, None não serve."""
    if not bloco_comum(bloco["cargo"]):
        return 3 if _com_peso(_palavras(bloco["cargo"])) == _com_peso(_palavras(alvo["cargo"])) else None
    nome = " ".join(_palavras(bloco["cargo"]))
    do_alvo = set(_palavras(alvo["cargo"]))
    nivel = "medio" if "nivel medio" in nome or "nivel fundamental" in nome else "superior" if "nivel superior" in nome else None
    if nivel == "medio" and do_alvo & _SUPERIOR or nivel == "superior" and do_alvo & _NAO_SUPERIOR:
        return None
    citado = _DEPOIS_DE_CARGO.search(nome)
    cargos = _com_peso(citado.group(1).split()) if citado else set()
    if cargos:
        return 2 if cargos <= _com_peso(do_alvo) else None
    return 2 if nivel == "superior" and do_alvo & _SUPERIOR else 1


def _cobrir(inicio, fim, blocos):
    """Combinações de blocos, em ordem, que cobrem os números de `inicio` a `fim` sem sobrar."""
    if inicio > fim:
        yield []
        return
    for b in blocos:
        if b["de"] == inicio and b["ate"] <= fim:
            for resto in _cobrir(b["ate"] + 1, fim, blocos):
                yield [b, *resto]


def _faixas(con):
    """Cada prova fora da lixeira, com a numeração e o concurso (banca, órgão e ano)."""
    linhas = con.execute(
        """SELECT p.id, p.nome, p.cargo, p.banca, p.orgao, p.ano,
                  min(qp.numero) AS de, max(qp.numero) AS ate, count(*) AS questoes
           FROM prova p JOIN questao_prova qp ON qp.prova = p.id
           WHERE p.excluida_em IS NULL GROUP BY p.id"""
    ).fetchall()
    return [dict(r) for r in linhas]


def _resumo(prova):
    return {c: prova[c] for c in ("id", "nome", "cargo", "de", "ate", "questoes")}


def sugestoes(con):
    """Provas que não começam no item 1 e os blocos do mesmo concurso que completam a numeração.

    "Sem dúvida": uma só combinação, ou uma que combina melhor pelo nome que as outras.
    "Com dúvida": duas ou mais que servem igualmente; o usuário escolhe.
    """
    concursos = {}
    questoes_de = {}
    for f in _faixas(con):
        concursos.setdefault((f["banca"], f["orgao"], f["ano"]), []).append(f)
    achadas = []
    for (banca, orgao, ano), provas in concursos.items():
        alvos = [p for p in provas if p["de"] > 1 and not bloco_comum(p["cargo"])]
        for alvo in alvos:
            blocos = sorted((b for b in provas if b["id"] != alvo["id"] and b["de"] >= 1 and b["ate"] < alvo["de"]),
                            key=lambda b: (b["de"], -b["ate"], b["id"]))
            opcoes = []
            for combinacao in islice(_cobrir(1, alvo["de"] - 1, blocos), 50):
                notas = [_nota(b, alvo) for b in combinacao]
                if None in notas:
                    continue
                opcoes.append(((min(notas), sum(notas) / len(notas)), combinacao))
            if not opcoes:
                continue
            opcoes.sort(key=lambda o: o[0], reverse=True)
            if len(opcoes) > 1:
                opcoes = _sem_repetir(con, opcoes, questoes_de)
            sem_duvida = len(opcoes) == 1 or opcoes[0][0] > opcoes[1][0]
            achadas.append({
                "prova": {**_resumo(alvo), "banca": banca, "orgao": orgao, "ano": ano},
                "sem_duvida": sem_duvida,
                "opcoes": [[_resumo(b) for b in c] for _, c in (opcoes[:1] if sem_duvida else opcoes[:MAXIMO_DE_OPCOES])],
            })
    # Um bloco que completa outra prova, ou que já está junto de outra, não é, ele mesmo, uma prova a
    # completar (o Bloco II da PF 2025; o pedaço do meio de uma prova em três).
    usados = {b["id"] for a in achadas for c in a["opcoes"] for b in c}
    usados |= {r[0] for r in con.execute("SELECT DISTINCT peca FROM parte WHERE peca IS NOT NULL")}
    achadas = [a for a in achadas if a["prova"]["id"] not in usados]
    for a in achadas:
        a["total"] = a["prova"]["questoes"] + sum(b["questoes"] for b in a["opcoes"][0])
    achadas.sort(key=lambda a: (-a["prova"]["ano"], a["prova"]["orgao"], a["prova"]["cargo"], a["prova"]["id"]))
    return {
        "sem_duvida": [a for a in achadas if a["sem_duvida"]],
        "com_duvida": [a for a in achadas if not a["sem_duvida"]],
    }


def _sem_repetir(con, opcoes, questoes_de):
    """Duas combinações com as mesmas questões contam como uma: a mesma prova gravada duas vezes, às vezes
    com questões repetidas (o mesmo número e o mesmo enunciado, com códigos diferentes)."""
    def questoes(b):
        if b["id"] not in questoes_de:
            questoes_de[b["id"]] = frozenset(
                (r[0], hash(r[1])) for r in con.execute(
                    "SELECT qp.numero, q.enunciado FROM questao_prova qp JOIN questao q ON q.codigo = qp.questao WHERE qp.prova = ?",
                    (b["id"],)))
        return questoes_de[b["id"]]
    vistas, unicas = set(), []
    for nota, combinacao in opcoes:
        marca = tuple(questoes(b) for b in combinacao)
        if marca not in vistas:
            vistas.add(marca)
            unicas.append((nota, combinacao))
    return unicas


def _prova(con, prova):
    linha = con.execute("SELECT id, nome, cargo, excluida_em FROM prova WHERE id = ?", (prova,)).fetchone()
    if not linha:
        raise NaoEncontrado("Esta prova")
    return linha


def _faixa(numeros):
    numeros = sorted(numeros)
    return f"{numeros[0]}" if len(numeros) == 1 else f"{numeros[0]} a {numeros[-1]}"


def _reordenar(con, prova):
    """Questões e partes na ordem dos números, depois de juntar ou separar."""
    linhas = con.execute(
        "SELECT questao FROM questao_prova WHERE prova = ? ORDER BY numero, ordem, questao", (prova,)
    ).fetchall()
    con.executemany("UPDATE questao_prova SET ordem = ? WHERE prova = ? AND questao = ?",
                    [(i + 1, prova, r[0]) for i, r in enumerate(linhas)])
    partes = con.execute(
        """SELECT pa.id FROM parte pa WHERE pa.prova = ?
           ORDER BY (SELECT min(numero) FROM questao_prova WHERE parte = pa.id), pa.ordem, pa.id""",
        (prova,),
    ).fetchall()
    con.executemany("UPDATE parte SET ordem = ? WHERE id = ?", [(i + 1, r[0]) for i, r in enumerate(partes)])


def _juntar_uma(con, prova, peca):
    alvo = _prova(con, prova)
    bloco = _prova(con, peca)
    if peca == prova:
        raise ErroDeUso("Uma prova não pode ser peça dela mesma.", codigo="mesma_prova")
    if alvo["excluida_em"] or bloco["excluida_em"]:
        raise ErroDeUso("Uma das provas está na lixeira.", fazer="Restaure a prova antes de juntar.", codigo="lixeira")
    if con.execute("SELECT 1 FROM parte WHERE prova = ? AND peca = ?", (prova, peca)).fetchone():
        raise ErroDeUso(f"“{bloco['nome']}” já está junta desta prova.", codigo="ja_junta")
    linhas = con.execute(
        """SELECT qp.questao, qp.numero, qp.parte, pa.nome AS nome_da_parte
           FROM questao_prova qp LEFT JOIN parte pa ON pa.id = qp.parte
           WHERE qp.prova = ? ORDER BY qp.ordem""",
        (peca,),
    ).fetchall()
    if not linhas:
        raise ErroDeUso(f"“{bloco['nome']}” está sem questões.", codigo="peca_vazia")
    ja = {r[0]: r[1] for r in con.execute("SELECT questao, numero FROM questao_prova WHERE prova = ?", (prova,))}
    repetidos = {r["numero"] for r in linhas} & set(ja.values())
    if repetidos:
        raise ErroDeUso(
            f"Os números {_faixa(repetidos)} já existem em “{alvo['nome']}”.",
            preservado="Nenhuma das duas provas mudou.",
            fazer="Junte só peças com números que faltam na prova.",
            codigo="numeros_repetidos",
        )
    if any(r["questao"] in ja for r in linhas):
        raise ErroDeUso(f"Algumas questões de “{bloco['nome']}” já estão em “{alvo['nome']}”.", codigo="questoes_repetidas")
    nomes = {r[0] for r in con.execute("SELECT nome FROM parte WHERE prova = ?", (prova,))}
    partes_novas = {}
    grupos = {}
    for r in linhas:
        grupos.setdefault(r["parte"], []).append(r)
    for parte, itens in grupos.items():
        nome = itens[0]["nome_da_parte"] or bloco["cargo"]
        if nome in nomes:
            nome = f"{nome} · itens {_faixa([i['numero'] for i in itens])}"
        nomes.add(nome)
        partes_novas[parte] = con.execute(
            "INSERT INTO parte (prova, nome, ordem, peca) VALUES (?, ?, 0, ?)", (prova, nome, peca)
        ).lastrowid
    con.executemany(
        "INSERT INTO questao_prova (prova, questao, parte, numero, ordem) VALUES (?, ?, ?, ?, 0)",
        [(prova, r["questao"], partes_novas[r["parte"]], r["numero"]) for r in linhas],
    )
    return len(linhas)


def _renomear(con, prova, nome, antes):
    dados = provas.obter(con, prova) | {"nome": nome}
    con.execute("UPDATE prova SET nome = ?, chave = ?, busca = ?, nome_antes_de_juntar = ? WHERE id = ?",
                (nome, provas.chave_da_prova(dados), provas._busca(dados), antes, prova))


def _tirar_fim_repetido(con, prova):
    """"PF 2025 – Agente – Conhecimentos específicos" vira "PF 2025 – Agente" quando a prova, antes de juntar,
    só tem essa parte. O nome antigo fica guardado para voltar ao separar."""
    if con.execute("SELECT 1 FROM parte WHERE prova = ? AND peca IS NOT NULL", (prova,)).fetchone():
        return
    proprias = [r[0] for r in con.execute("SELECT nome FROM parte WHERE prova = ? AND peca IS NULL", (prova,))]
    nome = con.execute("SELECT nome FROM prova WHERE id = ?", (prova,)).fetchone()[0]
    if len(proprias) == 1:
        for traco in (" – ", " - ", " — "):
            fim = f"{traco}{proprias[0]}"
            if nome.endswith(fim) and len(nome) > len(fim):
                _renomear(con, prova, nome[: -len(fim)], nome)
                return


def _voltar_nome(con, prova):
    if con.execute("SELECT 1 FROM parte WHERE prova = ? AND peca IS NOT NULL", (prova,)).fetchone():
        return
    antes = con.execute("SELECT nome_antes_de_juntar, nome FROM prova WHERE id = ?", (prova,)).fetchone()
    if antes[0] is None:
        return
    # Se o usuário trocou o nome depois de juntar, o nome dele fica.
    _renomear(con, prova, antes[0] if antes[0].startswith(antes[1]) else antes[1], None)


def juntar(con, pares):
    """`pares`: [{"prova": id, "pecas": [id, …]}]. Tudo ou nada."""
    pares = _conferir_pares(pares)
    feitas = []
    with gravacao(con):
        for prova, pecas in pares:
            _prova(con, prova)
            _tirar_fim_repetido(con, prova)
            for peca in pecas:
                _juntar_uma(con, prova, peca)
            _reordenar(con, prova)
            referencias.refazer_da_prova(con, prova)
            feitas.append(_depois(con, prova))
    return {"provas": feitas}


def separar(con, pares):
    """Desfaz: tira da prova as questões que vieram das peças. As peças continuam como eram."""
    pares = _conferir_pares(pares)
    feitas = []
    with gravacao(con):
        for prova, pecas in pares:
            _prova(con, prova)
            saem = set()
            for peca in pecas:
                partes = [r[0] for r in con.execute("SELECT id FROM parte WHERE prova = ? AND peca = ?", (prova, peca))]
                if not partes:
                    raise ErroDeUso("Esta peça não está junta desta prova.", codigo="nao_junta")
                for parte in partes:
                    questoes = [r[0] for r in con.execute(
                        """SELECT questao FROM questao_prova WHERE prova = ? AND parte = ?
                             AND questao IN (SELECT questao FROM questao_prova WHERE prova = ?)""",
                        (prova, parte, peca))]
                    con.executemany("DELETE FROM questao_prova WHERE prova = ? AND questao = ?",
                                    [(prova, q) for q in questoes])
                    saem.update(questoes)
                    con.execute("UPDATE questao_prova SET parte = NULL WHERE parte = ?", (parte,))
                    con.execute("DELETE FROM parte WHERE id = ?", (parte,))
            _reordenar(con, prova)
            _voltar_nome(con, prova)
            referencias.refazer_da_prova(con, prova)
            referencias.refazer(con, saem)
            feitas.append(_depois(con, prova))
    return {"provas": feitas}


def _conferir_pares(pares):
    if not isinstance(pares, list) or not pares:
        raise ErroDeUso("Nenhuma prova foi escolhida.", codigo="pares")
    limpos = []
    for par in pares:
        try:
            prova = int(par["prova"])
            pecas = [int(p) for p in par["pecas"]]
        except (KeyError, TypeError, ValueError):
            raise ErroDeUso("A escolha das peças não é válida.", codigo="pares") from None
        if not pecas or len(set(pecas)) != len(pecas):
            raise ErroDeUso("A escolha das peças não é válida.", codigo="pares")
        limpos.append((prova, pecas))
    return limpos


def _depois(con, prova):
    linha = con.execute(
        "SELECT p.id, p.nome, (SELECT count(*) FROM questao_prova WHERE prova = p.id) AS questoes FROM prova p WHERE p.id = ?",
        (prova,),
    ).fetchone()
    return dict(linha)


def da_prova(con, prova):
    """Para a página da prova: as peças juntas nela e as provas em que ela é peça."""
    juntas = {}
    for r in con.execute(
        """SELECT pa.peca, pa.nome, p.nome AS nome_da_peca, p.cargo, p.excluida_em,
                  (SELECT min(numero) FROM questao_prova WHERE parte = pa.id) AS de,
                  (SELECT max(numero) FROM questao_prova WHERE parte = pa.id) AS ate,
                  (SELECT count(*) FROM questao_prova WHERE parte = pa.id) AS questoes
           FROM parte pa JOIN prova p ON p.id = pa.peca WHERE pa.prova = ? ORDER BY pa.ordem""",
        (prova,),
    ):
        j = juntas.setdefault(r["peca"], {"id": r["peca"], "nome": r["nome_da_peca"], "cargo": r["cargo"],
                                          "na_lixeira": bool(r["excluida_em"]), "partes": [], "questoes": 0,
                                          "de": r["de"], "ate": r["ate"]})
        j["partes"].append(r["nome"])
        j["questoes"] += r["questoes"]
        j["de"] = min(j["de"], r["de"]) if r["de"] is not None else j["de"]
        j["ate"] = max(j["ate"], r["ate"]) if r["ate"] is not None else j["ate"]
    em = [dict(r) for r in con.execute(
        """SELECT DISTINCT p.id, p.nome FROM parte pa JOIN prova p ON p.id = pa.prova
           WHERE pa.peca = ? AND p.excluida_em IS NULL ORDER BY p.nome""",
        (prova,),
    )]
    return {"juntas": list(juntas.values()), "peca_de": em}


def candidatas(con, prova):
    """Provas do mesmo concurso que podem ser juntadas a esta, com a numeração de cada uma."""
    alvo = con.execute("SELECT id, banca, orgao, ano, cargo FROM prova WHERE id = ?", (prova,)).fetchone()
    if not alvo:
        raise NaoEncontrado("Esta prova")
    numeros = {r[0] for r in con.execute("SELECT numero FROM questao_prova WHERE prova = ?", (prova,))}
    juntas = {r[0] for r in con.execute("SELECT peca FROM parte WHERE prova = ? AND peca IS NOT NULL", (prova,))}
    lista = []
    for r in con.execute(
        """SELECT p.id, p.nome, p.cargo, min(qp.numero) AS de, max(qp.numero) AS ate, count(*) AS questoes,
                  group_concat(qp.numero) AS numeros
           FROM prova p JOIN questao_prova qp ON qp.prova = p.id
           WHERE p.banca = ? AND p.orgao = ? AND p.ano = ? AND p.id <> ? AND p.excluida_em IS NULL
           GROUP BY p.id ORDER BY min(qp.numero), p.cargo""",
        (alvo["banca"], alvo["orgao"], alvo["ano"], prova),
    ):
        repetidos = {int(n) for n in r["numeros"].split(",")} & numeros
        item = {c: r[c] for c in ("id", "nome", "cargo", "de", "ate", "questoes")}
        item["junta"] = r["id"] in juntas
        item["repetidos"] = _faixa(repetidos) if repetidos else None
        lista.append(item)
    return {"provas": lista}
