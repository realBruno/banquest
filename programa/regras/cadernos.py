"""Pastas e cadernos: guardar seleções de questões, resolvê-las aos poucos e criar outras a partir delas.

Um caderno é uma lista ordenada de questões (os itens). Cada item guarda a marcação pendente e a
resposta atual neste caderno, que aponta para uma resposta do histórico. Zerar desfaz só a ligação:
a resposta continua no histórico (dominio-produto, regra 2).

A origem do caderno diz de onde as questões vieram, em grupos:
    {"tipo": "prova", "prova": 12}
    {"tipo": "no", "no": 34}                      matéria ou assunto, com os de dentro
    {"tipo": "codigos", "codigos": [1, 2, 3]}
    {"tipo": "filtro", "criterios": {...}}        ver filtro.py
Cada grupo pode ter "sem_resolvidas": true. "Verificar questões novas" refaz a origem sem o corte de
quantidade.
"""

import json
import random

from programa.regras import preferencias
from programa.regras.banco import em_lotes, gravacao, marcas
from programa.regras.erros import ErroDeUso, NaoEncontrado, exigir_confirmacao
from programa.regras.tempo import carimbo, ha_dias
from programa.regras.texto import chave, uma_linha

DIAS_NA_LIXEIRA = 30  # D35
PALAVRA_PASTA = "EXCLUIR"
PALAVRA_APAGAR = "APAGAR"
TAMANHO_DO_NOME = 120

ORGANIZACOES = {
    "materia": "Matéria e assunto",
    "relevancia": "Relevância",
    "prova": "Concurso e prova",
    "banca_ano": "Banca e ano",
    "ano": "Ano",
    "carreira": "Carreira",
    "formacao": "Formação",
}
ORDENS_DO_TOPICO = {"data": "Data", "dificuldade": "Dificuldade"}


def _nome(valor, o_que="o caderno"):
    nome = uma_linha(valor)
    if not nome:
        raise ErroDeUso(f"Falta o nome d{o_que[0]} {o_que[2:]}.", fazer="Escreva um nome.", codigo="nome")
    if len(nome) > TAMANHO_DO_NOME:
        raise ErroDeUso(
            f"O nome passa de {TAMANHO_DO_NOME} letras.", fazer="Escreva um nome mais curto.", codigo="nome"
        )
    return nome


# Pastas


def pasta_inicial(con):
    return con.execute("SELECT id FROM pasta WHERE inicial = 1").fetchone()[0]


def obter_pasta(con, pasta):
    linha = con.execute("SELECT * FROM pasta WHERE id = ?", (pasta,)).fetchone()
    if not linha:
        raise NaoEncontrado("Esta pasta")
    return linha


def _recusar_pasta_repetida(con, mae, nome, fora=None):
    achada = con.execute(
        "SELECT id FROM pasta WHERE COALESCE(mae, 0) = ? AND chave = ? AND id IS NOT ?",
        (mae or 0, chave(nome), fora),
    ).fetchone()
    if achada:
        raise ErroDeUso("Já existe uma pasta com este nome aqui.", fazer="Escolha outro nome.", codigo="repetida")


def criar_pasta(con, nome, mae=None):
    """Pasta ou subpasta. Existe um nível só de subpasta."""
    nome = _nome(nome, "a pasta")
    if mae is not None and obter_pasta(con, mae)["mae"] is not None:
        raise ErroDeUso(
            "Uma subpasta não pode ter outra dentro.",
            fazer="Crie a pasta dentro de uma pasta principal.",
            codigo="nivel",
        )
    with gravacao(con):
        _recusar_pasta_repetida(con, mae, nome)
        return con.execute(
            "INSERT INTO pasta (nome, chave, mae, criada_em) VALUES (?, ?, ?, ?)",
            (nome, chave(nome), mae, carimbo()),
        ).lastrowid


def renomear_pasta(con, pasta, nome):
    nome = _nome(nome, "a pasta")
    linha = obter_pasta(con, pasta)
    with gravacao(con):
        _recusar_pasta_repetida(con, linha["mae"], nome, fora=pasta)
        con.execute("UPDATE pasta SET nome = ?, chave = ? WHERE id = ?", (nome, chave(nome), pasta))


def _pastas_de_dentro(con, pasta):
    return [pasta] + [r[0] for r in con.execute("SELECT id FROM pasta WHERE mae = ?", (pasta,))]


def impacto_da_pasta(con, pasta):
    obter_pasta(con, pasta)
    dentro = _pastas_de_dentro(con, pasta)
    return {
        "subpastas": len(dentro) - 1,
        "cadernos": con.execute(
            f"SELECT count(*) FROM caderno WHERE excluido_em IS NULL AND pasta IN ({marcas(dentro)})", dentro
        ).fetchone()[0],
    }


def excluir_pasta(con, pasta, confirmacao):
    """Apaga a pasta e as subpastas. Os cadernos vão para a lixeira (D35); nada se perde."""
    if obter_pasta(con, pasta)["inicial"]:
        raise ErroDeUso("A pasta inicial não pode ser excluída.", codigo="inicial")
    exigir_confirmacao(confirmacao, PALAVRA_PASTA)
    dentro = _pastas_de_dentro(con, pasta)
    with gravacao(con):
        cursor = con.execute(
            f"UPDATE caderno SET excluido_em = ? WHERE excluido_em IS NULL AND pasta IN ({marcas(dentro)})",
            (carimbo(), *dentro),
        )
        con.execute("DELETE FROM pasta WHERE id = ?", (pasta,))
    return {"cadernos": cursor.rowcount}


def listar_pastas(con):
    """Pastas principais, com o total de cadernos (os das subpastas também)."""
    totais = {
        r[0]: r[1]
        for r in con.execute(
            """SELECT COALESCE(p.mae, p.id), count(c.id) FROM pasta p
               LEFT JOIN caderno c ON c.pasta = p.id AND c.excluido_em IS NULL GROUP BY 1"""
        )
    }
    return [
        {"id": r["id"], "nome": r["nome"], "inicial": bool(r["inicial"]), "cadernos": totais.get(r["id"], 0),
         "subpastas": r["subpastas"]}
        for r in con.execute(
            """SELECT p.*, (SELECT count(*) FROM pasta s WHERE s.mae = p.id) AS subpastas
               FROM pasta p WHERE mae IS NULL ORDER BY inicial DESC, chave"""
        )
    ]


def todas_as_pastas(con):
    """Para escolher destino: pastas principais, cada uma com as subpastas."""
    principais = listar_pastas(con)
    for p in principais:
        p["dentro"] = [
            {"id": r["id"], "nome": r["nome"]}
            for r in con.execute("SELECT id, nome FROM pasta WHERE mae = ? ORDER BY chave", (p["id"],))
        ]
    return principais


_ORDENS_DA_PASTA = {"nome": "lower(c.nome), c.id", "criacao": "c.criado_em DESC, c.id DESC",
                    "acesso": "COALESCE(c.aberto_em, '') DESC, c.id DESC"}


def _resumo_dos_cadernos(con, onde, valores, ordem="nome"):
    return [
        dict(r) | {"atalho": bool(r["atalho"])}
        for r in con.execute(
            f"""SELECT c.id, c.nome, c.pasta, c.criado_em, c.aberto_em, c.atalho, c.excluido_em,
                       (SELECT count(*) FROM caderno_item i WHERE i.caderno = c.id) AS questoes,
                       (SELECT nome FROM pasta WHERE id = c.pasta) AS pasta_nome
                FROM caderno c WHERE {onde} ORDER BY {_ORDENS_DA_PASTA[ordem]}""",
            valores,
        )
    ]


def conteudo_da_pasta(con, pasta, ordem="nome"):
    if ordem not in _ORDENS_DA_PASTA:
        ordem = "nome"
    linha = obter_pasta(con, pasta)
    mae = obter_pasta(con, linha["mae"]) if linha["mae"] else None
    subpastas = []
    if not mae:
        for s in con.execute("SELECT id, nome FROM pasta WHERE mae = ? ORDER BY chave", (pasta,)).fetchall():
            subpastas.append({"id": s["id"], "nome": s["nome"],
                              "cadernos": _resumo_dos_cadernos(con, "c.pasta = ? AND c.excluido_em IS NULL", (s["id"],), ordem)})
    return {
        "id": linha["id"], "nome": linha["nome"], "inicial": bool(linha["inicial"]),
        "mae": {"id": mae["id"], "nome": mae["nome"]} if mae else None,
        "subpastas": subpastas,
        "cadernos": _resumo_dos_cadernos(con, "c.pasta = ? AND c.excluido_em IS NULL", (pasta,), ordem),
    }


def buscar(con, texto):
    """Cadernos pelo nome, sem acento e sem maiúscula."""
    procura = chave(texto)
    if not procura:
        return []
    achados = []
    for c in _resumo_dos_cadernos(con, "c.excluido_em IS NULL", ()):
        if procura in chave(c["nome"]):
            achados.append(c | {"caminho": caminho_da_pasta(con, c["pasta"])})
    return achados


def caminho_da_pasta(con, pasta):
    nomes = []
    while pasta is not None:
        linha = con.execute("SELECT nome, mae FROM pasta WHERE id = ?", (pasta,)).fetchone()
        if not linha:
            break
        nomes.insert(0, linha["nome"])
        pasta = linha["mae"]
    return nomes


# Desempenho sob demanda (lista de pastas)


def desempenho(con, cadernos):
    """Soma de resolvidas, acertos e erros. A questão repetida conta uma vez em cada caderno."""
    conta = {"questoes": 0, "resolvidas": 0, "acertos": 0, "erros": 0}
    for lote in em_lotes(cadernos):
        r = con.execute(
            f"""SELECT count(*),
                       count(CASE WHEN r.resultado IN ('certa', 'errada') AND q.situacao <> 'anulada' THEN 1 END),
                       count(CASE WHEN r.resultado = 'certa' AND q.situacao <> 'anulada' THEN 1 END),
                       count(CASE WHEN r.resultado = 'errada' AND q.situacao <> 'anulada' THEN 1 END)
                FROM caderno_item i JOIN questao q ON q.codigo = i.questao
                LEFT JOIN resposta r ON r.id = i.resposta
                WHERE i.caderno IN ({marcas(lote)})""",
            lote,
        ).fetchone()
        for nome, valor in zip(conta, r):
            conta[nome] += valor
    return conta


def desempenho_da_pasta(con, pasta):
    dentro = _pastas_de_dentro(con, pasta)
    cadernos = [
        r[0]
        for r in con.execute(
            f"SELECT id FROM caderno WHERE excluido_em IS NULL AND pasta IN ({marcas(dentro)})", dentro
        )
    ]
    return desempenho(con, cadernos)


# Caderno


def obter(con, caderno, na_lixeira=False):
    linha = con.execute("SELECT * FROM caderno WHERE id = ?", (caderno,)).fetchone()
    if not linha or (linha["excluido_em"] and not na_lixeira):
        raise NaoEncontrado("Este caderno")
    return linha


def _destino(con, pasta):
    if pasta is None:
        return pasta_inicial(con)
    obter_pasta(con, pasta)
    return pasta


def renomear(con, caderno, nome):
    nome = _nome(nome)
    obter(con, caderno)
    with gravacao(con):
        con.execute("UPDATE caderno SET nome = ? WHERE id = ?", (nome, caderno))


def mover(con, cadernos, pasta):
    """Muda de pasta. O atalho continua (D17)."""
    pasta = _destino(con, pasta)
    with gravacao(con):
        for c in cadernos:
            obter(con, c)
            con.execute("UPDATE caderno SET pasta = ? WHERE id = ?", (pasta, c))


def ligar_atalho(con, caderno, ligado=True):
    obter(con, caderno)
    with gravacao(con):
        con.execute("UPDATE caderno SET atalho = ? WHERE id = ?", (int(bool(ligado)), caderno))


def atalhos(con):
    return _resumo_dos_cadernos(con, "c.atalho = 1 AND c.excluido_em IS NULL", ())


def recentes(con, quantos=5):
    """Os últimos cadernos abertos (D32)."""
    return _resumo_dos_cadernos(con, "c.aberto_em IS NOT NULL AND c.excluido_em IS NULL", (), "acesso")[:quantos]


# Lixeira


def excluir(con, cadernos):
    """Manda para a lixeira. Questões e histórico ficam."""
    with gravacao(con):
        for c in cadernos:
            obter(con, c)
            con.execute("UPDATE caderno SET excluido_em = ? WHERE id = ?", (carimbo(), c))


def restaurar(con, caderno, pasta):
    """Restaurar é mover para uma pasta escolhida."""
    obter(con, caderno, na_lixeira=True)
    pasta = _destino(con, pasta)
    with gravacao(con):
        con.execute("UPDATE caderno SET excluido_em = NULL, pasta = ? WHERE id = ?", (pasta, caderno))


def perdas(con, caderno):
    obter(con, caderno, na_lixeira=True)
    r = con.execute(
        "SELECT count(*), count(resposta) FROM caderno_item WHERE caderno = ?", (caderno,)
    ).fetchone()
    return {"questoes": r[0], "respostas": r[1]}


def apagar_de_vez(con, caderno, confirmacao, informado):
    """Apaga o caderno da lixeira. As questões e as respostas do histórico continuam."""
    exigir_confirmacao(confirmacao, PALAVRA_APAGAR)
    atuais = perdas(con, caderno)
    if not obter(con, caderno, na_lixeira=True)["excluido_em"]:
        raise ErroDeUso("Só um caderno que está na lixeira pode ser apagado de vez.", codigo="fora_da_lixeira")
    if informado != atuais:
        raise ErroDeUso("O caderno mudou desde a confirmação.", fazer="Confira os números e confirme de novo.",
                        codigo="mudou", perdas=atuais)
    with gravacao(con):
        con.execute("DELETE FROM caderno WHERE id = ?", (caderno,))


def na_lixeira(con):
    limite = carimbo(ha_dias(DIAS_NA_LIXEIRA))
    return [
        c | {"perdas": perdas(con, c["id"]), "vence": c["excluido_em"] < limite}
        for c in _resumo_dos_cadernos(con, "c.excluido_em IS NOT NULL", (), "nome")
    ]


def esvaziar_vencidos(con):
    """Depois de 30 dias, o caderno some sozinho. PROVISORIO: ver DUVIDAS #27."""
    limite = carimbo(ha_dias(DIAS_NA_LIXEIRA))
    with gravacao(con):
        return con.execute(
            "DELETE FROM caderno WHERE excluido_em IS NOT NULL AND excluido_em < ?", (limite,)
        ).rowcount


# Origem


def _conferir_origem(grupos):
    if not isinstance(grupos, list) or not grupos:
        raise ErroDeUso("Falta dizer de onde vêm as questões.", codigo="origem")
    limpos = []
    for g in grupos:
        tipo = g.get("tipo") if isinstance(g, dict) else None
        if tipo == "prova" and isinstance(g.get("prova"), int):
            limpo = {"tipo": "prova", "prova": g["prova"]}
        elif tipo == "no" and isinstance(g.get("no"), int):
            limpo = {"tipo": "no", "no": g["no"]}
        elif tipo == "filtro":
            from programa.regras import filtro

            limpo = {"tipo": "filtro", "criterios": filtro.conferir(g.get("criterios"))}
        elif tipo == "codigos" and isinstance(g.get("codigos"), list):
            codigos = list(dict.fromkeys(c for c in g["codigos"] if type(c) is int))
            limpo = {"tipo": "codigos", "codigos": codigos}
        else:
            raise ErroDeUso("A origem das questões não é válida.", codigo="origem")
        if g.get("sem_resolvidas"):
            limpo["sem_resolvidas"] = True
        limpos.append(limpo)
    return limpos


def _ramo(con, no):
    return [
        r[0]
        for r in con.execute(
            """WITH RECURSIVE dentro (id) AS (
                 SELECT id FROM no WHERE id = ? UNION ALL SELECT no.id FROM no JOIN dentro ON no.pai = dentro.id)
               SELECT id FROM dentro""",
            (no,),
        )
    ]


def resolvidas(con, codigos):
    """As questões que já têm alguma resposta no histórico, de qualquer lugar."""
    achadas = set()
    for lote in em_lotes(codigos):
        achadas.update(
            r[0] for r in con.execute(f"SELECT DISTINCT questao FROM resposta WHERE questao IN ({marcas(lote)})", lote)
        )
    return achadas


def questoes_da_origem(con, grupos, com_sem_resolvidas=True):
    """Códigos das questões da origem, sem repetir. `com_sem_resolvidas=False` ignora essa opção."""
    vistos, lista = set(), []
    for g in grupos:
        if g["tipo"] == "prova":
            achados = [r[0] for r in con.execute("SELECT questao FROM questao_prova WHERE prova = ? ORDER BY ordem", (g["prova"],))]
        elif g["tipo"] == "filtro":
            from programa.regras import filtro

            achados = filtro.codigos(con, g["criterios"])
        elif g["tipo"] == "no":
            achados = []
            for lote in em_lotes(_ramo(con, g["no"])):
                achados += [
                    r[0]
                    for r in con.execute(
                        f"SELECT codigo FROM questao WHERE oculta = 0 AND no IN ({marcas(lote)}) ORDER BY prova_ref, ordem_ref, codigo",
                        lote,
                    )
                ]
        else:
            existem = set()
            for lote in em_lotes(g["codigos"]):
                existem.update(r[0] for r in con.execute(f"SELECT codigo FROM questao WHERE codigo IN ({marcas(lote)})", lote))
            achados = [c for c in g["codigos"] if c in existem]
        if com_sem_resolvidas and g.get("sem_resolvidas"):
            ja = resolvidas(con, achados)
            achados = [c for c in achados if c not in ja]
        for c in achados:
            if c not in vistos:
                vistos.add(c)
                lista.append(c)
    return lista


def contar_da_origem(con, origem):
    """Quantas questões o caderno teria, para a prévia da caixa de criar."""
    return len(questoes_da_origem(con, _conferir_origem(origem)))


def descrever_origem(con, grupos):
    """Frases para a aba de configurações."""
    frases = []
    for g in grupos:
        if g["tipo"] == "prova":
            p = con.execute("SELECT nome, orgao, ano FROM prova WHERE id = ?", (g["prova"],)).fetchone()
            frase = f"Prova: {p['nome']} ({p['orgao']}, {p['ano']})" if p else "Prova que não existe mais"
        elif g["tipo"] == "filtro":
            from programa.regras import filtro

            frase = filtro.descrever(con, g["criterios"])
        elif g["tipo"] == "no":
            nomes = _caminho_do_no(con, g["no"])
            frase = f"Matéria e assunto: {' › '.join(nomes)}" if nomes else "Matéria ou assunto que não existe mais"
        else:
            n = len(g["codigos"])
            frase = f"{n} {'questão escolhida' if n == 1 else 'questões escolhidas'} pelo código"
        if g.get("sem_resolvidas"):
            frase += ", sem as já resolvidas"
        frases.append(frase)
    return frases


def _caminho_do_no(con, no):
    nomes = []
    while no is not None:
        linha = con.execute("SELECT nome, pai FROM no WHERE id = ?", (no,)).fetchone()
        if not linha:
            return []
        nomes.insert(0, linha["nome"])
        no = linha["pai"]
    return nomes


# Ordem e tópicos


class _Arvore:
    """Posição de cada nó na árvore (de cima para baixo) e o caminho dele."""

    def __init__(self, con):
        alfabetica = preferencias.ler(con, "ordem_arvore") == "alfabetica"
        filhos = {}
        self.nomes = {}
        self.pai = {}
        for r in con.execute("SELECT id, pai, nome, chave, ordem FROM no"):
            filhos.setdefault(r["pai"], []).append((r["chave"] if alfabetica else r["ordem"], r["id"]))
            self.nomes[r["id"]] = r["nome"]
            self.pai[r["id"]] = r["pai"]
        self.posicao = {}
        pilha = [i for _, i in sorted(filhos.get(None, []), reverse=True)]
        while pilha:
            no = pilha.pop()
            self.posicao[no] = len(self.posicao)
            pilha += [i for _, i in sorted(filhos.get(no, []), reverse=True)]
        self._caminhos = {}

    def caminho(self, no):
        if no not in self._caminhos:
            nomes, atual = [], no
            while atual is not None and atual in self.nomes:
                nomes.insert(0, self.nomes[atual])
                atual = self.pai[atual]
            self._caminhos[no] = nomes
        return self._caminhos[no]

    def materia(self, no):
        atual = no
        while self.pai.get(atual) is not None:
            atual = self.pai[atual]
        return atual


def informacoes(con, codigos):
    """O que a ordem e os tópicos precisam de cada questão: nó, dificuldade e a prova de referência."""
    info = {}
    for lote in em_lotes(codigos):
        for r in con.execute(
            f"""SELECT q.codigo, q.no, q.dificuldade,
                       COALESCE(NULLIF(q.prova_ref, 0),
                                (SELECT min(prova) FROM questao_prova WHERE questao = q.codigo)) AS prova
                FROM questao q WHERE q.codigo IN ({marcas(lote)})""",
            lote,
        ):
            info[r["codigo"]] = {"no": r["no"], "dificuldade": r["dificuldade"], "prova": r["prova"], "numero": None, "ordem": 0}
        for r in con.execute(
            f"SELECT questao, prova, numero, ordem FROM questao_prova WHERE questao IN ({marcas(lote)})", lote
        ):
            q = info.get(r["questao"])
            if q and q["prova"] == r["prova"]:
                q["numero"], q["ordem"] = r["numero"], r["ordem"]
    provas = {p for q in info.values() if (p := q["prova"])}
    dados = {}
    for lote in em_lotes(provas):
        for r in con.execute(
            f"SELECT id, nome, orgao, banca, ano, data, carreira, formacao FROM prova WHERE id IN ({marcas(lote)})", lote
        ):
            dados[r["id"]] = dict(r)
    for q in info.values():
        q["dados"] = dados.get(q["prova"])
    return info


def _sem(valor):
    """Para ordenar: o que falta vai para o fim."""
    return (1, "") if valor in (None, "") else (0, valor)


def topico(organizacao, q, arvore):
    """(chave, rótulo, grupo) do tópico da questão nesta organização."""
    p = q["dados"]
    if organizacao in ("materia", "relevancia"):
        if q["no"] is None or q["no"] not in arvore.nomes:
            return "no:", "Sem matéria", None
        caminho = arvore.caminho(q["no"])
        return f"no:{q['no']}", " › ".join(caminho), caminho[0] if len(caminho) > 1 else None
    if organizacao == "prova":
        if not p:
            return "prova:", "Questões próprias", None
        return f"prova:{p['id']}", f"{p['nome']} · {p['orgao']} · {p['ano']}", None
    if organizacao == "banca_ano":
        if not p:
            return "banca:", "Sem prova", None
        return f"banca:{chave(p['banca'])}:{p['ano']}", f"{p['banca']} · {p['ano']}", None
    if organizacao == "ano":
        return (f"ano:{p['ano']}", str(p["ano"]), None) if p else ("ano:", "Sem ano", None)
    campo, falta = {"carreira": ("carreira", "Sem carreira"), "formacao": ("formacao", "Sem formação")}[organizacao]
    valor = (p or {}).get(campo) or ""
    return (f"{campo}:{chave(valor)}", valor, None) if valor else (f"{campo}:", falta, None)


def ordenar(con, codigos, organizacao, ordem_topico="data"):
    """Os códigos na ordem da organização. Mudar a organização renumera o caderno."""
    if organizacao not in ORGANIZACOES:
        raise ErroDeUso("Esta organização não existe.", codigo="organizacao")
    if ordem_topico not in ORDENS_DO_TOPICO:
        raise ErroDeUso("Esta ordem não existe.", codigo="ordem")
    info = informacoes(con, codigos)
    arvore = _Arvore(con)
    nos_no_caderno = {}
    for q in info.values():
        nos_no_caderno[q["no"]] = nos_no_caderno.get(q["no"], 0) + 1
    fim = len(arvore.posicao) + 1

    def dentro(codigo, q):
        p = q["dados"] or {}
        data = (_sem(p.get("ano")), p.get("data") or "", q["prova"] or 0, q["ordem"], codigo)
        if ordem_topico == "dificuldade":
            return (q["dificuldade"] or 6, *data)
        return data

    def chave_de(codigo):
        q = info[codigo]
        p = q["dados"] or {}
        lugar = arvore.posicao.get(q["no"], fim)
        if organizacao == "materia":
            return (lugar, dentro(codigo, q))
        if organizacao == "relevancia":  # D19: os assuntos com mais questões no caderno primeiro
            return (-nos_no_caderno[q["no"]], lugar, dentro(codigo, q))
        if organizacao == "prova":  # D37: por prova, no número original
            return (_sem(p.get("ano")), p.get("data") or "", q["prova"] or 1 << 62, q["ordem"], codigo)
        if organizacao == "banca_ano":
            return (_sem(chave(p.get("banca") or "")), _sem(p.get("ano")), dentro(codigo, q))
        if organizacao == "ano":
            return (_sem(p.get("ano")), dentro(codigo, q))
        return (_sem(chave(p.get(organizacao) or "")), dentro(codigo, q))

    presentes = [c for c in codigos if c in info]
    return sorted(presentes, key=chave_de)


def _gravar_itens(con, caderno, codigos, respostas=None):
    respostas = respostas or {}
    con.executemany(
        "INSERT INTO caderno_item (caderno, questao, ordem, resposta) VALUES (?, ?, ?, ?)",
        [(caderno, c, i, respostas.get(c)) for i, c in enumerate(codigos, 1)],
    )


def _novo(con, nome, pasta, organizacao, ordem_topico, origem, codigos, respostas=None):
    caderno = con.execute(
        """INSERT INTO caderno (nome, pasta, organizacao, ordem_topico, origem, posicao, criado_em)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (nome, pasta, organizacao, ordem_topico, json.dumps(origem), codigos[0] if codigos else 0, carimbo()),
    ).lastrowid
    _gravar_itens(con, caderno, codigos, respostas)
    return caderno


def _organizacao_padrao(grupos):
    return "prova" if all(g["tipo"] == "prova" for g in grupos) else "materia"


MAXIMO_DA_SERIE = 200  # cadernos criados de uma vez


def criar(con, nome, origem, pasta=None, quantidade=None, sorteio=False, organizacao=None, serie=False):
    """Caderno novo a partir da origem: sem respostas, tempo zerado, abre na questão 1.

    `quantidade` corta o total: as primeiras na ordem da organização ou, com `sorteio`, ao acaso.
    Com `serie`, gera vários cadernos de `quantidade` questões até usar todas. Devolve os números.
    """
    nome = _nome(nome)
    grupos = _conferir_origem(origem)
    pasta = _destino(con, pasta)
    organizacao = organizacao or _organizacao_padrao(grupos)
    codigos = questoes_da_origem(con, grupos)
    if not codigos:
        raise ErroDeUso(
            "Nenhuma questão para este caderno.",
            fazer="Escolha outra origem ou inclua as já resolvidas.",
            codigo="vazio",
        )
    if quantidade is not None and (type(quantidade) is not int or quantidade < 1):
        raise ErroDeUso("A quantidade precisa ser um número maior que zero.", codigo="quantidade")
    if sorteio:
        codigos = random.sample(codigos, len(codigos))
    elif quantidade and quantidade < len(codigos):
        codigos = ordenar(con, codigos, organizacao)  # as primeiras na ordem da organização, e não na de gravação
    if quantidade and serie and -(-len(codigos) // quantidade) > MAXIMO_DA_SERIE:
        raise ErroDeUso(
            f"Seriam {-(-len(codigos) // quantidade)} cadernos de uma vez. O limite é {MAXIMO_DA_SERIE}.",
            fazer="Aumente a quantidade de questões por caderno ou escolha menos questões.",
            codigo="serie",
        )
    if quantidade and serie:
        partes = [codigos[i : i + quantidade] for i in range(0, len(codigos), quantidade)]
    else:
        partes = [codigos[:quantidade] if quantidade else codigos]
    criados = []
    with gravacao(con):
        for n, parte in enumerate(partes, 1):
            proprio = f"{nome} {n}" if len(partes) > 1 else nome
            criados.append(_novo(con, proprio, pasta, organizacao, "data", grupos, ordenar(con, parte, organizacao)))
    return criados


def de_codigos(con, nome, codigos, pasta=None, organizacao="materia", ordem_topico="data", respostas=None, origem=None):
    """Caderno com uma lista fixa de questões (subconjunto, temas, pasta)."""
    nome = _nome(nome)
    pasta = _destino(con, pasta)
    if not codigos:
        raise ErroDeUso("Nenhuma questão para este caderno.", codigo="vazio")
    with gravacao(con):
        ordem = ordenar(con, codigos, organizacao, ordem_topico)
        return _novo(con, nome, pasta, organizacao, ordem_topico, origem or [{"tipo": "codigos", "codigos": ordem}], ordem, respostas)


def codigos_do_caderno(con, caderno):
    return [r[0] for r in con.execute("SELECT questao FROM caderno_item WHERE caderno = ? ORDER BY ordem", (caderno,))]


def unir(con, cadernos, nome, pasta=None, importar_respostas=False, excluir_originais=False):
    """Junta as questões sem repetir. Os originais ficam, a não ser que o usuário peça; aí vão para a lixeira."""
    if len(set(cadernos)) < 2:
        raise ErroDeUso("Escolha pelo menos dois cadernos para unir.", codigo="poucos")
    linhas = [obter(con, c) for c in dict.fromkeys(cadernos)]
    codigos, respostas = [], {}
    for linha in linhas:
        for r in con.execute(
            """SELECT i.questao, i.resposta, r.data FROM caderno_item i LEFT JOIN resposta r ON r.id = i.resposta
               WHERE i.caderno = ? ORDER BY i.ordem""",
            (linha["id"],),
        ):
            if r["questao"] not in respostas:
                codigos.append(r["questao"])
                respostas[r["questao"]] = None
            if importar_respostas and r["resposta"]:
                atual = respostas[r["questao"]]
                if atual is None or r["data"] > atual[1]:
                    respostas[r["questao"]] = (r["resposta"], r["data"])
    origem = []
    for linha in linhas:  # o caderno unido reúne as origens dos originais
        for g in json.loads(linha["origem"]):
            if g not in origem:
                origem.append(g)
    with gravacao(con):
        novo = de_codigos(
            con, nome, codigos, pasta, linhas[0]["organizacao"], linhas[0]["ordem_topico"],
            {c: r[0] for c, r in respostas.items() if r} if importar_respostas else None,
            origem or None,
        )
        if excluir_originais:
            excluir(con, [linha["id"] for linha in linhas])
    return novo


def _cadernos_das_pastas(con, cadernos, pastas):
    ids = list(cadernos)
    for p in pastas:
        dentro = _pastas_de_dentro(con, p)
        ids += [r[0] for r in con.execute(
            f"SELECT id FROM caderno WHERE excluido_em IS NULL AND pasta IN ({marcas(dentro)}) ORDER BY lower(nome), id", dentro)]
    return list(dict.fromkeys(ids))


def previa_da_pasta(con, incluir, remover):
    """Quantas questões o caderno da pasta teria. `incluir` e `remover`: {"cadernos": [...], "pastas": [...]}."""
    return len(_questoes_da_pasta(con, incluir, remover))


def _questoes_da_pasta(con, incluir, remover):
    dentro = _cadernos_das_pastas(con, incluir.get("cadernos", []), incluir.get("pastas", []))
    fora = set(_cadernos_das_pastas(con, remover.get("cadernos", []), remover.get("pastas", []))) - set(dentro)
    tirar = set()
    for c in fora:
        tirar.update(codigos_do_caderno(con, c))
    lista = []
    vistos = set()
    for c in dentro:
        for q in codigos_do_caderno(con, c):
            if q not in vistos and q not in tirar:
                vistos.add(q)
                lista.append(q)
    return lista


def da_pasta(con, nome, incluir, remover, pasta=None, quantidade=None, sorteio=False, serie=False):
    """Caderno a partir da pasta: as questões dos incluídos, menos as dos removidos."""
    codigos = _questoes_da_pasta(con, incluir, remover)
    if not codigos:
        raise ErroDeUso("Nenhuma questão sobrou para o caderno.", fazer="Inclua outros cadernos ou remova menos.", codigo="vazio")
    return criar(con, nome, [{"tipo": "codigos", "codigos": codigos}], pasta, quantidade, sorteio, "materia", serie)


def reorganizar(con, caderno, organizacao, ordem_topico="data"):
    """Renumera as questões. Respostas, favoritas e anotações acompanham cada questão."""
    obter(con, caderno)
    codigos = codigos_do_caderno(con, caderno)
    nova = ordenar(con, codigos, organizacao, ordem_topico)
    with gravacao(con):
        _renumerar(con, caderno, nova)
        con.execute("UPDATE caderno SET organizacao = ?, ordem_topico = ? WHERE id = ?", (organizacao, ordem_topico, caderno))


def _renumerar(con, caderno, codigos):
    # Primeiro tira do caminho, para não esbarrar em números repetidos no meio da troca.
    con.execute("UPDATE caderno_item SET ordem = -ordem WHERE caderno = ?", (caderno,))
    con.executemany(
        "UPDATE caderno_item SET ordem = ? WHERE caderno = ? AND questao = ?",
        [(i, caderno, c) for i, c in enumerate(codigos, 1)],
    )


def _arrumar(con, caderno):
    linha = obter(con, caderno)
    _renumerar(con, caderno, ordenar(con, codigos_do_caderno(con, caderno), linha["organizacao"], linha["ordem_topico"]))


def adicionar(con, caderno, codigos):
    """Adiciona por código. Devolve as que entraram, as que já estavam e as que não existem."""
    obter(con, caderno)
    pedidos = list(dict.fromkeys(codigos))
    ja = set(codigos_do_caderno(con, caderno))
    existem = set()
    for lote in em_lotes(pedidos):
        existem.update(r[0] for r in con.execute(f"SELECT codigo FROM questao WHERE codigo IN ({marcas(lote)})", lote))
    novas = [c for c in pedidos if c in existem and c not in ja]
    with gravacao(con):
        if novas:
            fim = con.execute("SELECT COALESCE(max(ordem), 0) FROM caderno_item WHERE caderno = ?", (caderno,)).fetchone()[0]
            con.executemany(
                "INSERT INTO caderno_item (caderno, questao, ordem) VALUES (?, ?, ?)",
                [(caderno, c, fim + i) for i, c in enumerate(novas, 1)],
            )
            _arrumar(con, caderno)
    return {"entraram": novas, "ja_estavam": [c for c in pedidos if c in ja], "nao_existem": [c for c in pedidos if c not in existem]}


def remover(con, caderno, codigos):
    """Tira questões do caderno. A resposta delas no histórico continua."""
    obter(con, caderno)
    with gravacao(con):
        for lote in em_lotes(codigos):
            con.execute(f"DELETE FROM caderno_item WHERE caderno = ? AND questao IN ({marcas(lote)})", (caderno, *lote))
        restantes = codigos_do_caderno(con, caderno)
        _renumerar(con, caderno, restantes)
        posicao = obter(con, caderno)["posicao"]
        if restantes and posicao not in restantes:
            con.execute("UPDATE caderno SET posicao = ? WHERE id = ?", (restantes[0], caderno))
    return len(restantes)


# Verificar questões novas


def verificar(con, caderno):
    """Refaz a origem sem o corte de quantidade. Nada muda até o usuário concluir."""
    linha = obter(con, caderno)
    grupos = json.loads(linha["origem"])
    atuais = codigos_do_caderno(con, caderno)
    presentes = set(atuais)
    entram = [c for c in questoes_da_origem(con, grupos) if c not in presentes]
    # Para saber o que sai, vale a origem sem "sem as já resolvidas": uma questão respondida aqui
    # continua sendo da origem.
    da_origem = set(questoes_da_origem(con, grupos, com_sem_resolvidas=False))
    saem = [c for c in atuais if c not in da_origem]
    arvore = _Arvore(con)
    por_materia = {}
    for nome, lista in (("entram", entram), ("saem", saem)):
        for c, q in informacoes(con, lista).items():
            materia = arvore.materia(q["no"]) if q["no"] in arvore.nomes else None
            rotulo = arvore.nomes.get(materia, "Sem matéria")
            linha_materia = por_materia.setdefault(rotulo, {"materia": rotulo, "entram": 0, "saem": 0})
            linha_materia[nome] += 1
    return {
        "entram": entram,
        "saem": saem,
        "por_materia": sorted(por_materia.values(), key=lambda m: chave(m["materia"])),
        "origem": descrever_origem(con, grupos),
    }


def concluir_verificacao(con, caderno, entram, saem):
    """Aplica o que a verificação ofereceu. As que saem levam a resposta do caderno, não o histórico (D16)."""
    oferta = verificar(con, caderno)
    podem_entrar, podem_sair = set(oferta["entram"]), set(oferta["saem"])
    entram = [c for c in entram if c in podem_entrar]
    saem = [c for c in saem if c in podem_sair]
    with gravacao(con):
        if saem:
            remover(con, caderno, saem)
        if entram:
            adicionar(con, caderno, entram)
    return {"entraram": len(entram), "sairam": len(saem), "total": len(codigos_do_caderno(con, caderno))}


# Editar os filtros do caderno (cadernos.md, "Atualizar e editar"; D16)


def _grupo_de_filtro(con, caderno, indice):
    grupos = json.loads(obter(con, caderno)["origem"])
    if type(indice) is not int or not 0 <= indice < len(grupos) or grupos[indice].get("tipo") != "filtro":
        raise NaoEncontrado("Este filtro do caderno")
    return grupos


def filtro_do_caderno(con, caderno, indice):
    grupos = _grupo_de_filtro(con, caderno, indice)
    return {"caderno": caderno, "nome": obter(con, caderno)["nome"], "grupo": indice, "criterios": grupos[indice]["criterios"]}


def _mudanca_do_filtro(con, caderno, indice, criterios):
    from programa.regras import filtro

    grupos = _grupo_de_filtro(con, caderno, indice)
    grupos[indice] = {**grupos[indice], "criterios": filtro.conferir(criterios)}
    grupos = _conferir_origem(grupos)
    atuais = codigos_do_caderno(con, caderno)
    presentes = set(atuais)
    entram = [c for c in questoes_da_origem(con, grupos) if c not in presentes]
    da_origem = set(questoes_da_origem(con, grupos, com_sem_resolvidas=False))
    saem = [c for c in atuais if c not in da_origem]
    return grupos, entram, saem, len(atuais)


def previa_do_filtro_editado(con, caderno, indice, criterios):
    """Quantas entram e quantas saem se os filtros mudarem. Nada muda ainda."""
    _, entram, saem, total = _mudanca_do_filtro(con, caderno, indice, criterios)
    return {"entram": len(entram), "saem": len(saem), "total": total - len(saem) + len(entram)}


def salvar_filtro_editado(con, caderno, indice, criterios):
    """Troca os critérios e põe o caderno de acordo com eles: as que continuam mantêm as respostas; as
    que saem levam a resposta do caderno, mas não o histórico (D16). PROVISORIO: ver DUVIDAS #33 (o
    corte de quantidade feito ao gerar não é refeito: entram todas as do filtro novo)."""
    grupos, entram, saem, _ = _mudanca_do_filtro(con, caderno, indice, criterios)
    with gravacao(con):
        con.execute("UPDATE caderno SET origem = ? WHERE id = ?", (json.dumps(grupos, ensure_ascii=False), caderno))
        if saem:
            remover(con, caderno, saem)
        if entram:
            adicionar(con, caderno, entram)
    return {"entraram": len(entram), "sairam": len(saem), "total": len(codigos_do_caderno(con, caderno))}


# Importar respostas


def importar_respostas(con, caderno):
    """Traz a resposta mais recente dada fora do caderno. Ela substitui a que estava, e um erro pode virar acerto."""
    obter(con, caderno)
    trocas = []
    for r in con.execute(
        """SELECT i.questao, i.resposta AS atual,
                  (SELECT id FROM resposta WHERE questao = i.questao ORDER BY data DESC, id DESC LIMIT 1) AS recente
           FROM caderno_item i WHERE i.caderno = ?""",
        (caderno,),
    ):
        if r["recente"] is not None and r["recente"] != r["atual"]:
            trocas.append((r["recente"], caderno, r["questao"]))
    with gravacao(con):
        con.executemany("UPDATE caderno_item SET resposta = ?, marcada = NULL WHERE caderno = ? AND questao = ?", trocas)
    return {"importadas": len(trocas)}


def dados(con, caderno):
    linha = obter(con, caderno)
    return {
        "id": linha["id"], "nome": linha["nome"], "pasta": linha["pasta"],
        "caminho": caminho_da_pasta(con, linha["pasta"]),
        "organizacao": linha["organizacao"], "ordem_topico": linha["ordem_topico"],
        "posicao": linha["posicao"], "tempo": linha["tempo"], "atalho": bool(linha["atalho"]),
        "origem": descrever_origem(con, json.loads(linha["origem"])),
        "filtros": [i for i, g in enumerate(json.loads(linha["origem"])) if g.get("tipo") == "filtro"],
        "criado_em": linha["criado_em"], "aberto_em": linha["aberto_em"],
    }
