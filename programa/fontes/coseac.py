"""COSEAC-UFF (Coordenação de Seleção Acadêmica da Universidade Federal Fluminense).

O portal (portal.coseac.uff.br, de 2022 em diante) publica um mapa do site. Cada concurso tem uma
página "…-provas" com uma tabela: o cargo (ou emprego), a prova, o gabarito final (depois dos
recursos) e as respostas dos recursos. Só vale o gabarito final.

Ficam de fora transferências (TRM, THE), vestibular de medicina (FMC), residências (COREMU),
seleções de alunos (FAETEC, Coluni, Passaporte Universitário, PARFOR), processos seletivos
simplificados e provas discursivas. O robots.txt (22/12/2026) só fecha a área administrativa. O
portal antigo (www.coseac.uff.br) não respondia. Ver PLANO-MAIS-QUESTOES.md.
"""

import html
import json
import re
import urllib.error
import urllib.parse
from pathlib import Path

import pymupdf

from programa.fontes import fgv, nucepe, rede, ufsc
from programa.regras import pdf

SITE = "https://portal.coseac.uff.br/"
MAPA = SITE + "wp-sitemap.xml"
BANCA = "COSEAC-UFF"
PASTA = "coseac"

_DEFINITIVO = re.compile(r"final|ap[óo]s[\s_\-]*(?:os[\s_\-]*)?recursos|definitiv", re.I)
_APOS_RECURSOS = re.compile(r"ap[óo]s[\s_\-]*(?:os[\s_\-]*)?recursos?", re.I)


class _Fora:
    """O mesmo que fica de fora na COPERVE (dissertativas, respostas dos recursos...), menos o
    "após recursos" do gabarito final."""

    @staticmethod
    def search(texto):
        texto = _APOS_RECURSOS.sub(" ", texto)
        if re.search(r"gabarito\s+final", texto, re.I):  # o gabarito final às vezes se chama "Respostarecurso_GABARITO"
            texto = re.sub(r"recursos?", " ", texto, flags=re.I)
        return ufsc._FORA.search(texto)


_FORA = _Fora()
_NAO_E_CONCURSO = re.compile(r"^(?:trm|the|fmc|coremu|faetec|parfor|passaporte|coluni)|vestibular|transfer|resid[êe]ncia|anteriores", re.I)
_NOME_NAO_E_CONCURSO = re.compile(r"processo\s+seletivo|sele[çc][ãa]o\s+p[úu]blica\s+simplificada|vestibular|transfer[êe]ncia|resid[êe]ncia", re.I)
_ORGAOS = [
    (re.compile(r"^(?:concurso-)?uff", re.I), "Universidade Federal Fluminense - UFF"),
    (re.compile(r"^seap", re.I), "Secretaria de Estado de Administração Penitenciária do Rio de Janeiro - SEAP/RJ"),
    (re.compile(r"^pmn-?fme", re.I), "Fundação Municipal de Educação de Niterói - FME"),
    (re.compile(r"^pmn", re.I), "Prefeitura Municipal de Niterói"),
    (re.compile(r"^femar", re.I), "Fundação Estatal de Saúde de Maricá - FEMAR"),
    (re.compile(r"^(?:pmm|sectran)", re.I), "Prefeitura Municipal de Maricá"),
]


def paginas_de_provas(mapa):
    """Endereços das páginas "…-provas" dos concursos, a partir das páginas listadas no mapa do site."""
    saida = []
    for url in mapa:
        slug = urllib.parse.urlsplit(url).path.strip("/").rsplit("/", 1)[-1]
        if re.search(r"provas$", slug, re.I) and not _NAO_E_CONCURSO.search(slug) and url not in saida:
            saida.append(url)
    return saida


def titulo_da_pagina(texto):
    """O título do concurso, no primeiro cabeçalho do conteúdo ("Concurso da Fundação…"); sem ele, o
    primeiro cabeçalho com um ano ("Secretaria Municipal de Fazenda de Niterói – 2023")."""
    cabecalhos = [ufsc._limpo(c) for c in re.findall(r"<h[1-4]\b[^>]*>(.*?)</h[1-4]>", texto, re.S | re.I)]
    for limpo in cabecalhos:
        if re.search(r"concurso|processo|sele[çc][ãa]o|edital", limpo, re.I):
            return limpo
    for limpo in cabecalhos:
        if re.search(r"\b20\d\d\b", limpo) and len(limpo) < 150:
            return limpo
    achado = re.search(r"<title>(.*?)</title>", texto, re.S | re.I)
    return ufsc._limpo(achado[1]) if achado else ""


def orgao(slug, titulo):
    for padrao, nome in _ORGAOS:
        if padrao.search(slug):
            return nome
    return re.sub(r"\s*[–-]\s*edital.*$", "", re.sub(r"^\s*concurso\s+(?:p[úu]blico\s+)?(?:da|do|de)?\s*", "", titulo, flags=re.I), flags=re.I).strip() or titulo


def ano(slug, titulo, url_da_prova=""):
    for texto in (slug, titulo):
        achado = re.findall(r"(?<!\d)(20\d{2})(?!\d)", texto)
        if achado:
            return int(achado[0])
    no_caminho = re.search(r"/uploads/(20\d{2})/", url_da_prova)
    return int(no_caminho[1]) if no_caminho else None


def ler_pagina(texto, base):
    """Linhas da tabela de provas: [{"cargo", "prova": url, "gabarito": url}] só com gabarito final.
    Sem tabela de cargos (um cargo só), a primeira prova com o primeiro gabarito final."""
    linhas = []
    for linha in ufsc.ler_tabelas(texto, base, definitivo=_DEFINITIVO, fora=_FORA):
        finais = [g for g in linha["gabaritos"] if g["definitivo"]]
        if len(linha["provas"]) == 1 and finais:
            linhas.append({"cargo": linha["cargo"], "prova": linha["provas"][0], "gabarito": finais[0]["url"]})
    if linhas:
        return linhas
    links = []
    for url, rotulo in re.findall(r'<a[^>]+href="([^"]+\.pdf)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        url = urllib.parse.urljoin(base, html.unescape(url).strip())
        nome = f"{ufsc._limpo(rotulo)} {urllib.parse.unquote(url.rsplit('/', 1)[-1])}"
        if _FORA.search(nome):
            continue
        links.append((url, nome))
    provas = [u for u, n in links if re.match(r"prova\b", n, re.I)]
    finais = [u for u, n in links if re.search(r"gabarit", n, re.I) and _DEFINITIVO.search(n)]
    if len(provas) == 1 and len(finais) == 1:
        return [{"cargo": "", "prova": provas[0], "gabarito": finais[0]}]
    return []


def cargo_do_arquivo(url):
    """O cargo no nome do arquivo da prova, quando a página não diz ("ConcursoSMF_2023_Contador_
    ProvaObjetiva.pdf" -> "Contador")."""
    nome = urllib.parse.unquote(url.rsplit("/", 1)[-1]).rsplit(".", 1)[0]
    partes = [p for p in re.split(r"[_\-\s]+", nome) if p and not re.match(r"^(?:concurso\w*|prova\w*|objetiva|discursiva|edital\w*|\d+|[A-Z]{2,6}|n[íi]vel|superior|m[ée]dio|fundamental)$", p, re.I)]
    return " ".join(re.sub(r"(?<=[a-zà-ú])(?=[A-Z])", " ", p) for p in partes)


def cargo_do_titulo(titulo):
    achado = re.search(r"\b(?:cargo|emprego)\s+de\s+(.+?)(?:\s*[–-]\s*edital|$)", titulo, re.I)
    if achado:
        return achado[1].strip()
    return "Inspetor de Polícia Penal" if re.search(r"pol[íi]cia\s+penal", titulo, re.I) else ""


def cargo_da_capa(caminho):
    """O "Cargo: ..." da capa da prova, para quando a página e o nome do arquivo não dizem."""
    try:
        with pymupdf.open(caminho) as documento:
            texto = documento[0].get_text() if documento.page_count else ""
    except (RuntimeError, ValueError):
        return ""
    achado = re.search(r"^\s*(?:cargo|emprego)\s*:\s*(\S.{1,80}?)\s*$", texto, re.I | re.M)
    return achado[1] if achado else ""


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa, de cada concurso, as provas e os gabaritos finais. Pode ser interrompido e retomado: o
    que já foi baixado fica."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    mapas = re.findall(r"<loc>([^<]+)</loc>", rede.baixar(MAPA).decode("utf8", "replace"))
    enderecos = []
    for mapa in mapas:
        if re.search(r"users|taxonom", mapa):
            continue
        enderecos += re.findall(r"<loc>([^<]+)</loc>", rede.baixar(mapa).decode("utf8", "replace"))
    paginas = paginas_de_provas(enderecos)
    avisar(f"COSEAC-UFF: {len(paginas)} páginas de provas no mapa do site")
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0, "nao_concurso": 0}
    for n, url in enumerate(paginas[:so] if so else paginas, 1):
        slug = urllib.parse.urlsplit(url).path.strip("/").rsplit("/", 1)[-1]
        try:
            texto = rede.baixar(url).decode("utf8", "replace")
        except (urllib.error.URLError, OSError, TimeoutError) as erro:
            avisar(f"[{n}] {slug}: a página não abriu ({type(erro).__name__})")
            totais["falhas"] += 1
            continue
        titulo = titulo_da_pagina(texto)
        if _NOME_NAO_E_CONCURSO.search(titulo) and not re.search(r"\bconcurso\b", titulo, re.I):
            totais["nao_concurso"] += 1
            continue
        totais["concursos"] += 1
        linhas = ler_pagina(texto, url)
        if not linhas:
            avisar(f"[{n}] {slug}: sem prova com gabarito final")
            continue
        fora, ocupados = [], set()
        dados = {"slug": slug, "nome": titulo, "url": url, "banca": BANCA, "linhas": [], "fora": fora}
        for linha in linhas:
            item = {"cargo": linha["cargo"] or cargo_do_titulo(titulo) or cargo_do_arquivo(linha["prova"])}
            for parte, sub in (("prova", ""), ("gabarito", "gabaritos/")):
                destino = pasta / "pdf" / slug / f"{sub}{ufsc._nome_local(linha[parte], ocupados)}"
                item[parte] = {"url": linha[parte], "arquivo": str(destino.relative_to(pasta))}
                item[parte]["baixado"] = destino.is_file() or (com_pdf and ufsc._baixar(linha[parte], destino, fora, totais))
            totais["provas"] += item["prova"]["baixado"]
            totais["gabaritos"] += item["gabarito"]["baixado"]
            dados["linhas"].append(item)
        (pasta / "concursos" / f"{slug}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf8")
        totais["com_provas"] += 1
        avisar(f"[{n}] {titulo or slug}: {len(linhas)} provas")
    return totais


# Leitura da prova

LEITOR = 6  # sobe quando a leitura muda, para as provas serem lidas de novo

_INSTRUCOES = re.compile(r"instru[çc][õo]es\s+aos?\s+candidatos?|informa[çc][õo]es\s+da\s+capa\s+deste\s+caderno", re.I)
_LETRA_EM_NEGRITO = re.compile(r"^\s*\*\*\s*\(([A-E])\)\s*\*\*\s*")
_PARTE = re.compile(r"^parte\s+[IVX]+\s*[:–-]\s*(.{3,60})$", re.I)
_BLOCO = re.compile(r"^BLOCO\s+\d{1,2}\s*[:–-]\s*([A-ZÀ-Ü][A-ZÀ-Ü ,]{2,60})$")  # "BLOCO 1 – CONHECIMENTOS GERAIS"
_RASCUNHO = re.compile(r"^(?:espa[çc]o\s+reservado\s+(?:para|ao)\s+rascunho|rascunho)$", re.I)


def _ajustar(itens, corpo, leitura):
    """Tira a capa (com as instruções numeradas, que pareceriam questões), as folhas de rascunho, os
    números de página e os números de linha dos textos ("5", "10", "15" na margem, às vezes em negrito)."""
    capa = {i.pagina for i in itens if not i.figura and i.pagina <= 1 and _INSTRUCOES.search(i.simples)}
    linhas = ufsc._numeros_de_linha(itens, negrito=True)
    textos = [i for i in itens if not i.figura]
    meio = (min((i.x0 for i in textos), default=0) + max((i.x1 for i in textos), default=0)) / 2
    pe = {}  # o pé de cada página: a linha mais baixa dela
    for i in textos:
        pe[i.pagina] = max(pe.get(i.pagina, 0), i.y1)
    # Número da página: sozinho, no pé dela e no meio (às vezes em negrito, como o das questões).
    pagina = {id(i) for i in textos if re.fullmatch(r"\d{1,3}", i.simples.strip()) and i.y1 > pe[i.pagina] - 4
              and abs((i.x0 + i.x1) / 2 - meio) < 30}  # fmt: skip
    # Caderno sem negrito nenhum nos números das questões: vale o número de dois algarismos ("07") com o
    # enunciado ao lado, na mesma linha. Um só algarismo é item de lista ("3 se precisamos...").
    sem_negrito = not any(re.match(r"^\*\*0*\d{1,3}\*\*(?:\s|$)", i.texto.strip()) for i in textos
                          if i.pagina not in capa and id(i) not in pagina)  # fmt: skip
    saida, ultimo_numero = [], 0
    for k, item in enumerate(itens):
        if item.pagina in capa:
            continue
        if item.figura:
            saida.append(item)
            continue
        if _RASCUNHO.match(item.simples.strip()):
            continue
        if id(item) in pagina:
            continue
        parte = (item.negrito and _PARTE.match(item.simples.strip())) or _BLOCO.match(item.simples.strip())
        if parte:
            titulo = ufsc._como_titulo(fgv._Resto(item, parte[1].strip().capitalize() if parte[1].isupper() else parte[1]), corpo)
            titulo.negrito = True
            saida.append(titulo)
            continue
        if k in linhas:
            if not linhas[k].strip():
                continue
            item = fgv._Resto(item, linhas[k])
        if sem_negrito and re.fullmatch(r"\d{2,3}", item.simples.strip()):
            def ao_lado(outro):
                return (outro is not None and not outro.figura and outro.pagina == item.pagina
                        and abs(outro.y0 - item.y0) < 3 and outro.x0 > item.x1)  # fmt: skip
            antes = saida[-1] if saida else None
            if ao_lado(itens[k + 1] if k + 1 < len(itens) else None) or ao_lado(antes):
                item = fgv._Resto(item, f"**{item.simples.strip()}**")
                item.negrito = True
                if ao_lado(antes):  # o começo do enunciado veio antes do número na ordem de leitura
                    saida[-1] = item
                    item = antes
        # O negrito do número continua no começo do enunciado ("**15 “...***não sabemos”*"): o número
        # sai como "**15**", se for o seguinte da sequência.
        junto = re.match(r"^\*\*0*(\d{1,3})\s+(?=\S)", item.texto) if not item.figura else None
        if junto and not re.match(r"^\*\*0*\d{1,3}\*\*", item.texto) and int(junto[1]) == ultimo_numero + 1:
            item = fgv._Resto(item, f"**{junto[1]}** **{item.texto[junto.end():]}")
        numero = None if item.figura else re.match(r"^\*\*0*(\d{1,3})\*\*(?:\s|$)", item.texto.strip())
        if numero and int(numero[1]) == ultimo_numero + 1:
            ultimo_numero += 1
        letra = _LETRA_EM_NEGRITO.match(item.texto)
        if letra:
            item = fgv._Resto(item, f"({letra[1]}) {item.texto[letra.end():]}")
        # Duas alternativas na mesma linha ("(C) por conseguinte. (D) não obstante."): uma linha para cada.
        duas = re.match(r"^\(([A-E])\)\s*(\S.*?)\s+\(([A-E])\)\s*(\S.*)$", item.texto.strip())
        if duas and duas[3] > duas[1]:
            meio_da_linha = item.x0 + (item.x1 - item.x0) * duas.start(3) / max(1, len(item.texto.strip()))
            saida.append(fgv._Resto(item, f"({duas[1]}) {duas[2]}"))
            item = fgv._Resto(item, f"({duas[3]}) {duas[4]}")
            item.x0 = meio_da_linha - 1
        saida.append(item)
    saida = fgv.Itens(saida)
    # O número da primeira questão: o do primeiro "**01**" do caderno, sozinho ou grudado no enunciado
    # (o leitor geral olharia só os sozinhos, e aí começaria na primeira questão de enunciado curto).
    # Vale o primeiro seguido do número seguinte: o "**2**" do rodapé da página não é questão.
    numeros = [int(achado[1]) for i in saida if not i.figura
               for achado in [re.match(r"^\*\*0*(\d{1,3})\*\*(?:\s|$)", i.texto.strip())] if achado]  # fmt: skip
    saida.primeiro = next((n for n, seguinte in zip(numeros, numeros[1:]) if n > 0 and seguinte == n + 1), None)
    return saida


def ler_prova(caminho, recortar=None):
    return fgv.ler_prova(caminho, recortar, _ajustar)


def gabarito_final(caminho):
    """As respostas do gabarito final, ou None quando não se lê ou não diz que é final."""
    import pymupdf

    with pymupdf.open(caminho) as documento:
        lido = ufsc.ler_gabarito(documento)
    if not lido or (re.search(r"preliminar", lido["texto"], re.I) and not lido["definitivo"]):
        return None
    return lido["respostas"]


def preparar_uma(pasta_banca, concurso, linha, respostas):
    """Lê uma prova e grava lidas/<concurso>/<arquivo>.json (figuras em lidas/imagens)."""
    prova = linha["prova"]
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_banca / prova["arquivo"]
    if ufsc.e_objetiva(caminho):
        lida = ler_prova(caminho, recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)))
    else:
        lida = {"questoes": [], "textos": {}, "com_texto": True}
    titulo, sigla = nucepe.titulo_e_sigla(orgao(concurso["slug"], concurso["nome"]))
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": titulo, "sigla": sigla, "cargo_pagina": nucepe._nome_do_cargo(linha["cargo"] or cargo_da_capa(caminho)),
        "orgao_pdf": "", "cargo_pdf": "", "com_texto": lida["com_texto"], "ano": ano(concurso["slug"], concurso["nome"], prova["url"]),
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
