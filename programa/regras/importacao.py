"""Importação: rascunho, conferência e gravação.

Nada vira questão sem passar pela conferência. O rascunho é gravado a cada mudança, e a
gravação final é tudo ou nada.
"""

import json
import re

from programa.regras import arquivos, arvore, gabarito, hifens, leitor, parecidas, planilha, provas, questoes, referencias, respostas
from programa.regras.arquivos import guardar
from programa.regras.banco import gravacao, marcas
from programa.regras.erros import ErroDeUso, NaoEncontrado
from programa.regras.tempo import carimbo
from programa.regras.texto import chave, limpar, numero as contar, sem_marcas

CAMINHOS = ("planilha", "digitacao", "propria", "pdf")
PAPEIS = ("prova", "gabarito")


def _json(valor):
    return json.dumps(valor, ensure_ascii=False)


# Rascunho


def criar(con, caminho, dados, mesma=None):
    """Começa uma importação. `mesma` diz o que fazer se a prova já existe: "outra" ou o número dela."""
    if caminho not in CAMINHOS:
        raise ErroDeUso("Este caminho de importação não existe.", codigo="caminho")
    destino = None
    if caminho == "propria":
        # PROVISORIO: ver DUVIDAS #3 (a questão própria usa o mesmo editor, sem dados de prova).
        dados = {}
    elif isinstance(mesma, int):
        prova = provas.obter(con, mesma)
        if prova["excluida_em"]:
            raise ErroDeUso("Esta prova está na lixeira.", fazer="Restaure a prova antes de completar.", codigo="lixeira")
        destino, dados = mesma, {c: prova[c] for c in provas.CAMPOS}
    else:
        dados = provas.conferir_dados(dados)
        existentes = provas.iguais(con, dados)
        if existentes and mesma != "outra":
            raise ErroDeUso(
                "Já existe uma prova com os mesmos dados.",
                preservado="O que você digitou continua na tela.",
                fazer="Abra a que existe, complete o que falta nela ou siga como outra prova.",
                codigo="mesma_prova",
                existentes=existentes,
            )
    momento = carimbo()
    with gravacao(con):
        return con.execute(
            "INSERT INTO importacao (caminho, dados, destino, lida, criada_em, alterada_em) VALUES (?, ?, ?, ?, ?, ?)",
            (caminho, _json(dados), destino, int(caminho not in ("planilha", "pdf")), momento, momento),
        ).lastrowid


def _obter(con, imp):
    linha = con.execute("SELECT * FROM importacao WHERE id = ?", (imp,)).fetchone()
    if not linha:
        raise NaoEncontrado("Esta importação")
    return linha


def _itens(con, imp):
    return [
        {
            "id": r["id"],
            **json.loads(r["dados"]),
            "confirmada": bool(r["confirmada"]),
            "descartada": bool(r["descartada"]),
            "repetida": r["repetida"],
            "origem": json.loads(r["origem"]),
            "avisos": json.loads(r["avisos"]),
        }
        for r in con.execute("SELECT * FROM importacao_questao WHERE importacao = ? ORDER BY ordem, id", (imp,))
    ]


_DE_FORA = ("id", "confirmada", "descartada", "repetida", "situacao_da_conferencia", "motivos", "origem", "avisos")


def _dados(item):
    return _json({c: v for c, v in item.items() if c not in _DE_FORA})


def _tocar(con, imp):
    con.execute("UPDATE importacao SET alterada_em = ? WHERE id = ?", (carimbo(), imp))


def _numeros_no_destino(con, linha):
    if not linha["destino"]:
        return set()
    return {r[0] for r in con.execute("SELECT numero FROM questao_prova WHERE prova = ?", (linha["destino"],))}


def listar(con):
    saida = []
    for r in con.execute("SELECT * FROM importacao ORDER BY alterada_em DESC, id DESC").fetchall():
        itens = [i for i in _itens(con, r["id"]) if not i["descartada"]]
        saida.append(
            {
                "id": r["id"],
                "caminho": r["caminho"],
                "dados": json.loads(r["dados"]),
                "lida": bool(r["lida"]),
                "destino": r["destino"],
                "questoes": len(itens),
                "confirmadas": sum(i["confirmada"] for i in itens),
                "criada_em": r["criada_em"],
                "alterada_em": r["alterada_em"],
            }
        )
    return saida


def parecida(con, imp):
    """A prova do banco que parece ser esta: a maior parte das questões do rascunho já está nela. None
    quando não há, e para o rascunho que já completa uma prova."""
    linha = _obter(con, imp)
    if linha["caminho"] == "propria" or linha["destino"]:
        return None
    itens = [i for i in _itens(con, imp) if not i["descartada"] and not _em_branco(i)]
    achada = parecidas.prova_parecida(con, itens)
    return achada and {k: achada[k] for k in ("prova", "nome", "iguais", "total")}


def impressoes(con, imp):
    """As marcas de texto das questões escolhidas do rascunho (as mesmas de `questoes.impressao_de`)."""
    return [questoes.impressao_de(i) for i in _itens(con, imp) if not i["descartada"] and not _em_branco(i)]


def completar(con, imp, prova):
    """O rascunho passa a completar uma prova que já existe. As questões que ela já tem (pelo texto, igual
    ou quase igual) ficam descartadas; dá para trazer de volta na conferência. As outras entram nela."""
    linha = _obter(con, imp)
    if linha["caminho"] == "propria":
        raise ErroDeUso("A questão própria não completa prova.", codigo="propria")
    if type(prova) is not int:
        raise ErroDeUso("Escolha a prova que será completada.", codigo="prova")
    existente = provas.obter(con, prova)
    if existente["excluida_em"]:
        raise ErroDeUso("Esta prova está na lixeira.", fazer="Restaure a prova antes de completar.", codigo="lixeira")
    itens = [i for i in _itens(con, imp) if not i["descartada"] and not _em_branco(i)]
    ja_tem = parecidas.itens_na_prova(con, itens, prova)
    with gravacao(con):
        con.execute(
            "UPDATE importacao SET destino = ?, dados = ?, alterada_em = ? WHERE id = ?",
            (prova, _json({c: existente[c] for c in provas.CAMPOS}), carimbo(), imp),
        )
        con.executemany("UPDATE importacao_questao SET descartada = 1 WHERE id = ?", [(i,) for i in ja_tem])
    return {"prova": prova, "nome": existente["nome"], "descartadas": len(ja_tem), "restam": len(itens) - len(ja_tem)}


def descartar(con, imp):
    _obter(con, imp)
    with gravacao(con):
        con.execute("DELETE FROM importacao WHERE id = ?", (imp,))


def editar_dados(con, imp, dados):
    linha = _obter(con, imp)
    if linha["destino"]:
        raise ErroDeUso("Os dados desta prova se mudam na página dela.", codigo="destino")
    dados = provas.conferir_dados(dados)
    with gravacao(con):
        con.execute("UPDATE importacao SET dados = ? WHERE id = ?", (_json(dados), imp))
        _tocar(con, imp)
    return dados


def ler_planilha(con, pasta, imp, conteudo, nome):
    """Lê a planilha para o rascunho. Um arquivo com problema não apaga os dados da prova."""
    linha = _obter(con, imp)
    if linha["lida"]:
        raise ErroDeUso("Esta importação já tem uma planilha lida.", codigo="lida")
    lidas, erros = planilha.ler(conteudo, nome)
    original = {"arquivo": guardar(pasta, conteudo, nome.rsplit(".", 1)[-1]), "nome": nome, "tamanho": len(conteudo)}
    ja_tem = _numeros_no_destino(con, linha)
    with gravacao(con):
        textos = {}
        for ordem, lida in enumerate(lidas, 1):
            # Linhas com o mesmo texto associado dividem um só registro (D9).
            conteudo_do_texto = lida.pop("texto")
            igual = re.sub(r"\s+", " ", conteudo_do_texto).strip()
            if igual and igual not in textos:
                textos[igual] = con.execute(
                    "INSERT INTO importacao_texto (importacao, conteudo) VALUES (?, ?)", (imp, conteudo_do_texto)
                ).lastrowid
            q = questoes.normalizar({**lida, "texto": textos.get(igual)})
            con.execute(
                "INSERT INTO importacao_questao (importacao, ordem, dados, descartada) VALUES (?, ?, ?, ?)",
                (imp, ordem, _json(q), int(q["numero"] in ja_tem)),
            )
        tem_resposta = any(q["resposta"] for q in lidas)
        con.execute(
            "UPDATE importacao SET lida = 1, original = ?, erros = ?, gabarito = ? WHERE id = ?",
            (_json(original), _json(erros), "preliminar" if tem_resposta else "sem", imp),
        )
        _tocar(con, imp)


# PDF da prova e do gabarito


def _arquivos(linha):
    return json.loads(linha["arquivos"])


def arquivo_do_papel(con, pasta, imp, papel):
    """O registro e o conteúdo do PDF guardado para o papel ("prova" ou "gabarito")."""
    achado = next((a for a in _arquivos(_obter(con, imp)) if a["papel"] == papel), None)
    if not achado:
        raise ErroDeUso(
            "O arquivo da prova ainda não foi escolhido." if papel == "prova" else "O PDF do gabarito ainda não foi escolhido.",
            fazer="Escolha o arquivo e tente de novo.",
            codigo="sem_arquivo",
        )
    lugar = arquivos.caminho(pasta, achado["arquivo"])
    if not lugar.is_file():
        raise ErroDeUso("O arquivo não está mais no computador.", fazer="Escolha o arquivo de novo.", codigo="arquivo_ausente")
    return achado, lugar.read_bytes()


def escolher_arquivo(con, pasta, imp, papel, conteudo, nome, versao=""):
    """Guarda o PDF da prova ou do gabarito no rascunho e diz quantas páginas tem e se o texto é legível.
    Arquivo danificado ou protegido é recusado com o motivo, e os dados da prova continuam."""
    linha = _obter(con, imp)
    if papel not in PAPEIS:
        raise ErroDeUso("Este tipo de arquivo não existe.", codigo="papel")
    if papel == "prova" and linha["lida"]:
        raise ErroDeUso("A prova deste rascunho já foi lida.", preservado="O rascunho continua como estava.", codigo="lida")
    exame = leitor.examinar(conteudo)
    novo = {
        "papel": papel, "arquivo": guardar(pasta, conteudo, "pdf"), "nome": nome or f"{papel}.pdf",
        "tamanho": len(conteudo), "paginas": exame["paginas"], "legivel": exame["legivel"], "tamanhos": exame["tamanhos"],
        "versao": limpar(versao or "")[:60],
    }  # fmt: skip
    lista = [a for a in _arquivos(linha) if a["papel"] != papel] + [novo]
    with gravacao(con):
        con.execute("UPDATE importacao SET arquivos = ? WHERE id = ?", (_json(lista), imp))
        _tocar(con, imp)
    return {c: v for c, v in novo.items() if c != "arquivo"}


def mudar_versao(con, imp, papel, versao):
    linha = _obter(con, imp)
    lista = _arquivos(linha)
    for a in lista:
        if a["papel"] == papel:
            a["versao"] = limpar(versao or "")[:60]
    with gravacao(con):
        con.execute("UPDATE importacao SET arquivos = ? WHERE id = ?", (_json(lista), imp))
        _tocar(con, imp)


def _guardar_imagens(pasta, pngs):
    return [{"arquivo": arquivos.guardar_imagem(pasta, png), "descricao": ""} for png in pngs]


def ler_pdf(con, pasta, imp, andamento=None):
    """Lê o PDF da prova para o rascunho, com o trecho de origem de cada questão.

    `andamento(parte, mensagem)` mostra o andamento por página e pode levantar Cancelada: aí nada fica
    gravado e o rascunho continua nos arquivos. Devolve o resumo da leitura."""
    linha = _obter(con, imp)
    if linha["lida"]:
        raise ErroDeUso("A prova deste rascunho já foi lida.", preservado="O rascunho continua como estava.", codigo="lida")
    _, conteudo = arquivo_do_papel(con, pasta, imp, "prova")

    def por_pagina(pagina, total):
        if andamento:
            andamento(0.9 * (pagina - 1) / total, f"Lendo a página {pagina} de {total}")

    lido = leitor.ler(conteudo, por_pagina)
    if not lido["com_texto"]:
        raise ErroDeUso(
            "Este PDF não tem texto legível: parece uma prova escaneada.",
            preservado="Os dados da prova e o arquivo continuam no rascunho.",
            fazer="Digite as questões com a página ao lado.",
            codigo="sem_texto",
        )
    if not lido["questoes"]:
        raise ErroDeUso(
            "Não foi possível achar questões neste arquivo.",
            preservado="Os dados da prova e o arquivo continuam no rascunho.",
            fazer="Confira se é o arquivo da prova, ou digite as questões com a página ao lado.",
            codigo="sem_questoes",
        )
    _sem_hifens_de_quebra(con, lido)
    if andamento:
        andamento(0.92, "Guardando as figuras")
    textos = [{**t, "imagens": _guardar_imagens(pasta, t["imagens"])} for t in lido["textos"]]
    lidas = []
    for q in lido["questoes"]:
        alternativas = [{"texto": a["texto"], "imagens": _guardar_imagens(pasta, a["imagens"])} for a in q["alternativas"]]
        lidas.append({**q, "imagens": _guardar_imagens(pasta, q["imagens"]), "alternativas": alternativas})
    if andamento:
        andamento(0.97, "Guardando o rascunho")
    ja_tem = _numeros_no_destino(con, linha)
    with gravacao(con):
        ids = [
            con.execute(
                "INSERT INTO importacao_texto (importacao, conteudo, imagens, origem) VALUES (?, ?, ?, ?)",
                (imp, t["conteudo"], _json(t["imagens"]), _json(t["origem"])),
            ).lastrowid
            for t in textos
        ]
        for ordem, q in enumerate(lidas, 1):
            dados = questoes.normalizar({
                "numero": q["numero"], "parte": q["parte"], "tipo": q["tipo"], "enunciado": q["enunciado"],
                "imagens": q["imagens"], "alternativas": q["alternativas"], "resposta": q.get("resposta"),
                "texto": ids[q["texto"]] if q["texto"] is not None else None,
            })  # fmt: skip
            con.execute(
                "INSERT INTO importacao_questao (importacao, ordem, dados, descartada, origem, avisos) VALUES (?, ?, ?, ?, ?, ?)",
                (imp, ordem, _json(dados), int(dados["numero"] in ja_tem), _json(q["origem"]), _json(q["avisos"])),
            )
        # A seta da versão com respostas vale como gabarito preliminar: a conferência mostra, e o
        # definitivo pode vir depois. PROVISORIO: ver DUVIDAS #29
        marcadas = any(q.get("resposta") for q in lidas)
        con.execute("UPDATE importacao SET lida = 1, gabarito = ? WHERE id = ?", ("preliminar" if marcadas else linha["gabarito"], imp))
        _tocar(con, imp)
    s = situacao(con, imp)
    return {
        "prontas": s["contas"]["pronta"], "com_duvida": s["contas"]["duvida"], "incompletas": s["contas"]["incompleta"],
        "faltando": s["faltando"], "total": s["total"], "paginas": lido["paginas"],
    }  # fmt: skip


def _sem_hifens_de_quebra(con, lido):
    """Tira do texto lido os hífens que eram só da quebra de linha ("pú-blica"), pelas palavras do banco."""
    partes = [(t, "conteudo") for t in lido["textos"]] + [(q, "enunciado") for q in lido["questoes"]]
    partes += [(a, "texto") for q in lido["questoes"] for a in q["alternativas"]]
    for (dono, campo), novo in zip(partes, hifens.juntar([d[c] for d, c in partes], hifens.do_banco(con))):
        dono[campo] = novo


def para_digitacao(con, imp):
    """PDF sem texto legível: segue como digitação, com a página do arquivo ao lado."""
    linha = _obter(con, imp)
    if linha["lida"]:
        raise ErroDeUso("Este rascunho já tem questões.", codigo="lida")
    with gravacao(con):
        con.execute("UPDATE importacao SET caminho = 'digitacao', lida = 1 WHERE id = ?", (imp,))
        _tocar(con, imp)


def pagina(con, pasta, imp, papel, numero, largura=900):
    _, conteudo = arquivo_do_papel(con, pasta, imp, papel)
    return leitor.pagina_png(conteudo, numero, largura)[0]


def recortar(con, pasta, imp, papel, numero, retangulo):
    """Recorte da página como imagem, pronta para entrar no campo escolhido."""
    _, conteudo = arquivo_do_papel(con, pasta, imp, papel)
    if not isinstance(retangulo, (list, tuple)) or len(retangulo) != 4:
        raise ErroDeUso("Arraste sobre a página para recortar.", codigo="recorte")
    try:
        png = leitor.recortar(conteudo, numero, [float(v) for v in retangulo])
    except (TypeError, ValueError):
        raise ErroDeUso("Arraste sobre a página para recortar.", codigo="recorte") from None
    return {"arquivo": arquivos.guardar_imagem(pasta, png), "descricao": ""}


def versoes_do_gabarito(con, pasta, imp):
    """As versões do gabarito em PDF, com o texto de cada uma para a comparação de sempre."""
    achado, conteudo = arquivo_do_papel(con, pasta, imp, "gabarito")
    versoes = leitor.ler_gabarito(conteudo)
    if not versoes:
        raise ErroDeUso(
            "Não foi possível achar respostas neste PDF.",
            preservado="O rascunho continua como estava.",
            fazer="Copie o gabarito do PDF e cole no campo de texto.",
            codigo="gabarito_ilegivel",
        )
    prova = next((a for a in _arquivos(_obter(con, imp)) if a["papel"] == "prova"), None)
    da_prova = chave(prova["versao"]) if prova and prova.get("versao") else ""
    # PROVISORIO: ver DUVIDAS #30
    sugerida = next((k for k, v in enumerate(versoes) if da_prova and da_prova in chave(v["nome"])), 0 if len(versoes) == 1 else None)
    return {"arquivo": {c: v for c, v in achado.items() if c != "arquivo"}, "versoes": versoes, "sugerida": sugerida}


# Situação de cada questão


def julgar(itens, com_numero=True, no_destino=frozenset()):
    """Incompleta, com dúvida ou pronta, com os motivos. Não muda nada."""
    escolhidas = [i for i in itens if not i["descartada"]]
    quantas_vezes, tamanhos = {}, {}
    for i in escolhidas:
        quantas_vezes[i["numero"]] = quantas_vezes.get(i["numero"], 0) + 1
        if i["tipo"] == "multipla":
            tamanho = len(questoes.alternativas_preenchidas(i))
            tamanhos[tamanho] = tamanhos.get(tamanho, 0) + 1
    comum = max(tamanhos, key=lambda t: (tamanhos[t], t), default=0)
    anterior = None
    saida = {}
    for i in itens:
        if i["descartada"]:
            saida[i["id"]] = {"situacao": "descartada", "motivos": ["A prova já tem esta questão."] if i["numero"] in no_destino else []}
            continue
        faltas = [f["texto"] for f in questoes.faltas(i, com_numero)]
        if i["assunto"] and not i["materia"]:
            faltas.append("Há assunto, mas falta a matéria.")
        duvidas = []
        if com_numero and i["numero"]:
            if quantas_vezes[i["numero"]] > 1:
                duvidas.append(f"O número {i['numero']} está repetido.")
            elif i["numero"] in no_destino:
                duvidas.append(f"A prova já tem uma questão {i['numero']}.")
            elif anterior and not (i["numero"] == 1 and i["parte"] != anterior["parte"]):
                esperado = anterior["numero"] + 1
                # Os números que a prova já tem não são saltos quando ela está sendo completada.
                while esperado in no_destino:
                    esperado += 1
                if i["numero"] != esperado:
                    duvidas.append(f"Fora de sequência: depois da {anterior['numero']} vem a {i['numero']}.")
            anterior = i
        if i["tipo"] == "multipla" and not faltas:
            tamanho = len(questoes.alternativas_preenchidas(i))
            if tamanho != comum and len(tamanhos) > 1:
                duvidas.append(f"Tem {contar(tamanho, 'alternativa', 'alternativas')}, e a maioria tem {comum}.")
        if i["resposta"] and i["situacao"] == "valida" and i["resposta"] not in questoes.letras_validas(i):
            duvidas.append(f"O gabarito diz {i['resposta']}, mas não há essa alternativa.")
        duvidas += i.get("avisos") or []  # o que pareceu estranho na leitura do PDF
        for citada in re.findall(r"\[figura (\d+)\]", i["enunciado"], flags=re.I):
            if int(citada) > len(i["imagens"]):
                duvidas.append(f"O enunciado cita a figura {citada}, mas ela não foi inserida.")
        situacao = "incompleta" if faltas else "pronta" if i["confirmada"] or not duvidas else "duvida"
        saida[i["id"]] = {"situacao": situacao, "motivos": faltas or ([] if i["confirmada"] else duvidas)}
    return saida


def numeros_faltando(itens, no_destino=frozenset()):
    presentes = {i["numero"] for i in itens if i["numero"] and not i["descartada"]} | set(no_destino)
    if not presentes:
        return []
    return [n for n in range(min(presentes), max(presentes)) if n not in presentes][:200]


def _em_branco(i):
    return not (
        i["enunciado"] or i["imagens"] or i["resposta"] or i["texto"]
        or any(a["texto"] or a["imagens"] for a in i["alternativas"])
    )


def situacao(con, imp):
    """Situação de todas as questões, para a tela atualizar a lista depois de cada mudança."""
    linha = _obter(con, imp)
    itens = _itens(con, imp)
    no_destino = _numeros_no_destino(con, linha)
    julgadas = julgar(itens, linha["caminho"] != "propria", no_destino)
    escolhidas = [i for i in itens if not i["descartada"]]
    contas = {"pronta": 0, "duvida": 0, "incompleta": 0, "descartada": 0}
    for j in julgadas.values():
        contas[j["situacao"]] += 1
    return {
        "situacoes": julgadas,
        "contas": contas,
        "total": len(escolhidas),
        "confirmadas": sum(i["confirmada"] for i in escolhidas),
        "faltando": numeros_faltando(itens, no_destino) if linha["caminho"] != "propria" else [],
        "pode_desfazer": bool(linha["desfazer"]),
    }


def abrir(con, imp):
    linha = _obter(con, imp)
    return {
        "id": imp,
        "caminho": linha["caminho"],
        "dados": json.loads(linha["dados"]),
        "destino": linha["destino"],
        "lida": bool(linha["lida"]),
        "gabarito": linha["gabarito"],
        "original": json.loads(linha["original"])["nome"] if linha["original"] else None,
        "arquivos": [{c: v for c, v in a.items() if c != "arquivo"} for a in json.loads(linha["arquivos"])],
        "erros": json.loads(linha["erros"]),
        "criada_em": linha["criada_em"],
        "alterada_em": linha["alterada_em"],
        "questoes": _itens(con, imp),
        "textos": [
            {"id": r["id"], "conteudo": r["conteudo"], "imagens": json.loads(r["imagens"]), "origem": json.loads(r["origem"])}
            for r in con.execute("SELECT * FROM importacao_texto WHERE importacao = ? ORDER BY id", (imp,))
        ],
        **situacao(con, imp),
    }


# Conferência


def _item(con, imp, item):
    achado = next((i for i in _itens(con, imp) if i["id"] == item), None)
    if not achado:
        raise NaoEncontrado("Esta questão do rascunho")
    return achado


def guardar_questao(con, imp, item, dados, confirmada=None, descartada=None):
    """Guarda o que foi digitado. Confirmar exige os campos obrigatórios."""
    linha = _obter(con, imp)
    atual = _item(con, imp, item)
    q = questoes.normalizar(dados) if dados is not None else {c: v for c, v in atual.items() if c not in _DE_FORA}
    if q["texto"] and not con.execute(
        "SELECT 1 FROM importacao_texto WHERE id = ? AND importacao = ?", (q["texto"], imp)
    ).fetchone():
        q["texto"] = None
    nova = {**atual, **q}
    faltas = questoes.faltas(nova, linha["caminho"] != "propria")
    if confirmada and faltas:
        raise ErroDeUso(
            " ".join(f["texto"] for f in faltas),
            preservado="O que você digitou está guardado no rascunho.",
            fazer="Complete e confirme de novo.",
            codigo="incompleta",
            campos=[f["campo"] for f in faltas],
        )
    confirma = atual["confirmada"] if confirmada is None else bool(confirmada)
    with gravacao(con):
        con.execute(
            "UPDATE importacao_questao SET dados = ?, confirmada = ?, descartada = ? WHERE id = ?",
            (
                _json(q),
                int(confirma and not faltas),
                int(atual["descartada"] if descartada is None else bool(descartada)),
                item,
            ),
        )
        _tocar(con, imp)
    return situacao(con, imp)


def _guardar_para_desfazer(con, imp):
    linhas = [list(r) for r in con.execute("SELECT * FROM importacao_questao WHERE importacao = ?", (imp,))]
    con.execute("UPDATE importacao SET desfazer = ? WHERE id = ?", (_json(linhas), imp))


def desfazer(con, imp):
    """Desfaz o último juntar, dividir ou gabarito aplicado."""
    linha = _obter(con, imp)
    if not linha["desfazer"]:
        raise ErroDeUso("Não há nada para desfazer.", codigo="desfazer")
    with gravacao(con):
        con.execute("DELETE FROM importacao_questao WHERE importacao = ?", (imp,))
        linhas = json.loads(linha["desfazer"])
        con.executemany(f"INSERT INTO importacao_questao VALUES ({marcas(linhas[0])})", linhas)
        con.execute("UPDATE importacao SET desfazer = NULL WHERE id = ?", (imp,))
        _tocar(con, imp)
    return abrir(con, imp)


def _reordenar(con, ids):
    con.executemany("UPDATE importacao_questao SET ordem = ? WHERE id = ?", [(n, i) for n, i in enumerate(ids, 1)])


def incluir(con, imp, valor=None):
    """Inclui uma questão em branco, no lugar certo pelo número."""
    linha = _obter(con, imp)
    itens = _itens(con, imp)
    com_numero = linha["caminho"] != "propria"
    if com_numero and valor is None:
        usados = [i["numero"] for i in itens if i["numero"]] + list(_numeros_no_destino(con, linha))
        valor = max(usados, default=0) + 1
    depois = next((k for k, i in enumerate(itens) if com_numero and i["numero"] and i["numero"] > valor), len(itens))
    vizinha = itens[depois - 1] if depois else itens[0] if itens else None
    quantas = len(vizinha["alternativas"]) if vizinha and vizinha["tipo"] == "multipla" else 5
    tipo = vizinha["tipo"] if vizinha else "multipla"
    q = questoes.normalizar(
        {
            "numero": valor if com_numero else None,
            "parte": vizinha["parte"] if vizinha else "",
            "tipo": tipo,
            "alternativas": [{"texto": ""} for _ in range(quantas or 5)],
        }
    )
    with gravacao(con):
        novo = con.execute(
            "INSERT INTO importacao_questao (importacao, ordem, dados) VALUES (?, 0, ?)", (imp, _json(q))
        ).lastrowid
        ids = [i["id"] for i in itens]
        ids.insert(depois, novo)
        _reordenar(con, ids)
        _tocar(con, imp)
    return {**abrir(con, imp), "nova": novo}


def juntar(con, imp, item):
    """Junta com a anterior: o começo fica na de cima, e o resto continua nela."""
    itens = [i for i in _itens(con, imp) if not i["descartada"]]
    onde = next((k for k, i in enumerate(itens) if i["id"] == item), None)
    if onde is None:
        raise NaoEncontrado("Esta questão do rascunho")
    if onde == 0:
        raise ErroDeUso("Esta é a primeira questão: não há anterior para juntar.", codigo="juntar")
    antes, atual = itens[onde - 1], itens[onde]
    junta = {**antes, "imagens": antes["imagens"] + atual["imagens"]}
    alternativas = [dict(a) for a in questoes.alternativas_preenchidas(antes)]
    if alternativas and atual["enunciado"]:
        # A quebra caiu no meio das alternativas: o texto solto é o fim da última.
        alternativas[-1]["texto"] = f"{alternativas[-1]['texto']}\n{atual['enunciado']}".strip()
    elif atual["enunciado"]:
        junta["enunciado"] = f"{antes['enunciado']}\n{atual['enunciado']}".strip()
    alternativas += questoes.alternativas_preenchidas(atual)
    if len(alternativas) > len(questoes.LETRAS):
        raise ErroDeUso(
            f"Juntas, elas teriam {len(alternativas)} alternativas, e o limite é {len(questoes.LETRAS)}.",
            preservado="As duas continuam separadas.",
            fazer="Apague as que sobram em uma delas e junte de novo.",
            codigo="juntar",
        )
    if alternativas:
        junta["tipo"] = "multipla"
    junta["alternativas"] = alternativas
    junta["resposta"] = antes["resposta"] or atual["resposta"]
    junta["texto"] = antes["texto"] or atual["texto"]
    with gravacao(con):
        _guardar_para_desfazer(con, imp)
        con.execute(
            "UPDATE importacao_questao SET dados = ?, confirmada = 0, origem = ?, avisos = ? WHERE id = ?",
            (_json(questoes.normalizar(junta)), _json(antes["origem"] + atual["origem"]), _json(antes["avisos"]), antes["id"]),
        )
        con.execute("DELETE FROM importacao_questao WHERE id = ?", (item,))
        _tocar(con, imp)
    return {**abrir(con, imp), "nova": antes["id"]}


def linhas_para_dividir(q):
    """Cada linha da questão, com o lugar de onde veio: "enunciado" ou a letra."""
    linhas = [("enunciado", texto) for texto in q["enunciado"].split("\n") if texto.strip()]
    for letra, a in zip(questoes.LETRAS, questoes.alternativas_preenchidas(q)):
        linhas += [(letra, texto) for texto in a["texto"].split("\n")]
    return linhas


def dividir(con, imp, item, corte):
    """Divide em duas. `corte` é a posição da primeira linha da segunda questão."""
    q = _item(con, imp, item)
    linhas = linhas_para_dividir(q)
    if not 0 < corte < len(linhas):
        raise ErroDeUso("Escolha a linha em que a segunda questão começa.", codigo="dividir")

    def montar(pedaco, lugar_do_corte):
        enunciado, alternativas, aberta = [], [], None
        for lugar, texto in pedaco:
            # O que sobrou do lugar cortado vira enunciado; a partir da próxima letra, são alternativas.
            if lugar == "enunciado" or lugar == lugar_do_corte:
                enunciado.append(texto)
            elif lugar == aberta:
                alternativas[-1]["texto"] += "\n" + texto
            else:
                alternativas.append({"texto": texto})
                aberta = lugar
        return "\n".join(enunciado), alternativas

    primeira_parte, primeiras = montar(linhas[:corte], None)
    segunda_parte, segundas = montar(linhas[corte:], linhas[corte][0])
    comum = {"parte": q["parte"], "tipo": q["tipo"], "texto": q["texto"], "materia": q["materia"], "assunto": q["assunto"]}
    usados = {i["numero"] for i in _itens(con, imp) if not i["descartada"]}
    proximo = q["numero"] + 1 if q["numero"] else None
    primeira = {**q, "enunciado": primeira_parte, "alternativas": primeiras}
    if primeira["resposta"] not in questoes.letras_validas(primeira):
        primeira["resposta"] = None
    segunda = {**comum, "numero": proximo, "enunciado": segunda_parte, "alternativas": segundas}
    with gravacao(con):
        _guardar_para_desfazer(con, imp)
        con.execute(
            "UPDATE importacao_questao SET dados = ?, confirmada = 0 WHERE id = ?",
            (_json(questoes.normalizar(primeira)), item),
        )
        nova = con.execute(
            "INSERT INTO importacao_questao (importacao, ordem, dados, origem) VALUES (?, 0, ?, ?)",
            (imp, _json(questoes.normalizar(segunda)), _json(q["origem"])),
        ).lastrowid
        ids = [i["id"] for i in _itens(con, imp) if i["id"] != nova]
        ids.insert(ids.index(item) + 1, nova)
        _reordenar(con, ids)
        _tocar(con, imp)
    return {**abrir(con, imp), "nova": nova, "numero_repetido": proximo in usados}


# Texto associado


def ligar_texto(con, imp, texto, conteudo, imagens, de, ate):
    """Liga um texto às questões de um intervalo, como 1 a 5. Fora dele, o texto é desligado."""
    _obter(con, imp)
    conteudo, imagens = limpar(conteudo), questoes._imagens(imagens)
    if not conteudo and not imagens:
        raise ErroDeUso("O texto está vazio.", fazer="Digite o texto ou insira uma imagem.", codigo="texto")
    if not (isinstance(de, int) and isinstance(ate, int) and 0 < de <= ate):
        raise ErroDeUso("O intervalo não é válido.", fazer="Use o número menor primeiro, como 1 a 5.", codigo="texto")
    itens = _itens(con, imp)
    dentro = [i for i in itens if i["numero"] and de <= i["numero"] <= ate and not i["descartada"]]
    if not dentro:
        raise ErroDeUso(f"Não há questões de {de} a {ate}.", fazer="Confira os números.", codigo="texto")
    with gravacao(con):
        if texto:
            guardar_texto(con, imp, texto, conteudo, imagens)
        else:
            texto = con.execute(
                "INSERT INTO importacao_texto (importacao, conteudo, imagens) VALUES (?, ?, ?)",
                (imp, conteudo, _json(imagens)),
            ).lastrowid
        ids = {i["id"] for i in dentro}
        for i in itens:
            if i["id"] in ids or i["texto"] == texto:
                i["texto"] = texto if i["id"] in ids else None
                con.execute("UPDATE importacao_questao SET dados = ? WHERE id = ?", (_dados(i), i["id"]))
        _tocar(con, imp)
    return {**abrir(con, imp), "texto": texto}


def ligar_texto_a_uma(con, imp, item, conteudo, imagens):
    """Texto de uma questão só, para a questão própria, que não tem número."""
    i = _item(con, imp, item)
    with gravacao(con):
        i["texto"] = con.execute(
            "INSERT INTO importacao_texto (importacao, conteudo, imagens) VALUES (?, ?, ?)",
            (imp, limpar(conteudo), _json(questoes._imagens(imagens))),
        ).lastrowid
        con.execute("UPDATE importacao_questao SET dados = ? WHERE id = ?", (_dados(i), item))
        _tocar(con, imp)
    return {**abrir(con, imp), "texto": i["texto"]}


def guardar_texto(con, imp, texto, conteudo, imagens):
    """Corrigir em uma corrige em todas: o registro é um só."""
    with gravacao(con):
        mudou = con.execute(
            "UPDATE importacao_texto SET conteudo = ?, imagens = ? WHERE id = ? AND importacao = ?",
            (limpar(conteudo), _json(questoes._imagens(imagens)), texto, imp),
        ).rowcount
        if not mudou:
            raise NaoEncontrado("Este texto")
        _tocar(con, imp)


# Gabarito do rascunho


def comparar_gabarito(con, imp, texto):
    """O que o gabarito mudaria no rascunho, sem gravar."""
    return _cruzar_gabarito(con, imp, texto)[0]


def aplicar_gabarito(con, imp, texto, situacao_do_gabarito):
    if situacao_do_gabarito not in gabarito.SITUACOES:
        raise ErroDeUso("Diga se o gabarito é preliminar ou definitivo.", codigo="gabarito")
    resultado, mudadas = _cruzar_gabarito(con, imp, texto)
    if not resultado["aplicadas"]:
        raise ErroDeUso(
            "Nenhuma resposta do texto corresponde a uma questão.",
            preservado="As respostas do rascunho continuam como estavam.",
            fazer="Confira o texto e tente de novo.",
            codigo="gabarito",
        )
    with gravacao(con):
        _guardar_para_desfazer(con, imp)
        con.executemany(
            "UPDATE importacao_questao SET dados = ?, confirmada = ? WHERE id = ?",
            # Resposta que não existe na questão volta a ser dúvida, mesmo que estivesse confirmada.
            [(_dados(i), int(i["confirmada"] and _serve(i)), i["id"]) for i in mudadas],
        )
        con.execute("UPDATE importacao SET gabarito = ? WHERE id = ?", (situacao_do_gabarito, imp))
        _tocar(con, imp)
    return {"comparacao": resultado, **abrir(con, imp)}


def _serve(i):
    return i["situacao"] == "anulada" or i["resposta"] in questoes.letras_validas(i)


def _cruzar_gabarito(con, imp, texto):
    _obter(con, imp)
    itens = {i["id"]: i for i in _itens(con, imp) if not i["descartada"]}
    cruzado = gabarito.cruzar(texto, [(i["id"], i["numero"], i["tipo"]) for i in itens.values()])
    ligadas = cruzado.pop("ligadas")
    mudancas, mudadas = [], []
    for quem, letra in ligadas.items():
        i = itens[quem]
        resposta, nova_situacao = gabarito.com_resposta(i, letra)
        if (resposta, nova_situacao) == (i["resposta"], i["situacao"]):
            continue
        antes = gabarito.ANULADA if i["situacao"] == "anulada" else i["resposta"]
        i["resposta"], i["situacao"] = resposta, nova_situacao
        mudadas.append(i)
        mudancas.append({"numero": i["numero"], "antes": antes, "depois": letra, "tipo": i["tipo"]})
    nao_servem = [
        {"numero": itens[q]["numero"], "resposta": letra}
        for q, letra in ligadas.items()
        if letra != gabarito.ANULADA and letra not in questoes.letras_validas(itens[q])
    ]
    return {**cruzado, "aplicadas": len(ligadas), "nao_servem": nao_servem, "mudancas": mudancas}, mudadas


# Repetidas


def procurar_repetidas(con, imp):
    """Questões do rascunho que já existem no programa, com o que há de diferente."""
    linha = _obter(con, imp)
    itens = [i for i in _itens(con, imp) if not i["descartada"] and not questoes.faltas(i, False)]
    textos = {r["id"]: r for r in con.execute("SELECT * FROM importacao_texto WHERE importacao = ?", (imp,))}
    saida, usadas = [], set()
    for i in itens:
        candidatas = [
            r[0]
            for r in con.execute("SELECT codigo FROM questao WHERE impressao = ? ORDER BY codigo", (questoes.impressao_de(i),))
            if r[0] not in usadas
        ]
        # A que já está na prova que está sendo completada não serve: seria a mesma duas vezes.
        if linha["destino"]:
            na_prova = {r[0] for r in con.execute("SELECT questao FROM questao_prova WHERE prova = ?", (linha["destino"],))}
            candidatas = [c for c in candidatas if c not in na_prova]
        if not candidatas:
            continue
        existentes = questoes.carregar_varias(con, candidatas[:20])
        existente = min(existentes, key=lambda q: len(_diferencas(i, q, textos)))
        usadas.add(existente["codigo"])
        diferencas = _diferencas(i, existente, textos)
        guardada = json.loads(i["repetida"]) if i["repetida"] else {}
        # A mesma questão é proposta para reaproveitar. Com diferença, só se o usuário decidir.
        decisao = guardada["decisao"] if guardada.get("codigo") == existente["codigo"] else ("separada" if diferencas else "usar")
        if decisao == "usar_resposta_nova" and "resposta" not in diferencas:
            decisao = "usar"
        saida.append(
            {
                "id": i["id"],
                "numero": i["numero"],
                "enunciado": i["enunciado"][:300],
                "codigo": existente["codigo"],
                "provas": [f"{p['nome']} ({p['orgao']}, {p['ano']})" for p in existente["provas"]],
                "diferencas": diferencas,
                "resposta_atual": _por_extenso(existente),
                "resposta_nova": _por_extenso(i),
                "respostas": con.execute("SELECT count(*) FROM resposta WHERE questao = ?", (existente["codigo"],)).fetchone()[0],
                "decisao": decisao,
            }
        )
    return saida


def _por_extenso(q):
    if q["situacao"] == "anulada":
        return "anulada"
    if not q["resposta"]:
        return "sem gabarito"
    return {"C": "Certo", "E": "Errado"}[q["resposta"]] if q["tipo"] == "certo_errado" else q["resposta"]


def _sem_espaco(texto):
    return re.sub(r"\s+", "", sem_marcas(texto or "")).casefold()


def _diferencas(i, existente, textos):
    """O que muda entre as duas, além do enunciado e das alternativas, que são iguais."""
    lista = []
    novo_tem = i["situacao"] == "anulada" or i["resposta"]
    atual_tem = existente["situacao"] == "anulada" or existente["resposta"]
    if novo_tem and atual_tem and _por_extenso(i) != _por_extenso(existente):
        lista.append("resposta")
    texto_novo = textos[i["texto"]]["conteudo"] if i["texto"] in textos else ""
    texto_atual = existente["texto"]["conteudo"] if existente["texto"] else ""
    if _sem_espaco(texto_novo) != _sem_espaco(texto_atual):
        lista.append("texto")
    figuras = lambda q: [x["arquivo"] for x in q["imagens"]] + [x["arquivo"] for a in q["alternativas"] for x in a["imagens"]]  # noqa: E731
    if figuras(i) != figuras(existente):
        lista.append("imagens")
    return lista


DECISOES = ("usar", "usar_resposta_nova", "separada")


def decidir_repetida(con, imp, item, codigo, decisao):
    _obter(con, imp)
    if decisao not in DECISOES:
        raise ErroDeUso("Esta escolha não existe.", codigo="repetida")
    with gravacao(con):
        con.execute(
            "UPDATE importacao_questao SET repetida = ? WHERE id = ? AND importacao = ?",
            (_json({"codigo": codigo, "decisao": decisao}), item, imp),
        )


# Gravação


def _caminho_do_item(i):
    """Matéria e assuntos da questão, do mais alto ao mais baixo."""
    if not i["materia"]:
        return []
    return [i["materia"], *[p.strip() for p in re.split(r"[>›]", i["assunto"]) if p.strip()]]


def _nos_novos(con, itens):
    """Matérias e assuntos que serão criados, na ordem em que aparecem."""
    novos, vistos = [], set()
    for i in itens:
        pai, existe = None, True
        caminho = _caminho_do_item(i)
        for fundo, nome in enumerate(caminho, 1):
            lugar = tuple(chave(p) for p in caminho[:fundo])
            if existe:
                achado = con.execute("SELECT id FROM no WHERE pai IS ? AND chave = ?", (pai, lugar[-1])).fetchone()
                existe, pai = bool(achado), achado[0] if achado else None
            if not existe and lugar not in vistos:
                vistos.add(lugar)
                novos.append(" › ".join(caminho[:fundo]))
    return novos


def resumo(con, imp):
    """Resumo final, antes de gravar. Questões deixadas em branco na digitação são ignoradas."""
    linha = _obter(con, imp)
    if linha["caminho"] != "planilha":
        with gravacao(con):
            for i in _itens(con, imp):
                if _em_branco(i):
                    con.execute("DELETE FROM importacao_questao WHERE id = ?", (i["id"],))
    itens = _itens(con, imp)
    no_destino = _numeros_no_destino(con, linha)
    julgadas = julgar(itens, linha["caminho"] != "propria", no_destino)
    escolhidas = [i for i in itens if not i["descartada"]]
    repetidas = procurar_repetidas(con, imp)
    reaproveitadas = sum(r["decisao"] != "separada" for r in repetidas)
    usados = {i["texto"] for i in escolhidas}
    de = lambda s: [  # noqa: E731
        {"id": i["id"], "numero": i["numero"], "motivos": julgadas[i["id"]]["motivos"]}
        for i in escolhidas if julgadas[i["id"]]["situacao"] == s
    ]  # fmt: skip
    return {
        "total": len(escolhidas),
        "novas": len(escolhidas) - reaproveitadas,
        "reaproveitadas": reaproveitadas,
        "confirmadas": sum(i["confirmada"] for i in escolhidas),
        "descartadas": len(itens) - len(escolhidas),
        "anuladas": sum(i["situacao"] == "anulada" for i in escolhidas),
        "sem_resposta": sum(i["situacao"] == "valida" and i["tipo"] != "discursiva" and not i["resposta"] for i in escolhidas),
        "com_resposta": sum(bool(i["resposta"]) or i["situacao"] == "anulada" for i in escolhidas),
        "incompletas": de("incompleta"),
        "com_duvida": de("duvida"),
        "faltando": numeros_faltando(itens, no_destino) if linha["caminho"] != "propria" else [],
        "linhas_com_erro": len(json.loads(linha["erros"])),
        "textos_soltos": con.execute("SELECT count(*) FROM importacao_texto WHERE importacao = ?", (imp,)).fetchone()[0]
        - len([t for t in usados if t]),
        "nos_novos": _nos_novos(con, escolhidas),
        "repetidas": repetidas,
        "gabarito": linha["gabarito"],
        "parecida": parecida(con, imp),
    }


def gravar(con, imp, situacao_do_gabarito=None):
    """Cria a prova e as questões. Se algo falhar no meio, nada é gravado e o rascunho continua."""
    linha = _obter(con, imp)
    propria = linha["caminho"] == "propria"
    itens = [i for i in _itens(con, imp) if not i["descartada"] and not (linha["caminho"] != "planilha" and _em_branco(i))]
    if not itens:
        raise ErroDeUso("Não há nenhuma questão para gravar.", preservado="O rascunho continua guardado.", codigo="vazia")
    julgadas = julgar(itens, not propria)
    for i in itens:
        if julgadas[i["id"]]["situacao"] == "incompleta":
            raise ErroDeUso(
                f"A questão {i['numero'] or ''} está incompleta. ".replace("  ", " ") + " ".join(julgadas[i["id"]]["motivos"]),
                preservado="O rascunho continua guardado.",
                fazer="Complete ou descarte a questão.",
                codigo="incompleta",
                item=i["id"],
            )
    tem_resposta = any(i["resposta"] or i["situacao"] == "anulada" for i in itens)
    tipo_do_gabarito = (situacao_do_gabarito or linha["gabarito"]) if tem_resposta else "sem"
    if tipo_do_gabarito not in ("sem", *gabarito.SITUACOES) or (tem_resposta and tipo_do_gabarito == "sem"):
        tipo_do_gabarito = "preliminar"
    decisoes = {r["id"]: r for r in procurar_repetidas(con, imp)}
    with gravacao(con):
        prova = None
        if not propria:
            prova = linha["destino"] or provas.criar(con, json.loads(linha["dados"]), tipo_do_gabarito)
            if provas.obter(con, prova)["excluida_em"]:
                raise ErroDeUso(
                    "A prova que está sendo completada foi para a lixeira.",
                    preservado="O rascunho continua guardado.",
                    fazer="Restaure a prova e grave de novo.",
                    codigo="lixeira",
                )
        textos, novas, reaproveitadas = {}, [], []
        mudaram = 0
        ligacoes = []
        for i in itens:
            no = None
            for nome in _caminho_do_item(i):
                no, _ = arvore.garantir(con, no, nome)
            decisao = decisoes.get(i["id"])
            if decisao and decisao["decisao"] != "separada":
                codigo = decisao["codigo"]
                mudaram += _reaproveitar(con, codigo, i, no, decisao["decisao"] == "usar_resposta_nova")
                reaproveitadas.append(codigo)
            else:
                codigo = questoes.criar(con, i, "propria" if propria else "prova", _gravar_texto(con, imp, i["texto"], textos), no)
                novas.append(codigo)
            ligacoes.append((i, codigo))
        if prova:
            _ligar_na_prova(con, prova, ligacoes)
            if linha["destino"] and tipo_do_gabarito != "sem":
                con.execute("UPDATE prova SET gabarito = ? WHERE id = ? AND gabarito = 'sem'", (tipo_do_gabarito, prova))
            if linha["original"]:
                original = json.loads(linha["original"])
                con.execute(
                    "INSERT INTO prova_arquivo (prova, papel, nome, arquivo, tamanho) VALUES (?, 'planilha', ?, ?, ?)",
                    (prova, original["nome"], original["arquivo"], original["tamanho"]),
                )
            # Os PDFs da prova e do gabarito ficam com a prova (importar.md, Gravação).
            ja_guardados = {r[0] for r in con.execute("SELECT arquivo FROM prova_arquivo WHERE prova = ?", (prova,))}
            for a in json.loads(linha["arquivos"]):
                if a["arquivo"] not in ja_guardados:
                    nome = f"{a['nome']} ({a['versao']})" if a.get("versao") else a["nome"]
                    con.execute(
                        "INSERT INTO prova_arquivo (prova, papel, nome, arquivo, tamanho) VALUES (?, ?, ?, ?, ?)",
                        (prova, a["papel"], nome, a["arquivo"], a["tamanho"]),
                    )
            referencias.refazer_da_prova(con, prova)
        con.execute("DELETE FROM importacao WHERE id = ?", (imp,))
    return {
        "prova": prova,
        "criadas": len(novas),
        "reaproveitadas": len(reaproveitadas),
        "respostas_alteradas": mudaram,
        "codigos": novas + reaproveitadas,
        "sem_materia": con.execute(
            "SELECT count(*) FROM questao_prova qp CROSS JOIN questao q ON qp.questao = q.codigo WHERE qp.prova = ? AND q.no IS NULL",
            (prova,),
        ).fetchone()[0] if prova else sum(not i["materia"] for i in itens),
    }  # fmt: skip


def _gravar_texto(con, imp, texto, prontos):
    if not texto:
        return None
    if texto not in prontos:
        r = con.execute("SELECT * FROM importacao_texto WHERE id = ? AND importacao = ?", (texto, imp)).fetchone()
        prontos[texto] = questoes.criar_texto(con, r["conteudo"], json.loads(r["imagens"])) if r else None
    return prontos[texto]


def _reaproveitar(con, codigo, i, no, trocar_resposta):
    """Usa a questão que já existe. Histórico, anotação e classificação continuam os dela."""
    atual = con.execute("SELECT resposta, situacao, no FROM questao WHERE codigo = ?", (codigo,)).fetchone()
    if no and atual["no"] is None:
        con.execute("UPDATE questao SET no = ? WHERE codigo = ?", (no, codigo))
    sem_gabarito = atual["resposta"] is None and atual["situacao"] == "valida"
    if (trocar_resposta or sem_gabarito) and (i["resposta"] or i["situacao"] == "anulada"):
        con.execute(
            "UPDATE questao SET resposta = COALESCE(?, resposta), situacao = ? WHERE codigo = ?",
            (i["resposta"], i["situacao"], codigo),
        )
        return sum(respostas.recalcular(con, [codigo]).values())
    return 0


def _ligar_na_prova(con, prova, ligacoes):
    """Põe as questões na prova. Ao completar, cada uma entra no lugar pelo número."""
    ordem = [
        [r["questao"], r["parte"], r["numero"]]
        for r in con.execute("SELECT questao, parte, numero FROM questao_prova WHERE prova = ? ORDER BY ordem", (prova,))
    ]
    completando = bool(ordem)
    for i, codigo in ligacoes:
        parte = questoes.parte_com_nome(con, prova, i["parte"])
        onde = len(ordem)
        if completando:
            onde = next((k for k, (_, p, n) in enumerate(ordem) if p == parte and n > i["numero"]), None)
            if onde is None:
                da_parte = [k for k, (_, p, _) in enumerate(ordem) if p == parte]
                onde = da_parte[-1] + 1 if da_parte else len(ordem)
        ordem.insert(onde, [codigo, parte, i["numero"]])
        con.execute(
            "INSERT INTO questao_prova (prova, questao, parte, numero, ordem) VALUES (?, ?, ?, ?, 0)",
            (prova, codigo, parte, i["numero"]),
        )
    con.executemany(
        "UPDATE questao_prova SET ordem = ? WHERE prova = ? AND questao = ?",
        [(n, prova, codigo) for n, (codigo, _, _) in enumerate(ordem, 1)],
    )
