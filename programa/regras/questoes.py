"""Questão: forma dos dados, o que falta nela, criação, leitura e edição.

O rascunho da importação e a questão gravada usam a mesma forma:

    {"numero", "parte", "tipo", "enunciado", "imagens", "alternativas", "resposta",
     "situacao", "texto", "materia", "assunto"}

Cada alternativa é {"texto", "imagens"}, e cada imagem, {"arquivo", "descricao"}.
"""

import re

from programa.regras import respostas, textos
from programa.regras.arquivos import NOME_VALIDO
from programa.regras.banco import gravacao, marcas
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.tempo import carimbo
from programa.regras.texto import impressao, limpar, numero, uma_linha

LETRAS = "ABCDEF"
TIPOS = {"multipla": "Múltipla escolha", "certo_errado": "Certo ou errado", "discursiva": "Discursiva"}
MINIMO_DE_ALTERNATIVAS = 2


def _imagens(valor):
    boas = []
    for imagem in valor or []:
        if isinstance(imagem, dict) and NOME_VALIDO.match(str(imagem.get("arquivo", ""))):
            boas.append({"arquivo": imagem["arquivo"], "descricao": uma_linha(imagem.get("descricao"))})
    return boas


def normalizar(dados):
    """Deixa a questão na forma combinada, sem julgar se está completa."""
    tipo = dados.get("tipo") if dados.get("tipo") in TIPOS else "multipla"
    alternativas = []
    if tipo == "multipla":
        for a in (dados.get("alternativas") or [])[: len(LETRAS)]:
            alternativas.append({"texto": limpar(a.get("texto")), "imagens": _imagens(a.get("imagens"))})
    valor = dados.get("numero")
    valor = int(valor) if re.fullmatch(r"\d{1,5}", str(valor if valor is not None else "").strip()) else None
    resposta = str(dados.get("resposta") or "").strip().upper() or None
    if tipo == "discursiva" or (resposta and resposta not in LETRAS):
        resposta = None
    return {
        "numero": valor,
        "parte": uma_linha(dados.get("parte")),
        "tipo": tipo,
        "enunciado": limpar(dados.get("enunciado")),
        "imagens": _imagens(dados.get("imagens")),
        "alternativas": alternativas,
        "resposta": resposta,
        "situacao": "anulada" if dados.get("situacao") == "anulada" else "valida",
        "texto": dados.get("texto"),
        "materia": uma_linha(dados.get("materia")),
        "assunto": uma_linha(dados.get("assunto")),
        # D6: faixa de 1 (muito fácil) a 5 (muito difícil), escolhida pelo usuário, se quiser.
        "dificuldade": dados.get("dificuldade") if dados.get("dificuldade") in (1, 2, 3, 4, 5) else None,
    }


def alternativas_preenchidas(q):
    """Alternativas sem as vazias do fim, que são só espaço na tela."""
    lista = list(q["alternativas"])
    while lista and not lista[-1]["texto"] and not lista[-1]["imagens"]:
        lista.pop()
    return lista


def letras_validas(q):
    """Respostas que a questão aceita."""
    if q["tipo"] == "certo_errado":
        return ["C", "E"]
    if q["tipo"] == "discursiva":
        return []
    return list(LETRAS[: len(alternativas_preenchidas(q))])


def faltas(q, com_numero=True):
    """O que impede a questão de ser gravada."""
    lista = []
    if com_numero and not q["numero"]:
        lista.append({"campo": "numero", "texto": "Falta o número."})
    if not q["enunciado"] and not q["imagens"]:
        lista.append({"campo": "enunciado", "texto": "Falta o enunciado."})
    if q["tipo"] == "multipla":
        preenchidas = alternativas_preenchidas(q)
        if len(preenchidas) < MINIMO_DE_ALTERNATIVAS:
            lista.append({"campo": "alternativas", "texto": "A múltipla escolha precisa de pelo menos 2 alternativas."})
        for letra, a in zip(LETRAS, preenchidas):
            if not a["texto"] and not a["imagens"]:
                lista.append({"campo": "alternativas", "texto": f"A alternativa {letra} está vazia."})
    return lista


def impressao_de(q):
    return impressao(q["tipo"], q["enunciado"], [a["texto"] for a in alternativas_preenchidas(q)])


def _guardar_partes(con, codigo, q):
    """Alternativas e imagens da questão, sempre trocadas por inteiro."""
    con.execute("DELETE FROM alternativa WHERE questao = ?", (codigo,))
    con.execute("DELETE FROM imagem WHERE questao = ? AND lugar IN ('enunciado', 'alternativa')", (codigo,))
    alternativas = alternativas_preenchidas(q)
    con.executemany(
        "INSERT INTO alternativa (questao, letra, texto) VALUES (?, ?, ?)",
        [(codigo, letra, a["texto"]) for letra, a in zip(LETRAS, alternativas)],
    )
    imagens = [("enunciado", None, i, imagem) for i, imagem in enumerate(q["imagens"])]
    for letra, a in zip(LETRAS, alternativas):
        imagens += [("alternativa", letra, i, imagem) for i, imagem in enumerate(a["imagens"])]
    con.executemany(
        "INSERT INTO imagem (arquivo, descricao, lugar, questao, letra, ordem) VALUES (?, ?, ?, ?, ?, ?)",
        [(i["arquivo"], i["descricao"], lugar, codigo, letra, ordem) for lugar, letra, ordem, i in imagens],
    )


def criar_texto(con, conteudo, imagens):
    codigo = con.execute("INSERT INTO texto_associado (conteudo) VALUES (?)", (limpar(conteudo),)).lastrowid
    _imagens_do_texto(con, codigo, imagens)
    return codigo


def _imagens_do_texto(con, texto, imagens):
    con.execute("DELETE FROM imagem WHERE texto = ?", (texto,))
    con.executemany(
        "INSERT INTO imagem (arquivo, descricao, lugar, texto, ordem) VALUES (?, ?, 'texto', ?, ?)",
        [(i["arquivo"], i["descricao"], texto, n) for n, i in enumerate(_imagens(imagens))],
    )


def criar(con, q, origem, texto=None, no=None):
    """Grava uma questão nova. O código vem do banco e nunca é reaproveitado."""
    momento = carimbo()
    codigo = con.execute(
        "INSERT INTO questao (tipo, origem, enunciado, resposta, situacao, no, texto, impressao,"
        " criada_em, alterada_em, dificuldade) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (q["tipo"], origem, q["enunciado"], q["resposta"], q["situacao"], no, texto, impressao_de(q), momento, momento,
         q.get("dificuldade")),
    ).lastrowid
    _guardar_partes(con, codigo, q)
    return codigo


def carregar_varias(con, codigos):
    """Questões completas, na ordem pedida."""
    codigos = list(codigos)
    if not codigos:
        return []
    lista = marcas(codigos)
    prontas = {}
    ids_de_texto = set()
    for r in con.execute(f"SELECT * FROM questao WHERE codigo IN ({lista})", codigos):
        q = {c: r[c] for c in ("codigo", "tipo", "origem", "enunciado", "resposta", "situacao", "no", "dificuldade")}
        q.update(
            desatualizada=bool(r["desatualizada"]), imagens=[], alternativas=[], provas=[], texto=r["texto"],
            criada_em=r["criada_em"], alterada_em=r["alterada_em"],
        )
        prontas[r["codigo"]] = q
        if r["texto"]:
            ids_de_texto.add(r["texto"])
    por_letra = {}
    for r in con.execute(f"SELECT * FROM alternativa WHERE questao IN ({lista}) ORDER BY questao, letra", codigos):
        alternativa = {"texto": r["texto"], "imagens": []}
        prontas[r["questao"]]["alternativas"].append(alternativa)
        por_letra[r["questao"], r["letra"]] = alternativa
    for r in con.execute(
        f"SELECT * FROM imagem WHERE questao IN ({lista}) AND lugar <> 'anotacao' ORDER BY questao, ordem", codigos
    ):
        dono = prontas[r["questao"]] if r["lugar"] == "enunciado" else por_letra.get((r["questao"], r["letra"]))
        if dono:
            dono["imagens"].append({"arquivo": r["arquivo"], "descricao": r["descricao"]})
    for r in con.execute(
        f"""SELECT qp.questao, qp.prova, qp.numero, p.nome, p.orgao, p.cargo, p.banca, p.ano,
                   p.excluida_em, p.conferida, p.externa, COALESCE(pa.nome, '') AS parte
            FROM questao_prova qp JOIN prova p ON p.id = qp.prova LEFT JOIN parte pa ON pa.id = qp.parte
            WHERE qp.questao IN ({lista}) ORDER BY qp.prova""",
        codigos,
    ):
        prontas[r["questao"]]["provas"].append({c: r[c] for c in r.keys() if c != "questao"})
    carregados = {t: carregar_texto(con, t) for t in ids_de_texto}
    for q in prontas.values():
        q["texto"] = carregados.get(q["texto"])
    return [prontas[c] for c in codigos if c in prontas]


def carregar_texto(con, texto):
    r = con.execute("SELECT * FROM texto_associado WHERE id = ?", (texto,)).fetchone()
    return {
        "id": r["id"],
        "conteudo": r["conteudo"],
        "imagens": [
            dict(i)
            for i in con.execute("SELECT arquivo, descricao FROM imagem WHERE texto = ? ORDER BY ordem", (texto,))
        ],
        "questoes": con.execute("SELECT count(*) FROM questao WHERE texto = ?", (texto,)).fetchone()[0],
    }


def carregar(con, codigo):
    achadas = carregar_varias(con, [codigo])
    if not achadas:
        raise NaoEncontrado("Esta questão")
    q = achadas[0]
    q["respostas"] = con.execute("SELECT count(*) FROM resposta WHERE questao = ?", (codigo,)).fetchone()[0]
    return q


def proprias(con, pular=0, limite=50):
    """Questões digitadas pelo usuário, da mais nova para a mais antiga."""
    total = con.execute("SELECT count(*) FROM questao WHERE origem = 'propria'").fetchone()[0]
    linhas = con.execute(
        "SELECT codigo, tipo, resposta, situacao, no, substr(enunciado, 1, 400) AS enunciado FROM questao"
        " WHERE origem = 'propria' ORDER BY codigo DESC LIMIT ? OFFSET ?",
        (limite, pular),
    )
    return {"total": total, "questoes": [{**dict(r), "enunciado": textos.resumo(r["enunciado"])} for r in linhas]}


def alterar(con, codigo, dados):
    """Edita uma questão gravada. O texto associado corrigido vale para todas as que o usam (D9)."""
    antes = carregar(con, codigo)
    q = normalizar(dados)
    prova = dados.get("prova")
    problemas = faltas(q, com_numero=prova is not None)
    if q["resposta"] and q["resposta"] not in letras_validas(q):
        problemas.append({"campo": "resposta", "texto": "A resposta não corresponde a nenhuma alternativa."})
    if problemas:
        raise ErroDeUso(
            " ".join(p["texto"] for p in problemas),
            preservado="A questão gravada continua como estava, e o que você digitou continua na tela.",
            fazer="Complete e salve de novo.",
            codigo="incompleta",
            campos=[p["campo"] for p in problemas],
        )
    # PROVISORIO: ver DUVIDAS #11 (com respostas, o tipo não muda).
    if q["tipo"] != antes["tipo"] and antes["respostas"]:
        raise ErroDeUso(
            f"Esta questão já tem {numero(antes['respostas'], 'resposta', 'respostas')} no histórico,"
            " e por isso o tipo não pode mudar.",
            preservado="A questão gravada continua como estava.",
            fazer="Volte ao tipo anterior e salve.",
            codigo="tipo",
            campos=["tipo"],
        )
    with gravacao(con):
        texto = _texto_da_edicao(con, dados.get("texto"), antes["texto"])
        con.execute(
            """UPDATE questao SET tipo = ?, enunciado = ?, resposta = ?, situacao = ?, texto = ?,
                                  desatualizada = ?, dificuldade = ?, impressao = ?, alterada_em = ? WHERE codigo = ?""",
            (
                q["tipo"], q["enunciado"], q["resposta"], q["situacao"], texto,
                int(bool(dados.get("desatualizada", antes["desatualizada"]))),
                q["dificuldade"] if "dificuldade" in dados else antes["dificuldade"], impressao_de(q), carimbo(), codigo,
            ),
        )
        _guardar_partes(con, codigo, q)
        if prova is not None:
            _mudar_lugar(con, codigo, prova, q["numero"], q["parte"])
        textos.apagar_sem_uso(con)
        mudaram = respostas.recalcular(con, [codigo])
    return {"questao": carregar(con, codigo), "respostas_alteradas": sum(mudaram.values())}


def _texto_da_edicao(con, novo, antigo):
    """Sem texto, texto corrigido (o mesmo registro) ou texto novo."""
    if not isinstance(novo, dict) or not (limpar(novo.get("conteudo")) or _imagens(novo.get("imagens"))):
        return None
    if antigo and novo.get("id") == antigo["id"]:
        con.execute("UPDATE texto_associado SET conteudo = ? WHERE id = ?", (limpar(novo["conteudo"]), antigo["id"]))
        _imagens_do_texto(con, antigo["id"], novo.get("imagens"))
        return antigo["id"]
    return criar_texto(con, novo.get("conteudo"), novo.get("imagens"))


def parte_com_nome(con, prova, nome):
    """Acha ou cria a parte da prova."""
    if not nome:
        return None
    achada = con.execute("SELECT id FROM parte WHERE prova = ? AND nome = ?", (prova, nome)).fetchone()
    if achada:
        return achada[0]
    return con.execute(
        "INSERT INTO parte (prova, nome, ordem)"
        " VALUES (?, ?, (SELECT COALESCE(max(ordem), 0) + 1 FROM parte WHERE prova = ?))",
        (prova, nome, prova),
    ).lastrowid


def _mudar_lugar(con, codigo, prova, valor, parte):
    con.execute(
        "UPDATE questao_prova SET numero = ?, parte = ? WHERE prova = ? AND questao = ?",
        (valor, parte_com_nome(con, prova, parte), prova, codigo),
    )
    con.execute(
        "DELETE FROM parte WHERE prova = ? AND id NOT IN"
        " (SELECT parte FROM questao_prova WHERE prova = ? AND parte IS NOT NULL)",
        (prova, prova),
    )


def excluir_propria(con, codigo):
    """PROVISORIO: ver DUVIDAS #10. Só a questão própria, sem prova e sem respostas, pode ser apagada."""
    q = carregar(con, codigo)
    if q["origem"] != "propria" or q["provas"]:
        raise ErroDeUso(
            "Só uma questão própria, que não está em nenhuma prova, pode ser apagada sozinha.",
            fazer="Para tirar questões de prova, exclua a prova.",
            codigo="excluir_questao",
        )
    if q["respostas"]:
        raise ErroDeUso(
            f"Esta questão tem {numero(q['respostas'], 'resposta', 'respostas')} no histórico e não pode ser apagada.",
            fazer="Se ela não vale mais, marque como desatualizada.",
            codigo="excluir_questao",
        )
    with gravacao(con):
        con.execute("DELETE FROM questao WHERE codigo = ?", (codigo,))
        textos.apagar_sem_uso(con)
