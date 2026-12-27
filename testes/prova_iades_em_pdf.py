"""Prova inventada em PDF com a diagramação das provas da IADES. Tudo aqui é inventado.

O que ela tem, para o leitor aprender a lidar:

- capa sem questões (página 1), que fica de fora;
- "QUESTÃO N ____" em negrito, maior que o texto, às vezes no alto da página (o da questão 9 com
  mais que o dobro do tamanho do texto);
- marca-d'água "PROVA APLICADA" bem grande, cruzando a página;
- rodapé em negrito com código, cargo e tipo ("202 - ANALISTA DE NUVENS - TIPO "A"") e "Página N/M"
  (a fonte embutida não tem travessão nem aspas curvas; o leitor aceita os dois jeitos);
- título de seção em maiúsculas com "Questões de 1 a 6" logo abaixo;
- "Texto 1 para responder às questões de 1 a 3.", com o número das linhas na margem; "Texto 2"
  (questões 4 a 6) e "Texto 3" (10 a 12) no alto da página, que parecem cabeçalho repetido e não são;
- etiqueta em branco (invisível) com o nome de quem fez a questão, logo abaixo do número;
- alternativas curtas numa linha só ("(A) 0. (B) 1. ...") na questão 7;
- letras "(A)" separadas do texto e um pouco mais altas que ele na questão 8.

12 questões de 5 alternativas, em duas colunas. Para gerar os PDFs numa pasta:

    .venv/bin/python -m testes.prova_iades_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

LARGURA, ALTURA = 595, 842
COLUNAS = [(40, 287), (310, 557)]
CODIGO, CARGO = "202", "ANALISTA DE NUVENS"
TEXTO_1 = [  # uma linha da prova por item, para numerar as linhas na margem
    "A biblioteca de Vila Inventada abre às nove",
    "horas, e o relógio da entrada não tem ponteiros.",
    "Quem chega atrasado não perde nada: lá dentro,",
    "o tempo anda devagar, e os leitores sabem disso.",
    "A bibliotecária guarda num caderno azul as",
    "histórias que os leitores contam para pagar a",
    "multa. O caderno já tem mais páginas do que",
    "qualquer livro da estante, e ninguém reclama.",
    "No fim do ano, o caderno vai para a estante",
    "principal, ao lado dos livros mais emprestados.",
]


TEXTOS_CURTOS = {
    2: "As nuvens de Vila Inventada chovem sempre às terças-feiras, e o pluviômetro da praça marca tudo.",
    3: "O farol do porto inventado acende às seis e apaga quando o último barco volta para o cais.",
}


def questoes():
    """[(número, seção ou None, [linhas do enunciado], [alternativas])]."""
    lista = []
    for n in range(1, 13):
        secao = "CONHECIMENTOS BÁSICOS" if n == 1 else ("CONHECIMENTOS ESPECÍFICOS" if n == 7 else None)
        if n <= 3:
            enunciado = [f"De acordo com o texto, a informação número {n} sobre a biblioteca é"]
            alternativas = ["o horário de abertura.", "o relógio sem ponteiros.", "o caderno azul.", "a fila sem queixas.",
                            "a estante principal."]  # fmt: skip
        elif n == 7:
            enunciado = ["Quantas nuvens inventadas cabem numa caixa vazia de chuva?"]
            alternativas = ["0.", "1.", "2.", "3.", "4."]
        elif n == 8:
            enunciado = ["Assinale a alternativa que indica a cor da bandeira hasteada no dia de vento forte."]
            alternativas = ["Azul.", "Verde.", "Amarela.", "Vermelha.", "Branca."]
        else:
            enunciado = [f"Uma nuvem despeja {n * 10} litros de chuva em {n} minutos. Mantido o ritmo, em uma"
                         " hora ela despeja quantos litros?"]  # fmt: skip
            alternativas = [f"{n * 10 * 60 // n + k * 5} litros." for k in range(5)]
        lista.append((n, secao, enunciado, alternativas))
    return lista


def gabarito_certo():
    return {n: "ABCDE"[(n * 2) % 5] for n in range(1, 13)}


class Diagramador:
    def __init__(self, codigo=CODIGO, cargo=CARGO, tipo="A", autor=True):
        self.doc = pymupdf.open()
        self.rodape = f'{codigo} - {cargo} - TIPO "{tipo}"'
        self.autor = autor
        self.capa(codigo, cargo, tipo)
        self.nova_pagina()

    def capa(self, codigo, cargo, tipo):
        p = self.doc.new_page(width=LARGURA, height=ALTURA)
        p.insert_text((40, 90), "CONCURSO PÚBLICO DA PREFEITURA DE VILA INVENTADA", fontname="hebo", fontsize=14)
        p.insert_text((40, 130), f"Código {codigo}", fontname="hebo", fontsize=12)
        p.insert_text((40, 150), f'{cargo} - TIPO "{tipo}"', fontname="hebo", fontsize=12)
        p.insert_text((40, 200), "Leia as instruções antes de começar a prova.", fontname="helv", fontsize=10)

    def nova_pagina(self):
        self.pagina = self.doc.new_page(width=LARGURA, height=ALTURA)
        numero = len(self.doc)
        cinza = (0.8, 0.8, 0.8)
        self.pagina.insert_text((30, 470), "PROVA APLICADA", fontname="hebo", fontsize=72, color=cinza)
        self.pagina.draw_line((40, 790), (557, 790), width=0.8)
        self.pagina.insert_text((40, 805), self.rodape, fontname="hebo", fontsize=7)
        self.pagina.insert_text((505, 805), f"Página {numero}/5", fontname="helv", fontsize=7)
        self.coluna, self.y = 0, 40

    def _lugar(self, altura):
        if self.y + altura > 770:
            self.proxima_coluna()

    def proxima_coluna(self):
        if self.coluna == 0:
            self.coluna, self.y = 1, 40
        else:
            self.nova_pagina()

    def escrever(self, texto, tamanho=10, negrito=False, x=0, cor=(0, 0, 0)):
        """Escreve quebrando as linhas na largura da coluna."""
        fonte = "hebo" if negrito else "helv"
        cabe = COLUNAS[self.coluna][1] - COLUNAS[self.coluna][0] - x
        linhas, atual = [], ""
        for palavra in texto.split(" "):
            tentativa = f"{atual} {palavra}" if atual else palavra
            if atual and pymupdf.get_text_length(tentativa, fontname=fonte, fontsize=tamanho) > cabe:
                linhas.append(atual)
                atual = palavra
            else:
                atual = tentativa
        for linha in linhas + [atual]:
            self._lugar(tamanho * 1.4)
            x0 = COLUNAS[self.coluna][0] + x
            self.pagina.insert_text((x0, self.y + tamanho), linha, fontname=fonte, fontsize=tamanho, color=cor)
            self.y += tamanho * 1.4

    def marcador(self, n):
        self._lugar(60)
        if n == 9:  # bem grande, como nas provas de 2013: mais que o dobro do texto
            self.escrever(f"QUESTÃO {n} _______", tamanho=23, negrito=True)
        else:
            self.escrever(f"QUESTÃO {n} ________________", tamanho=14, negrito=True)
        if self.autor:
            self.escrever(f"Fulano Inventado {n}", cor=(1, 1, 1))  # invisível: branco sobre branco

    def texto_com_linhas(self):
        self.escrever("Texto 1 para responder às questões de 1 a 3.", negrito=True)
        self.y += 4
        for k, linha in enumerate(TEXTO_1, 1):
            if k % 5 == 0:
                self.pagina.insert_text((COLUNAS[self.coluna][0] - 12, self.y + 9), str(k), fontname="helv", fontsize=6)
            self.escrever(linha, tamanho=9)
        self.y += 8

    def alternativas(self, n, lista):
        if n == 7:
            self.escrever("  ".join(f"({letra}) {a}" for letra, a in zip("ABCDE", lista)))
            return
        for letra, a in zip("ABCDE", lista):
            if n == 8:  # a letra numa linha do PDF, o texto noutra, 3 pontos mais baixo
                self._lugar(14)
                x0 = COLUNAS[self.coluna][0]
                self.pagina.insert_text((x0, self.y + 10), f"({letra})", fontname="hebo", fontsize=10)
                self.pagina.insert_text((x0 + 26, self.y + 13), a, fontname="helv", fontsize=10)
                self.y += 16
            else:
                self.escrever(f"({letra}) {a}")


def prova(caminho, codigo=CODIGO, cargo=CARGO, tipo="A", autor=True):
    d = Diagramador(codigo, cargo, tipo, autor)
    for n, secao, enunciado, alternativas in questoes():
        if secao:
            if n > 1:
                d.proxima_coluna()
            d.escrever(secao, tamanho=10, negrito=True)
            d.escrever(f"Questões de {n} a {n + 5}")
            d.y += 6
        if n == 1:
            d.texto_com_linhas()
        if n in (4, 10):  # estas começam no alto de uma página nova
            d.nova_pagina()
        if n in (4, 10):  # aviso de texto no alto de duas páginas: parece cabeçalho repetido, e não é
            k, ate = (2, 6) if n == 4 else (3, 12)
            d.escrever(f"Texto {k} para responder às questões de {n} a {ate}.", negrito=True)
            d.escrever(TEXTOS_CURTOS[k], tamanho=9)
            d.y += 8
        d.marcador(n)
        for linha in enunciado:
            d.escrever(linha)
        d.y += 4
        d.alternativas(n, alternativas)
        d.y += 12
    d.doc.save(caminho)
    return caminho


def gabarito(caminho, cargos=((CODIGO, CARGO), ("203", "TÉCNICO DE MARÉS")), anuladas=(5,), respostas=None):
    """Gabarito de todos os cargos: tipo A e tipo B de cada um. O B tem as respostas em outra ordem."""
    respostas = respostas or gabarito_certo()
    doc = pymupdf.open()
    pagina = doc.new_page(width=LARGURA, height=ALTURA)
    pagina.insert_text((40, 50), "PREFEITURA DE VILA INVENTADA", fontname="hebo", fontsize=11)
    pagina.insert_text((40, 66), "GABARITO DEFINITIVO DAS PROVAS OBJETIVAS", fontname="helv", fontsize=10)
    y = 100
    for codigo, cargo in cargos:
        pagina.insert_text((40, y), f"{codigo} - {cargo}", fontname="hebo", fontsize=10)
        y += 16
        for tipo, deslocar in (("A", 0), ("B", 2)):
            pagina.insert_text((40, y), f'Prova Tipo "{tipo}"', fontname="hebo", fontsize=9)
            y += 14
            numeros = "  ".join(str(n) for n in range(1, 13))
            letras = "  ".join("#" if n in anuladas else "ABCDE"[("ABCDE".index(respostas[n]) + deslocar) % 5]
                               for n in range(1, 13))  # fmt: skip
            pagina.insert_text((40, y), numeros, fontname="helv", fontsize=9)
            pagina.insert_text((40, y + 12), letras, fontname="helv", fontsize=9)
            y += 34
    doc.save(caminho)
    return caminho


def gabarito_variado(caminho):
    """Gabarito com os outros jeitos de dizer o cargo: código entre parênteses, faixa de códigos, dois
    cargos na mesma linha, só o nome, o cargo e o tipo na mesma linha, e uma quebra de página
    ("Página 2") entre o tipo A e o tipo B."""
    doc = pymupdf.open()
    pagina = doc.new_page(width=LARGURA, height=ALTURA)
    pagina.insert_text((40, 50), "GABARITOS DEFINITIVOS DAS PROVAS OBJETIVAS", fontname="hebo", fontsize=10)
    pagina.insert_text((40, 64), "(Gabaritos divulgados em 1/6/2026)", fontname="helv", fontsize=9)
    y = 90
    blocos = [
        ("Enfermeiro de Nuvens (101)", "A", "ABCDEABCDEAB"),
        (None, "B", "BCDEABCDEABC"),
        ("220 a 228 - Auxiliar de Marés", "A", "CDEABCDEABCD"),
        ("Analista de Ventos (código 301) e Fiscal de Ventos (código 302)", "U", "DEABCDEABCDE"),
        ("Educação Física das Nuvens", "U", "EABCDEABCDEA"),
        ("401 - Guarda de Faróis - Prova Tipo", "A", "AABBCCDDEEAA"),  # o cargo e o tipo na mesma linha
        ("401 - Guarda de Faróis - Prova Tipo", "B", "BBCCDDEEAABB"),
        ("501 - Analista de Recursos Hídricos", "U", "CCDDEEAABBCC"),  # "Recursos" no nome do cargo
    ]
    for cabecalho, tipo, letras in blocos:
        if cabecalho and cabecalho.endswith("Tipo"):
            pagina.insert_text((40, y), f'{cabecalho} "{tipo}"', fontname="hebo", fontsize=10)
            y += 16
            pagina.insert_text((40, y + 14), "  ".join(str(n) for n in range(1, 13)), fontname="helv", fontsize=9)
            pagina.insert_text((40, y + 26), "  ".join(letras), fontname="helv", fontsize=9)
            y += 48
            continue
        if cabecalho:
            pagina.insert_text((40, y), cabecalho, fontname="hebo", fontsize=10)
            y += 16
        else:
            pagina = doc.new_page(width=LARGURA, height=ALTURA)
            pagina.insert_text((500, 30), "Página 2", fontname="helv", fontsize=8)
            y = 60
        pagina.insert_text((40, y), f'Prova Tipo "{tipo}"', fontname="hebo", fontsize=9)
        pagina.insert_text((40, y + 14), "  ".join(str(n) for n in range(1, 13)), fontname="helv", fontsize=9)
        pagina.insert_text((40, y + 26), "  ".join(letras), fontname="helv", fontsize=9)
        y += 48
    doc.save(caminho)
    return caminho


def gabarito_em_duas_partes(caminho):
    """As questões 1 a 6 são comuns a todos os cargos e vêm num bloco à parte; o bloco do cargo só tem
    as questões 7 a 12."""
    doc = pymupdf.open()
    pagina = doc.new_page(width=LARGURA, height=ALTURA)
    y = 60
    blocos = [("QUESTÕES DE CONHECIMENTOS BÁSICOS", range(1, 7)), ("Perito de Ventos (101)", range(7, 13)),
              ("Perito de Marés (102)", range(7, 13))]  # fmt: skip
    for k, (cabecalho, numeros) in enumerate(blocos):
        pagina.insert_text((40, y), cabecalho, fontname="hebo", fontsize=10)
        y += 16
        for tipo, deslocar in (("A", 0), ("B", 1)):
            pagina.insert_text((40, y), f'Prova Tipo "{tipo}"', fontname="hebo", fontsize=9)
            letras = ["ABCDE"[(n + deslocar + k) % 5] for n in numeros]
            pagina.insert_text((40, y + 14), "  ".join(str(n) for n in numeros), fontname="helv", fontsize=9)
            pagina.insert_text((40, y + 26), "  ".join(letras), fontname="helv", fontsize=9)
            y += 44
    doc.save(caminho)
    return caminho


def gabarito_com_basicos_sem_nome(caminho):
    """Como o das provas de 2014: "CONHECIMENTOS BÁSICOS" e as matérias, sem "Prova Tipo", com as
    questões 1 a 6; depois um bloco por cargo ("101 - PERITO DE VENTOS"), com as questões 7 a 12."""
    doc = pymupdf.open()
    pagina = doc.new_page(width=LARGURA, height=ALTURA)
    pagina.insert_text((40, 40), "GABARITO DEFINITIVO DA PROVA OBJETIVA", fontname="hebo", fontsize=11)
    pagina.insert_text((40, 60), "CONHECIMENTOS BÁSICOS", fontname="hebo", fontsize=10)
    pagina.insert_text((40, 74), "Língua Portuguesa", fontname="helv", fontsize=9)
    y = 90
    for k, (cabecalho, numeros) in enumerate([(None, range(1, 7)), ("101 - PERITO DE VENTOS", range(7, 13)),
                                              ("102 - PERITO DE MARÉS", range(7, 13))]):  # fmt: skip
        if cabecalho:
            pagina.insert_text((40, y), cabecalho, fontname="hebo", fontsize=10)
            pagina.insert_text((40, y + 14), "Conhecimentos Específicos", fontname="helv", fontsize=9)
            y += 30
        pagina.insert_text((40, y), "  ".join(str(n) for n in numeros), fontname="helv", fontsize=9)
        pagina.insert_text((40, y + 12), "  ".join("ABCDE"[(n + k) % 5] for n in numeros), fontname="helv", fontsize=9)
        y += 40
    doc.save(caminho)
    return caminho


def gabarito_em_tabela(caminho):
    """Como os de 2014 da CONAB: uma tabela por tipo, com a linha dos números (1 a 6) e a das letras
    embaixo. No arquivo, todos os números e letras vêm antes e os cabeçalhos ("201 - Assistente de
    Nuvens - Prova Tipo "B"") só no fim, e as tabelas fora da ordem da página (B antes de A)."""
    doc = pymupdf.open()
    pagina = doc.new_page(width=LARGURA, height=ALTURA)
    tabelas = [("B", 200), ("A", 80)]  # (tipo, altura do cabeçalho na página)
    for k, (tipo, y) in enumerate(tabelas):
        for n in range(1, 7):
            x = 40 + (n - 1) * 30
            pagina.insert_text((x, y + 30), str(n), fontname="helv", fontsize=9)
            letra = "#" if n == 4 else "ABCDE"[(n + k) % 5]
            pagina.insert_text((x, y + 44), letra, fontname="helv", fontsize=9)
    for tipo, y in tabelas:
        pagina.insert_text((40, y), f'201 - Assistente de Nuvens - Prova Tipo "{tipo}"', fontname="hebo", fontsize=10)
        pagina.insert_text((40, y + 14), "Língua Portuguesa", fontname="helv", fontsize=9)
    pagina.insert_text((40, 40), "GABARITO DEFINITIVO DAS PROVAS OBJETIVAS", fontname="hebo", fontsize=11)
    doc.save(caminho)
    return caminho


def main(destino):
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    prova(destino / "202 Analista de Nuvens - Tipo A.pdf")
    gabarito(destino / "gabarito.pdf")


if __name__ == "__main__":
    main(sys.argv[1])
