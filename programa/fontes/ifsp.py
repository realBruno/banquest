"""Instituto Federal de São Paulo (IFSP): os concursos que o próprio instituto organiza, para
técnico-administrativos em educação e para professor (docentes).

O site (concursopublico.ifsp.edu.br) é um Drupal. O robots.txt deixa ler as páginas e os arquivos, mas
pede 10 segundos entre um pedido e outro (Crawl-delay: 10): a coleta espera isso.

- /editais: a lista dos editais (às vezes em mais de uma página, "?page=1"). Só contam os editais de
  concurso público: "Edital 52/2022 - Técnico-Administrativos" e "Edital 51/2022 - Docentes". Professor
  substituto, processos seletivos, tutores, mediadores, professor visitante e intérprete temporário
  ficam de fora.
- A página do edital lista as publicações, cada uma com a data: "11/04/2022 - Cadernos de Provas",
  "19/04/2022 - Gabaritos Definitivos Prova Docente". Cada publicação é uma página com os arquivos.
- Baixo só os cadernos (um PDF por cargo ou área) e os gabaritos definitivos. **Não baixo** resultados,
  classificações, listas de inscritos nem convocações (têm nomes de candidatos), nem gabaritos
  preliminares.

O caderno: capa com as orientações; depois "1" grande (Arial Black) e o enunciado, alternativas "(A)" a
"(D)" (às vezes "(E)") em duas colunas; no alto das páginas "Cargo: Administrador – Edital nº 52/2022".
As questões são lidas pelo leitor comum (o da FGV), sem a capa. O PDF quebra palavras com hífen
invisível ("direcio-na"): as partes são juntadas.

O gabarito: um PDF por cargo ("Prova Administrador", "GABARITO – ASSISTENTE EM ADMINISTRAÇÃO") ou um
comunicado com vários ("CARGO: ASSISTENTE EM ADMINISTRAÇÃO"), em tabela: o número da questão e a
letra ("ANULADA": anulada). Um gabarito publicado depois vale mais que um anterior do mesmo cargo.
"""

import difflib
import html
import json
import re
import urllib.error
import urllib.parse
from pathlib import Path

import pymupdf

from programa.fontes import cetrede, fgv, rede, ufsc
from programa.regras import pdf

SITE = "https://concursopublico.ifsp.edu.br"
LISTA = SITE + "/editais"
BANCA = "IFSP"
PASTA = "ifsp"
ORGAO = "Instituto Federal de São Paulo"
PAUSA = 10  # o Crawl-delay do robots.txt
LEITOR = 8

_E_CONCURSO = re.compile(r"t[ée]cnico[s]?[\s-]*administrativ|\bdocentes?\b", re.I)
_NAO_E_CONCURSO = re.compile(
    r"substitut|seletiv|\bPSS\b|visitante|tutor|mediador|colaborador|sele[çc][ãa]o|formador|coordenador|"
    r"int[ée]rprete|tempor[áa]ri|especializad|\bUAB\b",
    re.I,
)
_CADERNOS = re.compile(r"cadernos?\s+de\s+(provas?|quest[õo]es)", re.I)
_GABARITO = re.compile(r"gabarit\w*", re.I)
_DEFINITIVO = re.compile(r"definitiv|retificad|oficia|p[óo]s[\s-]*recurso", re.I)
_NAO_E_CADERNO = re.compile(r"preliminar|desempenho|pr[áa]tic|discursiv|did[áa]tic|t[íi]tulos|resultado|classifica", re.I)
_DATA = re.compile(r"^\s*(\d{2})/(\d{2})/(\d{4})\s*[-–]\s*(.+)$", re.S)
_ARQUIVO = re.compile(r"\.(pdf|zip|rar)$", re.I)


def _texto(trecho):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", trecho))).strip()


def _links(pagina, base):
    """[(endereço completo, texto)] dos links da página, na ordem."""
    saida = []
    for href, dentro in re.findall(r'<a\s[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', pagina, re.S | re.I):
        saida.append((urllib.parse.urljoin(base, html.unescape(href)), _texto(dentro)))
    return saida


def e_concurso(titulo):
    """O edital é de concurso público? ("Edital 52/2022 - Técnico-Administrativos", "Edital 51/2022 - Docentes")"""
    return bool(_E_CONCURSO.search(titulo or "")) and not _NAO_E_CONCURSO.search(titulo or "")


def ler_lista(pagina, base=LISTA):
    """([(endereço, título)] dos editais, endereço da página seguinte da lista ou None)."""
    editais, vistos, seguinte = [], set(), None
    for url, texto in _links(pagina, base):
        caminho = urllib.parse.urlsplit(url).path
        if caminho.startswith("/editais/") and texto and url not in vistos:
            vistos.add(url)
            editais.append((url, texto))
    achado = re.search(r'<a[^>]*?(?:rel="next"|title="[^"]*pr[óo]xim[^"]*")[^>]*?href="([^"]+)"', pagina, re.I) or \
        re.search(r'<a[^>]*?href="([^"]+)"[^>]*?(?:rel="next"|title="[^"]*pr[óo]xim[^"]*")', pagina, re.I)  # fmt: skip
    if achado:
        seguinte = urllib.parse.urljoin(base, html.unescape(achado[1]))
    return editais, seguinte


def ler_edital(pagina, base):
    """As publicações que interessam: {"cadernos": [{url, data, titulo}], "gabaritos": [...]}. A data vem
    como "aaaa-mm-dd"."""
    saida = {"cadernos": [], "gabaritos": []}
    vistos = set()
    for url, texto in _links(pagina, base):
        achado = _DATA.match(texto)
        if not achado or "/arquivos/" not in url or url in vistos:
            continue
        data, titulo = f"{achado[3]}-{achado[2]}-{achado[1]}", achado[4].strip()
        item = {"url": url, "data": data, "titulo": titulo}
        if _CADERNOS.search(titulo) and not _NAO_E_CADERNO.search(titulo):
            saida["cadernos"].append(item)
        elif _GABARITO.search(titulo) and _DEFINITIVO.search(titulo) and not re.search(r"preliminar", titulo, re.I):
            saida["gabaritos"].append(item)
        else:
            continue
        vistos.add(url)
    return saida


def ler_publicacao(pagina, base):
    """Os arquivos (PDF, ZIP ou RAR) de uma publicação: [(endereço, nome)]."""
    saida, vistos = [], set()
    for url, texto in _links(pagina, base):
        caminho = urllib.parse.urlsplit(url).path
        if _ARQUIVO.search(caminho) and "/files/" in caminho and url not in vistos:
            vistos.add(url)
            saida.append((url, urllib.parse.unquote(caminho.rsplit("/", 1)[-1])))
    return saida


def _baixar(url, destino, fora, totais):
    """Grava o PDF; um pacote (ZIP ou RAR) é aberto numa pasta ao lado. [(nome, arquivo relativo à pasta
    do destino)] ou []."""
    try:
        corpo = rede.baixar(url, pausa=PAUSA)
    except (urllib.error.URLError, OSError, TimeoutError) as erro:  # rede.Recusado não entra aqui: a coleta para
        fora.append({"url": url, "motivo": f"o arquivo não abriu ({type(erro).__name__})"})
        totais["falhas"] += 1
        return []
    destino.parent.mkdir(parents=True, exist_ok=True)
    if corpo.startswith(b"%PDF"):
        destino.write_bytes(corpo)
        return [(destino.name, destino.name)]
    pasta = destino.with_suffix("")
    itens = cetrede.extrair(corpo, pasta)
    if not itens:
        fora.append({"url": url, "motivo": "não é PDF nem pacote com PDF"})
        totais["falhas"] += 1
        return []
    return [(nome, f"{pasta.name}/{local}") for nome, local in itens]


def _arquivos(pasta, slug, tipo, publicacoes, com_pdf, fora, totais):
    """Baixa os arquivos das publicações (uma vez só: a lista fica em <tipo>.json) e devolve
    [{url, nome, arquivo, data, publicacao}]."""
    pasta_tipo = pasta / "pdf" / slug / tipo
    lista = pasta_tipo / "arquivos.json"
    if lista.is_file():
        return json.loads(lista.read_text(encoding="utf8"))
    if not com_pdf:
        return []
    saida, ocupados, completo = [], set(), True
    for publicacao in publicacoes:
        try:
            arquivos = ler_publicacao(rede.baixar(publicacao["url"], pausa=PAUSA).decode("utf8", "replace"), publicacao["url"])
        except (urllib.error.URLError, OSError, TimeoutError) as erro:
            fora.append({"url": publicacao["url"], "motivo": f"a página não abriu ({type(erro).__name__})"})
            totais["falhas"] += 1
            completo = False
            continue
        for url, nome in arquivos:
            destino = pasta_tipo / ufsc._nome_local(url, ocupados)
            itens = _baixar(url, destino, fora, totais)
            completo = completo and bool(itens)
            for dentro, local in itens:
                saida.append({"url": url, "nome": dentro, "arquivo": f"pdf/{slug}/{tipo}/{local}",
                              "data": publicacao["data"], "publicacao": publicacao["titulo"]})  # fmt: skip
    if completo:  # com falha, a próxima coleta tenta de novo
        pasta_tipo.mkdir(parents=True, exist_ok=True)
        lista.write_text(json.dumps(saida, ensure_ascii=False), encoding="utf8")
    return saida


def _slug(url):
    return re.sub(r"[^\w-]+", "-", ufsc._sem_acento(urllib.parse.unquote(urllib.parse.urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1])))[:80]


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa, de cada concurso público, os cadernos e os gabaritos definitivos. Pode ser interrompido e
    retomado: o que já foi baixado fica."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    editais, endereco, paginas = [], LISTA, 0
    while endereco and paginas < 30:
        achados, endereco = ler_lista(rede.baixar(endereco, pausa=PAUSA).decode("utf8", "replace"), endereco)
        editais += [e for e in achados if e not in editais]
        paginas += 1
    lista = [(url, titulo) for url, titulo in editais if e_concurso(titulo)]
    avisar(f"{BANCA}: {len(lista)} editais de concurso público, de {len(editais)} na lista")
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0}
    for n, (url, titulo) in enumerate(lista[:so] if so else lista, 1):
        totais["concursos"] += 1
        try:
            edital = ler_edital(rede.baixar(url, pausa=PAUSA).decode("utf8", "replace"), url)
        except (urllib.error.URLError, OSError, TimeoutError) as erro:
            avisar(f"[{n}] {titulo}: a página não abriu ({type(erro).__name__})")
            totais["falhas"] += 1
            continue
        if not edital["cadernos"] or not edital["gabaritos"]:
            avisar(f"[{n}] {titulo}: sem cadernos com gabarito definitivo no site")
            continue
        slug = _slug(url)
        ficha = {"slug": slug, "nome": titulo, "url": url, "banca": BANCA, "linhas": [], "gabaritos": [], "fora": []}
        for item in _arquivos(pasta, slug, "cadernos", edital["cadernos"], com_pdf, ficha["fora"], totais):
            ficha["linhas"].append({"grupo": "cadernos", "data": item["data"], "prova": {**item, "baixado": True}})
        ficha["gabaritos"] = [{**g, "baixado": True} for g in _arquivos(pasta, slug, "gabaritos", edital["gabaritos"], com_pdf, ficha["fora"], totais)]
        totais["provas"] += len(ficha["linhas"])
        totais["gabaritos"] += len(ficha["gabaritos"])
        totais["com_provas"] += bool(ficha["linhas"])
        (pasta / "concursos" / f"{slug}.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf8")
        avisar(f"[{n}] {titulo}: {len(ficha['linhas'])} cadernos, {len(ficha['gabaritos'])} gabaritos")
    return totais


# O gabarito


_RESPOSTA = re.compile(r"^([A-Ea-e]|anulad[ao]s?|nula)\*?$", re.I)  # "D*": gabarito alterado depois dos recursos
_NUMERO = re.compile(r"^\d{1,3}$")
_ROTULO = re.compile(r"^\W*(?:\d{1,2}\.\s*)?(?:cargo\s*:\s*|prova\s+|gabarito\s*(?:definitivo\s*)?[–—-]\s*|[áa]rea\s+de\s+atua[çc][ãa]o\s*:\s*)(?P<nome>.+?)\s*$", re.I)
_NAO_E_NOME = re.compile(r"(?i)gabarit|quest|respost|alternativ|anulad|edital|p[áa]gina|instituto|comiss|portaria|s[íi]tio|retifica|\d|\*")


def _nome_solto(linha):
    """Uma linha só com o nome da área ("Construção Civil"), sem número nem palavra de cabeçalho."""
    return len(linha) <= 60 and re.search(r"[^\W\d_]{3}", linha) is not None and not _NAO_E_NOME.search(linha)


def ler_gabarito(documento):
    """[{rotulo, respostas: {número: letra ou None}}]: um bloco por cargo. O rótulo vem de "CARGO: X",
    "Prova X", "GABARITO – X" ou "ÁREA DE ATUAÇÃO: X"; sem isso, das linhas só com o nome logo acima do
    bloco ("Construção Civil" e a grade "1 B 11 A ..." embaixo); vazio se não houver. Número repetido no
    mesmo bloco abre outro. Com a legenda "* (Questão anulada)", o "*" sozinho é a anulada."""
    linhas, partes = [], []  # partes: (texto, número da linha)
    for pagina in documento:
        for linha in pagina.get_text().splitlines():
            linha = re.sub(r"\s+", " ", linha).strip()
            if linha:
                linhas.append(linha)
                partes += [(p, len(linhas) - 1) for p in ([linha] if _ROTULO.match(linha) else linha.split(" "))]
    asterisco_anula = any(re.match(r"(?i)^\*\s*\(?\s*quest[ãa]o\s+anulada", linha) for linha in linhas)

    def e_resposta(texto):
        return _RESPOSTA.match(texto) or (asterisco_anula and texto == "*")

    blocos, atual, k = [], None, 0
    while k < len(partes):
        parte, n = partes[k]
        rotulo = _ROTULO.match(parte)
        if rotulo and not _RESPOSTA.match(parte):
            atual = {"rotulo": rotulo["nome"], "respostas": {}}
            blocos.append(atual)
        elif _NUMERO.match(parte) and k + 1 < len(partes) and e_resposta(partes[k + 1][0]):
            numero, resposta = int(parte), partes[k + 1][0]
            if atual is None or numero in atual["respostas"]:
                acima = n
                while acima > 0 and n - acima < 3 and _nome_solto(linhas[acima - 1]):
                    acima -= 1
                atual = {"rotulo": " ".join(linhas[acima:n]), "respostas": {}}
                blocos.append(atual)
            resposta = resposta.rstrip("*")
            atual["respostas"][numero] = resposta.upper() if len(resposta) == 1 else None
            k += 1
        k += 1
    return [b for b in blocos if b["respostas"]]


# O caderno ↔ o gabarito

_PALAVRAS_QUE_NAO = {"gabarito", "gabaritos", "definitivo", "defintivo", "definitivos", "prova", "provas", "edital", "de", "da", "do",
                     "das", "dos", "e", "em", "area", "cargo", "caderno", "professor", "ebtt", "ebbt", "pebtt", "final", "oficial"}  # fmt: skip


_ROMANOS = {"1": "i", "2": "ii", "3": "iii", "4": "iv", "5": "v", "6": "vi", "7": "vii", "8": "viii", "9": "ix"}


def _palavras(nome):
    """'gabarito-tec._lab._automacao-edital52-2022_definitivo_0.pdf' -> ['tec', 'lab', 'automacao'].

    O "_0" ou "_3" logo antes do ".pdf" é cópia do mesmo arquivo no site: sai. Um algarismo sozinho no
    meio do nome é o número da área, como em "informatica_2_prova.pdf" e "PED2": vira romano ("ii"),
    para encontrar a "Informática II" e não juntar "PED" com "PED2". O número do cargo ("cargo_3"), o
    do tipo de prova ("tipo 1") e os outros números saem."""
    nome = re.sub(r"(_\d{1,2})?\.(pdf|zip|rar)$", "", ufsc._sem_acento(nome or "").lower())
    nome = re.sub(r"edital\s*n?[º°o.]*\s*\d+\s*[/_-]?\s*\d{4}|\d{3,}|\b(?:cargo|tipo)[\s_-]*\d+", " ", nome)  # "edital52-2022", "edital512022"
    nome = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", nome)  # "ped2" -> "ped 2"
    palavras = [_ROMANOS.get(p, p) for p in re.split(r"[^a-z0-9]+", nome)]
    return [p for p in palavras if p and not p.isdigit() and p not in _PALAVRAS_QUE_NAO]


def _mesma_palavra(x, y):
    """Iguais, uma abreviação da outra ("tec" e "tecnico", três letras ou mais) ou com um erro de
    digitação ("assitente" e "assistente"); "mecanica" e "mecatronica", "eletrica" e "eletronica" não."""
    if x == y or (min(len(x), len(y)) >= 3 and (x.startswith(y) or y.startswith(x))):
        return True
    return min(len(x), len(y)) >= 5 and difflib.SequenceMatcher(None, x, y).ratio() >= 0.9


def parecido(a, b):
    """De 0 a 1, palavra por palavra: quantas palavras de cada nome têm a mesma no outro."""
    pa, pb = _palavras(a), _palavras(b)
    if not pa or not pb:
        return 0.0
    if pa == pb:
        return 1.0
    em_a = sum(any(_mesma_palavra(x, y) for y in pb) for x in pa) / len(pa)
    em_b = sum(any(_mesma_palavra(y, x) for x in pa) for y in pb) / len(pb)
    return 2 * em_a * em_b / (em_a + em_b) if em_a + em_b else 0.0


def gabaritos_do_concurso(pasta_banca, concurso, ler=None):
    """[(nomes, respostas)]: um por cargo. `nomes`: o rótulo e o nome do arquivo. Um gabarito publicado
    depois troca as respostas do mesmo cargo (rótulo ou arquivo parecido). `ler`: o leitor de gabarito
    (o do IFSP, se nenhum)."""
    import pymupdf

    saida = []
    for item in sorted((g for g in concurso["gabaritos"] if g.get("baixado")), key=lambda g: g["data"]):
        caminho = pasta_banca / item["arquivo"]
        try:
            with pymupdf.open(caminho) as documento:
                blocos = (ler or ler_gabarito)(documento)
        except (RuntimeError, ValueError):  # PDF estragado
            continue
        for bloco in blocos:
            nomes = [n for n in (bloco["rotulo"], item["nome"] if len(blocos) == 1 else "") if n]
            if not nomes:
                continue  # um entre vários cargos, sem nome: não dá para saber de quem é
            igual = next((k for k, (outros, respostas) in enumerate(saida)
                          if max(parecido(a, b) for a in nomes for b in outros) >= 0.95
                          and set(respostas) == set(bloco["respostas"])), None)  # fmt: skip
            if igual is None:
                saida.append((nomes, dict(bloco["respostas"])))
            else:
                saida[igual] = (saida[igual][0], {**saida[igual][1], **bloco["respostas"]})
    return saida


def escolher(nomes, gabaritos, numeros=None, minimo=0.8):
    """(respostas, rótulo) do gabarito do caderno, ou (None, motivo). O mais parecido, com folga sobre o
    segundo; o gabarito precisa ter resposta para quase todas as questões lidas."""
    nomes = [n for n in nomes if n]
    notas = []
    for rotulos, respostas in gabaritos:
        if numeros and len(numeros & set(respostas)) < 0.9 * len(numeros):
            continue
        nota = max((parecido(a, b) for a in nomes for b in rotulos), default=0.0)
        notas.append((nota, rotulos[0], respostas))
    notas.sort(key=lambda x: -x[0])
    if not notas:
        return None, f"nenhum gabarito tem as questões de {nomes}"
    melhor = notas[0]
    if melhor[0] >= minimo and (len(notas) == 1 or notas[1][0] < melhor[0] - 0.05 or notas[1][2] == melhor[2]):
        return melhor[2], melhor[1]
    return None, f"nenhum gabarito parece com {nomes} (o mais parecido: {melhor[1]!r}, {melhor[0]:.2f})"


# A leitura


def _titulo_de_secao(item):
    if item.figura:  # figura não tem texto
        return False
    simples = item.simples.strip()
    return item.negrito and len(simples) > 3 and simples == simples.upper() and re.search(r"[A-ZÀ-Ý]{4}", simples) \
        and not re.match(r"^\W*(\d|\(?[A-E]\))", simples)  # fmt: skip


def _ajustar(itens, corpo, leitura):
    """Sem a capa (a primeira página sai quando não tem alternativa "(A)"). Linhas em negrito e
    maiúsculas logo antes de uma questão ("LEGISLAÇÕES, CONHECIMENTOS PEDAGÓGICOS", em duas linhas) são o
    título da seção: ficam maiores, para o leitor comum ver a seção."""
    itens = _letras_a_e(itens)
    capa = [i for i in itens if i.pagina == 0]
    if not any(not i.figura and re.match(r"^\W*\(?A\)", i.simples.strip()) for i in capa):
        itens = [i for i in itens if i.pagina > 0]
    itens = [_sem_espacos_na_letra(i) for i in itens]
    saida = fgv.Itens()
    k = 0
    while k < len(itens):
        j = k
        while j < len(itens) and _titulo_de_secao(itens[j]):
            j += 1
        seguinte = next((i for i in itens[j:] if not i.figura), None)
        if j > k and seguinte is not None and re.match(r"^\W*\d{1,3}\b", seguinte.simples.strip()):
            for item in itens[k:j]:
                titulo = fgv._Resto(item, item.texto)
                titulo.tamanho = corpo + 2
                saida.append(titulo)
            k = j
            continue
        saida.append(itens[k])
        k += 1
    return saida


def _letras_a_e(itens):
    """Nos cadernos antigos (2015), "1. enunciado" todo em negrito e alternativas "a)" a "e)": o número
    fica sozinho em negrito, e as letras viram "(A)" a "(E)", na ordem, depois de cada número (um "c)"
    fora de ordem é parte do enunciado). Caderno que já tem "(A)" fica como está.

    A alternativa que continua na linha de baixo, sem recuo, ganha recuo, para o leitor comum ver que é
    continuação: entre o "a)" e o "e)", sempre; depois do "e)", só se ele não termina em ponto."""
    if any(not i.figura and fgv._ALTERNATIVA.match(i.simples) for i in itens):
        return itens
    saida, esperada, alternativa, ultimo = [], None, None, 0
    em_negrito = False  # o enunciado inteiro está em negrito: ali o negrito não destaca nada
    for item in itens:
        if item.figura:
            saida.append(item)
            continue
        numero = re.match(r"^\s*(\d{1,3})\s*[.)](?:\s+|(?=[^\W\d]|[“\"‘'(]))(.*)$", item.simples) if item.negrito else None
        if not numero and re.match(rf"^\s*\*\*\s*{ultimo + 1}\s*[.)]\s*[^\s*]", item.texto):  # "**13. Sobre a função** ( )": a fórmula não está em negrito
            numero = re.match(r"^\s*(\d{1,3})\s*[.)]\s*(.*)$", item.simples)
        letra = re.match(r"^\s*([a-e])\)\s?", item.simples)
        if numero:  # a linha toda em negrito: só o número fica em negrito, como o leitor comum espera
            esperada, alternativa, ultimo = 0, None, int(numero[1])
            em_negrito = True
            item = fgv._Resto(item, f"**{numero[1]}.** " + re.sub(r"^\W*\d{1,3}\s*[.)]\s*", "", item.texto).replace("**", ""))
        elif re.match(r"^\s*\*\*\s*\d{1,3}\s*[.)]\s*\*\*\s+\S", item.texto):  # "**11.** A teoria semiótica...": só o número em negrito
            esperada, alternativa, em_negrito = 0, None, False
        elif letra and esperada is not None and esperada < 5 and "abcde".index(letra[1]) == esperada:
            item = alternativa = fgv._Resto(item, f"({letra[1].upper()}) " + item.simples[letra.end():])
            esperada += 1
        elif alternativa is not None and item.simples.strip() and not item.negrito and item.recuo <= 6 and item.coluna == alternativa.coluna \
                and (esperada < 5 or (item.pagina == alternativa.pagina and not re.search(r"[.!?;:]\W*$", alternativa.simples.strip()))):  # fmt: skip
            item = alternativa = fgv._Resto(item, item.texto, recuo=max(item.recuo, 10))
        elif item.simples.strip():
            alternativa = None
            if em_negrito and esperada == 0 and "**" in item.texto:
                item = fgv._Resto(item, item.texto.replace("**", ""))
        saida.append(item)
    return saida


def _sem_espacos_na_letra(item):
    """"( A ) texto" (os cadernos de 2023 em diante) -> "(A) texto", como o leitor comum espera."""
    if item.figura:
        return item
    achado = re.match(r"^(\s*)(\*\*)?\(\s+([A-E])\s*\)|^(\s*)(\*\*)?\(([A-E])\s+\)", item.texto)
    if not achado:
        return item
    letra = achado[3] or achado[6]
    negrito = achado[2] or achado[5] or ""
    return fgv._Resto(item, f"{negrito}({letra}){item.texto[achado.end():]}")


def _limpo(texto):
    texto = re.sub(r"\xad\s*", "", texto or "")  # hífen invisível no fim da linha: a palavra continua
    texto = re.sub(r"^\s*\*{4}\s*", "", texto)  # "**(A)**" sem a letra
    return texto.strip()


_CARGO = re.compile(r"^\W*cargo\s*:\s*(?P<cargo>.+?)(?:\s*[–—-]\s*edital.*)?$", re.I)


def cargo_das_paginas(caminho):
    """A linha "Cargo: ..." mais comum nas primeiras páginas (a do alto das páginas de questões)."""
    import pymupdf
    from collections import Counter

    achados = Counter()
    with pymupdf.open(caminho) as documento:
        for pagina in list(documento)[:5]:
            for linha in pagina.get_text().splitlines():
                linha = re.sub(r"\s+", " ", linha).strip()
                if _CARGO.match(linha):
                    achados[linha] += 1 + bool(re.search(r"edital", linha, re.I))
    return achados.most_common(1)[0][0] if achados else ""


def nome_do_cargo(rodape, arquivo, rotulo=""):
    """'Cargo: Professor EBBT/ Área: DIREITO – Edital nº 51/2022' -> 'Professor EBTT – Direito'. Sem
    essa linha, o nome do cargo no gabarito escolhido; sem ele, o nome do arquivo."""
    achado = _CARGO.match(rodape or "")
    if achado:
        cargo = re.sub(r"\bEBBT\b", "EBTT", achado["cargo"])
        partes = [p.strip() for p in re.split(r"\s*/\s*[áa]rea\s*:\s*|\s*[–—-]\s*[áa]rea\s*:\s*", cargo, flags=re.I) if p.strip()]
        return " – ".join(cetrede.nome_do_cargo(p) if p == p.upper() else p for p in partes)
    if rotulo:
        return nome_do_cargo(f"Cargo: {re.sub(r'(?i)^professor\s+ebtt\s*[–—-]\s*', 'Professor EBTT/ Área: ', rotulo)}", arquivo)
    nome = re.sub(r"[_\s]\d+$", "", re.sub(r"\.(pdf|zip|rar)$", "", arquivo or "", flags=re.I))
    return cetrede.nome_do_cargo(re.sub(r"[_\s-]+", " ", nome).strip().upper())


def ano_da_prova(slug, data, feito=""):
    """O site novo republicou editais antigos: neles, a data da publicação é anos depois da prova. Aí vale o ano em que o PDF
    foi feito, se for o do edital ou o seguinte, ou o do próprio edital ("edital-8642015-tecnico-administrativos")."""
    publicado, do_edital = int(data[:4]), re.search(r"(20\d\d)(?!\d)", slug)
    if not do_edital or publicado - int(do_edital[1]) <= 1:
        return publicado
    edital, feito = int(do_edital[1]), re.match(r"D:(\d{4})", feito or "")
    return int(feito[1]) if feito and 0 <= int(feito[1]) - edital <= 1 else edital


def preparar_uma(pasta_banca, concurso, linha, gabaritos):
    """Lê um caderno e grava lidas/<concurso>/cadernos/<arquivo>.json (figuras em lidas/imagens)."""
    prova = linha["prova"]
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_banca / prova["arquivo"]
    lida = fgv.ler_prova(caminho, recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)), ajustar=_ajustar)
    for questao in lida["questoes"]:
        questao["enunciado"] = _limpo(questao["enunciado"])
        questao["alternativas"] = [_limpo(a) for a in questao["alternativas"]]
    numeros = {q["numero"] for q in lida["questoes"]}
    with pymupdf.open(caminho) as documento:
        feito = documento.metadata.get("creationDate")
    rodape = cargo_das_paginas(caminho) or lida.get("cargo_completo") or lida.get("cargo")
    respostas, rotulo = escolher([prova["nome"], nome_do_cargo(rodape, "") if rodape else ""], gabaritos, numeros)
    cargo = nome_do_cargo(rodape, prova["nome"], rotulo if respostas else "")
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": ORGAO, "sigla": "IFSP",
        "cargo_pagina": cargo, "orgao_pdf": "", "cargo_pdf": rodape or "",
        "com_texto": lida["com_texto"], "ano": ano_da_prova(concurso["slug"], linha["data"], feito), "codigo": None, "tipo_da_prova": "1",
        "gabarito": {"tipo": "1", "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None,
        "sem_gabarito": None if respostas else rotulo, "gabarito_de": rotulo if respostas else None,
        "questoes": lida["questoes"],
        "textos": {str(k): {"conteudo": _limpo(c), "imagens": i} for k, (c, i) in lida["textos"].items()},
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
        linhas = cetrede._sem_copias(pasta_banca, concurso["linhas"])
        novas = [l for l in linhas if not _ja_lida(pasta_banca, l["prova"]["arquivo"])]
        if novas:
            gabaritos = gabaritos_do_concurso(pasta_banca, concurso)
            trabalhos += [(pasta_banca, concurso, l, gabaritos) for l in novas]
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
