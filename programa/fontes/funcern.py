"""FUNCERN (funcern.br), a fundação de apoio do IFRN.

A página "Concursos" (funcern.br/concursos/, 13 páginas) lista concursos, processos seletivos e
seleções, cada um num cartão com a situação ("Finalizado", "Em andamento"). A página de cada concurso
tem uma tabela de documentos (nome, endereço e data): os "Cadernos de Provas" (um caderno direto, ou
uma notícia com um caderno por cargo: "CPG 01 – NM AGENTE COMUNITÁRIO DE SAÚDE") e o "Gabarito
Oficial Definitivo" (uma página por cargo: "nº 1 AGENTE COMUNITÁRIO DE SAÚDE - Médio", uma linha com
os números das questões e outra com as letras). Prova e gabarito se acham pelo número do cargo.

Baixamos só os cadernos e os gabaritos definitivos. Os resultados, que trazem nomes de candidatos, não
são baixados. Cadernos guardados fora do site (Google Drive, SharePoint) ficam de fora. Ficam de fora
também processos seletivos, seleções de bolsistas e estagiários, cursos (integrado, subsequente,
PROITEC) e exames de proficiência. Não há robots.txt (22/12/2026). Ver PLANO-MAIS-QUESTOES.md.
"""

import html
import json
import re
import urllib.error
import unicodedata
import urllib.parse
from pathlib import Path

from programa.fontes import fgv, rede, ufpr, ufsc
from programa.regras import pdf

SITE = "https://funcern.br/"
LISTA = SITE + "concursos/"
BANCA = "FUNCERN"
PASTA = "funcern"

_NAO_E_CONCURSO = re.compile(
    r"seletiv|est[áa]gi|bolsist|ateli[êe]|trainee|profici[êe]ncia|integrad|subsequente|proitec|ingresso|fiscais|ressarc|"
    r"habilita[çc][ãa]o|vestibular|resid[êe]ncia|\bcursos?\b",
    re.I,
)


def _limpo(texto):
    """Sem as marcas do HTML, com os acentos numa forma só ("ú" às vezes vem como "u" + acento)."""
    return unicodedata.normalize("NFC", re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto)))).strip()


def e_concurso(titulo):
    """O cartão é de concurso público? ("Concurso Público Guamaré/RN", "IFRN | Concursos Públicos para
    Técnico-Administrativos em Educação")"""
    return bool(re.search(r"concurso", titulo, re.I)) and not _NAO_E_CONCURSO.search(titulo)


def ler_lista(texto):
    """([(endereço do concurso, título, situação, edital)], número da última página da lista)."""
    saida = []
    for cartao in re.findall(r"(?is)<article\b.*?</article>", texto):
        endereco = re.search(r'href="(/concursos/[^"]+/)"', cartao)
        if not endereco:
            continue
        titulo = re.search(r"(?is)<h3[^>]*>(.*?)</h3>", cartao)
        situacao = re.search(r"(Em andamento|Finalizado|Encerrado|Suspenso|Cancelado)", cartao)
        edital = re.search(r'text-base-content/70">([^<]+)<', cartao)
        saida.append((urllib.parse.urljoin(SITE, endereco[1]), _limpo(titulo[1]) if titulo else "",
                      situacao[1] if situacao else "", _limpo(edital[1]) if edital else ""))  # fmt: skip
    paginas = [int(n) for n in re.findall(r"[?&]page=(\d+)", texto)]
    return saida, max(paginas, default=1)


def _documentos(texto, url_da_pagina):
    """[(endereço, nome, data "dd/mm/aaaa" ou "")] das linhas da tabela de documentos (e dos links soltos)."""
    saida, vistos = [], set()
    for linha in re.findall(r"(?is)<tr\b.*?</tr>", texto) + [texto]:
        data = re.search(r"\b(\d{2}/\d{2}/\d{4})\b", _limpo(re.sub(r"(?is)<a\b.*?</a>", " ", linha))) if linha is not texto else None
        for href, rotulo in re.findall(r'(?is)<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', linha):
            url = urllib.parse.urljoin(url_da_pagina, html.unescape(href))
            if url in vistos:
                continue
            vistos.add(url)
            saida.append((url, _limpo(rotulo), data[1] if data else ""))
    return saida


def _no_site(url):
    return urllib.parse.urlsplit(url).netloc in ("funcern.br", "www.funcern.br")


def _documento(url):
    """O número do documento no site ("/documents/1257/..." -> 1257): o maior é o mais novo."""
    achado = re.search(r"/documents/(\d+)/", url)
    return int(achado[1]) if achado else 0


_GABARITO_QUE_NAO = re.compile(r"preliminar|pr[áa]tica|t[íi]tulos|resultado|redação|discursiva", re.I)


def ler_pagina(texto, url_da_pagina):
    """{"cadernos": [(endereço, nome)], "noticias": [endereço], "gabaritos": [(endereço, nome)], "ano": int ou None,
    "fora": [endereço]} da página do concurso. "fora": cadernos guardados fora do site."""
    pagina = {"cadernos": [], "noticias": [], "gabaritos": [], "ano": None, "fora": []}
    datas = []
    for url, nome, data in _documentos(texto, url_da_pagina):
        if re.search(r"caderno", nome, re.I):
            if not _no_site(url):
                pagina["fora"].append(url)
            elif "/documents/" in url:
                pagina["cadernos"].append((url, nome))
            elif "/noticias/" in url:
                pagina["noticias"].append(url)
        elif re.search(r"gabarito", nome, re.I):
            if data:
                datas.append(data)  # a data do primeiro gabarito (o preliminar) é a da prova
            if re.search(r"definitiv", nome, re.I) and not _GABARITO_QUE_NAO.search(nome) and "/documents/" in url and _no_site(url):
                pagina["gabaritos"].append((url, nome))
    anos = sorted(int(d[-4:]) for d in datas)
    pagina["ano"] = anos[0] if anos else None
    return pagina


def ler_noticia(texto, url_da_noticia):
    """[(endereço, nome)] dos cadernos da notícia ("CPG 01 – NM AGENTE COMUNITÁRIO DE SAÚDE")."""
    return [(u, n) for u, n, _ in _documentos(texto, url_da_noticia) if "/documents/" in u and _no_site(u) and n]


_NUMEROS_DO_CARGO = re.compile(r"^\s*(?:caderno\s+(?:de\s+provas?\s*)?[-–]?\s*)?(?:(?P<sigla>[A-ZÇ]{2,6})\s*[-–]?\s*)?(?:cargos?\s*|n[º°o]\.?\s*)?"
                               r"(?P<numeros>\d{1,3}(?:\s*(?:/|,|_|:|\be\b)\s*\d{1,3})*)(?![\d])\s*[-–]?\s*", re.I)
_NIVEL = r"(?:N[MSF]I?|NF[CI])"


def _sigla_repetida(achado, nome):
    """"CPJUS 37 – NF CPJUS 38 – NF AUXILIAR": o "CPJUS 38 – NF" que vem depois."""
    sigla = achado["sigla"] if achado and achado["sigla"] and not re.fullmatch(r"(?i)cargos?|n[º°o]", achado["sigla"]) else None
    if not sigla:
        return []
    return list(re.finditer(rf"\b{re.escape(sigla)}\s*[-–]?\s*(\d{{1,3}})\b\s*[-–]?\s*(?:{_NIVEL}\s+)?", nome[achado.end() :]))


def numeros_do_cargo(nome):
    """"CPG 01 – NM AGENTE COMUNITÁRIO DE SAÚDE" -> [1]; "TAE – CARGO 18 NS TÉCNICO" -> [18]; "CAM 01/126 – NS
    PROFESSOR" -> [1, 126] (o mesmo caderno para dois cargos); "Nº 3, 5, 6, 7 Agente" -> [3, 5, 6, 7];
    "CPCP – 20 : 64 PROFESSOR" -> [20, 64]; "CPJUS 37 – NF CPJUS 38 – NF AUXILIAR" -> [37, 38];
    "Caderno de Provas - CARGO 7" -> [7]; "Caderno de Prova" -> []."""
    achado = _NUMEROS_DO_CARGO.match(nome)
    if not achado:
        return []
    return [int(n) for n in re.findall(r"\d+", achado["numeros"])] + [int(m[1]) for m in _sigla_repetida(achado, nome)]


def cargo_do_caderno(nome):
    """"CPG 01 – NM AGENTE COMUNITÁRIO DE SAÚDE" -> "AGENTE COMUNITÁRIO DE SAÚDE"; "Nº 1 Advogado - Superior" -> "Advogado"."""
    achado = _NUMEROS_DO_CARGO.match(nome)
    t = nome[achado.end() :] if achado else nome
    for repetida in reversed(_sigla_repetida(achado, nome)):
        t = t[: repetida.start()] + t[repetida.end() :]
    t = re.sub(rf"^{_NIVEL}\s+", "", t.strip())
    if re.fullmatch(r"(?i)\W*cadernos?\s+de\s+provas?\W*", t):
        return ""  # "Caderno de Prova": o nome não diz o cargo (vem da capa)
    return re.sub(r"\s*[-–]\s*(?:superior|m[ée]dio|fundamental[\w ]*|t[ée]cnico)\s*$", "", t, flags=re.I).strip(" -–")


_ORGAOS = [
    (r"\bCREA\b", "Conselho Regional de Engenharia e Agronomia do Rio Grande do Norte - CREA/RN"),
    (r"\bIFRN\b", "Instituto Federal do Rio Grande do Norte - IFRN"),
    (r"\bAMCEVALE\b", "Consórcio Público Intermunicipal do Vale do Ceará-Mirim - AMCEVALE"),
    (r"C[âa]mara Municipal de Natal", "Câmara Municipal de Natal"),
    (r"C[âa]maras Municipais do Serid[óo]", "Prefeituras e Câmaras Municipais do Seridó"),
    (r"\bpotengi\b", "Prefeituras e Câmara Municipal do Potengi (Bom Jesus e São Tomé)"),
    (r"Mato Grande Potiguar", "Prefeituras e Câmaras Municipais do Mato Grande Potiguar"),
    (r"\bTRAIRI\b", "Prefeituras do Trairi"),
    (r"\bAgreste\b", "Prefeituras do Agreste Potiguar"),
]


def orgao(titulo):
    """"Concurso Público Guamaré/RN" -> "Prefeitura de Guamaré"; "Concurso Público Guarda Municipal Parnamirim - RN" ->
    "Prefeitura de Parnamirim". Os que não são prefeitura ficam numa tabela."""
    for padrao, certo in _ORGAOS:
        if re.search(padrao, titulo, re.I):
            return certo
    t = re.sub(r"(?i)^\s*concurso\s+(?:p[úu]blico\s+)?(?:[-–]\s*)?(?:da\s+|do\s+)?", "", titulo)
    t = re.split(r"\s*\|\s*|\s*\(", t)[0]
    t = re.sub(r"(?i)^(?:prefeitura\s+municipal\s+de|munic[íi]pio\s+de|guarda\s+municipal|apoio\s+escolar)\s+", "", t.strip(" -–"))
    t = re.sub(r"\s*(?:[-–/]\s*|\s)(?:RN|PB)\b.*$", "", t).strip(" -–.")
    return f"Prefeitura de {ufpr.nome_proprio(t)}" if t else ""


def _slug(url):
    return urllib.parse.urlsplit(url).path.strip("/").split("/")[-1][:80]


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa, de cada concurso, os cadernos de provas e os gabaritos definitivos. Pode ser interrompido
    e retomado: o que já foi baixado fica."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    cartoes, ultima = ler_lista(rede.baixar(LISTA).decode("utf8", "replace"))
    for n in range(2, ultima + 1):
        cartoes += ler_lista(rede.baixar(f"{LISTA}?page={n}").decode("utf8", "replace"))[0]
    lista, vistos = [], set()
    for url, titulo, situacao, edital in cartoes:
        if e_concurso(titulo) and url not in vistos:
            vistos.add(url)
            lista.append((url, titulo, edital))
    avisar(f"{BANCA}: {len(lista)} concursos na lista")
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0}
    for n, (url, titulo, edital) in enumerate(lista[:so] if so else lista, 1):
        totais["concursos"] += 1
        try:
            pagina = ler_pagina(rede.baixar(url).decode("utf8", "replace"), url)
            for noticia in pagina["noticias"]:
                for caderno in ler_noticia(rede.baixar(noticia).decode("utf8", "replace"), noticia):
                    if caderno not in pagina["cadernos"]:
                        pagina["cadernos"].append(caderno)
        except (urllib.error.URLError, OSError, TimeoutError) as erro:  # rede.Recusado não entra aqui: a coleta para
            avisar(f"[{n}] {titulo}: a página não abriu ({type(erro).__name__})")
            totais["falhas"] += 1
            continue
        if not pagina["cadernos"] or not pagina["gabaritos"]:
            avisar(f"[{n}] {titulo}: sem caderno com gabarito definitivo no site")
            continue
        ano = pagina["ano"] or (int(re.search(r"/(20\d\d)\b", edital)[1]) if re.search(r"/(20\d\d)\b", edital) else None)
        slug, fora, ocupados = _slug(url), list(pagina["fora"]), set()
        ficha = {"slug": slug, "nome": titulo, "orgao": orgao(titulo), "ano": ano, "url": url, "banca": BANCA,
                 "linhas": [], "gabaritos": [], "fora": fora}  # fmt: skip
        for parte, itens, sub in (("prova", pagina["cadernos"], ""), ("gabarito", pagina["gabaritos"], "gabaritos/")):
            for endereco, nome in itens:
                destino = pasta / "pdf" / slug / f"{sub}{ufsc._nome_local(endereco, ocupados)}"
                item = {"url": endereco, "nome": nome, "documento": _documento(endereco), "arquivo": str(destino.relative_to(pasta))}
                item["baixado"] = destino.is_file() or (com_pdf and ufsc._baixar(endereco, destino, fora, totais))
                if parte == "prova":
                    ficha["linhas"].append({"cargo": cargo_do_caderno(nome), "numeros": numeros_do_cargo(nome), "prova": item})
                    totais["provas"] += item["baixado"]
                else:
                    ficha["gabaritos"].append(item)
                    totais["gabaritos"] += item["baixado"]
        (pasta / "concursos" / f"{slug}.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf8")
        totais["com_provas"] += 1
        avisar(f"[{n}] {titulo}: {len(pagina['cadernos'])} cadernos, {len(pagina['gabaritos'])} gabaritos")
    return totais


# O gabarito definitivo: uma página por cargo. "nº 1 AGENTE COMUNITÁRIO DE SAÚDE - Médio" em cima; em
# seguida, para cada matéria, o nome dela, uma linha com os números das questões e, logo abaixo, uma
# linha com as letras ("X": questão anulada).

_RESPOSTA = re.compile(r"^([A-E]|X|\*|-|NULA|ANULADA)$", re.I)
_ROTULO = re.compile(r"^(?:caderno\s+)?n[º°o]\.?\s*(\d{1,3}(?:\s*(?:/|,|_|\be\b)\s*\d{1,3})*)\s*[-–]?\s*(.*)$", re.I)


def _linhas(pagina):
    from programa.fontes import msconcursos

    return msconcursos._linhas(pagina)


def ler_gabarito(documento):
    """[{"numeros": [números do cargo], "rotulo": "AGENTE ... - Médio", "respostas": {n: letra ou None (anulada)}}],
    um por cargo. O gabarito de um cargo só, sem "nº" em cima, vem com "numeros" vazio. Devolve None
    quando o documento não é gabarito definitivo."""
    texto = unicodedata.normalize("NFKC", re.sub(r"\s+", " ", " ".join(p.get_text() for p in documento)))  # "ﬁ" -> "fi"
    if not re.search(r"definitiv", texto, re.I) or re.search(r"\bpreliminar\b", texto, re.I):
        return None
    blocos = []
    for pagina in documento:
        linhas = _linhas(pagina)
        juntar = False  # o rótulo de cima ainda não teve tabela: um rótulo logo abaixo é do mesmo bloco
        for k, (meio, palavras) in enumerate(linhas):
            frase = unicodedata.normalize("NFC", " ".join(w[4] for w in palavras))  # NFC: o "º" fica (NFKC o troca por "o")
            rotulo = _ROTULO.match(frase)
            if rotulo and not re.fullmatch(r"[\d\s]+", frase):
                # "nº 1 Professor Pedagogo - Afonso Bezerra nº 126 Professor de Educação Infantil - Pendências":
                # a mesma prova para os dois cargos. O rótulo vem repetido logo abaixo.
                numeros = [int(n) for m in re.finditer(r"n[º°]\.?\s*(\d{1,3}(?:\s*(?:/|,|_|\be\b)\s*\d{1,3})*)", frase, re.I)
                           for n in re.findall(r"\d+", m[1])] or [int(n) for n in re.findall(r"\d+", rotulo[1])]  # fmt: skip
                if juntar and blocos and not blocos[-1]["respostas"]:
                    blocos[-1]["numeros"] += [n for n in numeros if n not in blocos[-1]["numeros"]]
                else:
                    blocos.append({"numeros": numeros, "rotulo": rotulo[2].strip(), "respostas": {}, "materias": {}})
                juntar = True
                continue
            if not all(re.fullmatch(r"\d{1,3}", w[4]) for w in palavras) or k + 1 >= len(linhas):
                continue
            juntar = False
            letras = linhas[k + 1][1]
            if not all(_RESPOSTA.match(w[4]) for w in letras):
                continue
            if not blocos:
                blocos.append({"numeros": [], "rotulo": "", "respostas": {}, "materias": {}})  # gabarito de um cargo só, sem "nº"
            materia = " ".join(w[4] for w in linhas[k - 1][1]) if k > 0 else ""  # o nome da matéria, logo acima dos números
            for numero in palavras:
                centro = (numero[0] + numero[2]) / 2
                letra = min(letras, key=lambda w: abs((w[0] + w[2]) / 2 - centro))
                if abs((letra[0] + letra[2]) / 2 - centro) > 12:
                    continue
                n = int(numero[4])
                if n in blocos[-1]["respostas"]:
                    # O número já apareceu sem um "nº" novo em cima: outra tabela que o leitor não sabe de
                    # quem é. Nunca juntar duas tabelas.
                    blocos.append({"numeros": [], "rotulo": "", "respostas": {}, "materias": {}})
                l = letra[4].upper()
                blocos[-1]["respostas"][n] = l if re.fullmatch(r"[A-E]", l) else None
                blocos[-1]["materias"][n] = materia
    inteiros = [b for b in blocos if len(b["respostas"]) >= 5 and sorted(b["respostas"]) == list(range(1, max(b["respostas"]) + 1))]
    bons = [b for b in inteiros if b["numeros"]] or (inteiros if len(blocos) == 1 else [])  # sem "nº": só se for a única tabela
    return bons or None


# O caderno: a capa (página 1) com as instruções; depois, para cada matéria, "QUESTÕES DE MÚLTIPLA
# ESCOLHA – LÍNGUA PORTUGUESA" (negrito, maior que o texto), os avisos ("As questões de 01 a 10
# referem-se ao texto a seguir."), o texto com o título em negrito e as questões ("**01.** O propósito
# comunicativo...", alternativas "A)" a "D)").

_SECAO = re.compile(r"^\W*quest[õo]es\s+de\s+m[úu]ltipla\s+escolha\s*[-–—:]?\s*(.*)$", re.I)
_LETRA = re.compile(r"^(\*\*)?([A-Ea-e])\)(\*\*)?\s*")


_PARA_RESPONDER = re.compile(r"^\W*para\s+responder\s+(?:[àa]s?\s+)?(quest[õo]es\s+.+?|pr[óo]ximas\s+\w+\s+quest[õo]es)\s*,?\s*"
                             r"(?:considere|leia|observe|analise|tome|utilize|use|com\s+base)\b", re.I)
_LISTA = re.compile(r"quest[õo]es\s+(\d{1,3}(?:\s*(?:,|\be\b)\s*\d{1,3})+)", re.I)


def _aviso_para_o_leitor(texto):
    """O aviso como o leitor comum reconhece: "Para responder as questões 11, 12 e 13, considere o
    parágrafo abaixo." vira "As questões de 11 a 13 referem-se ao texto a seguir."; "Para responder às
    próximas duas questões, leia..." vira "Leia o texto para responder às próximas duas questões."
    None quando não precisa mudar."""
    t = texto.strip()
    para = _PARA_RESPONDER.match(t)
    if not para and not fgv._AVISO.search(t):
        return None
    lista = _LISTA.search(t)
    if lista:
        numeros = [int(n) for n in re.findall(r"\d+", lista[1])]
        if numeros == list(range(numeros[0], numeros[-1] + 1)):
            return f"**As questões de {numeros[0]} a {numeros[-1]} referem-se ao texto a seguir.**"
        return None
    if para and para[1].lower().startswith(("próx", "prox")):
        return f"**Leia o texto para responder às {para[1]}.**"
    if para:
        return f"**As {para[1]} referem-se ao texto a seguir.**"
    return None


def _ajustar(itens, corpo, leitura):
    inicio = next((k for k, i in enumerate(itens) if not i.figura and i.pagina > 0
                   and (_SECAO.match(i.simples.strip()) or re.match(r"^\W*0?1\.", i.simples.strip()))), None)  # fmt: skip
    itens = itens[inicio:] if inicio is not None else [i for i in itens if i.pagina > 0]
    saida = fgv.Itens()
    esperado = 1
    for item in itens:
        if item.figura:
            saida.append(item)
            continue
        numero = re.match(r"^\*\*(\d{1,3})\.(\*\*)?\s*(.*)$", item.texto.strip(), re.S)
        if numero and int(numero[1]) == esperado:
            esperado += 1
            if not numero[2]:
                # "**19. In** text...": o negrito passa do número. Para o leitor comum, "**19.** **In** text...".
                saida.append(fgv._Resto(item, f"**{numero[1]}.** **{numero[3]}"))
                continue
        secao = _SECAO.match(item.simples.strip())
        if secao and item.negrito:
            titulo = fgv._Resto(item, f"**{secao[1].strip(' -–—')}**" if secao[1].strip(" -–—") else item.texto)
            titulo.tamanho = corpo + 2  # o título da seção vem do tamanho do texto
            saida.append(titulo)
            continue
        letra = _LETRA.match(item.texto.strip())
        if letra:
            resto = item.texto.strip()[letra.end() :]
            negrito = "**" if letra[1] and not letra[3] else ""  # "**A) texto**": o negrito continua
            saida.append(fgv._Resto(item, f"({letra[2].upper()}) {negrito}{resto}"))
            continue
        aviso = _aviso_para_o_leitor(item.simples)
        if aviso:
            novo = fgv._Resto(item, aviso)
            novo.negrito = True
            saida.append(novo)
            continue
        if item.negrito and item.tamanho >= corpo + 1:
            titulo = fgv._Resto(item, item.texto)
            titulo.tamanho = corpo  # o título do texto não é título de seção: fica no texto
            saida.append(titulo)
            continue
        saida.append(item)
    saida.primeiro = 1
    return saida


def ler_prova(caminho, recortar=None):
    lida = fgv.ler_prova(caminho, recortar, _ajustar)
    for questao in lida["questoes"]:
        questao["secao"] = re.sub(r"\s+", " ", questao["secao"]).strip(" .-–")
    return lida


# Qual gabarito é o do caderno: pelo número do cargo ("CPG 01" no caderno, "nº 1" no gabarito). Quando
# o mesmo número está em mais de um gabarito definitivo (prova aplicada de novo: "Gabarito Oficial
# Definitivo - CARGO 7"), vale o primeiro publicado depois do caderno. O nome do cargo confere.

_PALAVRAS_QUE_NAO_CONTAM = {"medio", "superior", "fundamental", "completo", "incompleto", "nivel", "elementar", "para", "pessoa"}


def _palavras(texto):
    from programa.fontes import msconcursos

    return {p for p in re.findall(r"[a-z]{4,}", msconcursos._sem_acento(texto or "").lower()) if p not in _PALAVRAS_QUE_NAO_CONTAM}


def _capa(caminho):
    """O que vem entre "Caderno de Provas" e "Edital" na capa: "CPG 01 – NM AGENTE COMUNITÁRIO DE SAÚDE"."""
    import pymupdf

    with pymupdf.open(caminho) as documento:
        texto = re.sub(r"\s+", " ", documento[0].get_text()) if documento.page_count else ""
    achado = re.search(r"(?i:caderno\s+de\s+provas?)\s+(.{3,200}?)\s+(?i:edital\b)", texto)
    return achado[1].strip() if achado else ""


def numeros_da_capa(caminho):
    """"Caderno de Provas CPG 01 – NM AGENTE COMUNITÁRIO DE SAÚDE" na capa -> [1]."""
    return numeros_do_cargo(_capa(caminho))


def cargo_da_capa(caminho):
    """"Caderno de Provas GUARDA CIVIL MUNICIPAL Edital Nº. 001/2024" -> "GUARDA CIVIL MUNICIPAL"."""
    return cargo_do_caderno(_capa(caminho))


def escolher_gabarito(linha, gabaritos, numeros=None):
    """(respostas, rótulo do gabarito) do caderno, ou (None, motivo). gabaritos: [(número do documento, blocos lidos)]."""
    numeros = set(numeros if numeros is not None else linha.get("numeros") or [])
    if not numeros:
        todos = [b for _, blocos in gabaritos for b in blocos]
        if len(todos) == 1:
            return todos[0]["respostas"], todos[0]["rotulo"]
        return None, "caderno sem número de cargo"
    com_o_numero = [(doc, [b for b in blocos if numeros & set(b["numeros"])]) for doc, blocos in gabaritos]
    com_o_numero = [(doc, blocos) for doc, blocos in com_o_numero if blocos]
    if not com_o_numero:
        return None, "número do cargo fora do gabarito"
    depois = [(doc, blocos) for doc, blocos in com_o_numero if doc > linha["prova"].get("documento", 0)]
    _, blocos = min(depois, key=lambda d: d[0]) if depois else max(com_o_numero, key=lambda d: d[0])
    cargo = _palavras(linha.get("cargo"))
    if len({json.dumps(b["respostas"], sort_keys=True) for b in blocos}) != 1 and cargo:
        # "Nº 3, 5, 6, 7 Agente Comunitário de Saúde", mas o nº 7 é "Agente de Contratação": ficam os de
        # nome mais parecido com o do caderno.
        parecido = {id(b): len(cargo & _palavras(b["rotulo"])) / len(cargo) for b in blocos}
        melhor = max(parecido.values())
        blocos = [b for b in blocos if parecido[id(b)] == melhor and melhor >= 0.5]
    if len({json.dumps(b["respostas"], sort_keys=True) for b in blocos}) != 1:
        return None, "o mesmo caderno com gabaritos diferentes"
    rotulo = _palavras(" ".join(b["rotulo"] for b in blocos))
    if cargo and rotulo and not cargo & rotulo:
        return None, f"o nome do cargo não confere ({linha.get('cargo')} / {blocos[0]['rotulo']})"
    return blocos[0]["respostas"], blocos[0]["rotulo"]


_MATERIAS_GERAIS = ("lingua portuguesa", "informatica", "raciocinio logico", "logica", "matematica")


def _materia_geral(nome):
    """"LÍNGUA PORTUGUESA (SUPERIOR)" -> "lingua portuguesa"; "RACIOCÍNIO LÓGICO" -> "logica"; None para as outras
    (as específicas às vezes têm o nome do cargo no caderno e "CONHECIMENTOS ESPECÍFICOS" no gabarito)."""
    from programa.fontes import msconcursos

    t = msconcursos._sem_acento(nome or "").lower().strip()
    chave = next((m for m in _MATERIAS_GERAIS if t.startswith(m)), None)
    return "logica" if chave == "raciocinio logico" else chave


def materias_que_nao_conferem(questoes, materias):
    """{número: motivo} das questões em que a matéria do gabarito não é a do caderno: "INFORMÁTICA" no
    gabarito, "LÓGICA" no caderno (o gabarito publicado trocou a matéria). Essas ficam sem resposta."""
    fora = {}
    for q in questoes:
        caderno, gabarito = _materia_geral(q.get("secao")), _materia_geral(materias.get(q["numero"]))
        if caderno and gabarito and caderno != gabarito:
            fora[q["numero"]] = f"a matéria no gabarito ({materias[q['numero']]}) não é a do caderno ({q['secao']})"
    return fora


LEITOR = 7


def _gabaritos_do_concurso(pasta_banca, concurso):
    import pymupdf

    lidos = []
    for g in concurso["gabaritos"]:
        if not g.get("baixado"):
            continue
        try:
            with pymupdf.open(pasta_banca / g["arquivo"]) as documento:
                blocos = ler_gabarito(documento)
        except Exception:  # gabarito estragado: fica de fora
            continue
        if blocos:
            lidos.append((g.get("documento", 0), blocos))
    return lidos


def _nome_do_cargo(texto):
    texto = re.sub(r"\s+", " ", texto or "").strip(" -–.:")
    texto = re.sub(r"\s*-\s*(?:superior|m[ée]dio|fundamental[\w ]*|elementar)\s*$", "", texto, flags=re.I)
    if texto and (texto == texto.upper() or texto == texto.lower()):
        return ufpr.nome_proprio(texto)
    return texto[:1].upper() + texto[1:]


def preparar_uma(pasta_banca, concurso, linha, gabaritos):
    """Lê um caderno e grava lidas/<concurso>/<arquivo>.json (figuras em lidas/imagens)."""
    prova = linha["prova"]
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_banca / prova["arquivo"]
    # Número e cargo pelo nome do caderno (de novo: a leitura pode ter melhorado desde a coleta) ou pela capa.
    numeros = numeros_do_cargo(prova["nome"]) or numeros_da_capa(caminho)
    capa = cargo_da_capa(caminho)
    linha = {**linha, "cargo": cargo_do_caderno(prova["nome"]) or capa}  # "Caderno de Prova": o cargo vem da capa
    respostas, rotulo = escolher_gabarito(linha, gabaritos, numeros)
    lida = ler_prova(caminho, recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)))
    bloco = next((b for _, blocos in gabaritos for b in blocos if b["respostas"] is respostas), None) if respostas else None
    fora = materias_que_nao_conferem(lida["questoes"], bloco.get("materias", {})) if bloco else {}
    if respostas and fora:
        respostas = {n: r for n, r in respostas.items() if n not in fora}  # sem resposta: a questão fica de fora
    cargo = linha["cargo"] or (rotulo if respostas else "")
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": concurso["orgao"], "sigla": "",
        "cargo_pagina": _nome_do_cargo(cargo), "orgao_pdf": "", "cargo_pdf": capa,
        "com_texto": lida["com_texto"], "ano": concurso["ano"], "codigo": None, "tipo_da_prova": "1",
        "gabarito": {"tipo": "1", "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None,
        "sem_gabarito": None if respostas else rotulo, "gabarito_de": rotulo if respostas else None,
        "sem_resposta": {str(n): m for n, m in fora.items()},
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


def _sem_copias(pasta_banca, linhas):
    """Os cadernos baixados, sem as cópias idênticas: o mesmo arquivo publicado duas vezes (Câmara de Natal,
    cargo 7, na notícia e na página) é uma prova só. Fica o de documento mais novo."""
    import hashlib

    vistos, saida = set(), []
    for linha in sorted((l for l in linhas if l["prova"].get("baixado")), key=lambda l: -l["prova"].get("documento", 0)):
        resumo = hashlib.sha256((pasta_banca / linha["prova"]["arquivo"]).read_bytes()).hexdigest()
        if resumo not in vistos:
            vistos.add(resumo)
            saida.append(linha)
    return sorted(saida, key=lambda l: linhas.index(l))


def _trabalho(argumentos):
    pasta_banca, concurso, linha, gabaritos = argumentos
    try:
        return linha["prova"]["arquivo"], preparar_uma(pasta_banca, concurso, linha, gabaritos), None
    except Exception as erro:  # um PDF estragado não para as outras provas
        return linha["prova"]["arquivo"], None, f"{type(erro).__name__}: {erro}"


def preparar(pasta, avisar=print, processos=4):
    """Lê todos os cadernos baixados que ainda não foram lidos por esta versão do leitor."""
    from concurrent.futures import ProcessPoolExecutor

    pasta_banca = Path(pasta) / PASTA
    trabalhos = []
    for ficha in sorted((pasta_banca / "concursos").glob("*.json")):
        concurso = json.loads(ficha.read_text(encoding="utf8"))
        linhas = [l for l in _sem_copias(pasta_banca, concurso["linhas"]) if not _ja_lida(pasta_banca, l["prova"]["arquivo"])]
        if linhas:
            gabaritos = _gabaritos_do_concurso(pasta_banca, concurso)
            trabalhos += [(pasta_banca, concurso, l, gabaritos) for l in linhas]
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
