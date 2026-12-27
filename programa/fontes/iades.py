"""IADES: processos encerrados em iades.com.br/inscricao, com as provas aplicadas e os gabaritos.

A página de cada processo lista os documentos com a data ("25/11/2013 - Provas objetivas aplicadas
em 24/11/2013"). As provas vêm num .zip (um PDF por cargo e tipo) ou num PDF só. Os gabaritos são um
PDF para todos os cargos, cada um com o código ("201 – Auxiliar de Fiscalização") e, quando há mais
de um tipo, o tipo ("Prova Tipo “A”"). Os tipos têm as mesmas questões em outra ordem: só o tipo A
(ou o U, de tipo único) é lido. Arquivos .rar ficam de fora: este computador não os abre.

O robots.txt do site permite programas (verificado em 21/12/2026). Ver PLANO-MAIS-QUESTOES.md.
"""

import html
import io
import json
import re
import shutil
import urllib.error
import zipfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

from programa.fontes import fgv, rede
from programa.regras import bancas, pdf

SITE = "https://iades.com.br/inscricao/"
LISTA = SITE + "?v=encerrado"
PAGINA = SITE + "ProcessoSeletivo.aspx?id={}"
BANCA = "IADES"
PASTA = "iades"

_PROVA = re.compile(r"aplicad|caderno", re.I)
_PROVA_FORA = re.compile(r"gabarit|resultado|verifica[çc][ãa]o de aprendizagem|discursiv|reda[çc][ãa]o|pr[áa]tic|t[íi]tulos"
                         r"|escrita|recurso|justificativ|comunicado|convoca|loca(l|is) de|espelho", re.I)  # fmt: skip
_GABARITO_FORA = re.compile(r"justificativ|recurso|comunicado|verifica[çc][ãa]o de aprendizagem|discursiv|padr[ãa]o"
                            r"|resultado|pr[áa]tic|escrita", re.I)  # fmt: skip
_DEFINITIVO = re.compile(r"definitiv|\bfina(l|is)\b|ap[óo]s (a an[áa]lise d[oe]s )?recursos", re.I)
_NAO_E_CONCURSO = re.compile(r"vestibular|resid[êe]ncia|\bres\.\s*multiprofissional|p[óo]s-?gradua|mestrado|doutorado"
                             r"|transfer[êe]ncia|especializa[çc][ãa]o|verifica[çc][ãa]o de aprendizagem"
                             r"|ingresso n[oa]s? col[ée]gio|t[íi]tulo de especialista|exame de conhecimento"
                             r"|ingresso nos cursos|ingresso de estudantes|educa[çc][ãa]o profissional t[ée]cnica", re.I)  # fmt: skip
# "Curso de Formação" como tipo do processo é a etapa de quem já passou; no texto do concurso
# ("admissão ao Curso de Formação de Praças") é o próprio concurso, e fica.
_SO_NO_TIPO = re.compile(r"curso de forma", re.I)
_PEQUENAS = {"de", "da", "do", "das", "dos", "e", "em", "a", "o", "para", "com", "na", "no", "nas", "nos"}
# Palavras curtas que não são sigla, num nome todo em maiúsculas ("RIO DE JANEIRO", "MATO GROSSO DO SUL")
_PALAVRAS = {"rio", "sul", "são", "sao", "boa", "alto", "mato", "novo", "nova", "vale", "mar", "luz", "paz", "sol",
             "belo", "bela", "real", "lago", "dom", "ouro", "pará", "pau", "bom", "rei", "vila", "foz", "zona", "área",
             "meio", "arte", "lei", "vida", "saúde", "obra", "obras", "ação", "base", "cais", "ilha", "feira"}  # fmt: skip


def _limpo(texto):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<br\s*/?>", " ", texto or "", flags=re.I))).strip()


def _sem_tags(texto):
    return _limpo(re.sub(r"<[^>]+>", " ", texto or ""))


def _data(texto):
    achado = re.match(r"\s*(\d{1,2})/(\d{1,2})/(\d{4})", texto)
    return f"{achado[3]}-{int(achado[2]):02d}-{int(achado[1]):02d}" if achado else None


def nome_proprio(texto):
    """ "CONSELHO DE ARQUITETURA" -> "Conselho de Arquitetura"; siglas curtas ficam como estão."""
    palavras = []
    for k, p in enumerate(texto.split()):
        nucleo = p.strip(",.;:()")
        partes = re.split(r"[-/]", nucleo)
        sigla = (len(nucleo) <= 4 or (len(partes) > 1 and all(0 < len(x) <= 5 for x in partes))  # CAU, CAU-SE, SES/DF
                 or (p.startswith("(") and p.rstrip(",.;:").endswith(")") and len(nucleo) <= 10))  # (QOPMM)  # fmt: skip
        if p.upper() == p and re.search(r"[A-Z]", p) and sigla and p.lower() not in _PEQUENAS \
                and p.lower().strip(",.;:") not in _PALAVRAS:  # fmt: skip
            palavras.append(p)  # sigla: CAU-SE, ANPD, TI
        elif k and p.lower() in _PEQUENAS:
            palavras.append(p.lower())
        else:
            palavras.append(p[:1].upper() + p[1:].lower())
    return " ".join(palavras)


# Coleta


def ler_lista(texto):
    """Códigos dos processos na lista de encerrados."""
    return list(dict.fromkeys(re.findall(r"ProcessoSeletivo\.aspx\?id=([0-9a-fA-F]+)", texto)))


def _span(texto, nome):
    achado = re.search(rf'id="CPHMain_ps_{nome}"[^>]*>(.*?)</span>', texto, re.S)
    return _sem_tags(achado[1]) if achado else ""


def _sigla(chamada, orgao):
    for texto in (chamada, orgao):
        for achado in reversed(re.findall(r"\(([A-ZÀ-Ý][A-ZÀ-Ý0-9/ -]{1,18})\)", texto)):
            if achado.strip().upper() == achado.strip():
                return achado.strip()
    inicio = re.match(r"([A-ZÀ-Ý][A-ZÀ-Ý0-9/-]{1,14})\s+[–-]\s", orgao)
    if inicio:
        return inicio[1]
    fim = re.search(r"\s[–-]\s*([A-ZÀ-Ý][A-ZÀ-Ý0-9/-]{1,14})\s*$", orgao)  # "Empresa de Nuvens - EMNU"
    return fim[1] if fim and fim[1].upper() == fim[1] else ""


def titulo_e_sigla(orgao, chamada):
    """ "CONSELHO REGIONAL DE NUVENS" e "Concurso ... (CRN)" -> ("Conselho Regional de Nuvens - CRN", "CRN")."""
    sigla = _sigla(chamada, orgao)
    nome = nome_proprio(re.sub(r"^[A-ZÀ-Ý0-9/-]{2,15}\s+[–-]\s+", "", orgao)) if orgao else ""
    if sigla:
        nome = re.sub(rf"\s*\(\s*{re.escape(sigla)}\s*\)|\s+[–-]\s*{re.escape(sigla)}$", "", nome, flags=re.I).strip(" .-–")
    titulo = f"{nome} - {sigla}" if sigla and sigla.lower() not in nome.lower() else nome
    return titulo or chamada, sigla


def ler_pagina(texto):
    """Órgão, tipo do processo, provas e gabaritos da página de um processo."""
    orgao = _span(texto, "lblnmEntidade")
    chamada = _span(texto, "lbldeChamadaProcessoSeletivo")
    titulo, sigla = titulo_e_sigla(orgao, chamada)
    provas, gabaritos, vistos = [], [], set()
    for achado in re.finditer(r'<a[^>]+href="([^"]+/upload/[^"]+)"[^>]*>(.*?)</a>', texto, re.S):
        url, rotulo = html.unescape(achado[1]), _sem_tags(achado[2])
        if url in vistos:
            continue
        data = _data(rotulo)
        assunto = re.sub(r"^\d{1,2}/\d{1,2}/\d{4}\s*[-–]\s*", "", rotulo)
        extensao = url.rsplit(".", 1)[-1].lower()
        if re.search(r"gabarit", assunto, re.I):
            if _GABARITO_FORA.search(assunto) or extensao != "pdf":
                continue
            tipo = "definitivo" if _DEFINITIVO.search(assunto) else "preliminar"
            gabaritos.append({"tipo": tipo, "url": url, "data": data, "rotulo": assunto})
        elif _PROVA.search(assunto) and not _PROVA_FORA.search(assunto) and extensao in ("pdf", "zip", "rar"):
            codigos = re.findall(r"\b(\d{3,4})\b", re.sub(r"\d{1,2}/\d{1,2}/\d{2,4}", " ", assunto))
            provas.append({"url": url, "data": data, "rotulo": assunto, "codigos": codigos})
        else:
            continue
        vistos.add(url)
    # O código da página (?id=...) muda de uma visita para outra; o número da pasta dos documentos
    # ("/upload/1367/") não. É ele que identifica o processo aqui.
    numeros = Counter(re.findall(r"/upload/(\d+)/", texto))
    return {"orgao": orgao, "tipo_processo": _span(texto, "lbldeTipoProcessoSeletivo"), "chamada": chamada,
            "titulo": titulo, "sigla": sigla, "numero": numeros.most_common(1)[0][0] if numeros else None,
            "provas": provas, "gabaritos": gabaritos}  # fmt: skip


def e_concurso(dados):
    """Concurso público ou seleção pública; vestibular, residência e cursos ficam de fora."""
    if _SO_NO_TIPO.search(dados.get("tipo_processo") or ""):
        return False
    juntos = " ".join((dados.get("tipo_processo") or "", dados.get("orgao") or "", dados.get("chamada") or ""))
    return not _NAO_E_CONCURSO.search(juntos) and bancas.e_concurso(dados.get("titulo"))


_CODIGO_NO_NOME = re.compile(r"(?<![\d/])(\d{3,4})(?![\d/])")
_TIPO_NO_NOME = re.compile(r"tipo\s*[“\"'_-]?\s*([A-Z])(?![a-z])", re.I)


def codigo_e_tipo_do_nome(nome):
    """ "202 Assistente de Atendimento - Tipo A.pdf" -> ("202", "A"); "Emprego 102.pdf" -> ("102", None)."""
    base = re.sub(r"\.pdf$", "", nome, flags=re.I)
    tipo = _TIPO_NO_NOME.search(base)
    codigo = _CODIGO_NO_NOME.search(_TIPO_NO_NOME.sub(" ", base))
    return (codigo[1] if codigo else None), (tipo[1].upper() if tipo else None)


def _preferencia(tipo):
    return {"A": 0, "U": 1, "1": 2, None: 3}.get(tipo, 4)


def escolher_tipos(nomes):
    """Um PDF por cargo: o tipo A (ou U, ou o único). Os outros tipos têm as mesmas questões."""
    grupos = {}
    for nome in sorted(nomes):
        codigo, tipo = codigo_e_tipo_do_nome(Path(nome).name)
        chave = codigo or re.sub(r"\s+", " ", _TIPO_NO_NOME.sub("", Path(nome).stem)).strip(" -_").lower()
        grupos.setdefault(chave, []).append((_preferencia(tipo), nome))
    return sorted(min(lista)[1] for lista in grupos.values())


def _seguro(nome):
    nome = re.sub(r"[^\w .()–-]+", "_", Path(nome.replace("\\", "/")).name).strip(" .")
    return fgv._nome_do_arquivo(nome or "prova.pdf")


def pdfs_do_zip(conteudo, profundidade=0):
    """[(nome, bytes)] dos PDFs do .zip, inclusive de um .zip dentro dele. Nomes sem pastas."""
    saida = []
    with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
        for info in pacote.infolist():
            if info.is_dir() or info.file_size > rede.LIMITE:
                continue
            nome = info.filename
            if nome.lower().endswith(".pdf"):
                saida.append((_seguro(nome), pacote.read(info)))
            elif nome.lower().endswith(".zip") and profundidade == 0:
                saida += pdfs_do_zip(pacote.read(info), 1)
    return saida


def _guardar(destino, corpo):
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(destino.suffix + ".parcial")
    parcial.write_bytes(corpo)
    parcial.replace(destino)


def _baixar(url, destino):
    """Os bytes do arquivo, do disco se já foi baixado. None se o site não tem o arquivo."""
    if destino.is_file() and destino.stat().st_size > 0:
        return destino.read_bytes()
    try:
        corpo = rede.baixar(url)
    except urllib.error.HTTPError:
        return None
    _guardar(destino, corpo)
    return corpo


def _provas_do_link(pasta, slug, prova, com_pdf):
    """Entradas de prova (um PDF por cargo) de um link da página."""
    nome = fgv._nome_do_arquivo(prova["url"])
    extensao = nome.rsplit(".", 1)[-1].lower()
    base = {"data": prova["data"], "origem": prova["url"], "rotulo": prova["rotulo"]}
    if extensao == "rar":
        return [], "rar"
    if not com_pdf:
        return [], None
    if extensao == "pdf":
        destino = pasta / "pdf" / slug / nome
        corpo = _baixar(prova["url"], destino)
        if not corpo or not corpo.startswith(b"%PDF"):
            return [], "falha"
        codigo, tipo = codigo_e_tipo_do_nome(nome)
        if not codigo and len(set(prova["codigos"])) == 1:
            codigo = prova["codigos"][0]
        return [{**base, "arquivo": str(destino.relative_to(pasta)), "codigo": codigo, "tipo": tipo, "baixado": True}], None
    pacote = pasta / "pacotes" / slug / nome
    corpo = _baixar(prova["url"], pacote)
    if not corpo:
        return [], "falha"
    try:
        dentro = dict(pdfs_do_zip(corpo))
    except (zipfile.BadZipFile, OSError, ValueError):
        return [], "zip estragado"
    saida = []
    for interno in escolher_tipos(dentro):
        conteudo = dentro[interno]
        if not conteudo.startswith(b"%PDF"):
            continue
        destino = pasta / "pdf" / slug / Path(nome).stem / interno
        if not destino.is_file():
            _guardar(destino, conteudo)
        codigo, tipo = codigo_e_tipo_do_nome(interno)
        saida.append({**base, "arquivo": str(destino.relative_to(pasta)), "codigo": codigo, "tipo": tipo, "baixado": True})
    return saida, None


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa a lista, as páginas, as provas e os gabaritos. Pode ser interrompido e retomado."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    ids = ler_lista(rede.baixar(LISTA).decode("utf8", "replace"))
    avisar(f"Lista da IADES: {len(ids)} processos encerrados")
    if so:
        ids = ids[:so]
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0, "nao_concurso": 0, "rar": 0}
    for n, ident in enumerate(ids, 1):
        try:
            dados = ler_pagina(rede.baixar(PAGINA.format(ident)).decode("utf8", "replace"))
        except urllib.error.HTTPError as erro:
            avisar(f"[{n}/{len(ids)}] {ident}: a página não abriu ({erro.code})")
            totais["falhas"] += 1
            continue
        if not e_concurso(dados):
            avisar(f"[{n}/{len(ids)}] {ident}: {dados['tipo_processo'] or 'processo'} que não é concurso, fica de fora")
            totais["nao_concurso"] += 1
            continue
        if not dados["numero"]:
            avisar(f"[{n}/{len(ids)}] {ident}: nenhum documento publicado")
            continue
        ident = dados["numero"]
        dados.update(slug=ident, url=PAGINA.format(ids[n - 1]), banca=BANCA)
        links, dados["provas"], dados["fora"] = dados["provas"], [], []
        for link in links:
            try:
                entradas, problema = _provas_do_link(pasta, ident, link, com_pdf)
            except OSError as erro:  # disco cheio, nome recusado: anota e segue
                entradas, problema = [], f"não deu para guardar: {erro.strerror or erro}"
            dados["provas"] += entradas
            if problema:
                dados["fora"].append({"url": link["url"], "motivo": problema})
                totais["rar" if problema == "rar" else "falhas"] += 1
        for g in dados["gabaritos"]:
            destino = pasta / "pdf" / ident / ("gabarito-" + fgv._nome_do_arquivo(g["url"]))
            g["arquivo"] = str(destino.relative_to(pasta))
            if not dados["provas"]:
                g["baixado"] = False  # sem prova para ler, o gabarito não serve: não baixa
                continue
            corpo = _baixar(g["url"], destino) if com_pdf else (destino.read_bytes() if destino.is_file() else None)
            g["baixado"] = bool(corpo and corpo.startswith(b"%PDF"))
            totais["falhas"] += com_pdf and not g["baixado"]
        (pasta / "concursos" / f"{ident}.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf8")
        totais["concursos"] += 1
        totais["com_provas"] += bool(dados["provas"])
        totais["provas"] += len(dados["provas"])
        totais["gabaritos"] += sum(g["baixado"] for g in dados["gabaritos"])
        avisar(f"[{n}/{len(ids)}] {ident}: {len(dados['provas'])} provas, {len(dados['gabaritos'])} gabaritos")
    return totais


# Leitura das provas

_MARCADOR = re.compile(r"^\s*quest[ãa]o\s+0*(\d{1,3})[\W_]*$", re.I)
_AREA_LIVRE = re.compile(r"^[_\s*]*([áa]rea\s+livre|rascunho)[_\s*]*$", re.I)
_SO_LETRA = re.compile(r"^\s*\(([A-E])\)\s*$")
_NUMERO_JUNTO = re.compile(r"^\s*(\d{1,3})\s+(?=\S)")
# Etiqueta de quem fez a questão, que algumas provas antigas deixam logo abaixo do número:
# "Português Edson 1", "Contador Fernando Viana 1.6". Nomes com maiúscula e números no fim.
_AUTOR = re.compile(r"^[A-ZÀ-Ý][\wÀ-ÿ]+(?:\s+(?:[A-ZÀ-Ý][\wÀ-ÿ]+|de|da|do|dos|das|e)){1,6}"
                    r"\s+\d+(?:\.\d+)*(?:\s*(?:,|e)\s*\d+(?:\.\d+)*)*\s*$")  # fmt: skip
_FAIXA_DA_SECAO = re.compile(r"^\(?\s*quest[õo]es\s+(de\s+)?\d{1,3}\s*(a|até|e)\s*\d{1,3}\s*\)?\.?$", re.I)
_PAGINA_PICADA = re.compile(r"(p?[áa]gina\s*)?\d{0,3}\s*(/\s*\d{1,3}\s*)+", re.I)
_LETRA_EM_NEGRITO = re.compile(r"^\s*(\*\*|__)+\(([A-E])\)(\*\*|__)+\s*")  # "**(A)** texto" -> "(A) texto"
_LETRA_NA_LINHA = re.compile(r"(?:\*\*|__)*\(([A-E])\)(?:\*\*|__)*")


def _dividir_alternativas(item):
    """ "(A) 0. (B) 1. (C) 2. (D) 3. (E) 4." numa linha só vira uma linha por alternativa."""
    achados = list(_LETRA_NA_LINHA.finditer(item.texto))
    if len(achados) < 2 or achados[0].start() > 0 or item.texto[: achados[0].start()].strip():
        return [item]
    letras = [a[1] for a in achados]
    if letras != list("ABCDE"[: len(letras)]):
        return [item]
    pontos = [a.start() for a in achados] + [len(item.texto)]
    return [fgv._Resto(item, item.texto[i:j].strip()) for i, j in zip(pontos, pontos[1:])]


def ajustar(itens, corpo, leitura, medidas):
    """Arruma as linhas do jeito das provas da IADES, antes da leitura comum (a mesma da FGV).

    Tira a capa, a marca-d'água "PROVA APLICADA" (que atravessa a página e baralhava a ordem das
    colunas), o "Área livre", o rodapé com o cargo (repetido em toda página), os números de linha dos
    textos e as etiquetas de autor. Troca "QUESTÃO 4 ____" pelo número em negrito. Põe a letra da
    alternativa antes da primeira linha dela, quando a letra ficou um pouco mais baixa. Divide as
    alternativas curtas escritas na mesma linha. `medidas` é [(largura, altura)] de cada página.
    Devolve (itens, linhas repetidas tiradas).
    """
    paginas = max(1, leitura.paginas)
    vezes = Counter()
    for pagina in range(paginas):
        vezes.update({pdf._assinatura(i.simples) for i in itens if not i.figura and i.pagina == pagina
                      and len(re.findall(r"[^\W\d_]", i.simples)) >= 3 and not _MARCADOR.match(i.simples)
                      and _na_borda(i, medidas)})  # fmt: skip
    minimo = max(3, int(paginas * 0.3))
    primeira = min((i.pagina for i in itens if not i.figura and _MARCADOR.match(i.simples)), default=0)
    limpos, repetidas = [], []
    for item in itens[fgv.onde_comeca(itens, primeira):]:
        if not item.figura:
            s = item.simples.strip()
            juntas = re.sub(r"\s+", "", s).upper()
            if item.tamanho >= 3 * corpo or juntas in ("PROVAAPLICADA", "PROVAOBJETIVA", "PROVASOBJETIVAS") or _AREA_LIVRE.match(s):
                continue
            if _na_borda(item, medidas) and item.tamanho < corpo and _PAGINA_PICADA.fullmatch(s):
                repetidas.append(s)
                continue  # "ágina 2/13 /13": pedaços do número da página
            if _na_borda(item, medidas) and vezes[pdf._assinatura(item.simples)] >= minimo:
                repetidas.append(s)
                continue
        limpos.append(item)
    ordenados = []
    for pagina in sorted({i.pagina for i in limpos}):
        deste = [i for i in limpos if i.pagina == pagina]
        largura = medidas[pagina][0] if pagina < len(medidas) else 595
        deste = pdf._ordem(deste, pdf._meio(deste, largura))
        margens = {c: min((i.x0 for i in deste if not i.figura and i.coluna == c), default=0) for c in (-1, 0, 1)}
        for i in deste:
            if not i.figura:
                i.recuo = i.x0 - margens[i.coluna]
        ordenados += deste
    # Título de seção: linha em negrito e em maiúsculas logo acima de "Questões de 10 a 14". Fica
    # maior, para a leitura comum tratá-lo como título; o "Questões de..." sai.
    for k, item in enumerate(ordenados):
        if item.figura or not _FAIXA_DA_SECAO.match(item.simples.strip()):
            continue
        anteriores = []
        j = k - 1
        while j >= 0 and len(anteriores) < 3:
            antes = ordenados[j]
            if antes.figura or not antes.negrito or antes.pagina != item.pagina or antes.coluna != item.coluna:
                break
            letras = re.sub(r"[^\w]", "", antes.simples)
            if not letras or letras.upper() != letras or _MARCADOR.match(antes.simples):
                break
            anteriores.append(antes)
            j -= 1
        if anteriores:
            for antes in anteriores:
                antes.tamanho = max(antes.tamanho, corpo + 2)
            item.descartar = True
    ordenados = [i for i in ordenados if not getattr(i, "descartar", False)]
    saida = []
    ultimo_numero = {}  # (página, coluna) -> (número da linha, y, x)
    marcador = None
    for item in ordenados:
        if item.figura:
            saida.append(item)
            marcador = None
            continue
        s = item.simples.strip()
        if re.fullmatch(r"\d{1,3}", s) and item.tamanho <= 0.75 * corpo:
            ultimo_numero[item.pagina, item.coluna] = (int(s), item.y0, item.x0)
            continue
        achado = _MARCADOR.match(s)
        if achado:
            novo = fgv._Resto(item, f"**QUESTÃO {achado[1]}**")
            novo.negrito = True
            novo.tamanho = min(item.tamanho, 2 * corpo)  # "QUESTÃO 1" bem grande (23 pontos) também vale
            saida.append(novo)
            marcador = item
            continue
        if marcador is not None:
            perto = item.pagina == marcador.pagina and item.coluna == marcador.coluna and item.y0 - marcador.y1 < 30
            marcador = None
            if perto and not item.negrito and _AUTOR.match(s):
                continue
        junto = _NUMERO_JUNTO.match(item.texto)
        anterior = ultimo_numero.get((item.pagina, item.coluna))
        if junto and anterior:
            n, y, x = anterior
            passo = int(junto[1]) - n  # a margem numera de 5 em 5 linhas
            if 0 < passo <= 5 and abs(item.y0 - y) < passo * corpo * 1.9 + 10 and item.x0 <= x + 4:
                ultimo_numero[item.pagina, item.coluna] = (int(junto[1]), item.y0, x)
                item = fgv._Resto(item, item.texto[junto.end():], recuo=item.recuo + 9)
                item.x0 += 9
        for pedaco in _dividir_alternativas(item):
            sem_marca = _LETRA_EM_NEGRITO.sub(r"(\2) ", pedaco.texto, count=1)
            saida.append(pedaco if sem_marca == pedaco.texto else fgv._Resto(pedaco, sem_marca))
    # Letra sozinha, "(A)", e o texto dela ao lado, um pouco mais alto ou mais baixo: viram uma linha só.
    # Numa linha com várias, "(A) 0.  (B) 1.  (C) 2.", cada letra fica com o texto mais perto à direita.
    def mesma_fila(a, b):
        return (a is not None and b is not None and not a.figura and not b.figura and a.pagina == b.pagina
                and a.coluna == b.coluna and abs(a.y0 - b.y0) <= 5)  # fmt: skip

    usados = set()
    for k, letra in enumerate(saida):
        if letra is None or letra.figura or not _SO_LETRA.match(letra.simples):
            continue
        perto = range(max(0, k - 12), min(len(saida), k + 13))
        textos = [j for j in perto if j != k and j not in usados and mesma_fila(letra, saida[j])
                  and not _SO_LETRA.match(saida[j].simples) and not fgv._letra(saida[j])
                  and saida[j].x0 >= letra.x1 - 2]  # fmt: skip
        if not textos:
            continue
        j = min(textos, key=lambda j: saida[j].x0)
        linha = saida[j]
        if any(m != k and mesma_fila(letra, saida[m]) and _SO_LETRA.match(saida[m].simples)
               and letra.x0 < saida[m].x0 < linha.x0 for m in perto):  # fmt: skip
            continue  # há outra letra entre esta e o texto: o texto é da outra
        junta = fgv._Resto(linha, f"({_SO_LETRA.match(letra.simples)[1]}) {linha.texto.strip()}", recuo=letra.recuo)
        junta.x0 = letra.x0
        saida[k], saida[j] = junta, None
        usados.add(j)
    return fgv._figura_depois_da_letra([i for i in saida if i is not None]), repetidas


def _na_borda(item, medidas):
    altura = medidas[item.pagina][1] if item.pagina < len(medidas) else 842
    return item.y1 < altura * 0.1 or item.y0 > altura * 0.9


_CODIGO_NA_PROVA = re.compile(r"c[óo]digo\s*:?\s*(\d{1,4})\b|^\s*(\d{3,4})\s*[–—-]\s*[^\d\s]", re.I)
_TIPO_NA_PROVA = re.compile(r"\btipo\s*[“\"']?\s*([A-Z])\b(?![a-zà-ú])", re.I)


def codigo_e_tipo_da_prova(linhas):
    """Código do cargo e tipo da prova pelas linhas do cabeçalho e do rodapé."""
    codigos = Counter()
    tipos = Counter()
    cargo = ""
    for linha in linhas:
        achado = _CODIGO_NA_PROVA.search(linha)
        if achado:
            codigos[achado[1] or achado[2]] += 1
            if achado[2]:
                cargo = cargo or re.sub(r"\s*[–—-]\s*tipo.*$", "", linha[achado.end() - 1 :], flags=re.I).strip(" –-")
        achado = _TIPO_NA_PROVA.search(linha)
        if achado:
            tipos[achado[1].upper()] += 1
    codigo = codigos.most_common(1)[0][0] if codigos else None
    tipo = tipos.most_common(1)[0][0] if tipos else None
    return codigo, tipo, cargo


def ler_prova(caminho, recortar=None):
    """Questões de uma prova da IADES. O mesmo formato de fgv.ler_prova, mais código e tipo."""
    import pymupdf

    with pymupdf.open(caminho) as documento:
        medidas = [(p.rect.width, p.rect.height) for p in documento]
    linhas = []

    def arrumar(itens, corpo, leitura):
        novos, repetidas = ajustar(itens, corpo, leitura, medidas)
        linhas.extend(repetidas + [t for t, _ in leitura.repetidas])
        return novos

    saida = fgv.ler_prova(caminho, recortar, arrumar)
    codigo, tipo, cargo = codigo_e_tipo_da_prova(linhas)
    saida.update(codigo=codigo, tipo=tipo, cargo=cargo or saida["cargo"], cargo_completo=cargo or saida["cargo_completo"])
    return saida


# Gabaritos

# Cabeçalho do cargo no gabarito, em vários jeitos:
#   "202 – ANALISTA DE NUVENS", "104 ANALISTA DE SISTEMAS", "Emprego 102 – Analista",
#   "101, 102, 103 e 104 – Nutricionista Fiscal", "220 a 228 – Auxiliar", "CÓDIGOS DE 101 A 109 – PERITO",
#   "Advogado (código 102)", "Enfermeiro (101)", "Analista (código 101) e Fiscal (código 102)".
_CODIGOS_NO_INICIO = re.compile(
    r"^(?:cargos?|empregos?|perfil|c[óo]digos?)?\s*:?\s*(?:de\s+)?"
    r"(\d{3,4}(?:\s*(?:,|\be\b|\ba\b|\bat[ée]\b)\s*\d{3,4})*)"
    r"\s*(?:[–—:-]\s*|\s+(?=[A-ZÀ-Ý]))([^\d\s].{2,})$", re.I)  # fmt: skip
_CODIGO_ENTRE_PARENTESES = re.compile(r"\((?:c[óo]digos?\s*:?\s*)?(\d{3,4})\)", re.I)
_TIPO_NO_GABARITO = re.compile(r"^(?:prova\s+)?tipo\s*[“\"']?\s*([A-Z])\s*[”\"']?\s*$", re.I)
_FICHA = re.compile(r"\d{1,3}|[A-E]|\*|#|X|anulada|nula", re.I)
# Linhas do papel do gabarito que não dizem o cargo
_ENFEITE_DO_GABARITO = re.compile(r"p[áa]gina|gabarit|divulgad|legenda|anulad|alterad|www\.|e-?mail|fone|quadra|lote|"
                                  r"instituto americano|edital|^\(|coordena[çc][ãa]o pedag", re.I)  # fmt: skip
# "101 - Advogado – Prova Tipo “A”": o cargo e o tipo na mesma linha
_CARGO_E_TIPO = re.compile(r"^(.+?)\s*[–—-]\s*(?:prova\s+)?tipo\s*[“\"']?\s*([A-Z])\s*[”\"']?\s*$", re.I)


def _codigos(texto):
    """ "101, 102 e 104" -> [101, 102, 104]; "220 a 228" -> [220, ..., 228]."""
    numeros = [int(n) for n in re.findall(r"\d{3,4}", texto)]
    faixa = re.fullmatch(r"\s*(\d{3,4})\s*(?:a|at[ée])\s*(\d{3,4})\s*", texto, re.I)
    if faixa and 0 < int(faixa[2]) - int(faixa[1]) <= 60:
        return list(range(int(faixa[1]), int(faixa[2]) + 1))
    return numeros


def cabecalho_do_cargo(linha):
    """(códigos, nome do cargo) de uma linha de cabeçalho do gabarito, ou None."""
    t = re.sub(r"\s+", " ", linha).strip()
    if _ENFEITE_DO_GABARITO.search(t):
        return None
    achado = _CODIGOS_NO_INICIO.match(t)
    if achado:
        return _codigos(achado[1]), achado[2].strip(" –-")
    codigos = [int(c) for c in _CODIGO_ENTRE_PARENTESES.findall(t)]
    if codigos:
        return codigos, t[: t.index("(")].strip(" –-")
    return None


def nomes_dos_codigos(linha):
    """ "Analista (código 101) e Fiscal (código 102)" -> {101: "Analista", 102: "Fiscal"}."""
    saida = {}
    for nome, codigo in re.findall(r"([^()]+?)\s*\((?:c[óo]digos?\s*:?\s*)?(\d{3,4})\)", linha, re.I):
        saida[int(codigo)] = re.sub(r"^\s*(,|e\s)\s*", "", nome).strip(" ,–-")
    return saida


def ler_gabarito(caminho):
    """[{"codigo", "codigos", "cargo", "tipo", "respostas": {número: letra ou None}}] na ordem do arquivo.

    Se o texto na ordem do arquivo não der nenhum grupo, lê de novo com o texto ordenado pela posição
    na página (de cima para baixo, da esquerda para a direita): há gabaritos em tabela em que o arquivo
    guarda primeiro todos os números e letras e só depois os nomes dos cargos.
    """
    return _ler_gabarito(caminho, ordenar=False) or _ler_gabarito(caminho, ordenar=True)


def _ler_gabarito(caminho, ordenar):
    """A leitura do gabarito (ver ler_gabarito).

    None é questão anulada ("*", "#" ou "X"). Números e letras vêm em blocos (25 números, depois 25
    letras), casados na ordem. Um grupo só vale se cada número tiver uma letra e os números vierem em
    ordem crescente; senão é descartado, para nunca gravar resposta deslocada. Um grupo pode valer para
    vários códigos ("101 a 109 – Perito"). Sem código, vale o nome do cargo, que é a linha logo acima
    de "Prova Tipo".
    """
    import pymupdf

    grupos, numeros, letras = [], [], []
    atual = {"codigo": None, "codigos": [], "cargo": "", "tipo": None}
    ultima = ""  # a última linha de texto, para o cargo que vem só com o nome

    def fechar():
        if numeros and len(numeros) == len(letras) and all(a < b for a, b in zip(numeros, numeros[1:])):
            grupos.append({**atual, "respostas": dict(zip(numeros, letras))})
        numeros.clear()
        letras.clear()

    def novo_cargo(codigos, nome, linha=""):
        return {"codigo": str(codigos[0]) if codigos else None, "codigos": codigos, "cargo": nome,
                "nomes": nomes_dos_codigos(linha), "tipo": None}  # fmt: skip

    with pymupdf.open(caminho) as documento:
        for pagina in documento:
            for linha in pagina.get_text(sort=ordenar).splitlines():
                t = re.sub(r"\s+", " ", linha).strip()
                if not t:
                    continue
                pedacos = t.split()
                if all(_FICHA.fullmatch(p) for p in pedacos):
                    for p in pedacos:
                        if p.isdigit():
                            numeros.append(int(p))
                        else:
                            letras.append(p.upper() if re.fullmatch(r"[A-E]", p, re.I) and p not in "X" else None)
                    ultima = ""
                    continue
                cabecalho = cabecalho_do_cargo(t)
                tipo = _TIPO_NO_GABARITO.match(t)
                junto = None if tipo else _CARGO_E_TIPO.match(t)
                if junto and not _ENFEITE_DO_GABARITO.search(junto[1]):
                    fechar()
                    antes = cabecalho_do_cargo(junto[1])
                    if antes:
                        atual = novo_cargo(*antes, junto[1])
                    elif not (atual["cargo"] and atual["cargo"] in junto[1]):
                        atual = novo_cargo([], junto[1].strip())
                    atual = {**atual, "tipo": junto[2].upper()}
                    ultima = ""
                elif cabecalho:
                    fechar()
                    atual = novo_cargo(*cabecalho, t)
                    ultima = ""
                elif tipo:
                    fechar()
                    if ultima:
                        atual = novo_cargo([], ultima)
                    atual = {**atual, "tipo": tipo[1].upper()}
                    ultima = ""
                elif not _ENFEITE_DO_GABARITO.search(t) and len(re.findall(r"[^\W\d_]", t)) >= 3:
                    ultima = t
                else:
                    ultima = ""
    fechar()
    return grupos


def _dias(data, dias):
    return (date.fromisoformat(data) + timedelta(days=dias)).isoformat()


def respostas_do_cargo(prova, grupos):
    """As respostas do gabarito para o código e o tipo da prova, ou None se não der para ter certeza."""
    codigo, tipo = prova.get("codigo"), prova.get("tipo")
    if codigo:
        deste = [g for g in grupos if int(codigo) in [int(c) for c in g.get("codigos") or ([g["codigo"]] if g["codigo"] else [])]]
    else:
        deste = grupos if len(grupos) == 1 else []
        if not deste and prova.get("cargo"):
            candidatos = [g for g in grupos if not tipo or g["tipo"] in (tipo, None)]
            return fgv.casar_gabarito(prova["cargo"], [(g["cargo"], g["respostas"]) for g in candidatos])
    if not deste:
        return None
    com_tipo = [g for g in deste if g["tipo"]]
    if tipo and com_tipo:
        deste = [g for g in com_tipo if g["tipo"] == tipo]
    elif not tipo and com_tipo:
        # Prova sem tipo e gabarito com tipos: só vale se todos os tipos têm as mesmas respostas
        # (ou se há um grupo sem tipo). Chutar o tipo A poderia gravar respostas trocadas.
        deste = [g for g in deste if not g["tipo"]] or com_tipo
    diferentes = {json.dumps(sorted(g["respostas"].items())) for g in deste}
    if len(diferentes) != 1:
        return None
    return _com_a_parte_comum(deste[0], grupos)


_PARTE_COMUM = re.compile(r"conhecimentos? (b[áa]sicos?|gerais)|parte comum|comuns? a todos", re.I)


def _com_a_parte_comum(grupo, grupos):
    """Alguns gabaritos dão as questões comuns a todos os cargos num bloco à parte ("QUESTÕES DE
    CONHECIMENTOS BÁSICOS", de 1 a 40) e só as específicas no bloco do cargo (de 41 a 80). Junta as
    duas, se a parte comum do mesmo tipo for uma só e os números não se cruzarem. O bloco comum pode
    vir sem nome (só "CONHECIMENTOS BÁSICOS" e as matérias, sem "Prova Tipo"): aí vale se a numeração
    dele termina logo antes da do cargo (1 a 20, e o cargo de 21 a 50)."""

    def comum(g):
        if g.get("codigos") or g["tipo"] != grupo["tipo"] or g is grupo or not g["respostas"]:
            return False
        if _PARTE_COMUM.search(g.get("cargo") or ""):
            return True
        return not (g.get("cargo") or "").strip() and max(g["respostas"]) + 1 == min(grupo["respostas"])

    comuns = [g for g in grupos if comum(g)]
    diferentes = {json.dumps(sorted(g["respostas"].items())) for g in comuns}
    if len(diferentes) != 1 or set(comuns[0]["respostas"]) & set(grupo["respostas"]):
        return grupo["respostas"]
    return dict(sorted({**comuns[0]["respostas"], **grupo["respostas"]}.items()))


def escolher_gabarito(prova, gabaritos):
    """Entre os gabaritos lidos da página: o definitivo mais recente desta aplicação; sem ele, o
    preliminar. Vale o gabarito publicado de 5 dias antes da prova até 180 dias depois."""
    data = prova.get("data")
    validos = [g for g in gabaritos if g.get("lido") and (not data or not g.get("data") or _dias(data, -5) <= g["data"] <= _dias(data, 180))]
    for tipo in ("definitivo", "preliminar"):
        for g in sorted((g for g in validos if g["tipo"] == tipo), key=lambda g: g.get("data") or "", reverse=True):
            respostas = respostas_do_cargo(prova, g["lido"])
            if respostas:
                codigo = int(prova["codigo"]) if prova.get("codigo") else None
                cargo = next(((x.get("nomes") or {}).get(codigo) or (x.get("nomes") or {}).get(str(codigo)) or x["cargo"]
                              for x in g["lido"] if codigo in [int(c) for c in x.get("codigos") or []]), "")  # fmt: skip
                return tipo, respostas, cargo
    return None, None, ""


# Preparar: ler cada prova baixada uma vez e guardar o resultado ao lado dos PDFs

LEITOR = 10  # sobe quando a leitura muda, para as provas serem lidas de novo


def preparar_uma(pasta_banca, concurso, prova, gabaritos):
    """Lê uma prova, acha o gabarito e grava lidas/<id>/<arquivo>.json (figuras em lidas/imagens)."""
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_banca / prova["arquivo"]
    import pymupdf

    with pymupdf.open(caminho) as documento:
        lida = ler_prova(caminho, recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)))
        metadados = documento.metadata
    alvo = {"codigo": prova.get("codigo") or lida["codigo"], "tipo": prova.get("tipo") or lida["tipo"],
            "cargo": lida["cargo"], "data": prova.get("data")}  # fmt: skip
    tipo, respostas, cargo_gabarito = escolher_gabarito(alvo, gabaritos)
    if concurso.get("orgao") or concurso.get("chamada"):  # com as regras de hoje, não as da coleta
        titulo, sigla = titulo_e_sigla(concurso.get("orgao") or "", concurso.get("chamada") or "")
    else:
        titulo, sigla = concurso.get("titulo", ""), concurso.get("sigla", "")
    cargo = nome_proprio(cargo_gabarito) if cargo_gabarito else (nome_proprio(lida["cargo"]) if lida["cargo"] else "")
    if not cargo:
        cargo = re.sub(r"\s+", " ", _TIPO_NO_NOME.sub("", Path(prova["arquivo"]).stem)).strip(" -_")
    ano = int(prova["data"][:4]) if prova.get("data") else None
    if not ano:
        criado = re.match(r"D:(\d{4})", (metadados or {}).get("creationDate") or "")
        ano = int(criado[1]) if criado and 1990 < int(criado[1]) < 2100 else None
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": titulo, "sigla": sigla,
        "cargo_pagina": cargo,
        "orgao_pdf": lida["orgao"], "cargo_pdf": lida["cargo"], "com_texto": lida["com_texto"], "ano": ano,
        "codigo": alvo["codigo"], "tipo_da_prova": alvo["tipo"],
        "gabarito": {"tipo": tipo, "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None,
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
    pasta_banca, concurso, prova, gabaritos = argumentos
    try:
        return prova["arquivo"], preparar_uma(pasta_banca, concurso, prova, gabaritos), None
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
        pendentes = [p for p in concurso["provas"] if p.get("baixado") and not _ja_lida(pasta_banca, p["arquivo"])]
        if not pendentes:
            continue
        gabaritos = []
        for g in concurso["gabaritos"]:
            if g.get("baixado"):
                try:
                    gabaritos.append({**g, "lido": ler_gabarito(pasta_banca / g["arquivo"])})
                except Exception:  # gabarito ilegível: as provas ficam sem ele
                    pass
        trabalhos += [(pasta_banca, concurso, p, gabaritos) for p in pendentes]
    totais = {"provas": 0, "questoes": 0, "com_gabarito": 0, "sem_texto": 0, "erros": 0}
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
