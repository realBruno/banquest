"""Devolve ao PDF a tabela de letras que ele perdeu.

Alguns PDFs não dizem que letra é cada desenho da fonte: só dizem o número do desenho. A leitura traz então o número no lugar da
letra ("não" sai "QmR"), ou não traz nada, e o pedaço da frase some da questão. As fontes mais usadas (Times New Roman, Arial,
Courier New) guardam os desenhos sempre na mesma ordem, a dos primeiros computadores Mac: a letra está 29 lugares adiante do número,
e as acentuadas vêm em seguida. Com isso dá para refazer a tabela.

A tabela é posta no próprio documento aberto, na memória, e o arquivo não muda. Quem lê a página depois disso (o leitor, a
conferência, o recorte) já lê as letras certas.

Só ganha a tabela a fonte em que nada se lê do jeito que veio e muito se lê depois.
"""

import re

import pymupdf

_LETRAS = {n: chr(n + 29) for n in range(3, 98)}
_LETRAS |= dict(zip(range(98, 130), "ÄÅÇÉÑÖÜáàâäãåçéèêëíìîïñóòôöõúùûü"))
_LETRAS |= {131: "°", 134: "§", 135: "•", 147: "±", 148: "≤", 149: "≥", 151: "µ", 157: "ª", 158: "º", 169: "«", 170: "»", 171: "…", 172: "À", 173: "Ã",
            174: "Õ", 177: "–", 178: "—", 179: "“", 180: "”", 181: "‘", 182: "’", 183: "÷", 191: "fi", 192: "fl", 198: "Â", 199: "Ê", 200: "Á", 203: "Í",
            207: "Ó", 208: "Ô", 210: "Ú", 237: "–", 302: "α", 304: "ε", 525: "Ω", 534: "γ", 539: "κ", 541: "μ", 542: "ν", 545: "ρ", 652: "π"}  # fmt: skip
# As fontes das impressoras antigas ("/G44" é o desenho 0x44) têm outra ordem no fim da lista.
_LETRAS_DE_IMPRESSORA = {n: c for n, c in _LETRAS.items() if n < 130} | {160: "Ã", 161: "Õ", 164: "–", 173: "À", 179: "“", 180: "”", 181: "‘", 182: "’", 183: "Á", 186: "Í"}
# O espaço e os sinais + , – . < = >. Uma fonte de impressora que só tem "–" e "=" não forma palavra. Os algarismos ficam de fora: a fonte
# que só tem o "2" é a da linha pontilhada das lacunas.
_SINAIS = frozenset({3, 14, 15, 16, 17, 31, 32, 33})
_COMUNS = frozenset("""com como da das de dele dela deu do dos ele ela eles elas em entre essa esse esta este foi isso já mais mas me mesmo muito na nas não nem no nos
nossa nós os ou para pela pelas pelo pelos por porque quando que se sem ser seu seus sobre sua suas são também uma uns às ao aos até as um""".split())
_DE_COSTUME = re.compile(r"Times ?New ?Roman|Arial|Courier ?New", re.I)  # as que têm essa ordem com certeza
_DE_SIMBOLOS = re.compile(r"wingdings|webdings|symbol|dingbats|MT ?Extra|cambria ?math", re.I)
_RESERVA = 0xF0000  # letras que ninguém usa: marcam, na leitura de prova, de que fonte e de que desenho é cada uma
_POR_FONTE = 1024


def _comuns(texto):
    return {p for p in re.findall(r"[^\W\d_]{2,}", texto) if p.lower() in _COMUNS and (p.islower() or p[1:].islower())}


def _ja_se_le(texto, lido):
    """Há palavras comuns do jeito que veio. Uma ou outra, no meio de muitas que só aparecem depois, é coincidência."""
    return len(_comuns(texto)) > len(_comuns(lido)) / 5


def trocada(texto, lido, certeza=False):
    """Se `texto`, tudo o que uma fonte escreve com o número do desenho, só se lê como `lido`. `certeza`: a fonte é das que têm esta ordem, ou
    outra do documento está assim, e basta pouco texto."""
    if not lido.strip() or _ja_se_le(texto, lido):
        return False
    # Noutros PDFs os desenhos foram numerados na ordem em que aparecem ('!"#$'), e aqui sairiam letras sem sentido.
    if len(re.findall(r"\w|[\s.,;:()?!/\"'“”‘’–ªº°%=+[\]-]", lido)) < 0.95 * len(lido):
        return False
    palavras = re.findall(r"[^\W\d_]{2,}", lido)
    certas = [p for p in palavras if p[1:].islower() or p.isupper()]
    if len(certas) < 0.9 * len(palavras):
        return False
    if certeza and re.fullmatch(r"[\d\s.,;:()/–-]+", lido) and re.search(r"\d", lido):
        return True  # só os números das questões, em negrito: "07."
    comuns = _comuns(lido)
    if len(comuns) >= 3:
        return sum(p in comuns for p in palavras) >= 0.12 * len(palavras)
    # Pouco texto: tem de sobrar palavra de verdade, com as vogais no lugar.
    letras = "".join(p for p in palavras if len(p) >= 4 and p in certas).lower()
    return certeza and bool(letras) and 0.35 <= len(re.findall(r"[aeiouáàâãéêíóôõú]", letras)) / len(letras) <= 0.6


def _candidatas(documento):
    """{xref da fonte: (nome, {código na página: número do desenho} ou None se são iguais, tabela de letras)} das fontes que não dizem as letras."""
    saida, vistas = {}, set()
    for i in range(len(documento)):
        for xref, _, tipo, nome, *_ in documento.get_page_fonts(i, full=True):
            if xref in vistas or not xref:
                continue
            vistas.add(xref)
            if _DE_SIMBOLOS.search(nome) or documento.xref_get_key(xref, "ToUnicode")[0] != "null":
                continue
            como, qual = documento.xref_get_key(xref, "Encoding")
            if tipo == "Type0" and qual == "/Identity-H":
                saida[xref] = nome, None, _LETRAS
            elif tipo in ("Type1", "Type3", "TrueType") and como in ("xref", "dict"):
                diferencas = documento.xref_get_key(int(qual.split()[0]), "Differences")[1] if como == "xref" else (re.findall(r"/Differences\s*\[([^\]]*)\]", qual) or [""])[0]
                numeros, codigo = {}, 0
                for parte in re.findall(r"/[^\s/\[\]]+|\d+", diferencas):
                    if parte[0] != "/":
                        codigo = int(parte)
                        continue
                    if not (m := re.fullmatch(r"/G([0-9A-F]{2})", parte)):
                        numeros = {}
                        break
                    numeros[codigo] = int(m[1], 16)
                    codigo += 1
                if numeros:
                    saida[xref] = nome, numeros, _LETRAS_DE_IMPRESSORA
    return saida


def _tabela(pares, bytes_):
    """O texto da tabela ("ToUnicode") de uma fonte. `pares`: {código na página: letra}."""
    linhas = [f"<{c:0{2 * bytes_}X}> <{letra.encode('utf-16-be').hex().upper()}>" for c, letra in sorted(pares.items())]
    blocos = [f"{len(parte)} beginbfchar\n" + "\n".join(parte) + "\nendbfchar" for parte in (linhas[k : k + 100] for k in range(0, len(linhas), 100))]
    return ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CMapName /Letras def\n/CMapType 2 def\n1 begincodespacerange\n"
            f"<{'00' * bytes_}> <{'FF' * bytes_}>\nendcodespacerange\n" + "\n".join(blocos) + "\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n")  # fmt: skip


def _com_tabelas(documento, tabelas):
    """O mesmo documento, aberto de novo, com estas tabelas. `tabelas`: {xref da fonte: ({código: letra}, bytes por código)}. A fonte
    desenhada no próprio PDF ganha também uma altura comum: a que só tem o "–" diz ser da altura dele, e a linha mudava de lugar."""
    novo = pymupdf.open(stream=documento.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE), filetype="pdf")
    for fonte, (pares, bytes_) in tabelas.items():
        xref = novo.get_new_xref()
        novo.update_object(xref, "<<>>")
        novo.update_stream(xref, _tabela(pares, bytes_).encode("ascii"))
        novo.xref_set_key(fonte, "ToUnicode", f"{xref} 0 R")
        caixa, medida = (re.findall(r"-?[\d.]+", novo.xref_get_key(fonte, chave)[1]) for chave in ("FontBBox", "FontMatrix"))
        if len(caixa) == 4 and len(medida) == 6 and float(medida[3]) > 0:
            novo.xref_set_key(fonte, "FontBBox", f"[{caixa[0]} {-0.2 / float(medida[3]):.0f} {caixa[2]} {0.9 / float(medida[3]):.0f}]")
    return pymupdf.open(stream=novo.tobytes(), filetype="pdf")


def _o_que_escrevem(documento, candidatas):
    """{xref: os números dos desenhos que a fonte escreve, na ordem da página, com None no fim da linha}"""
    ordem = list(candidatas)[: (0x10FFFF - _RESERVA) // _POR_FONTE]
    marcas = {}
    for k, xref in enumerate(ordem):
        _, numeros, _ = candidatas[xref]
        comeco = _RESERVA + k * _POR_FONTE
        # 0xFFFE e 0xFFFF de cada plano não são letras.
        pares = {c: chr(comeco + n) for c, n in (numeros or {n: n for n in range(1, _POR_FONTE)}).items() if (comeco + n) & 0xFFFE != 0xFFFE}
        marcas[xref] = pares, 2 if numeros is None else 1
    saida = {xref: [] for xref in ordem}
    for pagina in _com_tabelas(documento, marcas):
        for linha in (l for b in pagina.get_text("rawdict")["blocks"] for l in b.get("lines", ())):
            daqui, fim = {}, None
            for span in linha["spans"]:
                for c in span["chars"]:
                    k, n = divmod(ord(c["c"]) - _RESERVA, _POR_FONTE)
                    if 0 <= k < len(ordem):
                        numeros = daqui.setdefault(ordem[k], [])
                        if fim is not None and c["bbox"][0] - fim > 0.12 * span["size"]:
                            numeros.append(None)  # o espaço que só existe na distância entre as palavras
                        numeros.append(n)
                        fim = c["bbox"][2]
            for xref, numeros in daqui.items():
                saida[xref] += [*numeros, None]
    return saida


def _larga_como_o_igual(documento, xref):
    """A fonte só tem o 32, que tanto pode ser o espaço quanto o "=": o "=" tem mais do dobro da largura do espaço."""
    larguras = re.findall(r"[\d.]+", documento.xref_get_key(xref, "Widths")[1])
    medida = re.findall(r"[\d.]+", documento.xref_get_key(xref, "FontMatrix")[1])
    return len(larguras) == 1 and 0.5 < float(larguras[0]) * (float(medida[0]) if medida else 0.001) < 0.65


def consertar(documento):
    """O documento com a tabela das fontes que a perderam, ou ele mesmo, quando não há nenhuma."""
    if not documento.is_pdf or not (candidatas := _candidatas(documento)):
        return documento
    escritos = _o_que_escrevem(documento, candidatas)
    # As fontes de costume e as da mesma impressora são julgadas juntas; as outras, uma por uma.
    grupos = {}
    for xref in escritos:
        nome, numeros, _ = candidatas[xref]
        grupos.setdefault("impressora" if numeros else "de costume" if _DE_COSTUME.search(nome) else xref, []).append(xref)
    certas = set()
    for grupo, xrefs in sorted(grupos.items(), key=lambda g: g[0] != "de costume"):
        numeros, letras = [n for xref in xrefs for n in escritos[xref]], candidatas[xrefs[0]][2]
        texto, lido = "".join(" " if n is None else chr(n) for n in numeros), "".join(" " if n is None else letras.get(n, "\ufffd") for n in numeros)
        if trocada(texto, lido, grupo == "de costume" or bool(certas)):
            certas.update(xrefs)
    # As fontes de impressora só de sinais: o "–" é o número 16, que não é letra nenhuma, e sem a tabela some da frase.
    usados = {xref: set(filter(None, escritos[xref])) for xref in grupos.get("impressora", ())}
    if all(min(u, default=3) >= 3 for u in usados.values()) and any(
        u <= _SINAIS and u & {14, 15, 16, 17} or u == {32} and _larga_como_o_igual(documento, xref) for xref, u in usados.items()):  # fmt: skip
        certas.update(xref for xref, u in usados.items() if u <= _SINAIS | {120} and u - {3})
    if not certas:
        return documento
    tabelas = {}
    for xref in certas:
        _, numeros, letras = candidatas[xref]
        # Numa fonte só de sinais, que é a de símbolos, o 16 é o travessão, e não o hífen; e o 120, o ponto das listas, e não o "ñ".
        if usados.get(xref, {0}) <= _SINAIS | {120}:
            letras = letras | {16: "–", 120: "•"}
        codigos = numeros or {n: n for n in {*letras, *filter(None, escritos[xref])}}
        tabelas[xref] = {c: letras.get(n, "\ufffd") for c, n in codigos.items()}, 2 if numeros is None else 1
    return _com_tabelas(documento, tabelas)
