"""Fundação CEFETMINAS: concursos de institutos federais (IFBA, IFB, IFAM, IFSULDEMINAS...), do CEFET-MG,
de prefeituras e câmaras de Minas Gerais.

O site (concurso5.fundacaocefetminas.org.br) não tem robots.txt (o endereço dá "não encontrado"), o que
vale como permissão. Espero 2 segundos entre um pedido e outro.

- /site/processo_seletivo.aspx: a lista de todos os processos, 9 por página. É uma página ASP.NET: a
  página seguinte vem enviando o formulário da própria página com o botão "»" (um POST, como o navegador
  faz; sem login e sem nenhum dado pessoal).
- Só contam os concursos públicos: o nome diz "concurso"; ou, sem isso no nome, a página do processo diz
  "concurso público". Processos seletivos, vestibulares, cursos técnicos e PSS ficam de fora.
- A página do concurso lista os documentos, cada um com a data: "Caderno de Prova - Matemática",
  "Cadernos de Provas Objetivas TAE" (um ZIP ou RAR com vários), "Gabarito Final da Prova Objetiva -
  PEBTT". Baixo só os cadernos das provas objetivas e os gabaritos finais. **Não baixo** resultados,
  listas de candidatos nem convocações (têm nomes), nem gabaritos preliminares.
- Arquivos de concursos antigos (até 2021, mais ou menos) já não estão no servidor: "não encontrado".
  Ficam anotados e a coleta não insiste neles.

O caderno: capa com as instruções; "QUESTÃO 01" em negrito e alternativas "a)" a "e)" (lidas pelo leitor
comum, o da FGV).

O gabarito tem três formas:
- a tabela que o sistema da fundação gera ("GABARITO CADERNO TIPO"): o cargo ("SUPERIOR - Matemática") e
  linhas "Disciplina, Questão, Resposta, Peso". "1" com o selo vermelho "ANULADA": anulada. Letra
  minúscula: resposta trocada depois dos recursos (vale a letra).
- a tabela com o nível e o cargo em cada linha ("ENSINO MÉDIO | Acompanhante... | Língua Portuguesa | 5 |
  Anulada | 2").
- a folha de respostas desenhada, com a bolinha da resposta pintada (CEFET-MG 2021).
"""

import html
import json
import re
import urllib.error
import urllib.parse
from pathlib import Path

from programa.fontes import cetrede, fgv, rede, ufsc

SITE = "https://concurso5.fundacaocefetminas.org.br"
LISTA = SITE + "/site/processo_seletivo.aspx"
BANCA = "Fundação CEFETMINAS"
PASTA = "cefetminas"
PAUSA = 2
LEITOR = 13
MAXIMO_DE_PAGINAS = 60

_CONCURSO = re.compile(r"concurso", re.I)
_NAO_E_CONCURSO = re.compile(
    r"seletiv|\bPSS\b|vestibular|ingresso|\bPSU\b|gradua[çc][ãa]o|cursos?\s+t[ée]cnicos|\balunos\b|pronera|"
    r"resid[êe]ncia|est[áa]gi|substitut|tempor[áa]ri|monitor de creche",
    re.I,
)
_CONCURSO_NA_PAGINA = re.compile(r"concurso\s+p[úu]blico", re.I)
_CADERNO = re.compile(r"caderno", re.I)
_NAO_E_CADERNO = re.compile(r"dissertativ|discursiv|reda[çc][ãa]o|rascunho|resposta|gabarito|resultado", re.I)
_GABARITO = re.compile(r"gabarit", re.I)
_FINAL = re.compile(r"\bfina(?:l|is)\b|definitiv|retifica|oficial", re.I)
_NAO_E_GABARITO = re.compile(r"preliminar|justificativ|resultado|apura[çc]", re.I)
_DOCUMENTO = re.compile(r'hypDocumento_(\d+)"[^>]*?href="([^"]+)"[^>]*>(.*?)</a>.*?lblData_\1">\s*([^<]+?)\s*<', re.S)
_DATA = re.compile(r"(\d{2})/(\d{2})/(\d{4})")


def _texto(trecho):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", trecho))).strip()


def _campos(pagina):
    """Os campos escondidos do formulário ASP.NET (__VIEWSTATE e companhia)."""
    campos = {}
    for marca in re.findall(r"<input[^>]*>", pagina, re.I):
        nome = re.search(r'name="(__[A-Z]+)"', marca)
        if nome:
            valor = re.search(r'value="([^"]*)"', marca)
            campos[nome[1]] = html.unescape(valor[1]) if valor else ""
    return campos


def ler_lista(pagina, base=LISTA):
    """([(endereço, nome)] dos processos da página, número da página, total de páginas)."""
    processos, vistos = [], set()
    for href, dentro in re.findall(r'<a\s[^>]*?href="([^"]*processo_seletivo_detalhes\.aspx\?id=[^"]+)"[^>]*>(.*?)</a>', pagina, re.S | re.I):
        url, nome = urllib.parse.urljoin(base, html.unescape(href)), _texto(dentro)
        if nome and url not in vistos:
            vistos.add(url)
            processos.append((url, nome))
    atual = re.search(r'lblPaginaAtual"[^>]*>\s*(\d+)', pagina)
    total = re.search(r'lblTotalPaginas"[^>]*>\s*(\d+)', pagina)
    return processos, int(atual[1]) if atual else 1, int(total[1]) if total else 1


def proxima_pagina(pagina):
    """Os dados do formulário que pedem a página seguinte da lista (o botão "»")."""
    botao = re.search(r'<input[^>]*name="([^"]*btnProximo)"[^>]*>', pagina)
    if not botao or "disabled" in botao[0]:
        return None
    return {**_campos(pagina), "__EVENTTARGET": "", "__EVENTARGUMENT": "", botao[1]: "»"}


def e_concurso(nome, pagina=None):
    """O processo é um concurso público? Pelo nome; sem "concurso" no nome, pela página do processo."""
    if _NAO_E_CONCURSO.search(nome or ""):
        return False
    if _CONCURSO.search(nome or ""):
        return True
    return pagina is not None and bool(_CONCURSO_NA_PAGINA.search(_texto(re.sub(r"<(script|style)\b.*?</\1>", " ", pagina, flags=re.S | re.I))))


def ler_concurso(pagina, base):
    """Os documentos que interessam: {"cadernos": [{url, titulo, data}], "gabaritos": [...]}. A data vem
    como "aaaa-mm-dd"."""
    saida, vistos = {"cadernos": [], "gabaritos": []}, set()
    for _, href, dentro, quando in _DOCUMENTO.findall(pagina):
        url, titulo = urllib.parse.urljoin(base, html.unescape(href)), _texto(dentro)
        data = _DATA.search(quando)
        if url in vistos or not titulo or not data:
            continue
        item = {"url": url, "titulo": titulo, "data": f"{data[3]}-{data[2]}-{data[1]}"}
        if _CADERNO.search(titulo) and not _NAO_E_CADERNO.search(titulo):
            saida["cadernos"].append(item)
        elif _GABARITO.search(titulo) and _FINAL.search(titulo) and not _NAO_E_GABARITO.search(titulo):
            saida["gabaritos"].append(item)
        else:
            continue
        vistos.add(url)
    return saida


def nome_no_pacote(nome):
    """O nome de um arquivo de dentro de um ZIP feito no Windows: o Python lê os nomes sem a marca de
    UTF-8 como cp437, mas o Windows em português grava em cp850 ("Administraç╞o" é "Administração")."""
    if re.search(r"[\u2500-\u25ff]", nome):
        try:
            return nome.encode("cp437").decode("cp850")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return nome
    return nome


def _baixar(url, destino, fora, totais):
    """Grava o PDF; um pacote (ZIP ou RAR) é aberto numa pasta ao lado. Devolve ([(nome, arquivo relativo à
    pasta do destino)], terminou). "Não encontrado" (404) termina: o arquivo saiu do servidor."""
    try:
        corpo = rede.baixar(url, pausa=PAUSA)
    except urllib.error.HTTPError as erro:
        fora.append({"url": url, "motivo": f"o arquivo não abriu ({erro.code})"})
        totais["falhas"] += 1
        return [], erro.code == 404
    except (urllib.error.URLError, OSError, TimeoutError) as erro:  # rede.Recusado não entra aqui: a coleta para
        fora.append({"url": url, "motivo": f"o arquivo não abriu ({type(erro).__name__})"})
        totais["falhas"] += 1
        return [], False
    destino.parent.mkdir(parents=True, exist_ok=True)
    if corpo.startswith(b"%PDF"):
        destino.write_bytes(corpo)
        return [(None, destino.name)], True
    pasta = destino.with_suffix("")
    itens = cetrede.extrair(corpo, pasta)
    if not itens:
        fora.append({"url": url, "motivo": "não é PDF nem pacote com PDF"})
        totais["falhas"] += 1
    return [(nome_no_pacote(nome), f"{pasta.name}/{local}") for nome, local in itens], True


def _arquivos(pasta, slug, tipo, documentos, com_pdf, fora, totais):
    """Baixa os documentos (uma vez só: a lista fica em <tipo>/arquivos.json) e devolve
    [{url, nome, arquivo, data, publicacao}]. O nome é o título do documento ou, num pacote, o nome do
    arquivo lá dentro."""
    pasta_tipo = pasta / "pdf" / slug / tipo
    lista = pasta_tipo / "arquivos.json"
    if lista.is_file():
        return json.loads(lista.read_text(encoding="utf8"))
    if not com_pdf:
        return []
    saida, ocupados, completo = [], set(), True
    for documento in documentos:
        destino = pasta_tipo / ufsc._nome_local(documento["url"], ocupados)
        itens, terminou = _baixar(documento["url"], destino, fora, totais)
        completo = completo and terminou
        for dentro, local in itens:
            saida.append({"url": documento["url"], "nome": dentro or documento["titulo"], "arquivo": f"pdf/{slug}/{tipo}/{local}",
                          "data": documento["data"], "publicacao": documento["titulo"]})  # fmt: skip
    if completo:  # com falha passageira, a próxima coleta tenta de novo
        pasta_tipo.mkdir(parents=True, exist_ok=True)
        lista.write_text(json.dumps(saida, ensure_ascii=False), encoding="utf8")
    return saida


def _slug(url, nome):
    codigo = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).get("id", [""])[0]
    return (re.sub(r"[^\w]+", "-", ufsc._sem_acento(nome)).strip("-")[:60] + "-" + codigo[:8]).strip("-")


def listar(avisar=print):
    """Todos os processos da lista, página por página: [(endereço, nome)]."""
    processos, pagina = [], rede.baixar(LISTA, pausa=PAUSA).decode("utf8", "replace")
    for _ in range(MAXIMO_DE_PAGINAS):
        achados, atual, total = ler_lista(pagina)
        processos += [p for p in achados if p not in processos]
        dados = proxima_pagina(pagina)
        if atual >= total or not dados:
            break
        pagina = rede.baixar(LISTA, pausa=PAUSA, dados=dados).decode("utf8", "replace")
    return processos


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa, de cada concurso público, os cadernos e os gabaritos finais. Pode ser interrompido e
    retomado: o que já foi baixado fica."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    processos = listar(avisar)
    candidatos = [(url, nome) for url, nome in processos if not _NAO_E_CONCURSO.search(nome)]
    avisar(f"{BANCA}: {len(processos)} processos na lista; {len(candidatos)} podem ser concursos")
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0}
    for n, (url, nome) in enumerate(candidatos[:so] if so else candidatos, 1):
        try:
            pagina = rede.baixar(url, pausa=PAUSA).decode("utf8", "replace")
        except (urllib.error.URLError, OSError, TimeoutError) as erro:
            avisar(f"[{n}] {nome}: a página não abriu ({type(erro).__name__})")
            totais["falhas"] += 1
            continue
        if not e_concurso(nome, pagina):
            continue
        totais["concursos"] += 1
        documentos = ler_concurso(pagina, url)
        if not documentos["cadernos"] or not documentos["gabaritos"]:
            avisar(f"[{n}] {nome}: sem cadernos com gabarito final no site")
            continue
        slug = _slug(url, nome)
        ficha = {"slug": slug, "nome": nome, "url": url, "banca": BANCA, "linhas": [], "gabaritos": [], "fora": []}
        for item in _arquivos(pasta, slug, "cadernos", documentos["cadernos"], com_pdf, ficha["fora"], totais):
            ficha["linhas"].append({"grupo": "cadernos", "data": item["data"], "prova": {**item, "baixado": True}})
        ficha["gabaritos"] = [{**g, "baixado": True} for g in _arquivos(pasta, slug, "gabaritos", documentos["gabaritos"], com_pdf, ficha["fora"], totais)]
        totais["provas"] += len(ficha["linhas"])
        totais["gabaritos"] += len(ficha["gabaritos"])
        totais["com_provas"] += bool(ficha["linhas"] and ficha["gabaritos"])
        (pasta / "concursos" / f"{slug}.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf8")
        avisar(f"[{n}] {nome}: {len(ficha['linhas'])} cadernos, {len(ficha['gabaritos'])} gabaritos")
    return totais


# O gabarito

_PESO = re.compile(r"^\d+,\d+$")
_NUMERO = re.compile(r"^0*(\d{1,3})$")
_LETRA_DO_GABARITO = re.compile(r"^[A-Ea-e]\*?$")  # "B*": a resposta trocada depois dos recursos


def _linhas(pagina, folga=3):
    """As palavras da página em linhas (mesma altura, com folga de 3 pontos), da esquerda para a direita:
    [[(x0, y0, x1, y1, palavra)]]. A mesma palavra escrita duas vezes no mesmo lugar (alguns PDFs desenham
    o texto duas vezes, quase por cima) conta uma vez só."""
    linhas = []
    for palavra in sorted(pagina.get_text("words"), key=lambda w: (w[1], w[0])):
        if linhas and abs(palavra[1] - linhas[-1][0]) <= folga:
            if any(w[4] == palavra[4] and abs(w[0] - palavra[0]) < 1.5 and abs(w[1] - palavra[1]) < 3 for w in linhas[-1][1]):
                continue
            linhas[-1][1].append(palavra)
        else:
            linhas.append([palavra[1], [palavra]])
    return [[(w[0], w[1], w[2], w[3], w[4]) for w in sorted(ws, key=lambda w: w[0])] for _, ws in linhas]


def _resposta(texto, anulada=False):
    """"B" -> "B"; "c" ou "C*" (trocada depois dos recursos) -> "C"; "1" com o selo "ANULADA", ou "Anulada"
    -> None. Outra coisa: ... (sem resposta)."""
    if anulada or texto == "1" or re.fullmatch(r"(?i)anulad[ao]s?|nula", texto):
        return None
    if _LETRA_DO_GABARITO.match(texto):
        return texto[0].upper()
    return ...


def _tabela_do_sistema(documento):
    """"GABARITO CADERNO TIPO": o cargo na linha de cima ("SUPERIOR - Matemática") e as linhas
    "Disciplina Questão Resposta Peso". Cada bloco leva o seu tipo em "tipo" ("GABARITO CADERNO TIPO 2":
    as questões em outra ordem)."""
    from collections import Counter

    paginas = [[[w[4] for w in linha] for linha in _linhas(p)] for p in documento]
    juntas = [[" ".join(textos) for textos in linhas] for linhas in paginas]
    if not any("CADERNO TIPO" in linha for linhas in juntas for linha in linhas):
        return []
    repetidas = Counter(linha for linhas in juntas for linha in set(linhas))  # o cabeçalho de toda página
    # A linha que, em toda página onde aparece, vem logo acima do "CADERNO TIPO" é o nome do cargo (o
    # mesmo cargo nos tipos 1 e 2), não o cabeçalho.
    acima_do_tipo = Counter(linhas[k - 1] for linhas in juntas for k in range(1, len(linhas)) if "CADERNO TIPO" in linhas[k])
    fixas = {linha for linha, vezes in repetidas.items() if vezes > 1 and vezes >= len(paginas) / 2 and acima_do_tipo[linha] < vezes}
    blocos, atual = [], None
    for linhas, textos_juntos in zip(paginas, juntas):
        for k, textos in enumerate(linhas):
            if "CADERNO TIPO" in textos_juntos[k]:
                acima = (a for a in reversed(textos_juntos[:k]) if a not in fixas and not re.match(r"(?i)^(page \d|\d+/\d+/\d{4}|gabaritos?$)", a))
                rotulo = next(acima, "")
                tipo = re.search(r"CADERNO TIPO\s*0*(\d+)", textos_juntos[k])
                atual = {"rotulo": rotulo.strip() if _parece_cargo(rotulo) else "", "respostas": {}, "tipo": tipo[1] if tipo else "1"}
                blocos.append(atual)
                continue
            anulada = "ANULADA" in textos
            partes = [t for t in textos if t != "ANULADA"]
            if atual is None or len(partes) < 3 or not _PESO.match(partes[-1]):
                continue
            if _NUMERO.match(partes[-3]):
                numero, resposta = int(_NUMERO.match(partes[-3])[1]), _resposta(partes[-2], anulada)
            elif anulada and _NUMERO.match(partes[-2]):  # a palavra "ANULADA" no lugar da resposta
                numero, resposta = int(_NUMERO.match(partes[-2])[1]), None
            else:
                continue
            if resposta is not ...:
                atual["respostas"][numero] = resposta
    return blocos


def _parece_cargo(texto):
    """O nome de um cargo é curto e não tem frases: um texto por cima da linha do cargo ("se originam
    direitos. Isso ocorre, pois a Administração...") não serve de nome."""
    return len(texto) <= 100 and len(re.findall(r"\w{3,}[.;]\s", texto)) < 2


def _celula(texto):
    return re.sub(r"\s+", " ", texto or "").strip()


def _tabela_com_cargo(documento):
    """Tabela com o nível e o cargo em cada linha: "NÍVEL | CARGO | DISCIPLINA | QUESTÕES | RESPOSTAS |
    PESO". Um bloco por cargo, na ordem em que aparecem. Com a coluna "Tipo de Prova", um bloco por cargo
    e tipo, com o tipo em "tipo" (no tipo 2 as questões vêm em outra ordem)."""
    linhas_lidas, colunas = [], None  # (rótulo, tipo, número, resposta)
    for pagina in documento:
        try:
            tabelas = pagina.find_tables().tables
        except Exception:  # o localizador de tabelas falha em alguns PDFs: segue sem ele
            continue
        for tabela in tabelas:
            for linha in tabela.extract():
                celulas = [_celula(c) for c in linha]
                cabecalho = {re.sub(r"[^a-z]", "", ufsc._sem_acento(c).lower()): k for k, c in enumerate(celulas) if c}
                questao = next((k for nome, k in cabecalho.items() if nome.startswith("quest")), None)
                resposta = next((k for nome, k in cabecalho.items() if nome.startswith("resposta") or nome == "gabarito"), None)
                if questao is not None and resposta is not None:
                    colunas = {"questao": questao, "resposta": resposta,
                               "cargo": next((k for nome, k in cabecalho.items() if nome.startswith("cargo")), None),
                               "nivel": next((k for nome, k in cabecalho.items() if nome.startswith("nivel")), None),
                               "tipo": next((k for nome, k in cabecalho.items() if nome.startswith("tipo")), None)}  # fmt: skip
                    continue
                if colunas is None or max(v for v in colunas.values() if v is not None) >= len(celulas):
                    continue
                numero = _NUMERO.match(celulas[colunas["questao"]])
                if not numero:
                    continue
                rotulo = " - ".join(celulas[colunas[c]] for c in ("nivel", "cargo") if colunas[c] is not None and celulas[colunas[c]])
                tipo = None if colunas["tipo"] is None else re.sub(r"\D", "", celulas[colunas["tipo"]]).lstrip("0")
                linhas_lidas.append((rotulo, tipo, int(numero[1]), _resposta(celulas[colunas["resposta"]])))
    return _blocos_da_tabela(linhas_lidas)


def _so_letras(texto):
    return re.sub(r"[\W\d_]", "", texto).lower()


def _blocos_da_tabela(linhas):
    """[(rótulo, tipo, número, resposta)] -> blocos. Um bloco novo começa quando o número volta (1 depois
    de 50) ou o tipo muda. O nome do cargo que não cabe na célula passa para a linha de baixo, e as
    letras que descem da linha ("q", "g") caem na célula seguinte: o bloco só vale se todas as linhas
    tiverem as mesmas letras no nome (os espaços não contam), e o nome vem da primeira. Um bloco com
    letras diferentes fica de fora: melhor sem gabarito que com o de outro cargo. Dois blocos com o
    mesmo nome e tipo: a tabela não tem a coluna do cargo, e nada vale."""
    grupos = []
    for rotulo, tipo, numero, resposta in linhas:
        atual = grupos[-1] if grupos else None
        if atual is None or tipo != atual["tipo"] or numero <= atual["ultimo"]:
            atual = {"tipo": tipo, "ultimo": 0, "linhas": []}
            grupos.append(atual)
        atual["ultimo"] = numero
        atual["linhas"].append((rotulo, numero, resposta))
    blocos, vistos = [], set()
    for grupo in grupos:
        if len({_so_letras(r) for r, _, _ in grupo["linhas"]}) > 1:
            continue  # o nome muda de uma linha para outra: não dá para confiar nele
        rotulo = grupo["linhas"][0][0]
        if (_so_letras(rotulo), grupo["tipo"]) in vistos:
            return []
        vistos.add((_so_letras(rotulo), grupo["tipo"]))
        bloco = {"rotulo": rotulo, "respostas": {n: r for _, n, r in grupo["linhas"] if r is not ...}}
        if grupo["tipo"] is not None:
            bloco["tipo"] = grupo["tipo"]
        blocos.append(bloco)
    return blocos


def _tabela_sem_grade(documento):
    """Tabela sem as linhas da grade e sem o peso: "Questão" e "Resposta" no cabeçalho; em cada linha o
    cargo (ou a área), a disciplina, o número e a letra. O cargo é o que fica à esquerda do maior espaço
    entre as palavras antes do número."""
    blocos, cabecalho = {}, False
    for pagina in documento:
        for linha in _linhas(pagina):
            textos = [w[4] for w in linha]
            if "Questão" in textos and "Resposta" in textos:
                cabecalho = True
                continue
            anulada = "ANULADA" in textos
            linha = [w for w in linha if w[4] != "ANULADA"]
            if not cabecalho or len(linha) < 3 or not _NUMERO.match(linha[-2][4]):
                continue
            resposta = _resposta(linha[-1][4], anulada)
            antes = linha[:-2]
            espacos = [antes[k + 1][0] - antes[k][2] for k in range(len(antes) - 1)]
            corte = espacos.index(max(espacos)) + 1 if espacos and max(espacos) > 20 else 0
            rotulo = " ".join(w[4] for w in antes[:corte])
            respostas = blocos.setdefault(rotulo, {"rotulo": rotulo, "respostas": {}})["respostas"]
            numero = int(_NUMERO.match(linha[-2][4])[1])
            if numero in respostas:
                return []  # sem a coluna do cargo, os cargos se misturariam
            if resposta is not ...:
                respostas[numero] = resposta
    return list(blocos.values())


def _folha_de_respostas(documento):
    """A folha de respostas desenhada: em cada linha, o número ("31."), as letras "A" a "E" dentro de
    bolinhas, e a bolinha da resposta pintada ("ANULADA" no lugar das letras: anulada). O cargo vem na
    linha depois de "GABARITO DEFINITIVO"."""
    blocos = []
    for pagina in documento:
        desenhos = [d for d in pagina.get_drawings() if 6 <= d["rect"].width <= 18 and 6 <= d["rect"].height <= 18]
        pintadas = [d["rect"] for d in desenhos if d.get("fill") is not None and sum(d["fill"]) < 1.5]
        if not pintadas:
            continue
        palavras = pagina.get_text("words")
        numeros = [w for w in palavras if re.fullmatch(r"0*\d{1,3}\.", w[4])]
        letras = [w for w in palavras if re.fullmatch(r"[A-E]", w[4])]

        def numero_da_linha(x, meio):
            na_linha = [w for w in numeros if abs((w[1] + w[3]) / 2 - meio) < 6 and w[2] <= x]
            return int(max(na_linha, key=lambda w: w[0])[4].rstrip(".")) if na_linha else None

        respostas = {}
        for bolinha in pintadas:
            meio = (bolinha.y0 + bolinha.y1) / 2
            dentro = [w for w in letras if bolinha.x0 - 2 <= (w[0] + w[2]) / 2 <= bolinha.x1 + 2 and abs((w[1] + w[3]) / 2 - meio) < 6]
            numero = numero_da_linha(bolinha.x0, meio)
            if dentro and numero is not None:
                letra = min(dentro, key=lambda w: abs((w[0] + w[2]) / 2 - (bolinha.x0 + bolinha.x1) / 2))[4]
                respostas[numero] = letra if respostas.get(numero, letra) == letra else ...
        for w in palavras:
            if "ANULADA" in w[4]:
                numero = numero_da_linha(w[0], (w[1] + w[3]) / 2)
                if numero is not None:
                    respostas[numero] = None
        respostas = {n: r for n, r in respostas.items() if r is not ...}  # duas bolinhas pintadas na mesma questão: fica sem resposta
        linhas = [l.strip() for l in pagina.get_text().splitlines() if l.strip()]
        rotulo = next((linhas[k + 1] for k, l in enumerate(linhas[:-1]) if re.fullmatch(r"(?i)gabarito(\s+definitivo|\s+final)?", l)), "")
        if respostas:
            blocos.append({"rotulo": rotulo, "respostas": dict(sorted(respostas.items()))})
    return blocos


def ler_gabarito(documento):
    """[{rotulo, respostas: {número: letra ou None (anulada)}}]: um bloco por cargo, na forma que o
    gabarito tiver."""
    for forma in (_tabela_do_sistema, _folha_de_respostas, _tabela_com_cargo, _tabela_sem_grade):
        blocos = [b for b in forma(documento) if b["respostas"]]
        if blocos:
            return blocos
    return []


# O caderno ↔ o gabarito

_GENERICO = re.compile(
    r"cadernos?\s+d[eao]s?\s+provas?(\s+objetivas?)?|gabaritos?(\s+(final|finais|definitivos?|oficial))?(\s+d[ao]s?\s+provas?\s+objetivas?)?|"
    r"provas?\s+objetivas?|\bretificad[oa]\b|\bretifica[çc][ãa]o\b|\bap[óo]s\s+(?:os\s+)?recursos?\b|cargos?\s*:|\btipo\s*\d\b|_?\d{1,2}[/.]\d{1,2}\b",
    re.I,
)
_NIVEL = re.compile(r"(?:n[íi]vel\s+|ensino\s+)?\b(?:superior|m[ée]dio|fundamental|alfabetizado)\b(?:\s*/\s*(?:t[ée]cnico|sa[úu]de\s+p[úu]blica))?(?:\s+(?:completo|incompleto))?", re.I)


def limpar(nome):
    """O nome sem o que não ajuda a achar o cargo: "Caderno de Provas Nível Superior - Matemática" ->
    "Matemática"; "SUPERIOR - Animação Digital" -> "Animação Digital"."""
    nome = re.sub(r"\.(pdf|zip|rar)$", "", nome or "", flags=re.I).replace("_", " ")  # "Engenharia_Quimica.pdf"
    nome = re.sub(r"\s*([¹²³])", lambda m: f" {'¹²³'.index(m[1]) + 1}", nome)  # "Área Industrial²" é a Área Industrial 2
    nome = _NIVEL.sub(" ", _GENERICO.sub(" ", nome))
    return re.sub(r"\s+", " ", re.sub(r"^[\s:–—_-]+|[\s:–—_-]+$", "", re.sub(r"(\s*[–—_-]\s*){2,}", " - ", nome))).strip()


def so_o_que_o_outro_lado_tem(nome, outros):
    """As palavras do nome que aparecem em algum dos outros nomes ("IFX - PEBTT - Ventos" com os
    gabaritos "Ventos" e "Chuva" -> "ventos"): o órgão e a sigla do concurso, que estão só nos nomes dos
    cadernos, não atrapalham. Se nenhuma aparece, o nome fica como está."""
    from programa.fontes import ifsp

    vocabulario = {p for outro in outros for p in ifsp._palavras(outro)}
    ficam = [p for p in ifsp._palavras(nome) if any(ifsp._mesma_palavra(p, v) for v in vocabulario)]
    return " ".join(ficam) if ficam else nome


def tipo_do_nome(nome):
    """"Caderno de Prova - Contador - Tipo 2" -> "2"; sem o tipo, None."""
    achado = re.search(r"(?i)\btipo\s*0*(\d)\b", nome or "")
    return achado[1] if achado else None


def sem_as_comuns(nome, concurso):
    """O nome do caderno sem as palavras do concurso todo: as do nome do concurso e as que aparecem em mais
    da metade dos nomes dos cadernos ("IFAM - PEBTT - Matemática" -> "matematica"). As que separam um
    cargo do outro ficam sempre ("clinica", "pequenos"), mesmo que nenhum gabarito as tenha: sem elas, o
    caderno pareceria com o gabarito de outro cargo. Os números ("Pedagogo 2" -> "ii") ficam sempre,
    mesmo que muitos cadernos tenham um "PEB 2". Se não sobra nenhuma, o nome fica como está."""
    from collections import Counter

    from programa.fontes import ifsp

    cadernos = [set(ifsp._palavras(limpar(l["prova"]["nome"]))) for l in concurso["linhas"]]
    vezes = Counter(p for palavras in cadernos for p in palavras)
    comuns = {p for p, n in vezes.items() if n > len(cadernos) / 2 and len(cadernos) > 2} | set(ifsp._palavras(concurso.get("nome", "")))
    ficam = [p for p in ifsp._palavras(nome) if p not in comuns or p in ifsp._ROMANOS.values()]
    return " ".join(ficam) if ficam else nome


def gabaritos_do_concurso(pasta_banca, concurso):
    """[(nomes, respostas, nome para mostrar, tipo)]: um por cargo (e tipo de prova, quando o gabarito
    diz), com os nomes limpos, só com as palavras que algum caderno do concurso tem e sem as do concurso
    todo, como os nomes dos cadernos (para achar o par);
    o nome para mostrar é o do gabarito, só sem o nível. Um gabarito publicado depois troca as respostas
    do mesmo cargo e do mesmo tipo (rótulo ou arquivo parecido, as mesmas questões). Dois cargos parecidos do
    mesmo arquivo ("Área de Pipas¹" e "Área de Pipas²") são cargos diferentes: um não troca o outro."""
    import pymupdf

    from programa.fontes import ifsp

    juntos = []  # [nomes, respostas, tipo, arquivos de onde veio]
    for item in sorted((g for g in concurso["gabaritos"] if g.get("baixado")), key=lambda g: g["data"]):
        try:
            with pymupdf.open(pasta_banca / item["arquivo"]) as documento:
                blocos = ler_gabarito(documento)
        except (RuntimeError, ValueError):  # PDF estragado
            continue
        for bloco in blocos:
            nomes = [n for n in (bloco["rotulo"], item["nome"] if len(blocos) == 1 else "") if n]
            if not nomes:
                continue  # um entre vários cargos, sem nome: não dá para saber de quem é
            tipo = bloco.get("tipo")
            igual = next((j for j in juntos if j[2] == tipo and item["arquivo"] not in j[3] and set(j[1]) == set(bloco["respostas"])
                          and max(ifsp.parecido(limpar(a), limpar(b)) for a in nomes for b in j[0]) >= 0.95), None)  # fmt: skip
            if igual is None:
                juntos.append([nomes, dict(bloco["respostas"]), tipo, {item["arquivo"]}])
            else:
                igual[3].add(item["arquivo"])
                igual[1] = {**igual[1], **bloco["respostas"]}
    cadernos = [limpar(l["prova"]["nome"]) for l in concurso["linhas"]]
    saida = []
    for nomes, respostas, tipo, _ in juntos:
        limpos = [sem_as_comuns(so_o_que_o_outro_lado_tem(limpar(n), cadernos), concurso) for n in nomes if limpar(n)]
        saida.append((limpos, respostas, next((limpar(n) for n in nomes if limpar(n)), ""), tipo))
    return saida


_ORGAOS = [
    (r"\bCEFET[\s-]*MG\b", "Centro Federal de Educação Tecnológica de Minas Gerais", "CEFET-MG"),
    (r"\bFAMES\b", "Faculdade de Música do Espírito Santo", "FAMES"),
    (r"\bIPREV", "Instituto de Previdência dos Servidores Públicos de Mariana", "IPREV-Mariana"),
    (r"\bCOREN\b", "Conselho Regional de Enfermagem de Minas Gerais", "COREN-MG"),
    (r"\bFETI\b", "Fundação de Ensino Técnico Intensivo Dr. Renê Barsam", "FETI"),
    (r"\bUFJF\b", "Universidade Federal de Juiz de Fora", "UFJF"),
    (r"Funda[çc][ãa]o Jo[ãa]o Pinheiro|\bEPPGG\b", "Secretaria de Estado de Planejamento e Gestão de Minas Gerais", "SEPLAG-MG"),
    (r"\bIF\s*BAIANO\b", "Instituto Federal Baiano", "IF Baiano"),
    (r"\bIF\s*SUDESTE\b", "Instituto Federal do Sudeste de Minas Gerais", "IF Sudeste MG"),
    (r"\bIF\s*FARROUPILHA\b|\bIFFAR\b", "Instituto Federal Farroupilha", "IFFar"),
    (r"\bIFNMG\b", "Instituto Federal do Norte de Minas Gerais", "IFNMG"),
    (r"\bIFRJ\b", "Instituto Federal do Rio de Janeiro", "IFRJ"),
    (r"\bIFMG\b", "Instituto Federal de Minas Gerais", "IFMG"),
    (r"\bIFSULDEMINAS\b", "Instituto Federal do Sul de Minas Gerais", "IFSULDEMINAS"),
    (r"\bIFBA\b", "Instituto Federal da Bahia", "IFBA"),
    (r"\bIFAM\b", "Instituto Federal do Amazonas", "IFAM"),
    (r"\bIFB\b", "Instituto Federal de Brasília", "IFB"),
]


def orgao(nome):
    """(órgão, sigla) pelo nome do concurso: "IFB - Instituto Federal de Brasília - Concurso..." ->
    ("Instituto Federal de Brasília", "IFB"); "Concurso Público Prefeitura Municipal de Timóteo/MG" ->
    ("Prefeitura de Timóteo", "")."""
    from programa.fontes import ufpr

    for padrao, certo, sigla in _ORGAOS:
        if re.search(padrao, nome or "", re.I):
            return certo, sigla
    instituto = re.match(r"^\s*(?P<sigla>[A-Z][A-Z-]{1,15})\s*[-–]\s*(?P<nome>instituto\s+federal\s.+?)\s*[-–]", nome or "", re.I)
    if instituto:  # "IFX - INSTITUTO FEDERAL DE NUVENS - Concurso Público..."
        texto = instituto["nome"].strip()
        return ufpr.nome_proprio(texto.upper() if texto.isupper() else texto), instituto["sigla"]
    for padrao, prefixo in ((r"prefeitura(?:\s+municipal)?\s+de\s+", "Prefeitura de "), (r"c[âa]mara\s+municipal\s+de\s+", "Câmara Municipal de ")):
        achado = re.search(padrao + r"(.+?)(?:\s*/\s*[A-Z]{2}\b|\s+[-–|]\s|\s*\||$)", nome or "", re.I)
        if achado:
            return prefixo + ufpr.nome_proprio(achado[1].strip().upper() if achado[1].isupper() else achado[1].strip()), ""
    t = re.sub(r"(?i)^\s*concurso\s+p[úu]blico\s*(?:[-–]\s*)?(?:d[aeo]s?\s+|para\s+)?", "", nome or "").strip(" -–")
    return (ufpr.nome_proprio(t) if t else "Órgão não informado"), ""


_DOCENTES = re.compile(r"docente|\bPEBTT\b|\bEBTT\b", re.I)


def nome_do_cargo(concurso, nome_do_caderno, rotulo=""):
    """O nome do cargo: o do gabarito escolhido, sem o nível ("SUPERIOR - Matemática" -> "Matemática");
    sem ele, o do caderno. Nos concursos de docentes: "Professor EBTT – Matemática"."""
    nome = limpar(rotulo) or limpar(nome_do_caderno)
    nome = re.sub(r"^(?:[A-Z]{2,}\s*-\s*)+(?:TAE|PEBTT|EBTT)\s*-\s*", "", nome)  # "IFBA - TAE - Assistente de Alunos"
    nome = re.sub(r"\s*-\s*", " – ", nome).strip(" –")
    if nome == nome.upper():
        nome = cetrede.nome_do_cargo(nome)
    if _DOCENTES.search(concurso.get("nome", "")) and not re.match(r"(?i)professor", nome):
        nome = f"Professor EBTT – {nome[:1].upper()}{nome[1:]}" if nome else "Professor EBTT"
    return nome


# A leitura

_MARCADOR = re.compile(r"^\s*(?:\*\*)?\s*quest[ãa]o\s+0*(\d{1,3})\b", re.I)
_LETRA = re.compile(r"^(\s*)(\*\*)?([a-eA-E])\)(\*\*)?\s?")
_FIM = re.compile(r"^\s*(?:\*\*)?\s*(prova\s+(dissertativa|discursiva)|rascunho|folha\s+de\s+respostas|gabarito\s+do\s+candidato|gabarito\s*\(\s*rascunho)\b", re.I)


def _ajustar(itens, corpo, leitura):
    """Sem a capa e as instruções (tudo antes da primeira "QUESTÃO"). As alternativas "a)" a "e)" viram
    "(A)" a "(E)", na ordem (um "a)" fora de ordem é parte do enunciado). O número da página, em negrito
    na última linha, sai: o leitor comum o tomaria pela questão seguinte (e a "QUESTÃO 04" de verdade
    viraria título). A alternativa que passa de uma linha continua sem recuo: a linha de baixo, quando
    a de cima não termina em ponto, ganha recuo para o leitor comum ver que é a mesma alternativa."""
    primeira = min((i.pagina for i in itens if not i.figura and _MARCADOR.match(i.simples)), default=0)
    fundo = {}
    for item in itens:
        if not item.figura:
            fundo[item.pagina] = max(fundo.get(item.pagina, 0), item.y0)
    # A folha de rascunho do gabarito ("GABARITO (RASCUNHO)", com as bolinhas "A B C D E" de cada número):
    # a página dela sai inteira, a não ser que também tenha questão.
    fim = min((i.pagina for i in itens if not i.figura and i.pagina >= primeira and _FIM.match(i.simples)), default=None)
    if fim is not None and any(not i.figura and i.pagina == fim and _MARCADOR.match(i.simples) for i in itens):
        fim = None
    saida, esperada, alternativa = [], None, None  # alternativa: a última linha da alternativa em curso
    for item in itens[fgv.onde_comeca(itens, primeira):]:
        if fim is not None and item.pagina >= fim:
            break
        if not item.figura and re.fullmatch(r"\s*\d{1,3}\s*", item.simples) and item.y0 >= fundo[item.pagina] - 1:
            continue  # número da página
        if item.figura:
            saida.append(item)
            continue
        if _FIM.match(item.simples):
            break
        if _MARCADOR.match(item.simples):
            esperada, alternativa = 0, None
            saida.append(item)
            continue
        letra = _LETRA.match(item.texto)
        if letra and esperada is not None and esperada < 5 and "abcde".index(letra[3].lower()) == esperada:
            negrito_aberto = letra[2] and not letra[4]  # "**a) toda em negrito**"
            alternativa = fgv._Resto(item, f"({letra[3].upper()}) " + ("**" if negrito_aberto else "") + item.texto[letra.end():])
            saida.append(alternativa)
            esperada += 1
            continue
        if alternativa is not None and not re.search(r"[.!?;:]\W*$", alternativa.simples.strip()) and item.pagina == alternativa.pagina \
                and item.coluna == alternativa.coluna and item.recuo <= 6:  # fmt: skip
            alternativa = fgv._Resto(item, item.texto, recuo=max(item.recuo, 10))
            saida.append(alternativa)
            continue
        alternativa = None
        saida.append(item)
    return saida


def preparar_uma(pasta_banca, concurso, linha, gabaritos):
    """Lê um caderno e grava lidas/<concurso>/cadernos/<arquivo>.json (figuras em lidas/imagens)."""
    from programa.fontes import ifsp
    from programa.regras import pdf

    prova = linha["prova"]
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_banca / prova["arquivo"]
    lida = fgv.ler_prova(caminho, recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)), ajustar=_ajustar)
    for questao in lida["questoes"]:
        questao["enunciado"] = ifsp._limpo(questao["enunciado"])
        questao["alternativas"] = [ifsp._limpo(a) for a in questao["alternativas"]]
    numeros = {q["numero"] for q in lida["questoes"]}
    # Cadernos de tipos diferentes do mesmo cargo têm as questões em outra ordem: com mais de um tipo no
    # concurso, o caderno do tipo 2 só fica com o gabarito do tipo 2.
    tipo = tipo_do_nome(prova["nome"]) or tipo_do_nome(lida.get("cargo"))
    tipos = {tipo_do_nome(l["prova"]["nome"]) for l in concurso["linhas"]} - {None}
    if tipo is not None and len(tipos) > 1:
        gabaritos = [g for g in gabaritos if g[3] == tipo]
    nomes = [sem_as_comuns(limpar(n), concurso) for n in (prova["nome"], lida.get("cargo") or "") if limpar(n)]
    respostas, rotulo = ifsp.escolher(nomes, [(n, r) for n, r, _, _ in gabaritos], numeros)
    legivel = next((m for _, r, m, _ in gabaritos if r is respostas), "")
    orgao_do_concurso, sigla = orgao(concurso["nome"])
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": orgao_do_concurso, "sigla": sigla,
        "cargo_pagina": nome_do_cargo(concurso, prova["nome"], legivel if respostas else ""),
        "orgao_pdf": "", "cargo_pdf": lida.get("cargo") or "",
        "com_texto": lida["com_texto"], "ano": int(linha["data"][:4]), "codigo": None, "tipo_da_prova": "1",
        "gabarito": {"tipo": "1", "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None,
        "sem_gabarito": None if respostas else rotulo, "gabarito_de": rotulo if respostas else None,
        "questoes": lida["questoes"],
        "textos": {str(k): {"conteudo": ifsp._limpo(c), "imagens": i} for k, (c, i) in lida["textos"].items()},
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
        if novas and concurso["gabaritos"]:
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
