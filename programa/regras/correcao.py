"""Corrige, no banco inteiro, o que as leituras antigas deixaram errado:

1. a parte básica da prova colada no texto da parte específica (`apoio.cortar_colados`);
2. o texto de apoio que veio vazio, quando a leitura nova da prova o achou;
3. os hífens de quebra de linha dentro das palavras (`hifens.Contas`);
4. o texto de apoio ligado a questões que não são dele (`apoio.de_fora`).

Não mexe na questão que você criou ou mudou, nem em comentários, anotações, respostas ou classificação.
A data de mudança da questão fica a mesma: ela marca só as mudanças feitas por você.
"""

import re
from collections import defaultdict
from pathlib import Path

from programa.regras import apoio, bancas, marcas, textos, titulos_colados
from programa.regras.banco import gravacao
from programa.regras.hifens import PARTIDA, SOBRE_A_ESCRITA, Contas, da_escrita
from programa.regras.texto import impressao, limpar, separar_itens

_TEM_TRACO = re.compile("[-\u2010\u2011\u00ad]")
_COMO_VEIO = "q.origem = 'prova' AND q.alterada_em = q.criada_em"
DE_COMANDO = ("Cebraspe",)  # nestas, o texto traz o comando e já vem com o alcance certo


def _calado(parte, mensagem=""):
    pass


def corrigir(con, fontes=None, avisar=_calado, so_hifens=False):
    """Faz as quatro correções (ou só a dos hífens), numa gravação só. Devolve o resumo e o relatório (linhas de texto)."""
    resumo = {"colados": 0, "vazios": 0, "hifens": 0, "questoes_com_hifen": 0, "textos_com_hifen": 0, "sobre_a_escrita": 0,
              "soltas": 0, "textos_soltos": 0, "religadas": 0, "iguais": 0, "itens": 0, "marcas": 0, "titulos": 0}  # fmt: skip
    relatorio = []
    with gravacao(con):
        if not so_hifens:
            avisar(0, "Procurando textos colados e vazios")
            _cortar(con, resumo, relatorio)
            _preencher(con, fontes, resumo, relatorio)
        avisar(0.05, "Contando as palavras do banco")
        _hifens(con, resumo, relatorio, avisar)
        _itens(con, resumo, relatorio)
        _marcas(con, resumo, relatorio)
        if not so_hifens:
            avisar(0.7, "Conferindo os textos de apoio")
            _soltar(con, resumo, relatorio)
        avisar(0.95, "Gravando")
        textos.apagar_sem_uso(con)
    avisar(1, "Pronto")
    return resumo, relatorio


# ---------- os itens "( )" grudados na mesma linha ----------


def _itens(con, resumo, relatorio):
    """Cada item de marcar V ou F, ou de numerar, na sua linha. A marca de questão igual não conta espaços: não muda."""
    for codigo, enunciado in con.execute(f"SELECT codigo, enunciado FROM questao q WHERE enunciado LIKE '%(%)%(%)%' AND {_COMO_VEIO}").fetchall():
        novo = separar_itens(enunciado)
        if novo != enunciado:
            con.execute("UPDATE questao SET enunciado = ? WHERE codigo = ?", (novo, codigo))
            resumo["itens"] += 1
            relatorio.append(f"questão {codigo}: itens separados, um por linha")


# ---------- marcas de negrito, itálico e sublinhado sem par ----------


def _gravar(con, codigo, tipo, enunciado, alternativas, novas):
    con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?", (enunciado, impressao(tipo, enunciado, novas), codigo))
    for (letra, antes), depois in zip(alternativas, novas):
        if antes != depois:
            con.execute("UPDATE alternativa SET texto = ? WHERE questao = ? AND letra = ?", (depois, codigo, letra))


def _titulos(con, resumo, relatorio):
    linhas = "instr({0}, char(10)) > 0"
    questoes = con.execute(
        f"""SELECT codigo, tipo, enunciado FROM questao q WHERE {_COMO_VEIO} AND ({linhas.format('enunciado')} OR EXISTS (
            SELECT 1 FROM alternativa a WHERE a.questao = q.codigo AND ({linhas.format('a.texto')} OR a.texto GLOB '[0-9]* [A-Z]*')))""").fetchall()  # fmt: skip
    for codigo, tipo, enunciado in questoes:
        alternativas = con.execute("SELECT letra, texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,)).fetchall()
        antes = [a for _, a in alternativas]
        novo, novas = titulos_colados.arrumar(enunciado, antes)
        if (novo, novas) != (enunciado, antes):
            _gravar(con, codigo, tipo, novo, alternativas, novas)
            resumo["titulos"] += 1
            relatorio.append(f"questão {codigo}: saiu o título de uma parte da prova")
    for texto, conteudo in con.execute(
        f"""SELECT id, conteudo FROM texto_associado t WHERE {linhas.format('conteudo')}
            AND NOT EXISTS (SELECT 1 FROM questao q WHERE q.texto = t.id AND NOT ({_COMO_VEIO}))""").fetchall():  # fmt: skip
        novo = titulos_colados.do_texto(conteudo)
        if novo != conteudo:
            con.execute("UPDATE texto_associado SET conteudo = ? WHERE id = ?", (novo, texto))
            resumo["titulos"] += 1
            relatorio.append(f"texto {texto}: saiu o título ou a instrução da prova")


def _marcas(con, resumo, relatorio):
    """Os asteriscos e traços que apareciam soltos na tela (ver marcas.py) e os títulos de partes da prova colados na
    questão (ver titulos_colados.py)."""
    _titulos(con, resumo, relatorio)
    tem_marca = "({0} LIKE '%*%' OR instr({0}, '__') > 0)"
    questoes = [c for (c,) in con.execute(
        f"""SELECT codigo FROM questao q WHERE {_COMO_VEIO} AND ({tem_marca.format('enunciado')}
            OR EXISTS (SELECT 1 FROM alternativa a WHERE a.questao = q.codigo AND {tem_marca.format('a.texto')}))""")]  # fmt: skip
    for codigo in questoes:
        tipo, enunciado = con.execute("SELECT tipo, enunciado FROM questao WHERE codigo = ?", (codigo,)).fetchone()
        alternativas = con.execute("SELECT letra, texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,)).fetchall()
        novo, novas = marcas.arrumar(enunciado), [(letra, marcas.arrumar(t)) for letra, t in alternativas]
        if novo == enunciado and novas == [tuple(a) for a in alternativas]:
            continue
        _gravar(con, codigo, tipo, novo, alternativas, [t for _, t in novas])
        resumo["marcas"] += 1
        relatorio.append(f"questão {codigo}: marcas de negrito, itálico ou sublinhado sem par")
    for texto, conteudo in con.execute(
        f"""SELECT id, conteudo FROM texto_associado t WHERE {tem_marca.format('conteudo')}
            AND NOT EXISTS (SELECT 1 FROM questao q WHERE q.texto = t.id AND NOT ({_COMO_VEIO}))""").fetchall():  # fmt: skip
        novo = marcas.arrumar(conteudo)
        if novo != conteudo:
            con.execute("UPDATE texto_associado SET conteudo = ? WHERE id = ?", (novo, texto))
            resumo["marcas"] += 1
            relatorio.append(f"texto {texto}: marcas de negrito, itálico ou sublinhado sem par")


# ---------- 1. a parte básica colada ----------


def _cortar(con, resumo, relatorio):
    grandes = dict(con.execute(
        f"""SELECT id, conteudo FROM texto_associado t WHERE length(conteudo) >= ?
            AND NOT EXISTS (SELECT 1 FROM questao q WHERE q.texto = t.id AND NOT ({_COMO_VEIO}))""", (apoio.COLADO,)).fetchall())  # fmt: skip
    for texto, (novo, figuras) in apoio.cortar_colados(grandes).items():
        con.execute("UPDATE texto_associado SET conteudo = ? WHERE id = ?", (novo, texto))
        imagens = [r[0] for r in con.execute("SELECT id FROM imagem WHERE texto = ? ORDER BY ordem, id", (texto,))]
        ficam = [imagens[k] for k in figuras if k < len(imagens)]
        con.executemany("DELETE FROM imagem WHERE id = ?", [(i,) for i in imagens if i not in ficam])
        con.executemany("UPDATE imagem SET ordem = ? WHERE id = ?", [(k, i) for k, i in enumerate(ficam)])
        resumo["colados"] += 1
        relatorio.append(f"texto {texto}: cortada a parte básica colada ({len(grandes[texto])} letras, agora {len(novo)})")


# ---------- 2. o texto vazio ----------


def _preencher(con, fontes, resumo, relatorio):
    vazias = con.execute(
        f"""SELECT q.codigo, q.texto, p.externa, o.numero FROM questao q JOIN texto_associado t ON t.id = q.texto
            JOIN prova p ON p.id = q.prova_ref JOIN questao_prova o ON o.prova = p.id AND o.questao = q.codigo
            WHERE trim(t.conteudo) = '' AND NOT EXISTS (SELECT 1 FROM imagem i WHERE i.texto = t.id)
            AND {_COMO_VEIO} ORDER BY p.id, o.numero""").fetchall()  # fmt: skip
    lidas, novos = {}, {}
    for codigo, texto, externa, numero in vazias:
        if externa not in lidas:
            lidas[externa] = _lida(fontes, externa)
        conteudo = lidas[externa].get(numero, "")
        alvo = None
        if conteudo:
            if (texto, conteudo) not in novos:
                novos[texto, conteudo] = con.execute("INSERT INTO texto_associado (conteudo) VALUES (?)", (conteudo,)).lastrowid
            alvo = novos[texto, conteudo]
            resumo["vazios"] += 1
        con.execute("UPDATE questao SET texto = ? WHERE codigo = ?", (alvo, codigo))
        relatorio.append(f"questão {codigo}: o texto de apoio estava vazio; " + (f"agora é \"{conteudo[:80]}\"" if conteudo else "saiu"))


def _lida(fontes, externa):
    """{número da questão: o texto de apoio} na leitura guardada da prova; só os textos sem figura."""
    if not fontes or not externa or ":" not in externa:
        return {}
    banca, nome = externa.split(":", 1)
    caminho = Path(fontes) / banca / "lidas" / f"{nome}.json"
    if not re.fullmatch(r"[\w.-]+", nome) or not caminho.is_file():
        return {}
    lida = bancas.abrir(caminho)
    saida = {}
    for q in lida["questoes"]:
        t = lida["textos"].get(str(q.get("texto"))) if q.get("texto") else None
        if t and not t["imagens"] and limpar(t["conteudo"]):
            saida[q["numero"]] = limpar(t["conteudo"])
    return saida


# ---------- 3. os hífens ----------


def _hifens(con, resumo, relatorio, avisar):
    contas = Contas()
    for tabela, coluna in (("questao", "enunciado"), ("alternativa", "texto"), ("texto_associado", "conteudo")):
        for (texto,) in con.execute(f"SELECT {coluna} FROM {tabela}"):
            contas.somar(texto)
    avisar(0.25, "Tirando os hífens de quebra de linha")

    alternativas = defaultdict(list)
    for questao, letra, texto in con.execute("SELECT questao, letra, texto FROM alternativa ORDER BY questao, letra"):
        alternativas[questao].append((letra, texto))
    mudancas = []
    for codigo, tipo, enunciado in con.execute(f"SELECT codigo, tipo, enunciado FROM questao q WHERE {_COMO_VEIO}"):
        antes = [enunciado, *(t for _, t in alternativas[codigo])]
        if not any(_TEM_TRACO.search(t) or PARTIDA.search(t) for t in antes):
            continue
        depois = [contas.juntar(t) for t in antes]
        if SOBRE_A_ESCRITA.search(" ".join(antes)):  # ali o hífen pode ser a pergunta
            com_cuidado = da_escrita(contas, antes)
            resumo["sobre_a_escrita"] += depois != com_cuidado
            depois = com_cuidado
        if depois != antes:
            mudancas.append((codigo, tipo, antes, depois))
    avisar(0.5, "Gravando as questões")
    for codigo, tipo, antes, depois in mudancas:
        marca = impressao(tipo, depois[0], depois[1:])
        con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?", (depois[0], marca, codigo))
        for (letra, _), a, d in zip(alternativas[codigo], antes[1:], depois[1:]):
            if a != d:
                con.execute("UPDATE alternativa SET texto = ? WHERE questao = ? AND letra = ?", (d, codigo, letra))
        resumo["questoes_com_hifen"] += 1
        resumo["hifens"] += sum(map(_quantos, antes)) - sum(map(_quantos, depois))
        relatorio.append(f"questão {codigo}: " + ", ".join(_trocas(antes, depois)))
        resumo["iguais"] += con.execute("SELECT 1 FROM questao WHERE impressao = ? AND codigo <> ? LIMIT 1", (marca, codigo)).fetchone() is not None

    dos_textos = con.execute(
        f"""SELECT id, conteudo FROM texto_associado t
            WHERE NOT EXISTS (SELECT 1 FROM questao q WHERE q.texto = t.id AND NOT ({_COMO_VEIO}))""").fetchall()  # fmt: skip
    for texto, conteudo in dos_textos:
        novo = contas.juntar(conteudo)
        if novo != conteudo:
            con.execute("UPDATE texto_associado SET conteudo = ? WHERE id = ?", (novo, texto))
            resumo["textos_com_hifen"] += 1
            resumo["hifens"] += _quantos(conteudo) - _quantos(novo)
            relatorio.append(f"texto {texto}: " + ", ".join(_trocas([conteudo], [novo])))


def _quantos(texto):
    return len(_TEM_TRACO.findall(texto))


def _trocas(antes, depois):
    """As palavras que mudaram, para o relatório: "pú-blica > pública"."""
    saida = []
    for a, d in zip(antes, depois):
        if a == d:
            continue
        novas, resto = a.split(), d.split()
        i = j = 0
        while i < len(novas) and j < len(resto):
            if novas[i] == resto[j]:
                i, j = i + 1, j + 1
                continue
            pedaco = novas[i]
            while _so_letras(pedaco) != _so_letras(resto[j]) and i + 1 < len(novas) and len(pedaco) < 80:
                i += 1
                pedaco += " " + novas[i]
            saida.append(f"{pedaco} > {resto[j]}")
            i, j = i + 1, j + 1
    return saida


def _so_letras(texto):
    return re.sub(r"[\W_]+", "", texto)


# ---------- 4. o texto de outras questões ----------


def _soltar(con, resumo, relatorio):
    fora_da_regra = ", ".join("?" * len(DE_COMANDO))
    linhas = con.execute(
        f"""SELECT q.codigo, q.texto, o.numero, q.no, q.enunciado, q.prova_ref, pl.chance
            FROM questao q JOIN prova p ON p.id = q.prova_ref
            JOIN questao_prova o ON o.prova = p.id AND o.questao = q.codigo
            LEFT JOIN palpite pl ON pl.questao = q.codigo AND pl.conferido = 0
            WHERE q.texto IS NOT NULL AND p.banca NOT IN ({fora_da_regra}) AND {_COMO_VEIO}
            ORDER BY q.texto, o.numero, q.codigo""", DE_COMANDO).fetchall()  # fmt: skip
    alternativas = defaultdict(list)
    for questao, texto in con.execute(
            "SELECT a.questao, a.texto FROM alternativa a JOIN questao q ON q.codigo = a.questao WHERE q.texto IS NOT NULL ORDER BY a.questao, a.letra"):
        alternativas[questao].append(texto)
    pai = {i: (p, n) for i, p, n in con.execute("SELECT id, pai, nome FROM no")}

    def materia(no):
        while no is not None and pai[no][0] is not None:
            no = pai[no][0]
        return pai[no][1] if no is not None else None

    conteudos = dict(con.execute("SELECT id, conteudo FROM texto_associado").fetchall())
    grupos, da_prova = defaultdict(list), defaultdict(set)
    for codigo, texto, numero, no, enunciado, prova, chance in linhas:
        grupos[texto].append({"codigo": codigo, "numero": numero, "materia": materia(no), "chance": chance,
                              "enunciado": enunciado, "alternativas": alternativas[codigo]})  # fmt: skip
        da_prova[prova].add(texto)
    provas_de = defaultdict(set)
    for questao, prova in con.execute("SELECT questao, prova FROM questao_prova"):
        if prova in da_prova:
            provas_de[questao].add(prova)
    for texto, grupo in grupos.items():
        fora = set(apoio.de_fora(grupo, conteudos[texto]))
        if not fora:
            continue
        resumo["textos_soltos"] += 1
        numeros = []
        for q in grupo:
            if q["codigo"] not in fora:
                continue
            outros = {t: conteudos[t] for p in provas_de[q["codigo"]] for t in da_prova[p] if t != texto}
            novo = apoio.dono(q["enunciado"], q["alternativas"], outros)
            con.execute("UPDATE questao SET texto = ? WHERE codigo = ?", (novo, q["codigo"]))
            resumo["religadas" if novo else "soltas"] += 1
            numeros.append(f"{q['codigo']}" + (f" (agora com o texto {novo})" if novo else ""))
        comeco = re.sub(r"\s+", " ", conteudos[texto])[:60]
        relatorio.append(f"texto {texto} (\"{comeco}\"): saiu de {len(fora)} das {len(grupo)} questões: " + ", ".join(numeros))


def escrever_relatorio(caminho, resumo, relatorio):
    linhas = ["Correção dos hífens e dos textos de apoio", ""]
    linhas += [f"{nome}: {valor}" for nome, valor in resumo.items()]
    linhas += ["", *relatorio]
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)
    Path(caminho).write_text("\n".join(linhas) + "\n", encoding="utf8")
