"""COPEVE-UFAL (Núcleo Executivo de Processos Seletivos da Universidade Federal de Alagoas).

O site lista todas as seleções numa página. A página de cada uma tem os documentos, com a data de
publicação: as provas ("Prova - 29. Agente Comunitário de Saúde - Tipo 1"), uma por tipo, e os
"Gabaritos Definitivos" por grupo de cargos. Cada página do gabarito é de um cargo ("CARGO: 29.
AGENTE COMUNITÁRIO DE SAÚDE", ou vários: "PROFESSOR DE: 19. ARTES / 20. CIÊNCIAS / ..."), com uma
coluna por tipo de prova; "NULA" é questão anulada. Só se usa o tipo 1: os outros são as mesmas
questões em outra ordem.

A prova: "QUESTÃO 01 ____" em negrito, alternativas "A)" a "E)", a capa e as instruções antes da
primeira questão. Muitas vêm "impressas em faixas" (Microsoft Print to PDF): pdf.ler junta os pedaços.
Ficam de fora a parte dissertativa e as folhas de rascunho do fim.

Ficam de fora as seleções que não são concurso: exames de seleção do IFAL (ensino médio técnico),
processos seletivos de cursos, professores substitutos e temporários. Não há robots.txt (verificado
em 21/12/2026). Ver PLANO-MAIS-QUESTOES.md.
"""

import html
import json
import re
import shutil
import urllib.error
import urllib.parse
from pathlib import Path

from programa.fontes import fgv, rede, ufpr
from programa.regras import pdf

SITE = "https://copeve.ufal.br/"
TODOS = SITE + "index.php?opcao=todosConcursos"
PAGINA = SITE + "index.php?opcao=concurso&idConcurso={}"
BANCA = "COPEVE-UFAL"
PASTA = "copeve"

_NAO_E_CONCURSO = re.compile(
    r"exame\s+de\s+sele|processo\s+seletivo|seletiv|substitut|tempor[áa]ri|\bpss\b|vestibular|resid[êe]ncia|"
    r"transfer[êe]ncia|reop[çc]|licenciatura|especializa|mestrado|doutorado|captv|crian[çc]as|ingresso|sisu|"
    r"aluno|bolsa|monitor|curso\s+de|conselh\w*\s+tutelar",
    re.I,
)
_PROVA = re.compile(r"^\s*prova\b", re.I)
# "Prova Prática", "Prova de Títulos"... logo depois de "Prova"; no resto do título o cargo pode ter
# essas palavras ("Educação Física", "Recursos Pesqueiros").
_NAO_OBJETIVA = re.compile(r"^\s*prova\s+(de\s+)?(pr[áa]tic|t[íi]tulo|discursiv|dissertativ|did[áa]tic|desempenho|reda[çc]|aptid|"
                           r"escrita(?!.*objetiv)|f[íi]sic)|resultado|passo\s+a\s+passo|convoca|gabarito|interposi", re.I)  # fmt: skip
_OUTRO_TIPO = re.compile(r"\btipo\s*0?([2-9])\b", re.I)
_GABARITO_DEFINITIVO = re.compile(r"gabarit\w*\s+definitiv", re.I)
# "Cargos com Prova Prática" é o grupo de cargos, e o gabarito é o da prova objetiva deles.
_NAO_E_GABARITO = re.compile(r"recurso|resultado|preliminar|discursiv|dissertativ|passo|nota\s+t[ée]cnica", re.I)


def e_concurso(nome):
    return not _NAO_E_CONCURSO.search(nome or "")


def e_prova_objetiva(titulo):
    """A prova objetiva do tipo 1 (ou a que não diz o tipo), pelo título do link."""
    return bool(_PROVA.match(titulo)) and not _NAO_OBJETIVA.search(titulo) and not _OUTRO_TIPO.search(titulo)


def e_gabarito_definitivo(titulo):
    return bool(_GABARITO_DEFINITIVO.search(titulo)) and not _NAO_E_GABARITO.search(titulo)


def _limpo(texto):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto))).strip()


def ler_lista(texto):
    """[(id, nome)] das seleções da página com todas elas."""
    vistos, saida = set(), []
    for codigo, nome in re.findall(r'<a[^>]+idConcurso=(\d+)[^>]*>(.*?)</a>', texto, re.S | re.I):
        nome = _limpo(nome)
        if codigo not in vistos and nome:
            vistos.add(codigo)
            saida.append((codigo, nome))
    return saida


def ler_pagina(texto, url):
    """{"provas": [{"url", "titulo", "data"}], "gabaritos": [{"url", "titulo", "data"}]} da página de uma
    seleção. Só a prova objetiva do tipo 1 (ou a que não diz o tipo) e os gabaritos definitivos."""
    provas, gabaritos, vistos = [], [], set()
    for linha in re.findall(r"<tr[^>]*>(.*?)</tr>", texto, re.S | re.I):
        data = re.search(r"(\d{2})/(\d{2})/(\d{4})", _limpo(linha))
        for link, titulo in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', linha, re.S | re.I):
            titulo = _limpo(titulo)
            endereco = urllib.parse.urljoin(url, html.unescape(link).strip())
            if not endereco.lower().endswith(".pdf") or endereco in vistos:
                continue
            entrada = {"url": endereco, "titulo": titulo, "data": f"{data[3]}-{data[2]}-{data[1]}" if data else None}
            if e_prova_objetiva(titulo):
                provas.append(entrada)
            elif e_gabarito_definitivo(titulo):
                gabaritos.append(entrada)
            else:
                continue
            vistos.add(endereco)
    return {"provas": provas, "gabaritos": gabaritos}


def _nome_local(url):
    nome = urllib.parse.unquote(urllib.parse.urlsplit(url).path).rstrip("/").split("/")[-1]
    return re.sub(r"[^\w.-]+", "_", nome) or "arquivo.pdf"


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa as provas objetivas (tipo 1) e os gabaritos definitivos. Pode ser interrompido e retomado."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    selecoes = ler_lista(rede.baixar(TODOS).decode("utf8", "replace"))
    avisar(f"COPEVE-UFAL: {len(selecoes)} seleções na lista")
    if so:
        selecoes = selecoes[:so]
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0, "nao_concurso": 0}
    for n, (codigo, nome) in enumerate(selecoes, 1):
        if not e_concurso(nome):
            totais["nao_concurso"] += 1
            continue
        url = PAGINA.format(codigo)
        try:
            achados = ler_pagina(rede.baixar(url).decode("utf8", "replace"), url)
        except urllib.error.HTTPError as erro:
            avisar(f"[{n}/{len(selecoes)}] {nome}: a página não abriu ({erro.code})")
            totais["falhas"] += 1
            continue
        if not achados["provas"]:
            continue  # sem prova publicada: nem guarda a ficha
        dados = {"slug": codigo, "codigo": codigo, "nome": nome, "url": url, "banca": BANCA, "provas": [], "gabaritos": [], "fora": []}
        for tipo, lista in (("provas", achados["provas"]), ("gabaritos", achados["gabaritos"])):
            for item in lista:
                destino = pasta / "pdf" / codigo / ("gabaritos" if tipo == "gabaritos" else "") / _nome_local(item["url"])
                entrada = {**item, "arquivo": str(destino.relative_to(pasta)), "baixado": destino.is_file()}
                if com_pdf:
                    try:
                        entrada["baixado"] = fgv._baixar_arquivo(item["url"], destino)
                    except OSError as erro:
                        dados["fora"].append({"url": item["url"], "motivo": f"não deu para guardar: {erro.strerror or erro}"})
                    totais["falhas"] += not entrada["baixado"]
                dados[tipo].append(entrada)
        (pasta / "concursos" / f"{codigo}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf8")
        totais["concursos"] += 1
        totais["com_provas"] += 1
        totais["provas"] += sum(p["baixado"] for p in dados["provas"])
        totais["gabaritos"] += sum(g["baixado"] for g in dados["gabaritos"])
        avisar(f"[{n}/{len(selecoes)}] {nome}: {len(dados['provas'])} provas, {len(dados['gabaritos'])} gabaritos")
    return totais


# Cargos: o número de cada um, no título da prova e no gabarito

def numeros_do_cargo(texto):
    """Os números de cargo de um título: "29. Agente" -> [29]; "Cargos 19 A 27" -> [19, ..., 27];
    "19. ARTES / 20. CIÊNCIAS" -> [19, 20]."""
    numeros = []
    for inicio, fim in re.findall(r"\b(\d{1,3})\s+(?:a|ao|at[ée])\s+(\d{1,3})\b", texto, re.I):
        if int(inicio) < int(fim) <= int(inicio) + 60:
            numeros += range(int(inicio), int(fim) + 1)
    numeros += [int(n) for n in re.findall(r"(?<![\d/])(\d{1,3})\.\s*(?=[^\W\d_])", texto)]
    return sorted(set(numeros))


def cargo_do_titulo(titulo):
    """ "Prova - 29. Agente Comunitário De Saúde - Tipo 1" -> "Agente Comunitário de Saúde"."""
    meio = re.sub(r"^\s*prova\s*[-–]?\s*", "", titulo, flags=re.I)
    meio = re.sub(r"\s*[-–]?\s*tipo\s*\d+\s*$", "", meio, flags=re.I)
    meio = re.sub(r"^(?:cargos?\s+)?\d{1,3}\s+(?:a|ao|at[ée])\s+\d{1,3}\s*[-–]\s*", "", meio, flags=re.I)
    meio = re.sub(r"^\d{1,3}\.\s*", "", meio).strip(" -–")
    meio = re.sub(r"\s*/\s+(?:[áa]rea\s*:\s*)?", " - ", meio, flags=re.I)  # "Médico/ área: Ortopedia" -> "Médico - Ortopedia"
    if not meio:
        return ""
    if meio == meio.upper():
        return ufpr.nome_proprio(meio)
    # O site põe maiúscula em toda palavra ("Analista De Nuvens"): as pequenas voltam a ser minúsculas.
    return " ".join(w.lower() if k and w.lower() in ufpr._PEQUENAS else w for k, w in enumerate(meio.split(" ")))


# Gabaritos

_RESPOSTA = re.compile(r"[A-E]\*?|NULA|ANULADA|\*|#|X", re.I)  # "D*": a resposta mudou depois dos recursos
_TIPO = re.compile(r"^\s*tipo\s*0?(\d)\s*$", re.I)
_CARGO = re.compile(r"^\s*(?:cargos?|professor(?:es)?\s+de)\s*:?", re.I)


def _linhas_do_gabarito(pagina):
    """[(x0, y0, x1, y1, texto)] das linhas da página. Nos PDFs impressos em faixas, os pedaços da mesma
    linha, que se encostam ou se cobrem, viram um só (a letra repetida na emenda sai)."""
    pedacos = []
    for bloco in pagina.get_text("rawdict")["blocks"]:
        for linha in bloco.get("lines", []):
            letras = [c for s in linha["spans"] for c in s["chars"]]
            if any(c["c"].strip() for c in letras):  # linha só de espaço fica de fora
                pedacos.append([letras[0]["bbox"][0], linha["bbox"][1], letras[-1]["bbox"][2], linha["bbox"][3], letras])
    pedacos.sort(key=lambda p: (round((p[1] + p[3]) / 2 / 3), p[0]))
    linhas = []
    for p in pedacos:
        ultima = linhas[-1] if linhas else None
        mesma = (ultima and abs((ultima[1] + ultima[3]) / 2 - (p[1] + p[3]) / 2) < 2.5
                 and p[0] > ultima[0] and -max(8, 0.9 * (p[3] - p[1])) < p[0] - ultima[2] < 1.5)  # encosta ou cobre um pouco: a emenda
        if mesma:
            novas = [c for c in p[4] if c["bbox"][0] >= ultima[2] - 0.5 * (c["bbox"][2] - c["bbox"][0])]
            ultima[4] += novas
            ultima[2] = max(ultima[2], p[2])
        else:
            linhas.append(p)
    saida = []
    for x0, y0, x1, y1, letras in linhas:
        texto = "".join(c["c"] for c in letras)
        # As palavras, com a posição de cada uma (a coluna da tabela é dada pela posição)
        for palavra in re.finditer(r"\S+", texto):
            saida.append((letras[palavra.start()]["bbox"][0], y0, letras[palavra.end() - 1]["bbox"][2], y1, palavra[0]))
    return saida


def ler_gabarito(caminho):
    """[{"numeros": [cargos], "cargo": texto, "tipos": {tipo: {questão: letra ou None}}}], uma por página."""
    import pymupdf

    saida = []
    with pymupdf.open(caminho) as documento:
        for pagina in documento:
            palavras = _linhas_do_gabarito(pagina)
            filas = {}
            for x0, y0, x1, y1, texto in palavras:
                filas.setdefault(round((y0 + y1) / 2 / 4), []).append((x0, x1, texto))
            ordem = sorted(filas)
            linhas = [" ".join(t for _, _, t in sorted(filas[k])) for k in ordem]
            tipos, topo = [], None  # (tipo, meio da palavra) de cada "TIPO n", e a fila deles
            for k in ordem:
                fila = sorted(filas[k])
                achados = [(int(fila[n + 1][2]), (fila[n][0] + fila[n + 1][1]) / 2) for n in range(len(fila) - 1)
                           if re.fullmatch(r"tipo", fila[n][2], re.I) and re.fullmatch(r"0?\d", fila[n + 1][2])]  # fmt: skip
                if achados and topo is None:
                    tipos, topo = achados, k
            comeco = next((n for n, l in enumerate(linhas) if _CARGO.match(l)), None)
            if comeco is None:
                continue
            fim = ordem.index(topo) if topo is not None else len(linhas)
            cargo = " ".join(l for l in linhas[comeco:max(fim, comeco + 1)] if not re.search(r"quest[ãa]o|gabarito", l, re.I))
            numeros = numeros_do_cargo(cargo)
            if not numeros:
                continue
            respostas = {}
            for k in ordem:
                if topo is not None and k <= topo:
                    continue
                fila = sorted(filas[k])
                n = 0
                while n < len(fila) - 1:
                    (x0, _, numero), (_, _, resposta) = fila[n], fila[n + 1]
                    if re.fullmatch(r"\d{1,3}", numero) and _RESPOSTA.fullmatch(resposta):
                        tipo = min(tipos, key=lambda t: abs(t[1] - x0))[0] if tipos else 1
                        letra = resposta[0].upper() if re.fullmatch(r"[A-E]\*?", resposta, re.I) else None
                        respostas.setdefault(tipo, {})[int(numero)] = letra
                        n += 2
                    else:
                        n += 1
            if respostas:
                saida.append({"numeros": numeros, "cargo": re.sub(r"\s+", " ", cargo).strip(), "tipos": respostas})
    return saida


def gabarito_da_prova(numeros, gabaritos, tipo=1):
    """As respostas do tipo para os cargos da prova. Se a prova é de vários cargos (professores de 19 a
    27), as páginas deles têm de concordar. Sem número (um cargo só no concurso), vale a única página."""
    paginas = [g for g in gabaritos if tipo in g["tipos"]]
    if numeros:
        paginas = [g for g in paginas if set(g["numeros"]) & set(numeros)]
    elif len(paginas) != 1:
        return None
    respostas = [g["tipos"][tipo] for g in paginas]
    if not respostas or any(r != respostas[0] for r in respostas):
        return None
    return respostas[0]


# Leitura da prova

_MARCADOR = re.compile(r"^\s*quest[ãa]o\s+0*(\d{1,3})\s*[_\W]*$", re.I)
_LETRA = re.compile(r"^(\s*)(\*\*)?([A-E])\)(\*\*)?\s?")
_FIM = re.compile(r"^\s*(prova\s+(dissertativa|discursiva)|quest[õo]es\s+(dissertativas|discursivas)|caderno\s+de\s+rascunho|"
                  r"folha\s+de\s+rascunho|gabarito\s+da/?o?\s+candidat|gabarito\s+oficial|r\s*a\s*s\s*c\s*u\s*n\s*h\s*o)\b", re.I)  # fmt: skip
_CAPA_CARGO = re.compile(r"^\s*(\d{1,3})\.\s+(\S.*?)\s*$")


def _ajustar(medidas, capa):
    def ajustar(itens, corpo, leitura):
        primeira = min((i.pagina for i in itens if not i.figura and _MARCADOR.match(i.simples)), default=0)
        for i in itens:
            if not i.figura and i.pagina == 0:
                capa.append(i)
        saida = []
        for item in itens[fgv.onde_comeca(itens, primeira):]:
            if item.figura:
                saida.append(item)
                continue
            s = item.simples.strip()
            if _FIM.match(s):
                break  # parte dissertativa, rascunho e folha de respostas
            altura = medidas[item.pagina][1] if item.pagina < len(medidas) else 842
            if re.fullmatch(r"\d{1,3}", s) and item.y0 > altura * 0.9:
                continue  # número da página
            if re.fullmatch(r"[_\s]*", s):
                continue  # o resto da linha de "QUESTÃO 14 ____", que a emenda das faixas separou
            achado = _MARCADOR.match(s)
            if achado:
                novo = fgv._Resto(item, f"**QUESTÃO {achado[1]}**")
                novo.negrito, novo.tamanho = True, min(item.tamanho, 2 * corpo)
                saida.append(novo)
                continue
            letra = _LETRA.match(item.texto)
            if letra and (letra[2] or not letra[4]):
                resto = item.texto[letra.end():]
                negrito_aberto = letra[2] and not letra[4]  # "**A) toda em negrito**"
                saida.append(fgv._Resto(item, f"({letra[3]}) " + ("**" if negrito_aberto else "") + resto))
                continue
            saida.append(item)
        return saida

    return ajustar


def ler_capa(itens):
    """{"orgao", "cargo", "numero"} da capa: o órgão em letras grandes no alto, o cargo "29. AGENTE"."""
    if not itens:
        return {"orgao": "", "cargo": "", "numero": None}
    maior = max(i.tamanho for i in itens)
    orgao = [i.simples.strip() for i in sorted(itens, key=lambda i: i.y0) if i.tamanho >= max(18, maior - 2) and i.y0 < 200]
    cargo = next((_CAPA_CARGO.match(i.simples) for i in itens if _CAPA_CARGO.match(i.simples) and i.tamanho >= 10
                  and not re.match(r"\s*\d+\.\s+(este|antes|ao|verifique|a\s|o\s|n[ãa]o|preencha|assine|ser[áa]|caso|durante)", i.simples, re.I)), None)  # fmt: skip
    return {"orgao": " ".join(orgao), "cargo": cargo[2] if cargo else "", "numero": int(cargo[1]) if cargo else None}


def ler_prova(caminho, recortar=None):
    """Questões e capa de uma prova da COPEVE-UFAL (o formato de fgv.ler_prova, mais "capa")."""
    import pymupdf

    with pymupdf.open(caminho) as documento:
        medidas = [(p.rect.width, p.rect.height) for p in documento]
    capa = []
    lida = fgv.ler_prova(caminho, recortar, _ajustar(medidas, capa))
    junto = lambda s: s.replace("****", "")  # negrito fechado e aberto de novo: um negrito só
    for q in lida["questoes"]:
        q["enunciado"] = junto(q["enunciado"])
        q["alternativas"] = [junto(a) for a in q["alternativas"]]
    lida["textos"] = {k: (junto(c), i) for k, (c, i) in lida["textos"].items()}
    lida["capa"] = ler_capa(capa)
    return lida


# Preparar: ler cada prova baixada uma vez e guardar o resultado ao lado dos PDFs

LEITOR = 5  # sobe quando a leitura muda, para as provas serem lidas de novo

_SIGLAS = {"universidade federal de alagoas": "UFAL", "instituto federal de alagoas": "IFAL",
           "universidade estadual de ciências da saúde de alagoas": "UNCISAL"}  # fmt: skip


def titulo_e_sigla(orgao):
    nome = ufpr.nome_proprio(orgao)
    sigla = _SIGLAS.get(nome.lower(), "")
    if not sigla and re.match(r"prefeitura|c[âa]mara", nome, re.I) and not re.search(r"alagoas|\bAL\b", nome):
        nome += "/AL"
    return (f"{nome} - {sigla}" if sigla else nome), sigla


def preparar_uma(pasta_banca, concurso, prova, respostas):
    """Lê uma prova e grava lidas/<concurso>/<arquivo>.json (figuras em lidas/imagens)."""
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    lida = ler_prova(pasta_banca / prova["arquivo"], recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)))
    capa = lida["capa"]
    titulo, sigla = titulo_e_sigla(capa["orgao"]) if capa["orgao"] else (concurso["nome"], "")
    ano = int(prova["data"][:4]) if prova.get("data") else None
    if not ano:
        no_nome = re.findall(r"(20\d{2})", concurso["nome"])
        ano = int(no_nome[-1]) if no_nome else None
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": titulo, "sigla": sigla,
        "cargo_pagina": cargo_do_titulo(prova["titulo"]) or ufpr.nome_proprio(capa["cargo"]),
        "orgao_pdf": capa["orgao"], "cargo_pdf": capa["cargo"], "com_texto": lida["com_texto"], "ano": ano,
        "codigo": None, "tipo_da_prova": "1",
        "gabarito": {"tipo": "1", "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None,
        "questoes": lida["questoes"],
        "textos": {str(k): {"conteudo": c, "imagens": i} for k, (c, i) in lida["textos"].items()},
    }  # fmt: skip
    destino = fgv._destino_da_lida(pasta_banca, prova["arquivo"])
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".parcial")
    parcial.write_text(json.dumps(saida, ensure_ascii=False), encoding="utf8")
    parcial.replace(destino)
    return {"questoes": len(lida["questoes"]), "com_gabarito": bool(respostas), "com_texto": lida["com_texto"]}


def _ja_lida(pasta_banca, arquivo):
    destino = fgv._destino_da_lida(pasta_banca, arquivo)
    if not destino.is_file():
        return False
    try:
        with destino.open(encoding="utf8") as f:
            return json.loads(f.read(200).split(', "banca"')[0] + "}").get("versao") == LEITOR
    except ValueError:
        return False


def _trabalho(argumentos):
    pasta_banca, concurso, prova, respostas = argumentos
    try:
        return prova["arquivo"], preparar_uma(pasta_banca, concurso, prova, respostas), None
    except Exception as erro:  # um PDF estragado não para as outras provas
        return prova["arquivo"], None, f"{type(erro).__name__}: {erro}"


def cargo_do_titulo_cru(titulo):
    """O título sem "Prova -" e sem "- Tipo 1", com os números: "29. Agente", "Cargos 19 A 27 - Professores"."""
    meio = re.sub(r"^\s*prova\s*[-–]?\s*", "", titulo, flags=re.I)
    return re.sub(r"\s*[-–]?\s*tipo\s*\d+\s*$", "", meio, flags=re.I)


def preparar(pasta, avisar=print, processos=4):
    """Lê todas as provas baixadas que ainda não foram lidas por esta versão do leitor."""
    from concurrent.futures import ProcessPoolExecutor

    pasta_banca = Path(pasta) / PASTA
    trabalhos, sem_gabarito = [], 0
    for ficha in sorted((pasta_banca / "concursos").glob("*.json")):
        concurso = json.loads(ficha.read_text(encoding="utf8"))
        if not e_concurso(concurso.get("nome", "")):
            antigas = pasta_banca / "lidas" / concurso.get("slug", "-")
            if concurso.get("slug") and antigas.is_dir():
                shutil.rmtree(antigas)  # lido antes de a regra mudar: não pode chegar aos dados
            continue
        pendentes = [p for p in concurso["provas"] if p.get("baixado") and not _ja_lida(pasta_banca, p["arquivo"])]
        if not pendentes:
            continue
        gabaritos = []
        for g in concurso["gabaritos"]:
            if g.get("baixado"):
                try:
                    gabaritos += ler_gabarito(pasta_banca / g["arquivo"])
                except Exception as erro:  # gabarito estragado: as provas ficam sem resposta
                    avisar(f"   não deu para ler o gabarito {g['arquivo']}: {type(erro).__name__}: {erro}")
        for prova in pendentes:
            respostas = gabarito_da_prova(numeros_do_cargo(cargo_do_titulo_cru(prova["titulo"])), gabaritos)
            sem_gabarito += respostas is None
            trabalhos.append((pasta_banca, concurso, prova, respostas))
    totais = {"provas": 0, "questoes": 0, "com_gabarito": 0, "sem_texto": 0, "erros": 0}
    if not trabalhos:
        return totais
    with ProcessPoolExecutor(processos) as grupo:
        for n, (arquivo, resultado, erro) in enumerate(grupo.map(_trabalho, trabalhos, chunksize=2), 1):
            if erro:
                totais["erros"] += 1
                avisar(f"   não deu para ler {arquivo}: {erro}")
                continue
            totais["provas"] += 1
            totais["questoes"] += resultado["questoes"]
            totais["com_gabarito"] += resultado["com_gabarito"]
            totais["sem_texto"] += not resultado["com_texto"]
            if n % 20 == 0 or n == len(trabalhos):
                avisar(f"[{n}/{len(trabalhos)}] lidas; {totais['questoes']} questões até aqui")
    return totais
