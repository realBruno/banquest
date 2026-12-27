"""Núcleo de Concursos da UFPR (NC-UFPR): concursos de 2017 em diante, no portal servicos.nc.ufpr.br.

O portal lista os concursos por ano. A página de cada concurso leva à lista de "Provas e gabaritos
definitivos", com um PDF por prova. O gabarito vem dentro da própria prova: a alternativa certa tem
um "►" antes da letra ("►b) Profunda comunhão com a terra."), e a questão anulada traz a nota
"* Questão anulada". A capa diz o órgão, a data e o cargo ("301 – Educador infantil").

Ficam de fora: listas só com gabarito provisório (pode mudar depois dos recursos), residências,
revalidação de diplomas e os concursos de cadetes, que usam a prova do vestibular. O site antigo,
com os concursos de 1995 a 2016, saiu do ar.

O robots.txt do portal só proíbe duas listas de inscritos e planilhas (verificado em 21/12/2026).
Ver PLANO-MAIS-QUESTOES.md.
"""

import html
import json
import re
import shutil
import urllib.error
import urllib.parse
from collections import defaultdict
from datetime import date
from pathlib import Path

from programa.fontes import fgv, rede
from programa.regras import pdf

PORTAL = "https://servicos.nc.ufpr.br/PortalNC/"
ANO = PORTAL + "ConcursosAndamento?ano={}"
CONCURSO = PORTAL + "Concurso?concurso={}"
BANCA = "NC-UFPR"
PASTA = "ufpr"
PRIMEIRO_ANO = 2017

# Conselho tutelar: a prova só habilita para a eleição, não é concurso.
_NAO_E_CONCURSO = re.compile(r"revalida|resid[êe]ncia|coremu|cadete|\bcfo\b|vestibular|p[óo]s-?gradua|conselh\w*\s*(\(a\)\s*)?tutelar",
                             re.I)  # fmt: skip
_PROVISORIO = re.compile(r"provis", re.I)
_OUTRA_VARIACAO = re.compile(r"\b(?:varia[çc][ãa]o|vers[ãa]o|tipo)\s+[\"“]?([B-Z])\b", re.I)


def _limpo(texto):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto))).strip()


# Coleta


def ler_ano(texto):
    """[(código, legenda)] dos concursos da página de um ano, sem a revalidação de diplomas do menu."""
    vistos = {}
    for m in re.finditer(r'href="Concurso\?concurso=([^"#]+)"', texto):
        codigo = html.unescape(m[1]).strip()
        if codigo.upper().startswith("REVALIDA") or codigo in vistos:
            continue
        legenda = re.search(r"<font[^>]*>(.*?)</font>", texto[m.end() : m.end() + 1500], re.S)
        vistos[codigo] = _limpo(legenda[1]) if legenda else ""
    return list(vistos.items())


def ler_concurso(texto, url):
    """Endereços das listas de provas definitivas da página do concurso."""
    listas = []
    for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', texto, re.S):
        endereco = urllib.parse.urljoin(url, html.unescape(m[1]).strip())
        partes = urllib.parse.urlsplit(endereco)
        if not partes.netloc.endswith("nc.ufpr.br") or not partes.path.startswith("/documentos/"):
            continue
        if not re.search(r"\.html?$", partes.path, re.I) or not re.search(r"prova|gabarit", partes.path, re.I):
            continue
        if _PROVISORIO.search(partes.path) or _PROVISORIO.search(_limpo(m[2])):
            continue
        if endereco not in listas:
            listas.append(endereco)
    return listas


def ler_lista_de_provas(texto, url):
    """(título da lista, [{"url", "cargos"}]): um PDF por prova, com os cargos que a usam."""
    titulos = [_limpo(t) for t in re.findall(r"<h[1-4][^>]*>(.*?)</h[1-4]>", texto, re.S)]
    titulo = next((t for t in titulos if t and not re.search(r"provas e gabaritos|clique", t, re.I)), "")
    provas = {}
    for linha in re.findall(r"<tr[^>]*>(.*?)</tr>", texto, re.S | re.I):
        links = re.findall(r'href="([^"]+\.pdf)"', linha, re.I)
        if not links:
            continue
        celulas = [_limpo(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", linha, re.S | re.I)]
        nomes = [c for c in celulas if c and not re.fullmatch(r"[\d./º°n -]+(-\w+)?", c)]
        cargo = max(nomes, key=len) if nomes else ""
        for link in links:
            endereco = urllib.parse.urljoin(url, html.unescape(link).strip())
            provas.setdefault(endereco, [])
            if cargo and cargo not in provas[endereco]:
                provas[endereco].append(cargo)
    return titulo, [{"url": u, "cargos": c} for u, c in provas.items()]


def e_concurso(dados):
    junto = " ".join([dados.get("codigo", ""), dados.get("legenda", "")] + dados.get("titulos", []))
    return not _NAO_E_CONCURSO.search(junto)


def _outra_variacao(cargos):
    """A mesma prova em outra ordem (variação B, C...): fica só a A."""
    return bool(cargos) and all(_OUTRA_VARIACAO.search(c) for c in cargos)


def _nome_local(url, usados):
    """Nome do arquivo na pasta do concurso; se dois endereços têm o mesmo nome, entra a pasta de cima."""
    caminho = urllib.parse.unquote(urllib.parse.urlsplit(url).path).rstrip("/").split("/")
    nome = re.sub(r"[^\w.-]+", "_", caminho[-1]) or "prova.pdf"
    if nome in usados and usados[nome] != url:
        nome = re.sub(r"[^\w.-]+", "_", caminho[-2]) + "-" + nome
    usados[nome] = url
    return nome


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa as listas e as provas definitivas. Pode ser interrompido e retomado."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    codigos = []
    for ano in range(PRIMEIRO_ANO, date.today().year + 2):
        try:
            achados = ler_ano(rede.baixar(ANO.format(ano)).decode("utf8", "replace"))
        except urllib.error.HTTPError:
            continue
        codigos += [(c, legenda) for c, legenda in achados if c not in {x for x, _ in codigos}]
    avisar(f"NC-UFPR: {len(codigos)} concursos de {PRIMEIRO_ANO} em diante")
    if so:
        codigos = codigos[:so]
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "falhas": 0, "nao_concurso": 0, "so_provisorio": 0}
    for n, (codigo, legenda) in enumerate(codigos, 1):
        if not e_concurso({"codigo": codigo, "legenda": legenda}):  # nem abre a página
            avisar(f"[{n}/{len(codigos)}] {codigo}: não é concurso (ou usa a prova do vestibular), fica de fora")
            totais["nao_concurso"] += 1
            continue
        url = CONCURSO.format(urllib.parse.quote(codigo))
        try:
            pagina = rede.baixar(url).decode("utf8", "replace")
        except urllib.error.HTTPError as erro:
            avisar(f"[{n}/{len(codigos)}] {codigo}: a página não abriu ({erro.code})")
            totais["falhas"] += 1
            continue
        dados = {"slug": codigo, "codigo": codigo, "legenda": legenda, "url": url, "banca": BANCA,
                 "listas": ler_concurso(pagina, url), "titulos": [], "provas": [], "fora": []}  # fmt: skip
        if not e_concurso(dados):
            avisar(f"[{n}/{len(codigos)}] {codigo}: não é concurso (ou usa a prova do vestibular), fica de fora")
            totais["nao_concurso"] += 1
            continue
        usados = {}
        for lista in dados["listas"]:
            try:
                titulo, provas = ler_lista_de_provas(rede.baixar(lista).decode("utf8", "replace"), lista)
            except urllib.error.HTTPError:
                dados["fora"].append({"url": lista, "motivo": "a lista não abriu"})
                totais["falhas"] += 1
                continue
            if titulo:
                dados["titulos"].append(titulo)
            for prova in provas:
                if _outra_variacao(prova["cargos"]):
                    continue
                nome = _nome_local(prova["url"], usados)
                destino = pasta / "pdf" / codigo / nome
                entrada = {"arquivo": str(destino.relative_to(pasta)), "origem": prova["url"], "lista": lista,
                           "cargos": prova["cargos"], "baixado": False}  # fmt: skip
                if any(p["origem"] == prova["url"] for p in dados["provas"]):
                    continue
                if com_pdf:
                    try:
                        entrada["baixado"] = fgv._baixar_arquivo(prova["url"], destino)
                    except OSError as erro:
                        dados["fora"].append({"url": prova["url"], "motivo": f"não deu para guardar: {erro.strerror or erro}"})
                    totais["falhas"] += not entrada["baixado"]
                else:
                    entrada["baixado"] = destino.is_file()
                dados["provas"].append(entrada)
        if not e_concurso(dados):  # o título da lista pode dizer o que a página não dizia
            avisar(f"[{n}/{len(codigos)}] {codigo}: não é concurso, fica de fora")
            totais["nao_concurso"] += 1
            continue
        if not dados["listas"] and re.search(r"provis", pagina, re.I):
            totais["so_provisorio"] += 1
        (pasta / "concursos" / f"{codigo}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf8")
        totais["concursos"] += 1
        totais["com_provas"] += bool(dados["provas"])
        totais["provas"] += len(dados["provas"])
        avisar(f"[{n}/{len(codigos)}] {codigo}: {len(dados['listas'])} listas, {len(dados['provas'])} provas")
    return totais


# Leitura

_GRADE = re.compile(r"^\s*\d{1,3}\s*[-–]\s*$")  # "03 - " da folha para anotar as respostas
_CAPA = re.compile(r"^\s*(instru[çc][õo]es|assino declarando.*|nome do candidato|dura[çc][ãa]o desta prova.*)\s*$", re.I)
_CARGO_NA_CAPA = re.compile(r"^\s*\d{3}\s*[–-]\s*\S")  # "501 – Assistente em Administração", em letra grande
_PONTILHADO = re.compile(r"^[\s.]{20,}$")
_NUMERO = re.compile(r"^\s*\*{0,2}\s*0*(\d{1,3})\s*[-–]\s*(?=\S)")  # "*" anulada, "**" resposta alterada
_LETRA = re.compile(r"^\s*(►)?\s*([a-eA-E])\)\s*")
_SO_MARCA = re.compile(r"^\s*►\s*$")
_ANULADA = re.compile(r"^\s*\*?\s*quest[ãa]o\s+anulada", re.I)
_ALTERADA = re.compile(r"^\s*\*{1,2}\s*quest[ãa]o\s+com\s+(a\s+)?resposta\s+alterada", re.I)
_PAGINA = re.compile(r"^\s*\d{1,2}\s*/\s*\d{1,2}\s*$")
_REFERENCIA = re.compile(r"^\s*(?:o|os|a|as)\s+[\w\s,]{1,60}?\s(?:a seguir|abaixo|seguintes?)\s+(?:é|são|serve|servem)\s+(?:de\s+)?refer[êe]ncia", re.I)


def _resto(texto, padrao):
    """O texto da linha sem o começo (número ou letra), com o negrito da linha preservado."""
    comeco = re.match(r"^\s*(\**)", texto)[1]
    sem = re.sub(padrao, "", texto[len(re.match(r"^\s*\**", texto)[0]) :], count=1)
    feito = ("**" if len(comeco) >= 2 else "") + sem.lstrip()
    return re.sub(r"^\*\*\s*\*\*", "", feito).lstrip()  # "**44 -** **Considere" -> "**Considere"


_NUMERO_EM_NEGRITO = re.compile(r"^(\s*)\*\*\s*(\d{1,3}[.)]?)\s*\*\*\s*")
_ASTERISCO = re.compile(r"^\s*\*(?!\*)\s*0*\d")  # "*02 - ..." (no texto sem marcas): a questão foi anulada


def _e_secao(item, corpo):
    """Título de seção ("LÍNGUA PORTUGUESA"): negrito, em maiúsculas, maior que o texto ou centrado."""
    t = item.simples.strip()
    letras = re.sub(r"[^A-Za-zÀ-ÿ]", "", t)
    return (item.negrito and len(letras) >= 4 and t == t.upper() and (item.tamanho >= corpo + 0.8 or item.recuo > 60)
            and not _NUMERO.match(t) and not _LETRA.match(t))  # fmt: skip


def _sem_numero_em_negrito(item):
    """Afirmativa numerada em negrito ("**3.** Na frase..."): o número sai do negrito, para não ser
    tomado pelo número da questão seguinte."""
    if re.fullmatch(r"\d{1,3}[.)]?", item.simples.strip()):
        novo = fgv._Resto(item, item.simples.strip())
        novo.negrito = False
        return novo
    if _NUMERO_EM_NEGRITO.match(item.texto):
        return fgv._Resto(item, _NUMERO_EM_NEGRITO.sub(r"\1\2 ", item.texto, count=1))
    return item


_SO_A_LETRA = re.compile(r"\([A-E]\)\s*")


def _figuras_embaixo_das_letras(itens):
    """Alternativas que são só figura, com as letras lado a lado numa linha e as figuras embaixo:
    cada figura passa para logo depois da sua letra (a letra mais próxima à esquerda)."""
    itens = list(itens)
    k = 0
    while k < len(itens):
        primeira = itens[k]
        if primeira.figura or not _SO_A_LETRA.fullmatch(primeira.texto):
            k += 1
            continue
        j = k + 1
        while (j < len(itens) and not itens[j].figura and _SO_A_LETRA.fullmatch(itens[j].texto)
               and itens[j].pagina == primeira.pagina and abs(itens[j].y0 - primeira.y0) <= 4):  # fmt: skip
            j += 1
        letras = itens[k:j]
        figuras = []
        while (j < len(itens) and itens[j].figura and itens[j].pagina == primeira.pagina
               and itens[j].y0 >= primeira.y0 - 4 and itens[j].y0 - primeira.y1 < 60):  # fmt: skip
            figuras.append(itens[j])
            j += 1
        if len(letras) < 2 or not figuras:
            k += len(letras)
            continue
        donas = defaultdict(list)
        for figura in figuras:
            candidatas = [x for x in letras if x.x0 <= figura.x0 + 15]
            dona = max(candidatas, key=lambda x: x.x0) if candidatas else letras[0]
            donas[id(dona)].append(figura)
        novo = []
        for letra in letras:
            novo += [letra] + sorted(donas[id(letra)], key=lambda f: (f.y0, f.x0))
        itens[k:j] = novo
        k += len(novo)
    return itens


def _aviso(texto):
    """'O texto a seguir é referência para as questões 01 a 03.' no jeito que o leitor entende."""
    t = re.sub(r"\bquest[ãa]o\s+0*(\d{1,3})\b", r"questões \1 a \1", texto.strip())
    return "ATENÇÃO: " + (t if t[-1:] in ".:!" else t + ".")


def _ajustar(marcas, anuladas):
    """Arruma as linhas antes da leitura e anota as alternativas marcadas com "►" e as anuladas."""

    def ajustar(itens, corpo, leitura):
        por_pagina = defaultdict(list)
        for item in itens:
            if not item.figura:
                por_pagina[item.pagina].append(item.simples.strip())
        # Capa (às vezes quase toda em imagem: só o cargo e a duração são texto) e a folha para anotar
        # as respostas.
        fora = {p for p, textos in por_pagina.items()
                if any(_CAPA.match(t) for t in textos) or sum(bool(_GRADE.match(t)) for t in textos) >= 10}  # fmt: skip
        fora |= {i.pagina for i in itens if not i.figura and i.pagina <= 1 and i.tamanho >= 1.6 * corpo
                 and _CARGO_NA_CAPA.match(i.simples)}  # fmt: skip
        # Margem de cada coluna sem os números de linha dos textos (1, 2, 3... mais à esquerda), para o
        # número da questão não parecer recuado.
        margens = {}
        for item in itens:
            if not item.figura and not re.fullmatch(r"\d{1,3}", item.simples.strip()):
                chave = item.pagina, item.coluna
                margens[chave] = min(margens.get(chave, item.x0), item.x0)
        saida, numero, marca_solta = [], None, False
        # Título de seção só no começo ou depois das alternativas: dentro da questão e logo depois de
        # um aviso de texto, a linha em maiúsculas é título do texto.
        pode_ser_secao = True
        com_asterisco = False  # a nota "* Questão anulada" já tem dona (uma questão com "*" no número)
        for item in itens:
            if item.pagina in fora:
                continue
            if item.figura:
                saida.append(item)
                continue
            t = item.simples.strip()
            if not t or _PAGINA.match(t) or _PONTILHADO.match(t) or _ALTERADA.match(t):
                continue
            if _ANULADA.match(t):
                if numero is not None and not com_asterisco:
                    anuladas.add(numero)
                com_asterisco = False
                continue
            if _SO_MARCA.match(t):
                marca_solta = True
                continue
            achado = _NUMERO.match(t)
            primeira = numero is None and item.negrito and int(achado[1]) <= 5 if achado else False
            recuo = item.x0 - margens.get((item.pagina, item.coluna), item.x0)
            if achado and recuo < 8 and (primeira or numero is not None and int(achado[1]) == numero + 1):
                numero = int(achado[1])
                if _ASTERISCO.match(t):
                    anuladas.add(numero)
                    com_asterisco = True
                marcador = fgv._Resto(item, f"**{numero}**")
                marcador.negrito = True
                # Figura ao lado da primeira linha da questão começa acima dela, mas é da questão.
                ao_lado = []
                while (saida and saida[-1].figura and saida[-1].pagina == item.pagina
                       and saida[-1].y0 >= item.y0 - 20 and saida[-1].y1 > item.y1 + 5):  # fmt: skip
                    ao_lado.insert(0, saida.pop())
                saida.append(marcador)
                resto = _resto(item.texto, r"^\*{0,2}\s*0*\d{1,3}\s*[-–]\s*")
                if re.sub(r"[*_\s]", "", resto):
                    saida.append(fgv._Resto(item, resto))
                saida += ao_lado
                marca_solta = pode_ser_secao = False
                continue
            achado = _LETRA.match(t)
            if achado and numero is not None:
                letra = achado[2].upper()
                if achado[1] or marca_solta:
                    marcas[numero].append(letra)
                marca_solta, pode_ser_secao = False, True
                saida.append(fgv._Resto(item, f"({letra}) " + _resto(item.texto, r"^[\s*]*►?[\s*]*[a-eA-E]\)\s*")))
                continue
            if _REFERENCIA.match(t):
                saida.append(fgv._Resto(item, _aviso(t)))
                pode_ser_secao = False
                continue
            if fgv._AVISO.search(t):
                pode_ser_secao = False
            if pode_ser_secao and _e_secao(item, corpo):
                secao = fgv._Resto(item, item.texto)
                secao.tamanho = corpo + 2
                saida.append(secao)
                continue
            saida.append(_sem_numero_em_negrito(item))
        return _figuras_embaixo_das_letras(saida)

    return ajustar


def _sem_espacos(caracteres):
    """Linha da capa escrita com letras espaçadas ("P R E F E I T U R A  M U N I C I P A L"): as
    palavras se separam pela distância maior entre as letras."""
    texto = re.sub(r"\s+", " ", "".join(c["c"] for c in caracteres)).strip()
    letras = [c for c in caracteres if c["c"].strip()]
    if len(letras) < 4:
        return texto
    distancias = sorted(b["bbox"][0] - a["bbox"][2] for a, b in zip(letras, letras[1:]))
    larguras = sorted(c["bbox"][2] - c["bbox"][0] for c in letras)
    comum = distancias[len(distancias) // 2]
    if comum < 0.15 * larguras[len(larguras) // 2]:
        return texto  # escrita normal: as letras de uma palavra se encostam
    palavras = [letras[0]["c"]]
    for a, b in zip(letras, letras[1:]):
        if b["bbox"][0] - a["bbox"][2] > 2 * comum + 2:
            palavras.append("")
        palavras[-1] += b["c"]
    return " ".join(palavras)


_DEPARTAMENTO = re.compile(r"^(pr[óo]-reitoria|secretaria|diretoria|coordena|departamento|n[úu]cleo|superintend)", re.I)
_PEQUENAS = {"de", "da", "do", "das", "dos", "e", "em", "a", "o", "para", "com", "na", "no", "nas", "nos", "à", "às"}
_SIGLAS = {"universidade federal do paraná": "UFPR", "instituto federal do paraná": "IFPR",
           "câmara municipal de curitiba": "CMC", "polícia militar do paraná": "PMPR",
           "polícia civil do paraná": "PCPR", "departamento penitenciário do paraná": "DEPEN-PR"}  # fmt: skip


_NOMES = {"estado do paraná polícia militar": "Polícia Militar do Paraná", "itaipu – binacional": "Itaipu Binacional",
          "itaipu - binacional": "Itaipu Binacional"}  # fmt: skip


def nome_proprio(texto):
    """'PREFEITURA MUNICIPAL DE CAMPO MAGRO' -> 'Prefeitura Municipal de Campo Magro'. Texto que já tem
    minúsculas fica como está (só a primeira letra sobe). A sigla no fim ("... - FAS") fica."""
    texto = re.sub(r"\s+", " ", texto).strip()
    if texto.lower() in _NOMES:
        return _NOMES[texto.lower()]
    sigla = re.search(r"\s[-–]\s*([A-ZÀ-Ý]{2,8})$", texto)
    if sigla:
        return f"{nome_proprio(texto[: sigla.start()])} - {sigla[1]}"
    if texto != texto.upper():
        return texto[:1].upper() + texto[1:]
    palavras = []
    for k, p in enumerate(texto.lower().split(" ")):
        if k and p in _PEQUENAS:
            palavras.append(p)
        else:
            palavras.append("-".join(x[:1].upper() + x[1:] for x in p.split("-")))
    return " ".join(palavras)


def ler_capa(documento):
    """{"orgao", "codigo", "cargo", "data", "ano"} da capa da prova."""
    if not documento.page_count:
        return {"orgao": "", "codigo": None, "cargo": "", "data": None, "ano": None}
    linhas = []
    for bloco in documento[0].get_text("rawdict")["blocks"]:
        for linha in bloco.get("lines", []):
            caracteres = [c for s in linha["spans"] for c in s["chars"]]
            texto = _sem_espacos(caracteres) if caracteres else ""
            if texto:
                linhas.append((round(linha["bbox"][1]), linha["bbox"][0], texto))
    linhas.sort()
    orgao = []
    for _, _, texto in linhas:
        if re.search(r"concurso|^processo\b|edital|prova objetiva|inscri[çc][ãa]o", texto, re.I):
            break
        if orgao and _DEPARTAMENTO.match(texto):
            break
        orgao.append(texto)
    corrido = "\n".join(t for _, _, t in linhas)
    data = re.search(r"prova\s+objetiva\s*[–-]\s*(\d{1,2})/(\d{1,2})/(\d{4})", corrido, re.I) or re.search(
        r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b", corrido
    )
    cargo = re.search(r"^\s*(\d{3})\s*[–-]\s*(\S.*?)\s*$", corrido, re.M)
    return {
        "orgao": " ".join(orgao).strip(),
        "codigo": cargo[1] if cargo else None,
        "cargo": cargo[2] if cargo else "",
        "data": f"{data[3]}-{int(data[2]):02d}-{int(data[1]):02d}" if data else None,
        "ano": int(data[3]) if data else None,
    }


def ler_prova(caminho, recortar=None):
    """Questões, gabarito (das marcas "►") e capa de uma prova do NC-UFPR."""
    import pymupdf

    marcas, anuladas = defaultdict(list), set()
    lida = fgv.ler_prova(caminho, recortar, _ajustar(marcas, anuladas))
    junto = lambda s: s.replace("****", "")  # negrito fechado e aberto de novo: um negrito só
    for q in lida["questoes"]:
        q["enunciado"] = junto(q["enunciado"])
        q["alternativas"] = [junto(a) for a in q["alternativas"]]
    lida["textos"] = {k: (junto(c), i) for k, (c, i) in lida["textos"].items()}
    with pymupdf.open(caminho) as documento:
        lida["capa"] = ler_capa(documento)
    respostas = {}
    for n in sorted(set(marcas) | anuladas):
        if n in anuladas:
            respostas[n] = None
        elif len(set(marcas[n])) == 1:
            respostas[n] = marcas[n][0]
    lida["respostas"] = respostas
    return lida


# Preparar: ler cada prova baixada uma vez e guardar o resultado ao lado dos PDFs

LEITOR = 6  # sobe quando a leitura muda, para as provas serem lidas de novo


def titulo_e_sigla(orgao):
    nome = nome_proprio(orgao)
    sigla = _SIGLAS.get(nome.lower(), "")
    return (f"{nome} - {sigla}" if sigla else nome), sigla


def _cargo(capa, cargos_da_lista):
    cargo = capa["cargo"]
    if cargo and cargo != cargo.upper():
        return nome_proprio(cargo)
    if len(cargos_da_lista) == 1:
        return re.sub(r"^\d{3}\s*[/–-]\s*", "", cargos_da_lista[0]).strip()
    return nome_proprio(cargo) if cargo else (cargos_da_lista[0] if cargos_da_lista else "")


def preparar_uma(pasta_banca, concurso, prova):
    """Lê uma prova e grava lidas/<concurso>/<arquivo>.json (figuras em lidas/imagens)."""
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_banca / prova["arquivo"]
    lida = ler_prova(caminho, recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)))
    capa = lida["capa"]
    titulo, sigla = titulo_e_sigla(capa["orgao"]) if capa["orgao"] else (concurso.get("legenda", ""), "")
    ano = capa["ano"]
    if not ano:
        no_codigo = re.search(r"(20\d{2})", concurso["codigo"])
        ano = int(no_codigo[1]) if no_codigo else None
    respostas = lida["respostas"]
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": titulo, "sigla": sigla,
        "cargo_pagina": _cargo(capa, prova.get("cargos") or []),
        "orgao_pdf": capa["orgao"], "cargo_pdf": capa["cargo"], "com_texto": lida["com_texto"], "ano": ano,
        "codigo": capa["codigo"], "tipo_da_prova": None,
        "gabarito": {"tipo": None, "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None,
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
    pasta_banca, concurso, prova = argumentos
    try:
        return prova["arquivo"], preparar_uma(pasta_banca, concurso, prova), None
    except Exception as erro:  # um PDF estragado não para as outras provas
        return prova["arquivo"], None, f"{type(erro).__name__}: {erro}"


def preparar(pasta, avisar=print, processos=4):
    """Lê todas as provas baixadas que ainda não foram lidas por esta versão do leitor."""
    from concurrent.futures import ProcessPoolExecutor

    pasta_banca = Path(pasta) / PASTA
    trabalhos = []
    for ficha in sorted((pasta_banca / "concursos").glob("*.json")):
        concurso = json.loads(ficha.read_text(encoding="utf8"))
        if not e_concurso(concurso):
            antigas = pasta_banca / "lidas" / concurso.get("slug", "-")
            if concurso.get("slug") and antigas.is_dir():
                shutil.rmtree(antigas)  # lido antes de a regra mudar: não pode chegar aos dados
            continue
        trabalhos += [(pasta_banca, concurso, p) for p in concurso["provas"]
                      if p.get("baixado") and not _ja_lida(pasta_banca, p["arquivo"])]  # fmt: skip
    totais = {"provas": 0, "questoes": 0, "com_gabarito": 0, "sem_texto": 0, "erros": 0}
    if not trabalhos:
        return totais
    with ProcessPoolExecutor(processos) as grupo:
        for n, (arquivo, resultado, erro) in enumerate(grupo.map(_trabalho, trabalhos, chunksize=4), 1):
            if erro:
                totais["erros"] += 1
                avisar(f"   não deu para ler {arquivo}: {erro}")
                continue
            totais["provas"] += 1
            totais["questoes"] += resultado["questoes"]
            totais["com_gabarito"] += resultado["com_gabarito"]
            totais["sem_texto"] += not resultado["com_texto"]
            if n % 50 == 0 or n == len(trabalhos):
                avisar(f"[{n}/{len(trabalhos)}] lidas; {totais['questoes']} questões até aqui")
    return totais
