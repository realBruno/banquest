"""Busca de questões por palavras do enunciado e das alternativas, ou pelo código.

O índice (`questao_busca`, ver o formato 5 em banco.py) guarda as palavras sem acento. Um termo com
várias palavras acha as questões que têm todas elas, em qualquer ordem. Cada palavra também acha as
variações de número mais comuns do português ("ação" acha "ações"; "papéis" acha "papel").
"""

import re

from programa.regras.erros import ErroDeUso
from programa.regras.texto import sem_acento

TAMANHO_DO_TERMO = 200
_PALAVRA = re.compile(r"[^\W_]+", re.UNICODE)


def palavras(termo):
    return [p for p in _PALAVRA.findall(sem_acento(termo or "").casefold())]


def _variacoes(p):
    """A palavra e as formas de singular e de plural mais prováveis dela."""
    formas = {p, p + "s", p + "es"}
    if p.endswith("ao"):
        formas |= {p[:-2] + "oes", p[:-2] + "aes", p[:-2] + "aos"}
    if p.endswith(("oes", "aes", "aos")):
        formas.add(p[:-3] + "ao")
    if p.endswith("l"):
        formas.add(p[:-1] + "is")
    if p.endswith("is") and len(p) > 3:
        formas |= {p[:-2] + "l", p[:-1] + "l"}  # papéis → papel; fuzis → fuzil
    if p.endswith("m"):
        formas.add(p[:-1] + "ns")
    if p.endswith("ns"):
        formas.add(p[:-2] + "m")
    if p.endswith("es") and len(p) > 3:
        formas.add(p[:-2])
    if p.endswith("s") and len(p) > 2:
        formas.add(p[:-1])
    return sorted(formas)


def consulta(termo):
    """O termo na linguagem do índice: (variações da 1ª palavra) AND (variações da 2ª) ..."""
    lista = palavras(termo)
    if not lista:
        return None
    return " AND ".join("(" + " OR ".join(f'"{f}"' for f in _variacoes(p)) + ")" for p in lista)


def conferir_termo(termo):
    texto = " ".join((termo or "").split())
    if not texto:
        raise ErroDeUso("Digite uma palavra ou um trecho do enunciado.", codigo="termo_vazio")
    if len(texto) > TAMANHO_DO_TERMO:
        raise ErroDeUso(f"O termo passa de {TAMANHO_DO_TERMO} letras.", fazer="Use um trecho menor.", codigo="termo_longo")
    if not palavras(texto):
        raise ErroDeUso("O termo precisa ter ao menos uma letra ou número.", codigo="termo_sem_palavra")
    return texto


def codigo_pedido(texto):
    """'#123' → 123. Qualquer outra coisa → None."""
    m = re.fullmatch(r"\s*#\s*(\d{1,12})\s*", texto or "")
    return int(m[1]) if m else None


def condicao(termos):
    """Pedaço de SQL (e valores) com as questões que têm algum dos termos: os termos somam."""
    expressoes = [c for c in (consulta(t) for t in termos) if c]
    if not expressoes:
        return "0", []
    return "q.codigo IN (SELECT rowid FROM questao_busca WHERE questao_busca MATCH ?)", [" OR ".join(f"({e})" for e in expressoes)]


def _achadas(con, texto):
    """(WHERE, valores, por código?) da busca: '#123' é a questão exata; o resto, o texto."""
    codigo = codigo_pedido(texto)
    if codigo is not None:
        return "q.oculta = 0 AND q.codigo = ?", [codigo], True
    texto = conferir_termo(texto)
    sql, valores = condicao([texto])
    return f"q.oculta = 0 AND {sql}", valores, False


def buscar(con, texto, posicao=0, vizinha_de=None, sentido=1):
    """Total e a questão na posição pedida (ou ao lado de outra), das mais novas para as mais antigas."""
    from programa.regras import filtro

    onde, valores, por_codigo = _achadas(con, texto)
    return filtro.posicionar(con, onde, valores, posicao, vizinha_de, sentido) | {"por_codigo": por_codigo}


def gerar(con, texto, nome, pasta=None):
    """Caderno com todas as questões achadas pela busca."""
    from programa.regras import cadernos

    onde, valores, _ = _achadas(con, texto)
    codigos = [r[0] for r in con.execute(f"SELECT q.codigo FROM questao q WHERE {onde} ORDER BY q.codigo DESC", valores)]
    if not codigos:
        raise ErroDeUso("A busca não achou questões.", fazer="Tente outro trecho.", codigo="vazio")
    return {"caderno": cadernos.de_codigos(con, nome, codigos, pasta, "materia"), "codigos": len(codigos)}
