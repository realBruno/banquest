"""Prova e gabarito inventados em PDF com a diagramação da COSEAC-UFF. Tudo aqui é inventado.

A prova, para o leitor aprender a lidar:

- capa com "INSTRUÇÕES AOS CANDIDATOS" e instruções "**1.**" a "**3.**" em negrito, que pareceriam
  questões e ficam de fora;
- "**Parte I: Língua Portuguesa**", do mesmo tamanho do texto, vira a seção;
- um texto com números de linha de 5 em 5 à esquerda da margem, em negrito: "5" sozinho ao lado da
  linha e "10" grudado no começo dela; os números não entram no texto;
- "**01**" sozinho em negrito e o enunciado ao lado; alternativas "**(A)**" em negrito;
- uma alternativa da 04 que termina numa linha "Texto 1)" (não é o começo de um texto);
- o "05" em negrito junto com as primeiras palavras do enunciado ("**05 “Água inventada”** é de...");
- uma página "Espaço reservado para rascunho" no fim.

O gabarito final ("GABARITO APÓS RECURSOS") tem as respostas em duas colunas, com uma "ANULADA".

A segunda prova (`prova_em_colunas`) tem a diagramação de outros cadernos da banca:

- capa que só diz "Leia atentamente todas as informações da Capa deste Caderno de Questões";
- números das questões ("01") sem negrito, com o enunciado ao lado;
- o "03" no alto da coluna da direita, na faixa do cabeçalho, onde pareceria número de página;
- o número da página ("**2**") em negrito no pé da página, no meio;
- a alternativa (D) da 03 começa no pé da coluna e continua, recuada, no alto da página seguinte;
- duas alternativas na mesma linha ("(A) Norte. (D) Oeste.");
- o "05" um pouco mais baixo que o começo do enunciado, que vem antes dele na ordem de leitura.

O gabarito com notas (`gabarito_com_notas`) tem as anuladas e uma alterada escritas embaixo da tabela,
e um bloco de números sem resposta com "ANULADAS" no meio.

Usa a fonte DejaVu do sistema. Para gerar os PDFs:

    .venv/bin/python -m testes.prova_coseac_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

from testes.prova_nucepe_em_pdf import NEGRITO
from testes.prova_ufsc_em_pdf import ALTURA, LARGURA, Pagina, disponivel  # noqa: F401

MARGEM = 45


def respostas_certas():
    """Número -> letra; None na anulada (3)."""
    return {1: "B", 2: "C", 3: None, 4: "E", 5: "A"}


def _alternativas(p, textos):
    for letra, texto in zip("ABCDE", textos):
        p.texto(MARGEM, f"({letra})", negrito=True, avancar=False)
        p.texto(MARGEM + 28, texto)


def _questao(p, numero, enunciado, alternativas):
    p.y += 10
    p.texto(MARGEM, f"{numero:02d}", negrito=True, avancar=False)
    p.texto(MARGEM + 28, enunciado)
    p.y += 4
    _alternativas(p, alternativas)


def prova(caminho):
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.texto(150, "CONCURSO PÚBLICO INVENTADO DE MARÉS", negrito=True)
    capa.texto(200, "CADERNO DE QUESTÕES", negrito=True)
    capa.texto(190, "INSTRUÇÕES AOS CANDIDATOS", negrito=True)
    for numero, linha in (("1.", "Confira se o caderno tem 5 questões inventadas."),
                          ("2.", "Marque só uma opção em cada questão."),
                          ("3.", "O tempo da prova inventada é de duas horas.")):  # fmt: skip
        capa.texto(MARGEM, numero, negrito=True, avancar=False)
        capa.texto(MARGEM + 20, linha)

    p = Pagina(doc)
    p.texto(MARGEM, "Parte I: Língua Portuguesa", negrito=True)
    p.texto(MARGEM, "Texto 1", negrito=True)
    p.texto(MARGEM, "A maré que subiu devagar", negrito=True)
    linhas = ["A maré inventada subiu devagar naquela manhã,", "molhando os pés de quem esperava o barco.",
              "Ninguém se assustou com a água fria,", "porque a vila já conhecia aquele mar.",
              "O pescador contou as ondas uma a uma", "e voltou para casa antes do almoço.",
              "A tarde trouxe vento e nuvens baixas,", "mas a maré ficou mansa até a noite.",
              "As crianças desenharam peixes na areia", "e o mar apagou todos eles sem pressa."]  # fmt: skip
    for n, linha in enumerate(linhas, 1):
        if n == 5:
            p.texto(MARGEM - 18, "5", negrito=True, avancar=False)
            p.texto(MARGEM, linha)
        elif n == 10:
            p.texto(MARGEM - 18, "10", negrito=True, avancar=False)
            p.texto(MARGEM - 2, linha)
        else:
            p.texto(MARGEM, linha)
    p.texto(MARGEM - 18, "15", negrito=True)  # um "15" sozinho, à esquerda da margem, fecha a sequência
    _questao(p, 1, "Segundo o texto 1, a maré subiu:",
             ["depressa.", "devagar.", "de noite.", "com barulho.", "sem ninguém ver."])  # fmt: skip
    _questao(p, 2, "No texto 1, o pescador:",
             ["dormiu.", "foi embora de barco.", "contou as ondas.", "desenhou peixes.", "assustou-se."])  # fmt: skip
    p.texto(MARGEM, "Parte II: Conhecimentos Específicos", negrito=True)
    _questao(p, 3, "Quantas marés há num dia inventado?",
             ["Uma.", "Duas.", "Três.", "Quatro.", "Cinco."])  # fmt: skip
    p.y += 10  # a 04 tem uma alternativa que termina numa linha "Texto 1)"
    p.texto(MARGEM, "04", negrito=True, avancar=False)
    p.texto(MARGEM + 28, "Que instrumento mede a altura da maré inventada?")
    p.y += 4
    _alternativas(p, ["Termômetro.", "Barômetro.", "O que aparece nas linhas 3 e 4 do"])
    p.texto(MARGEM + 28, "Texto 1)")
    p.texto(MARGEM, "(D)", negrito=True, avancar=False)
    p.texto(MARGEM + 28, "Pluviômetro.")
    p.texto(MARGEM, "(E)", negrito=True, avancar=False)
    p.texto(MARGEM + 28, "Marégrafo.")
    p.y += 10  # o negrito do "05" continua nas primeiras palavras do enunciado
    comeco = "05 “Água inventada”"
    p.texto(MARGEM, comeco, negrito=True, avancar=False)
    p.texto(MARGEM + pymupdf.Font(fontfile=str(NEGRITO)).text_length(comeco + " ", fontsize=10), "é de que cor?")
    p.y += 4
    _alternativas(p, ["Verde.", "Roxa.", "Laranja.", "Preta.", "Dourada."])
    rascunho = Pagina(doc)
    rascunho.texto(MARGEM, "Espaço reservado para rascunho")
    doc.save(caminho)
    return caminho


def gabarito(caminho, respostas=None, titulo="GABARITO APÓS RECURSOS"):
    respostas = respostas or respostas_certas()
    doc = pymupdf.open()
    p = Pagina(doc)
    p.texto(MARGEM, "COORDENAÇÃO DE SELEÇÃO INVENTADA", negrito=True)
    p.texto(MARGEM, titulo, negrito=True)
    p.texto(MARGEM, "Emprego: ANALISTA DE MARÉS")
    itens = list(respostas.items())
    metade = (len(itens) + 1) // 2
    for (n, letra), outro in zip(itens[:metade], itens[metade:] + [None]):
        p.texto(MARGEM, f"{n:02d}", avancar=False)
        p.texto(MARGEM + 40, letra or "ANULADA", avancar=outro is None)
        if outro:
            p.texto(MARGEM + 150, f"{outro[0]:02d}", avancar=False)
            p.texto(MARGEM + 190, outro[1] or "ANULADA")
    doc.save(caminho)
    return caminho


DIREITA = 310


def respostas_em_colunas():
    return {1: "A", 2: "B", 3: "D", 4: "D", 5: "C"}


def _sem_negrito(p, x, numero, enunciado, alternativas, tamanho_do_numero=10):
    p.y += 10
    p.texto(x, f"{numero:02d}", tamanho=tamanho_do_numero, avancar=False)
    p.texto(x + 28, enunciado)
    p.y += 4
    for letra, texto in zip("ABCDE", alternativas):
        p.texto(x, f"({letra}) {texto}")


def _numero_da_pagina(p, numero):
    y = p.y
    p.y = ALTURA - 30
    p.texto(LARGURA / 2 - 3, str(numero), negrito=True)
    p.y = y


def prova_em_colunas(caminho):
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.texto(150, "CONCURSO PÚBLICO INVENTADO DE VENTOS", negrito=True)
    capa.texto(MARGEM, "Leia atentamente todas as informações da Capa deste Caderno de Questões.")
    capa.texto(MARGEM, "1- Confira se o caderno tem 5 questões inventadas.")
    capa.texto(MARGEM, "2- Marque só uma opção em cada questão.")

    p = Pagina(doc)
    _numero_da_pagina(p, 2)
    p.texto(MARGEM, "BLOCO 1 – CONHECIMENTOS INVENTADOS")
    _sem_negrito(p, MARGEM, 1, "O vento inventado sopra de onde?",
                 ["Do mar.", "Da serra.", "Do rio.", "Da cidade.", "Do deserto."])  # fmt: skip
    _sem_negrito(p, MARGEM, 2, "Que instrumento mede o vento inventado?",
                 ["Termômetro.", "Anemômetro.", "Barômetro.", "Higrômetro.", "Pluviômetro."])  # fmt: skip
    p.y = 50  # alto da coluna da direita, na faixa do cabeçalho
    p.texto(DIREITA, "03", avancar=False)
    p.texto(DIREITA + 28, "Qual é a velocidade do vento inventado em dia")
    p.texto(DIREITA, "de tempestade?")
    p.y += 4
    for letra, texto in zip("ABC", ("Zero.", "Dez nós.", "Vinte nós.")):
        p.texto(DIREITA, f"({letra}) {texto}")
    p.y = ALTURA - 80
    p.texto(DIREITA, "(D) Depende da direção da serra e da hora")
    p.texto(DIREITA + 28, "em que a tempestade inventada")
    q = Pagina(doc)
    _numero_da_pagina(q, 3)
    q.y = 80
    q.texto(MARGEM + 28, "começou, segundo o texto.")
    q.texto(MARGEM, "(E) Cem nós.")
    q.y += 10
    q.texto(MARGEM, "04", avancar=False)
    q.texto(MARGEM + 28, "Para onde aponta a biruta inventada?")
    q.y += 4
    q.texto(MARGEM, "(A) Norte. (D) Oeste.")
    q.texto(MARGEM, "(B) Sul. (E) Nenhuma.")
    q.texto(MARGEM, "(C) Leste.")
    _sem_negrito(q, MARGEM, 5, "De que cor é o vento inventado?",
                 ["Azul.", "Verde.", "Invisível.", "Roxo.", "Laranja."], tamanho_do_numero=8)  # fmt: skip
    doc.save(caminho)
    return caminho


def gabarito_com_notas(caminho):
    """Respostas: 1 C; 2 anulada pela nota; 3 e 4 sem resposta, com "ANULADAS" no meio do bloco;
    5 D alterada para B pela nota; 6 E anulada pela nota; 7 A na mesma linha da nota."""
    doc = pymupdf.open()
    p = Pagina(doc)
    p.texto(MARGEM, "COORDENAÇÃO DE SELEÇÃO INVENTADA", negrito=True)
    p.texto(MARGEM, "GABARITO APÓS RECURSOS", negrito=True)
    for numero, letra in (("01", "C"), ("02", "A"), ("03", ""), ("04", ""), ("05", "D"), ("06", "E")):
        p.texto(MARGEM, numero, avancar=False)
        p.texto(MARGEM + 40, letra) if letra else p.texto(MARGEM + 40, "", avancar=True)
        if numero == "03":
            p.texto(MARGEM + 40, "ANULADAS")
    p.texto(MARGEM, "Questões 2 e 6 – ANULADAS", avancar=False)
    p.texto(MARGEM + 250, "07", avancar=False)
    p.texto(MARGEM + 290, "A")
    p.texto(MARGEM, "Questão 5 – Alterada de D para B")
    doc.save(caminho)
    return caminho


def respostas_com_notas():
    return {1: "C", 2: None, 3: None, 4: None, 5: "B", 6: None, 7: "A"}


if __name__ == "__main__":
    pasta = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    pasta.mkdir(parents=True, exist_ok=True)
    prova(pasta / "prova_analista_de_mares.pdf")
    gabarito(pasta / "gabarito_final_analista_de_mares.pdf")
    prova_em_colunas(pasta / "prova_em_colunas.pdf")
    gabarito_com_notas(pasta / "gabarito_com_notas.pdf")
    print(pasta)
