"""Marcas de negrito (**), itálico (*) e sublinhado (__) que perderam o par.

A tela mostra as marcas linha por linha. Quando o leitor do PDF tira a letra da alternativa ou o número da questão, que
estavam em negrito, a marca que abria vai junto e sobra a que fechava: "estão inclusos** no projeto". Quando o negrito passa
de uma linha para outra, cada linha fica com metade. E dois itálicos encostados viram um "**" que não é negrito nenhum.

Aqui cada linha com marca sobrando ganha o par que falta, ou perde a que não marca nada. Só muda o que dá certo: as letras
continuam as mesmas, e nenhuma marca sobra na tela. O que parece conta, programa ou nota de rodapé fica como está.
"""

import re

_NEGRITO = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
_SUBLINHADO = re.compile(r"(?<!_)__(?=[^\s_])(.+?)(?<=[^\s_])__(?!_)")
_ITALICO = re.compile(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])")
_MARCA = re.compile(r"\*+|_{2,}")
_NAO_E_MARCA = re.compile(
    r"/\*|\*/|\d\s*\*{1,2}\s*[\d(]|\)\s*\*{1,2}\s*[\w(]|[\w)]\*{1,2}\(|\*=|\*\s*=|[=+]\s*\*|\*\.\w|\b[A-Z]{1,2}\d+\*|\*[A-Z]{1,2}\d+|(?:^|\s)\*\s|\s\*\d|[\\^]|\$[^\d\s]|:="
    r"|\b(?:int|void|echo|printf?|def|return|char|select|float|double)\b[ (]|__\w+__\s*\(|(?:^|[\s(\[])_{2,}(?=$|[\s)\].,;:])|_{3,}"
)  # fmt: skip

# A palavra em destaque que o enunciado gruda na vizinha: "é **CORRETO**afirmar", "o item**INCORRETO**para".
_DESTAQUE = re.compile(
    r"(\*\*|__)(?:(?:IN)?CORRET(?:[AO]S?|AMENTE)|ERRAD[AO]S?|FALS[AO]S?|VERDADEIR[AO]S?|EXCETO)\1"
)


def sobras(linha):
    """O que a tela mostraria da linha, com as marcas que não têm par (ver `trecho` em telas/js/base.js)."""
    achados = [m for m in (e.search(linha) for e in (_NEGRITO, _SUBLINHADO, _ITALICO)) if m]
    if not achados:
        return linha
    m = min(achados, key=lambda m: m.start())
    return linha[: m.start()] + sobras(m[1]) + sobras(linha[m.end() :])


def soltas(linha, desde=0):
    """[(começo, fim)] dos asteriscos que a tela mostraria: os que não têm par."""
    achados = [m for m in (e.search(linha) for e in (_NEGRITO, _SUBLINHADO, _ITALICO)) if m]
    if not achados:
        return [(desde + m.start(), desde + m.end()) for m in re.finditer(r"\*+", linha)]
    m = min(achados, key=lambda m: m.start())
    return soltas(linha[: m.start()], desde) + soltas(m[1], desde + m.start(1)) + soltas(linha[m.end() :], desde + m.end())


def _tem_sobra(linha):
    return bool(re.search(r"\*|(?<!_)__(?!_)", sobras(linha)))


def _letras(linha):
    return re.sub(r"[*_\s]", "", linha)


def _pedacos(linha):
    """[(texto, marcas que vêm depois dele)], ou None quando há um grupo de asteriscos que não é marca."""
    saida, fim = [], 0
    for m in _MARCA.finditer(linha):
        if len(m[0]) > (3 if m[0][0] == "*" else 2):
            return None
        saida.append([linha[fim : m.start()], m[0]])
        fim = m.end()
    return [*saida, [linha[fim:], ""]]


def _leituras(linha):
    """Os jeitos de ler as marcas da linha, do mais provável para o menos, cada um com todos os pares completos."""
    pedacos = _pedacos(linha)
    if not pedacos:
        return
    quantas = lambda ps, q: sum(q in m for _, m in ps if m and (q != "*" or m != "**")) if q != "**" else sum("**" in m for _, m in ps)  # noqa: E731
    if quantas(pedacos, "*") % 2 or quantas(pedacos, "__") % 2 and quantas(pedacos, "**") % 2:
        return  # um asterisco só, sem par: quase sempre é chamada de nota
    if quantas(pedacos, "**") % 2 == 0 and quantas(pedacos, "__") % 2 == 0:
        yield pedacos, None
        return
    if quantas(pedacos, "__") % 2:
        yield pedacos, "__"
        return
    for k, (texto, marca) in enumerate(pedacos):
        if marca in ("**", "***"):
            dentro = quantas(pedacos[:k], "*") % 2
            depois = pedacos[k + 1][0]
            colada = (texto[-1:].strip() or not texto) and (depois[:1].strip() or not depois)
            if marca == "***" or dentro and colada:  # "*Cola**r*": dois itálicos encostados
                yield [[t, m if n != k else m[2:]] for n, (t, m) in enumerate(pedacos)], None
    yield pedacos, "**"


def _refazer(pedacos, falta):
    """Liga e desliga cada marca, trecho por trecho, completa o par que falta e escreve de novo."""
    ligado, trechos = {"**": False, "*": False, "__": False}, []
    for texto, marca in pedacos:
        if texto:
            trechos.append([texto, dict(ligado)])
        for qual in {"**": ("**",), "*": ("*",), "__": ("__",), "***": ("**", "*")}.get(marca, ()):
            ligado[qual] = not ligado[qual]
    if falta:
        # A primeira (ou a última) marca é que ficou sem par: a que fecha vem colada no texto de antes, e a que abre, no de depois.
        onde = [(t, pedacos[k + 1][0]) for k, (t, m) in enumerate(pedacos) if m and falta in m]
        if onde[0][0][-1:].strip() and not onde[0][1][:1].isalnum():
            for t in trechos:
                t[1][falta] = not t[1][falta]
        elif not (onde[-1][1][:1].strip() and not onde[-1][0][-1:].isalnum()):
            return None
    for k, (texto, como) in enumerate(trechos):
        vizinho = lambda d: trechos[k + d][0][-1 if d < 0 else 0] if 0 <= k + d < len(trechos) else " "  # noqa: B023, E731
        if not re.search(r"\w", texto):  # negrito só do ponto ou da vírgula
            igual = trechos[k - 1][1] if k else {}
            for q in como:
                como[q] = como[q] and bool(igual.get(q))
        elif como["*"] and (vizinho(-1).isalnum() and texto[0].isalnum() or vizinho(1).isalnum() and texto[-1].isalnum()):
            if not (k and trechos[k - 1][1]["*"] or k + 1 < len(trechos) and trechos[k + 1][1]["*"]):
                como["*"] = False  # um pedaço de palavra em itálico: a tela mostraria os asteriscos
        elif not como["*"] and k and k + 1 < len(trechos) and trechos[k - 1][1]["*"] and trechos[k + 1][1]["*"] and vizinho(-1).strip() and vizinho(1).strip():
            como["*"] = como["**"] or como["__"]  # negrito encostado no itálico dos dois lados: está dentro dele
    return _escrever(trechos)


def _escrever(trechos):
    """As marcas em volta dos trechos, sem espaço do lado de dentro delas."""
    juntos = []
    for texto, como in trechos:
        chave = tuple(q for q in ("*", "__", "**") if como[q])
        if not texto.strip():
            chave = juntos[-1][1] if juntos else ()
        if juntos and juntos[-1][1] == chave:
            juntos[-1][0] += texto
        else:
            juntos.append([texto, chave])
    saida, abertas = "", []
    for texto, chave in juntos:
        antes = re.match(r"\s*", texto)[0]
        depois = re.search(r"\s*$", texto)[0] if texto.strip() else ""
        miolo = texto[len(antes) : len(texto) - len(depois)]
        # Fecha o que não continua e abre o que falta.
        while abertas and not all(a in chave for a in abertas):
            saida = _fechar(saida, abertas.pop())
        saida += antes
        for q in chave:
            if q not in abertas:
                saida += q
                abertas.append(q)
        saida += miolo + depois
    while abertas:
        saida = _fechar(saida, abertas.pop())
    return saida


def _fechar(saida, marca):
    sem = saida.rstrip()
    return sem + marca + saida[len(sem) :]


def arrumar_linha(linha):
    if ("*" not in linha and "__" not in linha) or not _tem_sobra(linha) or _NAO_E_MARCA.search(linha):
        return linha
    # "de ** modulação": o negrito do número da questão que a leitura fechou no meio da frase.
    soltas = [m.start() for m in re.finditer(r"(?<=[a-zà-ú,]) \*\* (?=[a-zà-ú])", linha)]
    if len(soltas) == 1 and linha.count("**") % 2:
        nova = linha[: soltas[0]] + linha[soltas[0] + 3 :]
        return linha if _tem_sobra(nova) else nova
    for pedacos, falta in _leituras(linha):
        nova = _refazer(pedacos, falta)
        if nova and _letras(nova) == _letras(linha) and not _tem_sobra(nova):
            return nova
    return linha


def _desgrudar(linha):
    """Põe o espaço que falta em volta de "**CORRETO**" e das outras palavras que pedem a resposta."""

    def trocar(m):
        if linha.count(m[1], 0, m.start()) % 2:
            return m[0]  # a marca da esquerda fecha outro trecho: a palavra está fora do destaque
        antes = " " if re.search(r"[a-zà-ú]$", linha[: m.start()]) else ""
        depois = " " if re.match(r"[a-zà-ú]{2}|[aeoéà]\b", linha[m.end() :]) else ""
        return antes + m[0] + depois

    return _DESTAQUE.sub(trocar, linha)


def _fecha_e_abre(linha):
    """"**__incorreta__****.**": o negrito que fecha e abre no mesmo lugar é um só."""
    nova = linha.replace("****", "")
    return nova if nova and "***" not in nova and nova.count("**") % 2 == 0 and nova.count("*") % 2 == 0 and _letras(nova) else linha


def _lacuna_no_comeco(linha):
    """"_____** formulou uma hierarquia": o negrito do número da questão, que fechou depois da lacuna."""
    nova = re.sub(r"^(_{3,})\*\*(?=\s)", r"\1", linha)
    return nova if linha.count("**") % 2 else linha


def _sinais_da_fonte(texto):
    """Sinais que só existem na fonte do PDF: a lacuna "...I..." dos programas da FCC, a seta e a barra."""
    texto = re.sub("\uf04b\\s*([IVX]{1,4})\\s*\uf04b", r"...\1...", texto)
    return texto.replace("\uf04b", "...").replace("\uf0e0", "→").replace("\uf8e6", "|")


def arrumar(texto):
    texto = _sinais_da_fonte(texto) if texto else texto
    if not texto or ("*" not in texto and "__" not in texto) or _NAO_E_MARCA.search(texto) and re.search(r"[{};]\s*(\n|$)|\bselect\b", texto, re.I):
        return texto
    linhas = [_lacuna_no_comeco(linha) for linha in texto.split("\n")]
    return "\n".join(_desgrudar(arrumar_linha(_fecha_e_abre(linha) if "****" in linha else linha)) for linha in linhas)
