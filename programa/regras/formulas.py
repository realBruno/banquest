"""Fórmulas que a leitura do PDF desmontou.

Uma fração impressa são três coisas soltas na página: o de cima (sublinhado), o risco e o de baixo. Na leitura, viram
"é igual a . __3__ 2": o ponto fica sozinho, no lugar em que a fórmula estava, e os números dela vão parar noutra linha. O mesmo
acontece com o botão desenhado no meio da frase: "clicar o botão , será exibido".

Quem lê assim não entende a questão. O programa mostra então a imagem dela, como está na prova impressa.
"""

import re

_ANTES = r"(?:igual\s+a|iguais\s+a|dad[ao]s?\s+por|express[ao]s?\s+por|é|são|será|seria|a|de|por|em|que|e|como|botão|botões|ícones?|ferramentas?|opção|menus?|teclas?|símbolos?|comandos?|guia|no|na|do|da|os|as|para|entre|onde|pel[ao]|valor|express[ãa]o|equa[çc][ãa]o|f[óo]rmula|fun[çc][ãa]o|matriz|clicar|clique|pressionar|teclar|\()"
# O ponto ou a vírgula sozinhos, depois de uma palavra que pede mais: "será igual a ." ou "onde e representam".
_SOZINHO = re.compile(rf"(?:(?<=\s)|^){_ANTES}\s+[*_]*[.,;][*_]*(?=\s|$)|(?<=\s), ,(?=\s)|[^\W\d_]\s+,\s+,(?=\s)", re.I)
# O de cima de uma fração: um número ou uma letra sublinhados, sem palavra nenhuma.
_DE_CIMA = re.compile(r"(?<![\w_*])[*]?__[*]?(?:\d{1,5}|[a-zA-Zπθαβγλμσ]|\d{1,3}\s?[a-zπ]|[a-z]\s?[+−–-]\s?\d{1,3}|\d{1,3}\s?[+−–-]\s?\d{1,3})[*]?__[*]?(?![\w_])")
_FIGURA = re.compile(r"\s*\[figura \d+\]\s*")
_RETICENCIAS = re.compile(r"\.\s\.\s\.|\(\s*\)|_{3,}")


# "é superior a 3.000 m ." e "p = ¹ . 2": o expoente ou o número de baixo saiu dali, bem no fim da frase.
_FIM_SOLTO = re.compile(r"[^.\s]\s+\.\s+\.\s*$|(?:\d|[¹²³⁰⁴-⁹)]|\b[a-zA-Z]{1,2}\d?)\s+\.\s*(?:\d{1,3}\s*)?$")
_SO_SUBLINHADO = re.compile(r"^[*]*__[*]*[^_\s]{1,3}(?:\s[^_\s]{1,3}){0,3}[*]*__[*]*$", re.M)
_SO_UM_SINAL = re.compile(r"^[*_]*[\w=+−–∑∫√()]{1,2}[*_]*$", re.M)


# Os pedaços dos colchetes, chaves e parênteses altos: uma matriz, um sistema ou uma fração grande, que em linhas de texto não se leem.
_PEDACO_ALTO = re.compile(r"[⎛-⎭]")


# A tabela que virou uma linha só: "clientes 43.000 65.000 estoques 82.000 59.000 imobilizado 98.000 70.000...".
_VALOR = r"[(+−–-]?(?:R\$\s?)?\d(?:[\d.,]*\d)?%?\)?"
_ACHATADA = re.compile(rf"(?:[^\W\d_][^\W\d_()/$.]*(?: [^\W\d_][\w()/$-]*){{0,6}}(?: {_VALOR}){{1,8}} ){{4,}}")


# "𝑛𝑛1 < 𝑛𝑛2", "o triângulo 𝐴𝐴𝐴𝐴𝐴𝐴" (ABC, na prova): o PDF diz a mesma letra duas vezes, e às vezes a letra errada. Os algarismos não contam.
_DOBRADA = re.compile("([\U0001D400-\U0001D7CB])\\1")


# "3 4 ⁄": a barra da fração ficou sem os números dela.
_BARRA_SOLTA = re.compile(r"(?:^|\s)⁄(?=[\s.,;]|$)")
# "1 5", "3π 4": o de cima e o de baixo de uma fração, sem a barra.
_SEM_BARRA = re.compile(r"[\W_]*\d{1,3}[a-zπ]?\s+\d{1,2}[a-zπ]?[\W_]*")


def fracoes_desfeitas(alternativas):
    """As alternativas são frações, e perderam a barra: "1 5", "2 3" no lugar de "1/5" e "2/3"."""
    return sum(_SEM_BARRA.fullmatch(a) is not None for a in alternativas) >= 2


# As duas colunas de "associe": "1. Planta de ( ) Planta com a função de situar situação (2) Planta de ( ) ...".
_DE_ASSOCIAR = re.compile(r"(?m)^[*_ ]*\(?\s?(\d{1,2}|[IVX]{1,4}|[A-Fa-f])\s?[.)–-](?!\s*[*_]*\()|((?<![\w*])\(\s{0,6}\))")
_ROMANOS = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7}


def colunas_misturadas(texto):
    """Onde começam, no texto, as duas colunas de "associe" que saíram uma no meio da outra, ou None. A linha que tem o par inteiro
    ("1. Escócia ( ) Espanha") se lê bem."""
    ultimo, houve, comeco, mistura = None, False, None, False
    for m in _DE_ASSOCIAR.finditer(texto or ""):
        if m[2]:
            houve = ultimo is not None
            continue
        valor = int(m[1]) if m[1].isdigit() else _ROMANOS.get(m[1]) or (ord(m[1].lower()) - 96 if len(m[1]) == 1 else 99)
        if ultimo is None and valor == 1 or ultimo is not None and valor == ultimo + 1:
            comeco, mistura = m.start() if comeco is None else comeco, mistura or houve
            ultimo, houve = valor, False
    lugares = [m.start() for m in re.finditer(r"(?<![\w*])\(\s{0,6}\)", texto or "")]
    if not mistura or len(lugares) < 3 or "[figura" in texto[comeco : lugares[-1]]:
        return None
    comeco, fim = min(comeco, texto.rfind("\n", 0, lugares[0]) + 1), lugares[-1] + 2
    linhas = texto[comeco:fim].split("\n")
    if all(re.match(r"[*_ ]*\(?\s?(?:\d{1,2}|[IVX]{1,4}|[A-Fa-f])\s?[.)–-].*\(\s{0,6}\)?", l) for l in linhas):
        return None
    titulo = re.search(r"(?i)(?:^|\n)[*_ ]*(?:coluna|grupo|bloco) \S{1,3}[*_: ]*\n?[*_ ]*(?:coluna|grupo|bloco) \S{1,3}[*_: ]*\n$", texto[:comeco])
    return titulo.start() if titulo else comeco


def tabela_achatada(texto):
    """Onde começa, na linha, a tabela que perdeu as colunas, ou None."""
    texto = re.sub(r"[*_]", "", texto or "")
    achada = next((m for m in _ACHATADA.finditer(texto) if len(re.findall(_VALOR, m[0])) >= 8), None)
    return achada.start() if achada else None


def desmontada(*textos):
    """A questão tem uma fórmula (ou um botão) que saiu do lugar?"""
    for texto in textos:
        if _PEDACO_ALTO.search(texto or "") or _BARRA_SOLTA.search(texto or "") or _DOBRADA.search(texto or "") or tabela_achatada(texto) is not None:
            return True
        texto = _FIGURA.sub(" § ", texto or "")  # a figura no lugar certo ("o botão [figura 1], será...") se lê bem
        if not _RETICENCIAS.search(texto) and _SOZINHO.search(texto):
            return True
        if _FIM_SOLTO.search(texto) or len(_SO_SUBLINHADO.findall(texto)) + len(_SO_UM_SINAL.findall(texto)) >= 2:
            return True
        soltos = len(_DE_CIMA.findall(texto))
        # Sublinhado também é destaque ("a letra __a__"): só é fração quando sobra também o número de baixo.
        if soltos and re.search(r"__[*]?\s+(?:[.,;]\s+)?\d{1,4}(?:\s|$|[.,;])|[.,;]\s+\d{1,4}[⁰-⁹]?\s*$|\s[.,;](?:\s|$)", texto):
            return True
    return False


# "estimado pela equação , em que t = 0": a fórmula era um desenho, e só ficou o vão.
_VAO = re.compile(
    r"\b(?:equa[çc][ãa]o|express[ãa]o|f[óo]rmula|fun[çc][ãa]o|rela[çc][ãa]o|forma|matriz|valor|lei|igual a|iguais a|dad[ao]s? por|express[ao]s? por|pela|pelo|que) [,;.](?=\s+(?:em que|onde|com|sendo|na qual|no qual|para|cuj|e)\b|\s*$)",
    re.I | re.M)  # fmt: skip


def quebrado(texto):
    """O texto de apoio com uma fórmula fora do lugar, ou com o vão dela."""
    return desmontada(texto) or _VAO.search(_FIGURA.sub(" § ", texto or "")) is not None


def ate_a_formula(texto):
    """O que se lê antes da fórmula, com "[…]" no lugar do resto (a imagem mostra tudo)."""
    texto = re.sub(r"[ \t]*\[figura \d+\][ \t]*\n?", "", texto)
    lugares = [m.start() if e in (_DE_CIMA, _PEDACO_ALTO, _BARRA_SOLTA) else m.end() for e in (_SOZINHO, _DE_CIMA, _VAO, _PEDACO_ALTO, _BARRA_SOLTA) for m in [e.search(texto)] if m]
    tabela = tabela_achatada(texto)
    if tabela is not None:
        nu = re.sub(r"[*_]", "", texto)
        linha = nu[:tabela].rfind("\n") + 1  # a linha da tabela sai inteira: a imagem a mostra
        if not lugares or len(re.sub(r"[*_]", "", texto[: min(lugares)])) >= linha:
            return nu[:linha].strip() if len(re.findall(r"[^\W\d_]{3,}", nu[:linha])) >= 2 else ""
    if not lugares:
        return texto
    antes = re.sub(r"\s*[*_]*[.,;]?[*_]*$", "", texto[: min(lugares)])
    return f"{antes} […]" if len(re.findall(r"[^\W\d_]{3,}", antes)) >= 2 else ""


_FIM = re.compile(r"[.?!:;”\"’)\]>…}%][*_\s]*$")
_CODIGO = re.compile(r"[{};=<>\\/|]|\b(?:select|from|where|print|end|begin|sudo|void)\b", re.I)


def cortada(texto):
    """A frase parou no meio: a última linha é texto corrido e acaba numa palavra comum, sem ponto nenhum."""
    ultima = texto.strip().split("\n")[-1]
    palavras = re.sub(r"[*_]", "", ultima).split()
    return len(palavras) >= 6 and not _FIM.search(ultima) and not _CODIGO.search(ultima[-60:]) and re.fullmatch(r"[a-zà-ÿ]+,?", palavras[-1]) is not None \
        and sum(p.islower() for p in palavras) >= 0.6 * len(palavras)  # fmt: skip


def em_pedacos(alternativa):
    """Uma alternativa curta que perdeu a ordem: "cm. π", ". 2 __2 2__", "√ 3 x"."""
    texto = re.sub(r"[*_]", "", alternativa).strip()
    return len(texto) < 25 and re.match(r"[.,;√∑∫]\s|[a-zA-Zπ²³]{1,3}\.\s+\S{1,3}$", texto) is not None


_SUBLINHADO = re.compile(r"(?<!_)__(?!_)")
_CONTA = re.compile(r"(?=.*[\d√π\U0001D6D1-\U0001D7FF])(?:[\s\d.,+−–\-√πξ²³⁴⁵⁶⁷⁸⁹⁰¹()×/*\U0001D400-\U0001D7FF]|(?<![^\W\d_])[a-zA-Z](?![^\W\d_])){1,40}")


def fracao_sublinhada(texto):
    """Onde começa a conta que tem o traço da fração lido como sublinhado ("35 __11__" era 11 sobre 35), ou None.

    O número de baixo ficou solto no texto. A palavra, o ano da citação e o item todo sublinhado são sublinhados mesmo;
    o "**__1__**" é o número de uma lacuna."""
    marcas = [m.start() for m in _SUBLINHADO.finditer(texto)]
    for inicio, fim in zip(marcas[::2], marcas[1::2]):
        dentro, antes, depois = texto[inicio + 2 : fim], texto[:inicio], texto[fim + 2 :]
        if not _CONTA.fullmatch(dentro) or re.match(r"\s*(?:1[89]|20)\d\d\b(?![.,]\d)", dentro) or re.search(r"[^\W\d_]\Z", antes):
            continue
        if antes.endswith("**") and depois.startswith("**"):
            continue
        if re.sub(r"[\s_*.;,]", "", antes + depois):
            return inicio
    return None
