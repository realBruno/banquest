"""Prova e gabarito definitivo inventados em PDF com a diagramação do CEPS-UFPA. Tudo aqui é
inventado.

A prova (uma coluna), para o leitor aprender a lidar:

- capa com "BOLETIM DE QUESTÕES" e "LEIA COM MUITA ATENÇÃO AS INSTRUÇÕES SEGUINTES", com
  instruções numeradas ("1 Este BOLETIM...") que ficam de fora;
- no alto de cada página, o nome do concurso e do cargo em negrito, que não entram em lugar nenhum;
- "MARQUE A ÚNICA ALTERNATIVA CORRETA NAS QUESTÕES DE 1 A 5", que fica de fora;
- títulos de seção centralizados em negrito ("LÍNGUA PORTUGUESA", "CONHECIMENTOS ESPECÍFICOS");
- "Leia atentamente o texto a seguir, para responder às questões de 1 a 2." abre um texto, com os
  números de linha "01", "02"... grudados no começo das linhas;
- uma linha em negrito e maiúsculas dentro do texto ("SECRETARIA INVENTADA DAS MARÉS"), que não é
  título de seção;
- "**1**" em negrito no começo do enunciado e alternativas "**(A)**" em negrito;
- no fim, a "PROPOSTA DE REDAÇÃO" com as linhas numeradas "1" a "30" em negrito, que não entram na
  última alternativa nem viram questões.

O gabarito definitivo traz número e letra lado a lado, em dois blocos, com uma anulada.

Usa a fonte DejaVu do sistema. Para gerar os PDFs:

    .venv/bin/python -m testes.prova_ceps_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

from testes.prova_nucepe_em_pdf import LARGURA, NEGRITO, disponivel  # noqa: F401
from testes.prova_ufsc_em_pdf import Pagina

MARGEM = 36
CABECALHO = ("CONCURSO PÚBLICO PARA CARGOS INVENTADOS EM EDUCAÇÃO", "TÉCNICO DE MARÉS")


def respostas_certas():
    """Número -> letra; None na anulada (3)."""
    return {1: "B", 2: "D", 3: None, 4: "A", 5: "C"}


def _pagina(doc):
    p = Pagina(doc)
    p.y = 74
    for linha in CABECALHO:
        largura = pymupdf.Font(fontfile=str(NEGRITO)).text_length(linha, fontsize=10)
        p.texto((LARGURA - largura) / 2, linha, negrito=True, avancar=False)
        p.y += 10
    p.y += 16
    return p


def _questao(p, numero, enunciado, alternativas):
    p.y += 10
    p.texto(MARGEM, str(numero), negrito=True, avancar=False)
    p.texto(MARGEM + 21, enunciado)
    p.y += 3
    for letra, alternativa in zip("ABCDE", alternativas):
        p.texto(MARGEM, f"({letra})", negrito=True, avancar=False)
        p.texto(MARGEM + 21, alternativa)


def prova(caminho):
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.y = 70
    for linha in ("SERVIÇO PÚBLICO FEDERAL", "UNIVERSIDADE INVENTADA DO PARÁ", *CABECALHO, "BOLETIM DE QUESTÕES"):
        capa.texto(150, linha, negrito=True)
    capa.y += 20
    capa.texto(MARGEM, "LEIA COM MUITA ATENÇÃO AS INSTRUÇÕES SEGUINTES.", negrito=True)
    capa.texto(MARGEM, "1 Este BOLETIM DE QUESTÕES contém 5 QUESTÕES OBJETIVAS, sendo 2 de Língua Portuguesa.")
    capa.texto(MARGEM, "2 Confira se a prova está completa e sem falhas.")

    p = _pagina(doc)
    p.texto(MARGEM + 50, "MARQUE A ÚNICA ALTERNATIVA CORRETA NAS QUESTÕES DE 1 A 5", negrito=True)
    p.titulo("LÍNGUA PORTUGUESA")
    p.texto(MARGEM, "Leia atentamente o texto a seguir, para responder às questões de 1 a 2.")
    p.y += 6
    texto = ["A maré inventada sobe duas vezes por dia na baía de faz de conta.",
             "SECRETARIA INVENTADA DAS MARÉS",
             "Os pescadores de mentira esperam a lua cheia para sair ao mar.",
             "Ninguém sabe ao certo de onde vem tanta água inventada."]  # fmt: skip
    for n, linha in enumerate(texto, 1):
        p.texto(MARGEM - 2, f"{n:02d}", avancar=False)
        p.texto(MARGEM + 20, linha, negrito=linha.isupper())
    _questao(p, 1, "Segundo o texto, a maré inventada sobe",
             ["uma vez por dia.", "duas vezes por dia.", "três vezes por dia.", "só na lua nova.", "nunca."])  # fmt: skip
    _questao(p, 2, "Os pescadores de mentira esperam",
             ["o sol.", "a chuva.", "o vento.", "a lua cheia.", "a maré baixa."])  # fmt: skip

    p = _pagina(doc)
    p.titulo("CONHECIMENTOS ESPECÍFICOS")
    _questao(p, 3, "Que instrumento inventado mede a altura da maré?",
             ["Termômetro.", "Barômetro.", "Anemômetro.", "Pluviômetro.", "Marégrafo."])  # fmt: skip
    _questao(p, 4, "De que cor é a água da baía inventada?",
             ["Verde.", "Roxa.", "Laranja.", "Preta.", "Dourada."])  # fmt: skip
    _questao(p, 5, "Quantas luas tem o céu inventado?",
             ["Nenhuma.", "Uma.", "Duas.", "Três.", "Quatro."])  # fmt: skip

    p = _pagina(doc)
    p.titulo("PROPOSTA DE REDAÇÃO")
    p.texto(MARGEM, "Redija um texto em prosa sobre as marés inventadas.")
    p.texto(MARGEM, "Tema/Título:", negrito=True)
    for n in range(1, 31):
        p.texto(MARGEM, str(n), negrito=True, tamanho=9)
    doc.save(caminho)
    return caminho


def gabarito(caminho):
    doc = pymupdf.open()
    p = Pagina(doc)
    p.y = 70
    for linha in ("UNIVERSIDADE INVENTADA DO PARÁ", "TÉCNICO DE MARÉS", "GABARITO OFICIAL DEFINITIVO", "CONHECIMENTOS BÁSICOS"):
        p.texto(150, linha, negrito=True)
    p.y += 10
    for numero, letra in respostas_certas().items():  # duas colunas: número e, ao lado, a letra
        x = MARGEM + 20 + 150 * ((numero - 1) // 3)
        if numero % 3 == 1:
            p.y = 140
        p.texto(x, str(numero), avancar=False)
        p.texto(x + 30, letra or "ANULADA")
    doc.save(caminho)
    return caminho


def respostas_do_retificado():
    """A 3 foi retificada para "B" depois dos recursos; a 5, anulada."""
    return {1: "A", 2: "C", 3: "B", 4: "D", 5: None, 6: "E"}


def gabarito_retificado(caminho):
    """Gabarito definitivo em células largas: na célula da resposta retificada, a letra sobe um pouco
    e "(RETIFICADA)" fica embaixo, então a letra não fica na mesma linha do número."""
    doc = pymupdf.open()
    p = Pagina(doc)
    p.y = 70
    for linha in ("UNIVERSIDADE INVENTADA DO PARÁ", "TÉCNICO DE MARÉS", "GABARITO OFICIAL DEFINITIVO"):
        p.texto(150, linha, negrito=True)
    p.y = 140
    for numero, letra in respostas_do_retificado().items():
        p.texto(150, str(numero), avancar=False)
        if numero == 3:
            p.y -= 5
            p.texto(250, letra, avancar=False)
            p.y += 10
            p.texto(232, "(RETIFICADA)", tamanho=7, avancar=False)
            p.y -= 5
        else:
            p.texto(250, letra or "NULA", avancar=False)
        p.y += 20
    doc.save(caminho)
    return caminho


def _centro(p, texto, negrito=True, tamanho=10):
    fonte = pymupdf.Font(fontfile=str(NEGRITO)) if negrito else pymupdf.Font("helv")
    largura = fonte.text_length(texto, fontsize=tamanho)
    p.texto((LARGURA - largura) / 2, texto, negrito=negrito, tamanho=tamanho)


def prova_antiga(caminho):
    """O modelo de 2016 e 2018:

    - na capa, as instruções ficam dentro de um quadro cinza grande, que o leitor toma por figura (o
      "LEIA COM MUITA ATENÇÃO..." some junto); a capa é tudo antes do "MARQUE A ÚNICA ALTERNATIVA";
    - o texto não tem "Leia o texto...": vem um título em negrito, maior, logo abaixo da seção;
    - os números de linha do texto ficam sozinhos no começo de parágrafo ("1", com o texto mais à
      direita) e grudados nas outras linhas ("2 de faz de conta..."), e saem;
    - uma questão de informática com o código numerado ("1 x = 0"), que fica como está."""
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.y = 60
    for linha in ("SERVIÇO PÚBLICO FEDERAL", "UNIVERSIDADE INVENTADA DO PARÁ", *CABECALHO):
        _centro(capa, linha)
    fundo = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 20, 20), False)
    fundo.clear_with(230)
    capa.p.insert_image(pymupdf.Rect(35, 130, 560, 600), pixmap=fundo)  # o quadro das instruções
    capa.y = 160
    capa.texto(60, "LEIA COM MUITA ATENÇÃO AS INSTRUÇÕES SEGUINTES.", negrito=True)
    for n in range(1, 8):
        capa.texto(60, f"{n} Instrução inventada número {n} para quem vai fazer a prova.")
    capa.y = 640
    for n in range(8, 10):  # as últimas, fora do quadro
        capa.texto(MARGEM + 7, f"{n} Instrução inventada número {n} para quem vai fazer a prova.")
    capa.y = 760
    capa.texto(480, "Boa Prova!", negrito=True)

    p = _pagina(doc)
    _centro(p, "MARQUE A ÚNICA ALTERNATIVA CORRETA NAS QUESTÕES DE 1 A 4.")
    p.y += 6
    _centro(p, "LÍNGUA PORTUGUESA (CONHECIMENTOS BÁSICOS)")
    p.y += 6
    _centro(p, "A MARÉ DE PAPEL", tamanho=12)
    linhas = [(True, "A maré inventada sobe duas vezes por dia na baía"), (False, "de faz de conta, onde ninguém mora de verdade."),
              (False, "Os pescadores de mentira esperam a lua cheia."), (True, "Ninguém sabe ao certo de onde vem tanta água"),
              (False, "inventada, nem para onde ela vai depois."), (False, "Dizem que volta todo dia, pontualmente.")]  # fmt: skip
    for n, (paragrafo, linha) in enumerate(linhas, 1):
        if paragrafo:
            p.texto(MARGEM + 22, str(n), avancar=False)
            p.texto(MARGEM + 74, linha)
        else:
            p.texto(MARGEM + 22, f"{n} {linha}")
    p.texto(300, "Autor Inventado. Livro de Papel. Adaptado.", tamanho=8)
    _questao(p, 1, "Segundo o texto, a maré inventada sobe",
             ["uma vez por dia.", "duas vezes por dia.", "três vezes por dia.", "só na lua nova.", "nunca."])  # fmt: skip
    _questao(p, 2, "Os pescadores de mentira esperam",
             ["o sol.", "a chuva.", "o vento.", "a lua cheia.", "a maré baixa."])  # fmt: skip

    p = _pagina(doc)
    _centro(p, "CONHECIMENTOS ESPECÍFICOS")
    _questao(p, 3, "Considere o código inventado abaixo.", [])
    for n, linha in enumerate(["x = 0", "y = 1", "enquanto x < 3:", "    x = x + y", "escreva(x)"], 1):
        p.texto(MARGEM + 30, f"{n} {linha}")
    p.texto(MARGEM + 21, "O que o código escreve?")
    for letra, alternativa in zip("ABCDE", ["0", "1", "2", "3", "4"]):
        p.texto(MARGEM, f"({letra})", negrito=True, avancar=False)
        p.texto(MARGEM + 21, alternativa)
    _questao(p, 4, "De que cor é a água da baía inventada?",
             ["Verde.", "Roxa.", "Laranja.", "Preta.", "Dourada."])  # fmt: skip
    doc.save(caminho)
    return caminho


def prova_nova(caminho):
    """O modelo de 2024 (UFOPA):

    - o número da questão sem negrito: até o 9, sozinho na margem com o enunciado mais à direita na
      mesma altura; do 10 em diante, grudado no começo do enunciado ("10 Que instrumento..."), com a
      linha de baixo recuada ou com o "I." da primeira afirmativa;
    - o "13" em negrito e sublinhado;
    - títulos de seção sem negrito, só um pouco maiores que o corpo;
    - o número da página em negrito no pé, à direita, que não é questão."""
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.y = 70
    for linha in ("CENTRO DE PROCESSOS INVENTADOS", "BOLETIM DE QUESTÕES"):
        _centro(capa, linha)
    capa.texto(MARGEM, "LEIA COM MUITA ATENÇÃO AS INSTRUÇÕES SEGUINTES.", negrito=True)
    capa.texto(MARGEM, "1 Este BOLETIM DE QUESTÕES contém 14 questões inventadas.")
    numero, pagina = 1, 2
    p = None
    while numero <= 14:
        p = Pagina(doc)
        p.y = 72
        p.texto(250, "TÉCNICO DE MARÉS", tamanho=8)
        if numero == 1:
            p.y += 8
            _centro(p, "MARQUE A ÚNICA ALTERNATIVA CORRETA NAS QUESTÕES DE 1 A 14.", negrito=False, tamanho=11)
            _centro(p, "LÍNGUA PORTUGUESA (NÍVEL D)", negrito=False, tamanho=11)
        if numero == 9:
            _centro(p, "CONHECIMENTOS ESPECÍFICOS (NÍVEL D)", negrito=False, tamanho=11)
        for _ in range(4):
            if numero > 14:
                break
            p.y += 12
            if numero < 10:
                p.texto(MARGEM, str(numero), avancar=False)
                p.texto(MARGEM + 21, f"Pergunta inventada número {numero} sobre a maré?")
            elif numero == 13:
                largura = pymupdf.Font(fontfile=str(NEGRITO)).text_length("13", fontsize=10)
                p.texto(MARGEM, "13", negrito=True, avancar=False)
                p.p.draw_line((MARGEM, p.y + 1.5), (MARGEM + largura, p.y + 1.5), width=0.6)
                p.texto(MARGEM + largura + 4, "Pergunta inventada número 13 sobre a maré?")
            elif numero == 12:
                p.texto(MARGEM, "12 Sobre a maré inventada, considere as afirmativas.")
                p.texto(MARGEM, "I. Ela sobe.")
                p.texto(MARGEM, "II. Ela desce.")
            else:
                p.texto(MARGEM, f"{numero} Pergunta inventada número {numero}, que é comprida e continua")
                p.texto(MARGEM + 21, "na linha de baixo, recuada.")
            p.y += 2
            for letra in "ABCDE":
                p.texto(MARGEM, f"({letra}) Resposta {letra} da {numero}.")
            numero += 1
        p.y = 790
        p.texto(549, str(pagina), negrito=True, tamanho=8)
        pagina += 1
    doc.save(caminho)
    return caminho


if __name__ == "__main__":
    pasta = Path(sys.argv[1])
    pasta.mkdir(parents=True, exist_ok=True)
    print(prova(pasta / "prova_tecnico_de_mares.pdf"), gabarito(pasta / "gabarito_definitivo_tecnico_de_mares.pdf"))
