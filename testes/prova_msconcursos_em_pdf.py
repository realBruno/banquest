"""Prova e gabaritos inventados em PDF com a diagramação da MS Concursos. Tudo aqui é inventado.

A prova, para o leitor aprender a lidar:

- capa com "CARGO: ANALISTA DE NUVENS.", instruções numeradas em negrito ("**1.** Confira...") e
  "BOA PROVA!" no fim;
- uma coluna só; título de seção em negrito e maiúsculas, do tamanho do texto ("LÍNGUA PORTUGUESA.");
- "Texto para as próximas duas questões." e o texto, todo em negrito, como os enunciados;
- uma lacuna "______" logo na primeira linha do enunciado (a questão 2);
- "01. Enunciado" em negrito, alternativas "a)" a "d)" sem negrito, a continuação sem recuo;
- a alternativa que continua no alto da página seguinte (a questão 4);
- um aviso em duas linhas ("Leia atentamente o poema ..., e responda às" / "próximas duas questões.").

Os gabaritos definitivos: um por cargo ("QUESTÃO | RESPOSTA | VALOR | ÁREA DE CONHECIMENTO") e um com
vários cargos, uma página para cada ("COMPONENTE | QUESTÃO | RESPOSTA | VALOR", o cargo em cima da
tabela, às vezes com "NÚMERO DA PROVA:").

Usa a fonte DejaVu do sistema. Para gerar os PDFs:

    .venv/bin/python -m testes.prova_msconcursos_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

from testes.prova_ufsc_em_pdf import Pagina, disponivel  # noqa: F401

MARGEM = 40


def respostas_certas():
    """A resposta de cada questão; None é anulada."""
    return {1: "B", 2: "D", 3: "A", 4: "C", 5: None, 6: "D"}


def _questao(p, numero, enunciado, alternativas):
    p.texto(MARGEM, f"{numero:02d}. {enunciado}", negrito=True)
    for letra, alternativa in zip("abcd", alternativas):
        linhas = alternativa if isinstance(alternativa, list) else [alternativa]
        p.texto(MARGEM, f"{letra}) {linhas[0]}")
        for linha in linhas[1:]:
            p.texto(MARGEM, linha)  # a continuação sem recuo
    p.y += 14


def prova(caminho):
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.texto(MARGEM, "PREFEITURA MUNICIPAL DE NUVENS ALTAS, (MS).", negrito=True)
    capa.texto(MARGEM, "EDITAL N.º 01/2026 - CONCURSO PÚBLICO.", negrito=True)
    capa.texto(MARGEM, "CARGO: ANALISTA DE NUVENS.", negrito=True)
    capa.y += 10
    capa.texto(MARGEM, "Leia atentamente as INSTRUÇÕES:", negrito=True)
    for numero, linha in ((1, "Confira se a sua prova tem 6 questões inventadas."), (2, "Preencha o cartão-resposta com caneta azul."),
                          (3, "O candidato poderá levar o caderno de provas.")):  # fmt: skip
        capa.texto(MARGEM, f"{numero}.", negrito=True, avancar=False)
        capa.texto(MARGEM + 14, linha)
    capa.y += 10
    capa.texto(MARGEM, "BOA PROVA!", negrito=True)

    p = Pagina(doc)
    p.texto(MARGEM, "LÍNGUA PORTUGUESA.", negrito=True)
    p.y += 6
    p.texto(MARGEM, "Texto para as próximas duas questões.", negrito=True)
    p.y += 6
    p.texto(MARGEM, "A nuvem distraída. (Autor inventado).", negrito=True)
    for linha in ("A nuvem distraída esqueceu de chover na cidade", "e choveu, sem querer, em cima do mar inventado."):
        p.texto(MARGEM, linha, negrito=True)
    p.y += 10
    _questao(p, 1, "Segundo o texto, a nuvem", ["choveu na cidade.", ["choveu no mar, sem querer, porque estava distraída e", "esqueceu a cidade."],
                                                "não choveu.", "choveu duas vezes."])  # fmt: skip
    _questao(p, 2, "Em “A nuvem ______ esqueceu”, a palavra do texto que falta indica", ["atenção.", "pressa.", "alegria.", "descuido."])
    p.texto(MARGEM, "MATEMÁTICA.", negrito=True)
    p.y += 6
    _questao(p, 3, "Uma nuvem leva 2 horas para cruzar a cidade. Quantas horas leva para cruzar duas cidades?",
             ["4.", "2.", "3.", "1."])  # fmt: skip
    p.y = 740
    p.texto(MARGEM, "04. Quantas gotas cabem numa nuvem inventada de três litros?", negrito=True)
    p.texto(MARGEM, "a) Nenhuma.")
    p.texto(MARGEM, "b) Todas as gotas do mar inventado, desde que a nuvem esteja")

    p = Pagina(doc)
    p.texto(MARGEM, "distraída e o vento não sopre.")  # a alternativa b) continua no alto da página
    p.texto(MARGEM, "c) Três litros de gotas.")
    p.texto(MARGEM, "d) Uma só.")
    p.y += 14
    p.texto(MARGEM, "CONHECIMENTOS ESPECÍFICOS.", negrito=True)
    p.y += 6
    p.texto(MARGEM, "Leia atentamente o poema “Chuva de nuvens”, de autor inventado, e responda às", negrito=True)
    p.y -= 2
    p.texto(MARGEM, "próximas duas questões.", negrito=True)
    p.y += 6
    for linha in ("A chuva caiu de lado,", "a nuvem caiu de pé."):
        p.texto(MARGEM, linha, negrito=True)
    p.y += 10
    _questao(p, 5, "No poema, a chuva caiu", ["de pé.", "de lado.", "de cima.", "de baixo."])
    _questao(p, 6, "No poema, quem caiu de pé foi", ["a chuva.", "o vento.", "o mar.", "a nuvem."])
    doc.save(caminho)
    return caminho


def _letra(numero, respostas):
    resposta = respostas[numero]
    return "X" if resposta is None else resposta


def gabarito_por_cargo(caminho, respostas=None, cargo="ANALISTA DE NUVENS", orgao_em_cima=False):
    """O modelo de 2016 a 2020: um arquivo para cada cargo, sem o nome do cargo na tabela.
    `orgao_em_cima`: o título, o órgão e o "CARGO:" logo acima da tabela, o órgão mais perto dela."""
    respostas = respostas or respostas_certas()
    doc = pymupdf.open()
    p = Pagina(doc)
    if orgao_em_cima:
        p.texto(60, "GABARITO DEFINITIVO - CONCURSO PÚBLICO Nº 03", negrito=True)
        p.texto(60, f"CARGO: {cargo}", negrito=True)
        p.texto(60, "GRUPO HOSPITALAR INVENTADO", negrito=True)
    else:
        p.texto(200, "CONCURSO PÚBLICO", negrito=True)
    p.y += 10
    colunas = ((60, "QUESTÃO"), (150, "RESPOSTA"), (250, "VALOR DA QUESTÃO"), (380, "ÁREA DE CONHECIMENTO"))
    for x, nome in colunas:
        p.texto(x, nome, negrito=True, avancar=False)
    p.y += 16
    for numero in sorted(respostas):
        p.texto(75, str(numero), avancar=False)
        p.texto(170, _letra(numero, respostas), avancar=False)
        p.texto(280, "2", avancar=False)
        p.texto(380, "Língua Portuguesa" if numero <= 2 else "Conhecimentos Específicos")
    if not orgao_em_cima:
        p.y += 20  # o título vem embaixo da tabela no texto do PDF (no papel, em cima, numa caixa)
        p.texto(60, "GABARITO PROVA OBJETIVA - DEFINITIVO", negrito=True)
        p.texto(60, "PREFEITURA MUNICIPAL DE NUVENS ALTAS - MS", negrito=True)
        p.texto(60, f"CARGO: {cargo}", negrito=True)
    doc.save(caminho)
    return caminho


def gabarito_varios_cargos(caminho, cargos, com_numero_da_prova=False, opcao=False):
    """O modelo de 2022 em diante: um arquivo, uma página por cargo. `cargos`: [(cargo, tipo, respostas)];
    cargo None: a página não tem o nome do cargo. `opcao`: "OPÇÃO I (Prefeitura e Câmara)" no alto e
    "(Prefeitura)" depois do nome do cargo."""
    doc = pymupdf.open()
    for cargo, tipo, respostas in cargos:
        p = Pagina(doc)
        p.texto(250, "Gabarito Definitivo", negrito=True)
        p.texto(150, "CONCURSO PÚBLICO - PREFEITURA MUNICIPAL DE NUVENS ALTAS MS", negrito=True)
        if opcao:
            p.texto(260, "OPÇÃO I (Prefeitura e Câmara)", negrito=True)
        p.y += 10
        if com_numero_da_prova:
            p.texto(MARGEM, "NÚMERO DA PROVA:", negrito=True)
            p.texto(MARGEM, str(tipo), negrito=True)
        if cargo:
            p.texto(MARGEM, f"{cargo} (Prefeitura)" if opcao else cargo, negrito=True)
        else:
            p.y += 13
        p.y += 4
        for x, nome in ((MARGEM, "COMPONENTE"), (300, "QUESTÃO"), (390, "RESPOSTA"), (500, "VALOR")):
            p.texto(x, nome, negrito=True, avancar=False)
        p.y += 18
        for numero in sorted(respostas):
            p.texto(MARGEM, "LÍNGUA PORTUGUESA", avancar=False)
            p.texto(318, str(numero), avancar=False)
            p.texto(410, _letra(numero, respostas), avancar=False)
            p.texto(500, "2", avancar=False)
            p.texto(515, "Pontos")
    doc.save(caminho)
    return caminho


if __name__ == "__main__":
    pasta = Path(sys.argv[1])
    pasta.mkdir(parents=True, exist_ok=True)
    prova(pasta / "prova.pdf")
    gabarito_por_cargo(pasta / "gabarito-por-cargo.pdf")
    outro = {n: "A" for n in range(1, 7)}
    gabarito_varios_cargos(pasta / "gabarito-varios.pdf", [("AUXILIAR DE CHUVAS", None, outro), ("ANALISTA DE NUVENS", None, respostas_certas())])
    print("PDFs em", pasta)
