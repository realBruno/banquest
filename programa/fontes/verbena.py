"""Instituto Verbena/UFG (antigo Centro de Seleção da Universidade Federal de Goiás).

A página "Concursos e Seleções Anteriores" (sistemas.institutoverbena.ufg.br/cms/home) lista, por
ano, os concursos e as seleções. Cada concurso tem um site próprio, e nele uma página "Provas e
Gabaritos Finais" com um link por cargo para a prova e outro para o gabarito final.

Ficam de fora processos seletivos, vestibulares, residências, cursos de formação, conselhos
tutelares e as provas discursivas e práticas. Não há robots.txt (22/12/2026). Ver
PLANO-MAIS-QUESTOES.md.
"""

import html
import json
import re
import unicodedata
import urllib.error
import urllib.parse
from pathlib import Path

from programa.fontes import fgv, nucepe, rede, ufpr, ufsc
from programa.regras import pdf

SITE = "https://sistemas.institutoverbena.ufg.br/"
LISTA = SITE + "cms/home"
BANCA = "Instituto Verbena/UFG"
PASTA = "verbena"
ANOS = range(2015, 2027)

_NAO_E_CONCURSO = re.compile(
    r"processo\s+seletivo|\bps\b|sele[çc][ãa]o|vestibular|resid[êe]ncia|transfer[êe]ncia|forma[çc][ãa]o|conselho\s+tutelar|"
    r"sisu|ledoc|ead\b|mudan[çc]as?\s+de\s+grau|portador\s+de\s+diploma|vagas\s+remanescentes|est[áa]gi|bolsista|cepae|"
    r"planejamento\s+e\s+execu|sorteio|trainee|credenciamento|remo[çc][ãa]o",
    re.I,
)


def e_concurso(nome):
    return bool(re.search(r"\bconcurso\b", nome or "", re.I)) and not _NAO_E_CONCURSO.search(nome or "")


def _limpo(texto):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto or ""))).strip()


def _links(texto, base):
    saida = []
    for url, rotulo in re.findall(r'<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        url = html.unescape(url).strip()
        if url.startswith(("javascript:", "#", "mailto:")):
            continue
        saida.append((urllib.parse.urljoin(base, url), _limpo(rotulo)))
    return saida


def ler_lista(texto):
    """[(id, nome)] dos concursos de um ano na página "Concursos e Seleções Anteriores"."""
    k = texto.find('name="id_ps"')
    if k < 0:
        return []
    fim = texto.find("</select>", k)
    opcoes = re.findall(r'<option\s+value="(\d+)"\s*>(.*?)</option>', texto[k:fim], re.S | re.I)
    return [(int(i), _limpo(n)) for i, n in opcoes if e_concurso(_limpo(n))]


def endereco_do_site(texto):
    """O site do concurso, no link "Clique aqui para ir direto ao site"."""
    for url, rotulo in _links(texto, LISTA):
        if re.search(r"direto\s+ao\s+site", rotulo, re.I):
            return url
    return None


def _texto(conteudo):
    """As páginas novas vêm em UTF-8; as antigas, em ISO-8859-1."""
    try:
        return conteudo.decode("utf8")
    except UnicodeDecodeError:
        return conteudo.decode("latin-1")


# Órgão, ano e cargo

_ORGAOS = [
    (r"\bUFCAT\b", "Universidade Federal de Catalão - UFCAT"),
    (r"\bUFDPAR\b", "Universidade Federal do Delta do Parnaíba - UFDPAR"),
    (r"\bUFNT\b", "Universidade Federal do Norte do Tocantins - UFNT"),
    (r"\bUFR\b", "Universidade Federal de Rondonópolis - UFR"),
    (r"\bUFT\b", "Universidade Federal do Tocantins - UFT"),
    (r"\bUFSCAR\b", "Universidade Federal de São Carlos - UFSCAR"),
    (r"\bUFG\b", "Universidade Federal de Goiás - UFG"),
    (r"\bIF\s*GOIANO\b|INSTITUTO\s+FEDERAL\s+GOIANO", "Instituto Federal Goiano"),
    (r"\bIFNMG\b", "Instituto Federal do Norte de Minas Gerais - IFNMG"),
    (r"\bIFS\b|INSTITUTO\s+FEDERAL\s+DE\s+SERGIPE", "Instituto Federal de Sergipe - IFS"),
    (r"\bIFG\b", "Instituto Federal de Goiás - IFG"),
    (r"ASSEMBLEIA\s+LEGISLATIVA\s+DE\s+GOI", "Assembleia Legislativa do Estado de Goiás - ALEGO"),
    (r"MINIST[ÉE]RIO\s+P[ÚU]BLICO\s+DO\s+ESTADO\s+DO\s+ACRE", "Ministério Público do Estado do Acre - MPAC"),
    (r"PODER\s+JUDICI[ÁA]RIO\s+DO\s+ESTADO\s+DO\s+ACRE", "Tribunal de Justiça do Estado do Acre - TJAC"),
    (r"TRIBUNAL\s+DE\s+JUSTI[ÇC]A|\bTJ\s*-?\s*GO\b|PODER\s+JUDICI[ÁA]RIO\s+GO", "Tribunal de Justiça do Estado de Goiás - TJGO"),
    (r"SANEAGO", "Saneamento de Goiás S.A. - SANEAGO"),
    (r"\bCELG\b", "CELG Geração e Transmissão S.A."),
    (r"\bDEMAE\b", "Departamento Municipal de Água e Esgoto de Caldas Novas - DEMAE"),
    (r"GOI[ÁA]S\s*FOMENTO", "Agência de Fomento de Goiás - GOIASFOMENTO"),
    (r"\bJATA[ÍI]\b", "Prefeitura de Jataí"),
]
_FIM_DO_LUGAR = r"(?=\s*[-/–(]|\s+\d{4}|\s+EDUCA[ÇC][ÃA]O\b|\s*$)"


def orgao(nome):
    """"CONCURSO PÚBLICO DA PREFEITURA MUNICIPAL DE INHUMAS - GO" -> "Prefeitura de Inhumas"."""
    nome = re.sub(r"\s+", " ", nome or "").strip()
    grande = nome.upper()
    for padrao, orgao_conhecido in _ORGAOS:
        if re.search(padrao, grande):
            return orgao_conhecido
    camara = re.search(r"C[ÂA]M[ÂA]RA\s+(?:MUNICIPAL\s+)?(?:DE|DA|DO)\s+(.+?)" + _FIM_DO_LUGAR, grande)
    if camara:
        return "Câmara Municipal de " + _lugar(camara[1])
    lugar = None
    for antes in (r"PREFEITURA(?:\s+MUNICIPAL)?", r"MUNIC[ÍI]PIO", r"MUNICIPAL(?:\s+DA\s+CIDADE)?",
                  r"^CONCURSO(?:\s+P[ÚU]BLICO)?"):  # "CONCURSO PÚBLICO CIDADE OCIDENTAL - GO"
        lugar = lugar or re.search(antes + r"\s+(?:(?:DE|DA|DO)\s+)?([A-ZÀ-Ü].+?)" + _FIM_DO_LUGAR, grande)
    return "Prefeitura de " + _lugar(lugar[1]) if lugar else ufpr.nome_proprio(nome)


def _lugar(texto):
    return ufpr.nome_proprio(re.sub(r"\s+", " ", texto).strip(" -/"))


def ano(nome, site, ano_da_lista):
    """O ano do nome ("... - 2015"), senão o do endereço do site (/2020/), senão o da lista."""
    for texto in (nome or "", urllib.parse.urlsplit(site or "").path):
        achado = re.search(r"(?<!\d)(20[12]\d)(?!\d)", texto)
        if achado:
            return int(achado[1])
    return ano_da_lista


# O site de cada concurso: páginas de provas e gabaritos, e nelas os PDFs

_HOSTS = {"sistemas.institutoverbena.ufg.br", "centrodeselecao.ufg.br", "www.vestibular.ufg.br", "www.cs.ufg.br"}
_PAGINA_DE_PROVAS = re.compile(r"gabarit|provas?[-_ ]e[-_ ]", re.I)
_PAGINA_QUE_NAO = re.compile(
    r"prelimin|curso[-_ %0-9]*(?:de[-_ ])?forma[çc]?|formacao|discursiv|esperad|\bitens\b|itens[-_]|crit[ée]rio|espelho|"
    r"resultado|recurso|t[íi]tulo|pr[áa]tic|reda[çc][ãa]o|respost|print=1|tmpl=component",
    re.I,
)
_PROVA_QUE_NAO = re.compile(r"gabarit|discursiv|reda[çc]|pr[áa]tic|espelho|respost|curso[-_ ]?(?:de[-_ ])?forma|formacao|t[íi]tulo|"
                            r"resultado|recurso|cronograma|edital|errata|retifica", re.I)  # fmt: skip


def _do_site(url, site):
    """O endereço é do mesmo concurso: um dos endereços da banca e o mesmo caminho ("/2022/concurso-goiania/")."""
    partes, base = urllib.parse.urlsplit(url), urllib.parse.urlsplit(site)
    caminho = base.path.rstrip("/") + "/"
    return partes.hostname in _HOSTS and urllib.parse.unquote(partes.path).startswith(urllib.parse.unquote(caminho))


def paginas_de_provas(texto, base, site):
    """Páginas do concurso que parecem ter provas e gabaritos finais."""
    saida = []
    for url, rotulo in _links(texto, base):
        url = url.split("#")[0]
        if url.lower().endswith(".pdf") or not _do_site(url, site) or url in saida:
            continue
        caminho = urllib.parse.unquote(urllib.parse.urlsplit(url).path + "?" + urllib.parse.urlsplit(url).query)
        if _PAGINA_DE_PROVAS.search(f"{rotulo} {caminho}") and not _PAGINA_QUE_NAO.search(f"{rotulo} {caminho}"):
            saida.append(url)
    return saida


def _tipo_do_pdf(url):
    """"gabarito" (final), "prova" ou None, pelo caminho do arquivo."""
    caminho = urllib.parse.unquote(urllib.parse.urlsplit(url).path).lower()
    if not caminho.endswith(".pdf"):
        return None
    caminho = re.sub(r"/provas?[-_ ](?:e[-_ ])?gabaritos?(?=/)", "", caminho)  # a pasta de tudo ("sistema/provas_gabaritos/")
    pastas, arquivo = caminho.rsplit("/", 1)
    if "gabarit" in caminho:
        final = re.search(r"gabaritos?[-_ ]*(?:oficia(?:l|is)[-_ ]*)?(?:final|finais|definitiv)", caminho) or (
            "gabarit" in arquivo and re.search(r"final|definitiv", arquivo))
        return "gabarito" if final and "prelimin" not in caminho else None
    if (re.search(r"/(?:provas?|cadernos?)(?:/|$)", pastas) or re.match(r"(?:provas?|caderno)", arquivo)) and \
            not _PROVA_QUE_NAO.search(caminho):  # fmt: skip
        return "prova"
    return None


def _chave(rotulo):
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", rotulo.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", sem_acento).strip()


def ler_pagina(texto, base):
    """[(cargo, prova, gabarito final)] pareados pelo rótulo do link: o mesmo cargo nos dois. Quando o
    mesmo cargo aparece várias vezes, a primeira prova vai com o primeiro gabarito, e assim por diante;
    se o número de provas e de gabaritos do cargo não bate, o cargo fica de fora."""
    provas, gabaritos = {}, {}
    vistos = set()
    for url, rotulo in _links(texto, base):
        tipo = _tipo_do_pdf(url)
        if not tipo or url in vistos:
            continue
        vistos.add(url)
        nome = rotulo or Path(urllib.parse.unquote(urllib.parse.urlsplit(url).path)).stem
        (provas if tipo == "prova" else gabaritos).setdefault(_chave(nome), []).append((nome, url))
    saida = []
    for chave, lista in provas.items():
        if chave and len(gabaritos.get(chave, [])) == len(lista):
            saida += [(nome, url, gabarito[1]) for (nome, url), gabarito in zip(lista, gabaritos[chave])]
    return saida


def _cargo(rotulo):
    rotulo = re.sub(r"^(?:caderno|prova)s?\s*(?:de\s+quest[õo]es\s*)?[-–:]?\s*", "", rotulo, flags=re.I)
    return nucepe._nome_do_cargo(rotulo.replace("_", " "))


def coletar(pasta, avisar=print, so=None, com_pdf=True, anos=ANOS):
    """Baixa, de cada concurso, as provas objetivas e os gabaritos finais. Pode ser interrompido e
    retomado: o que já foi baixado fica."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0, "sem_site": 0}
    sites = {}  # site -> {"nome", "ano", "ids"}; os cronogramas do mesmo concurso dividem o site
    for ano_da_lista in anos:
        try:
            lista = ler_lista(_texto(rede.baixar(f"{LISTA}?ano_ps={ano_da_lista}")))
        except (urllib.error.URLError, OSError, TimeoutError) as erro:
            avisar(f"{ano_da_lista}: a lista não abriu ({type(erro).__name__})")
            totais["falhas"] += 1
            continue
        for numero, nome in lista:
            if so and totais["concursos"] >= so:
                break
            totais["concursos"] += 1
            try:
                site = endereco_do_site(_texto(rede.baixar(f"{LISTA}?ano_ps={ano_da_lista}&id_ps={numero}")))
            except (urllib.error.URLError, OSError, TimeoutError) as erro:
                avisar(f"{nome}: a página não abriu ({type(erro).__name__})")
                totais["falhas"] += 1
                continue
            if not site:
                totais["sem_site"] += 1
                continue
            site = site if site.endswith("/") else site + "/"
            dados = sites.setdefault(site, {"nome": nome, "ano": ano(nome, site, ano_da_lista), "ids": []})
            dados["ids"].append(numero)
    avisar(f"{BANCA}: {len(sites)} sites de concursos")
    for n, (site, dados) in enumerate(sites.items(), 1):
        slug = re.sub(r"[^\w-]+", "-", urllib.parse.urlsplit(site).path.strip("/")).strip("-").lower()
        fora, linhas, ocupados = [], [], set()
        try:
            inicio = _texto(rede.baixar(site))
        except (urllib.error.URLError, OSError, TimeoutError) as erro:
            avisar(f"[{n}] {dados['nome']}: o site não abriu ({type(erro).__name__})")
            totais["falhas"] += 1
            continue
        fila, lidas, pares, vistas = [(u, 1) for u in paginas_de_provas(inicio, site, site)], {site}, [], set()
        while fila and len(lidas) < 25:
            url, nivel = fila.pop(0)
            if url in lidas:
                continue
            lidas.add(url)
            try:
                texto = _texto(rede.baixar(url))
            except (urllib.error.URLError, OSError, TimeoutError) as erro:
                fora.append({"url": url, "motivo": f"a página não abriu ({type(erro).__name__})"})
                continue
            pares += [p for p in ler_pagina(texto, url) if p[1] not in vistas and not vistas.add(p[1])]
            if nivel < 3:
                fila += [(u, nivel + 1) for u in paginas_de_provas(texto, url, site) if u not in lidas]
        if not pares:
            avisar(f"[{n}] {dados['nome']}: sem prova com gabarito final")
            continue
        ficha = {"slug": slug, "nome": dados["nome"], "url": site, "ano": dados["ano"], "ids": dados["ids"], "banca": BANCA,
                 "linhas": [], "fora": fora}  # fmt: skip
        for rotulo, prova, gabarito in pares:
            item = {"cargo": _cargo(rotulo)}
            for parte, url, sub in (("prova", prova, ""), ("gabarito", gabarito, "gabaritos/")):
                destino = pasta / "pdf" / slug / f"{sub}{ufsc._nome_local(url, ocupados)}"
                item[parte] = {"url": url, "arquivo": str(destino.relative_to(pasta))}
                item[parte]["baixado"] = destino.is_file() or (com_pdf and ufsc._baixar(url, destino, fora, totais))
            totais["provas"] += item["prova"]["baixado"]
            totais["gabaritos"] += item["gabarito"]["baixado"]
            ficha["linhas"].append(item)
        (pasta / "concursos" / f"{slug}.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf8")
        totais["com_provas"] += 1
        avisar(f"[{n}] {dados['nome']}: {len(pares)} provas")
    return totais


# Gabarito em PDF: filas de números e, logo embaixo, as respostas.

_NUMERO = re.compile(r"^0*(\d{1,3})$")
_RESPOSTA = re.compile(r"^(?:\*?([A-E])\*?|(X|ANULADA|NULA|\*))$", re.I)  # "C*" e "*D": alterada


def _filas_de_palavras(pagina):
    filas = []
    for palavra in sorted(pagina.get_text("words"), key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        meio = (palavra[1] + palavra[3]) / 2
        if filas and abs(filas[-1][0] - meio) < 3:
            filas[-1][1].append(palavra)
        else:
            filas.append([meio, [palavra]])
    return [sorted(f, key=lambda w: w[0]) for _, f in filas]


def ler_gabarito(documento):
    """{"respostas": {n: letra ou None (anulada)}, "texto", "definitivo"}, ou None quando não se lê
    (números repetidos, faltando, ou menos de cinco)."""
    respostas, repetidas = {}, False
    for pagina in documento:
        filas = _filas_de_palavras(pagina)
        for numeros, debaixo in zip(filas, filas[1:]):
            ultima = len(numeros) < 3 and respostas and int(_NUMERO.match(numeros[0][4])[1]) == max(respostas) + 1 \
                if numeros and all(_NUMERO.match(w[4]) for w in numeros) else False  # "49 50": a última fila, mais curta
            if not ultima and (len(numeros) < 3 or not all(_NUMERO.match(w[4]) for w in numeros)):
                continue
            if not debaixo or sum(bool(_RESPOSTA.match(w[4])) for w in debaixo) < 0.8 * len(debaixo):
                continue
            for palavra in debaixo:
                resposta = _RESPOSTA.match(palavra[4])
                meio = (palavra[0] + palavra[2]) / 2
                perto = min(numeros, key=lambda w: abs((w[0] + w[2]) / 2 - meio))
                if not resposta or abs((perto[0] + perto[2]) / 2 - meio) > 14:
                    continue
                n = int(_NUMERO.match(perto[4])[1])
                repetidas |= n in respostas
                respostas[n] = resposta[1].upper() if resposta[1] else None
    if repetidas or len(respostas) < 5 or sorted(respostas) != list(range(1, max(respostas) + 1)):
        return None
    texto = re.sub(r"\s+", " ", " ".join(p.get_text() for p in documento))
    definitivo = bool(re.search(r"gabarito\s+(?:oficial\s+)?(?:final|definitivo)|ap[óo]s\s+(?:os\s+)?recursos", texto, re.I))
    return {"respostas": respostas, "texto": texto[:600], "definitivo": definitivo and not re.search(r"preliminar", texto, re.I)}


def gabarito_final(caminho):
    import pymupdf

    with pymupdf.open(caminho) as documento:
        lido = ler_gabarito(documento)
    return lido["respostas"] if lido and lido["definitivo"] else None


# Leitura da prova

LEITOR = 10  # sobe quando a leitura muda, para as provas serem lidas de novo

_FAIXA = re.compile(r"^0*(\d{1,3})\s*(?:a|-|–|à)\s*0*(\d{1,3})$", re.I)


def secoes_da_capa(itens):
    """[(primeira, última, disciplina)] do quadro da capa ("Língua Portuguesa | 01 a 10"). Um nome
    que quebrou em duas linhas fica com a faixa mais perto dele."""
    capa = [i for i in itens if not i.figura and i.pagina == 0]
    inicio = next((k for k, i in enumerate(capa) if re.fullmatch(r"disciplinas?|quest[õo]es", i.simples.strip(), re.I)), None)
    if inicio is None:
        return []
    faixas, nomes = [], []
    for item in capa[inicio:]:
        texto = item.simples.strip()
        if re.match(r"(somente|leia|aten[çc][ãa]o|instru)", texto, re.I):
            break
        achado = _FAIXA.match(texto)
        if achado:
            faixas.append([(item.y0 + item.y1) / 2, int(achado[1]), int(achado[2]), []])
        elif texto in ("-", "–", "—"):
            faixas.append([(item.y0 + item.y1) / 2, None, None, []])  # "Prova Discursiva | –": sem questões objetivas
        elif not re.fullmatch(r"disciplinas?|quest[õo]es|provas?|", texto, re.I) and not re.search(r"\d{1,2}/\d{1,2}/\d{2,4}|^caderno\b", texto, re.I):
            nomes.append(((item.y0 + item.y1) / 2, texto))  # sem a data e o "CADERNO DE" que ficam ao lado
    if not any(f[1] for f in faixas):
        return []
    for meio, texto in nomes:
        perto = min(faixas, key=lambda f: abs(f[0] - meio))
        if abs(perto[0] - meio) < 15:
            perto[3].append((meio, texto))
    return [(a, b, " ".join(t for _, t in sorted(n))) for _, a, b, n in sorted((f for f in faixas if f[1]), key=lambda f: f[1]) if n]


# "Matemática_Médio", "Atualidades, história e conhecimentos gerais_Superior", "Flores de Goiás/GO_Médio Completo",
# "Conhecimentos Específicos_Técnico(a) Agrícola_Médio Completo": sem ponto nem dois-pontos (um endereço tem)
_ROTULO_DO_PE = re.compile(r"(?=.*[^\W_]_[^\W_])[^\W\d_][\w ,/()–-]{0,160}")


def _sem_capa(itens):
    """Tira a capa (o quadro das disciplinas e as instruções), os traços em volta do número da questão
    ("▬ **QUESTÃO 02** ▬▬▬" vira "**QUESTÃO 02**"), o "▬ RASCUNHO ▬" e os números de linha dos textos
    ("1 Acordamos e logo...", "2 mo. A política...") e o rótulo miúdo no pé da página
    ("Matemática_Médio", "língua_portugesa_médio"), que o leitor juntava ao enunciado seguinte."""
    capa = {i.pagina for i in itens if i.pagina == 0 and not i.figura and re.search(r"caderno\s+de\s+quest|instru[çc][õo]es", i.simples, re.I)}
    linhas = ufsc._numeros_de_linha(itens, sem_zero=True)
    pe = {}  # página -> o y0 da linha mais baixa
    for i in itens:
        if not i.figura:
            pe[i.pagina] = max(pe.get(i.pagina, 0), i.y0)
    saida = []
    for k, item in enumerate(itens):
        if item.pagina in capa:
            continue
        if not item.figura and item.tamanho <= 8.5 and item.y0 >= pe[item.pagina] - 2 and _ROTULO_DO_PE.fullmatch(item.simples.strip()):
            continue
        if not item.figura and "▬" in item.texto:
            texto = re.sub(r"\*\*\s*\*\*", "", re.sub(r"\s*▬+\s*", " ", item.texto)).strip()
            if not re.sub(r"[*_\s]", "", texto) or re.fullmatch(r"\W*rascunho\W*", texto, re.I):
                continue
            texto = re.sub(r"^\*\*(quest[ãa]o)\*\*\s*(\d{1,3})$", r"**\1 \2**", texto, flags=re.I)  # "**QUESTÃO** 29"
            item = fgv._Resto(item, texto)
        elif k in linhas:
            if not linhas[k].strip():
                continue
            item = fgv._Resto(item, linhas[k])
        saida.append(item)
    return saida


def secoes_do_texto_da_capa(caminho):
    """O mesmo que secoes_da_capa, com as linhas tiradas direto do PDF: às vezes o quadro da capa vem
    desenhado e o leitor de PDF o toma por figura."""
    import types

    import pymupdf

    try:
        with pymupdf.open(caminho) as documento:
            blocos = documento[0].get_text("dict")["blocks"] if documento.page_count else []
    except (RuntimeError, ValueError):
        return []
    linhas = []
    for bloco in blocos:
        for linha in bloco.get("lines", []):
            texto = re.sub(r"\s+", " ", "".join(s["text"] for s in linha["spans"])).strip()
            if texto:
                x0, y0, x1, y1 = linha["bbox"]
                linhas.append(types.SimpleNamespace(pagina=0, figura=False, simples=texto, x0=x0, y0=y0, x1=x1, y1=y1))
    return secoes_da_capa(sorted(linhas, key=lambda l: (round(l.y0), l.x0)))


def ler_prova(caminho, recortar=None):
    """Como fgv.ler_prova, com a seção de cada questão tirada do quadro da capa."""
    secoes = []

    def ajustar(itens, corpo, leitura):
        secoes.extend(secoes_da_capa(itens) or secoes_do_texto_da_capa(caminho))
        return _sem_capa(itens)

    lida = fgv.ler_prova(caminho, recortar, ajustar)
    for questao in lida["questoes"]:
        questao["secao"] = next((nome for a, b, nome in secoes if a <= questao["numero"] <= b), "")
    return lida


def preparar_uma(pasta_banca, concurso, linha, respostas):
    """Lê uma prova e grava lidas/<concurso>/<arquivo>.json (figuras em lidas/imagens)."""
    prova = linha["prova"]
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    # A capa sempre lista a "Prova Discursiva" no quadro das disciplinas: não dá para perguntar à capa se a
    # prova é objetiva. As discursivas já ficaram de fora pelo caminho do arquivo.
    lida = ler_prova(pasta_banca / prova["arquivo"], recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)))
    titulo, sigla = nucepe.titulo_e_sigla(orgao(concurso["nome"]))
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": titulo, "sigla": sigla, "cargo_pagina": linha["cargo"],
        "orgao_pdf": "", "cargo_pdf": "", "com_texto": lida["com_texto"], "ano": concurso["ano"],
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
    pasta_banca, concurso, linha = argumentos
    try:
        respostas = None
        if linha["gabarito"].get("baixado"):
            try:
                respostas = gabarito_final(pasta_banca / linha["gabarito"]["arquivo"])
            except Exception:  # gabarito estragado: a prova fica sem resposta
                respostas = None
        return linha["prova"]["arquivo"], preparar_uma(pasta_banca, concurso, linha, respostas), None
    except Exception as erro:  # um PDF estragado não para as outras provas
        return linha["prova"]["arquivo"], None, f"{type(erro).__name__}: {erro}"


def preparar(pasta, avisar=print, processos=4):
    """Lê todas as provas baixadas que ainda não foram lidas por esta versão do leitor."""
    from concurrent.futures import ProcessPoolExecutor

    pasta_banca = Path(pasta) / PASTA
    trabalhos = []
    for ficha in sorted((pasta_banca / "concursos").glob("*.json")):
        concurso = json.loads(ficha.read_text(encoding="utf8"))
        trabalhos += [(pasta_banca, concurso, l) for l in concurso["linhas"] if l["prova"].get("baixado") and not _ja_lida(pasta_banca, l["prova"]["arquivo"])]
    totais = {"provas": 0, "questoes": 0, "com_gabarito": 0, "sem_texto": 0, "erros": 0}
    if not trabalhos:
        return totais
    with ProcessPoolExecutor(processos) as grupo_de_processos:
        for n, (arquivo, resultado, erro) in enumerate(grupo_de_processos.map(_trabalho, trabalhos, chunksize=2), 1):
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
