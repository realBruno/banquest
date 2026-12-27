"""Prova inventada em PDF com a diagramação das provas do NC-UFPR. Tudo aqui é inventado.

O que ela tem, para o leitor aprender a lidar:

- capa com o órgão em letras espaçadas ("P R E F E I T U R A  M U N I C I P A L"), a data, o cargo
  ("301 – Analista de Nuvens") e instruções com itens "a) ... b) ...", que ficam de fora;
- verso da capa com a grade para anotar as respostas ("01 - ", "02 - "...), que fica de fora;
- uma coluna só, número da página no alto ("3/5");
- seção em negrito e maiúsculas, maior que o texto ("RACIOCÍNIO LÓGICO") ou do mesmo tamanho e
  centrada ("LÍNGUA PORTUGUESA");
- "O texto a seguir é referência para as questões 01 a 03." e "... para a questão 07.";
- título do texto em maiúsculas e centrado, que não é seção ("A CIDADE INVENTADA"); o texto com o
  número de cada linha na margem, mais à esquerda que o número das questões;
- questão "NN - enunciado" em negrito; alternativas "a) ..." e a certa com "►" antes da letra;
- questão 4 com "**" antes do número (resposta alterada) e a nota no fim da página;
- questão 2 anulada com "*" antes do número e a nota no fim da página; questão 9 anulada com a nota
  logo depois das alternativas;
- questão 3 com afirmativas numeradas em negrito ("1." a "4."), e o "4." não é a questão 4;
- questão 5 com uma figura ao lado da primeira linha e alternativas que são só figura, com as letras
  lado a lado e as figuras embaixo.

10 questões de 5 alternativas. Usa a fonte DejaVu do sistema (tem "►" e "–"). Para gerar o PDF:

    .venv/bin/python -m testes.prova_ufpr_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

LARGURA, ALTURA = 595, 842
ESQUERDA, DIREITA = 43, 552
FONTES = Path("/usr/share/fonts/truetype/dejavu")
NORMAL, NEGRITO = FONTES / "DejaVuSans.ttf", FONTES / "DejaVuSans-Bold.ttf"
CODIGO, CARGO = "301", "Analista de Nuvens"


def disponivel():
    return NORMAL.is_file() and NEGRITO.is_file()


def respostas_certas():
    """Número -> letra marcada com "►"; None nas anuladas (2 e 9)."""
    return {1: "B", 2: None, 3: "D", 4: "A", 5: "E", 6: "C", 7: "A", 8: "B", 9: None, 10: "E"}


class Diagramador:
    def __init__(self):
        self.doc = pymupdf.open()
        self.capa()
        self.grade()
        self.nova_pagina()

    def _fontes(self, pagina):
        pagina.insert_font(fontname="dvs", fontfile=str(NORMAL))
        pagina.insert_font(fontname="dvb", fontfile=str(NEGRITO))

    def _espacado(self, pagina, y, texto, tamanho=15):
        """Letras uma a uma, com 2,5 pontos entre elas e 9 entre as palavras."""
        fonte = pymupdf.Font(fontfile=str(NEGRITO))
        x = 150
        for palavra in texto.split(" "):
            for letra in palavra:
                pagina.insert_text((x, y), letra, fontname="dvb", fontsize=tamanho)
                x += fonte.text_length(letra, fontsize=tamanho) + 2.5
            x += 9

    def capa(self):
        p = self.doc.new_page(width=LARGURA, height=ALTURA)
        self._fontes(p)
        self._espacado(p, 55, "PREFEITURA MUNICIPAL DE")
        self._espacado(p, 72, "VILA INVENTADA")
        p.insert_text((200, 96), "Concurso Público – Edital 07/2026", fontname="dvs", fontsize=11)
        p.insert_text((210, 109), "Prova Objetiva – 10/05/2026", fontname="dvs", fontsize=11)
        p.insert_text((60, 140), "INSCRIÇÃO", fontname="dvs", fontsize=8)
        p.insert_text((200, 215), f"{CODIGO} – {CARGO}", fontname="dvb", fontsize=16)
        p.insert_text((265, 250), "INSTRUÇÕES", fontname="dvb", fontsize=10)
        y = 275
        for linha in ("1. Confira, acima, o seu número de inscrição e o seu nome.",
                      "2. Terá sua prova anulada o candidato que:",
                      "a) recusar-se a entregar o material de prova inventado;",
                      "b) faltar com o respeito à equipe de aplicação inventada;",
                      "c) for surpreendido em comunicação com outro candidato."):  # fmt: skip
            p.insert_text((ESQUERDA + (15 if linha[1] == ")" else 0), y), linha, fontname="dvs", fontsize=10)
            y += 15

    def grade(self):
        p = self.doc.new_page(width=LARGURA, height=ALTURA)
        self._fontes(p)
        p.insert_text((260, 700), "RESPOSTAS", fontname="dvb", fontsize=9)
        p.insert_text((28, 716), "." * 120, fontname="dvs", fontsize=8)
        for n in range(1, 11):
            x = 34 + ((n - 1) // 2) * 52
            y = 760 + ((n - 1) % 2) * 15
            p.insert_text((x, y), f"{n:02d} - ", fontname="dvs", fontsize=7.5)

    def nova_pagina(self):
        self.pagina = self.doc.new_page(width=LARGURA, height=ALTURA)
        self._fontes(self.pagina)
        numero = len(self.doc)
        self.pagina.insert_text((280, 30), f"{numero}/5", fontname="dvs", fontsize=9)
        self.y = 45

    def escrever(self, texto, tamanho=9, negrito=False, x=0, centro=False, numerar=False):
        """Escreve quebrando as linhas na largura da página. numerar: número de cada linha na margem
        esquerda, em letra pequena, como nos textos das provas."""
        fonte = pymupdf.Font(fontfile=str(NEGRITO if negrito else NORMAL))
        cabe = DIREITA - ESQUERDA - x
        linhas, atual = [], ""
        for palavra in texto.split(" "):
            tentativa = f"{atual} {palavra}" if atual else palavra
            if atual and fonte.text_length(tentativa, fontsize=tamanho) > cabe:
                linhas.append(atual)
                atual = palavra
            else:
                atual = tentativa
        for linha in linhas + [atual]:
            if self.y + tamanho * 1.2 > 790:
                self.nova_pagina()
            x0 = ESQUERDA + x
            if centro:
                x0 = (LARGURA - fonte.text_length(linha, fontsize=tamanho)) / 2
            self.pagina.insert_text((x0, self.y + tamanho), linha, fontname="dvb" if negrito else "dvs", fontsize=tamanho)
            if numerar:
                self.linha_do_texto = getattr(self, "linha_do_texto", 0) + 1
                self.pagina.insert_text((ESQUERDA - 23, self.y + tamanho), str(self.linha_do_texto), fontname="dvs", fontsize=7.5)
            self.y += tamanho * 1.2

    def questao(self, numero, enunciado, alternativas, certa, asterisco=False):
        """asterisco: "*" (anulada) ou "**" (resposta alterada depois do gabarito preliminar)."""
        self.y += 8
        self.escrever(f"{'*' if asterisco is True else asterisco or ''}{numero:02d} - {enunciado}", negrito=True)
        self.y += 6
        for letra, texto in zip("abcde", alternativas):
            marca = "►" if letra == (certa or "").lower() else ""
            self.escrever(f"{marca}{letra}) {texto}", x=19)

    def afirmativas(self, lista):
        """Número em negrito numa parte da linha, o texto em negrito noutra (como no original)."""
        for k, texto in enumerate(lista, 1):
            self.pagina.insert_text((ESQUERDA + 19, self.y + 9), f"{k}.", fontname="dvb", fontsize=9)
            self.pagina.insert_text((ESQUERDA + 45, self.y + 9), texto, fontname="dvb", fontsize=9)
            self.y += 11

    def figura(self, x, y, lado=30, cinza=0.5):
        pixels = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), False)
        pixels.clear_with(int(255 * cinza))
        self.pagina.insert_image(pymupdf.Rect(x, y, x + lado, y + lado), pixmap=pixels)


def prova(caminho):
    certas = respostas_certas()
    d = Diagramador()
    d.escrever("LÍNGUA PORTUGUESA", negrito=True, centro=True)
    d.y += 6
    d.escrever("O texto a seguir é referência para as questões 01 a 03.", negrito=True)
    d.y += 4
    d.escrever("A CIDADE INVENTADA", negrito=True, centro=True)
    d.escrever("Vila Inventada tem uma praça redonda, um coreto azul e um relógio que adianta cinco minutos por dia. "
               "Os moradores acertam o relógio aos domingos, depois da missa, e ninguém reclama do atraso das segundas.",
               numerar=True)  # fmt: skip
    d.questao(1, "De acordo com o texto, o relógio da praça", ["atrasa.", "adianta.", "parou.", "é novo.", "fica no coreto."], certas[1])
    d.questao(2, "No texto, a palavra “coreto” pode ser substituída por",
              ["palco.", "praça.", "torre.", "igreja.", "banco."], None, asterisco=True)  # fmt: skip
    d.questao(3, "Com base no texto, considere as seguintes afirmativas:", [], None)
    d.y -= 6 + 0  # as afirmativas vêm logo depois do enunciado, antes das alternativas
    d.afirmativas(["A praça é redonda.", "O coreto é azul.", "O relógio atrasa.", "Os moradores acertam o relógio."])
    d.escrever("Assinale a alternativa correta.", negrito=True, x=19)
    d.y += 4
    for letra, texto in zip("abcde", ["Somente 1 é verdadeira.", "Somente 1 e 3 são verdadeiras.", "Somente 2 e 3 são verdadeiras.",
                                       "Somente 1, 2 e 4 são verdadeiras.", "Somente 3 e 4 são verdadeiras."]):  # fmt: skip
        d.escrever(f"{'►' if letra == 'd' else ''}{letra}) {texto}", x=19)
    d.y += 6
    d.escrever("* Questão anulada, portanto todos os candidatos serão pontuados.", negrito=True)
    d.nova_pagina()
    d.escrever("RACIOCÍNIO LÓGICO", tamanho=10, negrito=True, centro=True)
    d.questao(4, "Se todas as nuvens são brancas e esta é uma nuvem, então ela é",
              ["branca.", "cinza.", "azul.", "verde.", "preta."], certas[4], asterisco="**")  # fmt: skip
    d.y += 8
    topo = d.y
    d.escrever("05 - Considere a seguinte sequência:", negrito=True)
    d.figura(300, topo - 8, lado=50)  # ao lado da primeira linha, começa acima dela
    d.y = topo + 55
    d.escrever("A próxima figura da sequência é:", negrito=True, x=19)
    d.y += 4
    linha = d.y
    for k, letra in enumerate("abcde"):
        x = ESQUERDA + 19 + k * 104
        d.pagina.insert_text((x, linha + 9), f"{'►' if letra == 'e' else ''}{letra})", fontname="dvs", fontsize=9)
        d.figura(x + 15, linha + 12, cinza=0.2 + 0.15 * k)
    d.y = linha + 50
    d.questao(6, "Quantas nuvens inventadas cabem numa caixa vazia de chuva?", ["0.", "1.", "2.", "3.", "4."], certas[6])
    d.y += 8
    d.escrever("O texto a seguir é referência para a questão 07.", negrito=True)
    d.escrever("O farol do porto inventado acende às seis e apaga quando o último barco volta para o cais.")
    d.questao(7, "Segundo o texto, o farol apaga quando", ["o último barco volta.", "o sol nasce.", "chove.",
                                                           "o porto fecha.", "o vento para."], certas[7])  # fmt: skip
    d.y += 6
    d.escrever("** Questão com resposta alterada.", negrito=True, tamanho=8)
    d.nova_pagina()
    d.escrever("CONHECIMENTOS ESPECÍFICOS", tamanho=10, negrito=True, centro=True)
    for n in (8, 9, 10):
        d.questao(n, f"Uma nuvem despeja {n * 10} litros de chuva em {n} minutos. Mantido o ritmo, em uma hora ela despeja",
                  [f"{600 + k * 5} litros." for k in range(5)], certas[n])  # fmt: skip
        if n == 9:
            d.escrever("* Questão anulada, seu valor será distribuído entre as questões válidas.", negrito=True)
    d.doc.save(caminho)
    return caminho


if __name__ == "__main__":
    pasta = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    pasta.mkdir(parents=True, exist_ok=True)
    print(prova(pasta / f"{CODIGO}.pdf"))
