"""Prova e comunicado inventados em PDF com a diagramação da CEV-UECE. Tudo aqui é inventado,
inclusive os nomes da lista de candidatos.

A prova (caderno "Gabarito 1"), para o leitor aprender a lidar:

- capa com "NÚMERO DO GABARITO: 1" e instruções numeradas ("1.", "2.", "3."), que ficam de fora;
- duas colunas; "01." em negrito no começo do enunciado; alternativas "A)" a "D)";
- questão 1 com uma lista "1. ... 2. ..." em negrito, só 7 pontos à direita do número da questão;
- um quadro "R A S C U N H O" no meio da prova, entre a questão 2 e a 3, que não encerra a prova
  nem entra na alternativa de cima;
- questão 4 com uma lista "1. 2. 3." sem o zero, na mesma margem dos números das questões ("01.",
  "04."), que não interrompe as questões.

O comunicado de gabarito definitivo:

- página 1: o texto do comunicado, que fala do "gabarito 3" no meio de uma frase;
- página 2: a lista (inventada) de candidatos, que não pode ser guardada;
- página 3: "CÓDIGO 1:" e "AGENTE DE NUVENS" acima de "GABARITO 1 – DEFINITIVO (APÓS RECURSOS)", a
  fila de números e embaixo a de respostas, com "Nula"; uma observação em maiúsculas ("A RESPOSTA
  DA QUESTÃO 4 FOI ALTERADA..."); o gabarito 2 do mesmo cargo; "Fiscal de Chuva - Gabarito 1 (após
  recursos)" com 10 questões em duas filas; e um "GABARITO 1 – PRELIMINAR" que não vale.

Usa a fonte DejaVu do sistema. Para gerar os PDFs:

    .venv/bin/python -m testes.prova_uece_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

from testes.prova_nucepe_em_pdf import ALTURA, LARGURA, NEGRITO, NORMAL, Diagramador, disponivel  # noqa: F401


def respostas_certas():
    """Caderno 1 do Agente de Nuvens: número -> letra; None na anulada (2)."""
    return {1: "B", 2: None, 3: "D", 4: "A", 5: "C"}


def respostas_do_fiscal():
    return {1: "A", 2: "B", 3: "C", 4: "D", 5: "A", 6: "B", 7: "C", 8: "D", 9: "A", 10: "B"}


class DiagramadorUece(Diagramador):
    def capa(self):
        p = self.doc.new_page(width=LARGURA, height=ALTURA)
        self._fontes(p)
        p.insert_text((150, 50), "COMISSÃO DE CONCURSOS INVENTADOS", fontname="dvb", fontsize=12)
        p.insert_text((120, 80), "CONCURSO PÚBLICO DE VILA INVENTADA – AGENTE DE NUVENS", fontname="dvb", fontsize=11)
        p.insert_text((360, 120), "NÚMERO DO GABARITO: 1", fontname="dvb", fontsize=12)
        y = 160
        for numero, linha in (("1.", "Confira se este caderno tem 5 questões inventadas."),
                              ("2.", "Marque o número do gabarito na folha de respostas."),
                              ("3.", "Cada questão tem uma só resposta.")):  # fmt: skip
            p.insert_text((43, y), numero, fontname="dvb", fontsize=9)
            p.insert_text((60, y), linha, fontname="dvs", fontsize=9)
            y += 14
        p.insert_text((295, 815), "1", fontname="dvs", fontsize=9)

    def rascunho(self):
        """O quadro de rascunho que a CEV-UECE põe no meio da prova."""
        self.y += 10
        self.pagina.draw_rect(pymupdf.Rect(self.x, self.y, self.x + 240, self.y + 120), color=(0, 0, 0), width=1)
        self.pagina.insert_text((self.x + 80, self.y + 16), "R A S C U N H O", fontname="dvb", fontsize=10)
        self.y += 130


def prova(caminho):
    d = DiagramadorUece()
    d.questao(1, "Sobre as nuvens de Vila Inventada, considere as afirmações:")
    d.lista_numerada(["As nuvens chovem às terças.", "As nuvens são verdes."], recuo=7)
    d.escrever("Está correto o que se afirma em")
    d.alternativas(["1 e 2.", "1 apenas.", "2 apenas.", "nenhuma delas."], letras="ABCD")
    d.questao(2, "Quantas nuvens inventadas cabem numa caixa de chuva?")
    d.alternativas(["Uma.", "Duas.", "Três.", "Quatro."], letras="ABCD")
    d.rascunho()
    d.nova_pagina()
    d.questao(3, "Qual é a cor do relógio da praça de Vila Inventada?")
    d.alternativas(["Azul.", "Verde.", "Preta.", "Branca."], letras="ABCD")
    d.questao(4, "Numere a segunda coluna de acordo com a primeira, sobre as feiras inventadas:")
    d.lista_numerada(["Feira de nuvens;", "Feira de chuva;", "Feira de vento."], recuo=0)
    d.escrever("A sequência correta, de cima para baixo, é:")
    d.alternativas(["1, 2, 3.", "3, 2, 1.", "2, 1, 3.", "1, 3, 2."], letras="ABCD")
    d.questao(5, "Quem guarda as chaves do coreto inventado?")
    d.alternativas(["O padeiro.", "A professora.", "O guarda de nuvens.", "Ninguém."], letras="ABCD")
    caminho = Path(caminho)
    d.doc.save(caminho)
    return caminho


def _pagina(doc):
    p = doc.new_page(width=LARGURA, height=ALTURA)
    p.insert_font(fontname="dvs", fontfile=str(NORMAL))
    p.insert_font(fontname="dvb", fontfile=str(NEGRITO))
    p.insert_text((200, 40), "Comissão de Concursos Inventados", fontname="dvs", fontsize=9)
    return p


def _tabela(p, y, respostas, x0=60, passo=24, por_fila=20):
    """Fila de números e, embaixo, a fila de respostas; "Nula" na anulada. Devolve o y depois dela."""
    itens = sorted(respostas.items())
    for inicio in range(0, len(itens), por_fila):
        for k, (numero, letra) in enumerate(itens[inicio:inicio + por_fila]):
            x = x0 + k * passo
            p.insert_text((x, y), f"{numero:02d}", fontname="dvb", fontsize=9)
            valor = "Nula" if letra is None else letra
            p.insert_text((x + (0 if letra is None else 3), y + 12), valor, fontname="dvs", fontsize=9)
        y += 30
    return y


def comunicado(caminho):
    doc = pymupdf.open()
    p = _pagina(doc)
    p.insert_text((60, 90), "Comunicado Nº 99/2026, de 20/06/2026", fontname="dvb", fontsize=11)
    p.insert_text((60, 110), "Dispõe sobre o resultado da análise dos recursos e os gabaritos oficiais definitivos.", fontname="dvs", fontsize=9)
    p.insert_text((60, 125), "O gabarito 3 do cargo de Agente de Nuvens foi corrigido pela comissão inventada.", fontname="dvs", fontsize=9)
    p = _pagina(doc)
    p.insert_text((60, 90), "RELAÇÃO DOS CANDIDATOS", fontname="dvb", fontsize=11)
    for k, nome in enumerate(["Fulano Inventado de Tal", "Beltrana Inventada da Silva", "Sicrano Inventado Souza"]):
        p.insert_text((60, 115 + 14 * k), f"{nome}    01/01/1990    Habilitado", fontname="dvs", fontsize=9)
    p = _pagina(doc)
    p.insert_text((150, 70), "ANEXO I DO COMUNICADO Nº 99/2026, DE 20/06/2026", fontname="dvb", fontsize=10)
    p.insert_text((60, 88), "Gabaritos Oficiais Definitivos das Provas Objetivas do Concurso de Vila Inventada.", fontname="dvs", fontsize=9)
    p.insert_text((60, 115), "CÓDIGO 1:", fontname="dvb", fontsize=10)
    p.insert_text((60, 129), "AGENTE DE NUVENS", fontname="dvb", fontsize=10)
    p.insert_text((180, 150), "GABARITO 1 – DEFINITIVO (APÓS RECURSOS)", fontname="dvb", fontsize=10)
    y = _tabela(p, 165, respostas_certas())
    p.insert_text((60, y), "A RESPOSTA DA QUESTÃO 4 FOI ALTERADA DE B PARA A.", fontname="dvb", fontsize=9)
    p.insert_text((180, y + 25), "GABARITO 2 – DEFINITIVO (APÓS RECURSOS)", fontname="dvb", fontsize=10)
    y = _tabela(p, y + 40, {1: "C", 2: None, 3: "A", 4: "B", 5: "D"})
    p.insert_text((60, y + 15), "Fiscal de Chuva - Gabarito 1 (após recursos)", fontname="dvb", fontsize=10)
    y = _tabela(p, y + 30, respostas_do_fiscal(), por_fila=5)
    p.insert_text((180, y + 15), "GABARITO 1 – PRELIMINAR", fontname="dvb", fontsize=10)
    _tabela(p, y + 30, {1: "E", 2: "E", 3: "E", 4: "E", 5: "E"})
    p = _pagina(doc)
    p.insert_text((60, 90), "Professor de Linguagens e Nuvens - Português e Inglês", fontname="dvb", fontsize=10)  # em letras normais
    p.insert_text((60, 104), "Gabarito 1 Definitivo (após recursos)", fontname="dvb", fontsize=10)
    y = _tabela(p, 119, {1: "D", 2: "D", 3: "D", 4: "D", 5: "D"})
    p.insert_text((60, y + 10), "Os demais questionamentos foram considerados improcedentes pela comissão.", fontname="dvs", fontsize=9)
    p.insert_text((60, y + 35), "Gabarito 1 Definitivo (após recursos)", fontname="dvb", fontsize=10)  # sem nome: de outro cargo
    _tabela(p, y + 50, {1: "B", 2: "B", 3: "B", 4: "B", 5: "B"})
    p = _pagina(doc)
    p.insert_text((60, 90), "RESULTADO DA 1ª FASE", fontname="dvb", fontsize=11)
    p.insert_text((60, 115), "Fulano Inventado de Tal    01/01/1990    Aprovado", fontname="dvs", fontsize=9)
    caminho = Path(caminho)
    doc.save(caminho)
    return caminho


if __name__ == "__main__":
    pasta = Path(sys.argv[1])
    pasta.mkdir(parents=True, exist_ok=True)
    print(prova(pasta / "prova-uece-inventada.pdf"), comunicado(pasta / "comunicado-uece-inventado.pdf"))
