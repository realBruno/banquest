"""O texto que o PDF esconde de quem o lê.

O PDF pode trazer, para os leitores de tela, um texto que substitui o que está impresso ("ActualText"). Quando ele vem errado, o
que está na página some da leitura: em provas da UESPI de 2023, tudo o que vinha depois de uma figura, com meia dúzia de questões.
Quando vem certo, ajuda: diz as maiúsculas de um título em versalete.

Por isso a escolha é por página: se a página impressa tem mais letras (ou bem menos) do que esse texto diz, vale a impressa.
Importar este módulo basta: ele troca a extração de texto das páginas do pymupdf pela que faz essa escolha."""

import re

import pymupdf

_IGNORA = pymupdf.TEXT_IGNORE_ACTUALTEXT
_DE_COSTUME = {
    "text": pymupdf.TEXTFLAGS_TEXT, "words": pymupdf.TEXTFLAGS_WORDS, "blocks": pymupdf.TEXTFLAGS_BLOCKS, "dict": pymupdf.TEXTFLAGS_DICT,
    "rawdict": pymupdf.TEXTFLAGS_RAWDICT,
}  # fmt: skip
_get_text, _get_textpage = pymupdf.Page.get_text, pymupdf.Page.get_textpage


def _letras(texto):
    return len(re.findall(r"[^\W_]", texto))


def esconde(pagina):
    """A página impressa e o texto que a substitui não dizem a mesma coisa?"""
    documento = pagina.parent
    vistas = documento.__dict__.setdefault("_paginas_que_escondem", {})
    if pagina.number not in vistas:
        vistas[pagina.number] = False  # as duas extrações abaixo voltam aqui
        dito, impresso = (_letras(_get_text(pagina, flags=pymupdf.TEXTFLAGS_TEXT | a_mais)) for a_mais in (0, _IGNORA))
        vistas[pagina.number] = impresso - dito >= 4 or dito - impresso >= 15
    return vistas[pagina.number]


def _texto(pagina, option="text", *resto, flags=None, textpage=None, **mais):
    if textpage is None and option in _DE_COSTUME and esconde(pagina):
        flags = (_DE_COSTUME[option] if flags is None else flags) | _IGNORA
    return _get_text(pagina, option, *resto, flags=flags, textpage=textpage, **mais)


def _pagina_de_texto(pagina, clip=None, flags=0, **mais):
    return _get_textpage(pagina, clip=clip, flags=flags | _IGNORA if esconde(pagina) else flags, **mais)


if _get_text.__name__ != "_texto":
    pymupdf.Page.get_text, pymupdf.Page.get_textpage = _texto, _pagina_de_texto
