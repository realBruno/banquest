"""FGV: concursos listados em conhecimento.fgv.br, com provas e gabaritos em PDF.

Cada concurso tem uma página. Nela, cada prova aparece como o nome do cargo em negrito seguido
dos links "Tipo 1", "Tipo 2"... Os tipos têm as mesmas questões em outra ordem, então só o tipo 1
é baixado. Os gabaritos (preliminar e definitivo) são um PDF para todos os cargos.
"""

import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
from collections import Counter
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

from programa.fontes import rede
from programa.regras import bancas, ilegiveis, pdf, titulos_colados

SITE = "https://conhecimento.fgv.br"
LISTA = SITE + "/concursos?page={}"
BANCA = "FGV"

_TIPO_1 = re.compile(r"tipo[\s_-]*0?1(?!\d)", re.I)
_FORA = re.compile(r"discursiv|subjetiv|pr[aá]tic|reda[cç][aã]o|padr[aã]o de resposta|t[ií]tulos|aptid[aã]o|f[ií]sic|senten[cç]a"
                   r"|pe[cç]a[-_ ](profissional|processual)", re.I)
_NAO_GABARITO = re.compile(r"recurso|interposi|resultado|discursiv|padr[aã]o de resposta|pr[aá]tic|f[ií]sic", re.I)
_GENERICO = re.compile(r"^(provas?( escrita)?( objetivas?)?|cadernos? de provas?|n[ií]vel .*|turno .*|manh[aã]|tarde|noite)$", re.I)


def _limpo(texto):
    return re.sub(r"\s+", " ", texto).strip()


class _Pagina(HTMLParser):
    """Lê os links em ordem, lembrando a data da publicação e os parágrafos que vêm antes."""

    BLOCOS = {"p", "div", "li", "h2", "h3", "h4", "h5", "td", "br"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.titulo, self.links = "", []
        self._h1 = False
        self._data, self._paragrafos, self._buffer = None, [], []
        self._link = None

    def _fechar_paragrafo(self):
        texto = _limpo("".join(self._buffer))
        if texto:
            self._paragrafos.append(texto)
        self._buffer = []

    def handle_starttag(self, tag, atributos):
        a = dict(atributos)
        if tag == "h1":
            self._h1 = True
        elif tag == "time" and a.get("datetime"):
            self._fechar_paragrafo()
            self._data, self._paragrafos = a["datetime"][:10], []
        elif tag == "a" and a.get("href"):
            self._fechar_paragrafo()
            self._link = (a["href"], [])
        elif tag in self.BLOCOS:
            self._fechar_paragrafo()

    def handle_endtag(self, tag):
        if tag == "h1":
            self._h1 = False
        elif tag == "a" and self._link is not None:
            endereco, partes = self._link
            self._link = None
            self.links.append({"url": urllib.parse.urljoin(SITE, endereco), "texto": _limpo("".join(partes)),
                               "data": self._data, "antes": list(self._paragrafos)})  # fmt: skip
        elif tag in self.BLOCOS:
            self._fechar_paragrafo()

    def handle_data(self, dados):
        if self._h1:
            self.titulo += dados
        elif self._link is not None:
            self._link[1].append(dados)
        else:
            self._buffer.append(dados)


def _nome_do_arquivo(url, limite=100):
    """Nome do arquivo no endereço. Nome comprido demais é encurtado: a pasta pessoal criptografada
    não aceita nomes longos. O pedaço final, tirado do endereço, evita que dois nomes se encontrem."""
    nome = urllib.parse.unquote(url.rsplit("/", 1)[-1].split("?")[0])
    if len(nome.encode()) <= limite:
        return nome
    base, ponto, extensao = nome.rpartition(".")
    if not ponto or len(extensao) > 5:
        base, extensao = nome, ""
    marca = hashlib.sha1(url.encode()).hexdigest()[:10]
    curto = base.encode()[: limite - 20].decode("utf8", "ignore")
    return f"{curto}-{marca}" + (f".{extensao}" if extensao else "")


def _cargo_pelo_arquivo(nome):
    base = re.sub(r"\.pdf$", "", nome, flags=re.I)
    base = _TIPO_1.split(base)[0]
    base = re.sub(r"c[nm][smf]?\d{2,3}", " ", base, flags=re.I)  # código do cargo, como cnm001
    return _limpo(re.sub(r"[_-]+", " ", base)).strip(" ()").capitalize()


def ler_pagina(texto):
    """Título, provas (tipo 1) e gabaritos da prova objetiva, na ordem da página."""
    leitor = _Pagina()
    leitor.feed(texto)
    provas, gabaritos, vistos = [], [], set()
    for link in leitor.links:
        url, rotulo = link["url"], link["texto"]
        if not url.lower().split("?")[0].endswith(".pdf") or url in vistos:
            continue
        nome = _nome_do_arquivo(url)
        juntos = f"{rotulo} {nome}"
        if re.search(r"gabarit", juntos, re.I):
            if _NAO_GABARITO.search(juntos):
                continue
            tipo = "definitivo" if re.search(r"definitiv", juntos, re.I) else "preliminar"
            gabaritos.append({"tipo": tipo, "url": url, "data": link["data"], "rotulo": rotulo})
            vistos.add(url)
            continue
        if not (_TIPO_1.search(rotulo) or (not re.search(r"tipo", rotulo, re.I) and _TIPO_1.search(nome))):
            continue
        antes = link["antes"]
        if any(_FORA.search(f) for f in antes[:1]) or _FORA.search(juntos):
            continue
        if rotulo and not re.match(r"tipo\b", rotulo, re.I) and not _GENERICO.match(rotulo):
            cargo = rotulo  # o próprio nome do cargo é o link para o tipo 1
        else:
            cargo = next((f for f in reversed(antes) if not _GENERICO.match(f) and not re.match(r"tipo\b", f, re.I)), "")
        provas.append({"cargo": cargo or _cargo_pelo_arquivo(nome), "url": url, "data": link["data"]})
        vistos.add(url)
    return {"titulo": _limpo(leitor.titulo), "provas": provas, "gabaritos": gabaritos}


def ler_lista(texto):
    """Endereços dos concursos numa página da lista."""
    caminhos = re.findall(r'href="(/concursos?/[^"/?#]+)"', texto)
    return list(dict.fromkeys(caminhos))


def listar(avisar=print, maximo=80):
    caminhos = []
    for pagina in range(maximo):
        novos = [c for c in ler_lista(rede.baixar(LISTA.format(pagina)).decode("utf8", "replace")) if c not in caminhos]
        if not novos:
            break
        caminhos += novos
        avisar(f"Lista da FGV, página {pagina + 1}: {len(caminhos)} concursos")
    return caminhos


def _baixar_arquivo(url, destino):
    if destino.is_file() and destino.stat().st_size > 0:
        return True
    destino.parent.mkdir(parents=True, exist_ok=True)
    try:
        corpo = rede.baixar(url)
    except urllib.error.HTTPError:
        return False
    if not corpo.startswith(b"%PDF"):
        return False
    parcial = destino.with_suffix(".parcial")
    parcial.write_bytes(corpo)
    parcial.replace(destino)
    return True


def coletar(pasta, avisar=print, so=None, com_pdf=True):
    """Baixa a lista, as páginas e os PDFs. Pode ser interrompido e retomado: o que já existe fica."""
    pasta = Path(pasta) / "fgv"
    (pasta / "concursos").mkdir(parents=True, exist_ok=True)
    caminhos = listar(avisar)
    if so:
        caminhos = caminhos[:so]
    totais = {"concursos": 0, "com_provas": 0, "provas": 0, "gabaritos": 0, "falhas": 0, "nao_concurso": 0}
    for n, caminho in enumerate(caminhos, 1):
        slug = caminho.rsplit("/", 1)[-1]
        ficha = pasta / "concursos" / f"{slug}.json"
        try:
            dados = ler_pagina(rede.baixar(SITE + caminho).decode("utf8", "replace"))
        except urllib.error.HTTPError as erro:
            avisar(f"[{n}/{len(caminhos)}] {slug}: a página não abriu ({erro.code})")
            totais["falhas"] += 1
            continue
        if not bancas.e_concurso(dados["titulo"]):
            avisar(f"[{n}/{len(caminhos)}] {slug}: não é concurso, fica de fora")
            totais["nao_concurso"] += 1
            continue
        dados.update(slug=slug, url=SITE + caminho, banca=BANCA)
        for item in dados["provas"] + dados["gabaritos"]:
            arquivo = pasta / "pdf" / slug / _nome_do_arquivo(item["url"])
            item["arquivo"] = str(arquivo.relative_to(pasta))
            try:
                item["baixado"] = _baixar_arquivo(item["url"], arquivo) if com_pdf else arquivo.is_file()
            except OSError as erro:  # disco cheio, nome recusado: anota e segue
                avisar(f"   não deu para guardar {arquivo.name}: {erro.strerror or erro}")
                item["baixado"] = False
            totais["falhas"] += com_pdf and not item["baixado"]
        ficha.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf8")
        totais["concursos"] += 1
        totais["com_provas"] += bool(dados["provas"])
        totais["provas"] += sum(p["baixado"] for p in dados["provas"])
        totais["gabaritos"] += sum(g["baixado"] for g in dados["gabaritos"])
        avisar(f"[{n}/{len(caminhos)}] {slug}: {len(dados['provas'])} provas, {len(dados['gabaritos'])} gabaritos")
    return totais


# Leitura das provas e dos gabaritos

_NUMEROS = {"duas": 2, "dois": 2, "três": 3, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7,
            "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12}  # fmt: skip
_AVISO = re.compile(
    r"(?-i:^ATEN[ÇC][ÃA]O\b)|^aten[çc][ãa]o\s*[:!–-]|^(leia|considere|observe|analise)(?: \w+mente)? (o|os|a|as) (texto|fragmento|trecho|charge|tirinha|gr[áa]fico|tabela|quadro|figura|imagem|poema|cr[ôo]nica)s?\b.{0,80}(responder|quest)"
    r"|^(o|os) (texto|fragmento|trecho)s? (a seguir|abaixo|seguinte)s? .{0,40}(refere|serve|deve|base)|^as quest[õo]es? .{0,30}(refere|baseia)|^texto\s+(\d+|[ivx]+)\b(?!\s*\))"
    r"|^(o|os|a|as) [\w ]{1,30} (a seguir|abaixo) (se )?(refere|referem|serve|servem|baseia|baseiam)\b.{0,25}\b(quest[õo]es|pr[óo]xima)"
    r"|^a part\w* d[oa]s? .{0,30}(a seguir|abaixo).{0,15}respond"
    r"|^l?l(?:e|es) textes? (?:suivants?|ci-dessous) .{0,30}r[ée]f[ée]rence .{0,40}\bquestions?\b|^lisez le texte .{0,60}\bquestions?\b"
    r"|^read (?:the )?(?:following )?(?:texts?|passage|article|cartoon|excerpt|poem|comic)\b.{0,90}\b(?:answer|questions?)\b|^text\s+(?:\d+|[ivx]+)\W*$"
    r"|^lea (?:el|la|los|las) (?:siguientes? )?(?:textos?|vi[ñn]etas?|art[íi]culo|poemas?|historietas?|tiras?|fragmentos?|cuento|noticia|infograf[íi]a|caricatura|imagen|entrevista|carta|canci[óo]n)\b.{0,90}\b(?:conteste|responda|preguntas?|cuesti[óo]n(?:es)?)\b",
    re.I,
)
_ALTERNATIVA = re.compile(r"^\s*\(([A-E])\)\s?")


def _sem_letra(texto, letra):
    """Tira o "(A)" do começo da alternativa, mesmo com marca no meio, como em "(A__)__" (um traço
    da figura logo embaixo do parêntese)."""
    sem = re.sub(r"\(" + letra + r"\)\s?", "", texto, count=1)
    if sem != texto:
        return sem
    sem = re.sub(r"\(([*_]*)" + letra + r"([*_]*)\)([*_]*)\s?", lambda m: m[1] + m[2] + m[3], texto, count=1)
    return re.sub(r"^\s*(____|\*\*\*\*)\s*", "", sem)
_TURNO = re.compile(r"\s*[–-]\s*(manh[ãa]|tarde|noite|turno.*)$", re.I)
_FIGURA = "[figura {}]"
_LIXO = re.compile(r"^(realiza[çc][ãa]o|rascunho|espa[çc]o reservado.*|folha de rascunho)$", re.I)


# O aviso que não acabou na linha: "Leia o Texto 1 a seguir, para responder às questões de" / "01 a 03"; "às questões 07 e" / "08".
_AVISO_PARTIDO = re.compile(r"^(?!texto?\s+(?:\d+|[ivx]+)\W*$)(?=.*\b(?:respond|resposd|refere|serve|base|answer|questions?|contest|quest[õo]e))(?:(?![.:!]\W*$).)*$|\b(?:quest(?:ão|ões|ao|oes|ions?)|preguntas?|cuestiones)\W*$", re.I)


# "questões de 1 a 5", "questões 26, 27 e 28", "preguntas 13 y 14", "questions from 26 to 28", "questions 56, 57 et 58".
_FAIXA = re.compile(
    r"(?:quest(?:[õo]es|ions?)|preguntas|cuestiones)\s*(?:suivantes\s*)?(?:n[úu]meros?\s*|n[º°.]+s?\s*)?(?:de\s*|del?\s*|from\s*)?(?:la\s*)?"
    r"(\d{1,3})((?:\s*,\s*\d{1,3})*)\s*,?\s*(al?|à|até|e|et|y|to|and|through|[-–])\s*(?:la\s*)?(\d{1,3})\b", re.I)  # fmt: skip




def _da_faixa(achado):
    """Os números de "26, 27 e 28" (a lista) ou de "26 a 28" (do primeiro ao último)."""
    primeira, ultima = int(achado[1]), int(achado[4])
    if achado[2]:
        return sorted({primeira, ultima, *map(int, re.findall(r"\d+", achado[2]))})
    return list(range(primeira, ultima + 1))


# As palavras de um aviso que só manda ler: "Leia o texto a seguir e responda às duas próximas questões."
_DO_AVISO = frozenset(
    "leia ler observe analise considere utilize use usando com base partir para responder responda respondam responder-se-ão atenção atentamente seguir "
    "seguinte seguintes abaixo acima texto textos fragmento fragmentos trecho trechos poema charge tirinha tira caso clínico situação hipotética hipotético "
    "figura gráfico tabela quadro imagem questão questões itens número números próxima próximas duas dois três quatro cinco seis sete oito nove dez que segue "
    "seguem apresentado apresentada apresentados refere-se referem-se relativo relativa relativas são serão deve devem ser respondidas respondida sobre "
    "conforme informações nele nela neste nesta nessa nesse esse essa este esta todas read the following text texts and answer questions question from below "
    "based next two three four five sur les des lea lee el los las siguiente siguientes preguntas".split()
)


def _guardar_o_aviso(aviso, linhas, texto):
    """O aviso que só manda ler sai; o que traz alguma coisa da questão ("Os processos de refino podem ser classificados em: ... Com
    base nisso, responda às duas próximas questões.") abre o texto."""
    proprias = [p for p in re.findall(r"[a-zà-ÿ-]{3,}", aviso.lower()) if p not in _DO_AVISO]
    if len(proprias) >= 3 and len(linhas) > 1 and not any(i is linhas[0] for i in texto.itens):
        texto.itens = [*linhas, *texto.itens]


def _alcance(aviso, numero_seguinte):
    """Números das questões a que o texto serve, pelo aviso. None quando o aviso não diz."""
    t = aviso.lower()
    faixa = _FAIXA.search(t)
    if faixa:
        return _da_faixa(faixa)
    numero = r"(\d+|" + "|".join(_NUMEROS) + r")"
    quantas = re.search(numero + r"\s+(?:próximas?|proximas?|quest[õo]es (?:seguintes|a seguir|abaixo))", t) or \
        re.search(r"(?:próximas|proximas)\s+" + numero + r"\s+quest", t)  # "às próximas cinco questões"
    if quantas:
        n = int(quantas[1]) if quantas[1].isdigit() else _NUMEROS[quantas[1]]
        return list(range(numero_seguinte, numero_seguinte + n))
    if re.search(r"(a|à) (próxima|proxima|questão seguinte|questao seguinte)", t):
        return [numero_seguinte]
    so_uma = re.search(r"\b(?:quest[ãa]o|question|pregunta)\s*(?:de\s+)?(?:n[úu]mero\s*|n[º°.]+\s*)?0*(\d{1,3})\b", t)
    if so_uma and int(so_uma[1]) == numero_seguinte:  # "Read the following text excerpt, then answer question 31:"
        return [numero_seguinte]
    return None


class _Parte:
    """Pedaço em construção (texto associado, enunciado ou alternativa): linhas e figuras na ordem."""

    def __init__(self):
        self.itens = []
        self.aviso = None  # do texto que tem um: [parte, alcance ou None, número da primeira questão]

    def montar(self, documento, recortar, de_apoio=False):
        """Texto com [figura N] no lugar de cada figura, e a lista das imagens (bytes PNG)."""
        blocos, linhas, imagens = [], [], []
        for item in pdf.sem_numeros_de_linha(self.itens, de_apoio):
            if item.figura:
                if linhas:
                    blocos.append(pdf.juntar_linhas(linhas))
                    linhas = []
                imagens.append(recortar(documento, item))
                blocos.append(_FIGURA.format(len(imagens)))
            else:
                linhas.append(item)
        if linhas:
            blocos.append(pdf.juntar_linhas(linhas))
        return "\n".join(b for b in blocos if b.strip()), imagens


def _no_meio_da_frase(item, parte):
    """"...tópico 1 do / texto I, é possível...": a linha é a continuação da alternativa, não o título de um texto."""
    ultimo = parte.itens[-1] if parte is not None and parte.itens else None
    return (ultimo is not None and not ultimo.figura and item.simples.strip()[:1].islower() and item.pagina == ultimo.pagina
            and item.coluna == ultimo.coluna and 0 <= item.y0 - ultimo.y0 < 25 and not re.search(r"[.!?:;]\W*$", ultimo.simples.strip()))  # fmt: skip


def _letra(item):
    """A letra da alternativa que a linha abre, como "(A)", ou None."""
    achado = _ALTERNATIVA.match(item.simples)
    return achado[1] if achado else None


def _titulo(item, corpo):
    return item.negrito and item.tamanho >= corpo + 1.5 and len(item.simples.strip()) > 2


def _solto_de_materia(item):
    linha = re.sub(r"\s+", " ", item.simples).strip()
    return 6 <= len(linha) <= 80 and linha[-1] not in ".:;,?!" and linha[0].isupper() and titulos_colados.e_titulo(linha.upper())


def _numero_da_questao(item, esperado, corpo=10):
    """O número sozinho em negrito, "Questão N", ou o número em negrito no começo da linha.

    Um número com mais do dobro do tamanho do texto é enfeite da página (como o "1" grande do
    "Tipo 1" na capa), não número de questão."""
    if item.figura or item.tamanho > 2 * corpo:
        return None
    t = item.simples.strip()
    palavra = r"(?:quest[ãa]o\s*)?"
    if item.negrito and re.fullmatch(rf"{palavra}0*{esperado}\.?(\s*\([\w./ -]{{1,20}}\))?", t, re.I):
        return ""  # "12", "Questão 12" ou "12 (NMCB02_03)", com o código interno da banca
    inicio = re.match(rf"^\*\*{palavra}0*{esperado}[.)]?\*\*\s*(.*)$", item.texto.strip(), re.I)
    if inicio:
        return inicio[1]
    return None


_QUESTAO_N = re.compile(r"\W*quest[ãa]o\s*(?:n[º°.]+\s*)?0*(\d{1,3})\W*", re.I)


def _numeracao_impressa(itens):
    """{linha: número} dos "QUESTÃO 41" da prova, quando ela os traz. Conserta o número trocado na impressão: "56, 58, 58, 59"
    é 56, 57, 58, 59."""
    marcas = [(id(i), int(m[1])) for i in itens if not i.figura and i.negrito for m in [_QUESTAO_N.fullmatch(i.simples.strip())] if m]
    if len(marcas) < 8:
        return {}
    certos = {}
    for k, (linha, numero) in enumerate(marcas):
        anterior, seguinte = marcas[k - 1][1] if k else None, marcas[k + 1][1] if k + 1 < len(marcas) else None
        certos[linha] = numero - 1 if numero == seguinte and anterior == numero - 2 else numero
        if anterior and seguinte == anterior + 2 and numero != anterior + 1:  # "QUESTÃO 12", "QUESTÃO 03", "QUESTÃO 14"
            certos[linha] = anterior + 1
    return certos


def _letras_repetidas(itens):
    """{linha: letra certa} das questões em que a prova repetiu uma letra: "(A) (B) (C) (C) (E)" ou "a) b) d) d) e)"."""
    certas, questao = {}, []

    def fechar():
        letras = [letra for _, letra in questao]
        if 4 <= len(letras) <= 5 and letras[0] == "A" and letras == sorted(letras) and len(set(letras)) == len(letras) - 1 \
                and all(abs(i.x0 - questao[0][0].x0) < 3 or i.coluna != questao[0][0].coluna or i.pagina != questao[0][0].pagina for i, _ in questao):  # fmt: skip
            certas.update({id(i): "ABCDE"[k] for k, (i, _) in enumerate(questao)})
    for item in itens:
        letra = None if item.figura else _letra(item)
        if letra == "A":
            fechar()
            questao = []
        if letra:
            questao.append((item, letra))
    fechar()
    return certas


def _numero_perdido(itens):
    """As linhas, com o número que a impressão estragou no lugar: colado no fim da questão anterior ("...antes foram réus.**8**"),
    ou com o código interno da banca no lugar dele ("**NMCB002_03**"). Só quando o de antes e o de depois estão sozinhos na linha."""
    marcas = [(k, int(m[1])) for k, i in enumerate(itens) if not i.figura and i.negrito
              for m in [re.fullmatch(r"\*\*\s*0*(\d{1,3})\s*\*\*", i.texto.strip())] if m]  # fmt: skip
    if len(marcas) < 8:
        return itens
    todos, trocas = {n for _, n in marcas}, {}
    for (antes, a), (depois, d) in zip(marcas, marcas[1:]):
        if d != a + 2 or a + 1 in todos:
            continue
        for k in range(antes + 1, depois):
            item = itens[k]
            if item.figura:
                continue
            colado = re.match(rf"^(.*\S)\s*\*\*\s*0*{a + 1}\s*\*\*\s*$", item.texto)
            codigo = item.negrito and re.fullmatch(r"[A-Z]{2,}[A-Z\d]*_\d+", item.simples.strip()) and any(abs(item.x0 - itens[m].x0) < 3 for m, _ in marcas)
            if colado or codigo and re.fullmatch(r"\W*(?:\([A-E]\).*|[^()]*)", itens[k - 1].simples):
                numero = _Resto(item, f"**{a + 1}**")
                numero.negrito = True
                trocas[k] = [_Resto(item, colado[1]), numero] if colado else [numero]
                break
    if not trocas:
        return itens
    saida = Itens()
    for k, item in enumerate(itens):
        saida.extend(trocas.get(k, [item]))
    return saida


def _pulado_na_impressao(itens):
    """{linha: número} da questão logo depois de um número que a prova não imprimiu: "**24**", "**26**", "**27**", "**28**"."""
    marcas = [(i, int(m[1])) for i in itens if not i.figura for m in [re.match(r"^\*\*0*(\d{1,3})[.)]?\*\*(?=\s*\S)", i.texto.strip())] if m]
    todos, pulados = {n for _, n in marcas}, {}
    for k in range(2, len(marcas) - 2):
        a, b, c, d, e = (marcas[j][1] for j in range(k - 2, k + 3))
        if (a, b) == (c - 3, c - 2) and c < d < e <= c + 4 and c - 1 not in todos:
            pulados[id(marcas[k][0])] = c
    return pulados


def _numero_trocado(itens):
    """{linha: número certo} do número errado na impressão: "**37. ...**", "**30. ...**", "**39. ...**": o do meio é o 38."""
    marcas = [(i, int(m[1])) for i in itens if not i.figura for m in [re.match(r"^\*\*0*(\d{1,3})[.)]", i.texto.strip())] if m]
    certos = {}
    for (antes, a), (item, n), (depois, d) in zip(marcas, marcas[1:], marcas[2:]):
        if d == a + 2 and n != a + 1 and abs(item.x0 - antes.x0) < 2 and (abs(depois.x0 - antes.x0) < 2 or item.coluna != depois.coluna):
            certos[id(item)] = a + 1
    return certos


def ler_prova(caminho, recortar=None, ajustar=None):
    """Questões de uma prova da FGV (só a parte objetiva). Serve a outras bancas de modelo parecido:
    `ajustar(itens, corpo, leitura)` arruma antes as linhas do que é próprio da banca (ver iades.py).
    Se a lista que ele devolve tem o atributo `primeiro` (ver Itens), é o número da primeira questão.

    Devolve {"orgao", "cargo", "questoes": [...], "textos": {id: (conteudo, imagens)}, "com_texto"}.
    Cada questão: numero, secao, enunciado, alternativas (5 textos), imagens do enunciado, imagens das
    alternativas ({letra: [png]}), texto (id do texto associado ou None).
    """
    import pymupdf

    recortar = recortar or pdf.recortar
    documento = pymupdf.open(caminho)
    leitura = pdf.ler(documento)
    topo = [t for t, lugar in leitura.repetidas if lugar == "topo" and not re.search(r"\bFGV\b|p[áa]gina", t, re.I)]
    rodape = [t for t, lugar in leitura.repetidas if lugar == "rodape" and not re.search(r"tipo\s*\d|p[áa]gina", t, re.I)]
    saida = {"orgao": _mais_comum(topo), "cargo": _TURNO.sub("", _mais_comum(rodape)).strip(),
             "cargo_completo": _mais_comum(rodape), "questoes": [],
             "textos": {}, "com_texto": leitura.com_texto}  # fmt: skip
    if not leitura.com_texto:
        return saida
    tamanhos = Counter(round(i.tamanho) for i in leitura.itens if not i.figura)
    corpo = tamanhos.most_common(1)[0][0] if tamanhos else 10

    itens = _figura_depois_da_letra(leitura.itens)
    if ajustar:
        itens = ajustar(itens, corpo, leitura)
    primeiro, itens = getattr(itens, "primeiro", None), _numero_perdido(itens)
    esperado, secao = primeiro or _primeiro_numero(itens, corpo), ""
    comeco_da_coluna = set()  # a primeira linha de cada coluna de cada página
    vistas = set()
    for item in itens:
        if not item.figura and (item.pagina, item.coluna) not in vistas:
            vistas.add((item.pagina, item.coluna))
            comeco_da_coluna.add(id(item))
    textos, questoes = [], []
    atual = parte = None  # questão em construção e a parte dela que recebe as linhas
    texto_aberto = None  # [_Parte, alcance ou None, número da primeira questão]
    serve = {}  # número da questão -> índice do texto
    pendente = []  # o que vem depois da última alternativa e antes do próximo número
    titulo_anterior = None
    titulos, secao_antes = [], ""  # os títulos que não são de matéria desde a última questão, e a seção de antes deles
    aviso = None  # [texto do aviso até aqui, última linha dele], enquanto o aviso continua na linha de baixo
    sem_numeros = None  # o mesmo, quando o aviso ainda não disse para quais questões serve ("responda às questões" / "17 e 18")
    fim_do_aviso = None  # a última linha dele
    impressos, trocados, pulados = _numeracao_impressa(itens), _numero_trocado(itens), _pulado_na_impressao(itens)
    repetidas = _letras_repetidas(itens)
    x_dos_numeros = set()  # onde começam as linhas com o número das questões já lidas
    suspensa = None  # (questão, última alternativa, texto aberto) da questão que parou antes da alternativa E
    for item in itens:
        if not item.figura and _LIXO.match(item.simples.strip()):
            continue
        if sem_numeros is not None:  # [aviso até aqui, última linha dele], enquanto ele não diz para quais questões serve
            (faltava, ultima), sem_numeros = sem_numeros, None
            junto = (not item.figura and texto_aberto is not None and item.pagina == ultima.pagina and item.coluna == ultima.coluna
                     and -2 < item.y0 - ultima.y1 < (ultima.y1 - ultima.y0) * 0.6 and len(faltava) < 400
                     and not re.search(r"\bquest(?:ões|oes|ions)[.:]\W*$", faltava))  # fmt: skip
            if junto:
                inteiro = f"{faltava} {item.simples.strip()}"
                alcance = _alcance(inteiro, texto_aberto[2])
                if alcance or _AVISO_PARTIDO.search(inteiro):
                    if parte.itens:
                        parte.itens.append(item)
                    elif aviso is not None:
                        _guardar_o_aviso(inteiro, aviso[2] + [item], aviso[3])
                    aviso = None
                    if alcance:
                        texto_aberto[1], fim_do_aviso = alcance, item
                    else:
                        sem_numeros = [inteiro, item]
                    continue
        if aviso is not None:
            texto, ultima, linhas, dele = aviso
            segue = not item.figura and re.match(r"\W*[a-zà-ÿ]", item.simples) is not None  # "...e responda às duas próximas" / "**questões.**"
            junto = (not item.figura and (not item.negrito or segue) and item.pagina == ultima.pagina and item.coluna == ultima.coluna
                     and item.y0 - ultima.y1 < (ultima.y1 - ultima.y0) * 0.6 and texto[-1:] not in ".:!")  # fmt: skip
            if junto:
                aviso = [f"{texto} {item.simples.strip()}", item, linhas + [item], dele]
                texto_aberto[1] = _alcance(aviso[0], texto_aberto[2])
                continue
            _guardar_o_aviso(texto, linhas, dele)
            aviso = None
        if pulados.get(id(item)) == (esperado or -1) + 1 and (atual is None or len(atual["alternativas"]) >= 4):
            esperado += 1
        if id(item) in impressos and esperado < impressos[id(item)] <= esperado + 3 and esperado not in impressos.values():
            esperado = impressos[id(item)]  # a prova não traz o "QUESTÃO 40": segue da 41
        resto = _numero_da_questao(item, esperado, corpo)
        if resto is None and id(item) in impressos and impressos[id(item)] == esperado:
            resto = ""  # "QUESTÃO 58" impresso duas vezes: a primeira é a 57
        if resto is None and trocados.get(id(item)) == esperado and (atual is None or len(atual["alternativas"]) >= 4):
            resto = re.sub(r"^\*\*\d{1,3}[.)]\s*(\*\*)?\s*", lambda m: "" if m[1] else "**", item.texto.strip())
        if resto is None and not item.figura and round(item.x0) in x_dos_numeros and (atual is None or len(atual["alternativas"]) >= 4):
            # "**28 D**eterminada amostra...", "**23.De acordo com a Lei...**", "**19. “Fragmentação...**"
            grudado = re.match(rf"^\*\*0*{esperado}(?:\s+(?=[^\W\d_]|[“\"‘'])|[.)]\s*(?=[^\W\d_]|[“\"‘']))", item.texto.strip())
            resto = re.sub(r"^\*\*([^\W\d_])\*\*", r"\1", "**" + item.texto.strip()[grudado.end():]) if grudado else None
        if resto is not None:
            x_dos_numeros.add(round(item.x0))
            atual = {"numero": esperado, "secao": secao, "enunciado": _Parte(), "alternativas": {}, "antes": [], "titulos": titulos, "secao_antes": secao_antes}
            titulos, secao_antes = [], secao
            questoes.append(atual)
            parte, suspensa = atual["enunciado"], None
            if texto_aberto is not None:
                indice = len(textos) - 1
                if texto_aberto[1] is None or esperado in texto_aberto[1]:
                    serve[esperado] = indice
                if texto_aberto[1] is not None and esperado >= max(texto_aberto[1]):
                    texto_aberto = None
            if pendente:
                # O que veio solto antes do número, sem aviso, abre o enunciado desta questão, ou é um texto (ver _textos_sem_aviso).
                parte.itens += pendente
                atual["antes"], pendente = pendente, []
            if resto:
                parte.itens.append(_Resto(item, resto))
            esperado += 1
            continue
        titulo = not item.figura and _titulo(item, corpo)
        if titulo and not _letra(item):
            linha = re.sub(r"\s+", " ", item.simples).strip()
            da_materia = titulos_colados.e_titulo(linha.upper())
            if not da_materia and texto_aberto is not None and parte is texto_aberto[0] and sum(len(i.simples) for i in parte.itens if not i.figura) < 200:
                parte.itens.append(item)  # "Leia o texto a seguir..." e logo embaixo, em letra maior, o título dele
                titulo_anterior = None
                continue
            titulos = [] if da_materia else titulos + [item]
            if da_materia:
                secao_antes = linha
            secao = f"{secao} {linha}" if titulo_anterior and titulo_anterior.tamanho == item.tamanho else linha
            atual = parte = texto_aberto = None
            pendente = []
            titulo_anterior = item
            continue
        titulo_anterior = None
        if not item.figura and (atual is None or atual["alternativas"] or getattr(item, "abre_texto", False)) and _AVISO.search(item.simples.strip()) and not _no_meio_da_frase(item, parte):
            rotulo = re.fullmatch(r"texto?\s+(?:\d+|[ivx]+)\W*", item.simples.strip(), re.I) is not None
            if rotulo and atual is None and texto_aberto is not None and textos and textos[-1] is texto_aberto[0]:
                if len(textos[-1].itens) <= 1 or textos[-1].itens[-1] is fim_do_aviso:
                    continue  # "Leia o Texto 1 para responder..." e logo embaixo o rótulo "Texto 1": o mesmo texto
                if texto_aberto[1] is not None and len(texto_aberto[1]) > 0 and esperado <= max(texto_aberto[1]):
                    parte.itens.append(item)  # "Leia os textos III e IV para responder às questões 8 a 10": os dois são das três
                    continue
            textos.append(_Parte())
            texto_aberto = [textos[-1], _alcance(item.simples, esperado), esperado]
            textos[-1].aviso = texto_aberto
            de_cima = _com_a_faixa(pendente, esperado) if texto_aberto[1] is None and pendente else None
            if de_cima and _E_AVISO.search(de_cima[3]):  # "Questions from 36 to 40 are based on Text 04." e, embaixo, o rótulo "Text 04"
                texto_aberto[1] = de_cima[2]
                textos[-1].itens = pendente[de_cima[0] :]
            atual, parte, pendente = None, textos[-1], []
            fim_do_aviso = item
            sem_numeros = [item.simples.strip(), item] if texto_aberto[1] is None and _AVISO_PARTIDO.search(item.simples) else None
            if not re.match(r"^aten[çc][ãa]o\b", item.simples.strip(), re.I) and not item.negrito:
                parte.itens.append(item)  # "Leia o texto..." sem ATENÇÃO pode já ser parte do texto
            elif not rotulo:  # o rótulo "Texto 1" sozinho não continua na linha de baixo: ali já é o texto
                aviso = [item.simples.strip(), item, [item], textos[-1]]
            continue
        if atual is None and suspensa is not None and not item.figura and _letra(item) and texto_aberto is suspensa[2] \
                and _letra(item) == "ABCDE"[len(suspensa[0]["alternativas"])] and sum(len(i.simples) for i in pendente if not i.figura) < 700:
            # O logotipo no alto da página, ou uma linha que parecia solta, interrompeu a questão no meio das alternativas: ela continua.
            atual, parte = suspensa[0], suspensa[1]
            parte.itens += [i for i in pendente if not i.figura or i.y0 > 90]
            pendente, suspensa = [], None
        if atual is not None and not item.figura:
            letra = _letra(item)
            if letra and (letra == "A" or atual["alternativas"]):
                sem_letra, letra = _sem_letra(item.texto, letra), repetidas.get(id(item), letra)
                parte = atual["alternativas"].setdefault(letra, _Parte())
                while letra < "E":  # "(D) 3. (E) 4." na mesma linha: são duas alternativas
                    seguinte = chr(ord(letra) + 1)
                    duas = re.match(rf"(\S.{{0,80}}?)\s+\({seguinte}\)\s*(\S.*)$", sem_letra.strip())
                    if not duas:
                        break
                    parte.itens.append(_Resto(item, duas[1], recuo=item.recuo + 14 * item.tamanho / 9))
                    letra, sem_letra = seguinte, duas[2]
                    parte = atual["alternativas"].setdefault(letra, _Parte())
                parte.itens.append(_Resto(item, sem_letra, recuo=item.recuo + 14 * item.tamanho / 9))
                continue
        if atual is not None and atual["alternativas"] and parte is not None and parte.itens:
            ultimo = parte.itens[-1]
            perto = item.pagina == ultimo.pagina and item.coluna == ultimo.coluna and item.y0 - ultimo.y1 < 25
            # Questão larga no alto de uma página de duas colunas: a linha comprida ocupa a página, e a curta parece da esquerda.
            if not perto and item.pagina == ultimo.pagina and {item.coluna, ultimo.coluna} == {-1, 0}:
                perto = -2 < item.y0 - ultimo.y1 < 12 and item.x0 < ultimo.x1
            continua = perto and (item.figura or item.recuo > 6)
            # A alternativa que não acabou (sem ponto no fim) continua, recuada, no alto da coluna seguinte.
            # Título da seção ou começo de texto no alto da coluna não vale: a continuação começa com minúscula.
            primeira_letra = None if item.figura else re.search(r"[^\W\d_]", item.simples)
            virou = (id(item) in comeco_da_coluna and not ultimo.figura and not item.figura and item.recuo > 6
                     and not item.negrito and primeira_letra is not None and primeira_letra[0].islower()
                     and (item.pagina, item.coluna) > (ultimo.pagina, ultimo.coluna) and item.pagina - ultimo.pagina <= 1
                     and not re.search(r"[.!?:;)]\W*$", ultimo.simples.strip()))  # fmt: skip
            continua = continua or virou
            if not continua:
                # Acabaram as alternativas: o que vier até o próximo número fica guardado.
                suspensa = (atual, parte, texto_aberto) if set(atual["alternativas"]) in ({"A"}, set("AB"), set("ABC"), set("ABCD")) else None
                atual = parte = None
        if parte is None and atual is None:
            if not item.figura and item.negrito and not pendente and _solto_de_materia(item):
                # O nome da matéria em negrito, do tamanho do texto: o texto de apoio aberto acaba aqui, se não disse até onde vai.
                secao_antes, titulos = re.sub(r"\s+", " ", item.simples).strip(), []
                secao = secao_antes
                if texto_aberto is not None and texto_aberto[1] is None:
                    texto_aberto = None
                continue
            pendente.append(item)
            continue
        if parte is not None:
            parte.itens.append(item)

    _textos_sem_aviso(questoes, textos, serve)
    ids = {}
    for indice, t in enumerate(textos):
        conteudo, imagens = t.montar(documento, recortar, de_apoio=True)
        conteudo, imagens = ilegiveis.texto_como_impresso(documento, t.itens, conteudo, imagens, recortar)
        if conteudo or imagens:
            ids[indice] = len(saida["textos"]) + 1
            saida["textos"][ids[indice]] = (conteudo, imagens)
    for q in questoes:
        enunciado, imagens = q["enunciado"].montar(documento, recortar)
        alternativas, imagens_alt = [], {}
        for letra in "ABCDE":
            if letra in q["alternativas"]:
                texto, figuras = q["alternativas"][letra].montar(documento, recortar)
                alternativas.append(texto)
                if figuras:
                    imagens_alt[letra] = figuras
        saida["questoes"].append({"numero": q["numero"], "secao": q["secao"], "enunciado": enunciado,
                                  "alternativas": alternativas, "imagens": imagens, "imagens_alternativas": imagens_alt,
                                  "texto": ids.get(serve.get(q["numero"]))})  # fmt: skip
    return saida


_CITA_O_TEXTO = re.compile(
    r"\b(?:[dn]?os?|ao|el|del|al) (?:\w+ )?textos?\b(?! (?:constituciona|lega|da lei|da constitui|normativ|do art|original d))|\btexto (?:[ivx]+|\d+)\b"
    r"|\b(?:autora?|narradora?|cronista|eu l[íi]rico|poeta|entrevistad[oa]|text|passage|author|writer|article|cr[ôo]nica|poema|reportagem)\b"
    r"|(?:\b(?:linhas?|lines?)|\bl\.|ℓ\.?)\s*\d|\b(?:primeiro|segundo|terceiro|quarto|quinto|[úu]ltimo|\d+[º°]) par[áa]grafo|\bparagraph\b", re.I)  # fmt: skip
_CITA_A_FIGURA = re.compile(r"\b(?:[dn]?as?|[dn]?os?|à|ao) (?:charge|tirinha|tira|figura|imagem|cartum|quadrinhos?|gr[áa]fico|tabela|infogr[áa]fico|an[úu]ncio)\b", re.I)

_DE_LINGUA = re.compile(r"l[íi]ngua|portugu|ingl[êe]s|espanhol|interpreta|texto", re.I)
_TRAZ_O_SEU = re.compile(r"\b(?:leia|observe|considere|analise|read|lea)\b.{0,40}\b(?:textos?|trecho|fragmento|frase|per[íi]odo|text|passage|a seguir|abaixo|seguintes?)\b", re.I)


# "LEGISLAÇÃO APLICADA À EBSERH – QUESTÕES 13 A 17" é o nome da matéria; "Caso clínico 1 para responder às questões 26 a 28" é um aviso.
_E_AVISO = re.compile(
    r"\b(?:leia|lea|read|answer|respond\w*|contest\w*|considere\w*|observe\w*|analise\w*|examine|utilize\w*|use|refere\w*|referem|relativ\w+|base(?:ad\w+|iam?|d)?|"
    r"serv\w+|related|refer|about|fait|pictures?|poems?|cartoon|chart|graph|image|passage|article|figure|table|textos?|text|caso|casos|cl[íi]nico|tabelas?|quadros?|figuras?|gr[áa]ficos?|informa[çc][õo]es|dados|situa[çc][ãa]o|charge|tir(?:a|inha)|"
    r"trecho|fragmento|c[óo]digo|imagem|balan\w+|mapa|cen[áa]rio|enunciado|instru[çc]\w+|para (?:a|as|os|responder|resolver)) ?\b", re.I)  # fmt: skip


def _textos_com_a_faixa(questoes, textos, serve):
    """O que veio solto antes do número da questão 26 e diz "Caso clínico 1 para responder às questões de 26 a 28" é o texto das três,
    e não o começo do enunciado da primeira. "INFORMÁTICA – QUESTÕES 16 A 20" é só o nome da matéria, e sai do enunciado."""
    por_numero = {q["numero"]: q for q in questoes}
    for k, q in enumerate(questoes):
        for _ in range(4):  # o nome da matéria e, logo depois, o aviso do primeiro caso
            soltos = q["titulos"] + q["antes"]
            achado = _com_a_faixa(soltos, q["numero"])
            if achado is None:
                break
            comeco, fim, numeros, frase = achado
            if not _E_AVISO.search(frase):
                if not re.search(r"\d\W*$", frase) or len(frase) > 160:
                    break
                nome = re.sub(r"\W*\b(?:quest(?:[õo]es|ions))\b.*$", "", frase, flags=re.I | re.S).strip(" -–—:.")
                _tirar(q, soltos[comeco : fim + 1])
                if len(re.findall(r"[^\W\d_]", nome)) >= 4:
                    antiga = q["secao"]
                    for outra in questoes[k:]:
                        if outra["secao"] != antiga:
                            break
                        outra["secao"] = nome
                continue
            if len(numeros) > 25 or not any(n in por_numero for n in numeros):
                break
            acima = fim == len(soltos) - 1 and (comeco > 0 or q["numero"] in serve)
            if acima and comeco == 0:  # "Use o texto acima para responder às questões 5 e 6": o texto já é outro
                break
            novo = soltos if acima else soltos[comeco:]
            _tirar(q, novo)
            textos.append(_Parte())
            textos[-1].itens = novo
            textos[-1].aviso = [textos[-1], numeros, q["numero"]]
            for n in numeros:
                dono = serve.get(n)
                if n in por_numero and (dono is None or getattr(textos[dono], "aviso", None) is None or textos[dono].aviso[1] is None):
                    serve[n] = len(textos) - 1
            break


def _tirar(q, itens):
    """Tira as linhas da questão, dos soltos e dos títulos. O título que era do texto não é uma parte da prova."""
    fora = {id(i) for i in itens}
    if any(id(i) in fora for i in q["titulos"]):
        q["secao"] = q["secao_antes"] or q["secao"]
    q["enunciado"].itens = [i for i in q["enunciado"].itens if id(i) not in fora]
    q["titulos"] = [i for i in q["titulos"] if id(i) not in fora]
    q["antes"] = [i for i in q["antes"] if id(i) not in fora]


def _com_a_faixa(itens, numero):
    """(primeira linha, última linha, números, frase) do aviso cuja faixa começa neste número, ou None."""
    for fim, item in enumerate(itens):
        if item.figura:
            continue
        frase, comeco = item.simples.strip(), fim
        while comeco and not itens[comeco - 1].figura:
            de_cima, esta = itens[comeco - 1], itens[comeco]
            perto = de_cima.pagina == esta.pagina and de_cima.coluna == esta.coluna and -2 < esta.y0 - de_cima.y1 < (de_cima.y1 - de_cima.y0) * 0.8
            if not perto or re.search(r"[.:!?]\W*$", de_cima.simples.strip()) or fim - comeco >= 4:
                break
            comeco -= 1
            frase = re.sub(r"-$", "", de_cima.simples.strip()) + ("" if de_cima.simples.strip().endswith("-") else " ") + frase
        achado = _FAIXA.search(frase)
        if achado and int(achado[1]) == numero < int(achado[4]):
            return comeco, fim, _da_faixa(achado), frase
    return None


def _textos_sem_aviso(questoes, textos, serve):
    """O texto impresso logo depois do título da matéria, sem "Leia o texto a seguir", ficava só na questão que vem embaixo
    dele. Quando as seguintes o citam, ele passa a ser o texto de todas elas."""
    def dito(q):
        partes = [q["enunciado"], *q["alternativas"].values()]
        return " ".join(i.simples for p in partes for i in p.itens if not i.figura and not any(i is a for a in q["antes"]))

    def tamanho(itens):
        return sum(len(i.simples.strip()) for i in itens if not i.figura)

    # Um aviso sem o texto embaixo é da questão que vem depois, e não de todas até o fim da matéria.
    for indice, t in enumerate(textos):
        donas = [q for q in questoes if serve.get(q["numero"]) == indice]
        if len(donas) > 1 and t.aviso[1] is None and tamanho(t.itens) < 120 and not any(i.figura for i in t.itens):
            donas[0]["enunciado"].itens[:0] = t.itens
            for q in donas:
                del serve[q["numero"]]

    _textos_com_a_faixa(questoes, textos, serve)

    for k, q in enumerate(questoes):
        figuras, comprido = any(i.figura for i in q["antes"]), tamanho(q["antes"]) >= 350
        if q["numero"] in serve or not (figuras or comprido):
            continue
        cita = [_CITA_O_TEXTO] * comprido + [_CITA_A_FIGURA] * figuras
        de_lingua = comprido and _DE_LINGUA.search(q["secao"]) is not None
        ultima = None
        for n, outra in enumerate(questoes[k:]):
            if n and (outra["secao"] != q["secao"] or outra["numero"] in serve or tamanho(outra["antes"]) >= 350 or any(i.figura for i in outra["antes"])):
                break
            if n - (ultima or 0) > 5 and not de_lingua:  # uma citação muito adiante, noutra matéria, é de outro texto
                break
            if any(c.search(dito(outra)) for c in cita):
                ultima = n
        if ultima is None or not (ultima or comprido):  # uma figura só dela fica no enunciado
            continue
        q["enunciado"].itens = [i for i in q["enunciado"].itens if not any(i is a for a in q["antes"])]
        textos.append(_Parte())
        textos[-1].itens = q["titulos"] + q["antes"]
        if q["titulos"]:  # o título era do texto, e não de uma parte da prova
            errada = q["secao"]
            for outra in questoes[k:]:
                outra["secao"] = q["secao_antes"] if outra["secao"] == errada else outra["secao"]
        serve.update({outra["numero"]: len(textos) - 1 for outra in questoes[k : k + ultima + 1]})

    # O texto da prova volta a valer depois das questões de um trecho ou de uma figura que tinha as suas marcadas.
    principal = secao = None
    for q in questoes:
        if q["secao"] != secao:
            principal, secao = None, q["secao"]
        indice = serve.get(q["numero"])
        if indice is not None:
            if tamanho(textos[indice].itens) >= 800:
                principal = indice
        elif principal is not None:
            alcance = textos[principal].aviso[1] if textos[principal].aviso else None
            if alcance and q["numero"] > max(alcance) + 2:  # o aviso disse até onde ele vai (com uma folga: às vezes erra a conta)
                continue
            seu = dito(q)
            if len(seu) < 900 and _CITA_O_TEXTO.search(seu) and not _TRAZ_O_SEU.search(seu):
                serve[q["numero"]] = principal


_DA_CAPA = re.compile(r"cart[ãa]o[\s-]*(?:de\s*)?respostas?|folha\s+de\s+respostas?|\bfisca(?:l|is)\b|\bcandidat[oa]\b|\bcaderno\s+de\s+(?:prova|quest)|\bcaneta\b|\bgabarito\b", re.I)


def onde_comeca(itens, primeira):
    """O índice da primeira linha que interessa: a do alto da página `primeira`, a da primeira questão, ou a do título ("LÍNGUA
    PORTUGUESA", "Texto 1", "Leia o texto...") que abre um texto nas páginas entre a capa e ela. Sem o título, a página
    toda, quando ela é só texto corrido."""
    alto = next((k for k, i in enumerate(itens) if i.pagina >= primeira), len(itens))
    comeco = alto
    for k in range(alto - 1, -1, -1):
        item = itens[k]
        if item.pagina < primeira - 3 or not item.figura and _DA_CAPA.search(item.simples):
            break
        t = "" if item.figura else item.simples.strip()
        if titulos_colados.e_titulo(t) or _AVISO.search(t) or re.fullmatch(r"textos?(?:\s+(?:\d+|[ivx]+))?\W*", t, re.I):
            comeco = k
    if comeco == alto and 1 < primeira == itens[min(alto, len(itens) - 1)].pagina:
        da_folha = [i for i in itens[:alto] if i.pagina == primeira - 1 and not i.figura]
        if sum(len(i.simples) for i in da_folha) >= 900 and not any(_DA_CAPA.search(i.simples) for i in da_folha):
            comeco = next(k for k, i in enumerate(itens) if i.pagina == primeira - 1)
    return comeco if sum(len(i.simples) for i in itens[comeco:alto] if not i.figura) >= 350 else alto


class Itens(list):
    """Lista de linhas que o `ajustar` de uma banca devolve quando ele já sabe o número da primeira questão."""

    primeiro = None


def _primeiro_numero(itens, corpo=10):
    """Número da primeira questão: quase sempre 1, mas uma reaplicação pode começar no 41."""
    palavra = r"(?:quest[ãa]o\s*)?"
    antes = None
    for item in itens:
        if not item.figura and item.negrito and item.tamanho <= 2 * corpo:
            achado = re.fullmatch(palavra + r"0*(\d{1,3})\.?(?:\s*\([\w./ -]{1,20}\))?", item.simples.strip(), re.I)
            # "Leia o texto para responder às questões de 01 a" / "**08.**": o número é do aviso, e não de uma questão.
            do_aviso = antes is not None and re.search(r"\bquest(?:[õo]es|ions)\b.*(?:\d|\bde|\bn[úu]meros)\W*(?:a|e|até|to|and)?\W*$", antes.simples, re.I)
            if achado and int(achado[1]) > 0 and not do_aviso:
                return _de_antes(itens, item, int(achado[1]))
        antes = None if item.figura else item
    return 1


def _de_antes(itens, primeiro_sozinho, numero):
    """O "**32**" sozinho na linha não é a primeira questão quando antes dele a prova já trouxe "**1** Joana, servidora..." até
    "**31** ...", com o enunciado na mesma linha."""
    em_ordem, esperado = None, None
    for item in itens:
        if item is primeiro_sozinho:
            break
        achado = None if item.figura else re.match(r"^\*\*0*(\d{1,3})(?:[.)]?\*\*(?=\s*\S)|[.)]\s*(?=[^\W\d_]))", item.texto.strip())
        if achado and (esperado is None or esperado <= int(achado[1]) <= esperado + 2):
            em_ordem, esperado = em_ordem or int(achado[1]), int(achado[1]) + 1
        elif achado and int(achado[1]) == 1:  # as instruções da capa também são numeradas: vale a última contagem
            em_ordem, esperado = 1, 2
    return em_ordem if em_ordem and numero - 2 <= esperado <= numero and em_ordem < numero else numero


def _figura_depois_da_letra(itens):
    """Alternativa que é só uma figura: a letra fica no meio da altura da figura, então a figura vem
    antes da letra na ordem de leitura. Aqui ela passa para logo depois da letra."""
    itens = list(itens)
    for k in range(len(itens) - 1):
        figura, letra = itens[k], itens[k + 1]
        if figura.figura and not letra.figura and _letra(letra) and letra.pagina == figura.pagina:
            meio = (letra.y0 + letra.y1) / 2
            if figura.y0 - 2 <= meio <= figura.y1 + 2 and letra.x1 <= figura.x0 + 8:
                itens[k], itens[k + 1] = letra, figura
    return itens


class _Resto:
    """A mesma linha, sem o começo (número da questão ou letra da alternativa)."""

    figura = False

    def __init__(self, item, texto, recuo=None):
        self.__dict__.update({k: getattr(item, k) for k in ("pagina", "x0", "y0", "x1", "y1", "tamanho", "negrito", "coluna", "recuo")})
        self.vao = getattr(item, "vao", 0)
        self.texto = texto
        if recuo is not None:
            self.recuo = recuo
        self.simples = re.sub(r"\*\*|__|(?<![\w*])\*|\*(?![\w*])", "", texto)


def _mais_comum(textos):
    return Counter(textos).most_common(1)[0][0] if textos else ""


_MARCA_DO_GABARITO = re.compile(r"\d{1,3}|[A-E](?:\*\*|\.)?|\*|X|anulada", re.I)  # "B**": gabarito alterado; vale a letra
_NUMERO_E_LETRA = re.compile(r"(?<!\S)(\d{1,3})\s*[-–]\s*([A-E]|\*|X|anulada)(?!\S)", re.I)


def _ler_letra(p):
    return None if p in ("*", "X", "x") or p.lower() == "anulada" else p[0].upper()


def _colunas(numeros, letras):
    """Quando a folha traz os tipos lado a lado (1 D 1 A 1 B 1 D 2 A ...), só a primeira coluna: o tipo 1."""
    for quantas in (2, 3, 4):
        if len(numeros) == len(letras) and len(numeros) > quantas and all(
            n == numeros[i - i % quantas] for i, n in enumerate(numeros)
        ) and len(set(numeros)) * quantas == len(numeros):
            return numeros[::quantas], letras[::quantas]
    return numeros, letras


def ler_gabarito(caminho):
    """[(cabeçalho, {número: letra ou None})] na ordem do arquivo. None é questão anulada ("*" ou "X").

    Números e letras podem vir em pares ou em blocos (20 números, depois 20 letras): são casados na
    ordem. Um grupo só vale se cada número tiver uma letra e os números vierem em ordem crescente; senão
    é descartado, para nunca gravar resposta deslocada. Pode faltar número: quem usa o gabarito confere.

    O cabeçalho é a linha logo acima das respostas. Se ela não diz o cargo ("PROVA TIPO 1"), leva junto a de
    cima. O turno que a folha escreve só no alto ("PROVAS DO DIA 20/03/2022 - Manhã") vai no fim do cabeçalho.
    """
    import pymupdf

    grupos = []
    numeros, letras = [], []
    turno = None  # o último escrito no alto das folhas
    pronto = False  # o cabeçalho já está completo: até as respostas, só vêm os nomes das matérias

    def fechar():
        n, l = _colunas(numeros, letras)
        if grupos and n and len(n) == len(l) and all(a < b for a, b in zip(n, n[1:])):
            grupos[-1][1].update(dict(zip(n, l)))
        numeros.clear()
        letras.clear()

    def abrir(cabecalho):
        grupos.append((cabecalho, {}, turno))

    for pagina in pymupdf.open(caminho):
        for linha in pagina.get_text().splitlines():
            t = linha.strip()
            if not t:
                continue
            pares = _NUMERO_E_LETRA.findall(t)
            if pares and not _NUMERO_E_LETRA.sub("", t).strip():
                for numero, letra in pares:
                    numeros.append(int(numero))
                    letras.append(_ler_letra(letra))
                continue
            pedacos = t.split()
            if all(_MARCA_DO_GABARITO.fullmatch(p) for p in pedacos):
                for p in pedacos:
                    if p.isdigit():
                        numeros.append(int(p))
                    else:
                        letras.append(_ler_letra(p))
            elif len(re.findall(r"[^\W\d_]", t)) >= 4:
                do_alto = re.search(r"gabarito|p[áa]gina|provas? aplicadas|^aplicad[ao]s? |^[(*]|\bfgv\b|edital", t, re.I)
                if do_alto or re.search(r"provas? do dia|aplicad[ao]s? (?:em|no dia)|^prova \w+ [-–] (?:manh[ãa]|tarde)$", t, re.I):
                    turno = turno_de(t) or (None if re.search(r"provas? (?:do dia|aplicad)", t, re.I) else turno)
                do_tipo = re.match(r"gabarito (?:definitivo |preliminar )?tipo 0?(\d)\b", t, re.I)
                if do_tipo and grupos and not grupos[-1][1] and not numeros and tipo_do_cabecalho(grupos[-1][0]) is None:
                    abrir(f"{grupos[-1][0]} - Tipo {do_tipo[1]}")  # o cargo na linha de cima; embaixo, as matérias
                    pronto = True
                if do_alto or (pronto and not numeros):
                    continue
                pronto = False
                vazio = grupos and not grupos[-1][1] and not numeros
                acima = grupos[-1][0] if vazio else ""
                fechar()
                t = re.sub(r"\s+", " ", t)
                sem_cargo = not _palavras(_TIPO_NO_CABECALHO.sub(" ", t))
                abrir(f"{acima} {t}" if sem_cargo and acima and tipo_do_cabecalho(acima) is None else t)
    fechar()
    return [(c if not d or turno_de(c) else f"{c} - {d.capitalize()}", r) for c, r, d in grupos if r]


def dia_do_gabarito(caminho):
    """O dia da prova escrito no gabarito ("PROVAS DO DIA 20/03/2022"; o que mais aparece), ou None."""
    import pymupdf

    with pymupdf.open(caminho) as documento:
        texto = " ".join(pagina.get_text() for pagina in documento)
    dias = Counter()
    escrito = r"(?:provas?\s+do\s+dia|(?:aplicad|realizad)[ao]s?\s+(?:em|no\s+dia))\s+(\d{1,2})\s?[/.]\s?(\d{1,2})\s?[/.]\s?(20\d\d)(?!\d)"
    for d, m, a in re.findall(escrito, texto, re.I):
        try:
            dias[date(int(a), int(m), int(d)).isoformat()] += 1
        except ValueError:
            pass
    return dias.most_common(1)[0][0] if dias else None


# Prova com o gabarito certo

_VAZIAS = {"de", "da", "do", "das", "dos", "e", "em", "a", "o", "para", "com", "turno", "tipo", "branca", "nivel",
           "cargo", "area", "especialidade", "prova", "objetiva", "nm", "ns", "nf"}  # fmt: skip


def _palavras(texto):
    from programa.regras.texto import chave

    limpo = re.sub(r"\bperfil\s+(\d+)", r"perfil\1", chave(texto))  # "Perfil 1" e "Perfil 2" são cargos diferentes
    return {p for p in re.findall(r"\w+", limpo) if p not in _VAZIAS and not p.isdigit() and len(p) > 1}


_TURNOS = {"manha", "tarde", "noite"}
_NIVEIS = {"analista", "tecnico", "auxiliar"}
_TIPO_NO_CABECALHO = re.compile(r"\b(?:tipo|prova|caderno)\s*0?(\d)\b|\s[-–]\s*(\d)\s*(?=[-–(]|$)|\s(\d)\s*(?=[-–]\s*turno)", re.I)


def tipo_do_cabecalho(cabecalho):
    achado = _TIPO_NO_CABECALHO.search(cabecalho)
    return int(achado[1] or achado[2] or achado[3]) if achado else None


def turno_de(texto):
    """"manha", "tarde" ou "noite", quando o texto só fala de um deles. "Turno Tarde" vale mais que o resto."""
    from programa.regras.texto import chave

    limpo = chave(texto or "").replace("_", " ")
    for escrito in (r"(?<![a-z])turno (?:da )?(manha|tarde|noite)(?![a-z])", r"(?<![a-z])(manha|tarde|noite)(?![a-z])"):
        achados = set(re.findall(escrito, limpo))
        if achados:
            return achados.pop() if len(achados) == 1 else None
    return None


def casar_gabarito(cargo, grupos, outros=(), turno=None, nivel=()):
    """As respostas do cabeçalho do tipo 1 que mais se parece com o cargo. None se não der para ter certeza.

    Primeiro pela semelhança das palavras (as em comum sobre todas). A palavra que aparece em muitos
    cabeçalhos vale menos: em "Analista Judiciário (Área Administrativa - Biblioteconomia)", quem decide é
    "Biblioteconomia", não "Administrativa". Se nenhum cabeçalho chega a 0,5, vale o cabeçalho abreviado cujas
    palavras (duas ou mais) estão todas no cargo, como "Auditoria e Fiscalização" para "Auditor Fiscal
    (Auditoria e Fiscalização)". Em qualquer caso, dois cabeçalhos empatados com respostas diferentes: sem certeza.

    `turno` (ou o que o cargo diz): quando o mesmo cabeçalho existe em dois turnos, só vale o do turno certo.
    "Técnico" e "Analista" são cargos diferentes, por mais que o resto seja igual. `nivel`: o que os outros
    nomes da mesma prova dizem, quando este não diz ("Área de Apoio - Tecnologia da Informação").

    `outros`: os nomes dos outros cadernos do concurso. O cabeçalho bem parecido com o nome de outro
    caderno (0,75 ou mais), e mais parecido com ele do que com este, é do outro: "Aluno Oficial PM" não
    serve para "Oficial da PM – Enfermeiro", mesmo com metade das palavras iguais, quando o concurso tem
    um caderno "Aluno Oficial PM". O cabeçalho de outro caderno não é escolhido, mas ainda conta no
    empate: se ele parece tanto quanto o escolhido, não há certeza. Se o mais parecido de todos é de
    outro caderno, a semelhança não decide e só o cabeçalho abreviado pode valer. O abreviado
    genérico, cujas palavras (fora o turno) estão todas no nome de outro caderno, não vale: "Médico -
    Turno Tarde" não serve para "Médico RQE - Cardiologista Pediátrico - TARDE" quando há os cadernos
    "Médico" e "Médico RQE Hematologista". O caderno com quase o mesmo nome deste (0,75 ou mais) é
    o mesmo cargo em outro turno ou aplicação, e não conta como "outro".
    """
    primeiros = [(c, r) for c, r in grupos if tipo_do_cabecalho(c) in (1, None)]
    if len(primeiros) == 1 and not _palavras(_TIPO_NO_CABECALHO.sub(" ", primeiros[0][0])) - _TURNOS:
        return primeiros[0][1]  # gabarito de um cargo só, sem nome no cabeçalho ("PROVA TIPO 1"), como no CFC
    turno = turno_de(cargo) or turno
    alvo = _palavras(cargo) - _TURNOS
    if not alvo:
        return None
    nivel = alvo & _NIVEIS or set(nivel)
    todos = [(_palavras(_TIPO_NO_CABECALHO.sub(" ", c)) - _TURNOS, turno_de(c), r) for c, r in primeiros]
    do_turno = [p for p, t, _ in todos if turno and t == turno]
    cabecalhos = [(p, r) for p, t, r in todos if p and not (turno and t and t != turno and p in do_turno)
                  and not (p & _NIVEIS and nivel and not p & nivel)]  # fmt: skip
    if not cabecalhos:
        return None
    em_quantos = Counter(p for palavras in {frozenset(p) for p, _ in cabecalhos} for p in palavras)

    def soma(palavras):
        return sum(1 / em_quantos.get(p, 2) for p in palavras)

    def igual(a, b):
        return len(a & b) / len(a | b)

    de_outros = [p for p in (_palavras(o) - _TURNOS for o in outros) if p and igual(p, alvo) < 0.75]

    def generico(palavras):
        return any(palavras <= o for o in de_outros)

    candidatos = []
    for palavras, respostas in cabecalhos:
        do_outro = max((igual(palavras, o) for o in de_outros), default=0)
        candidatos.append((palavras, respostas, do_outro >= 0.75 and do_outro > igual(palavras, alvo)))
    regras = ((lambda p: soma(alvo & p) / soma(alvo | p), 0.5, lambda p: True),
              (lambda p: igual(alvo, p), 0.5, lambda p: True),
              (lambda p: len(alvo & p) / len(p) if len(p) >= 2 else 0, 1.0, lambda p: not generico(p)))  # fmt: skip
    for nota, minimo, serve in regras:
        notas = sorted(((nota(p), r, de_outro) for p, r, de_outro in candidatos if serve(p)), key=lambda n: -n[0])
        if notas and notas[0][0] >= minimo and notas[0][2]:
            continue  # o mais parecido é de outro caderno: a semelhança não decide
        podem = [n for n in notas if not n[2]]
        if not podem:
            continue
        melhor = podem[0]
        if melhor[0] >= minimo:
            empate = [n for n in notas if n[0] >= melhor[0] - 1e-9 and n[1] != melhor[1]]
            return None if empate else melhor[1]
    return None


def _desta_aplicacao(prova, gabaritos):
    """Sem as datas da página, valem os dias escritos: o da prova vem logo depois de o caderno ser criado.

    O concurso reaplicado tem dois gabaritos do mesmo cargo, um para cada dia. O do outro dia não serve.
    """
    criado = prova.get("criado")
    if not criado or prova.get("data"):
        return gabaritos
    depois = [g["dia"] for g in gabaritos if g.get("dia") and g["dia"] >= criado]
    if not depois:
        return gabaritos
    ate = _somar_dias(min(depois), 30)  # os cargos do mesmo concurso podem ter dias diferentes
    return [g for g in gabaritos if not g.get("dia") or criado <= g["dia"] <= ate]


def escolher_gabarito(prova, gabaritos, ate=None):
    """Entre os gabaritos da página: o definitivo mais recente desta aplicação; sem ele, o preliminar.

    `prova["cargo"]` pode ser uma lista de nomes (o do PDF e o da página): em cada gabarito, vale o
    primeiro nome que acha o cargo. `prova["outros"]`: os nomes dos outros cadernos (ver casar_gabarito).
    `prova["turno"]`: o turno da prova; o arquivo de gabarito que diz ser do outro turno não serve.
    `prova` e cada gabarito trazem a data da publicação (ou None). Valem primeiro os gabaritos
    publicados a partir da data da prova. Se nenhum serve, os publicados até 90 dias antes: às vezes a
    banca põe o caderno de provas na página depois do gabarito. Mais antigo que isso é de outra
    aplicação (como no Exame do CFC, que tem várias por ano). `ate` é a data da próxima prova da mesma
    página: o gabarito publicado a partir dela já é da outra aplicação. Sem essas datas, ver _desta_aplicacao.
    """
    data = prova.get("data")
    turno = prova.get("turno")
    lidos = [g for g in gabaritos if g.get("lido") and not (ate and g.get("data") and g["data"] >= ate)]
    if turno and any(g.get("turno") == turno for g in lidos):
        lidos = [g for g in lidos if g.get("turno") in (None, turno)]
    lidos = _desta_aplicacao(prova, lidos)
    depois = [g for g in lidos if not data or not g.get("data") or g["data"] >= data]
    pouco_antes = [g for g in lidos if data and g.get("data") and _somar_dias(data, -90) <= g["data"] < data]
    for validos in (depois, pouco_antes):
        for tipo in ("definitivo", "preliminar"):
            deste = sorted((g for g in validos if g["tipo"] == tipo), key=lambda g: g.get("data") or "")
            if not deste:
                continue
            if data and deste[0].get("data"):
                primeiro = deste[0]["data"]
                deste = [g for g in deste if g["data"] <= _somar_dias(primeiro, 60)]  # retificações da mesma aplicação
            nomes = [prova["cargo"]] if isinstance(prova["cargo"], str) else [n for n in prova["cargo"] if n]
            nivel = _palavras(" ".join(nomes)) & _NIVEIS
            for g in reversed(deste):
                for nome in nomes:
                    respostas = casar_gabarito(nome, g["lido"], prova.get("outros", ()), turno, nivel)
                    if respostas and tipo == "preliminar":
                        definitivas = _definitivo_parecido(respostas, [g for g in gabaritos if g.get("lido") and g["tipo"] == "definitivo"])
                        if definitivas:
                            return "definitivo", definitivas
                    if respostas:
                        return tipo, respostas
    return None, None


def _definitivo_parecido(preliminares, definitivos):
    """As respostas definitivas da mesma prova, quando o gabarito definitivo escreve o cargo de outro jeito ("PENF" por
    "Profissional de Enfermagem") ou saiu depois da prova seguinte: são quase iguais às preliminares. Os outros cargos
    só têm iguais as questões comuns."""
    notas = []
    for g in definitivos:
        for _, respostas in g["lido"]:
            numeros = [n for n in preliminares if n in respostas]
            com_letra = [n for n in numeros if respostas[n] and preliminares[n]]
            if len(numeros) < 0.95 * len(preliminares) or len(respostas) > 1.05 * len(preliminares) or len(com_letra) < max(15, 0.7 * len(numeros)):
                continue
            notas.append((sum(preliminares[n] == respostas[n] for n in com_letra) / len(com_letra), g.get("data") or "", respostas))
    if not notas:
        return None
    melhor = max(n[0] for n in notas)
    iguais = [n for n in notas if n[0] == melhor]
    if melhor < 0.92 or any(n[2] != iguais[0][2] and n[1] == iguais[0][1] for n in iguais):
        return None  # nenhuma parecida, ou duas do mesmo dia que dizem coisas diferentes
    return max(iguais, key=lambda n: n[1])[2]


def _somar_dias(data, dias):
    return (date.fromisoformat(data) + timedelta(days=dias)).isoformat()


# Preparar: ler cada prova baixada uma vez e guardar o resultado ao lado dos PDFs

LEITOR = 15  # sobe quando a leitura muda, para as provas serem lidas de novo
ESCOLHA = 3  # sobe quando muda só a escolha do gabarito: as provas já lidas escolhem de novo, sem reler o PDF


def _ano(prova, gabarito_data, documento, slug):
    for data in (prova.get("data"), gabarito_data):
        if data:
            return int(data[:4])
    criado = re.match(r"D:(\d{4})", (documento.metadata or {}).get("creationDate") or "")
    if criado and 1990 < int(criado[1]) < 2100:
        return int(criado[1])
    digitos = re.search(r"(\d{2})(?!.*\d)", slug)
    return 2000 + int(digitos[1]) if digitos else None


def _guardar_png(pasta, conteudo):
    nome = hashlib.sha256(conteudo).hexdigest() + ".png"
    destino = pasta / nome
    if not destino.exists():
        parcial = destino.with_suffix(f".{os.getpid()}.parcial")  # outro processo pode gravar a mesma figura
        parcial.write_bytes(conteudo)
        parcial.replace(destino)
    return nome


def abrir_gabarito(pasta_fgv, gabarito):
    """O que o PDF do gabarito diz: as respostas de cada cargo, o dia da prova e o turno (se o arquivo é de um só)."""
    caminho = pasta_fgv / gabarito["arquivo"]
    nome = f"{re.sub(r'[-_.]', ' ', caminho.stem)} {gabarito.get('rotulo') or ''}"
    return {"lido": ler_gabarito(caminho), "dia": dia_do_gabarito(caminho), "turno": turno_de(nome)}


def _proxima(concurso, prova):
    """A data da próxima prova da mesma página, de outra aplicação."""
    data = prova.get("data")
    return min((p["data"] for p in concurso["provas"] if data and p.get("data") and p["data"] > data), default=None)


def _alvo(concurso, prova, cargo, documento):
    """O que escolher_gabarito precisa saber da prova."""
    criado = re.match(r"D:(\d{4})(\d{2})(\d{2})", (documento.metadata or {}).get("creationDate") or "")
    arquivo = re.sub(r"[-_.]", " ", Path(prova["arquivo"]).stem)
    turno = turno_de(prova["cargo"]) or turno_de(cargo) or turno_de(arquivo) or turno_de(documento[0].get_text())
    return {"cargo": [cargo, prova["cargo"]], "data": prova.get("data"), "turno": turno,
            "criado": "-".join(criado.groups()) if criado else None,
            "outros": [p.get("cargo") or "" for p in concurso["provas"] if p.get("arquivo") != prova["arquivo"]]}  # fmt: skip


def preparar_uma(pasta_fgv, concurso, prova, gabaritos):
    """Lê uma prova, acha o gabarito e grava lidas/<slug>/<arquivo>.json (figuras em lidas/imagens)."""
    import pymupdf

    imagens = pasta_fgv / "lidas" / "imagens"
    imagens.mkdir(parents=True, exist_ok=True)
    caminho = pasta_fgv / prova["arquivo"]
    documento = pymupdf.open(caminho)
    lida = ler_prova(caminho, recortar=lambda doc, figura: _guardar_png(imagens, pdf.recortar(documento, figura)))
    tipo, respostas = escolher_gabarito(_alvo(concurso, prova, lida["cargo_completo"], documento), gabaritos, _proxima(concurso, prova))
    datas = [g.get("data") for g in gabaritos if g.get("data") and g["tipo"] == tipo]
    saida = {
        "versao": LEITOR, "banca": BANCA, "escolha": ESCOLHA, "externa": f"fgv:{prova['arquivo']}", "arquivo": prova["arquivo"],
        "slug": concurso["slug"], "concurso": concurso.get("titulo", ""), "cargo_pagina": prova["cargo"],
        "orgao_pdf": lida["orgao"], "cargo_pdf": lida["cargo"], "com_texto": lida["com_texto"],
        "ano": _ano(prova, min(datas) if datas else None, documento, concurso["slug"]),
        "gabarito": {"tipo": tipo, "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None,
        "questoes": lida["questoes"],
        "textos": {str(k): {"conteudo": c, "imagens": i} for k, (c, i) in lida["textos"].items()},
    }  # fmt: skip
    _gravar(_destino_da_lida(pasta_fgv, prova["arquivo"]), saida)
    return {"questoes": len(lida["questoes"]), "com_gabarito": bool(respostas), "com_texto": lida["com_texto"]}


def _gravar(destino, lida):
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".parcial")
    parcial.write_text(json.dumps(lida, ensure_ascii=False), encoding="utf8")
    parcial.replace(destino)


def escolher_de_novo(pasta_fgv, concurso, prova, gabaritos):
    """A prova já lida escolhe o gabarito outra vez, com as regras de agora. O resto da leitura não muda."""
    import pymupdf

    destino = _destino_da_lida(pasta_fgv, prova["arquivo"])
    lida = json.loads(destino.read_text(encoding="utf8"))
    with pymupdf.open(pasta_fgv / prova["arquivo"]) as documento:
        alvo = _alvo(concurso, prova, lida["cargo_pdf"], documento)
    tipo, respostas = escolher_gabarito(alvo, gabaritos, _proxima(concurso, prova))
    lida["gabarito"] = {"tipo": tipo, "respostas": {str(n): r for n, r in respostas.items()}} if respostas else None
    lida = {"versao": lida["versao"], "banca": lida["banca"], "escolha": ESCOLHA, **{k: v for k, v in lida.items() if k != "escolha"}}
    _gravar(destino, lida)
    return {"questoes": len(lida["questoes"]), "com_gabarito": bool(lida["gabarito"]), "com_texto": lida["com_texto"]}


def _destino_da_lida(pasta_fgv, arquivo):
    relativo = Path(arquivo).relative_to("pdf")
    return pasta_fgv / "lidas" / relativo.with_suffix(".json")


def _ja_lida(pasta_fgv, arquivo):
    """(lida por esta versão do leitor, com o gabarito escolhido pelas regras de agora)."""
    destino = _destino_da_lida(pasta_fgv, arquivo)
    if not destino.is_file():
        return False, False
    try:
        with destino.open(encoding="utf8") as f:
            comeco = json.loads(f.read(200).split(', "externa"')[0] + "}")
    except ValueError:
        return False, False
    return comeco.get("versao") == LEITOR, comeco.get("escolha") == ESCOLHA


def _trabalho(argumentos):
    pasta_fgv, concurso, prova, gabaritos, so_o_gabarito = argumentos
    try:
        fazer = escolher_de_novo if so_o_gabarito else preparar_uma
        return prova["arquivo"], fazer(pasta_fgv, concurso, prova, gabaritos), None
    except Exception as erro:  # um PDF estragado não para as outras provas
        return prova["arquivo"], None, f"{type(erro).__name__}: {erro}"


def preparar(pasta, avisar=print, processos=4):
    """Lê todas as provas baixadas que ainda não foram lidas por esta versão do leitor."""
    from concurrent.futures import ProcessPoolExecutor

    pasta_fgv = Path(pasta) / "fgv"
    trabalhos = []
    for ficha in sorted((pasta_fgv / "concursos").glob("*.json")):
        concurso = json.loads(ficha.read_text(encoding="utf8"))
        if not bancas.e_concurso(concurso.get("titulo")):
            continue
        pendentes = []
        for p in concurso["provas"]:
            lida, escolhida = _ja_lida(pasta_fgv, p["arquivo"]) if p.get("baixado") else (True, True)
            if not (lida and escolhida):
                pendentes.append((p, lida))
        if not pendentes:
            continue
        gabaritos = []
        for g in concurso["gabaritos"]:
            if g.get("baixado"):
                try:
                    gabaritos.append({**g, **abrir_gabarito(pasta_fgv, g)})
                except Exception:  # gabarito ilegível: as provas ficam sem ele
                    pass
        trabalhos += [(pasta_fgv, concurso, p, gabaritos, lida) for p, lida in pendentes]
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
