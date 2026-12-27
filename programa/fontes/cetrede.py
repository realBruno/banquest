"""Fundação CETREDE (ligada à UFC): concursos de prefeituras e câmaras do Ceará.

O site (cetredeneoconcursos.com.br) não tem robots.txt nem lista de concursos. Cada concurso tem uma
página em PDF, com um número de três algarismos: Concursos_PDF/NNN_Concurso/NNN_ConcursoNNN.pdf. A
coleta procura essas páginas pelo número, uma de cada vez, e para depois de muitos números seguidos
sem página. Os links da página:

- NNN_PROV_<grupo>.rar (às vezes .pdf): os cadernos de um nível (Superior, Médio, Magistério...), um
  PDF por cargo, com o nome do cargo no nome do arquivo;
- NNN_GABO_<grupo>.pdf: os gabaritos oficiais (depois dos recursos) do mesmo grupo. "R01" ou "R" no
  fim do nome é a republicação, que vale mais que o anterior.

Os outros links (gabarito preliminar GABP, resultados, listas de inscritos, títulos, redações) não são
baixados: muitos têm nomes de candidatos. Só entram as páginas de concurso público ("executar o
Concurso Público"); seleções públicas, processos seletivos e o curso de formação ficam de fora.

O caderno tem, no alto de cada página, "PREFEITURA MUNICIPAL DE X – CE – CARGO – 29/11/2026": daí
vêm o órgão, o cargo e o ano. As questões são lidas pelo leitor da MS Concursos, que tem a mesma
diagramação ("**1. Enunciado**" em negrito, alternativas "a)" a "e)").
"""

import copy
import difflib
import json
import re
import subprocess
import tempfile
import urllib.error
import urllib.parse
import zipfile
from collections import Counter
from pathlib import Path

from programa.fontes import fgv, msconcursos, rede, ufpr, ufsc
from programa.regras import pdf

SITE = "https://www.cetredeneoconcursos.com.br/"
BANCA = "CETREDE"
PASTA = "cetrede"
SEM_PAGINA_SEGUIDAS = 30  # números seguidos sem página, depois da última achada, para a procura parar
ATE = 400


def endereco_da_pagina(numero):
    return f"{SITE}Concursos_PDF/{numero:03d}_Concurso/{numero:03d}_Concurso{numero:03d}.pdf"


# A página do concurso (um PDF com links)

_LINK = re.compile(r"/(\d{3})_(PROV|GABO)_?([A-Za-z0-9]+?)(R\d*)?\.(pdf|rar|zip)$")
_GRUPO_QUE_NAO = re.compile(r"^(curso\w*|ci|cifi\w*|pndevs?)$", re.I)  # curso de formação, curso introdutório dos ACS
_E_CONCURSO = re.compile(r"executar\s+o\s+concurso\s+p[úu]blico", re.I)
_NAO_E_CONCURSO = re.compile(r"sele[çc][ãa]o|seletiv|\bPSS\b|est[áa]gi|bolsist", re.I)


def ler_pagina(documento):
    """{titulo, e_concurso, provas: [{url, grupo}], gabaritos: [{url, grupo, republicacao}]}."""
    texto = re.sub(r"\s+", " ", " ".join(p.get_text() for p in documento)).strip()
    titulo = re.split(r"\s+(?:O\s+Centro\s+de\s+Treinamento|A\s+Funda[çc][ãa]o\s+de\s+Apoio)", texto)[0]
    titulo = re.sub(r"^\d+/\d+\s*", "", titulo).strip()
    provas, gabaritos, vistos = [], [], set()
    for pagina in documento:
        for link in pagina.get_links():
            url = link.get("uri") or ""
            achado = _LINK.search(url)
            if not achado or url in vistos or _GRUPO_QUE_NAO.match(achado[3]):
                continue
            vistos.add(url)
            if achado[2] == "PROV":
                provas.append({"url": url, "grupo": achado[3] + (achado[4] or "")})
            else:
                gabaritos.append({"url": url, "grupo": achado[3], "republicacao": bool(achado[4])})
    e_concurso = bool(_E_CONCURSO.search(texto)) and not _NAO_E_CONCURSO.search(titulo)
    return {"titulo": titulo[:300], "e_concurso": e_concurso, "provas": provas, "gabaritos": gabaritos}


# Os pacotes de cadernos (.rar ou .zip)


def _nome_local(nome, ocupados):
    local = re.sub(r"[^\w.-]+", "_", ufsc._sem_acento(nome)).strip("_.") or "caderno.pdf"
    if not local.lower().endswith(".pdf"):
        local += ".pdf"
    base, k = local, 2
    while local.lower() in ocupados:
        local = f"{Path(base).stem}-{k}.pdf"
        k += 1
    ocupados.add(local.lower())
    return local


def extrair(conteudo, pasta_destino):
    """Os PDFs de um pacote .rar ou .zip, gravados em pasta_destino com nomes seguros. Devolve
    [(nome no pacote, nome gravado)]. Fica só o nome do arquivo (as pastas do pacote não contam), e só o
    que é arquivo comum e começa como PDF."""
    pasta_destino.mkdir(parents=True, exist_ok=True)
    saida, ocupados = [], set()

    def guardar(nome, corpo):
        nome = nome.replace("\\", "/").rsplit("/", 1)[-1]
        if not corpo.startswith(b"%PDF") or not nome:
            return
        local = _nome_local(nome, ocupados)
        (pasta_destino / local).write_bytes(corpo)
        saida.append((nome, local))

    if conteudo.startswith(b"PK"):
        import io

        with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
            for info in pacote.infolist():
                if not info.is_dir() and info.filename.lower().endswith(".pdf") and info.file_size < rede.LIMITE:
                    guardar(info.filename, pacote.read(info))
    elif conteudo.startswith(b"Rar!"):
        with tempfile.TemporaryDirectory(dir=pasta_destino.parent) as temporaria:
            pacote, dentro = Path(temporaria) / "pacote.rar", Path(temporaria) / "dentro"
            pacote.write_bytes(conteudo)
            dentro.mkdir()
            # "e": tudo na mesma pasta, sem as pastas do pacote; "-p-": sem senha; "-or": nomes repetidos ganham número
            subprocess.run(["unrar", "e", "-p-", "-or", "-y", "-idq", "--", str(pacote), f"{dentro}/"],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=600, check=False)  # fmt: skip
            for arquivo in sorted(dentro.iterdir()):
                if arquivo.is_file() and not arquivo.is_symlink() and arquivo.suffix.lower() == ".pdf":
                    guardar(arquivo.name, arquivo.read_bytes())
    return saida


def _cadernos(pasta, prova, com_pdf, fora, totais):
    """As linhas (uma por caderno) de um link PROV: baixa e abre o pacote na primeira vez; depois, lê a
    lista guardada em cadernos.json."""
    pasta_grupo = pasta / "pdf" / prova["slug"] / prova["grupo"]
    lista = pasta_grupo / "cadernos.json"
    if lista.is_file():
        itens = json.loads(lista.read_text(encoding="utf8"))
    elif not com_pdf:
        return []
    else:
        try:
            corpo = rede.baixar(prova["url"])
        except (urllib.error.URLError, OSError, TimeoutError) as erro:  # rede.Recusado não entra aqui: a coleta para
            fora.append({"url": prova["url"], "motivo": f"o arquivo não abriu ({type(erro).__name__})"})
            totais["falhas"] += 1
            return []
        if corpo.startswith(b"%PDF"):
            nome = urllib.parse.unquote(prova["url"].rsplit("/", 1)[-1])
            pasta_grupo.mkdir(parents=True, exist_ok=True)
            local = _nome_local(nome, set())
            (pasta_grupo / local).write_bytes(corpo)
            itens = [(nome, local)]
        else:
            itens = extrair(corpo, pasta_grupo)
        if not itens:
            fora.append({"url": prova["url"], "motivo": "o pacote não tem PDF que abra"})
            totais["falhas"] += 1
            return []
        lista.write_text(json.dumps(itens, ensure_ascii=False), encoding="utf8")
    return [{"grupo": prova["grupo"],
             "prova": {"url": prova["url"], "nome": nome, "arquivo": str((pasta_grupo / local).relative_to(pasta)), "baixado": True}}
            for nome, local in itens]  # fmt: skip


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Procura as páginas dos concursos pelo número e baixa, de cada concurso público, os cadernos e os
    gabaritos oficiais. Pode ser interrompido e retomado: o que já foi baixado fica."""
    import pymupdf

    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    (pasta / "paginas").mkdir(exist_ok=True)
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0}
    numero, ultima = 0, 0
    while numero < ATE and numero < max(ultima, SEM_PAGINA_SEGUIDAS) + SEM_PAGINA_SEGUIDAS:
        if so and totais["concursos"] >= so:
            break
        numero += 1
        url = endereco_da_pagina(numero)
        try:
            corpo = rede.baixar(url)
        except urllib.error.HTTPError as erro:
            if erro.code != 404:
                avisar(f"[{numero:03d}] a página não abriu (HTTP {erro.code})")
                totais["falhas"] += 1
            continue
        except (urllib.error.URLError, OSError, TimeoutError) as erro:
            avisar(f"[{numero:03d}] a página não abriu ({type(erro).__name__})")
            totais["falhas"] += 1
            continue
        if not corpo.startswith(b"%PDF"):
            continue
        ultima = numero
        (pasta / "paginas" / f"{numero:03d}.pdf").write_bytes(corpo)
        with pymupdf.open(stream=corpo, filetype="pdf") as documento:
            pagina = ler_pagina(documento)
        if not pagina["e_concurso"]:
            avisar(f"[{numero:03d}] {pagina['titulo'][:70]}: não é concurso público")
            continue
        totais["concursos"] += 1
        if not pagina["provas"] or not pagina["gabaritos"]:
            avisar(f"[{numero:03d}] {pagina['titulo'][:70]}: sem cadernos com gabarito oficial no site")
            continue
        slug = f"{numero:03d}"
        ficha = {"slug": slug, "numero": numero, "nome": pagina["titulo"], "url": url, "banca": BANCA,
                 "linhas": [], "gabaritos": [], "fora": []}  # fmt: skip
        for prova in pagina["provas"]:
            linhas = _cadernos(pasta, {**prova, "slug": slug}, com_pdf, ficha["fora"], totais)
            ficha["linhas"] += linhas
            totais["provas"] += len(linhas)
        ocupados = set()
        for gabarito in pagina["gabaritos"]:
            destino = pasta / "pdf" / slug / "gabaritos" / ufsc._nome_local(gabarito["url"], ocupados)
            item = {**gabarito, "arquivo": str(destino.relative_to(pasta))}
            item["baixado"] = destino.is_file() or (com_pdf and ufsc._baixar(gabarito["url"], destino, ficha["fora"], totais))
            ficha["gabaritos"].append(item)
            totais["gabaritos"] += item["baixado"]
        (pasta / "concursos" / f"{slug}.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf8")
        totais["com_provas"] += 1
        avisar(f"[{numero:03d}] {pagina['titulo'][:70]}: {len(ficha['linhas'])} cadernos, {len(ficha['gabaritos'])} gabaritos")
    return totais


# O gabarito oficial: o órgão, "GABARITOS OFICIAIS", "NÍVEL.: SUPERIOR"; depois "CONHECIMENTOS GERAIS"
# (às vezes "CONHECIMENTOS GERAIS – CARGO A / CARGO B", um bloco para cada turno) com linhas de números
# (01 a 10...) e, logo abaixo, as letras ("NULA": anulada); depois "CONHECIMENTOS ESPECÍFICOS" e, para
# cada cargo, o nome dele e as linhas das questões dele. Cada cargo usa o bloco de gerais que vem antes.

_RESPOSTA = re.compile(r"^([A-E]|X|\*|NULA|ANULADA)$", re.I)
_NUMERO = re.compile(r"^\d{1,3}$")
_GERAIS = re.compile(r"^\W*conhecimentos\s+gerais\b", re.I)
_ESPECIFICOS = re.compile(r"^\W*conhecimentos\s+espec[íi]ficos\b", re.I)
_CABECALHO = re.compile(r"^\W*(prefeitura|c[âa]mara\s+municipal|cons[óo]rcio|secretaria\b|instituto\b|autarquia|"
                        r"concursos?\s+p[úu]blic|gabaritos?\b|n[íi]vel\b|republica|retifica|dos\s+cargos|edital|"
                        r"p[áa]gina|fundação|\d+\s*$)", re.I)  # fmt: skip
_AVISO = re.compile(r"\b(devido|anulad\w*|portanto|repetid\w*|aten[çc][ãa]o|observa[çc]|prova\s+de)\b", re.I)  # aviso da banca no meio
_PRELIMINAR = re.compile(r"^\W*gabaritos?\s+(?:oficia\w*\s+)?preliminar", re.I)
_ORGAO = re.compile(r"^\W*(prefeitura|c[âa]mara|cons[óo]rcio|secretaria|instituto|autarquia)\b", re.I)
_EDITAL = re.compile(r"edital\s*(?:n[º°o.]*\s*)?\d+\s*[/-]\s*(\d{4})", re.I)


def ler_gabarito(documento):
    """{orgao, ano, preliminar, gerais: [{respostas, quebrado}], cargos: [{rotulo, geral, respostas, quebrado}]}.
    `geral` é o índice do bloco de gerais que vale para o cargo; `quebrado`: uma linha de letras não
    bateu com a de números, e o bloco não serve. `preliminar`: o título diz "GABARITOS PRELIMINARES"
    (aconteceu com um arquivo de nome GABO). Há gabaritos sem os títulos "CONHECIMENTOS...": só o
    nome do cargo e as linhas dele. Um aviso da banca entre os cargos ("DEVIDO A PROBLEMAS... SERÁ
    REPETIDA") não entra no nome do cargo seguinte."""
    lido = {"orgao": "", "ano": None, "preliminar": False, "gerais": [], "cargos": []}
    secao, rotulo, numeros, atual = None, [], None, None
    for pagina in documento:
        for _, palavras in msconcursos._linhas(pagina):
            fichas = [p[4] for p in palavras]
            texto = " ".join(fichas).strip()
            if numeros is not None:
                espera, numeros = numeros, None
                if fichas and all(_RESPOSTA.match(f) for f in fichas):
                    if atual is not None and len(fichas) == len(espera):
                        for n, r in zip(espera, fichas):
                            atual["respostas"][n] = r.upper() if len(r) == 1 and r.upper() in "ABCDE" else None
                    elif atual is not None:
                        atual["quebrado"] = True
                    continue
            if fichas and all(_NUMERO.match(f) for f in fichas):
                numeros, atual = [int(f) for f in fichas], None
                if secao == "gerais":
                    atual = lido["gerais"][-1]
                elif secao in ("especificos", None):
                    if rotulo or (secao == "especificos" and not lido["cargos"]):  # sem nome: o cargo do título, se houver
                        geral = len(lido["gerais"]) - 1 if lido["gerais"] else None
                        nome = " ".join(rotulo) or lido.get("cargo_do_titulo", "")
                        lido["cargos"].append({"rotulo": nome, "geral": geral, "respostas": {}, "quebrado": False})
                        rotulo = []
                    atual = lido["cargos"][-1] if lido["cargos"] else None
                continue
            if not texto:
                continue
            if _PRELIMINAR.match(texto):
                lido["preliminar"] = True
            if not lido["ano"] and _EDITAL.search(texto):
                lido["ano"] = int(_EDITAL.search(texto)[1])
            if not lido["orgao"] and _ORGAO.match(texto):
                lido["orgao"] = re.sub(r"\s*[-–—/]\s*CE\s*$", "", texto).strip()
            if _GERAIS.match(texto):
                if secao is None and rotulo:
                    lido["cargo_do_titulo"] = " ".join(rotulo)  # "AGENTE COMUNITÁRIO DE SAÚDE" logo abaixo de "GABARITOS OFICIAIS"
                secao, rotulo = "gerais", []
                lido["gerais"].append({"respostas": {}, "quebrado": False})
            elif _ESPECIFICOS.match(texto):
                secao, rotulo = "especificos", []
            elif secao in ("especificos", None) and not _CABECALHO.match(texto):
                rotulo = [] if _AVISO.search(texto) or len(texto) > 120 else rotulo + [texto]
    return lido


_SIGLAS = {"PEB": "EDUCACAO BASICA"}  # "PROFESSOR PEB II" no arquivo, "PROFESSOR DE EDUCAÇÃO BÁSICA II" no gabarito


def _normal(nome):
    palavras = re.sub(r"[^A-Z0-9]+", " ", ufsc._sem_acento(nome or "").upper()).split()
    palavras = " ".join(_SIGLAS.get(p, p) for p in palavras).split()
    return " ".join(p for p in palavras if p not in {"DE", "DA", "DO", "DAS", "DOS", "E", "EM", "OK"})  # "CARGO - OK.pdf"


def parecido(a, b):
    """De 0 a 1. Se todas as palavras de `a` (o nome do caderno, três ou mais) estão em `b` (o nome no
    gabarito, mais longo: "LÍNGUA INGLESA" em "LINGUAGENS E CÓDIGOS – LÍNGUA INGLESA"), pelo menos 0,9."""
    a, b = _normal(a), _normal(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    nota = difflib.SequenceMatcher(None, a, b).ratio()
    if len(a.split()) >= 3 and set(a.split()) <= set(b.split()):
        nota = max(nota, 0.9)
    return nota


def juntar(original, republicacao):
    """A republicação vale mais: os gerais dela trocam os do original (questão por questão) e os cargos
    dela trocam os de mesmo nome. Cargo que não estava no original entra."""
    novo = copy.deepcopy(original)
    novos_gerais = republicacao["gerais"]
    if not republicacao["cargos"]:
        if len(novos_gerais) == len(novo["gerais"]):  # sem cargos: só dá para saber a quem vale se os blocos batem
            for g, r in zip(novo["gerais"], novos_gerais):
                if not r["quebrado"]:
                    g["respostas"].update(r["respostas"])
        return novo
    for cargo in republicacao["cargos"]:
        geral = None
        if cargo["geral"] is not None:
            base = novo["gerais"][0]["respostas"] if len(novo["gerais"]) == 1 else {}
            novo["gerais"].append({"respostas": {**base, **novos_gerais[cargo["geral"]]["respostas"]},
                                   "quebrado": novos_gerais[cargo["geral"]]["quebrado"]})  # fmt: skip
            geral = len(novo["gerais"]) - 1
        alvo = next((c for c in novo["cargos"] if parecido(c["rotulo"], cargo["rotulo"]) >= 0.95), None)
        if alvo is None:
            novo["cargos"].append({**copy.deepcopy(cargo), "geral": geral if geral is not None else (0 if novo["gerais"] else None)})
            continue
        alvo["respostas"], alvo["quebrado"] = dict(cargo["respostas"]), cargo["quebrado"]
        if geral is not None:
            alvo["geral"] = geral
    return novo


def respostas_dos_cargos(lido):
    """[(rótulo, respostas)]: os gerais de cada cargo mais as questões dele. Um gabarito só com gerais,
    sem nenhum cargo, vale com rótulo vazio (para um grupo de um caderno só)."""
    saida = []
    for cargo in lido["cargos"]:
        geral = lido["gerais"][cargo["geral"]] if cargo["geral"] is not None else None
        if cargo["quebrado"] or (geral and geral["quebrado"]):
            continue
        saida.append((cargo["rotulo"], {**(geral["respostas"] if geral else {}), **cargo["respostas"]}))
    if not lido["cargos"] and len(lido["gerais"]) == 1 and not lido["gerais"][0]["quebrado"]:
        saida.append(("", dict(lido["gerais"][0]["respostas"])))
    return saida


def escolher(nomes, candidatos, sozinho=False, minimo=0.85):
    """Entre os cargos dos gabaritos ([(rótulo, respostas)]), o do caderno, pelo nome. (respostas,
    rótulo) ou (None, motivo). `sozinho`: o grupo tem um caderno só; aí um gabarito de um cargo só
    (ou sem cargo) serve mesmo com o nome menos parecido."""
    nomes = [n for n in nomes if n]
    if not candidatos:
        return None, "sem gabarito do grupo"
    notas = sorted(((max((parecido(n, r) for n in nomes), default=0.0), k) for k, (r, _) in enumerate(candidatos)), reverse=True)
    melhor, k = notas[0]
    if sozinho and len(candidatos) == 1 and (melhor >= 0.5 or not candidatos[0][0]):
        return candidatos[0][1], candidatos[0][0]
    if melhor < minimo:
        return None, f"nenhum cargo do gabarito parece com {nomes[:1]} (o mais parecido: {candidatos[k][0]!r})"
    empatados = [candidatos[j] for nota, j in notas if nota > melhor - 0.05]
    if any(c[1] != candidatos[k][1] for c in empatados):
        return None, f"mais de um cargo do gabarito parece com {nomes[:1]}: {[c[0] for c in empatados]}"
    return candidatos[k][1], candidatos[k][0]


def _cobre(respostas, numeros):
    return not numeros or len(numeros & set(respostas)) >= 0.9 * len(numeros)


def escolher_no_concurso(grupo, nomes, gabaritos, sozinho=False, numeros=None):
    """O gabarito do caderno: primeiro no mesmo grupo (PROV_Medio -> GABO_Medio); depois nos grupos de
    nome parecido (GABO_MedioM, GABO_MedioT); por fim em qualquer grupo, mas só com o nome igual.
    `numeros`: os números das questões que a leitura achou; o gabarito precisa ter resposta para quase
    todos (o da prova de inglês repetida, só de 41 a 60, não serve para o caderno de 60 questões).
    (respostas, rótulo, grupo do gabarito) ou (None, motivo, None)."""
    exatos = [g for g in gabaritos if g == grupo]
    vizinhos = [g for g in gabaritos if g != grupo and (g.startswith(grupo) or grupo.startswith(g))]
    resto = [g for g in gabaritos if g not in exatos and g not in vizinhos]
    motivo = "sem gabarito do grupo"
    for grupos, minimo, pode_sozinho in ((exatos, 0.85, sozinho), (vizinhos, 0.85, False), (resto, 1.0, False)):
        candidatos = [(r, respostas, g) for g in grupos for r, respostas in respostas_dos_cargos(gabaritos[g]) if _cobre(respostas, numeros)]
        if not candidatos:
            continue
        respostas, rotulo = escolher(nomes, [(r, x) for r, x, _ in candidatos], pode_sozinho, minimo)
        if respostas:
            return respostas, rotulo, next(g for r, x, g in candidatos if x is respostas)
        if grupos is exatos:
            motivo = rotulo
    return None, motivo, None


# O caderno

_CABECALHO_DO_CADERNO = re.compile(r"^(?P<orgao>.+?)\s+[–—-]\s+(?P<uf>[A-Z]{2})\s+[–—-]\s+(?P<cargo>.+?)\s+[–—-]\s+"
                                   r"(?P<data>\d{1,2}/\d{1,2}/\d{4})\b")  # fmt: skip


def cabecalho(caminho):
    """{orgao, uf, cargo, ano} da linha do alto das páginas; {} se não achar."""
    import pymupdf

    with pymupdf.open(caminho) as documento:
        for pagina in list(documento)[:3]:
            for linha in pagina.get_text().splitlines()[:8]:
                achado = _CABECALHO_DO_CADERNO.match(re.sub(r"\s+", " ", linha).strip())
                if achado:
                    return {"orgao": achado["orgao"], "uf": achado["uf"], "cargo": achado["cargo"], "ano": int(achado["data"][-4:])}
    return {}


_PEQUENAS = {"de", "da", "do", "das", "dos", "e", "em", "a", "o", "as", "os", "ao", "no", "na", "nos", "nas", "com", "para"}


_SIGLAS_DE_CARGO = {"PEB", "NASF", "CAPS", "SAAE", "AEE", "CAD", "PSF", "CRAS", "CREAS", "UBS", "SUS", "ACS", "ACE", "SAMU", "CEO"}


def nome_do_cargo(texto):
    """'CIRURGIÃO DENTISTA – HOSPITAL' -> 'Cirurgião Dentista – Hospital'; 'MOTORISTA (CATEGORIA AB)' ->
    'Motorista (Categoria AB)'. Texto que já tem minúsculas fica como está."""
    texto = re.sub(r"\s+", " ", texto or "").strip(" -–.:")
    texto = re.sub(r"\s*\(\s*", " (", re.sub(r"\s*\)", ")", texto)).strip()
    if texto != texto.upper():
        return texto[:1].upper() + texto[1:]
    palavras = []
    for k, palavra in enumerate(texto.split(" ")):
        so_letras = re.sub(r"\W", "", palavra)
        if k and palavra.lower() in _PEQUENAS:
            palavras.append(palavra.lower())
        elif (re.fullmatch(r"[IVX]+|[A-Z]{1,2}|[B-DF-HJ-NP-TV-Z]{2,}", so_letras) and so_letras.lower() not in _PEQUENAS) or so_letras in _SIGLAS_DE_CARGO:
            palavras.append(palavra)  # II, AB, D, TI: siglas e números romanos ficam em maiúsculas
        else:
            palavras.append(re.sub(r"^(\W*)(\w)(.*)$", lambda m: m[1] + m[2].upper() + m[3].lower(), palavra))  # "(CATEGORIA" -> "(Categoria"
    return " ".join(palavras)


def _orgao(cabecalho_do_caderno, gabaritos, concurso):
    orgao = cabecalho_do_caderno.get("orgao") or next((g["orgao"] for g in gabaritos.values() if g["orgao"]), "")
    if orgao:
        return f"{ufpr.nome_proprio(orgao)}/{cabecalho_do_caderno.get('uf') or 'CE'}"
    return re.sub(r"^concurso\s+p[úu]blico\s+(?:d[aeo]\s+)?", "", concurso.get("nome", ""), flags=re.I).strip()


LEITOR = 6


def _gabaritos_do_concurso(pasta_banca, concurso):
    """{grupo: gabarito lido}, com as republicações já juntadas ao original."""
    import pymupdf

    por_grupo = {}
    for g in sorted(concurso["gabaritos"], key=lambda g: (g.get("republicacao", False), g["arquivo"])):
        if not g.get("baixado"):
            continue
        try:
            with pymupdf.open(pasta_banca / g["arquivo"]) as documento:
                lido = ler_gabarito(documento)
        except Exception:  # gabarito estragado: fica de fora
            continue
        if lido["preliminar"] or (not lido["gerais"] and not lido["cargos"]):
            continue
        por_grupo[g["grupo"]] = juntar(por_grupo[g["grupo"]], lido) if g["grupo"] in por_grupo else lido
    return por_grupo


def preparar_uma(pasta_banca, concurso, linha, gabaritos):
    """Lê um caderno e grava lidas/<concurso>/<grupo>/<arquivo>.json (figuras em lidas/imagens)."""
    prova = linha["prova"]
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_banca / prova["arquivo"]
    cab = cabecalho(caminho)
    nomes = [re.sub(r"\.pdf$", "", prova["nome"], flags=re.I), cab.get("cargo", "")]
    lida = msconcursos.ler_prova(caminho, recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)))
    numeros = {q["numero"] for q in lida["questoes"]}
    respostas, rotulo, grupo = escolher_no_concurso(linha["grupo"], nomes, gabaritos, linha.get("sozinho", False), numeros)
    if respostas and numeros and min(numeros) > 1:
        respostas = {n: r for n, r in respostas.items() if n >= min(numeros)}  # caderno só da parte específica (41 a 60)
    ano = cab.get("ano") or next((g["ano"] for g in gabaritos.values() if g["ano"]), None)
    cargo = (rotulo if respostas and rotulo else "") or cab.get("cargo") or nomes[0]
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": _orgao(cab, gabaritos, concurso), "sigla": "",
        "cargo_pagina": nome_do_cargo(cargo), "orgao_pdf": "", "cargo_pdf": cab.get("cargo", ""),
        "com_texto": lida["com_texto"], "ano": ano, "codigo": None, "tipo_da_prova": "1",
        "gabarito": {"tipo": "1", "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None,
        "sem_gabarito": None if respostas else rotulo, "gabarito_de": f"{grupo}: {rotulo}" if respostas else None,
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
    """Os cadernos baixados, sem as cópias idênticas (o mesmo arquivo em dois pacotes): fica o primeiro."""
    import hashlib

    vistos, saida = set(), []
    for linha in linhas:
        if not linha["prova"].get("baixado"):
            continue
        resumo = hashlib.sha256((pasta_banca / linha["prova"]["arquivo"]).read_bytes()).hexdigest()
        if resumo not in vistos:
            vistos.add(resumo)
            saida.append(linha)
    return saida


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
        linhas = _sem_copias(pasta_banca, concurso["linhas"])
        por_grupo = Counter(l["grupo"] for l in linhas)
        novas = [l for l in linhas if not _ja_lida(pasta_banca, l["prova"]["arquivo"])]
        if novas:
            gabaritos = _gabaritos_do_concurso(pasta_banca, concurso)
            trabalhos += [(pasta_banca, concurso, {**l, "sozinho": por_grupo[l["grupo"]] == 1}, gabaritos) for l in novas]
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
