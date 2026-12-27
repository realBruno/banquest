"""CEPS-UFPA (Centro de Processos Seletivos da Universidade Federal do Pará).

O menu do site (ceps.ufpa.br) lista os concursos de técnico-administrativos das federais do Pará
("TAE UFPA 2023", "TAE UFOPA 2024", "TAE UFRA 2019", "TAE UNIFESSPA 2014"...). A página "Provas e
gabaritos" de cada um traz, para cada cargo, o nome do cargo numa linha e, embaixo, o "Boletim de
questões" (a prova), o gabarito preliminar e o gabarito definitivo. Só vale o definitivo.

Ficam de fora o vestibular (PS), as seleções de alunos, as residências, os concursos de professor e
as provas práticas e de redação. Não há robots.txt (22/12/2026). Ver PLANO-MAIS-QUESTOES.md.
"""

import html
from collections import Counter
import json
import re
import urllib.error
import urllib.parse
from pathlib import Path

import pymupdf

from programa.fontes import fgv, nucepe, rede, ufsc
from programa.regras import pdf

SITE = "https://ceps.ufpa.br/"
BANCA = "CEPS-UFPA"
PASTA = "ceps"

_ORGAOS = {
    "ufpa": "Universidade Federal do Pará - UFPA",
    "ufopa": "Universidade Federal do Oeste do Pará - UFOPA",
    "ufra": "Universidade Federal Rural da Amazônia - UFRA",
    "unifesspa": "Universidade Federal do Sul e Sudeste do Pará - UNIFESSPA",
}
_CONCURSO_NO_MENU = re.compile(r"^TAE\s+(UFPA|UFOPA|UFRA|UNIFESSPA)\s+(20\d\d)$", re.I)
_PAGINA_QUE_NAO = re.compile(r"result|recurso|pr[áa]tic|t[íi]tul|reda[çc]|notas|heteroid|biopsico|demanda|isen", re.I)
_PROVA = re.compile(r"boletim|^\s*provas?\b", re.I)
_FORA = re.compile(r"pr[áa]tic|reda[çc]|discurs|dissert|t[íi]tulos", re.I)


def concursos_do_menu(texto):
    """[(slug, sigla da universidade, ano)] dos concursos de técnicos no menu da página inicial."""
    saida = []
    for href, rotulo in re.findall(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        nome = ufsc._limpo(rotulo)
        achado = _CONCURSO_NO_MENU.match(nome)
        caminho = urllib.parse.urlsplit(html.unescape(href)).path
        slug = caminho.rstrip("/").rsplit("/", 1)[-1]
        if achado and caminho.startswith("/index.php/") and caminho.count("/") == 2 and slug not in [s for s, _, _ in saida]:
            saida.append((slug, achado[1].lower(), int(achado[2])))
    return saida


def paginas_de_provas(texto, base, slug):
    """Páginas do mesmo concurso que falam de provas ou gabaritos (categoria e artigos)."""
    saida = []
    for href, rotulo in re.findall(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        url = urllib.parse.urljoin(base, html.unescape(href).strip())
        caminho = urllib.parse.urlsplit(url).path
        nome = f"{ufsc._limpo(rotulo)} {caminho}"
        if (caminho.startswith(f"/index.php/{slug}/") and re.search(r"prova|gabarit|boletim|prv|gab", nome, re.I)
                and not _PAGINA_QUE_NAO.search(nome) and url.split("#")[0] not in saida):  # fmt: skip
            saida.append(url.split("#")[0])
    return saida


def _numero_do_artigo(url):
    achados = re.findall(r"/(\d+)-", urllib.parse.urlsplit(url).path)
    return int(achados[-1]) if achados else 0


def _pedacos(texto):
    """O conteúdo do artigo em pedaços, na ordem: ("texto", linha) e ("link", url, rótulo)."""
    comeco = texto.find("item-page")
    if comeco >= 0:
        texto = texto[comeco:]
        fim = re.search(r"</article>|<!--\s*fim do conte|id=\"navigation\"|class=\"(?:pager|pagenav)", texto, re.I)
        texto = texto[: fim.start()] if fim else texto
    saida = []
    for parte in re.split(r'(<a\b[^>]*href="[^"]*"[^>]*>.*?</a>)', texto, flags=re.S | re.I):
        link = re.match(r'<a\b[^>]*href="([^"]*)"[^>]*>(.*?)</a>', parte, re.S | re.I)
        if link:
            saida.append(("link", html.unescape(link[1]).strip(), ufsc._limpo(link[2])))
            continue
        parte = re.sub(r"<(?:br|/p|/tr|/li|/h\d|/div|/td|/th)\b[^>]*>", "\n", parte, flags=re.I)
        for linha in html.unescape(re.sub(r"<[^>]+>", " ", parte)).split("\n"):
            linha = re.sub(r"\s+", " ", linha.replace("\xa0", " ")).strip()
            if linha:
                saida.append(("texto", linha))
    return saida


def _e_nome_de_cargo(linha):
    return (len(linha) <= 120 and re.search(r"[A-Za-zÀ-ú]{3}", linha) and not re.match(r"^\(?\d{2}/\d{2}/\d{2,4}", linha)
            and not re.search(r"^(?:cargos?\s+)?(?:de\s+)?n[íi]vel\b|^gabarito\s+n[íi]vel|^cargos\b|publicad|^provas?\s+e\s+gabaritos|"
                              r"^gabaritos?\s+e\s+provas|^t[ée]cnico[\s-]+administrativo\s+(?:em\s+educa[çc][ãa]o\s+)?(?:ufpa|ufopa|ufra|unifesspa)|"
                              r"^acessos|^[úu]ltima\s+atualiza|^est[ãa]o\s+publicad|^destacamos|^na\s+tabela|^\|$", linha, re.I))  # fmt: skip


def ler_pagina(texto, base):
    """[{"cargo", "prova": url, "gabarito": url do definitivo}] da página de provas e gabaritos. O
    cargo é a última linha de texto antes do link da prova; o gabarito definitivo que vem depois é
    dessa prova."""
    linhas, cargo, atual = [], "", None  # atual: a linha da última prova vista (None se ficou de fora)
    for pedaco in _pedacos(texto):
        if pedaco[0] == "texto":
            if _e_nome_de_cargo(pedaco[1]):
                cargo = pedaco[1]
            continue
        _, href, rotulo = pedaco
        url = urllib.parse.urljoin(base, href)
        arquivo = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
        if not arquivo.lower().endswith(".pdf"):
            continue
        nome = f"{rotulo} {arquivo.rsplit('/', 1)[-1]}"
        if _PROVA.search(rotulo) and not re.search(r"gabarit", rotulo, re.I):
            atual = None if _FORA.search(f"{cargo} {nome}") else {"cargo": cargo, "prova": url, "gabarito": None}
            if atual:
                linhas.append(atual)
        elif re.search(r"gabarit", rotulo, re.I) or (re.search(r"/gabaritos?/", arquivo, re.I) and not re.search(r"resultado", rotulo, re.I)):
            if re.search(r"definitiv", nome + arquivo, re.I) and atual is not None and atual["gabarito"] is None:
                atual["gabarito"] = url
    return [linha for linha in linhas if linha["gabarito"]]


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa, de cada concurso, as provas e os gabaritos definitivos. Pode ser interrompido e
    retomado: o que já foi baixado fica."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    concursos = concursos_do_menu(rede.baixar(SITE).decode("utf8", "replace"))
    avisar(f"{BANCA}: {len(concursos)} concursos de técnicos no menu")
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0}
    for n, (slug, sigla, ano) in enumerate(concursos[:so] if so else concursos, 1):
        totais["concursos"] += 1
        inicio = urllib.parse.urljoin(SITE, f"/index.php/{slug}")
        fila, lidas, linhas, fora = [inicio], set(), [], []
        paginas = []
        while fila and len(lidas) < 12:
            url = fila.pop(0)
            if url in lidas:
                continue
            lidas.add(url)
            try:
                texto = rede.baixar(url).decode("utf8", "replace")
            except (urllib.error.URLError, OSError, TimeoutError) as erro:
                fora.append({"url": url, "motivo": f"a página não abriu ({type(erro).__name__})"})
                continue
            paginas.append((url, texto))
            fila += [u for u in paginas_de_provas(texto, url, slug) if u not in lidas]
        # O artigo mais novo vem primeiro: quando o gabarito definitivo foi retificado, vale o dele.
        vistas = set()
        for url, texto in sorted(paginas, key=lambda p: -_numero_do_artigo(p[0])):
            for linha in ler_pagina(texto, url):
                if linha["prova"] not in vistas:
                    vistas.add(linha["prova"])
                    linhas.append(linha)
        if not linhas:
            avisar(f"[{n}] {slug}: sem prova com gabarito definitivo")
            continue
        dados = {"slug": slug, "nome": _ORGAOS[sigla], "sigla": sigla.upper(), "ano": ano, "url": inicio, "banca": BANCA, "linhas": [], "fora": fora}
        ocupados = set()
        for linha in linhas:
            item = {"cargo": linha["cargo"]}
            for parte, sub in (("prova", ""), ("gabarito", "gabaritos/")):
                destino = pasta / "pdf" / slug / f"{sub}{ufsc._nome_local(linha[parte], ocupados)}"
                item[parte] = {"url": linha[parte], "arquivo": str(destino.relative_to(pasta))}
                item[parte]["baixado"] = destino.is_file() or (com_pdf and ufsc._baixar(linha[parte], destino, fora, totais))
            totais["provas"] += item["prova"]["baixado"]
            totais["gabaritos"] += item["gabarito"]["baixado"]
            dados["linhas"].append(item)
        (pasta / "concursos" / f"{slug}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf8")
        totais["com_provas"] += 1
        avisar(f"[{n}] {slug}: {len(linhas)} provas")
    return totais


# Leitura da prova

LEITOR = 4  # sobe quando a leitura muda, para as provas serem lidas de novo

_CAPA = re.compile(r"leia\s+com\s+(?:muita\s+)?aten[çc][ãa]o|instru[çc][õo]es\s+seguintes|boletim\s+de\s+quest[õo]es\s+cont[ée]m", re.I)
_MARQUE = re.compile(r"^marque\s+a\s+[úu]nica\s+alternativa", re.I)
_FIM = re.compile(r"^(?:proposta\s+de\s+reda[çc][ãa]o|prova\s+de\s+reda[çc][ãa]o|reda[çc][ãa]o|(?:folha\s+de\s+)?rascunho|"
                  r"folha\s+de\s+resposta\w*)\W*$", re.I)  # fmt: skip
_LETRA_EM_NEGRITO = re.compile(r"^\s*\*\*\s*\(([A-E])\)\s*\*\*\s*")


def _cabecalhos(textos):
    """Linhas do alto da página que se repetem em muitas páginas (o nome do concurso e do cargo)."""
    paginas = {i.pagina for i in textos}
    vezes = Counter()
    for texto, pagina in {(i.simples.strip(), i.pagina) for i in textos if i.y0 < 130}:
        if re.search(r"[^\W_]{3}", texto):  # "(A)" sozinho no alto de várias páginas é a alternativa, e não o cabeçalho
            vezes[texto] += 1
    minimo = max(3, 0.4 * len(paginas))
    return {id(i) for i in textos if i.y0 < 130 and vezes[i.simples.strip()] >= minimo}


def _e_secao(item, margem, corpo=10):
    """Título de seção ("LÍNGUA PORTUGUESA", "CONHECIMENTOS ESPECÍFICOS"): linha sozinha, em negrito (ou
    maior que o corpo) e maiúsculas, afastada da margem (centralizada)."""
    t = re.sub(r"[*_]", "", item.texto).strip()
    return ((item.negrito or item.tamanho >= corpo + 0.8) and t == t.upper() and 6 <= len(t) <= 70 and not re.search(r"\d", t)
            and ufsc._SECAO.match(t) is not None and item.x0 > margem + 25 and not _FIM.match(t))  # fmt: skip


def _numeros_sem_negrito(itens, linhas, capa, margem):
    """{índice: resto da linha} dos números de questão sem negrito, quando vêm em sequência a partir
    do 1: o "1" sozinho na margem, com o enunciado começando mais à direita na mesma altura, ou o
    "10 No trecho..." grudado, com a linha de baixo recuada (o enunciado tem recuo pendente)."""
    candidatos = []
    for k, item in enumerate(itens):
        if item.figura or k in linhas or item.pagina in capa or abs(item.x0 - margem) > 6:
            continue
        ja = re.match(r"^\*\*(?:__)?0*(\d{1,3})(?:__)?\*\*", item.texto.strip())
        if ja:  # o número que já vem em negrito ("**13**", "**__13__**") conta na sequência
            candidatos.append((k, int(ja[1]), None))
            continue
        if item.negrito:
            continue
        seguinte = next((j for j in itens[k + 1 : k + 3] if not j.figura and j.pagina == item.pagina), None)
        if re.fullmatch(r"\s*0*\d{1,3}\s*", item.simples):
            if seguinte is not None and abs(seguinte.y0 - item.y0) < 4 and seguinte.x0 > item.x1 + 3:
                candidatos.append((k, int(item.simples), ""))
            continue
        grudado = re.match(r"^\s*0*(\d{1,3})\s+(\S.*)$", item.texto)
        if grudado and seguinte is not None and seguinte.y0 > item.y0 + 4 and (seguinte.x0 > margem + 10 or _ALTERNATIVA_DA_CEPS.match(seguinte.simples)):
            candidatos.append((k, int(grudado[1]), grudado[2]))
    aceitos, esperado = {}, 1
    for k, n, resto in candidatos:
        if n == esperado:
            if resto is not None:
                aceitos[k] = resto
            esperado += 1
    return aceitos if len(aceitos) >= 5 else {}


_ALTERNATIVA_DA_CEPS = re.compile(r"^\s*(?:\(A\)|I\s*[.)–-])")  # "(A)" ou o "I." da primeira afirmativa


def _numeros_de_pagina(textos, margem):
    """O número da página: só um número, a última linha da página, abaixo de todas as outras e longe da
    margem (o número de questão fica na margem)."""
    saida = set()
    for pagina in {i.pagina for i in textos}:
        da_pagina = [i for i in textos if i.pagina == pagina]
        ultimo = max(da_pagina, key=lambda i: i.y0)
        outros = [i.y1 for i in da_pagina if i is not ultimo]
        if re.fullmatch(r"\s*\d{1,3}\s*", ultimo.simples) and outros and ultimo.y0 > max(outros) + 3 and abs(ultimo.x0 - margem) > 20:
            saida.add(id(ultimo))
    return saida


def _linhas_numeradas_soltas(itens, linhas, capa, margem):
    """({índice: resto da linha} dos números de linha, índices onde começa cada texto). Nas provas de
    2016 e 2018 o número de cada linha do texto fica numa linha própria ("1", com o texto ao lado, na
    mesma altura) ou grudado no começo ("2 em meio a um mundo..."). Só vale uma sequência de 5 ou mais,
    a partir do 1, em linhas seguidas e na mesma coluna, logo depois de um título em negrito ou de um
    aviso (assim o código numerado de uma questão fica como está)."""
    candidatos = []
    for k, item in enumerate(itens):
        if item.figura or item.negrito or k in linhas or item.pagina in capa:
            continue
        if re.fullmatch(r"\s*\d{1,3}\s*", item.simples):
            ao_lado = next((j for j in itens[k + 1 : k + 3] if not j.figura and j.pagina == item.pagina), None)
            if ao_lado is not None and abs(ao_lado.y0 - item.y0) < 4 and ao_lado.x0 > item.x1 + 3:
                candidatos.append((k, int(item.simples), item, ""))
            continue
        grudado = re.match(r"^\s*(\d{1,3})\s+(\S.*)$", item.texto)
        if grudado:
            candidatos.append((k, int(grudado[1]), item, grudado[2]))
    soltos, inicios, sequencia = {}, [], []

    def fechar():
        if len(sequencia) < 5:
            return
        k = sequencia[0][0]
        antes = next((i for i in reversed(itens[max(0, k - 3) : k]) if not i.figura), None)
        if antes is not None and (antes.negrito or fgv._AVISO.search(antes.simples.strip())):
            soltos.update((k, resto) for k, _, _, resto in sequencia)
            inicios.append(k)

    for k, n, item, resto in candidatos:
        anterior = sequencia[-1] if sequencia else None
        seguida = anterior and n == anterior[1] + 1 and abs(item.x0 - sequencia[0][2].x0) <= 8 \
            and (item.pagina > anterior[2].pagina or 0 < item.y0 - anterior[2].y0 < 40)
        if seguida:
            sequencia.append((k, n, item, resto))
            continue
        fechar()
        sequencia = [(k, n, item, resto)] if n == 1 and not resto else []
    fechar()
    return soltos, inicios


def _abre_texto(itens, inicio, margem, corpo):
    """Onde pôr o aviso que abre o texto que começa em itens[inicio], ou None quando um aviso ("Leia o
    texto...") já vem antes. O título em negrito logo acima fica dentro do texto."""
    antes = inicio
    if inicio > 0 and not itens[inicio - 1].figura and itens[inicio - 1].negrito and not _e_secao(itens[inicio - 1], margem, corpo) \
            and not re.match(r"^\s*\d{1,3}\s*$", itens[inicio - 1].simples):
        antes = inicio - 1
    for item in itens[max(0, antes - 4) : antes]:
        if not item.figura and fgv._AVISO.search(item.simples.strip()):
            return None
    return antes


def _ajustar(itens, corpo, leitura):
    """Tira a capa, o cabeçalho repetido de cada página, a instrução "MARQUE A ÚNICA ALTERNATIVA...",
    os números de linha dos textos e tudo da proposta de redação em diante; os títulos de seção viram
    seção; "**(A)**" vira "(A)"."""
    textos = [i for i in itens if not i.figura]
    primeira = min((i.pagina for i in textos), default=0)
    capa = {i.pagina for i in textos if i.pagina == primeira and _CAPA.search(i.simples)}
    marque = min((i.pagina for i in textos if _MARQUE.match(i.simples.strip())), default=primeira)
    capa |= set(range(primeira, marque))  # o quadro das instruções da capa pode virar figura e esconder o texto
    cabecalhos = _cabecalhos([i for i in textos if i.pagina not in capa])
    linhas = ufsc._numeros_de_linha(itens)
    margem = Counter(round(i.x0) for i in textos if i.pagina not in capa).most_common(1)[0][0] if textos else 0
    soltos, inicios = _linhas_numeradas_soltas(itens, linhas, capa, margem)
    alternativas = Counter(round(i.x0) for i in textos if i.pagina not in capa and re.match(r"^\(?[A-E]\)", i.simples.strip()))
    numeros = _numeros_sem_negrito(itens, set(linhas) | set(soltos), capa, alternativas.most_common(1)[0][0] if alternativas else margem)
    rodape = _numeros_de_pagina(textos, margem)
    avisos = {k for k in (_abre_texto(itens, inicio, margem, corpo) for inicio in inicios) if k is not None}
    saida, comecou = [], False
    for k, item in enumerate(itens):
        if item.pagina in capa or id(item) in cabecalhos or id(item) in rodape or soltos.get(k) == "":
            continue
        if k in soltos:
            item = fgv._Resto(item, soltos[k])
        if k in avisos:  # o texto sem "Leia o texto...": um aviso em negrito, que não entra no texto
            aviso = fgv._Resto(item, "ATENÇÃO")
            aviso.negrito, aviso.tamanho = True, corpo
            saida.append(aviso)
            if item.negrito and not item.figura:  # o título do texto fica no texto, não vira seção
                item = fgv._Resto(item, item.texto)
                item.tamanho = corpo
        if k in numeros:
            numero = re.match(r"\s*0*(\d{1,3})", item.simples)[1]
            item = fgv._Resto(item, f"**{numero}**" + (f" {numeros[k]}" if numeros[k] else ""))
            item.negrito = not numeros[k]
        if item.figura:
            saida.append(item)
            continue
        simples = item.simples.strip()
        if comecou and _FIM.match(re.sub(r"[*_]", "", simples)):
            break  # a proposta de redação e as folhas de rascunho do fim
        if _MARQUE.match(simples):
            continue
        if k in linhas:
            if not linhas[k].strip():
                continue
            item = fgv._Resto(item, linhas[k])
        if _e_secao(item, margem, corpo):
            titulo = re.sub(r"[*_]", "", item.texto).strip()
            item = ufsc._como_titulo(fgv._Resto(item, titulo.capitalize()), corpo)
            item.negrito = True
            saida.append(item)
            continue
        sublinhado = re.match(r"^\*\*__(\d{1,3})__\*\*", item.texto.strip())
        if sublinhado:  # "**__23__**": o número também sublinhado
            item = fgv._Resto(item, f"**{sublinhado[1]}**" + item.texto.strip()[sublinhado.end():])
        comecou = comecou or re.match(r"^\*\*0*1\*\*(?:\s|$)", item.texto.strip()) is not None
        letra = _LETRA_EM_NEGRITO.match(item.texto)
        if letra:
            item = fgv._Resto(item, f"({letra[1]}) {item.texto[letra.end():]}")
        saida.append(item)
    saida = fgv.Itens(saida)
    numeros = [int(achado[1]) for i in saida if not i.figura
               for achado in [re.match(r"^\*\*0*(\d{1,3})\*\*(?:\s|$)", i.texto.strip())] if achado]  # fmt: skip
    saida.primeiro = next((n for n, seguinte in zip(numeros, numeros[1:]) if n > 0 and seguinte == n + 1), None)
    return saida


def ler_prova(caminho, recortar=None):
    return fgv.ler_prova(caminho, recortar, _ajustar)


def gabarito_definitivo(caminho):
    """As respostas do gabarito definitivo, ou None quando não se lê ou diz que é preliminar."""
    with pymupdf.open(caminho) as documento:
        lido = ufsc.ler_gabarito(documento) or _gabarito_em_celulas(documento)
    if not lido or (re.search(r"preliminar", lido["texto"], re.I) and not lido["definitivo"]):
        return None
    return lido["respostas"]


_RESPOSTA = re.compile(r"^(?:([A-E])|(?i:ANULADA|ANULADO|NULA|NULO))$")


def _gabarito_em_celulas(documento):
    """Leitura de reserva, pela posição das palavras, para a tabela em que a resposta retificada ocupa
    duas linhas na célula ("B" um pouco acima do número e "(RETIFICADA)" um pouco abaixo). Primeiro
    cada letra vai para o número na mesma linha; a letra que sobra vai para o número sem resposta mais
    perto, à esquerda dela e na mesma célula."""
    respostas = {}
    for pagina in documento:
        palavras = pagina.get_text("words")
        numeros = [w for w in palavras if re.fullmatch(r"0*\d{1,3}", w[4])]
        letras = [w for w in palavras if _RESPOSTA.match(w[4])]

        def meio(w):
            return (w[1] + w[3]) / 2

        def a_esquerda(letra):
            return [n for n in numeros if n[2] <= letra[0] + 1 and letra[0] - n[2] < 150]

        da_pagina, sobra = {}, []
        for letra in letras:
            mesma = [n for n in a_esquerda(letra) if abs(meio(n) - meio(letra)) < 3]
            if mesma:
                numero = max(mesma, key=lambda n: n[2])
                if id(numero) in da_pagina:
                    return None
                da_pagina[id(numero)] = (numero, letra)
            else:
                sobra.append(letra)
        for letra in sobra:
            livres = [n for n in a_esquerda(letra) if id(n) not in da_pagina and abs(meio(n) - meio(letra)) < 14]
            if not livres:
                continue
            numero = min(livres, key=lambda n: (letra[0] - n[2], abs(meio(n) - meio(letra))))
            da_pagina[id(numero)] = (numero, letra)
        for numero, letra in da_pagina.values():
            n = int(numero[4])
            if n in respostas:
                return None
            achado = _RESPOSTA.match(letra[4])
            respostas[n] = achado[1].upper() if achado[1] else None
    if len(respostas) < 5 or sorted(respostas) != list(range(1, max(respostas) + 1)):
        return None
    texto = re.sub(r"\s+", " ", " ".join(p.get_text() for p in documento))
    definitivo = re.search(r"gabarito\s+(?:oficial\s+)?(?:definitivo|final)", texto, re.I) is not None
    return {"respostas": respostas, "texto": texto[:600], "definitivo": definitivo}


def preparar_uma(pasta_banca, concurso, linha):
    """Lê uma prova e grava lidas/<concurso>/<arquivo>.json (figuras em lidas/imagens)."""
    prova = linha["prova"]
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_banca / prova["arquivo"]
    respostas = gabarito_definitivo(pasta_banca / linha["gabarito"]["arquivo"]) if linha["gabarito"].get("baixado") else None
    lida = ler_prova(caminho, recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)))
    titulo, sigla = nucepe.titulo_e_sigla(concurso["nome"])
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": titulo, "sigla": sigla, "cargo_pagina": nucepe._nome_do_cargo(linha["cargo"]),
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
        return linha["prova"]["arquivo"], preparar_uma(pasta_banca, concurso, linha), None
    except Exception as erro:  # um PDF estragado não para as outras provas
        return linha["prova"]["arquivo"], None, f"{type(erro).__name__}: {erro}"


def preparar(pasta, avisar=print, processos=4):
    """Lê todas as provas baixadas que ainda não foram lidas por esta versão do leitor."""
    from concurrent.futures import ProcessPoolExecutor

    pasta_banca = Path(pasta) / PASTA
    trabalhos = []
    for ficha in sorted((pasta_banca / "concursos").glob("*.json")):
        concurso = json.loads(ficha.read_text(encoding="utf8"))
        trabalhos += [(pasta_banca, concurso, linha) for linha in concurso["linhas"]
                      if linha["prova"].get("baixado") and not _ja_lida(pasta_banca, linha["prova"]["arquivo"])]  # fmt: skip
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
