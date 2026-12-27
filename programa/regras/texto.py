"""Comparação e limpeza de textos."""

import hashlib
import re
import unicodedata

_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ESPACOS = re.compile(r"\s+")


def limpar(valor):
    """Texto de várias linhas: sem caracteres de controle e sem espaço sobrando nas pontas."""
    if valor is None:
        return ""
    texto = unicodedata.normalize("NFC", str(valor)).replace("\r\n", "\n").replace("\r", "\n")
    return _CONTROLE.sub("", texto).strip()


def uma_linha(valor):
    """Texto de uma linha só, com espaços simples."""
    return _ESPACOS.sub(" ", limpar(valor)).strip()


_VAZIO = r"\((?:[ \t_\u2002\u2003\u00a0]|\n){1,12}\)"
_ITEM = re.compile(rf"(?<![\w(])((?:(?:\d{{1,2}}|[IVX]{{1,4}})\s?[.)\-–]\s*|[a-e]\)\s*|[-–•]\s*)?)({_VAZIO})(?=[ \t]*(?:\n[ \t]*)?[*_“\"'‘(]{{0,4}}[%.#@&<§+−$‐-―]?\w)")
_QUALQUER_VAZIO = re.compile(_VAZIO)
_NAO_E_ITEM = re.compile(r"(?:par[êe]nteses|lacunas?|colunas?|espa[çc]os?|assim|\bcom|\bde|\be|\bou|\bo|\ba|\bos|\bas|[=+×÷/<>≤≥∑∫(])[*_ :]*$", re.I)
_PEDIDO = re.compile(
    r"(?<=[\w.;:!?)”\"*%])[ \t]+(?=\**(?:Assinal[ea]|As (?:afirmativas|afirma[çc][õo]es|assertivas|proposi[çc][õo]es) s[ãa]o|(?:A|Essa|Esta) (?:rela[çc][ãa]o|sequ[êe]ncia|ordem|associa[çc][ãa]o|numera[çc][ãa]o)"
    r" (?:correta|num[ée]rica|de )|De acordo com as (?:afirma|assertiv|proposi)|(?:Marque|Indique|Escolha) (?:a|o|agora)\b|Agora,? |Est[áa] correta a|The (?:correct|right) |Na ordem (?:apresentada|dada)|A alternativa (?:que|correta)))")  # fmt: skip


def separar_itens(texto):
    """Cada item de "( )", para marcar V ou F ou numerar, na sua linha: o PDF deixava vários grudados numa só.

    Só mexe quando todos os parênteses vazios são de itens (numa fórmula eles também aparecem), e só em linhas."""
    vazios = len(_QUALQUER_VAZIO.findall(texto))
    if vazios < 2:
        return texto
    itens = [m for m in _ITEM.finditer(texto) if not _NAO_E_ITEM.search(texto[: m.start()].rstrip(" \t"))]
    if len(itens) < 2 or vazios - len(itens) > 1:  # um pode ser o da ordem ("marque V ou F nos parênteses ( )")
        return texto
    partes, fim = [], 0
    for m in itens:
        antes = texto[fim : m.start()]
        if not (fim == 0 and not antes.strip()):
            aberto = re.search(r"(?:^|\n)[ \t]*(\*{1,3}|__)[ \t]*$", antes)  # o negrito que começa a linha fica com ela
            antes = antes if aberto else antes.rstrip() + "\n"
        partes += [antes, m[1], "( )"]
        fim = m.end()
    resto = texto[fim:]
    ultimo = _PEDIDO.search(resto)
    if ultimo:
        resto = resto[: ultimo.start()] + "\n" + resto[ultimo.end() :]
    partes.append(resto)
    novo = re.sub(r"(\n[^\n(]{0,6}\( \))[ \t]*(?:\n[ \t]*)?(?=\S)", r"\1 ", "\n" + "".join(partes))[1:]
    linhas = novo.split("\n")
    juntas = []
    for linha in linhas:  # a frase do item partida no meio
        if juntas and "( )" in juntas[-1][:10] and len(juntas[-1]) >= 40 and re.match(r"[a-zà-ú]", linha) and re.search(r"[a-zà-ú,;‐-]$", juntas[-1]):
            juntas[-1] += ("" if juntas[-1][-1] in "‐-" else " ") + linha
        else:
            juntas.append(linha)
    return "\n".join(juntas)


def sem_acento(valor):
    decomposto = unicodedata.normalize("NFD", valor)
    return "".join(c for c in decomposto if not unicodedata.combining(c))


def chave(valor):
    """Forma usada para comparar nomes: sem acento, sem maiúscula e sem espaço a mais."""
    return sem_acento(uma_linha(valor)).casefold()


def sem_marcas(valor):
    """Tira as marcas de negrito, itálico e sublinhado, e mantém o texto."""
    # PROVISORIO: ver DUVIDAS #5 (marcas simples no lugar da formatação da planilha).
    texto = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"\1", valor)
    texto = re.sub(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])", r"\1", texto)
    return re.sub(r"(?<!_)__(?=[^\s_])(.+?)(?<=[^\s_])__(?!_)", r"\1", texto)


def impressao(tipo, enunciado, alternativas):
    """Marca que é igual para questões iguais, sem contar espaços e maiúsculas."""
    partes = [tipo, enunciado, *alternativas]
    juntas = "\x1f".join(
        _ESPACOS.sub("", sem_marcas(unicodedata.normalize("NFC", p or ""))).casefold() for p in partes
    )
    return hashlib.sha1(juntas.encode("utf-8")).hexdigest()


def numero(valor, singular, plural):
    """1 questão, 2 questões, 1.234 questões."""
    return f"{valor:,}".replace(",", ".") + " " + (singular if valor == 1 else plural)
