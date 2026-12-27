"""CEV-UECE (Comissão Executiva do Vestibular da Universidade Estadual do Ceará).

O site lista os concursos encerrados numa página ("Outros concursos e seleções") e os abertos na
página inicial. Cada concurso tem uma página (às vezes continuada em "2a parte", "3a parte") com os
eventos em ordem de data: "08/12/2025 (15:40) – Provas Objetivas do Concurso", seguido dos links
"1 – PEB II – Anos Iniciais – Gabarito 1", "... – Gabarito 2"... O "Gabarito" ali é o caderno: as
mesmas questões em quatro ordens. Só se usa o caderno 1.

O gabarito definitivo não tem link próprio: vem dentro do comunicado que "dispõe sobre o resultado
da análise dos recursos" ou "sobre os gabaritos oficiais definitivos", como uma tabela por cargo e
caderno ("ANALISTA DE TRÂNSITO - ADMINISTRAÇÃO - GABARITO 1 - DEFINITIVO"): uma fila de números e,
embaixo, a fila de respostas ("X" ou "Nula" é questão anulada). O resto do comunicado traz nomes de
candidatos: de cada comunicado só se guardam as páginas das tabelas. A "Grade Definitiva de
Respostas" do site pede a senha do candidato e fica de fora.

Ficam de fora as seleções, certificações e cadastros, os concursos para professor da universidade,
as provas finais de curso de formação, as provas práticas e os gabaritos preliminares. O robots.txt
(21/12/2026) só fecha a área administrativa do WordPress. Ver PLANO-MAIS-QUESTOES.md.
"""

import html
import json
import re
import shutil
import unicodedata
import urllib.error
import urllib.parse
from pathlib import Path

from programa.fontes import copeve, fgv, nucepe, rede
from programa.regras import pdf

SITE = "https://www.cev.uece.br/"
LISTAS = [SITE + "home/servicos-e-informativos/encerrados/outros-concursos-e-selecoes/", SITE]
BANCA = "CEV-UECE"
PASTA = "uece"

_PARECE_CONCURSO = re.compile(r"\bconcursos?\b|\bsele[çc][ãa]o|agente\s+penitenci|guarda\s+civil|certifica[çc][ãa]o|cadastro", re.I)
_E_CONCURSO = re.compile(r"\bconcurso\b|agente\s+penitenci|guarda\s+civil", re.I)
_NAO_E_CONCURSO = re.compile(
    r"sele[çc][ãa]o|certifica[çc][ãa]o|cadastro|professor(es)?\s+(assistente|adjunto|da\s+uece)|vestibular|resid[êe]ncia|concursos\s+e\s+sele", re.I
)
_PARTE = re.compile(r"\s*[–-]\s*\d+\s*[aª]\s+parte(\s*[–-]\s*[A-Z])?\s*$", re.I)

# O órgão de cada concurso, pelo nome do concurso (o nome quase nunca diz o órgão por extenso)
_ORGAOS = [
    (r"\bPMCE\b|pol[íi]cia\s+militar", "Polícia Militar do Ceará - PMCE"),
    (r"\bCBMCE\b|bombeiro", "Corpo de Bombeiros Militar do Ceará - CBMCE"),
    (r"\bPCCE\b|oficial\s+investigador|pol[íi]cia\s+civil", "Polícia Civil do Ceará - PCCE"),
    (r"\bPGE\b", "Procuradoria-Geral do Estado do Ceará - PGE/CE"),
    (r"\bCREMEC\b", "Conselho Regional de Medicina do Ceará - CREMEC"),
    (r"\bMETROFOR\b", "Companhia Cearense de Transportes Metropolitanos - METROFOR"),
    (r"\bSEAS\b", "Superintendência do Sistema Estadual de Atendimento Socioeducativo do Ceará - SEAS/CE"),
    (r"\bDETRAN\b", "Departamento Estadual de Trânsito do Ceará - DETRAN/CE"),
    (r"\bDER\b", "Departamento Estadual de Rodovias do Ceará - DER/CE"),
    (r"\bDAE\b", "Departamento de Arquitetura e Engenharia do Ceará - DAE/CE"),
    (r"\bCGE\b", "Controladoria e Ouvidoria Geral do Estado do Ceará - CGE/CE"),
    (r"\bFUNCEME\b", "Fundação Cearense de Meteorologia e Recursos Hídricos - FUNCEME"),
    (r"\bFUNECE\b", "Fundação Universidade Estadual do Ceará - FUNECE"),
    (r"cultura\s+do\s+cear", "Secretaria da Cultura do Ceará - SECULT/CE"),
    (r"\bSEDUC\b|ind[íi]gena", "Secretaria da Educação do Ceará - SEDUC/CE"),
    (r"agente\s+penitenci", "Secretaria da Justiça do Ceará - SEJUS/CE"),
    (r"guarda\s+municipal.*defesa\s+civil", "Prefeitura Municipal de Fortaleza/CE"),
    (r"c[âa]mara\s+municipal\s+de\s+itarema", "Câmara Municipal de Itarema/CE"),
    (r"sobral", "Prefeitura Municipal de Sobral/CE"),
    (r"tau[áa]", "Prefeitura Municipal de Tauá/CE"),
    (r"tiangu[áa]", "Prefeitura Municipal de Tianguá/CE"),
    (r"amontada", "Prefeitura Municipal de Amontada/CE"),
    (r"itapipoca", "Prefeitura Municipal de Itapipoca/CE"),
]


def _limpo(texto):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto))).strip()


def _sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def _chave(texto):
    return re.sub(r"[^a-z0-9]+", " ", _sem_acento(texto or "").lower()).strip()


def e_concurso(nome):
    return bool(_E_CONCURSO.search(nome or "")) and not _NAO_E_CONCURSO.search(nome or "")


def grupo(nome):
    """O nome do concurso sem o "– 2a parte": as partes são do mesmo concurso."""
    return _PARTE.sub("", nome).strip(" –-")


def orgao(nome):
    for padrao, titulo in _ORGAOS:
        if re.search(padrao, nome, re.I):
            return titulo
    nome = re.sub(r"^\s*concurso\s+(p[úu]blico\s+)?(para\s+|da\s+|do\s+|de\s+)?", "", nome, flags=re.I)
    return re.sub(r"\s*[-–/]?\s*\d{4}.*$", "", nome).strip(" -–") or nome


def ler_lista(texto):
    """[(url, nome)] das páginas de concurso, sem repetir. Os posts de notícia (com data no endereço)
    só valem quando o texto do link é o nome de um concurso."""
    vistos, saida = set(), []
    for url, nome in re.findall(r'<a\b[^>]*href="(https://www\.cev\.uece\.br/[^"#?]+)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        nome = _limpo(nome)
        if not _PARECE_CONCURSO.search(nome) or re.search(r"/wp-|/feed|/category/|/tag/|/author/", url):
            continue
        url = url if url.endswith("/") else url + "/"
        if url in vistos or url.rstrip("/") + "/" == SITE:
            continue
        vistos.add(url)
        saida.append((url, nome))
    return saida


# A página de um concurso: eventos com data, cada um com os seus PDFs

_DATA = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s*(?:[–-]\s*)?(?:\(\s*\d{1,2}\s*[:h]\s*\d{2}\s*(?:min)?\s*\))?\s*[–-]")
_DEFINITIVO = re.compile(
    r"gabaritos?\s+(?:e\s+(?:a\s+)?grades?\s+de\s+respostas\s+)?(?:oficia(?:l|is)\s+)?definitivos?|"
    r"recursos?\s+questionando\s+o\s+gabarito|an[áa]lise\s+dos\s+recursos|resultado\s+(?:definitivo\s+)?dos\s+recursos|"
    r"grades?\s+definitivas?\s+de\s+respostas",
    re.I,
)
_FORMACAO = re.compile(r"curso\s+de\s+(?:forma[çc][ãa]o|treinamento)|objetiva\s+final|verifica[çc][ãa]o\s+de\s+aprendizagem|prova\s+final|\bCFTP\b|\bCFP\b", re.I)
_CADERNO_1 = re.compile(r"\bgabarito\s*0?1\b", re.I)
_NAO_E_PROVA = re.compile(r"preliminar|definitiv|oficial|grade|respostas|pr[áa]tica|discursiva|reda[çc][ãa]o|t[íi]tulo", re.I)


def eventos(texto):
    """[{"data": "2025-12-08", "texto", "pdfs": [(url, texto do link)]}] na ordem da página."""
    corpo = texto[texto.find("entry-content"):] if "entry-content" in texto else texto
    pedacos, pos = [], 0
    for achado in re.finditer(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', corpo, re.S | re.I):
        pedacos.append((_limpo(corpo[pos:achado.start()]), None))
        pedacos.append((_limpo(achado[2]), html.unescape(achado[1])))
        pos = achado.end()
    pedacos.append((_limpo(corpo[pos:]), None))
    saida, atual = [], None
    for texto_pedaco, url in pedacos:
        partes = re.split(r"(?=\d{2}/\d{2}/\d{4}\s*(?:[–-]\s*)?(?:\(\s*\d{1,2}\s*[:h]\s*\d{2}\s*(?:min)?\s*\))?\s*[–-])", texto_pedaco)
        for parte in partes:
            data = _DATA.match(parte)
            if data:
                atual = {"data": f"{data[3]}-{data[2]}-{data[1]}", "texto": "", "pdfs": []}
                saida.append(atual)
            if atual is not None:
                atual["texto"] = (atual["texto"] + " " + parte).strip()
        if url and atual is not None and url.lower().split("?")[0].endswith(".pdf"):
            atual["pdfs"].append((url, texto_pedaco))
    return saida


def cargo_do_link(texto, evento=""):
    """"68. ARQUITETO – GABARITO 1" -> "ARQUITETO"; "• Gabarito 1" -> o que o título do evento diz
    ("Prova para o cargo de Professor Polivalente"); "Prova Objetiva – Gabarito 1" -> ""."""
    antes, depois = re.split(r"\s*[–-]?\s*(?:•\s*)?(?:caderno\s+(?:de\s+prova|do)?\s*[–-]?\s*|prova\s+(?:de\s+)?)?\(?gabarito\s*0?1\b\)?", texto, maxsplit=1, flags=re.I)
    antes = antes.strip(" (") or depois.strip(" •–-")  # "• GABARITO 1 – CIÊNCIAS DA NATUREZA"
    # "68.", "14 a 42.", "46 e 47.", "Cód 01 –", "02-", "Caderno de Prova –": a numeração da página
    antes = re.sub(r"^[\s•]*(?:c[óo]d(?:igo)?\.?\s*)?\d{1,3}(?:\s*(?:a|e)\s*\d{1,3})?\s*[-.–:]\s*", "", antes, flags=re.I)
    antes = re.sub(r"^caderno\s+de\s+prova\s*[–-]\s*", "", antes, flags=re.I).strip(" •–-")
    if not antes:
        titulo = re.sub(r"^.*?\d{4}\s*(?:\([^)]*\))?\s*[–-]\s*", "", evento.split("•")[0], count=1)
        cargo = re.search(r"\bcargo\s+de\s+(.+)$", titulo, re.I)
        antes = cargo[1] if cargo else ""
    if re.fullmatch(r"(provas?\s+(objetivas?|escritas?|de\s+conhecimentos)|caderno\s+de\s+prova|prova)?", antes.strip(), re.I):
        return ""
    return antes.strip(" •–-")


def ler_pagina(texto):
    """{"titulo", "provas": [{url, texto, cargo, data}], "comunicados": [{url, texto, data}]}."""
    titulo = re.search(r"<title>(.*?)</title>", texto, re.S | re.I)
    titulo = re.sub(r"\s*[-–]\s*Comiss[ãa]o\s+Executiva.*$", "", _limpo(titulo[1]) if titulo else "", flags=re.I)
    provas, comunicados, vistos = [], [], set()
    for evento in eventos(texto):
        formacao = bool(_FORMACAO.search(evento["texto"][:160]))
        definitivo = bool(_DEFINITIVO.search(evento["texto"])) and not _FORMACAO.search(evento["texto"])
        for url, texto_link in evento["pdfs"]:
            if url in vistos:
                continue
            arquivo = url.rsplit("/", 1)[-1]
            if _CADERNO_1.search(texto_link) and not _NAO_E_PROVA.search(texto_link) and not formacao and not _FORMACAO.search(arquivo + " " + texto_link):
                vistos.add(url)
                provas.append({"url": url, "texto": texto_link, "cargo": cargo_do_link(texto_link, evento["texto"]), "data": evento["data"]})
            elif definitivo and re.search(r"comunicado|gab", arquivo + " " + texto_link, re.I) and not re.search(r"preliminar", texto_link, re.I):
                vistos.add(url)
                comunicados.append({"url": url, "texto": texto_link[:120], "data": evento["data"]})
    return {"titulo": titulo, "provas": provas, "comunicados": comunicados}


# O gabarito definitivo dentro do comunicado

_TITULO = re.compile(  # "X - Gabarito 1 (após recursos)", "GABARITO Nº 2 – DEFINITIVO", "X - GABARITO DEFINITIVO 3"
    r"^(?P<antes>.*?)\bGABARITO\s*(?:OFICIAL\s+)?(?:(?P<tipo>DEFINITIVO|PRELIMINAR)\s*)?(?:N[º°o.]*\s*)?0?(?P<numero>[1-4])\b"
    r"\s*[–-]?\s*(?:OFICIAL\s+)?(?P<depois>DEFINITIVO|PRELIMINAR)?",
    re.I,
)
_NUMERO = re.compile(r"^0*(\d{1,3})$")
_RESPOSTA = re.compile(r"^([A-E])$|^(X|NULA|ANULADA|\*)$", re.I)
_NAO_E_CARGO = re.compile(
    r"^(anexo|comunicado|gabaritos?\s|governo|secretaria\s+da\s+ci[êe]ncia|secretaria\s+da\s+ci[êe]ncia|universidade|funda[çc][ãa]o\s+universidade|comiss[ãa]o\s+executiva|"
    r"quest(?:[õo]es|[ãa]o)\b|obs|nota|dia\s+\d|p[áa]gina|\(?\d{1,3}\s*(a|e)\s*\d{1,3}\)?\s+do\b)",
    re.I,
)


def _filas(pagina):
    """As linhas da página: palavras na mesma altura, da esquerda para a direita."""
    linhas = []
    for x0, y0, x1, y1, palavra in sorted(copeve._linhas_do_gabarito(pagina), key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        meio = (y0 + y1) / 2
        if linhas and abs(linhas[-1]["meio"] - meio) < 3:
            linhas[-1]["palavras"].append((x0, y0, x1, y1, palavra))
        else:
            linhas.append({"meio": meio, "palavras": [(x0, y0, x1, y1, palavra)]})
    for linha in linhas:
        linha["palavras"].sort()
        linha["texto"] = " ".join(p[4] for p in linha["palavras"])
    return linhas


def _parece_titulo(texto):
    letras = [c for c in texto if c.isalpha()]
    maiusculas = sum(c.isupper() for c in letras) >= 0.6 * len(letras) if letras else False
    observacao = re.search(r"\bquest(?:[õo]es|[ãa]o)\b|\bresposta|alterad|anulad|ap[óo]s\s+recurso|recursos?\s+(?:interpost|questionand|administrativ)|\d{2}/\d{2}/\d{4}", texto, re.I)
    return (maiusculas or bool(re.match(r"\s*(cargo|c[óo]digo|tabela)\b", texto, re.I))) and len(texto.split()) <= 16 and \
        not _NAO_E_CARGO.match(texto) and not observacao and not texto.rstrip().endswith(".")  # fmt: skip


def _linha_de_cargo(texto):
    """A linha logo acima de um "Gabarito 1" sem nome, mesmo em letras normais ("Professor de Linguagens
    e Códigos - Língua Portuguesa e Inglesa"): curta, começa com maiúscula, não termina em ponto, não é
    observação nem fila de respostas ("B D C Nula A")."""
    palavras = texto.split()
    return 1 <= len(palavras) <= 14 and sum(len(p) >= 3 for p in palavras) >= 2 and texto[:1].isupper() \
        and not texto.rstrip().endswith((".", ":", ";", ",")) and not _NAO_E_CARGO.match(texto) \
        and not _TITULO.search(texto) and not re.search(r"\bquest(?:[õo]es|[ãa]o)\b|\bresposta|alterad|anulad|recurso|\d{2}/\d{2}/\d{4}", texto, re.I)  # fmt: skip


def _cabecalho(linhas):
    """O cargo escrito nas linhas logo acima da tabela ("CÓDIGO 1:", "PESQUISADOR – METEOROLOGIA"):
    as linhas curtas em maiúsculas, de baixo para cima, até a primeira que é texto corrido.
    Devolve o cargo e as páginas onde ele está escrito."""
    boas = []
    for texto, pagina in reversed(linhas):
        if not _parece_titulo(texto):
            break
        boas.insert(0, (texto, pagina))
    return " ".join(t for t, _ in boas).strip(" :–-"), {k for _, k in boas}


def _fila_de_numeros(linha):
    """As palavras da linha, se ela é só de números (pelo menos três): "01 02 03 ... 20"."""
    numeros = [p for p in linha["palavras"] if _NUMERO.match(p[4])]
    return numeros if len(numeros) >= 3 and len(numeros) == len(linha["palavras"]) else []


def _tabela(numeros, debaixo):
    """{número: letra ou None} de uma fila de números e a fila de respostas embaixo, casadas pela posição."""
    saida = {}
    for palavra in debaixo:
        meio = (palavra[0] + palavra[2]) / 2
        perto = min(numeros, key=lambda n: abs((n[0] + n[2]) / 2 - meio))
        resposta = _RESPOSTA.match(palavra[4])
        if abs((perto[0] + perto[2]) / 2 - meio) > 14 or not resposta:
            continue  # o que não se entende fica sem resposta, e a questão fica de fora
        saida[int(_NUMERO.match(perto[4])[1])] = resposta[1].upper() if resposta[1] else None
    return saida


LEITOR_DO_COMUNICADO = 2  # sobe quando ler_gabaritos muda: os comunicados são baixados e lidos de novo


def ler_gabaritos(documento):
    """[{"cargo", "gabarito", "respostas": {n: letra ou None}, "paginas": [k]}] das tabelas de
    gabarito definitivo do comunicado. Só as páginas com "GABARITO" escrito são lidas."""
    blocos, atual, cargo, onde_cargo, acima = [], None, "", set(), []
    for k, pagina in enumerate(documento):
        if not re.search(r"GABARITO", pagina.get_text(), re.I):
            continue
        linhas = _filas(pagina)
        i = 0
        while i < len(linhas):
            linha = linhas[i]
            titulo = _TITULO.search(linha["texto"])
            preliminar = (titulo["tipo"] or titulo["depois"] or "").upper() == "PRELIMINAR" if titulo else False
            if titulo and not preliminar and i + 1 < len(linhas) and _fila_de_numeros(linhas[i + 1]):
                antes = titulo["antes"].strip(" :–-")
                de_cima, onde = _cabecalho(acima)
                anterior = linhas[i - 1] if i > 0 else None
                if not antes and not de_cima and anterior and acima and acima[-1] == (anterior["texto"], k) \
                        and linha["meio"] - anterior["meio"] < 25 and _linha_de_cargo(anterior["texto"]):  # fmt: skip
                    de_cima, onde = anterior["texto"].strip(" :–-"), {k}
                if not antes and not de_cima and titulo["numero"] == "1" and cargo and any(b["cargo"] == cargo and b["gabarito"] == 1 for b in blocos):
                    cargo, onde_cargo = "", set()  # outro "Gabarito 1" sem nome: é de outro cargo, que não se sabe qual
                elif antes or de_cima or titulo["numero"] == "1":
                    cargo, onde_cargo = (antes, {k}) if antes else ((de_cima, onde) if de_cima else (cargo, onde_cargo))
                atual = {"cargo": cargo, "gabarito": int(titulo["numero"]), "respostas": {}, "paginas": sorted(onde_cargo | {k})}
                blocos.append(atual)
                acima = []
                i += 1
                continue
            numeros = _fila_de_numeros(linha)
            debaixo = linhas[i + 1]["palavras"] if i + 1 < len(linhas) else []
            if atual is not None and numeros and debaixo and \
                    sum(bool(_RESPOSTA.match(p[4])) for p in debaixo) >= 0.8 * len(debaixo):  # fmt: skip
                respostas = _tabela(numeros, debaixo)
                if set(respostas) & set(atual["respostas"]):
                    atual = None  # os números recomeçaram sem título: não se sabe de qual cargo é
                else:
                    atual["respostas"].update(respostas)
                    if k not in atual["paginas"]:
                        atual["paginas"].append(k)
                acima = []
                i += 2
                continue
            acima.append((linha["texto"], k))
            i += 1
    return [b for b in blocos if len(b["respostas"]) >= 5 and min(b["respostas"]) == 1 and len(b["respostas"]) >= 0.9 * max(b["respostas"])]


def guardar_paginas_do_gabarito(corpo, destino):
    """Do comunicado baixado, guarda só as páginas das tabelas de gabarito (e a do nome do cargo, quando
    ele ficou na página de antes). O resto, com os nomes dos candidatos, não é guardado.
    Devolve quantas tabelas o comunicado tem."""
    import pymupdf

    with pymupdf.open(stream=corpo, filetype="pdf") as documento:
        blocos = ler_gabaritos(documento)
        paginas = sorted({k for b in blocos for k in b["paginas"]})
        if not blocos:
            return 0
        novo = pymupdf.open()
        for k in paginas:
            novo.insert_pdf(documento, from_page=k, to_page=k)
        destino.parent.mkdir(parents=True, exist_ok=True)
        parcial = destino.with_suffix(".parcial")
        novo.save(parcial)
        novo.close()
        parcial.replace(destino)
    return len(blocos)


def _slug(nome):
    return re.sub(r"\s+", "-", _chave(nome))[:80] or "concurso"


def _nome_local(url, ocupados):
    nome = re.sub(r"[^\w.-]+", "_", urllib.parse.unquote(url.rsplit("/", 1)[-1])) or "arquivo.pdf"
    if not nome.lower().endswith(".pdf"):
        nome += ".pdf"
    while nome in ocupados:
        nome = "_" + nome
    ocupados.add(nome)
    return nome


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa, de cada concurso, as provas do caderno 1 e as páginas de gabarito dos comunicados de
    gabarito definitivo. Pode ser interrompido e retomado: o que já foi baixado não é baixado de novo."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    paginas, vistos = [], set()
    for lista in LISTAS:
        for url, nome in ler_lista(rede.baixar(lista).decode("utf8", "replace")):
            if url not in vistos:
                vistos.add(url)
                paginas.append((url, nome))
    grupos = {}
    for url, nome in paginas:
        grupos.setdefault(grupo(nome), []).append(url)
    avisar(f"CEV-UECE: {len(paginas)} páginas, {len(grupos)} concursos e seleções")
    nomes = list(grupos)[:so] if so else list(grupos)
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "comunicados": 0, "com_gabarito": 0, "falhas": 0, "nao_concurso": 0}
    for n, nome in enumerate(nomes, 1):
        if not e_concurso(nome):
            totais["nao_concurso"] += 1
            continue
        slug = _slug(nome)
        ficha = pasta / "concursos" / f"{slug}.json"
        antes = json.loads(ficha.read_text(encoding="utf8")) if ficha.is_file() else {}
        ja_vistos = {c["url"]: c for c in antes.get("comunicados", [])}
        provas, comunicados, fora = [], [], []
        for url in grupos[nome]:
            try:
                pagina = ler_pagina(rede.baixar(url).decode("utf8", "replace"))
            except urllib.error.HTTPError as erro:
                fora.append({"url": url, "motivo": f"a página não abriu ({erro.code})"})
                totais["falhas"] += 1
                continue
            provas += [p for p in pagina["provas"] if p["url"] not in {x["url"] for x in provas}]
            comunicados += [c for c in pagina["comunicados"] if c["url"] not in {x["url"] for x in comunicados}]
        totais["concursos"] += 1
        if not provas:
            continue
        dados = {"slug": slug, "nome": nome, "paginas": grupos[nome], "banca": BANCA, "provas": [], "comunicados": [], "fora": fora}
        ocupados = set()
        for prova in provas:
            destino = pasta / "pdf" / slug / _nome_local(prova["url"], ocupados)
            item = {**prova, "arquivo": str(destino.relative_to(pasta)), "baixado": destino.is_file()}
            if com_pdf and not item["baixado"]:
                try:
                    item["baixado"] = fgv._baixar_arquivo(prova["url"], destino)
                except (urllib.error.HTTPError, OSError) as erro:
                    fora.append({"url": prova["url"], "motivo": f"o arquivo não abriu ({getattr(erro, 'code', erro)})"})
                totais["falhas"] += not item["baixado"]
            totais["provas"] += item["baixado"]
            dados["provas"].append(item)
        for comunicado in comunicados:
            visto = ja_vistos.get(comunicado["url"])
            if visto and visto.get("leitor") == LEITOR_DO_COMUNICADO and (visto.get("arquivo") is None or (pasta / visto["arquivo"]).is_file()):
                dados["comunicados"].append(visto)  # já visto: não baixa de novo
                if visto.get("arquivo"):
                    ocupados.add(Path(visto["arquivo"]).name)
                totais["comunicados"] += 1
                totais["com_gabarito"] += bool(visto.get("arquivo"))
                continue
            destino = pasta / "pdf" / slug / "gabaritos" / _nome_local(comunicado["url"], ocupados)
            item = {**comunicado, "arquivo": None, "tabelas": 0, "leitor": LEITOR_DO_COMUNICADO}
            if com_pdf:
                try:
                    corpo = rede.baixar(comunicado["url"])
                    if corpo.startswith(b"%PDF"):
                        item["tabelas"] = guardar_paginas_do_gabarito(corpo, destino)
                        item["arquivo"] = str(destino.relative_to(pasta)) if item["tabelas"] else None
                except urllib.error.HTTPError as erro:
                    fora.append({"url": comunicado["url"], "motivo": f"o comunicado não abriu ({erro.code})"})
                    totais["falhas"] += 1
                    continue
                except Exception as erro:  # PDF estragado: o comunicado fica sem tabela
                    fora.append({"url": comunicado["url"], "motivo": f"não deu para ler o comunicado: {type(erro).__name__}"})
            totais["comunicados"] += 1
            totais["com_gabarito"] += bool(item["arquivo"])
            dados["comunicados"].append(item)
        ficha.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf8")
        totais["com_provas"] += 1
        avisar(f"[{n}/{len(nomes)}] {nome}: {len(dados['provas'])} provas, {sum(bool(c['arquivo']) for c in dados['comunicados'])} comunicados com gabarito")
    return totais


# Preparar: ler cada prova baixada uma vez e guardar o resultado ao lado dos PDFs

LEITOR = 4  # sobe quando a leitura muda, para as provas serem lidas de novo

_PALAVRAS_VAZIAS = {"codigo", "cargo", "cargos", "gabarito", "prova", "provas", "para", "nivel", "com", "dos", "das", "ensino", "area"}
_SIGLAS = {"peb": "professor educacao basica"}


def _palavras(texto):
    """As palavras que distinguem um cargo, sem acento, no singular ("anos" e "ano" são a mesma)."""
    saida = set()
    for p in _chave(texto).split():
        for q in _SIGLAS.get(p, p).split():
            if len(q) >= 3 and not q.isdigit() and q not in _PALAVRAS_VAZIAS:
                saida.add(q[:-1] if len(q) > 4 and q.endswith("s") else q)
    return saida


def _semelhanca(a, b):
    """(quanto o nome mais curto cabe no outro, Jaccard). "CIÊNCIAS DA NATUREZA" cabe inteiro em
    "ENSINO FUNDAMENTAL DO 6º AO 9º ANO E ENSINO MÉDIO CIÊNCIAS DA NATUREZA"."""
    pa, pb = _palavras(a), _palavras(b)
    if not pa or not pb:
        return (0.0, 0.0)
    comum = len(pa & pb)
    return (comum / min(len(pa), len(pb)), comum / len(pa | pb))


def tabelas_do_concurso(pasta_banca, concurso, avisar=print):
    """As tabelas de gabarito dos comunicados do concurso, do comunicado mais antigo ao mais novo."""
    import pymupdf

    saida = []
    for comunicado in sorted(concurso.get("comunicados", []), key=lambda c: c["data"]):
        if not comunicado.get("arquivo"):
            continue
        try:
            with pymupdf.open(pasta_banca / comunicado["arquivo"]) as documento:
                saida += [{**b, "data": comunicado["data"]} for b in ler_gabaritos(documento)]
        except Exception as erro:
            avisar(f"   não deu para ler {comunicado['arquivo']}: {type(erro).__name__}: {erro}")
    return saida


def caderno(prova):
    """O número do gabarito a que o caderno pertence. A banca costuma publicar só o 1; os outros trazem o número
    no fim do nome do arquivo ("seduccod01gab4.pdf", "sobral2019c12analisequimicag4.pdf")."""
    achado = re.search(r"(?:gab(?:arito)?|(?<=[a-z])g)[-_]?([1-4])$", Path(prova.get("arquivo") or "").stem.lower())
    return int(achado[1]) if achado else 1


def gabarito_da_prova(prova, tabelas, quantas_provas):
    """A tabela do cargo e do caderno da prova; se o mesmo cargo está em mais de um comunicado, a do mais novo (a
    republicação corrige a anterior). None quando não há como saber qual é."""
    tabelas = [t for t in tabelas if t["gabarito"] == caderno(prova)]
    if not tabelas:
        return None
    if quantas_provas == 1 and len({frozenset(_palavras(t["cargo"])) for t in tabelas}) == 1:
        return tabelas[-1]
    pontos = [_semelhanca(prova.get("cargo", ""), t["cargo"]) for t in tabelas]
    melhor = max(pontos)
    if melhor[0] < 0.6 or melhor[1] < 0.25:
        return None
    escolhidas = [t for t, p in zip(tabelas, pontos) if p == melhor]
    if len({frozenset(_palavras(t["cargo"])) for t in escolhidas}) > 1:
        return None  # dois cargos diferentes empatados ("CÓDIGO 1: X" e "X" são o mesmo)
    return escolhidas[-1]


def _nome_do_cargo(texto):
    texto = re.sub(r"\s+", " ", re.sub(r"\bc[óo]digo\s*\d+\s*:?", " ", texto or "", flags=re.I)).strip(" -–:")
    return nucepe._nome_do_cargo(texto)


def _cargo_do_concurso(nome):
    achado = re.search(r"\bpara\s+(?:o\s+cargo\s+de\s+)?((?:soldado|oficial\s+investigador\s+de\s+pol[íi]cia|agente\s+penitenci[áa]rio|professor)\b)", nome, re.I)
    if achado:
        return achado[1][0].upper() + achado[1][1:]
    return "Agente Penitenciário" if re.search(r"agente\s+penitenci", nome, re.I) else ""


def preparar_uma(pasta_banca, concurso, prova, tabela):
    """Lê uma prova e grava lidas/<concurso>/<arquivo>.json (figuras em lidas/imagens)."""
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    lida = nucepe.ler_prova(pasta_banca / prova["arquivo"], recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)))
    titulo, sigla = nucepe.titulo_e_sigla(orgao(concurso["nome"]))
    cargo = _nome_do_cargo(prova.get("cargo")) or _nome_do_cargo((tabela or {}).get("cargo", "")) or _cargo_do_concurso(concurso["nome"])
    respostas = tabela["respostas"] if tabela else None
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": titulo, "sigla": sigla, "cargo_pagina": cargo,
        "orgao_pdf": "", "cargo_pdf": "", "com_texto": lida["com_texto"], "ano": int(prova["data"][:4]),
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
    pasta_banca, concurso, prova, tabela = argumentos
    try:
        return prova["arquivo"], preparar_uma(pasta_banca, concurso, prova, tabela), None
    except Exception as erro:  # um PDF estragado não para as outras provas
        return prova["arquivo"], None, f"{type(erro).__name__}: {erro}"


def preparar(pasta, avisar=print, processos=4):
    """Lê todas as provas baixadas que ainda não foram lidas por esta versão do leitor."""
    from concurrent.futures import ProcessPoolExecutor

    pasta_banca = Path(pasta) / PASTA
    trabalhos = []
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
        tabelas = tabelas_do_concurso(pasta_banca, concurso, avisar)
        quantas = sum(bool(p.get("baixado")) for p in concurso["provas"])
        for prova in pendentes:
            trabalhos.append((pasta_banca, concurso, prova, gabarito_da_prova(prova, tabelas, quantas)))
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
