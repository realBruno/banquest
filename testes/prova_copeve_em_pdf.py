"""Prova e gabarito inventados em PDF com a diagramação da COPEVE-UFAL. Tudo aqui é inventado.

A prova tem, para o leitor aprender a lidar:

- capa com o órgão em letras grandes ("PREFEITURA MUNICIPAL DE VILA INVENTADA"), o cargo
  ("7. ANALISTA DE NUVENS") e instruções numeradas ("1. Este Caderno..."), que ficam de fora;
- uma página só de instruções, que fica de fora;
- duas colunas; no alto de toda página o concurso e "Prova Tipo 1", embaixo o cargo e o número da página;
- seções em negrito, maiores que o texto ("PORTUGUÊS", "RACIOCÍNIO LÓGICO");
- "QUESTÃO 01 ____" em negrito; alternativas "A)" a "E)" com a letra em negrito;
- questão 1 com o comando num fundo cinza feito de faixas de 12 pontos, cada uma em dois pedaços
  (como sai do "Microsoft Print to PDF"): o texto por cima é texto;
- questão 2 com o traço do "QUESTÃO 02 ____" partido em dois pedaços, o segundo sozinho;
- questão 3 com uma alternativa de duas linhas;
- depois da questão 6, a prova dissertativa ("PROVA DISSERTATIVA", temas numerados) e o caderno de
  rascunho, que ficam de fora.

O gabarito tem uma página por cargo ("CARGO: 7. ANALISTA DE NUVENS"), com uma coluna por tipo de
prova ("TIPO 1", "TIPO 2"); "NULA" na questão anulada; um espaço solto um pouco acima da linha da questão 4; "B*" na questão 5 do tipo 1
(resposta alterada depois dos recursos), com a nota "*Alteração de gabarito" no fim. Outra página vale para dois cargos
("CARGOS: 8. AUXILIAR DE CHUVA / 9. AUXILIAR DE VENTO") e só tem o tipo 1.

Usa a fonte DejaVu do sistema. Para gerar os PDFs:

    .venv/bin/python -m testes.prova_copeve_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

LARGURA, ALTURA = 595, 842
COLUNAS = (28, 305)
LARGURA_DA_COLUNA = 262
FONTES = Path("/usr/share/fonts/truetype/dejavu")
NORMAL, NEGRITO = FONTES / "DejaVuSans.ttf", FONTES / "DejaVuSans-Bold.ttf"


def disponivel():
    return NORMAL.is_file() and NEGRITO.is_file()


def respostas_certas():
    """Tipo 1 do cargo 7: número -> letra; None na anulada (4)."""
    return {1: "C", 2: "A", 3: "E", 4: None, 5: "B", 6: "D"}


def respostas_do_tipo_2():
    return {1: "A", 2: "E", 3: None, 4: "C", 5: "D", 6: "B"}


def respostas_dos_auxiliares():
    return {1: "B", 2: "B", 3: "A", 4: "D", 5: "E", 6: "C"}


class Diagramador:
    def __init__(self):
        self.doc = pymupdf.open()
        self.capa()
        self.instrucoes()
        self.paginas = 0
        self.nova_pagina()

    def _fontes(self, pagina):
        pagina.insert_font(fontname="dvs", fontfile=str(NORMAL))
        pagina.insert_font(fontname="dvb", fontfile=str(NEGRITO))

    def capa(self):
        p = self.doc.new_page(width=LARGURA, height=ALTURA)
        self._fontes(p)
        p.insert_text((40, 60), "PREFEITURA MUNICIPAL DE VILA INVENTADA", fontname="dvb", fontsize=20)
        p.insert_text((133, 110), "Cargo (Nível Médio – NM):", fontname="dvb", fontsize=10)
        p.insert_text((40, 130), "PROVA TIPO", fontname="dvb", fontsize=9)
        p.insert_text((300, 135), "7. ANALISTA DE NUVENS", fontname="dvb", fontsize=13)
        p.insert_text((200, 200), "CADERNO DE QUESTÕES", fontname="dvb", fontsize=12)
        p.insert_text((230, 240), "INSTRUÇÕES GERAIS", fontname="dvb", fontsize=10)
        y = 265
        for linha in ("1. Este Caderno de Questões somente deverá ser aberto quando autorizado.",
                      "2. Confira se o tipo da prova é o mesmo da Folha de Respostas inventada.",
                      "3. A prova inventada tem 6 questões objetivas e uma dissertativa."):  # fmt: skip
            p.insert_text((60, y), linha, fontname="dvs", fontsize=9)
            y += 15

    def instrucoes(self):
        p = self.doc.new_page(width=LARGURA, height=ALTURA)
        self._fontes(p)
        y = 100
        for linha in ("4. Marque só uma alternativa em cada questão.", "5. Não haverá substituição da Folha de Respostas."):
            p.insert_text((60, y), linha, fontname="dvs", fontsize=9)
            y += 15

    def nova_pagina(self):
        self.pagina = self.doc.new_page(width=LARGURA, height=ALTURA)
        self._fontes(self.pagina)
        self.paginas += 1
        self.pagina.insert_text((150, 25), "CONCURSO PÚBLICO DO MUNICÍPIO DE VILA INVENTADA", fontname="dvb", fontsize=9)
        self.pagina.insert_text((480, 25), "Prova Tipo 1", fontname="dvs", fontsize=9)
        self.pagina.insert_text((40, 815), "NM – 7. ANALISTA DE NUVENS", fontname="dvs", fontsize=8)
        self.pagina.insert_text((558, 815), str(self.paginas), fontname="dvb", fontsize=8)
        self.coluna, self.y = 0, 45

    def proxima_coluna(self):
        if self.coluna == 0:
            self.coluna, self.y = 1, 45
        else:
            self.nova_pagina()

    @property
    def x(self):
        return COLUNAS[self.coluna]

    def escrever(self, texto, tamanho=9, negrito=False, recuo=0):
        fonte = pymupdf.Font(fontfile=str(NEGRITO if negrito else NORMAL))
        cabe = LARGURA_DA_COLUNA - recuo
        linhas, atual = [], ""
        for palavra in texto.split(" "):
            tentativa = f"{atual} {palavra}" if atual else palavra
            if atual and fonte.text_length(tentativa, fontsize=tamanho) > cabe:
                linhas.append(atual)
                atual = palavra
            else:
                atual = tentativa
        for linha in linhas + [atual]:
            if self.y + tamanho * 1.3 > 790:
                self.proxima_coluna()
            self.pagina.insert_text((self.x + recuo, self.y + tamanho), linha, fontname="dvb" if negrito else "dvs", fontsize=tamanho)
            self.y += tamanho * 1.33

    def secao(self, titulo):
        self.y += 6
        self.escrever(titulo, tamanho=16, negrito=True, recuo=60)
        self.y += 6

    def marcador(self, numero, partido=False):
        self.y += 10
        if partido:  # o traço sai em dois pedaços, e o segundo fica sozinho
            self.pagina.insert_text((self.x, self.y + 11), f"QUESTÃO {numero:02d} ____________", fontname="dvb", fontsize=11)
            self.pagina.insert_text((self.x + 180, self.y + 11), "______________", fontname="dvb", fontsize=11)
            self.y += 11 * 1.33
        else:
            self.escrever(f"QUESTÃO {numero:02d} ______________________", tamanho=11, negrito=True)
        self.y += 4

    def alternativas(self, textos):
        fonte = pymupdf.Font(fontfile=str(NEGRITO))
        for letra, texto in zip("ABCDE", textos):
            if self.y + 12 > 790:
                self.proxima_coluna()
            self.pagina.insert_text((self.x, self.y + 9), f"{letra})", fontname="dvb", fontsize=9)
            antes = self.y
            self.escrever(texto, recuo=fonte.text_length(f"{letra}) ", fontsize=9))
            if self.y == antes:
                self.y += 12
            self.y += 2

    def fundo_cinza(self, linhas):
        """Comando num fundo cinza: uma faixa de 12 pontos por linha, cada faixa em dois retângulos."""
        emenda = self.x + 188
        for k in range(len(linhas)):
            for x0, x1 in ((self.x - 1, emenda), (emenda, self.x + LARGURA_DA_COLUNA + 2)):
                self.pagina.draw_rect(pymupdf.Rect(x0, self.y + 12 * k, x1, self.y + 12 * (k + 1)), color=None, fill=(0.85, 0.85, 0.85))
        for k, linha in enumerate(linhas):
            self.pagina.insert_text((self.x, self.y + 12 * k + 9), linha, fontname="dvs", fontsize=9)
        self.y += 12 * len(linhas) + 3


def prova(caminho):
    d = Diagramador()
    d.secao("PORTUGUÊS")
    d.marcador(1)
    d.escrever("Vila Inventada tem uma praça redonda, um coreto azul e um relógio que adianta cinco minutos por dia.")
    d.fundo_cinza(["Considerando o texto, assinale a alternativa", "que descreve corretamente o relógio da praça."])
    d.alternativas(["Atrasa cinco minutos por dia.", "Fica dentro do coreto.", "Adianta cinco minutos por dia.",
                    "Foi trocado no domingo.", "Toca às seis horas."])  # fmt: skip
    d.marcador(2, partido=True)
    d.escrever("No texto, a palavra “coreto” designa uma construção")
    d.alternativas(["em praça pública.", "dentro de igrejas.", "no alto de torres.", "embaixo da terra.", "sobre o rio."])
    d.marcador(3)
    d.escrever("Assinale a alternativa em que a palavra está escrita corretamente.")
    d.alternativas(["Excessão.", "Previlégio.", "Beneficiente.",
                    "Paralização, conforme o uso inventado da gramática de Vila Inventada, que é muito antiga.",
                    "Exceção."])  # fmt: skip
    d.marcador(4)
    d.escrever("Quantas sílabas tem a palavra inventada “nuvolário”?")
    d.alternativas(["Duas.", "Três.", "Quatro.", "Cinco.", "Seis."])
    d.proxima_coluna()
    d.secao("RACIOCÍNIO LÓGICO")
    d.marcador(5)
    d.escrever("Se todas as nuvens são brancas e esta é uma nuvem, então ela é")
    d.alternativas(["cinza.", "branca.", "azul.", "verde.", "preta."])
    d.marcador(6)
    d.escrever("Quantas nuvens inventadas cabem numa caixa vazia de chuva?")
    d.alternativas(["Zero.", "Uma.", "Duas.", "Três.", "Quatro."])
    d.nova_pagina()
    d.escrever("PROVA DISSERTATIVA", tamanho=14, negrito=True, recuo=100)
    d.escrever("Temas para sorteio:", negrito=True)
    d.escrever("1. A formação das nuvens inventadas.")
    d.escrever("2. O relógio da praça e o tempo das cidades.")
    d.nova_pagina()
    d.escrever("CADERNO DE RASCUNHO", tamanho=14, negrito=True, recuo=100)
    caminho = Path(caminho)
    d.doc.save(caminho)
    return caminho


def _pagina_do_gabarito(doc, cargo, tipos):
    p = doc.new_page(width=LARGURA, height=ALTURA)
    p.insert_font(fontname="dvs", fontfile=str(NORMAL))
    p.insert_font(fontname="dvb", fontfile=str(NEGRITO))
    p.insert_text((200, 30), "Universidade Federal Inventada - UFI", fontname="dvs", fontsize=9)
    p.insert_text((150, 80), "CONCURSO PÚBLICO DO MUNICÍPIO DE VILA INVENTADA - EDITAL Nº 001/2026", fontname="dvb", fontsize=9)
    p.insert_text((240, 110), "GABARITO DEFINITIVO", fontname="dvb", fontsize=10)
    p.insert_text((150, 140), cargo, fontname="dvb", fontsize=10)
    largura = LARGURA / (len(tipos) + 1)
    for k, (tipo, respostas) in enumerate(sorted(tipos.items())):
        meio = largura * (k + 1)
        p.insert_text((meio - 15, 170), f"TIPO {tipo}", fontname="dvb", fontsize=9)
        p.insert_text((meio - 60, 190), "QUESTÃO", fontname="dvb", fontsize=8)
        p.insert_text((meio + 10, 190), "GABARITO", fontname="dvb", fontsize=8)
        for linha, (numero, letra) in enumerate(sorted(respostas.items())):
            y = 210 + 15 * linha
            p.insert_text((meio - 45, y), str(numero), fontname="dvs", fontsize=9)
            alterada = tipo == 1 and numero == 5  # "B*": resposta alterada depois dos recursos
            p.insert_text((meio + 25, y), (letra or "NULA") + ("*" if alterada else ""), fontname="dvs", fontsize=9)
            if numero == 4:  # um espaço solto, um pouco acima da linha (há desses nos gabaritos de verdade)
                p.insert_text((meio + 60, y - 2), " ", fontname="dvs", fontsize=9)
    p.insert_text((40, 780), "*Alteração de gabarito", fontname="dvs", fontsize=8)
    p.insert_text((230, 800), "Provas Objetivas aplicadas em 10/05/2026", fontname="dvs", fontsize=8)


def gabarito(caminho):
    doc = pymupdf.open()
    _pagina_do_gabarito(doc, "CARGO: 7. ANALISTA DE NUVENS", {1: respostas_certas(), 2: respostas_do_tipo_2()})
    _pagina_do_gabarito(doc, "CARGOS: 8. AUXILIAR DE CHUVA / 9. AUXILIAR DE VENTO", {1: respostas_dos_auxiliares()})
    caminho = Path(caminho)
    doc.save(caminho)
    return caminho


if __name__ == "__main__":
    pasta = Path(sys.argv[1])
    pasta.mkdir(parents=True, exist_ok=True)
    print(prova(pasta / "prova-copeve-inventada.pdf"), gabarito(pasta / "gabarito-copeve-inventado.pdf"))
