"""Prova inventada em PDF, diagramada como as provas de banca: cabeçalho, rodapé, uma ou duas colunas.

Tudo aqui é inventado. Serve para testar o leitor de PDF sem usar prova de verdade.

- 40 questões de 5 alternativas; "Língua Portuguesa" de 1 a 20 e "Matemática das Nuvens" de 21 a 40.
- O texto "A biblioteca de Vila Inventada" vale para as questões 1 a 5 (aviso "ATENÇÃO").
- A 6 tem uma figura (um gráfico desenhado) entre dois parágrafos do enunciado.
- A 7 tem palavra em negrito sublinhado e palavra em itálico; a 8 tem itens I, II e III.
- As alternativas da 10 são longas e quebram em mais de uma linha.

Para gerar os PDFs numa pasta:

    .venv/bin/python -m testes.prova_em_pdf PASTA
"""

import re
import sys
from pathlib import Path

import pymupdf

ORGAO = "PREFEITURA DE VILA INVENTADA"
CARGO = "ANALISTA DE NUVENS"
TURNO = "MANHÃ"
LARGURA, ALTURA = 595, 842
UMA_COLUNA = [(43, 555)]
DUAS_COLUNAS = [(43, 288), (312, 555)]
FONTES = {(False, False): "helv", (True, False): "hebo", (False, True): "heit", (True, True): "hebo"}
_MEDIDAS = {nome: pymupdf.Font(nome) for nome in set(FONTES.values())}


def largura(texto, fonte, tamanho):
    # pymupdf.get_text_length erra a largura das letras acentuadas; a fonte em si mede certo.
    return _MEDIDAS[fonte].text_length(texto, fontsize=tamanho)

AVISO = "ATENÇÃO: O texto a seguir se refere às cinco próximas questões."
TITULO_DO_TEXTO = "A biblioteca de Vila Inventada"
PARAGRAFOS_DO_TEXTO = [
    "A biblioteca de Vila Inventada abre às nove horas. Na entrada, um relógio sem ponteiros avisa os leitores"
    " de que ali o tempo é outro, e ninguém reclama quando a leitura passa da hora do almoço.",
    "Quem devolve um livro atrasado paga a multa em histórias: uma para cada dia. A bibliotecária anota todas"
    " num caderno azul, que já tem mais páginas do que qualquer livro da estante.",
]
FONTE_DO_TEXTO = "(Crônica inventada para os testes.)"
CORES = ["azul", "verde", "amarela", "vermelha", "branca"]


def questoes():
    """[(número, seção, [parágrafos do enunciado], [alternativas], figura?)]."""
    lista = []
    for n in range(1, 41):
        secao = "Língua Portuguesa" if n <= 20 else "Matemática das Nuvens"
        figura = False
        if n <= 5:
            enunciado = [f"Segundo o texto, a informação número {n} que aparece na crônica é"]
            alternativas = ["o horário da biblioteca.", "o relógio da entrada.", "a multa por atraso.", "o caderno azul.",
                            "a estante cheia."]  # fmt: skip
        elif n == 6:
            enunciado = ["O gráfico a seguir mostra os empréstimos da biblioteca em cada dia da semana.",
                         "Segundo o gráfico, o dia com mais empréstimos foi"]  # fmt: skip
            alternativas = ["segunda-feira.", "terça-feira.", "quarta-feira.", "quinta-feira.", "sexta-feira."]
            figura = True
        elif n == 7:
            enunciado = ["Assinale a frase em que a palavra **__não__** está empregada no sentido *figurado*."]
            alternativas = ["A nuvem não choveu.", "O relógio não anda.", "A multa não pesa.", "O livro não fala.",
                            "A estante não dorme."]  # fmt: skip
        elif n == 8:
            enunciado = ["Avalie as afirmativas a seguir sobre o regulamento inventado.",
                         "I. O leitor pode levar três livros.", "II. A multa é paga em histórias.",
                         "III. O caderno azul fica na entrada.", "Está correto o que se afirma em"]  # fmt: skip
            alternativas = ["I, apenas.", "II, apenas.", "III, apenas.", "I e II, apenas.", "I, II e III."]
        elif n == 10:
            enunciado = ["Assinale a opção que resume corretamente a ideia central do segundo parágrafo da crônica."]
            alternativas = [f"A multa por atraso é paga com histórias, e a bibliotecária guarda todas elas num caderno"
                            f" {cor} que cresce mais do que os livros da estante principal." for cor in CORES]  # fmt: skip
        elif n <= 20:
            enunciado = [f"Na frase inventada número {n}, a palavra destacada exerce a função de"]
            alternativas = ["sujeito.", "objeto direto.", "objeto indireto.", "adjunto adverbial.", "predicativo."]
        else:
            enunciado = [f"Uma nuvem despeja {n * 10} litros de chuva em {n - 15} minutos. Mantido o ritmo, a bandeira"
                         f" hasteada ao fim de uma hora será"]  # fmt: skip
            alternativas = [f"{cor}, com {n * 10 + i * 5} litros." for i, cor in enumerate(CORES)]
        lista.append((n, secao, enunciado, alternativas, figura))
    return lista


def gabarito_certo():
    return {n: "ABCDE"[(n * 3) % 5] for n in range(1, 41)}


def _palavras(texto):
    """Texto com marcas -> [(palavra, negrito, itálico, sublinhado)]. A pontuação colada numa palavra
    com marca (como em "*figurado*.") fica sem marca, grudada nela."""
    saida = []
    for pedaco in re.split(r"(\*\*__.+?__\*\*|\*\*.+?\*\*|__.+?__|\*.+?\*)", texto):
        if not pedaco:
            continue
        negrito = pedaco.startswith("**")
        sublinhado = pedaco.startswith(("__", "**__"))
        italico = pedaco.startswith("*") and not negrito
        miolo = pedaco.strip("*_") if negrito or italico or sublinhado else pedaco
        palavras = miolo.split()
        if saida and palavras and not miolo[0].isspace() and not (negrito or italico or sublinhado):
            saida[-1] = (saida[-1][0], saida[-1][1], saida[-1][2], saida[-1][3], palavras.pop(0))
        saida += [(p, negrito, italico, sublinhado, "") for p in palavras]
    return saida


class Diagramador:
    def __init__(self, colunas, cargo=CARGO):
        self.cargo = cargo
        self.doc = pymupdf.open()
        self.colunas = colunas
        self.pagina = None
        self.nova_pagina()

    def nova_pagina(self):
        self.pagina = self.doc.new_page(width=LARGURA, height=ALTURA)
        numero = len(self.doc)
        self.pagina.insert_text((43, 40), ORGAO, fontname="hebo", fontsize=10)
        self.pagina.insert_text((440, 40), "BANCA FICTÍCIA", fontname="hebo", fontsize=10)
        self.pagina.draw_line((43, 48), (555, 48), width=1)
        self.pagina.insert_text((43, 812), f"{self.cargo} - {TURNO}", fontname="helv", fontsize=8)
        self.pagina.insert_text((440, 812), f"TIPO 1 - PÁGINA {numero}", fontname="helv", fontsize=8)
        self.coluna, self.y = 0, 80

    def _lugar(self, altura):
        if self.y + altura > 770:
            if self.coluna + 1 < len(self.colunas):
                self.coluna, self.y = self.coluna + 1, 80
            else:
                self.nova_pagina()

    def espaco(self, altura):
        self.y += altura

    def linha(self, palavras, tamanho=9, recuo=0):
        self._lugar(tamanho * 1.3)
        x = self.colunas[self.coluna][0] + recuo
        base = self.y + tamanho
        for k, (palavra, negrito, italico, sublinhado, colado) in enumerate(palavras):
            fonte = FONTES[negrito, italico]
            self.pagina.insert_text((x, base), palavra, fontname=fonte, fontsize=tamanho)
            medida = largura(palavra, fonte, tamanho)
            if sublinhado:
                self.pagina.draw_line((x, base + 1.5), (x + medida, base + 1.5), width=0.6)
            x += medida
            fim = colado + ("" if k == len(palavras) - 1 else " ")
            if fim:
                self.pagina.insert_text((x, base), fim, fontname="helv", fontsize=tamanho)
                x += largura(fim, "helv", tamanho)
        self.y += tamanho * 1.3

    def paragrafo(self, texto, tamanho=9, primeira=0, resto=0, negrito=False):
        palavras = [(p, n or negrito, i, s, c) for p, n, i, s, c in _palavras(texto)]
        x0, x1 = self.colunas[self.coluna]
        cabe = x1 - x0
        atual, recuo = [], primeira
        espaco = largura(" ", "helv", tamanho)
        usado = 0
        for p in palavras:
            w = largura(p[0], FONTES[p[1], p[2]], tamanho)
            if atual and recuo + usado + w > cabe:
                self.linha(atual, tamanho, recuo)
                atual, usado, recuo = [], 0, resto
            atual.append(p)
            usado += w + espaco
        if atual:
            self.linha(atual, tamanho, recuo)

    def figura(self, altura=90):
        self._lugar(altura + 6)
        x0 = self.colunas[self.coluna][0] + 20
        topo, base = self.y + 3, self.y + altura
        self.pagina.draw_line((x0, topo), (x0, base), width=0.8)
        self.pagina.draw_line((x0, base), (x0 + 180, base), width=0.8)
        for k, valor in enumerate([30, 55, 70, 40, 25]):
            self.pagina.draw_rect(pymupdf.Rect(x0 + 10 + k * 34, base - valor, x0 + 34 + k * 34, base), color=(0, 0, 0), fill=(0.6, 0.6, 0.6))
        self.pagina.draw_circle((x0 + 160, topo + 12), 6, color=(0, 0, 0))
        self.y += altura + 6

    def guardar(self, caminho):
        self.doc.save(caminho)


def prova(caminho, colunas=UMA_COLUNA, cargo=CARGO):
    d = Diagramador(colunas, cargo)
    secao = None
    for n, nome, enunciado, alternativas, figura in questoes():
        if nome != secao:
            if secao is not None:
                d.espaco(10)
            d.paragrafo(nome, tamanho=14, negrito=True)
            d.espaco(6)
            secao = nome
        if n == 1:
            d.paragrafo(AVISO)
            d.espaco(6)
            d.paragrafo(TITULO_DO_TEXTO, negrito=True)
            for p in PARAGRAFOS_DO_TEXTO:
                d.paragrafo(p, primeira=14)
            d.paragrafo(FONTE_DO_TEXTO, tamanho=7)
            d.espaco(8)
        d.paragrafo(f"**{n}**")
        for k, p in enumerate(enunciado):
            if k:
                d.espaco(5 if not p.startswith(("I", "II", "III")) or k == 1 else 0)
            if figura and k == 1:
                d.figura()
            d.paragrafo(p)
        for letra, a in zip("ABCDE", alternativas):
            d.paragrafo(f"({letra}) {a}", resto=14)
        d.espaco(8)
    d.guardar(caminho)
    return caminho


def gabarito(caminho, respostas=None, faltando=(), anuladas=(), cargos=("Analista de Nuvens",), deslocar_cargo=None):
    """Gabarito com o tipo 1 e o tipo 2 de cada cargo. O tipo 2 tem outra ordem de respostas.
    `deslocar_cargo`: {cargo: n}, para um cargo ter outras respostas (todas n letras adiante)."""
    deslocar_cargo = deslocar_cargo or {}
    respostas = respostas or gabarito_certo()
    doc = pymupdf.open()
    pagina = doc.new_page(width=LARGURA, height=ALTURA)
    pagina.insert_text((43, 50), ORGAO, fontname="hebo", fontsize=11)
    pagina.insert_text((43, 66), "GABARITO DEFINITIVO DAS PROVAS APLICADAS EM 10/05/2026", fontname="helv", fontsize=10)
    y = 100
    for cargo, tipo, deslocar in [(c, t, d) for c in cargos for t, d in ((1, 0), (2, 1))]:
        if y > 560:
            pagina, y = doc.new_page(width=LARGURA, height=ALTURA), 60
        pagina.insert_text((43, y), f"{cargo} - {tipo} - Turno Manhã", fontname="hebo", fontsize=10)
        y += 16
        for bloco in range(2):
            for k in range(20):
                n = bloco * 20 + k + 1
                if n in faltando:
                    continue
                letra = "*" if n in anuladas else "ABCDE"[("ABCDE".index(respostas[n]) + deslocar + deslocar_cargo.get(cargo, 0)) % 5]
                x = 60 + bloco * 70
                pagina.insert_text((x, y + k * 12), str(n), fontname="helv", fontsize=9)
                pagina.insert_text((x + 25, y + k * 12), letra, fontname="helv", fontsize=9)
        y += 20 * 12 + 20
    doc.save(caminho)
    return caminho


def so_imagem(caminho):
    """PDF escaneado: uma foto da página, sem texto."""
    doc = pymupdf.open()
    pagina = doc.new_page(width=LARGURA, height=ALTURA)
    foto = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 80), False)
    foto.clear_with(200)
    pagina.insert_image(pagina.rect, pixmap=foto)
    doc.save(caminho)
    return caminho


def main(destino):
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    prova(destino / "prova-uma-coluna.pdf")
    prova(destino / "prova-duas-colunas.pdf", DUAS_COLUNAS)
    gabarito(destino / "gabarito.pdf")


if __name__ == "__main__":
    main(sys.argv[1])
