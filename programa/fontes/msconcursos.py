"""MS Concursos (msconcursos.com.br).

A página "Concursos realizados até 2025" (www.msconcursos.com.br/antigo/) lista os concursos e as
seleções. Cada concurso tem uma página com os arquivos em grupos: Editais, Provas, Gabaritos
Preliminares, Gabaritos Definitivos, Resultado... Baixamos as provas e os gabaritos definitivos: um
PDF por cargo (até 2020) ou um PDF só, com uma página por cargo (de 2022 em diante). Os arquivos de
resultado, classificação e inscrições, que trazem nomes de candidatos, não são baixados.

Ficam de fora processos seletivos, vestibulares, cursos de formação, promoções, exames de
conhecimento e colégios. Não há robots.txt (22/12/2026). Ver PLANO-MAIS-QUESTOES.md.
"""

import html
import json
import re
import unicodedata
import urllib.error
import urllib.parse
from pathlib import Path

from programa.fontes import fgv, rede, ufpr, ufsc
from programa.regras import pdf

SITE = "https://www.msconcursos.com.br/antigo/"
LISTA = SITE
BANCA = "MS Concursos"
PASTA = "msconcursos"

_NAO_E_CONCURSO = re.compile(
    r"seletiv|vestibular|forma[çc][ãa]o|habilita[çc][ãa]o|promo[çc][ãa]o|exame|col[ée]gio|ensino m[ée]dio|regime especial|"
    r"resid[êe]ncia|est[áa]gio|credenciamento|transfer[êe]ncia",
    re.I,
)


def _limpo(texto):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto))).strip()


def e_concurso(titulo):
    """O bloco da lista é de concurso público? ("Concurso Público | PREFEITURA ...", "Certame: |
    CONCURSO PÚBLICO - ...")"""
    return bool(re.search(r"concurso|\bC\.?P\.?\s", titulo, re.I)) and not _NAO_E_CONCURSO.search(titulo)


def ler_lista(texto):
    """[(endereço da página do concurso, título do bloco)], na ordem da lista, sem repetir."""
    saida, vistos = [], set()
    base = _base(texto, SITE)
    for bloco in re.finditer(r'(?is)<div class="[^"]*(?:box|item|concurso)[^"]*">(.*?)Saiba mais', texto):
        # o "Saiba mais" é o texto do link: o endereço vem antes, dentro do bloco
        enderecos = re.findall(r'href="([^"]*concurso/\d+[^"]*)"', bloco.group(0))
        if not enderecos:
            continue
        url = urllib.parse.urljoin(base, html.unescape(enderecos[-1]))
        if url in vistos:
            continue
        vistos.add(url)
        saida.append((url, _limpo(bloco.group(1))))
    return saida


def nome_e_ano(titulo):
    """("PREFEITURA MUNICIPAL DE CHIADOR, MG", 2020), do título do bloco: o nome vem antes de
    "INSCRIÇÕES"; o ano é o da data da prova (ou, sem ela, o das inscrições)."""
    texto = re.sub(r"^[^|]*\|\s*", "", titulo)
    nome = re.split(r"\s+INSCRI[ÇC][ÕO]ES\b", texto, flags=re.I)[0].strip(" -–|")
    ano = re.search(r"DATA DA PROVA\b[^|]*?\b(20\d\d|19\d\d)\b", texto, re.I) or re.search(r"INSCRI[ÇC][ÕO]ES\b[^|]*?\b(20\d\d)\b", texto, re.I)
    return nome, int(ano[1]) if ano else None


_ORGAOS = [
    (r"SERVI[ÇC]O AUT[ÔO]NOMO DE [ÁA]GUA E ESGOTO DE S[ÃA]O CARLOS", "Serviço Autônomo de Água e Esgoto de São Carlos - SAAE"),
    (r"SERVI[ÇC]O AUT[ÔO]NOMO DE [ÁA]GUA E ESGOTO - MANHUA[ÇC]U", "Serviço Autônomo de Água e Esgoto de Manhuaçu - SAAE"),
    (r"CONS[ÓO]RCIO REGIONAL INTERMUNICIPAL DE SA[ÚU]DE", "Consórcio Regional Intermunicipal de Saúde de Tupã - CRIS"),
    (r"FUNDA[ÇC][ÃA]O CL[ÓO]VIS SALGADO", "Fundação Clóvis Salgado - FCS"),
    (r"\bEMOP\b", "Empresa Municipal de Obras Públicas e Serviços de Divinópolis - EMOP"),
    (r"DESENVOLVIMENTO DE FRANCA", "Empresa Municipal para o Desenvolvimento de Franca - EMDEF"),
    (r"GRUPO HOSPITALAR CONCEI[ÇC][ÃA]O", "Grupo Hospitalar Conceição - GHC"),
    (r"ADMINISTRA[ÇC][ÃA]O PENITENCI[ÁA]RIA|AGENTE DE SEGURAN[ÇC]A PENITENCI[ÁA]RIA", "Secretaria da Administração Penitenciária de São Paulo - SAP/SP"),
    (r"CORRETORES DE IM[ÓO]VEIS", "Conselho Regional de Corretores de Imóveis de Mato Grosso do Sul - CRECI/MS"),
    (r"ENGENHEIRO DE SEGURAN[ÇC]A DO TRABALHO", "Prefeitura de Santana de Parnaíba"),
]


def orgao(nome):
    """"PREFEITURA MUNICIPAL DE CHIADOR, MG" -> "Prefeitura de Chiador"; "CÂMARA MUNICIPAL DE TRÊS RIOS,
    RJ" -> "Câmara Municipal de Três Rios". Os nomes diferentes ficam numa tabela."""
    for padrao, certo in _ORGAOS:
        if re.search(padrao, nome, re.I):
            return certo
    t = re.sub(r"^\s*(?:concurso\s+p[úu]blico|c\.?\s?p\.?)\s*[-–]?\s*", "", nome, flags=re.I)
    t = re.sub(r"^\s*edital\s+n\S*\s*[\d./-]+\s*[-–]\s*", "", t, flags=re.I)
    t = re.split(r"\s*\|\s*", t)[0]  # "PREFEITURA ... – RO | INSTITUTO DE PREVIDÊNCIA ..."
    lugar = re.match(r"(?:prefeitura\s+(?:municipal\s+|do\s+munic[íi]pio\s+)?de|c[âa]mara\s+municipal\s+de)\s+(.+)", t, re.I)
    if not lugar:
        return ufpr.nome_proprio(t.strip(" .-–"))
    resto = re.split(r"\s*(?:,|\s[-–]\s|\(|\.\s|\.$|\s-\s*\d{4})", lugar[1])[0]
    resto = re.sub(r"\s*[-–]\s*[A-Z]{2}$", "", resto.strip(" .-–"))
    tipo = "Câmara Municipal de" if re.match(r"c[âa]mara", t, re.I) else "Prefeitura de"
    return f"{tipo} {ufpr.nome_proprio(resto)}"


def _base(texto, padrao):
    achado = re.search(r'<base\s+href="([^"]+)"', texto, re.I)
    return achado[1] if achado else padrao


def _endereco(base, href):
    """O endereço do arquivo, com espaços e acentos codificados."""
    url = urllib.parse.urlsplit(urllib.parse.urljoin(base, html.unescape(href)))
    caminho = urllib.parse.quote(urllib.parse.unquote(url.path), safe="/-._~")
    return urllib.parse.urlunsplit((url.scheme, url.netloc, caminho, url.query, ""))


def _nome_do_arquivo(url):
    """"5607--ASSISTENTE ADMINISTRATIVO.pdf" -> "ASSISTENTE ADMINISTRATIVO" (sem o número da frente)."""
    nome = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1])
    return re.sub(r"\.pdf$", "", re.sub(r"^\d+--", "", nome), flags=re.I).strip()


def ler_pagina(texto, url_da_pagina):
    """{grupo: [endereço do arquivo]}: "Provas", "Gabaritos Definitivos", "Editais"... Cada grupo é
    um título clicável (href="javascript:;") seguido dos links dos arquivos."""
    base = _base(texto, url_da_pagina)
    grupos, atual = {}, None
    for link in re.finditer(r'<a\b[^>]*?href="([^"]+)"[^>]*>(.*?)</a>', texto, re.S | re.I):
        href, rotulo = link.group(1), _limpo(link.group(2))
        if href.startswith("javascript"):
            atual = rotulo
        elif "arquivos/download" in href and atual:
            url = _endereco(base, href)
            if url not in grupos.setdefault(atual, []):
                grupos[atual].append(url)
    return grupos


_PROVA_QUE_NAO = re.compile(r"discursiv|pr[áa]tic|t[íi]tulos|gabarito|resultado|espelho|padr[ãa]o de resposta", re.I)
_GABARITO_QUE_NAO = re.compile(r"preliminar|resultado|classifica|recurso|inscri", re.I)


def escolher(grupos):
    """(provas, gabaritos definitivos) da página. O gabarito definitivo pode estar em qualquer grupo
    ("Gabaritos Definitivos", "Portarias", "Editais"); o que também traz resultado fica de fora
    (tem nomes de candidatos). Um edital ou comunicado só entra quando não há outro gabarito."""
    provas = [u for u in grupos.get("Provas", []) if not _PROVA_QUE_NAO.search(_nome_do_arquivo(u))]
    todos = [u for lista in grupos.values() for u in lista]
    gabaritos = []
    for url in todos:
        nome = _nome_do_arquivo(url)
        if re.search(r"gabarito", nome, re.I) and re.search(r"definitiv", nome, re.I) and not _GABARITO_QUE_NAO.search(nome):
            if url not in gabaritos:
                gabaritos.append(url)
    simples = [u for u in gabaritos if not re.match(r"\s*(edital|comunicado|divulga)", _nome_do_arquivo(u), re.I)]
    return provas, simples or gabaritos


def _slug(url):
    partes = urllib.parse.urlsplit(url).path.strip("/").split("/")
    numero = next((p for p in partes if p.isdigit()), "0")
    resto = partes[-1] if partes[-1] != numero else ""
    return f"{numero}-{resto}"[:80].strip("-")


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa, de cada concurso, as provas e os gabaritos definitivos. Pode ser interrompido e
    retomado: o que já foi baixado fica."""
    pasta = Path(pasta) / PASTA
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    lista = [(u, t) for u, t in ler_lista(rede.baixar(LISTA).decode("utf8", "replace")) if e_concurso(t)]
    avisar(f"{BANCA}: {len(lista)} concursos na lista")
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0}
    for n, (url, titulo) in enumerate(lista[:so] if so else lista, 1):
        totais["concursos"] += 1
        nome, ano = nome_e_ano(titulo)
        try:
            grupos = ler_pagina(rede.baixar(url).decode("utf8", "replace"), url)
        except (urllib.error.URLError, OSError, TimeoutError) as erro:
            avisar(f"[{n}] {nome}: a página não abriu ({type(erro).__name__})")
            totais["falhas"] += 1
            continue
        provas, gabaritos = escolher(grupos)
        if not provas or not gabaritos:
            avisar(f"[{n}] {nome}: sem prova com gabarito definitivo")
            continue
        slug, fora, ocupados = _slug(url), [], set()
        ficha = {"slug": slug, "nome": nome, "orgao": orgao(nome), "ano": ano, "url": url, "banca": BANCA,
                 "linhas": [], "gabaritos": [], "fora": fora}  # fmt: skip
        for parte, enderecos, sub in (("prova", provas, ""), ("gabarito", gabaritos, "gabaritos/")):
            for endereco in enderecos:
                destino = pasta / "pdf" / slug / f"{sub}{ufsc._nome_local(endereco, ocupados)}"
                item = {"url": endereco, "nome": _nome_do_arquivo(endereco), "arquivo": str(destino.relative_to(pasta))}
                item["baixado"] = destino.is_file() or (com_pdf and ufsc._baixar(endereco, destino, fora, totais))
                if parte == "prova":
                    ficha["linhas"].append({"cargo": item["nome"], "prova": item})
                    totais["provas"] += item["baixado"]
                else:
                    ficha["gabaritos"].append(item)
                    totais["gabaritos"] += item["baixado"]
        (pasta / "concursos" / f"{slug}.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf8")
        totais["com_provas"] += 1
        avisar(f"[{n}] {nome}: {len(provas)} provas, {len(gabaritos)} gabaritos")
    return totais


# Gabarito definitivo: uma tabela "QUESTÃO | RESPOSTA | VALOR | ÁREA" (ou "COMPONENTE | QUESTÃO |
# RESPOSTA | VALOR"). No arquivo com vários cargos, o nome do cargo vem logo acima da tabela e, às
# vezes, o "NÚMERO DA PROVA: 2".

_RESPOSTA = re.compile(r"^(?:([A-E])|(X|\*|ANULADA|NULA))$", re.I)
_CABECALHO_DO_ARQUIVO = re.compile(r"gabarito|concurso|edital|prefeitura|c[âa]mara|secretaria|cargos?\s*:|componente|^p[áa]gina|^op[çc][ãa]o\s+[ivx\d]+\b", re.I)


def _cabecalho(linha):
    """A linha é do cabeçalho do arquivo (não é o nome do cargo). "1- AGENTE DE PORTARIA (Prefeitura)"
    é cargo: o "(Prefeitura)" no fim só diz para qual órgão é a vaga."""
    return bool(_CABECALHO_DO_ARQUIVO.search(re.sub(r"\((?:prefeitura|c[âa]mara)\)\s*$", "", linha, flags=re.I)))


def _linhas(pagina):
    """Palavras da página em linhas: [(meio, [palavras da esquerda para a direita])]."""
    linhas = []
    for palavra in sorted(pagina.get_text("words"), key=lambda w: ((w[1] + w[3]) / 2, w[0])):
        meio = (palavra[1] + palavra[3]) / 2
        if linhas and abs(linhas[-1][0] - meio) < 3:
            linhas[-1][1].append(palavra)
        else:
            linhas.append([meio, [palavra]])
    return [(meio, sorted(p, key=lambda w: w[0])) for meio, p in linhas]


def _texto(palavras):
    return " ".join(w[4] for w in palavras)


def ler_gabarito(documento):
    """[{"rotulo", "tipo", "respostas": {n: letra ou None (anulada)}}], um por tabela; a tabela que
    continua na página seguinte, sem nome de cargo em cima, fica junta com a anterior. Devolve None
    quando o documento não é gabarito definitivo."""
    texto = re.sub(r"\s+", " ", " ".join(p.get_text() for p in documento))
    if not re.search(r"definitiv", texto, re.I) or re.search(r"gabarito\s+preliminar", texto, re.I):
        return None
    blocos, colunas = [], None
    for pagina in documento:
        linhas = _linhas(pagina)
        tipo_da_pagina = None
        # O modelo de um arquivo por cargo: "CARGO: MÉDICO UROLOGIA" na página, que tem uma tabela só.
        # Ele vale mais que a linha logo acima da tabela (que aí é o nome do órgão).
        cargo = re.search(r"\bcargo\s*:\s*([^\n]+)", pagina.get_text(), re.I)
        cargo = re.sub(r"\s+", " ", cargo[1]).strip(" .") if cargo else None
        tabelas = sum(1 for _, palavras in linhas if {"QUESTÃO", "RESPOSTA"} <= {w[4].upper() for w in palavras})
        for k, (meio, palavras) in enumerate(linhas):
            nomes = [w[4].upper() for w in palavras]
            if "QUESTÃO" in nomes and "RESPOSTA" in nomes:
                q, r = palavras[nomes.index("QUESTÃO")], palavras[nomes.index("RESPOSTA")]
                colunas = ((q[0] + q[2]) / 2, (r[0] + r[2]) / 2)
                acima = [(m, _texto(p)) for m, p in linhas[:k] if meio - m < 45]
                rotulo = next((t for m, t in reversed(acima) if not _cabecalho(t)
                               and not re.fullmatch(r"\d{1,2}|n[úu]mero da prova:?.*", t, re.I)), None) or cargo  # fmt: skip
                if cargo and tabelas == 1:
                    rotulo = cargo
                tipo = re.findall(r"n[úu]mero da prova:?\s*(\d)\b", " ".join(t for m, t in linhas_texto(linhas[:k]) if meio - m < 80), re.I)
                tipo_da_pagina = tipo[-1] if tipo else None
                mesmo = blocos and rotulo == blocos[-1]["rotulo"] and tipo_da_pagina == blocos[-1]["tipo"]
                if not mesmo and (rotulo or not blocos or tipo_da_pagina != blocos[-1]["tipo"]):
                    blocos.append({"rotulo": rotulo, "tipo": tipo_da_pagina, "respostas": {}})
                continue
            if colunas is None or not blocos:
                continue
            numero = next((w for w in palavras if re.fullmatch(r"\d{1,3}", w[4]) and abs((w[0] + w[2]) / 2 - colunas[0]) < 30), None)
            letra = next((w for w in palavras if _RESPOSTA.match(w[4]) and abs((w[0] + w[2]) / 2 - colunas[1]) < 30), None)
            if numero and letra:
                resposta = _RESPOSTA.match(letra[4])
                if int(numero[4]) in blocos[-1]["respostas"]:
                    # O número já apareceu: é outra tabela, sem nome de cargo que o leitor ache. Nunca
                    # juntar duas tabelas (seria o gabarito de um cargo nas questões de outro).
                    blocos.append({"rotulo": None, "tipo": tipo_da_pagina, "respostas": {}})
                blocos[-1]["respostas"][int(numero[4])] = resposta[1].upper() if resposta[1] else None
    bons = [b for b in blocos if len(b["respostas"]) >= 5 and sorted(b["respostas"]) == list(range(1, max(b["respostas"]) + 1))]
    return bons or None


def linhas_texto(linhas):
    return [(m, _texto(p)) for m, p in linhas]


# Qual gabarito é o da prova: pelo nome do cargo (no nome do arquivo da prova e no do gabarito, ou
# acima da tabela) e pelo número da prova ("prova 03", "PROVA 4").

_PALAVRAS_QUE_NAO_CONTAM = {"de", "da", "do", "das", "dos", "e", "em", "a", "o", "para", "com", "gabarito", "definitivo", "retificado",
                            "retificao", "prova", "objetiva", "redacao", "superior", "medio", "fundamental", "nivel", "pdf", "prefeitura",
                            "camara"}  # fmt: skip


def _sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def tipo_da_prova(nome):
    """"FISCAL AMBIENTAL prova 03" -> "3"; "ITAGUARA-MG - CONTADOR- PROVA 04" -> "4"; "prova-4" -> "4"."""
    achado = re.search(r"\bprova\s*(?:objetiva\s*)?[-_]?\s*0?(\d)\b", nome, re.I)
    return achado[1] if achado else None


def palavras_do_cargo(nome, lugar=""):
    """As palavras que dizem o cargo, sem acento, sem o lugar ("CABIXI - ", "GHC3 - ") e sem "prova 03"."""
    t = _sem_acento(nome).lower()
    t = re.sub(r"\bprova\s*(?:objetiva\s*)?[-_]?\s*0?\d\b", " ", t)
    t = re.sub(r"\bghc\s*\d\b|\bpst\s+[a-z]-\d+\b|^\s*\d{1,2}\s*-\s*", " ", t)
    for palavra in _sem_acento(lugar).lower().split():
        t = re.sub(rf"\b{re.escape(palavra)}\b", " ", t)
    return [p for p in re.findall(r"[a-z0-9]+", t) if p not in _PALAVRAS_QUE_NAO_CONTAM and not re.fullmatch(r"[a-z]{2}", p)]


def _parecenca(a, b):
    """Quanto dois nomes de cargo se parecem (0 a 1). "PLANEJ." vale por "PLANEJAMENTO"."""
    if not a or not b:
        return 0.0
    usadas, iguais = set(), 0
    for p in a:
        par = next((j for j, q in enumerate(b) if j not in usadas and (p == q or len(min(p, q, key=len)) >= 3 and (p.startswith(q) or q.startswith(p)))), None)
        if par is not None:
            usadas.add(par)
            iguais += 1
    return iguais / max(len(a), len(b))


def escolher_gabarito(nome_da_prova, cargo_da_capa, gabaritos, lugar="", um_cargo=True):
    """As respostas da prova, ou None. `gabaritos`: [(nome do arquivo, blocos de ler_gabarito)].

    Um arquivo por cargo: o nome do cargo vem no nome do arquivo. Um arquivo com vários cargos: vem
    acima de cada tabela. Sem nome que bata, só vale um gabarito único quando o concurso tem um cargo
    só (`um_cargo`), ou quando todos os gabaritos são iguais (o mesmo caderno para todos)."""
    tipo = tipo_da_prova(nome_da_prova)
    candidatos, retificados = [], set()  # (rótulo, tipo, respostas)
    for nome_do_arquivo, blocos in gabaritos:
        for bloco in blocos or []:
            rotulo = bloco["rotulo"] if bloco["rotulo"] else (nome_do_arquivo if len(blocos) == 1 else "")
            candidatos.append((rotulo, bloco["tipo"] or tipo_da_prova(nome_do_arquivo), bloco["respostas"]))
            if re.search(r"retifica", nome_do_arquivo, re.I):
                retificados.add(len(candidatos) - 1)
    # O gabarito retificado substitui o anterior do mesmo cargo (e do mesmo número de prova)
    def chave(k):
        return tuple(palavras_do_cargo(candidatos[k][0], lugar)), candidatos[k][1]
    trocados = {chave(k) for k in retificados}
    candidatos = [c for k, c in enumerate(candidatos) if k in retificados or chave(k) not in trocados]
    if tipo:
        com_tipo = [c for c in candidatos if c[1] == tipo]
        candidatos = com_tipo or [c for c in candidatos if c[1] is None]
    if not candidatos:
        return None
    nomes = [palavras_do_cargo(nome_da_prova, lugar)] + ([palavras_do_cargo(cargo_da_capa, lugar)] if cargo_da_capa else [])
    notas = sorted(((max(_parecenca(n, palavras_do_cargo(c[0], lugar)) for n in nomes), k) for k, c in enumerate(candidatos)), reverse=True)
    melhor, k = notas[0]
    if melhor >= 0.5 and (len(notas) == 1 or notas[1][0] < melhor):
        return candidatos[k][2]
    if len(candidatos) == 1 and um_cargo or len(candidatos) > 1 and len({json.dumps(c[2], sort_keys=True) for c in candidatos}) == 1:
        return candidatos[0][2]  # um gabarito só (ou todos iguais): vale para a prova
    return None


# Leitura da prova: capa com as instruções até "BOA PROVA!"; "01." em negrito abre a questão;
# alternativas "a)" a "d)" (ou "e)"), a continuação sem recuo; título de seção em negrito e
# maiúsculas, do tamanho do texto ("LÍNGUA PORTUGUESA."); textos em negrito depois de "Leia o texto
# para responder às próximas cinco questões.".

LEITOR = 6  # sobe quando a leitura muda, para as provas serem lidas de novo

_QUESTAO = re.compile(r"^\*\*0*(\d{1,3})\s*\.(\*\*)?\s*")
_TEXTO_PARA = re.compile(r"^\W*textos?\s+para\s+(?:as\s+|a\s+)?(pr[óo]xim\w*(?:\s+\w+)?\s+quest\w*)", re.I)  # "Texto para as próximas duas questões."


_LETRA = re.compile(r"^(\s*\**\s*)([a-e])\)(\**)\s?")


_LEIA_E_RESPONDA = re.compile(r"^\W*(?:leia|observe|analise|considere)\b.{0,200}?\b(?:responda|responder)\s+(?:a|à|às|as)\s+"
                              r"(pr[óo]xim\w*(?:\s+\w+)?\s+quest\w*|quest\w*\s+(?:de\s+)?\d+\s*(?:a|e)\s*\d+)", re.I)


def _aviso(texto):
    return fgv._AVISO.search(texto) or _TEXTO_PARA.match(texto) or _LEIA_E_RESPONDA.match(texto)


def _aviso_para_o_leitor(texto):
    """O aviso como o leitor comum reconhece: "Texto para as próximas duas questões." e "Leia o poema
    ... de Manoel de Barros, e responda às próximas três questões." viram "Leia o texto para responder
    às próximas duas questões." (o aviso não fica no texto; só diz a quantas questões ele serve)."""
    if fgv._AVISO.search(texto):
        return None
    achado = _TEXTO_PARA.match(texto) or _LEIA_E_RESPONDA.match(texto)
    return f"**Leia o texto para responder às {achado[1]}.**" if achado else None


def _avisos_inteiros(itens):
    """"Leia atentamente o poema “...”, de Manoel de" e, na linha de baixo, "próximas três questões.":
    as duas linhas viram uma só, para o leitor comum reconhecer o aviso."""
    saida, pular = [], set()
    for k, item in enumerate(itens):
        if k in pular:
            continue
        seguinte = itens[k + 1] if k + 1 < len(itens) else None
        comeco = not item.figura and item.negrito and re.match(r"^\W*(leia|observe|analise|considere|textos?\s+para)\b", item.simples.strip(), re.I)
        if comeco and not _aviso(item.simples.strip()) and seguinte is not None and not seguinte.figura and seguinte.negrito \
                and seguinte.pagina == item.pagina and -3 <= seguinte.y0 - item.y1 < (item.y1 - item.y0) * 0.8 \
                and _aviso(f"{item.simples.strip()} {seguinte.simples.strip()}"):
            junto = fgv._Resto(item, f"**{item.simples.strip()} {seguinte.simples.strip()}**")
            junto.y1 = seguinte.y1
            saida.append(junto)
            pular.add(k + 1)
            continue
        saida.append(item)
    return saida


def _maiusculas(texto):
    letras = re.sub(r"[\W\d_]", "", texto)
    return len(letras) >= 5 and all(c.isupper() for c in letras)


def _no_original(texto, posicao):
    """A posição em `texto` que corresponde a `posicao` no texto sem os "__" (marcas de sublinhado):
    o número da questão se acha sem as marcas, mas o resto da linha fica como veio."""
    k = contados = 0
    while k < len(texto) and contados < posicao:
        if texto.startswith("__", k):
            k += 2
            continue
        k += 1
        contados += 1
    while texto.startswith("__", k) and texto[k + 2 : k + 3] in ("", " ", "*"):
        k += 2  # a marca que fecha logo depois do número
    return k


def _primeira_questao(itens):
    """Quase sempre 1. Um caderno só da parte específica ("20 questões, numeradas de 41 a 60") começa
    noutro número: o primeiro de três seguidos (41, 42, 43) entre as linhas que abrem questão. Se alguma
    linha abre a questão 1, fica 1, como sempre."""
    numeros = [int(m[1]) for i in itens if not i.figura and (m := _QUESTAO.match(i.texto.strip().replace("__", "")))]
    if 1 in numeros:
        return 1
    return next((n for k, n in enumerate(numeros) if numeros[k + 1 : k + 3] == [n + 1, n + 2]), 1)


def _ajustar(itens, corpo, leitura):
    fim = next((k for k, i in enumerate(itens) if not i.figura and i.pagina <= 1 and re.fullmatch(r"\W*boa prova\W*", i.simples.strip(), re.I)), None)
    itens = _avisos_inteiros(itens[fim + 1 :] if fim is not None else [i for i in itens if i.pagina > 0])
    primeiras = {}  # a primeira linha de cada página
    for item in itens:
        if not item.figura:
            primeiras.setdefault(item.pagina, id(item))
    saida = fgv.Itens()
    inicio = _primeira_questao(itens)
    esperado, viu_alternativa, alternativa, deslocamento = inicio, True, None, None
    for k, item in enumerate(itens):
        if item.figura:
            alternativa = None
            saida.append(item)
            continue
        texto = item.texto.strip()
        sem_traco = texto.replace("__", "")
        numero = _QUESTAO.match(sem_traco)
        letra = _LETRA.match(item.texto)
        perto = alternativa is not None and item.pagina == alternativa.pagina and item.coluna == alternativa.coluna \
            and -3 <= item.y0 - alternativa.y1 < (alternativa.y1 - alternativa.y0) * 0.8
        virou = alternativa is not None and item.pagina == alternativa.pagina + 1 and primeiras.get(item.pagina) == id(item)
        negrito_ok = not item.negrito or alternativa is not None and alternativa.negrito and not _maiusculas(item.simples) and not _aviso(item.simples.strip())
        if (perto or virou) and negrito_ok and not numero and not letra:
            # A alternativa continua na linha de baixo, ou no alto da página seguinte. Para o leitor comum,
            # que só junta linhas da mesma página, a continuação na página seguinte vem logo abaixo da anterior.
            continuacao = fgv._Resto(item, item.texto, recuo=max(item.recuo, 20))
            if virou:
                anterior = saida[-1]
                deslocamento = (anterior.pagina, anterior.coluna, anterior.y1 + 1 - item.y0)
            if deslocamento is not None:
                continuacao.pagina, continuacao.coluna = deslocamento[0], deslocamento[1]
                continuacao.y0, continuacao.y1 = item.y0 + deslocamento[2], item.y1 + deslocamento[2]
            saida.append(continuacao)
            alternativa = item
            continue
        alternativa, deslocamento = None, None
        if numero and int(numero[1]) == esperado and (viu_alternativa or esperado == inicio):
            resto = texto[_no_original(texto, numero.end()) :]  # a lacuna "______" do enunciado fica
            saida.append(fgv._Resto(item, f"**{esperado}** {resto if numero[2] else '**' + resto}".rstrip()))
            esperado, viu_alternativa = esperado + 1, False
            continue
        if letra and esperado > inicio:
            viu_alternativa, alternativa = True, item
            resto = item.texto[letra.end() :]
            negrito = letra[1].strip() if letra[1].strip() and not letra[3] else ""  # "**a) texto**": o negrito continua
            saida.append(fgv._Resto(item, f"({letra[2].upper()}) {negrito}{resto}"))
            continue
        para = _aviso_para_o_leitor(item.simples.strip())
        if para:
            aviso = fgv._Resto(item, para)
            aviso.negrito = True
            saida.append(aviso)
            continue
        seguinte = next((j for j in itens[k + 1 :] if not j.figura), None)
        if item.negrito and _maiusculas(item.simples) and not re.match(r"^\W*\d", item.simples) and seguinte is not None \
                and (_aviso(seguinte.simples.strip()) or _QUESTAO.match(seguinte.texto.strip().replace("__", ""))):
            titulo = fgv._Resto(item, item.texto)
            titulo.tamanho = corpo + 2  # o título da seção vem do tamanho do texto
            saida.append(titulo)
            continue
        saida.append(item)
    saida.primeiro = inicio
    return saida


def _sem_negrito_de_estilo(texto):
    """O enunciado (e o texto) vem todo em negrito: é o estilo da banca, não um destaque. Sai o negrito
    quando ele cobre quase tudo; um destaque no meio de um texto normal fica."""
    simples = texto.replace("**", "")
    em_negrito = sum(len(t) for t in re.findall(r"\*\*(.+?)\*\*", texto, re.S))
    return simples if simples.strip() and em_negrito >= 0.85 * len(simples.strip()) else texto


def ler_prova(caminho, recortar=None):
    lida = fgv.ler_prova(caminho, recortar, _ajustar)
    for questao in lida["questoes"]:
        questao["secao"] = re.sub(r"\.$", "", questao["secao"]).strip()
        questao["enunciado"] = _sem_negrito_de_estilo(questao["enunciado"])
        questao["alternativas"] = [_sem_negrito_de_estilo(a) for a in questao["alternativas"]]
    lida["textos"] = {k: (_sem_negrito_de_estilo(c), i) for k, (c, i) in lida["textos"].items()}
    return lida


def cargo_da_capa(caminho):
    """"CARGO: CONTADOR. PROVA OBJETIVA NÚMERO 04." -> "CONTADOR"; também "EMPREGO:"."""
    import pymupdf

    with pymupdf.open(caminho) as documento:
        texto = documento[0].get_text() if documento.page_count else ""
    achado = re.search(r"\b(?:cargo|emprego|fun[çc][ãa]o)\s*:\s*([^\n]+)", texto, re.I)
    return re.split(r"\.\s|\.$", achado[1].strip())[0].strip() if achado else ""


def _gabaritos_do_concurso(pasta_banca, concurso):
    import pymupdf

    lidos = []
    for g in concurso["gabaritos"]:
        if not g.get("baixado"):
            continue
        try:
            with pymupdf.open(pasta_banca / g["arquivo"]) as documento:
                lidos.append((g["nome"], ler_gabarito(documento)))
        except Exception:  # gabarito estragado: fica de fora
            continue
    return lidos


def _lugar(concurso):
    """As palavras do lugar ("Prefeitura de Cabixi" -> "cabixi"), para tirar do nome do arquivo."""
    nome = re.sub(r"^(prefeitura|c[âa]mara municipal)\s+de\s+", "", concurso.get("orgao", ""), flags=re.I)
    return nome if not re.search(r"\s-\s", nome) else ""


def preparar_uma(pasta_banca, concurso, linha, gabaritos):
    """Lê uma prova e grava lidas/<concurso>/<arquivo>.json (figuras em lidas/imagens)."""
    prova = linha["prova"]
    imagens = pasta_banca / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_banca / prova["arquivo"]
    capa = cargo_da_capa(caminho)
    um_cargo = len({tuple(palavras_do_cargo(l["prova"]["nome"], _lugar(concurso))) for l in concurso["linhas"]}) == 1
    respostas = escolher_gabarito(prova["nome"], capa, gabaritos, _lugar(concurso), um_cargo)
    lida = ler_prova(caminho, recortar=lambda doc, figura: fgv._guardar_png(imagens, pdf.recortar(doc, figura)))
    titulo = concurso["orgao"]
    sigla = re.search(r"\s-\s([A-Z][A-Z/]+)$", titulo)
    cargo = re.sub(r"\s*[-–]?\s*\bprova\s*(?:objetiva\s*)?[-_]?\s*0?\d\b", "", prova["nome"], flags=re.I).strip(" -–")
    cargo = re.sub(r"^(?:GHC\s*\d|PST\s+[A-Z]-\d+|\d{1,2})\s*-\s*", "", cargo, flags=re.I)
    if not palavras_do_cargo(cargo, _lugar(concurso)) and capa:
        cargo = capa  # "PROVA EMOP", "prova-4": o cargo vem da capa
    para = re.match(r"concurso\s+p[úu]blico\s+para\s+(.+?)\.?$", concurso.get("nome", ""), re.I)
    if not palavras_do_cargo(cargo, _lugar(concurso)) and para:
        cargo = para[1]  # "CONCURSO PÚBLICO PARA AGENTE DE SEGURANÇA PENITENCIÁRIA DE CLASSE I (FEMININO)."
    saida = {
        "versao": LEITOR, "banca": BANCA, "externa": f"{PASTA}:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": titulo, "sigla": sigla[1] if sigla else "",
        "cargo_pagina": _nome_do_cargo(cargo), "orgao_pdf": "", "cargo_pdf": capa, "com_texto": lida["com_texto"],
        "ano": concurso["ano"], "codigo": None, "tipo_da_prova": tipo_da_prova(prova["nome"]) or "1",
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


def _nome_do_cargo(texto):
    texto = re.sub(r"\s+", " ", texto or "").strip(" -–.")
    if texto and (texto == texto.upper() or texto == texto.lower()):
        return ufpr.nome_proprio(texto)
    return texto[:1].upper() + texto[1:]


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
    """Lê todas as provas baixadas que ainda não foram lidas por esta versão do leitor."""
    from concurrent.futures import ProcessPoolExecutor

    pasta_banca = Path(pasta) / PASTA
    trabalhos = []
    for ficha in sorted((pasta_banca / "concursos").glob("*.json")):
        concurso = json.loads(ficha.read_text(encoding="utf8"))
        linhas = [l for l in concurso["linhas"] if l["prova"].get("baixado") and not _ja_lida(pasta_banca, l["prova"]["arquivo"])]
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
