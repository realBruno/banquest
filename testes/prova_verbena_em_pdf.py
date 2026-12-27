"""Prova e gabarito inventados em PDF com a diagramação do Instituto Verbena/UFG. Tudo aqui é inventado.

A prova, para o leitor aprender a lidar:

- capa com o quadro "DISCIPLINA | QUESTÕES" ("Língua Inventada | 01 a 03"), um nome de disciplina
  quebrado em duas linhas, a "Prova Discursiva | –" sem questões objetivas e as instruções;
- duas colunas, com a linha entre elas desenhada junto com um pontinho no canto da página, num
  desenho só (o retângulo desse desenho cobre a coluna inteira e, com o fundo cinza do texto
  dentro, não pode virar uma figura que engole a coluna);
- um texto com fundo cinza claro, linha por linha;
- "QUESTÃO 01" em negrito e alternativas "(A)" a "(D)";
- "RASCUNHO" no fim da coluna.

O gabarito final tem filas de números e, embaixo, as respostas, com "C*" (gabarito alterado) e "X"
(questão anulada).

Usa a fonte DejaVu do sistema. Para gerar os PDFs:

    .venv/bin/python -m testes.prova_verbena_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

from testes.prova_ufsc_em_pdf import Pagina, disponivel  # noqa: F401

ESQUERDA, DIREITA = 32, 306


def respostas_certas():
    """Número -> letra; None na anulada (4). A 2 foi alterada depois dos recursos ("C*")."""
    return {1: "B", 2: "C", 3: "A", 4: None, 5: "D"}


def _questao(p, x, numero, enunciado, alternativas):
    p.y += 10
    p.texto(x, f"QUESTÃO {numero:02d}", negrito=True)
    p.y += 4
    p.texto(x, enunciado)
    p.y += 4
    for letra, alternativa in zip("ABCD", alternativas):
        p.texto(x, f"({letra}) {alternativa}")


def prova(caminho):
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.texto(150, "Concurso Público Inventado da Câmara de Nuvens")
    capa.y += 30
    capa.texto(180, "CADERNO DE QUESTÕES", negrito=True, tamanho=20)
    capa.y += 20
    capa.texto(400, "QUESTÕES", negrito=True, tamanho=8, avancar=False)
    capa.texto(290, "DISCIPLINA", negrito=True, tamanho=8)
    capa.texto(280, "Língua Inventada", tamanho=8, avancar=False)
    capa.texto(405, "01 a 03", tamanho=8)
    capa.texto(250, "Conhecimentos Específicos do", tamanho=8)
    capa.y -= 8
    capa.texto(405, "04 a 05", tamanho=8)
    capa.y -= 4
    capa.texto(280, "Cargo Inventado", tamanho=8)
    capa.texto(285, "Prova Discursiva", tamanho=8, avancar=False)
    capa.texto(415, "–", tamanho=8)
    capa.y += 30
    capa.texto(200, "LEIA ATENTAMENTE AS INSTRUÇÕES", negrito=True, tamanho=12)
    capa.texto(60, "1. Confira se o caderno tem 5 questões inventadas.")

    p = Pagina(doc)
    forma = p.p.new_shape()  # a linha entre as colunas e um pontinho no canto, num desenho só
    forma.draw_rect(pymupdf.Rect(297, 40, 298, 800))
    forma.draw_rect(pymupdf.Rect(24, 24, 24.7, 24.7))
    forma.finish(fill=(0, 0, 0), color=None, width=0)
    forma.commit()
    p.texto(ESQUERDA, "Leia o Texto 1 para responder às questões 01 e 02.")
    p.texto(ESQUERDA, "Texto 1", negrito=True)
    topo = p.y - 11
    for linha in ("A nuvem inventada passou devagar sobre a cidade,", "deixou cair três gotas de chuva roxa",
                  "e foi embora antes do almoço."):  # fmt: skip
        p.p.draw_rect(pymupdf.Rect(ESQUERDA - 2, p.y - 9, 288, p.y + 3), color=None, fill=(0.98, 0.98, 0.98))  # fundo cinza do texto
        p.texto(ESQUERDA, linha)
    for borda in ((ESQUERDA - 4, topo, 290, topo + 0.5), (ESQUERDA - 4, p.y - 6, 290, p.y - 5.5),
                  (ESQUERDA - 4, topo, ESQUERDA - 3.5, p.y - 5.5), (289.5, topo, 290, p.y - 5.5)):  # moldura de linhas finas
        p.p.draw_rect(pymupdf.Rect(*borda), color=None, fill=(0, 0, 0))
    _questao(p, ESQUERDA, 1, "Qual é a cor da nuvem inventada?", ["Verde.", "Branca.", "Roxa.", "Laranja."])
    _questao(p, ESQUERDA, 2, "Quantas nuvens há no céu inventado?", ["Nenhuma.", "Uma.", "Três.", "Mil."])
    _questao(p, ESQUERDA, 3, "De que é feita a nuvem inventada?", ["Algodão.", "Pedra.", "Ferro.", "Vidro."])
    p.y += 10
    p.texto(ESQUERDA, "RASCUNHO", negrito=True)
    p.y = 50
    _questao(p, DIREITA, 4, "Onde mora a nuvem inventada?", ["No mar.", "No céu.", "Na terra.", "No fogo."])
    _questao(p, DIREITA, 5, "Quando chove na cidade inventada?", ["Nunca.", "Sempre.", "Às vezes.", "À tarde."])
    doc.save(caminho)
    return caminho


TRACOS = "▬" * 18


def _questao_com_tracos(p, x, numero, enunciado, alternativas):
    p.texto(x, "▬ ", avancar=False)
    if numero == 6:  # "QUESTÃO" em negrito e o número sem negrito
        p.texto(x + 12, "QUESTÃO", negrito=True, avancar=False)
        p.texto(x + 64, f"{numero:02d}", avancar=False)
    else:
        p.texto(x + 12, f"QUESTÃO {numero:02d}", negrito=True, avancar=False)
    p.texto(x + 80, TRACOS)
    p.y += 8
    p.texto(x, enunciado)
    p.y += 4
    for letra, alternativa in zip("ABCD", alternativas):
        p.texto(x, f"({letra}) {alternativa}")
    p.y += 12


def prova_com_tracos(caminho):
    """O outro modelo de caderno (2019 a 2022): "▬ QUESTÃO 01 ▬▬▬", a questão no alto da coluna da
    direita em várias páginas (não é cabeçalho repetido), o texto com os números de linha sem o zero
    ("1 A nuvem...", "2 deixou..."), "▬ RASCUNHO ▬▬▬", o quadro da capa desenhado num fundo e, na
    questão 6, só o "QUESTÃO" em negrito, e o rótulo miúdo da disciplina no pé de cada página
    ("Língua Inventada_Médio")."""
    doc = pymupdf.open()
    capa = Pagina(doc)
    capa.texto(150, "Concurso Público Inventado da Prefeitura de Nuvens")
    capa.texto(180, "ANALISTA DE CHUVAS", negrito=True, tamanho=16)
    capa.y = 420
    capa.p.draw_rect(pymupdf.Rect(80, 400, 560, 520), color=(0, 0, 0), fill=(0.85, 0.85, 0.85), width=1.5)
    capa.texto(250, "PROVAS", negrito=True, avancar=False)
    capa.texto(430, "QUESTÕES", negrito=True)
    capa.texto(400, "10/04/2026", tamanho=8, avancar=False)
    capa.y += 12
    for nome, faixa in (("Língua Inventada", "01 a 04"), ("Conhecimentos Específicos", "05 a 08")):
        capa.texto(200, nome, avancar=False)
        capa.texto(440, faixa)
        capa.y += 8
    capa.y = 600
    capa.texto(200, "LEIA ATENTAMENTE AS INSTRUÇÕES", negrito=True, tamanho=12)
    capa.texto(60, "1. Confira se o caderno tem 8 questões inventadas.")

    texto = ["A nuvem inventada passou devagar sobre a", "cidade, deixou cair três gotas de chuva", "roxa e foi embora antes do almoço. Depois",
             "voltou para buscar o guarda-chuva que tinha", "esquecido na praça, mas a praça também", "tinha ido embora com o vento.",
             "Ninguém sabe onde ficou o guarda-chuva", "nem a praça, nem o vento inventado,", "que nunca mais passou por ali."]  # fmt: skip
    numero = 1
    for pagina in range(3):
        p = Pagina(doc)
        p.y = 58
        if pagina == 0:
            p.texto(ESQUERDA, "Leia o Texto 1 para responder às questões de 01 a 02.")
            p.texto(ESQUERDA, "Texto 1", negrito=True)
            for n, linha in enumerate(texto, 1):
                p.texto(ESQUERDA + (5 if n < 10 else 0), str(n), tamanho=8, avancar=False)
                p.texto(ESQUERDA + 16, linha)
            p.y += 10
        while numero <= 8 and (numero - 1) // 3 == pagina or (numero == 7 and pagina == 2) or (numero == 8 and pagina == 2):
            if numero > 8:
                break
            _questao_com_tracos(p, ESQUERDA, numero, f"Pergunta inventada número {numero} sobre a nuvem?",
                                [f"Resposta {letra} da {numero}." for letra in "ABCD"])  # fmt: skip
            numero += 1
            if (numero - 1) % 3 == 2 or numero > 8:
                break
        p.texto(ESQUERDA, "▬ ", avancar=False)
        p.texto(ESQUERDA + 12, "RASCUNHO", negrito=True, avancar=False)
        p.texto(ESQUERDA + 80, TRACOS)
        p.y = 58
        if numero <= 8:
            _questao_com_tracos(p, DIREITA, numero, f"Pergunta inventada número {numero} sobre a chuva?",
                                [f"Resposta {letra} da {numero}." for letra in "ABCD"])  # fmt: skip
            numero += 1
        p.y = 803  # o rótulo miúdo da disciplina no pé da página, à direita
        p.texto(480, ("Língua Inventada_Médio", "Atualidades, história e geografia de Nuvens/GO_Médio Completo",
                          "Conhecimentos Específicos_Analista(a) de Chuvas_Médio")[pagina], tamanho=7)
    doc.save(caminho)
    return caminho


def gabarito(caminho, respostas=None, titulo="GABARITO FINAL"):
    respostas = respostas or respostas_certas()
    doc = pymupdf.open()
    p = Pagina(doc)
    p.texto(120, "Concurso Público Inventado da Câmara de Nuvens")
    p.texto(240, titulo, negrito=True)
    p.texto(200, "ANALISTA DE NUVENS", negrito=True)
    itens = list(respostas.items())
    for k in range(0, len(itens), 5):
        fila = itens[k:k + 5]
        for j, (n, _) in enumerate(fila):
            p.texto(150 + 67 * j, f"{n:02d}", avancar=False)
        p.y += 7
        for j, (n, letra) in enumerate(fila):
            p.texto(153 + 67 * j, "X" if letra is None else (f"{letra}*" if n == 2 else letra), avancar=False)
        p.y += 13
    p.texto(150, "* - Gabarito alterado    X - Questão anulada")
    doc.save(caminho)
    return caminho


if __name__ == "__main__":
    pasta = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    pasta.mkdir(parents=True, exist_ok=True)
    prova(pasta / "prova_analista_de_nuvens.pdf")
    gabarito(pasta / "gabarito_final_analista_de_nuvens.pdf")
    print(pasta)
