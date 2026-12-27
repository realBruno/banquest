"""Caderno e gabaritos inventados em PDF com a diagramação da FUNCERN. Tudo aqui é inventado.

O caderno, para o leitor aprender a lidar:

- capa com "Caderno de Provas CPG 03 – NM ANALISTA DE NUVENS", o edital e as instruções (que não são questões);
- seção "QUESTÕES DE MÚLTIPLA ESCOLHA – LÍNGUA PORTUGUESA" (negrito, maior que o texto);
- o título do texto também em negrito e maior (não é seção: fica no texto);
- aviso "As questões de 01 a 02 referem-se ao texto a seguir." e "Para responder as questões 04, 05 e
  06, considere o parágrafo abaixo.";
- "**01.** Enunciado"; alternativas "A)" a "D)" com recuo, a continuação com recuo maior;
- o negrito que passa do número ("**06. Considere o parágrafo:** quem caiu de pé foi").

O gabarito definitivo: uma página por cargo (ou duas), "nº 3 Analista de Nuvens - Médio" em cima,
e para cada matéria o nome, a linha dos números e, embaixo, a linha das letras ("X": anulada).

Usa a fonte DejaVu do sistema. Para gerar os PDFs:

    .venv/bin/python -m testes.prova_funcern_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

from testes.prova_ufsc_em_pdf import NEGRITO, Pagina, disponivel  # noqa: F401

MARGEM = 57


def respostas_certas():
    """A resposta de cada questão; None é anulada."""
    return {1: "B", 2: "D", 3: "A", 4: "C", 5: None, 6: "D"}


def _questao(p, numero, enunciado, alternativas):
    p.texto(MARGEM, f"{numero:02d}.", negrito=True, avancar=False)
    p.texto(MARGEM + 22, enunciado)
    p.y += 6
    for letra, alternativa in zip("ABCD", alternativas):
        linhas = alternativa if isinstance(alternativa, list) else [alternativa]
        p.texto(MARGEM + 17, f"{letra}) {linhas[0]}")
        for linha in linhas[1:]:
            p.texto(MARGEM + 35, linha)  # a continuação com recuo maior
        p.y += 4
    p.y += 12


def _secao(p, nome):
    p.y += 8
    p.texto(130, f"QUESTÕES DE MÚLTIPLA ESCOLHA – {nome}", negrito=True, tamanho=12)
    p.y += 10


def prova(caminho, capa="Caderno de Provas CPG 03 – NM ANALISTA DE NUVENS"):
    doc = pymupdf.open()
    c = Pagina(doc)
    c.texto(120, capa, negrito=True, tamanho=13)
    c.texto(120, "Edital Nº. 001/2026 – Prefeitura Municipal de Nuvens Altas/RN", tamanho=10)
    c.y += 20
    c.texto(125, "INSTRUÇÕES GERAIS PARA A REALIZAÇÃO DA PROVA", negrito=True, tamanho=13)
    c.y += 10
    for linha in ("1. Use apenas caneta inventada de tinta azul.", "2. Este Caderno de Provas contém 6 questões inventadas.",
                  "3. Cada questão de múltipla escolha apresenta apenas uma resposta correta."):  # fmt: skip
        c.texto(45, linha)

    p = Pagina(doc)
    _secao(p, "LÍNGUA PORTUGUESA")
    p.texto(MARGEM, "As questões de 01 a 02 referem-se ao texto a seguir.", negrito=True)
    p.y += 10
    p.texto(231, "A nuvem distraída", negrito=True, tamanho=12)
    p.texto(400, "Por autor inventado", tamanho=8)
    for linha in ("A nuvem distraída esqueceu de chover na cidade", "e choveu, sem querer, em cima do mar inventado."):
        p.texto(MARGEM, linha)
    p.texto(282, "Disponível em: <texto inventado>.", tamanho=8)
    p.y += 14
    _questao(p, 1, "Segundo o texto, a nuvem", ["choveu na cidade.", ["choveu no mar, sem querer, porque estava distraída e", "esqueceu a cidade."],
                                                "não choveu.", "choveu duas vezes."])  # fmt: skip
    _questao(p, 2, "No texto, a palavra “distraída” indica", ["atenção.", "pressa.", "alegria.", "descuido."])
    _secao(p, "MATEMÁTICA")
    _questao(p, 3, "Uma nuvem leva 2 horas para cruzar a cidade. Quantas horas leva para cruzar duas cidades?", ["4.", "2.", "3.", "1."])

    p = Pagina(doc)
    _secao(p, "CONHECIMENTOS ESPECÍFICOS")
    p.texto(MARGEM, "Para responder as questões 04, 05 e 06, considere o parágrafo abaixo.", negrito=True)
    p.y += 6
    for linha in ("A chuva caiu de lado, a nuvem caiu de pé,", "e o vento inventado contou tudo ao mar."):
        p.texto(MARGEM, linha)
    p.y += 10
    _questao(p, 4, "No parágrafo, quem contou tudo ao mar foi", ["a chuva.", "a nuvem.", "o vento.", "o sol."])
    _questao(p, 5, "No parágrafo, a chuva caiu", ["de pé.", "de lado.", "de cima.", "de baixo."])
    # o negrito passa do número: "**06. Considere o parágrafo:**"
    largura = pymupdf.Font(fontfile=str(NEGRITO)).text_length("06. Considere o parágrafo:", fontsize=10)
    p.texto(MARGEM, "06. Considere o parágrafo:", negrito=True, avancar=False)
    p.texto(MARGEM + largura + 3, "quem caiu de pé foi")
    p.y += 6
    for letra, alternativa in zip("ABCD", ["a chuva.", "o vento.", "o mar.", "a nuvem."]):
        p.texto(MARGEM + 17, f"{letra}) {alternativa}")
        p.y += 4
    doc.save(caminho)
    return caminho


def _letra(numero, respostas):
    resposta = respostas[numero]
    return "X" if resposta is None else resposta


def _rotulo(p, rotulo):
    for linha in [rotulo] if isinstance(rotulo, str) else rotulo:
        p.texto(150, linha, negrito=True)


MATERIAS = ("LÍNGUA PORTUGUESA (MÉDIO)", "MATEMÁTICA", "CONHECIMENTOS ESPECÍFICOS")


def _tabela(p, rotulo, respostas, materias=MATERIAS):
    _rotulo(p, rotulo)
    p.y += 4
    for nome, numeros in zip(materias, ([1, 2], [3], [4, 5, 6])):
        numeros = [n for n in numeros if n in respostas]
        if not numeros:
            continue
        p.texto(200, nome, negrito=True)
        for k, n in enumerate(numeros):
            p.texto(120 + 40 * k, str(n), avancar=False)
        p.y += 18
        for k, n in enumerate(numeros):
            p.texto(120 + 40 * k, _letra(n, respostas), avancar=False)
        p.y += 22


def gabarito(caminho, cargos, por_pagina=1, titulo="Gabarito Oficial Definitivo", materias=MATERIAS):
    """`cargos`: [(rótulo, respostas)], o rótulo como "nº 3 Analista de Nuvens - Médio" ("" para
    uma tabela sem rótulo; uma lista para um rótulo em várias linhas). `materias`: os nomes das três
    matérias na tabela (questões 1-2, 3 e 4-6)."""
    doc = pymupdf.open()
    for k in range(0, len(cargos), por_pagina):
        p = Pagina(doc)
        p.texto(150, "Concurso Público Prefeitura de Nuvens Altas/RN - Edital 01/2026", negrito=True)
        p.texto(250, "Provas Objetivas", negrito=True)
        p.texto(230, titulo, negrito=True)
        p.y += 30
        for rotulo, respostas in cargos[k : k + por_pagina]:
            if rotulo:
                _rotulo(p, rotulo)  # o rótulo aparece duas vezes, como no original
            _tabela(p, rotulo, respostas, materias)
            p.y += 20
    doc.save(caminho)
    return caminho


if __name__ == "__main__":
    pasta = Path(sys.argv[1])
    pasta.mkdir(parents=True, exist_ok=True)
    prova(pasta / "caderno.pdf")
    outro = {n: "A" for n in range(1, 7)}
    gabarito(pasta / "gabarito.pdf", [("nº 1 Auxiliar de Chuvas - Fundamental", outro), ("nº 3 Analista de Nuvens - Médio", respostas_certas())])
    print("PDFs em", pasta)
