"""Prova, gabaritos e comunicado inventados em PDF com a diagramação da COPERVE-UFSC. Tudo aqui é
inventado.

A prova (uma coluna), para o leitor aprender a lidar:

- capa com "I N S T R U Ç Õ E S" e instruções numeradas ("1.", "2.", "12."), que ficam de fora;
- um texto com os números de linha na margem: "01" e "02" sozinhos ao lado da linha, "03" e "04"
  grudados no começo dela; os números não entram no texto;
- "01)" em negrito no começo do enunciado; alternativas "A (   ) texto";
- antes das línguas estrangeiras, um aviso "ATENÇÃO" que não entra na alternativa de cima;
- a questão 3 duas vezes: em espanhol e em inglês; fica a da língua do gabarito;
- no fim, a "GRADE DE RESPOSTAS" com "QUESTÕES" e "RESPOSTAS", que não entra na última alternativa.

Gabaritos: o do inglês, definitivo ("Questão Resposta", com "ANULADA"), o do espanhol, e o
preliminar do professor ("QUESTÃO ALTERNATIVA"), que muda com o comunicado oficial.

Usa a fonte DejaVu do sistema. Para gerar os PDFs:

    .venv/bin/python -m testes.prova_ufsc_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

from testes.prova_nucepe_em_pdf import ALTURA, LARGURA, NEGRITO, NORMAL, disponivel  # noqa: F401

MARGEM = 45


def respostas_do_ingles():
    """Analista de Nuvens, inglês: número -> letra; None na anulada (2)."""
    return {1: "B", 2: None, 3: "D", 4: "A", 5: "C"}


def respostas_do_espanhol():
    return {**respostas_do_ingles(), 3: "E"}


def respostas_preliminares_do_professor():
    return {1: "A", 2: "B", 3: "C", 4: "B", 5: "D"}


def respostas_definitivas_do_professor():
    """Depois do comunicado: a 2 anulada e a 4 de B para E."""
    return {1: "A", 2: None, 3: "C", 4: "E", 5: "D"}


class Pagina:
    def __init__(self, doc):
        self.p = doc.new_page(width=LARGURA, height=ALTURA)
        self.p.insert_font(fontname="dvs", fontfile=str(NORMAL))
        self.p.insert_font(fontname="dvb", fontfile=str(NEGRITO))
        self.y = 50

    def texto(self, x, texto, negrito=False, tamanho=10, avancar=True):
        self.p.insert_text((x, self.y), texto, fontname="dvb" if negrito else "dvs", fontsize=tamanho)
        if avancar:
            self.y += 13

    def numero_e_texto(self, rotulo, texto):
        """ "01)" em negrito e o enunciado na mesma linha."""
        largura = pymupdf.Font(fontfile=str(NEGRITO)).text_length(rotulo, fontsize=10)
        self.texto(MARGEM, rotulo, negrito=True, avancar=False)
        self.texto(MARGEM + largura + 4, texto)

    def titulo(self, texto):
        largura = pymupdf.Font(fontfile=str(NEGRITO)).text_length(texto, fontsize=10)
        self.y += 6
        self.texto((LARGURA - largura) / 2, texto, negrito=True)
        self.y += 4

    def questao(self, rotulo, enunciado, alternativas):
        self.y += 8
        self.numero_e_texto(rotulo, enunciado)
        self.y += 6
        for letra, alternativa in zip("ABCDE", alternativas):
            self.texto(MARGEM, f"{letra} (   ) {alternativa}")


def prova(caminho):
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.texto(180, "Concurso Público – Edital 999/2026/DDP", negrito=True)
    capa.texto(160, "Cargo/Especialidade – Analista de Nuvens", negrito=True)
    capa.y += 20
    capa.titulo("I N S T R U Ç Õ E S")
    for numero, linha in (("1.", "O tempo total desta prova inventada é de três horas."),
                          ("2.", "Confira se o caderno tem 5 questões inventadas."),
                          ("12.", "Recomenda-se não olhar pela janela durante a prova.")):  # fmt: skip
        capa.texto(MARGEM, f"{numero} {linha}")

    p = Pagina(doc)
    p.titulo("LÍNGUA PORTUGUESA")
    p.titulo("Texto 1")
    p.titulo("A nuvem que não choveu")
    for numero, linha, grudado in (("01", "As nuvens inventadas passeiam devagar sobre a vila,", False),
                                   ("02", "sem pressa de chover e sem medo do vento.", False),
                                   ("03", "Os moradores olham para cima e esperam a chuva", True),
                                   ("04", "que nunca chega na hora marcada.", True)):  # fmt: skip
        if grudado:
            p.texto(MARGEM, f"{numero} {linha}")
        else:
            p.texto(MARGEM, numero, avancar=False)
            p.texto(MARGEM + 36, linha)
    p.texto(300, "Texto inventado para a prova.", tamanho=8)
    p.questao("01)", "Com base no texto 1, assinale a alternativa correta.",
              ["As nuvens têm pressa.", "As nuvens passeiam devagar.", "Chove todo dia.", "O vento some.", "Ninguém olha para cima."])  # fmt: skip
    p.questao("02)", "Quantas nuvens o texto 1 conta?",
              ["Uma.", "Duas.", "Três.", "Quatro.", "O texto não diz."])  # fmt: skip

    p = Pagina(doc)
    p.texto(MARGEM, "Noções de língua estrangeira")
    p.titulo("ATENÇÃO")
    p.texto(84, "Responda à questão 03 de acordo com a língua estrangeira")
    p.texto(81, "(Espanhol ou Inglês) selecionada na inscrição.")
    p.titulo("ESPANHOL")
    p.questao("03)", "Según el texto inventado, la nube:",
              ["llueve.", "corre.", "canta.", "baila.", "duerme."])  # fmt: skip
    p.titulo("INGLÊS")
    p.questao("03)", "According to the invented text, the cloud:",
              ["rains.", "runs.", "sings.", "dances.", "sleeps."])  # fmt: skip
    p.titulo("CONHECIMENTOS ESPECÍFICOS")
    p.questao("04)", "Qual instrumento mede a chuva inventada?",
              ["Pluviômetro.", "Termômetro.", "Barômetro.", "Anemômetro.", "Higrômetro."])  # fmt: skip
    p.questao("05)", "Que cor tem a nuvem de chuva inventada?",
              ["Branca.", "Azul.", "Cinza.", "Verde.", "Roxa."])  # fmt: skip
    p.y = 700
    p.titulo("GRADE DE RESPOSTAS")
    p.texto(62, "QUESTÕES", negrito=True, avancar=False)
    p.texto(135, "01 02 03 04 05", negrito=True)
    p.texto(59, "RESPOSTAS", negrito=True)
    doc.save(caminho)
    return caminho


def prova_dissertativa(caminho):
    doc = pymupdf.open()
    p = Pagina(doc)
    p.texto(160, "Prova Dissertativa", negrito=True)
    p.texto(160, "Campo de Conhecimento – Meteorologia Inventada", negrito=True)
    p = Pagina(doc)
    p.texto(MARGEM, "1 – Explique, em até 30 linhas, por que a nuvem inventada não choveu.")
    doc.save(caminho)
    return caminho


def gabarito_moderno(caminho, lingua, respostas):
    doc = pymupdf.open()
    p = Pagina(doc)
    p.texto(MARGEM, "Edital 999/2026/DDP - Concurso Inventado")
    p.texto(MARGEM, "Gabarito Prova Objetiva", negrito=True)
    p.texto(MARGEM, f"Analista de Nuvens - {lingua}", negrito=True)
    p.texto(MARGEM, "Questão Resposta", negrito=True)
    for n, letra in respostas.items():
        p.texto(MARGEM + 10, str(n), avancar=False)
        p.texto(MARGEM + 60, letra or "ANULADA")
    doc.save(caminho)
    return caminho


def gabarito_antigo(caminho, respostas):
    """Duas colunas de pares: "1 A   4 B"."""
    doc = pymupdf.open()
    p = Pagina(doc)
    p.texto(MARGEM, "EDITAL 998/DDP/2016")
    p.texto(MARGEM, "CAMPO DE CONHECIMENTO: Meteorologia Inventada", negrito=True)
    p.texto(MARGEM, "QUESTÃO ALTERNATIVA QUESTÃO ALTERNATIVA", negrito=True)
    itens = list(respostas.items())
    metade = (len(itens) + 1) // 2
    for (n, letra), outro in zip(itens[:metade], itens[metade:] + [None]):
        p.texto(MARGEM + 10, str(n), avancar=False)
        p.texto(MARGEM + 80, letra, avancar=outro is None)
        if outro:
            p.texto(MARGEM + 200, str(outro[0]), avancar=False)
            p.texto(MARGEM + 270, outro[1])
    doc.save(caminho)
    return caminho


def comunicado(caminho, linhas=None):
    doc = pymupdf.open()
    p = Pagina(doc)
    p.texto(MARGEM, "UNIVERSIDADE INVENTADA", negrito=True)
    p.texto(MARGEM, "COMUNICADO OFICIAL", negrito=True)
    for linha in linhas or [
        "A Diretora do Departamento Inventado, considerando os recursos impetrados referentes",
        "às questões do Concurso Público Edital 998/DDP/2016, resolve:",
        "1. Anular a questão 02 da prova objetiva para o campo de conhecimento de",
        "Meteorologia Inventada.",
        "2. Alterar o gabarito da questão 04, de B para E, da prova objetiva para o campo de",
        "conhecimento de Meteorologia Inventada.",
        "3. Manter o gabarito das demais questões.",
        "Florianópolis, 1º de abril de 2016.",
    ]:
        p.texto(MARGEM, linha)
    doc.save(caminho)
    return caminho


if __name__ == "__main__":
    pasta = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    pasta.mkdir(parents=True, exist_ok=True)
    prova(pasta / "analista_de_nuvens.pdf")
    gabarito_moderno(pasta / "novo_gabarito_99_analista_de_nuvens_ingles.pdf", "Inglês", respostas_do_ingles())
    gabarito_antigo(pasta / "meteorologia_gab.pdf", respostas_preliminares_do_professor())
    comunicado(pasta / "Comunicado-Oficial.pdf")
    print(pasta)
