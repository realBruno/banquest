"""NUCEPE-UESPI (Núcleo de Concursos e Promoção de Eventos da Universidade Estadual do Piauí).

A página de consultas lista os concursos; cada um tem uma página com os documentos em seções
("Prova Escrita Objetiva", "Gabarito Preliminar da Prova Escrita Objetiva", "Gabarito Definitivo
da Prova Escrita Objetiva"...). A prova e o gabarito do mesmo cargo têm o mesmo texto no link
("Agente de Polícia Civil", "Prova Tipo A - Delegado de Polícia Civil"), ou o mesmo nome de arquivo
com "prova" no lugar de "gabarito" (prova_soldado_pm2013.pdf, gabarito_soldado_pm2013.pdf). Quando o
cargo tem vários tipos de prova (A, B, C ou 01, 02), só se usa o primeiro: os outros são as mesmas
questões em outra ordem. Mas "Prova Tipo 4 - Perito Criminal - Biologia" é um cargo: o número é só o
nome do caderno.

A prova: "01." em negrito no começo do enunciado, alternativas "a)" a "e)" (ou "A)"). O gabarito:
uma tabela de "01 B", "02 NULA", "38 *B" (resposta alterada depois dos recursos).

Ficam de fora o que não é concurso (residências, seleções, professor substituto, remoção) e, dos
concursos, os gabaritos preliminares, as provas anuladas, as dissertativas e as didáticas. O
robots.txt (21/12/2026) só fecha a área administrativa do WordPress. Ver PLANO-MAIS-QUESTOES.md.
"""

import html
import json
import re
import shutil
import unicodedata
import urllib.error
import urllib.parse
from pathlib import Path

from programa.fontes import copeve, fgv, rede, ufpr
from programa.regras import pdf

SITE = "https://nucepe.uespi.br/consultas/"
BANCA = "NUCEPE-UESPI"
PASTA = "nucepe"

_E_CONCURSO = re.compile(r"^\s*concurso\s+p[úu]blico", re.I)
_NAO_E_CONCURSO = re.compile(r"resid[êe]n|precept|seletiv|substitut|tempor[áa]ri|remo[çc][ãa]o|credencia", re.I)

# O órgão de cada concurso, pela página (o título da página nem sempre diz o órgão por extenso)
_PM = "Polícia Militar do Piauí - PM/PI"
_BM = "Corpo de Bombeiros Militar do Piauí - CBM/PI"
_PC = "Polícia Civil do Piauí - PC/PI"
_SEJUS = "Secretaria de Justiça do Piauí - SEJUS/PI"
_TERESINA = "Prefeitura Municipal de Teresina/PI"
_TIMON = "Prefeitura Municipal de Timon/MA"
_SESAPI = "Secretaria da Saúde do Piauí - SESAPI"
ORGAOS = {
    "sejus2024": _SEJUS, "sejus2016": _SEJUS, "sejus2009": _SEJUS,
    "pmpi2021": _PM, "pm2013": _PM, "pm2017": _PM,
    "bmpi2023": _BM, "bombeiro2014": _BM, "bombeiro2017": _BM,
    "policia_civil2012": _PC, "civil2018": _PC, "policia_civil2014": _PC,
    "guardamun2018": _TERESINA, "conc_semec2024": _TERESINA, "conc_semec2019": _TERESINA,
    "semec2016": _TERESINA, "semec2014": _TERESINA,
    "preftimon2018": _TIMON, "conc_semedtimon2019": _TIMON,
    "conc_prefcapitaodecampos2019": "Prefeitura Municipal de Capitão de Campos/PI",
    "uespi_adm2023": "Universidade Estadual do Piauí - UESPI",
    "sesapi2017": _SESAPI, "sesapi2013": _SESAPI,
    "fht2016": "Fundação Hospitalar de Teresina - FHT", "fht2015": "Fundação Hospitalar de Teresina - FHT",
    "seduc2014": "Secretaria da Educação do Piauí - SEDUC/PI",
    "pmp2014": "Prefeitura Municipal de Parnarama/MA",
}  # fmt: skip
# Arquivo de outro concurso publicado na página: o órgão vem do nome do arquivo.
_ORGAO_DO_ARQUIVO = [(re.compile(r"semec", re.I), _TERESINA)]


def e_concurso(nome):
    return bool(_E_CONCURSO.match(nome or "")) and not _NAO_E_CONCURSO.search(nome or "")


def _limpo(texto):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto))).strip()


def _sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def ler_lista(texto, url=SITE):
    """[(endereço, nome)] dos concursos e seleções da página de consultas."""
    vistos, saida = set(), []
    for link, nome in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        endereco = urllib.parse.urljoin(url, html.unescape(link).strip())
        nome = _limpo(nome)
        if not re.search(r"/consultas/[\w.-]+\.php$", endereco) or endereco in vistos or not nome:
            continue
        vistos.add(endereco)
        saida.append((endereco, nome))
    return saida


def ler_pagina(texto, url):
    """[{"url", "texto", "secao"}] dos PDFs da página de um concurso, na ordem. "secao" é o último texto
    antes do link, fora de link: o título da seção ("Gabarito Definitivo da Prova Escrita Objetiva"),
    numa linha de tabela ou num parágrafo em negrito, ou a frase antes de "Clique aqui para visualizar"."""
    texto = re.sub(r"<!--.*?-->", " ", texto, flags=re.S)  # trecho desligado da página
    secao, saida, vistos, depois = "", [], set(), 0
    for achado in re.finditer(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        antes = re.split(r"<(?:p|td|tr|div|br|li|h\d|table)\b[^>]*>", texto[depois:achado.start()], flags=re.I)
        depois = achado.end()
        pedacos = [_limpo(a) for a in antes if len(_limpo(a)) >= 6]
        if pedacos:
            secao = pedacos[-1]
        endereco = urllib.parse.urljoin(url, html.unescape(achado[1]).strip())
        if not urllib.parse.urlsplit(endereco).path.lower().endswith(".pdf") or endereco in vistos:
            continue
        vistos.add(endereco)
        saida.append({"url": endereco, "texto": _limpo(achado[2]), "secao": secao})
    return saida


# O que é cada link

_NAO_SERVE = re.compile(
    r"preliminar|provis[óo]ri|anulad|dissertativ|discursiv|did[áa]tic|pr[áa]tica|aptid|desempenho|resultado|homologa|convoca|"
    r"locais|local\s+de|cart[ãa]o|datas\s+de|procedimento|rela[çc][ãa]o\s+(dos|nominal)|aptos|pontua|concorr[êe]ncia|"
    r"aprovad|classificad|comunicado|revoga|reserva|laudo|chamada|matr[íi]cula|edital|aditivo|termo\s+de|inscri",
    re.I,
)


def _arquivo(url):
    return urllib.parse.unquote(urllib.parse.urlsplit(url).path).rstrip("/").split("/")[-1]


def classificar(link):
    """"prova", "gabarito" ou None (o que não serve: preliminar, anulada, dissertativa, edital...)."""
    arquivo = _arquivo(link["url"])
    proprio = f"{arquivo} {link['texto']}"
    # "Prova Escrita Objetiva e Dissertativa": o caderno tem a objetiva (a leitura para na dissertativa).
    secao = re.sub(r"objetivas?\s+e\s+(?:dissertativ|discursiv)\w*", "objetiva", link["secao"], flags=re.I)
    if _NAO_SERVE.search(f"{proprio} {secao}"):
        return None
    if re.search(r"gabarit|garabit", proprio, re.I):
        return "gabarito"
    if re.search(r"gabarit|garabit", link["secao"], re.I) and not re.search(r"prova", arquivo, re.I):
        return "gabarito"  # "07_perito_medico_legal_06062012.pdf" na seção do gabarito definitivo
    if re.search(r"prova", f"{proprio} {link['secao']}", re.I):
        return "prova"
    return None


_TIPO = re.compile(r"\btipo\s*[\"“”']?\s*0*([a-e]|\d{1,2})\b[\"“”']?", re.I)


def tipo_do_link(link):
    """O tipo do caderno, pelo texto do link ou pelo nome do arquivo: "A", "1"... ou None."""
    for texto in (link["texto"], _arquivo(link["url"]).replace("_", " ")):
        achado = _TIPO.search(texto)
        if achado:
            return achado[1].upper()
    return None


def cargo_do_link(texto):
    """O cargo no texto do link, sem "Gabarito de", "Prova Tipo A -" e semelhantes:
    "Prova Tipo A - Delegado de Polícia Civil" -> "Delegado de Polícia Civil";
    "Clique aqui para visualizar o gabarito de soldado" -> "soldado"; "Prova Tipo A" -> ""."""
    t = re.sub(r"^\s*clique\s+aqui\s+para\s+visualizar\b\s*(?:(?:o|a)\s+)?", "", texto, flags=re.I)
    t = re.sub(r"^\s*(?:gabarito|garabito)s?\s+(?:definitivos?\s+|provis[óo]rios?\s+)?(?:d[aeo]s?\s+)?(?:provas?\s+)?"
               r"(?:escritas?\s+objetivas?\s+)?(?:de\s+)?", "", t, flags=re.I)  # fmt: skip
    t = re.sub(r"^\s*provas?\s+(?:escritas?\s+objetivas?\s+)?(?:de\s+)?", "", t, flags=re.I)
    t = _TIPO.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip(" -–")


def _chave(texto):
    return re.sub(r"[^a-z0-9]+", " ", _sem_acento(texto).lower()).strip()


def _grupo(link):
    """O que junta os tipos (A, B...) da mesma prova: o cargo no texto do link ou, quando o link não diz
    ("Clique aqui para visualizar", "Prova Tipo A"), o nome do arquivo sem o tipo."""
    cargo = _chave(cargo_do_link(link["texto"]))
    if cargo:
        return cargo
    return "arquivo " + _chave(_TIPO.sub(" ", re.sub(r"\.pdf$", "", _arquivo(link["url"]), flags=re.I).replace("_", " ")))


def _pasta_do_link(url):
    """A primeira pasta depois de /downloads/ (pmpi2021 e pmpi2021_1 são provas diferentes)."""
    partes = urllib.parse.unquote(urllib.parse.urlsplit(url).path).split("/downloads/", 1)
    resto = partes[1].split("/") if len(partes) == 2 else []
    return resto[0] if len(resto) > 1 else ""


def _preferido(tipos):
    """O tipo que se usa: A ou 1 (ou nenhum); senão, o primeiro."""
    for t in (None, "A", "1"):
        if t in tipos:
            return t
    return sorted(tipos, key=lambda t: (len(t), t))[0]


def _melhor_gabarito(gabaritos):
    """Entre vários gabaritos do mesmo cargo e tipo, o definitivo; empate: o último da página."""
    definitivos = [g for g in gabaritos if re.search(r"definitiv", f"{_arquivo(g['url'])} {g['texto']} {g['secao']}", re.I)]
    return (definitivos or gabaritos)[-1] if gabaritos else None


def parear(links):
    """[{"cargo", "tipo", "prova": link, "gabarito": link ou None}]: cada prova (um tipo por cargo) com
    o seu gabarito definitivo."""
    provas, gabaritos = [], []
    for link in links:
        tipo = classificar(link)
        if tipo == "prova":
            provas.append(link)
        elif tipo == "gabarito":
            gabaritos.append(link)
    grupos = {}
    for p in provas:
        grupos.setdefault((_pasta_do_link(p["url"]), _grupo(p)), []).append(p)
    pares, usados = [], set()
    for (pasta, cargo), lista in grupos.items():
        tipo = _preferido({tipo_do_link(p) for p in lista})
        prova = next(p for p in lista if tipo_do_link(p) == tipo)
        # 1) o mesmo nome de arquivo, com "gabarito" no lugar de "prova"
        nome = _chave(re.sub(r"prova", "gabarito", _arquivo(prova["url"]), flags=re.I))
        candidatos = [g for g in gabaritos if _chave(_arquivo(g["url"])) == nome and _pasta_do_link(g["url"]) == pasta]
        # 2) o mesmo cargo no texto do link, na mesma pasta, e o mesmo tipo (ou sem tipo). Prova sem cargo
        # no link só pega gabarito sem cargo se for a única prova assim na pasta.
        cargo_da_prova = _chave(cargo_do_link(prova["texto"]))
        sem_cargo = sum(1 for p2, g2 in grupos if p2 == pasta and g2.startswith("arquivo "))
        if not candidatos and (cargo_da_prova or sem_cargo == 1):
            candidatos = [g for g in gabaritos if _pasta_do_link(g["url"]) == pasta and _chave(cargo_do_link(g["texto"])) == cargo_da_prova
                          and tipo_do_link(g) in (tipo, None)]  # fmt: skip
        gabarito = _melhor_gabarito([g for g in candidatos if g["url"] not in usados])
        if gabarito:
            usados.add(gabarito["url"])
        pares.append({"cargo": cargo_do_link(prova["texto"]), "tipo": tipo, "prova": prova, "gabarito": gabarito})
    return pares


# Coleta

def _nome_local(url, ocupados):
    nome = re.sub(r"[^\w.-]+", "_", _arquivo(url)) or "arquivo.pdf"
    if nome in ocupados:
        nome = f"{_pasta_do_link(url) or 'raiz'}--{nome}"
    ocupados.add(nome)
    return nome


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa, de cada concurso, as provas objetivas (um tipo por cargo) que têm gabarito definitivo, e
    esses gabaritos. Pode ser interrompido e retomado: o que já foi baixado não é baixado de novo."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    paginas = ler_lista(rede.baixar(SITE).decode("utf8", "replace"))
    avisar(f"NUCEPE-UESPI: {len(paginas)} páginas na lista")
    if so:
        paginas = paginas[:so]
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "sem_gabarito": 0, "falhas": 0, "nao_concurso": 0}
    for n, (url, nome) in enumerate(paginas, 1):
        if not e_concurso(nome):
            totais["nao_concurso"] += 1
            continue
        slug = re.sub(r"\.php$", "", url.rsplit("/", 1)[-1])
        try:
            links = ler_pagina(rede.baixar(url).decode("utf8", "replace"), url)
        except urllib.error.HTTPError as erro:
            avisar(f"[{n}/{len(paginas)}] {nome}: a página não abriu ({erro.code})")
            totais["falhas"] += 1
            continue
        totais["concursos"] += 1
        pares = parear(links)
        if not pares:
            continue
        dados = {"slug": slug, "nome": nome, "url": url, "banca": BANCA, "pares": [], "fora": []}
        ocupados = set()
        for par in pares:
            if not par["gabarito"]:
                dados["fora"].append({"url": par["prova"]["url"], "motivo": "sem gabarito definitivo na página"})
                totais["sem_gabarito"] += 1
                continue
            entrada = {"cargo": par["cargo"], "tipo": par["tipo"]}
            for parte in ("prova", "gabarito"):
                link = par[parte]
                destino = pasta / "pdf" / slug / ("gabaritos" if parte == "gabarito" else "") / _nome_local(link["url"], ocupados)
                item = {**link, "arquivo": str(destino.relative_to(pasta)), "baixado": destino.is_file()}
                if com_pdf:
                    try:
                        item["baixado"] = fgv._baixar_arquivo(link["url"], destino)
                    except urllib.error.HTTPError as erro:
                        dados["fora"].append({"url": link["url"], "motivo": f"o arquivo não abriu ({erro.code})"})
                    except OSError as erro:
                        dados["fora"].append({"url": link["url"], "motivo": f"não deu para guardar: {erro.strerror or erro}"})
                    totais["falhas"] += not item["baixado"]
                entrada[parte] = item
            dados["pares"].append(entrada)
            totais["provas"] += entrada["prova"]["baixado"]
            totais["gabaritos"] += entrada["gabarito"]["baixado"]
        (pasta / "concursos" / f"{slug}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf8")
        totais["com_provas"] += bool(dados["pares"])
        avisar(f"[{n}/{len(paginas)}] {nome}: {len(dados['pares'])} provas com gabarito, {len(dados['fora'])} de fora")
    return totais


# Gabarito

_NUMERO = re.compile(r"^0*(\d{1,3})\*?$")
_RESPOSTA = re.compile(r"^\*?([A-E])\*?$|^(NULA|ANULADA|X|\*)$", re.I)
_CARGO_DO_GABARITO = re.compile(r"\bcargo\s*:\s*(.+)$", re.I)  # "GABARITO - CARGO: ADMINISTRADOR"


def _pares_da_tabela(palavras):
    """[(questão, letra ou None)] da tabela do gabarito. A resposta fica à direita do número, às vezes
    longe (outra célula) e um pouco mais alta ou mais baixa (até 6 pontos). Vale a mais perto, sem
    passar por cima de outra coluna de números; cada resposta serve a um número só."""
    meio = lambda p: (p[1] + p[3]) / 2
    numeros = [p for p in palavras if _NUMERO.match(p[4]) and 0 < int(_NUMERO.match(p[4])[1]) <= 200]
    letras = [p for p in palavras if _RESPOSTA.match(p[4])]
    opcoes = []
    for n in numeros:
        for r in letras:
            if abs(meio(r) - meio(n)) > 6 or r[0] < n[2] - 1:
                continue
            if any(o is not n and abs(meio(o) - meio(n)) <= 6 and n[2] <= o[0] < r[0] for o in numeros):
                continue  # há outra coluna de números no meio: a resposta é de lá
            opcoes.append(((r[0] - n[2]) + 10 * abs(meio(r) - meio(n)), id(n), id(r), n, r))
    usados_n, usados_r, saida = set(), set(), []
    for _, chave_n, chave_r, n, r in sorted(opcoes, key=lambda o: o[0]):
        if chave_n in usados_n or chave_r in usados_r:
            continue
        usados_n.add(chave_n)
        usados_r.add(chave_r)
        letra = _RESPOSTA.match(r[4])
        saida.append((int(_NUMERO.match(n[4])[1]), letra[1].upper() if letra[1] else None))
    return saida


def ler_gabarito(caminho):
    """{"respostas": {questão: letra ou None}, "cargo": texto, "tipo": "A"/"1"/None}, ou None se a
    tabela não se lê (números repetidos com respostas diferentes, ou poucas questões)."""
    import pymupdf

    respostas, cargo, tipo = {}, "", None
    with pymupdf.open(caminho) as documento:
        for pagina in documento:
            palavras = copeve._linhas_do_gabarito(pagina)
            filas = {}
            for x0, y0, x1, y1, texto in palavras:
                filas.setdefault(round((y0 + y1) / 2 / 3), []).append((x0, x1, texto))
            linhas = [" ".join(t for _, _, t in sorted(filas[k])) for k in sorted(filas)]
            for n, linha in enumerate(linhas):
                achado = _CARGO_DO_GABARITO.search(linha)
                if achado and not cargo:
                    cargo = achado[1]
                    # O cargo continua na linha de baixo quando ela não é título nem a tabela
                    seguinte = linhas[n + 1] if n + 1 < len(linhas) else ""
                    if seguinte and seguinte == seguinte.upper() and not re.search(r"\d|data|disciplina|gabarito|altera|recurso", seguinte, re.I):
                        cargo += " " + seguinte
                if tipo is None:
                    achado = _TIPO.search(linha)
                    tipo = achado[1].upper() if achado else None
            for questao, valor in _pares_da_tabela(palavras):
                if questao in respostas and respostas[questao] != valor:
                    return None  # duas tabelas na mesma folha: não dá para saber qual é a do caderno
                respostas[questao] = valor
    if len(respostas) < 5 or sorted(respostas) != list(range(min(respostas), max(respostas) + 1)):
        return None
    return {"respostas": respostas, "cargo": re.sub(r"\s+", " ", cargo).strip(), "tipo": tipo}


# Leitura da prova

_LETRA = re.compile(r"^(\s*)(\*\*)?([A-Ea-e])\)(\*\*)?\s?")
_FIM = re.compile(r"^\s*(prova\s+(escrita\s+)?(dissertativa|discursiva)|quest[õo]es\s+(dissertativas|discursivas)|caderno\s+de\s+rascunho|"
                  r"folha\s+de\s+(rascunho|respostas?)|r\s*a\s*s\s*c\s*u\s*n\s*h\s*o)\b", re.I)  # fmt: skip
_MARCADOR = re.compile(r"^\s*\*\*\s*0*(\d{1,3})\s*(?:[.)–-]\s*\*\*|\*\*\s*[.)–-])")  # "**01.** Sobre...", "**09**. Na frase..."
_MARCADOR_QUESTAO = re.compile(r"^\s*quest[ãa]o\s+0*(\d{1,3})\s*[_\W]*$", re.I)  # "QUESTÃO 55______"
_NUMERO_SEM_NEGRITO = re.compile(r"^\s*(\*\*)?\s*0*(\d{1,3})\s*\.(?!\d)\s*")  # "25. Considerando", "**51. “**Na"


def _numero_do_marcador(item):
    if item.figura:
        return None
    achado = _MARCADOR.match(item.texto)
    if achado:
        return int(achado[1])
    achado = _MARCADOR_QUESTAO.match(item.simples)
    return int(achado[1]) if achado and item.negrito else None
_CAPA_CARGO = re.compile(r"^\s*cargo\s*:\s*(.+?)\s*$", re.I)
_CAPA_DATA = re.compile(r"\bdata\s*:\s*(\d{2})/(\d{2})/(\d{4})", re.I)


def _alternativas_da_questao(itens, inicio, fim):
    """Índices, entre inicio e fim, das linhas que abrem alternativa: a última sequência que começa em
    "a)" (uma lista "a) ... b) ..." no enunciado vem antes das alternativas e fica como texto)."""
    letras = []
    for k in range(inicio, fim):
        item = itens[k]
        if item.figura:
            continue
        achado = _LETRA.match(item.texto)
        if achado and (achado[2] or not achado[4]):
            letras.append((k, achado[3].upper()))
    comecos = [n for n, (_, letra) in enumerate(letras) if letra == "A"]
    if not comecos:
        return set()
    sequencia, esperada = [], "A"
    for k, letra in letras[comecos[-1]:]:
        if letra == esperada:
            sequencia.append(k)
            esperada = chr(ord(esperada) + 1)
    return set(sequencia)


def _alternativas_sem_letra(itens, marcador, fim, e_rodape):
    """{índice: letra} quando o PDF perdeu as letras (lista numerada do Word que não vira texto): as
    últimas linhas da questão, todas com o mesmo recuo, maior que o do enunciado. Uma alternativa
    nova começa onde a primeira palavra caberia no fim da linha de cima (se não coube, a linha de
    cima foi quebrada ali e esta é a continuação). Só vale com 4 ou 5."""
    linhas = [k for k in range(marcador + 1, fim) if not e_rodape(itens[k])]
    if not linhas or any(itens[k].figura for k in linhas):
        return {}
    recuo = itens[linhas[-1]].x0
    bloco = []
    for k in reversed(linhas):
        if abs(itens[k].x0 - recuo) > 1.5:
            break
        bloco.insert(0, k)
    if len(bloco) == len(linhas) or recuo < itens[marcador].x0 + 25:
        antes = linhas[len(linhas) - len(bloco) - 1] if len(bloco) < len(linhas) else marcador
        if recuo <= itens[antes].x0 + 8:
            return {}
    direita = max(itens[k].x1 for k in [marcador] + linhas)

    def cabia(anterior, linha):
        palavras = linha.simples.split()
        letra = (linha.x1 - linha.x0) / max(len(linha.simples.strip()), 1)  # largura média de uma letra
        return bool(palavras) and anterior.x1 + letra * (len(palavras[0]) + 1) <= direita

    comecos = [bloco[0]] + [k for anterior, k in zip(bloco, bloco[1:]) if cabia(itens[anterior], itens[k])]
    if len(comecos) not in (4, 5):
        return {}
    return {k: "ABCDE"[n] for n, k in enumerate(comecos)}


def _com_zero(item):
    """O número escrito com o zero na frente: "**01.**", e não "**1.**"."""
    return bool(re.match(r"^\s*\*\*\s*0\d", item.texto))


def _questoes_de_verdade(itens):
    """{índice: número} das linhas que abrem as questões 1, 2, 3...: a sequência mais longa que começa num "01."
    e vai até aparecer outro "01.". As instruções da capa ("01. Você deve receber...", até "14.")
    também são números em negrito, e uma lista "1. ... 2. ..." no enunciado também. A sequência pode
    pular até cinco números; o número que faltou é procurado depois, sem negrito, na margem de uma
    das colunas. Quando as questões vêm com o zero ("01.", "35.") e uma lista do enunciado sem ele
    ("1. Pré-círculo; 2. Pós-círculo"), a lista não interrompe as questões."""
    candidatos = [(k, _numero_do_marcador(i)) for k, i in enumerate(itens) if _numero_do_marcador(i) is not None]
    # Uma lista "1. ... 2. ..." dentro do enunciado fica um pouco recuada em relação ao número da questão
    # de antes, na mesma coluna (bem mais à direita já é a outra coluna, mesmo se a leitura não a separou)
    numerados, anterior = [], None
    for k, n in candidatos:
        item = itens[k]
        if anterior is not None and (anterior.pagina, anterior.coluna) == (item.pagina, item.coluna) and 5 < item.x0 - anterior.x0 < 60:
            continue
        numerados.append((k, n))
        anterior = item
    melhor = _sequencia_mais_longa(numerados)
    if any(n < 10 and _com_zero(itens[k]) for k, n in numerados):
        so_com_zero = _sequencia_mais_longa([(k, n) for k, n in numerados if n >= 10 or _com_zero(itens[k])])
        if len(so_com_zero) > len(melhor):
            melhor = so_com_zero
    if not melhor:
        return {}
    return _completar(itens, melhor)


def _sequencia_mais_longa(numerados):
    """[(índice, número)] da sequência 1, 2, 3... mais longa entre um "1" e o próximo "1"."""
    melhor = []
    for n, (k, numero) in enumerate(numerados):
        if numero != 1:
            continue
        trecho = [(k, 1)]  # do "1" até o próximo "1"
        for k2, numero2 in numerados[n + 1:]:
            if numero2 == 1:
                break
            trecho.append((k2, numero2))
        # A sequência mais longa dentro do trecho, e não a primeira que aparece: um "**06**." perdido
        # ("responder às questões 04 a **06**.") não pode tomar o lugar das questões 4, 5 e 6
        tamanho, antes = [1] * len(trecho), [None] * len(trecho)
        for j in range(1, len(trecho)):
            tamanho[j] = 0
            for i in range(j):
                if tamanho[i] and trecho[i][1] < trecho[j][1] <= trecho[i][1] + 5 and tamanho[i] + 1 > tamanho[j]:
                    tamanho[j], antes[j] = tamanho[i] + 1, i
        fim = max(range(len(trecho)), key=lambda j: tamanho[j])
        sequencia = []
        while fim is not None:
            sequencia.append(trecho[fim])
            fim = antes[fim]
        if len(sequencia) > len(melhor):
            melhor = sequencia[::-1]
    return melhor


def _completar(itens, melhor):
    """Os números que a sequência pulou, procurados sem negrito na margem de uma das colunas."""
    margens = [itens[k].x0 for k, _ in melhor]  # onde começam as questões, nas duas colunas
    achados = dict(melhor)
    for (a, na), (b, nb) in zip(melhor, melhor[1:]):
        esperado = na + 1
        for k in range(a + 1, b):
            if esperado >= nb:
                break
            item = itens[k]
            achado = None if item.figura else _NUMERO_SEM_NEGRITO.match(item.texto)
            if achado and int(achado[2]) == esperado and min(abs(item.x0 - m) for m in margens) <= 3:
                achados[k] = esperado
                esperado += 1
            elif nb == esperado + 1 and str(_numero_do_marcador(item) or "").startswith(str(esperado)):
                achados[k] = esperado  # "QUESTÃO 277" entre a 26 e a 28: erro de digitação na prova
                esperado += 1
    return dict(sorted(achados.items()))


def _ajustar(medidas):
    def ajustar(itens, corpo, leitura):
        marcados = _questoes_de_verdade(itens)
        inicios = set(marcados)
        primeira = itens[min(marcados)].pagina if marcados else 0
        comeco = fgv.onde_comeca(itens, primeira)
        fim_geral = len(itens)
        ultima_questao = max(marcados) if marcados else -1
        for k, item in enumerate(itens):
            fim = None if item.figura or item.pagina < primeira else _FIM.match(item.simples.strip())
            if fim and not (re.search(r"r\s*a\s*s\s*c\s*u\s*n\s*h\s*o", fim[0], re.I) and k < ultima_questao):
                fim_geral = k  # um quadro de "RASCUNHO" no meio da prova não encerra as questões
                break
        def e_rodape(item):
            altura = medidas[item.pagina][1] if item.pagina < len(medidas) else 842
            return not item.figura and re.fullmatch(r"\d{1,3}", item.simples.strip()) and item.y0 > altura * 0.9

        abre, sem_letra = set(), {}
        limites = [k for k in marcados if k < fim_geral] + [fim_geral]
        for a, b in zip(limites, limites[1:]):
            achadas = _alternativas_da_questao(itens, a + 1, b)
            abre |= achadas
            if not achadas:
                sem_letra.update(_alternativas_sem_letra(itens, a, b, e_rodape))
        saida, ultimo = [], 0
        for k, item in enumerate(itens[:fim_geral]):
            if k < comeco:
                continue  # capa e instruções
            if item.figura:
                saida.append(item)
                continue
            if k in inicios:
                # Uma questão que a leitura perdeu (o texto embaralhado por uma tabela) entra vazia, e fica
                # de fora na conferência; sem ela, a leitura pararia ali e perderia todas as seguintes
                for numero in range(ultimo + 1, marcados[k]):
                    saida.append(fgv._Resto(item, f"**{numero}.**"))
                ultimo = marcados[k]
            s = item.simples.strip()
            if e_rodape(item):
                continue  # número da página
            if re.fullmatch(r"[_\s]*", s):
                continue  # linha de separar as questões
            if re.fullmatch(r"r\s*a\s*s\s*c\s*u\s*n\s*h\s*o", s, re.I):
                continue  # o título do quadro de rascunho no meio da prova
            if k in inicios and _MARCADOR_QUESTAO.match(item.simples):
                novo = fgv._Resto(item, f"**QUESTÃO {marcados[k]}**")
                novo.negrito, novo.tamanho = True, min(item.tamanho, 2 * corpo)
                saida.append(novo)
                continue
            marcador = _MARCADOR.match(item.texto)
            if marcador:
                # "**09**." vira "**9.**", como a leitura espera; um "**1.**" que não é questão (uma lista dentro
                # do enunciado) perde o negrito, para não ser tomado por questão
                resto = item.texto[marcador.end():].lstrip()
                saida.append(fgv._Resto(item, f"**{marcados[k]}.** {resto}" if k in inicios else f"{marcador[1]}. {resto}"))
                continue
            if k in inicios:
                achado = _NUMERO_SEM_NEGRITO.match(item.texto)
                resto = item.texto[achado.end():]
                if achado[1]:
                    resto = resto.replace("**", "", 1)  # "**51. “**Na": o negrito aberto antes do número
                saida.append(fgv._Resto(item, f"**{achado[2]}.** {resto}"))
                continue
            if k in sem_letra:
                saida.append(fgv._Resto(item, f"({sem_letra[k]}) {item.texto.lstrip()}"))
                continue
            if k in abre:
                letra = _LETRA.match(item.texto)
                resto = item.texto[letra.end():]
                negrito_aberto = letra[2] and not letra[4]  # "**a) toda em negrito**"
                saida.append(fgv._Resto(item, f"({letra[3].upper()}) " + ("**" if negrito_aberto else "") + resto))
                continue
            saida.append(item)
        saida = fgv.Itens(saida)
        saida.primeiro = 1 if marcados else None  # a sequência das questões sempre começa no 1
        return saida

    return ajustar


def ler_capa(pagina):
    """{"cargo", "data"} da capa: "CARGO: AGENTE DE POLÍCIA CIVIL", "DATA: 10/06/2018". Lidos direto da
    página (a moldura em volta deles vira figura na leitura da prova), com as faixas emendadas."""
    filas = {}
    for x0, y0, x1, y1, palavra in copeve._linhas_do_gabarito(pagina):
        filas.setdefault(round((y0 + y1) / 2 / 3), []).append((x0, palavra))
    cargo, data = "", None
    for k in sorted(filas):
        s = " ".join(p for _, p in sorted(filas[k]))
        achado = _CAPA_CARGO.match(s)
        if achado and not cargo:
            cargo = achado[1]
        achado = _CAPA_DATA.search(s)
        if achado and not data:
            data = f"{achado[3]}-{achado[2]}-{achado[1]}"
    return {"cargo": cargo, "data": data}


def ler_prova(caminho, recortar=None):
    """Questões e capa de uma prova da NUCEPE (o formato de fgv.ler_prova, mais "capa")."""
    import pymupdf

    with pymupdf.open(caminho) as documento:
        medidas = [(p.rect.width, p.rect.height) for p in documento]
        capa = ler_capa(documento[0]) if documento.page_count else {"cargo": "", "data": None}
    lida = fgv.ler_prova(caminho, recortar, _ajustar(medidas))
    junto = lambda s: s.replace("****", "")  # negrito fechado e aberto de novo: um negrito só
    for q in lida["questoes"]:
        q["enunciado"] = junto(q["enunciado"])
        q["alternativas"] = [junto(a) for a in q["alternativas"]]
    lida["textos"] = {k: (junto(c), i) for k, (c, i) in lida["textos"].items()}
    lida["capa"] = capa
    return lida


# Preparar: ler cada prova baixada uma vez e guardar o resultado ao lado dos PDFs

LEITOR = 6  # sobe quando a leitura muda, para as provas serem lidas de novo


def titulo_e_sigla(orgao):
    """"Polícia Civil do Piauí - PC/PI" -> (o mesmo, "PC/PI"); sem sigla: (orgao, "")."""
    achado = re.search(r"\s-\s([A-Z][A-Z/]+)$", orgao)
    return orgao, (achado[1] if achado else "")


def orgao_do_concurso(concurso, arquivo):
    for padrao, orgao in _ORGAO_DO_ARQUIVO:
        if padrao.search(arquivo) and not padrao.search(concurso["slug"]):
            return orgao
    if concurso["slug"] in ORGAOS:
        return ORGAOS[concurso["slug"]]
    # Página nova: o título sem "Concurso Público para (a/o)" e sem o ano e o edital
    nome = re.sub(r"^\s*concurso\s+p[úu]blico\s+(?:para\s+(?:o\s+|a\s+)?|da\s+|do\s+|de\s+)?", "", concurso["nome"], flags=re.I)
    nome = re.sub(r"\s*[-–/]?\s*(edital\b.*|\d{4}.*)$", "", nome, flags=re.I)
    return nome.strip(" -–") or concurso["nome"]


def _nome_do_cargo(texto):
    texto = re.sub(r"\s+", " ", texto or "").strip(" -–")
    if not texto:
        return ""
    if texto == texto.upper() or texto == texto.lower():
        return ufpr.nome_proprio(texto)
    return texto[0].upper() + texto[1:]


def _parecidos(a, b):
    """Dois nomes de cargo falam do mesmo cargo? (metade das palavras, sem acento, em comum)"""
    pa = {p for p in _chave(a).split() if len(p) > 3}
    pb = {p for p in _chave(b).split() if len(p) > 3}
    if not pa or not pb:
        return True  # um deles não diz o cargo: não há como desconfiar
    return len(pa & pb) >= 0.5 * min(len(pa), len(pb))


def preparar_uma(pasta_banca, concurso, par, gabarito):
    """Lê uma prova e grava lidas/<concurso>/<arquivo>.json (figuras em lidas/imagens)."""
    prova = par["prova"]
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    lida = ler_prova(pasta_banca / prova["arquivo"], recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)))
    capa = lida["capa"]
    titulo, sigla = titulo_e_sigla(orgao_do_concurso(concurso, prova["arquivo"]))
    ano = int(capa["data"][:4]) if capa["data"] else None
    if not ano:
        no_nome = re.findall(r"(?<!\d)((?:19|20)\d{2})(?!\d)", f"{concurso['nome']} {concurso['slug']}")
        ano = int(no_nome[-1]) if no_nome else None
    cargo = _nome_do_cargo(par["cargo"]) or _nome_do_cargo((gabarito or {}).get("cargo", "")) or _nome_do_cargo(capa["cargo"])
    respostas = gabarito["respostas"] if gabarito else None
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": titulo, "sigla": sigla, "cargo_pagina": cargo,
        "orgao_pdf": "", "cargo_pdf": capa["cargo"], "com_texto": lida["com_texto"], "ano": ano,
        "codigo": None, "tipo_da_prova": par.get("tipo") or "1",
        "gabarito": {"tipo": par.get("tipo") or "1", "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None,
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


def gabarito_do_par(pasta_banca, par, avisar=print):
    """As respostas do gabarito do par, conferidas: o tipo e o cargo escritos no gabarito têm de bater
    com os da prova. None quando não bate ou não se lê."""
    g = par.get("gabarito")
    if not g or not g.get("baixado"):
        return None
    try:
        lido = ler_gabarito(pasta_banca / g["arquivo"])
    except Exception as erro:  # gabarito estragado: a prova fica sem resposta
        avisar(f"   não deu para ler o gabarito {g['arquivo']}: {type(erro).__name__}: {erro}")
        return None
    if not lido:
        return None
    tipo = par.get("tipo")
    if tipo and lido["tipo"] and lido["tipo"] != tipo and not (tipo.isdigit() and lido["tipo"].isdigit() and int(tipo) == int(lido["tipo"])):
        return None  # o gabarito é de outro caderno
    # O cargo escrito no gabarito só se confere quando nada mais confirma o par: o mesmo nome de arquivo
    # ("prova_pm2017" e "gabarito_pm2017") ou o mesmo número de caderno ("Tipo 04"), que é do cargo.
    url_prova, url_gabarito = par["prova"].get("url", ""), g.get("url", "")
    mesmo_arquivo = bool(url_prova and url_gabarito) and _chave(re.sub(r"prova", "gabarito", _arquivo(url_prova), flags=re.I)) == _chave(_arquivo(url_gabarito))
    mesmo_caderno = bool(tipo and tipo.isdigit() and lido["tipo"] and lido["tipo"].isdigit() and int(tipo) == int(lido["tipo"]))
    if par.get("cargo") and lido["cargo"] and not _parecidos(par["cargo"], lido["cargo"]) and not (mesmo_arquivo or mesmo_caderno):
        return None
    return lido


def _trabalho(argumentos):
    pasta_banca, concurso, par, gabarito = argumentos
    try:
        return par["prova"]["arquivo"], preparar_uma(pasta_banca, concurso, par, gabarito), None
    except Exception as erro:  # um PDF estragado não para as outras provas
        return par["prova"]["arquivo"], None, f"{type(erro).__name__}: {erro}"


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
        for par in concurso["pares"]:
            if par["prova"].get("baixado") and not _ja_lida(pasta_banca, par["prova"]["arquivo"]):
                trabalhos.append((pasta_banca, concurso, par, gabarito_do_par(pasta_banca, par, avisar)))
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
