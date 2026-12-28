"""Resolver questões: no caderno, com placar e navegação, ou sozinhas, fora de cadernos (D40).

Cada caderno guarda a própria resposta (a ligação do item com uma resposta do histórico). O
histórico da questão é um só e junta as respostas de qualquer lugar.

Estado de cada item no caderno:
    certa, errada     respondida
    feita             discursiva marcada como feita (D4)
    anulada           não aceita resposta (D1)
    sem_gabarito      não aceita resposta. PROVISORIO: ver DUVIDAS #22
    nao               ainda não resolvida
"""

from programa.regras import cadernos, espacada, preferencias, questoes, reportes, respostas
from programa.regras.banco import em_lotes, gravacao, marcas
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.tempo import carimbo
from programa.regras.texto import limpar

_ESTADO = """
CASE
  WHEN q.situacao = 'anulada' THEN 'anulada'
  WHEN r.id IS NOT NULL THEN r.resultado
  WHEN q.tipo <> 'discursiva' AND q.resposta IS NULL THEN 'sem_gabarito'
  ELSE 'nao'
END
"""

_ITENS = f"""
SELECT i.questao, i.ordem, i.marcada, i.resposta, q.tipo, q.no, {_ESTADO} AS estado,
       r.alternativa, r.data AS respondida_em, r.tempo,
       EXISTS (SELECT 1 FROM favorita f WHERE f.questao = i.questao) AS favorita,
       EXISTS (SELECT 1 FROM anotacao a WHERE a.questao = i.questao) AS anotada
FROM caderno_item i JOIN questao q ON q.codigo = i.questao LEFT JOIN resposta r ON r.id = i.resposta
WHERE i.caderno = ? ORDER BY i.ordem
"""

RECORTES = {
    "todas": "Questões",
    "resolvidas": "Resolvidas",
    "certas": "Acertos",
    "erradas": "Erros",
    "em_branco": "Em branco",
    "anuladas": "Anuladas",
    "favoritas": "Favoritas",
    "anotadas": "Anotadas",
    "feitas": "Discursivas feitas",
    "sem_gabarito": "Sem gabarito",
}
_DO_RECORTE = {
    "todas": lambda i: True,
    "resolvidas": lambda i: i["estado"] in ("certa", "errada"),
    "certas": lambda i: i["estado"] == "certa",
    "erradas": lambda i: i["estado"] == "errada",
    "em_branco": lambda i: i["estado"] == "nao" and i["tipo"] != "discursiva",
    "nao_resolvidas": lambda i: i["estado"] == "nao",
    "anuladas": lambda i: i["estado"] == "anulada",
    "favoritas": lambda i: bool(i["favorita"]),
    "anotadas": lambda i: bool(i["anotada"]),
    "feitas": lambda i: i["estado"] == "feita",
    "sem_gabarito": lambda i: i["estado"] == "sem_gabarito",
}
ZERAVEIS = ("todas", "resolvidas", "certas", "erradas", "feitas")


def _itens(con, caderno):
    return [dict(r) for r in con.execute(_ITENS, (caderno,))]


def contar(itens):
    """Placar do caderno. A base "todas" são as objetivas que aceitam resposta (D1, D4, DUVIDAS #23)."""
    p = {"total": len(itens), "certas": 0, "erradas": 0, "feitas": 0, "anuladas": 0, "sem_gabarito": 0,
         "em_branco": 0, "discursivas": 0, "pendentes": 0, "favoritas": 0, "anotadas": 0}
    for i in itens:
        estado = i["estado"]
        if estado == "certa":
            p["certas"] += 1
        elif estado == "errada":
            p["erradas"] += 1
        elif estado == "feita":
            p["feitas"] += 1
        elif estado == "anulada":
            p["anuladas"] += 1
        elif estado == "sem_gabarito":
            p["sem_gabarito"] += 1
        elif i["tipo"] != "discursiva":
            p["em_branco"] += 1
        if i["tipo"] == "discursiva" and estado != "anulada":
            p["discursivas"] += 1
        if i["marcada"] and estado == "nao":
            p["pendentes"] += 1
        p["favoritas"] += bool(i["favorita"])
        p["anotadas"] += bool(i["anotada"])
    p["resolvidas"] = p["certas"] + p["erradas"]
    # PROVISORIO: ver DUVIDAS #23 (a base "todas" são as objetivas que aceitam resposta)
    p["base_todas"] = p["total"] - p["anuladas"] - p["sem_gabarito"] - p["discursivas"]
    return p


def percentual(placar, base="todas", calculo="normal"):
    """Normal: acertos ÷ base. Líquida: (acertos − erros) ÷ base; pode ser negativa (D22)."""
    divisor = placar["base_todas"] if base == "todas" else placar["resolvidas"]
    if not divisor:
        return None
    pontos = placar["certas"] - (placar["erradas"] if calculo == "liquida" else 0)
    return round(100 * pontos / divisor, 2)


def placar(con, caderno):
    return contar(_itens(con, caderno))


def recorte(con, caderno, nome):
    if nome not in _DO_RECORTE:
        raise ErroDeUso("Este recorte não existe.", codigo="recorte")
    return [i["questao"] for i in _itens(con, caderno) if _DO_RECORTE[nome](i)]


# Abrir o caderno


def abrir(con, caderno):
    """Tudo o que a tela do caderno precisa para navegar sem pedir de novo: a lista de itens."""
    dados = cadernos.dados(con, caderno)
    with gravacao(con):
        con.execute("UPDATE caderno SET aberto_em = ? WHERE id = ?", (carimbo(), caderno))
    itens = _itens(con, caderno)
    info = cadernos.informacoes(con, [i["questao"] for i in itens])
    arvore = cadernos._Arvore(con)
    topicos, indice = [], {}
    compactos = []
    for i in itens:
        chave_do_topico, rotulo, grupo = cadernos.topico(dados["organizacao"], info[i["questao"]], arvore)
        if chave_do_topico not in indice:
            indice[chave_do_topico] = len(topicos)
            topicos.append({"rotulo": rotulo, "grupo": grupo, "primeira": i["ordem"], "quantidade": 0})
        topicos[indice[chave_do_topico]]["quantidade"] += 1
        compactos.append([i["questao"], i["estado"], i["marcada"], int(i["favorita"]), int(i["anotada"]),
                          indice[chave_do_topico], i["tipo"]])
    posicao = next((n for n, i in enumerate(itens) if i["questao"] == dados["posicao"]), 0)
    return dados | {
        "itens": compactos,
        "topicos": topicos,
        "posicao": posicao,
        "placar": contar(itens),
        "ocultar": ocultos(con),
    }


def ocultos(con):
    """O que os marcadores escondem, para não dar pista. Vale até mostrar de novo (D39)."""
    return {nome: preferencias.ler(con, f"ocultar.{nome}") for nome in ("placar", "assunto", "origem")}


def guardar_lugar(con, caderno, questao, tempo):
    """Posição (a questão vista por último) e o tempo acumulado do caderno."""
    cadernos.obter(con, caderno)
    if type(tempo) is not int or tempo < 0:
        raise ErroDeUso("O tempo não é válido.", codigo="tempo")
    with gravacao(con):
        if questao is not None:
            dentro = con.execute("SELECT 1 FROM caderno_item WHERE caderno = ? AND questao = ?", (caderno, questao)).fetchone()
            if dentro:
                con.execute("UPDATE caderno SET posicao = ? WHERE id = ?", (questao, caderno))
        con.execute("UPDATE caderno SET tempo = ? WHERE id = ?", (tempo, caderno))


def zerar_tempo(con, caderno):
    cadernos.obter(con, caderno)
    with gravacao(con):
        con.execute("UPDATE caderno SET tempo = 0 WHERE id = ?", (caderno,))


# A questão


def _item(con, caderno, codigo):
    cadernos.obter(con, caderno)
    linha = con.execute(
        f"""SELECT i.*, {_ESTADO} AS estado, r.alternativa, r.resultado, r.data, r.tempo, r.nota
            FROM caderno_item i JOIN questao q ON q.codigo = i.questao LEFT JOIN resposta r ON r.id = i.resposta
            WHERE i.caderno = ? AND i.questao = ?""",
        (caderno, codigo),
    ).fetchone()
    if not linha:
        raise NaoEncontrado("Esta questão no caderno")
    return linha


def questao(con, codigo, caderno=None):
    """A questão para resolver. O gabarito só vem depois da resposta (ou na anulada)."""
    q = questoes.carregar(con, codigo)
    gabarito = q.pop("resposta")
    q["caminho"] = cadernos._caminho_do_no(con, q["no"]) if q["no"] else []
    nota = con.execute("SELECT nota FROM no WHERE id = ?", (q["no"],)).fetchone() if q["no"] else None
    q["tem_teoria"] = bool(nota and nota["nota"].strip())
    fav = con.execute(
        "SELECT f.grupo, g.nome FROM favorita f LEFT JOIN grupo g ON g.id = f.grupo WHERE f.questao = ?", (codigo,)
    ).fetchone()
    q["favorita"] = {"grupo": fav["grupo"], "nome": fav["nome"] or "Sem grupo"} if fav else None
    q["anotacao"] = ler_anotacao(con, codigo)
    q["tem_comentario"] = bool(con.execute("SELECT 1 FROM comentario WHERE questao = ?", (codigo,)).fetchone())
    q["reporte"] = reportes.aberto(con, codigo)
    q["espacada"] = espacada.situacao(con, codigo)
    q["sem_gabarito"] = q["tipo"] != "discursiva" and gabarito is None and q["situacao"] != "anulada"
    q["item"] = None
    if caderno is not None:
        i = _item(con, caderno, codigo)
        q["item"] = {"marcada": i["marcada"], "estado": i["estado"],
                     "resposta": {"alternativa": i["alternativa"], "resultado": i["resultado"], "data": i["data"],
                                  "tempo": i["tempo"], "nota": i["nota"]} if i["resposta"] else None}
        if i["resposta"]:
            q["resposta"] = gabarito
    if q["situacao"] == "anulada":
        q["resposta"] = None
    return q


def gabarito_e_teoria(con, codigo):
    """Revela o gabarito e o comentário da solução, que podem ser pedidos antes de responder (D8)."""
    q = con.execute("SELECT resposta, situacao, tipo, no FROM questao WHERE codigo = ?", (codigo,)).fetchone()
    if not q:
        raise NaoEncontrado("Esta questão")
    comentario = con.execute("SELECT texto, alterada_em FROM comentario WHERE questao = ?", (codigo,)).fetchone()
    return {
        "resposta": q["resposta"] if q["situacao"] != "anulada" else None,
        "comentario": dict(comentario) if comentario else None,
    }


def teoria(con, codigo):
    """A nota do assunto da questão. PROVISORIO: ver DUVIDAS #24 (no lugar das aulas prontas)."""
    q = con.execute("SELECT no FROM questao WHERE codigo = ?", (codigo,)).fetchone()
    if not q:
        raise NaoEncontrado("Esta questão")
    if not q["no"]:
        return None
    no = con.execute("SELECT id, nome, nota, nota_em FROM no WHERE id = ?", (q["no"],)).fetchone()
    return dict(no) | {"caminho": cadernos._caminho_do_no(con, no["id"])}


# Responder


def _resultado(con, codigo, resposta_id, caderno):
    r = con.execute("SELECT * FROM resposta WHERE id = ?", (resposta_id,)).fetchone()
    gabarito = con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]
    saida = {"resultado": r["resultado"], "alternativa": r["alternativa"], "correta": gabarito,
             "data": r["data"], "tempo": r["tempo"], "nota": r["nota"]}
    if caderno is not None:
        saida["placar"] = placar(con, caderno)
    return saida


def responder(con, codigo, alternativa, tempo=None, caderno=None, nota=None, chave=None):
    """Registra e devolve o resultado na hora. No caderno, a resposta fica travada: pedir de novo
    devolve a mesma, sem gravar outra (Enter várias vezes conta uma só). Fora de cadernos, a `chave`
    faz o mesmo: o celular que reenvia uma resposta guardada sem conexão não a duplica."""
    with gravacao(con):
        ja = respostas.ja_enviada(con, chave, codigo)
        if ja:
            return _resultado(con, codigo, ja, caderno) | {"repetida": True}
        if caderno is not None:
            item = _item(con, caderno, codigo)
            if item["resposta"]:
                return _resultado(con, codigo, item["resposta"], caderno) | {"repetida": True}
        novo = respostas.registrar(con, codigo, alternativa, tempo, "caderno" if caderno is not None else "previa",
                                   nota=nota, caderno=caderno, chave=chave)
        if caderno is not None:
            con.execute(
                "UPDATE caderno_item SET resposta = ?, marcada = NULL WHERE caderno = ? AND questao = ?",
                (novo, caderno, codigo),
            )
    return _resultado(con, codigo, novo, caderno)


def desfazer_feita(con, caderno, codigo):
    """Desmarca a discursiva feita no caderno. O registro fica no histórico. PROVISORIO: ver DUVIDAS #20."""
    item = _item(con, caderno, codigo)
    if item["estado"] != "feita":
        raise ErroDeUso("Esta questão não está marcada como feita.", codigo="nao_feita")
    with gravacao(con):
        con.execute("UPDATE caderno_item SET resposta = NULL WHERE caderno = ? AND questao = ?", (caderno, codigo))
    return {"placar": placar(con, caderno)}


def marcar(con, caderno, codigo, alternativa):
    """Marca sem enviar. Fica guardada no caderno e não muda placar nem histórico."""
    item = _item(con, caderno, codigo)
    if item["resposta"]:
        raise ErroDeUso("Esta questão já foi respondida neste caderno.", codigo="respondida")
    if alternativa is not None:
        q = questoes.carregar(con, codigo)
        if alternativa not in questoes.letras_validas(q):
            raise ErroDeUso("Esta alternativa não existe na questão.", codigo="alternativa")
    with gravacao(con):
        con.execute("UPDATE caderno_item SET marcada = ? WHERE caderno = ? AND questao = ?", (alternativa, caderno, codigo))
    return {"pendentes": placar(con, caderno)["pendentes"]}


def enviar_pendentes(con, caderno, codigos=None):
    """Envia de uma vez as marcadas. Entram no histórico sem tempo (resposta em lote)."""
    cadernos.obter(con, caderno)
    pedidos = None if codigos is None else set(codigos)
    pendentes = [
        (r["questao"], r["marcada"])
        for r in con.execute(
            "SELECT questao, marcada FROM caderno_item WHERE caderno = ? AND marcada IS NOT NULL AND resposta IS NULL ORDER BY ordem",
            (caderno,),
        )
        if pedidos is None or r["questao"] in pedidos
    ]
    feitas = {}
    with gravacao(con):
        for codigo, letra in pendentes:
            try:
                novo = respostas.registrar(con, codigo, letra, None, "caderno", caderno=caderno)
            except ErroDeUso:  # anulada ou sem gabarito desde a marcação: a marca sai
                con.execute("UPDATE caderno_item SET marcada = NULL WHERE caderno = ? AND questao = ?", (caderno, codigo))
                continue
            con.execute("UPDATE caderno_item SET resposta = ?, marcada = NULL WHERE caderno = ? AND questao = ?", (novo, caderno, codigo))
            feitas[codigo] = _resultado(con, codigo, novo, None)
    return {"respostas": feitas, "placar": placar(con, caderno)}


# Estatísticas do caderno


def estatisticas(con, caderno, base="todas", calculo="normal"):
    cadernos.obter(con, caderno)
    itens = _itens(con, caderno)
    p = contar(itens)
    arvore = cadernos._Arvore(con)
    materias = {}
    for i in itens:
        no = i["no"] if i["no"] in arvore.nomes else None
        raiz = arvore.materia(no) if no else None
        m = materias.setdefault(raiz, {"no": raiz, "rotulo": arvore.nomes.get(raiz, "Sem matéria"),
                                       "lugar": arvore.posicao.get(raiz, 1 << 30), "itens": [], "assuntos": {}})
        m["itens"].append(i)
        if no is not None:
            a = m["assuntos"].setdefault(no, {"no": no, "rotulo": " › ".join(arvore.caminho(no)[1:]) or "A própria matéria",
                                              "lugar": arvore.posicao.get(no, 1 << 30), "itens": []})
            a["itens"].append(i)

    def linha(grupo):
        conta = contar(grupo["itens"])
        return {"no": grupo["no"], "rotulo": grupo["rotulo"], "lugar": grupo["lugar"], "questoes": conta["total"],
                "resolvidas": conta["resolvidas"], "certas": conta["certas"], "erradas": conta["erradas"],
                "percentual": percentual(conta, base, calculo), "pode_marcar": conta["resolvidas"] > 0}

    tabela = []
    for m in sorted(materias.values(), key=lambda m: m["lugar"]):
        tabela.append(linha(m) | {"assuntos": [linha(a) for a in sorted(m["assuntos"].values(), key=lambda a: a["lugar"])]})
    tempo = cadernos.obter(con, caderno)["tempo"]
    return {
        "placar": p,
        "base": base,
        "calculo": calculo,
        "percentual": percentual(p, base, calculo),
        "linhas": [{"recorte": nome, "rotulo": rotulo, "quantidade": sum(1 for i in itens if _DO_RECORTE[nome](i))}
                   for nome, rotulo in RECORTES.items()],
        "tempo": tempo,
        "tempo_medio": round(tempo / p["resolvidas"]) if p["resolvidas"] else None,
        "materias": tabela,
    }


def zerar(con, caderno, nome):
    """Apaga a resposta do caderno no recorte. O histórico da questão continua."""
    if nome not in ZERAVEIS:
        raise ErroDeUso("Este recorte não pode ser zerado.", codigo="recorte")
    codigos = recorte(con, caderno, nome)
    with gravacao(con):
        for lote in em_lotes(codigos):
            con.execute(
                f"UPDATE caderno_item SET resposta = NULL WHERE caderno = ? AND questao IN ({marcas(lote)})", (caderno, *lote)
            )
        if nome == "todas":
            con.execute("UPDATE caderno_item SET marcada = NULL WHERE caderno = ?", (caderno,))
    return {"zeradas": len(codigos), "placar": placar(con, caderno)}


def de_recorte(con, caderno, nome, titulo, pasta=None):
    """Caderno novo com um subconjunto: sem respostas e com o tempo zerado."""
    origem = cadernos.obter(con, caderno)
    codigos = recorte(con, caderno, nome)
    if not codigos:
        raise ErroDeUso("Este recorte está vazio.", codigo="vazio")
    return cadernos.de_codigos(con, titulo, codigos, pasta, origem["organizacao"], origem["ordem_topico"])


def de_temas(con, caderno, nos, quais, titulo, pasta=None):
    """Caderno com os temas marcados: todas, só as erradas ou só as não resolvidas (D18)."""
    if quais not in ("todas", "erradas", "nao_resolvidas"):
        raise ErroDeUso("Escolha todas, erradas ou não resolvidas.", codigo="quais")
    origem = cadernos.obter(con, caderno)
    escolhidos = set(nos)
    teste = _DO_RECORTE[quais]
    codigos = [i["questao"] for i in _itens(con, caderno) if i["no"] in escolhidos and teste(i)]
    if not codigos:
        raise ErroDeUso("Nenhuma questão nos temas marcados.", codigo="vazio")
    return cadernos.de_codigos(con, titulo, codigos, pasta, origem["organizacao"], origem["ordem_topico"])


# Gabarito do caderno


def gabarito(con, caderno):
    """Todas as linhas: número, alternativas, situação, data, código e marcas."""
    cadernos.obter(con, caderno)
    itens = _itens(con, caderno)
    letras = {}
    for lote in em_lotes([i["questao"] for i in itens if i["tipo"] == "multipla"]):
        for r in con.execute(f"SELECT questao, letra FROM alternativa WHERE questao IN ({marcas(lote)}) AND (texto <> '' OR EXISTS (SELECT 1 FROM imagem m WHERE m.questao = alternativa.questao AND m.letra = alternativa.letra)) ORDER BY questao, letra", lote):
            letras.setdefault(r["questao"], []).append(r["letra"])
    linhas = []
    for i in itens:
        opcoes = {"multipla": letras.get(i["questao"], []), "certo_errado": ["C", "E"]}.get(i["tipo"], [])
        linhas.append({"numero": i["ordem"], "codigo": i["questao"], "tipo": i["tipo"], "letras": opcoes,
                       "estado": i["estado"], "marcada": i["marcada"], "alternativa": i["alternativa"],
                       "data": i["respondida_em"], "favorita": bool(i["favorita"]), "anotada": bool(i["anotada"])})
    return {"linhas": linhas, "placar": contar(itens)}


def buscar_no_caderno(con, caderno, texto):
    """Números das questões do caderno com a palavra no enunciado ou nas alternativas, ou com o código."""
    from programa.regras.texto import chave

    procura = chave(texto)
    if not procura:
        return []
    achados = []
    for r in con.execute(
        """SELECT i.ordem, q.codigo, q.enunciado,
                  (SELECT group_concat(texto, ' ') FROM alternativa a WHERE a.questao = q.codigo) AS alternativas
           FROM caderno_item i JOIN questao q ON q.codigo = i.questao WHERE i.caderno = ? ORDER BY i.ordem""",
        (caderno,),
    ):
        if procura == str(r["codigo"]) or procura in chave(f"{r['enunciado']} {r['alternativas'] or ''}"):
            achados.append(r["ordem"])
    return achados


# Desempenho da questão (pessoal)


_ORIGENS = {"caderno": "Caderno", "previa": "Fora de cadernos", "revisao": "Revisão", "simulado": "Simulado"}


def desempenho(con, codigo):
    """Todas as respostas do usuário à questão, de qualquer caderno e de fora deles."""
    if not con.execute("SELECT 1 FROM questao WHERE codigo = ?", (codigo,)).fetchone():
        raise NaoEncontrado("Esta questão")
    lista = [
        dict(r) | {"de_onde": _ORIGENS[r["origem"]]}
        for r in con.execute(
            "SELECT data, resultado, alternativa, tempo, origem, nota FROM resposta WHERE questao = ? ORDER BY data DESC, id DESC",
            (codigo,),
        )
    ]
    por_alternativa = {}
    for r in lista:
        if r["alternativa"]:
            por_alternativa[r["alternativa"]] = por_alternativa.get(r["alternativa"], 0) + 1
    return {
        "respostas": lista,
        "certas": sum(r["resultado"] == "certa" for r in lista),
        "erradas": sum(r["resultado"] == "errada" for r in lista),
        "por_alternativa": por_alternativa,
    }


# Anotação e comentário da solução (D8)


def _imagens_da_anotacao(con, codigo):
    return [dict(r) for r in con.execute(
        "SELECT arquivo, descricao FROM imagem WHERE questao = ? AND lugar = 'anotacao' ORDER BY ordem", (codigo,))]


def ler_anotacao(con, codigo):
    r = con.execute("SELECT texto, alterada_em FROM anotacao WHERE questao = ?", (codigo,)).fetchone()
    return dict(r) | {"imagens": _imagens_da_anotacao(con, codigo)} if r else None


def guardar_anotacao(con, codigo, texto, imagens=()):
    """A anotação é da questão: aparece em qualquer caderno. Só pode ser salva com algum texto."""
    texto = limpar(texto)
    if not texto:
        raise ErroDeUso("A anotação está vazia.", fazer="Escreva alguma coisa ou apague a anotação.", codigo="vazia")
    questoes.carregar(con, codigo)
    with gravacao(con):
        con.execute(
            "INSERT INTO anotacao (questao, texto, alterada_em) VALUES (?, ?, ?)"
            " ON CONFLICT (questao) DO UPDATE SET texto = excluded.texto, alterada_em = excluded.alterada_em",
            (codigo, texto, carimbo()),
        )
        con.execute("DELETE FROM imagem WHERE questao = ? AND lugar = 'anotacao'", (codigo,))
        con.executemany(
            "INSERT INTO imagem (arquivo, descricao, lugar, questao, ordem) VALUES (?, ?, 'anotacao', ?, ?)",
            [(i["arquivo"], limpar(i.get("descricao", "")), codigo, n) for n, i in enumerate(imagens, 1)],
        )
    return ler_anotacao(con, codigo)


def apagar_anotacao(con, codigo):
    with gravacao(con):
        con.execute("DELETE FROM anotacao WHERE questao = ?", (codigo,))
        con.execute("DELETE FROM imagem WHERE questao = ? AND lugar = 'anotacao'", (codigo,))


def guardar_comentario(con, codigo, texto):
    texto = limpar(texto)
    questoes.carregar(con, codigo)
    with gravacao(con):
        if not texto:
            con.execute("DELETE FROM comentario WHERE questao = ?", (codigo,))
            return None
        con.execute(
            "INSERT INTO comentario (questao, texto, alterada_em) VALUES (?, ?, ?)"
            " ON CONFLICT (questao) DO UPDATE SET texto = excluded.texto, alterada_em = excluded.alterada_em",
            (codigo, texto, carimbo()),
        )
    return gabarito_e_teoria(con, codigo)["comentario"]


# Impressão


MAXIMO_NA_IMPRESSAO = 200  # o mesmo teto por caderno da especificação; sem saldo diário (sem planos)
_EXCLUIR_DA_IMPRESSAO = {
    "nenhuma": lambda i: False,
    "resolvidas": lambda i: i["estado"] in ("certa", "errada", "feita"),
    "acertadas": lambda i: i["estado"] == "certa",
    "nao_favoritas": lambda i: not i["favorita"],
}


def impressao(con, caderno, opcoes):
    """As questões do material impresso, já com gabarito, número no caderno e assunto."""
    import random

    dados = cadernos.dados(con, caderno)
    excluir = _EXCLUIR_DA_IMPRESSAO.get(opcoes.get("excluir") or "nenhuma")
    if excluir is None:
        raise ErroDeUso("Esta opção de exclusão não existe.", codigo="excluir")
    itens = [i for i in _itens(con, caderno) if not excluir(i)]
    quantidade = opcoes.get("quantidade") or MAXIMO_NA_IMPRESSAO
    if type(quantidade) is not int or quantidade < 1:
        raise ErroDeUso("A quantidade precisa ser um número maior que zero.", codigo="quantidade")
    quantidade = min(quantidade, MAXIMO_NA_IMPRESSAO)
    if opcoes.get("sorteio"):
        escolhidos = sorted(random.sample(itens, min(quantidade, len(itens))), key=lambda i: i["ordem"])
    else:
        inicio = opcoes.get("inicio") or 1
        escolhidos = [i for i in itens if i["ordem"] >= inicio][:quantidade]
    completas = {q["codigo"]: q for q in questoes.carregar_varias(con, [i["questao"] for i in escolhidos])}
    arvore = cadernos._Arvore(con)
    lista = []
    for i in escolhidos:
        q = completas[i["questao"]]
        no = q["no"] if q["no"] in arvore.nomes else None
        lista.append(q | {"numero": i["ordem"], "assunto": " › ".join(arvore.caminho(no)) if no else ""})
    return {"nome": dados["nome"], "disponiveis": len(itens), "maximo": MAXIMO_NA_IMPRESSAO, "questoes": lista}
