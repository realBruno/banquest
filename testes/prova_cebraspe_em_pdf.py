"""Caderno e gabarito inventados em PDF com a diagramação dos cadernos antigos do Cebraspe. Tudo inventado.

O caderno, para o leitor aprender a lidar:

- "CESPE/UnB – TIN" no alto de cada página (a sigla do órgão);
- capa com as instruções de certo ou errado, na largura toda, com marcadores "•";
- um texto de apoio com números de linha pequenos ("1", "4") à esquerda e a referência em letra miúda;
- o comando na margem ("Com relação ao texto acima, julgue os itens a seguir.");
- o número de cada item numa fonte própria, que o PDF não traduz: 1 sai "6", 2 sai "=", 10 sai "65"
  (a troca dos cadernos reais: 0→5, 1→6, 2→=, 3→>, 4→?, 5→@, 6→A, 7→B, 8→C, 9→D);
- o número na altura da primeira linha do item, e o texto do item recuado;
- um segundo comando, sobre outro assunto, e um terceiro, que volta ao texto ("Ainda com relação ao
  texto"): o texto de apoio vale de novo;
- um título numa fonte embaralhada ("oRpTre_f"), que sai;
- na página 2, os números numa fonte de outro nome e mesmo tamanho (o PDF guarda a fonte em pedaços).

O gabarito é a tabela do Cebraspe: uma linha de números de item e, embaixo, as letras C, E ou X
(anulado); as células vazias da última linha saem como "0".

Para gerar os PDFs:

    .venv/bin/python -m testes.prova_cebraspe_em_pdf PASTA
"""

import sys
from pathlib import Path

import pymupdf

from testes.prova_nucepe_em_pdf import NEGRITO, NORMAL, disponivel  # noqa: F401 (disponivel: os testes usam)

TROCA = dict(zip("0123456789", "56=>?@ABCD"))
TEXTO = [  # na coluna da esquerda, como nos cadernos reais
    "As nuvens inventadas de Vila Serena",
    "mudam de cor conforme o humor dos",
    "moradores. Nos dias de festa, ficam",
    "douradas; nos dias de chuva, ficam",
    "cinzentas e pesadas sobre os telhados",
    "antigos. Os meteorologistas da vila",
    "registram essas cores num caderno azul,",
    "guardado na torre do relógio.",
]
ITENS = {
    1: ["As nuvens de Vila Serena ficam", "douradas nos dias de festa, segundo", "o texto."],
    2: ["O caderno das cores fica guardado na", "biblioteca municipal."],
    3: ["Infere-se do texto que a cor das", "nuvens depende do humor dos moradores."],
    4: ["Nuvens cirrosas inventadas formam-se", "acima de dez mil metros imaginários."],
    5: ["A condensação inventada ocorre sempre", "ao meio-dia."],
    6: ["O granizo imaginário cai somente no", "inverno da vila."],
    7: ["O texto menciona uma torre onde fica", "o caderno azul."],
    8: ["Os telhados antigos aparecem no texto", "como lugar das nuvens cinzentas."],
    9: ["A palavra “douradas” refere-se às", "nuvens nos dias de festa."],
    10: ["O texto afirma que os meteorologistas", "trabalham à noite."],
}
RESPOSTAS = {1: "C", 2: "E", 3: "C", 4: "C", 5: None, 6: "E", 7: "C", 8: "C", 9: "C", 10: "E"}
COMANDOS = {
    1: ["Com relação ao texto acima e a seus", "aspectos linguísticos, julgue os itens."],
    4: ["Acerca das nuvens inventadas, julgue os", "itens seguintes."],
    7: ["Ainda com relação ao texto, julgue os", "próximos itens."],
}


def numero(n):
    return "".join(TROCA[a] for a in str(n))


def caderno(destino):
    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page(width=595, height=842)
    paginas = [doc[0], doc[1]]
    for p in paginas:
        p.insert_font(fontname="dvs", fontfile=str(NORMAL))
        p.insert_font(fontname="dvb", fontfile=str(NEGRITO))
        p.insert_text((260, 40), "CESPE/UnB – TIN", fontname="dvb", fontsize=9)
    p = paginas[0]
    y = 80
    for linha in ("De acordo com o comando a que cada um dos itens a seguir se refira, marque, na folha de",
                  "respostas, para cada item: o campo designado com o código C, caso julgue o item CERTO; ou",
                  "o campo designado com o código E, caso julgue o item ERRADO."):  # fmt: skip
        p.insert_text((46, y), linha, fontname="dvs", fontsize=9)
        y += 12
    p.insert_text((28, 80), "•", fontname="dvs", fontsize=9)
    p.insert_text((120, 140), "oRpTre_f", fontname="dvb", fontsize=10)
    p.insert_text((330, 170), "(a coluna da direita fica vazia)", fontname="dvs", fontsize=10)
    y = 170
    for k, linha in enumerate(TEXTO):
        p.insert_text((81 if k == 0 else 46, y), linha, fontname="dvs", fontsize=10)
        if k in (0, 3, 6):
            p.insert_text((34, y - 1), str(k + 1), fontname="dvs", fontsize=5)
        y += 13
    p.insert_text((120, y), "Autor Inventado. Crônicas das nuvens. 2026.", fontname="dvs", fontsize=6)
    y += 22
    pagina = 0
    for n in range(1, 11):
        if n == 8:
            pagina, y = 1, 80
        p = paginas[pagina]
        for linha in COMANDOS.get(n, []):
            p.insert_text((28, y), linha, fontname="dvs", fontsize=10)
            y += 13
        if n in COMANDOS:
            y += 6
        for k, linha in enumerate(ITENS[n]):
            if k == 0:  # na página 2, a fonte dos números vem noutro pedaço (outro nome, mesmo tamanho)
                p.insert_text((28, y - 0.5), numero(n), fontname="cour" if n < 8 else "cobo", fontsize=8)
            p.insert_text((47, y), linha, fontname="dvs", fontsize=10)
            y += 13
        y += 6
    doc.save(destino)
    return destino


def gabarito(destino):
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    p.insert_font(fontname="dvs", fontfile=str(NORMAL))
    p.insert_font(fontname="dvb", fontfile=str(NEGRITO))
    for k, linha in enumerate(("MINISTÉRIO DAS NUVENS INVENTADAS", "TRIBUNAL INVENTADO DE NUVENS (TIN)",
                               "CONCURSO PÚBLICO PARA PROVIMENTO DE VAGAS", "Cargo: Analista de Nuvens", "Aplicação: 3/3/2013")):  # fmt: skip
        p.insert_text((60, 60 + 14 * k), linha, fontname="dvb" if k < 3 else "dvs", fontsize=10)
    # Primeira linha da tabela: 1 a 6; segunda: 7 a 10 e duas células vazias ("0").
    for k, n in enumerate(range(1, 7)):
        p.insert_text((60 + 30 * k, 200), str(n), fontname="dvs", fontsize=9)
    for k, n in enumerate(range(1, 7)):
        p.insert_text((60 + 30 * k, 214), RESPOSTAS[n] or "X", fontname="dvs", fontsize=9)
    for k, n in enumerate(range(7, 11)):
        p.insert_text((60 + 30 * k, 240), str(n), fontname="dvs", fontsize=9)
    for k in range(2):
        p.insert_text((180 + 30 * k, 240), "0", fontname="dvs", fontsize=9)
    for k, n in enumerate(range(7, 11)):
        p.insert_text((60 + 30 * k, 254), RESPOSTAS[n] or "X", fontname="dvs", fontsize=9)
    p.insert_text((60, 300), "GABARITOS OFICIAIS DEFINITIVOS", fontname="dvb", fontsize=10)
    p.insert_text((60, 314), "Obs.: ( X ) item anulado.", fontname="dvs", fontsize=9)
    doc.save(destino)
    return destino


if __name__ == "__main__":
    pasta = Path(sys.argv[1])
    pasta.mkdir(parents=True, exist_ok=True)
    print(caderno(pasta / "TIN13_001_01.pdf"), gabarito(pasta / "Gab_definitivo_TIN13_001_01.PDF"))


ESTREITO_ESQUERDA = {
    1: ["As nuvens inventadas mudam de cor."],
    2: ["O caderno azul fica guardado na torre velha", "da vila inventada."],
}
ESTREITO_DIREITA = {
    3: ["A chuva imaginária cai às terças."],
    4: ["O granizo inventado é azul."],
}


def caderno_de_vao_estreito(destino):
    """Uma página com o vão entre as colunas estreito: a linha da esquerda e o comando da direita, na
    mesma altura, ficam a poucos pontos um do outro, e o PDF os junta numa linha só."""
    doc = pymupdf.open()
    doc.new_page(width=595, height=842)
    p = doc[0]
    p.insert_font(fontname="dvs", fontfile=str(NORMAL))
    fonte = pymupdf.Font(fontfile=str(NORMAL))
    margem = 47 + fonte.text_length(ESTREITO_ESQUERDA[2][0], fontsize=10) + 8  # o vão: 8 pontos
    assert 268 < margem < 294, margem
    p.insert_text((28, 80), "Julgue os itens a seguir, sobre as nuvens.", fontname="dvs", fontsize=10)
    y = 106
    for n, linhas in ESTREITO_ESQUERDA.items():
        for k, linha in enumerate(linhas):
            if k == 0:
                p.insert_text((28, y - 0.5), str(n), fontname="cour", fontsize=8)
            p.insert_text((47, y), linha, fontname="dvs", fontsize=10)
            y += 13
        y += 6
    # À direita, o comando começa na altura da primeira linha do item 2.
    y = 106 + 13 + 6
    p.insert_text((margem, y), "Acerca da chuva, julgue os itens.", fontname="dvs", fontsize=10)
    y += 19
    for n, linhas in ESTREITO_DIREITA.items():
        for k, linha in enumerate(linhas):
            if k == 0:
                p.insert_text((margem, y - 0.5), str(n), fontname="cour", fontsize=8)
            p.insert_text((margem + 18, y), linha, fontname="dvs", fontsize=10)
            y += 13
        y += 6
    for k in range(3):  # mais números na margem da direita, como numa página cheia
        p.insert_text((margem, 400 + 30 * k), str(5 + k), fontname="cour", fontsize=8)
        p.insert_text((margem + 18, 400 + 30 * k), "Item inventado de enchimento.", fontname="dvs", fontsize=10)
    doc.save(destino)
    return destino


# (item, [(recuo, linha)]) de cada coluna. O "x1" vai com o 1 pequeno, embaixo da linha.
DIREITA_ANTES_DO_MEIO = {
    "esquerda": [
        (1, [(19, "A cor das nuvens inventadas muda com o"), (19, "humor dos moradores da vila serena, e o"), (19, "caderno azul registra cada mudança.")]),
        (2, [(56, "Senhor Diretor,"), (56, "Seguem anexos os cadernos azuis"), (19, "das nuvens, vistos no último mês.")]),
        (3, [(19, "x² + x – 6 = 0.")]),
        (4, [(19, "<<07TINADM0000023I1185F_E\\C5\\X_21>>Se a"), (19, "nuvem é azul, então a torre é velha."), (19, "CONHECIMENTOS ESPECÍFICOS")]),
    ],
    "direita": [
        (5, [(18, "O relógio da torre atrasa às terças, como"), (18, "consta no caderno inventado.")]),
        (6, [(18, "A altura da nuvem x é igual a"), (18, "dez metros imaginários.")]),
        (7, [(18, "O granizo inventado é azul."), (18, "Ele cai somente no inverno da vila.")]),
    ],
}


def caderno_com_a_direita_antes_do_meio(destino):
    """A coluna da direita começa em 288, um pouco antes do meio da página (297). O número do item de lá, sozinho
    na linha, acaba antes do meio e parecia da coluna da esquerda: cortava o item ao lado."""
    doc = pymupdf.open()
    doc.new_page(width=595, height=842)
    p = doc[0]
    p.insert_font(fontname="dvs", fontfile=str(NORMAL))
    for lado, margem, y in (("esquerda", 28, 106), ("direita", 288, 119)):
        p.insert_text((margem, 80), {"esquerda": "Sobre as nuvens, julgue os itens.", "direita": "Sobre a torre, julgue os itens."}[lado], fontname="dvs", fontsize=10)
        for n, linhas in DIREITA_ANTES_DO_MEIO[lado]:
            for k, (recuo, linha) in enumerate(linhas):
                if k == 0:
                    p.insert_text((margem, y - 0.5), str(n), fontname="cour", fontsize=8)
                p.insert_text((margem + recuo, y), linha, fontname="dvs", fontsize=10)
                if n == 6 and k == 0:  # o índice: "x1"
                    p.insert_text((margem + 150, y + 2), "1", fontname="dvs", fontsize=6)
                y += 13
            y += 6
    doc.save(destino)
    return destino


MULTIPLA = {
    1: ("A respeito das nuvens inventadas de Vila Serena, assinale a opção correta.",
        ["Elas são sempre verdes.", "Mudam de cor conforme o humor dos moradores.", "Nunca aparecem no inverno.",
         "Ficam guardadas na torre.", "São feitas de algodão."]),
    2: ("Assinale a opção que indica onde fica o caderno azul.",
        ["Na biblioteca.", "Na prefeitura.", "Na torre do relógio.", "No porão da escola.", "Na casa do prefeito."]),
    3: ("Acerca da chuva imaginária, assinale a opção correta.",
        ["Cai às terças.", "Cai às quartas.", "Nunca cai.", "Cai só à noite.", "Cai em forma de flores."]),
    4: ("Assinale a opção que indica a cor do relógio.",
        ["Azul.", "Verde.", "Amarelo.", "Roxo.", "Laranja."]),
    5: ("Quem guarda a chave da torre?",
        ["O padeiro.", "A professora.", "O prefeito.", "A bibliotecária.", "Ninguém."]),
}
RESPOSTAS_MULTIPLA = {1: "B", 2: "C", 3: None, 4: "A", 5: "E"}
TEXTO_MULTIPLA = ["Em Vila Serena, as nuvens inventadas mudam de cor", "conforme o humor dos moradores, e o caderno azul",
                  "fica guardado na torre do relógio, longe da chuva.", "Ninguém sabe quem o escreveu."]


def caderno_multipla(destino, embaralhado=False):
    """Caderno de múltipla escolha da época: "QUESTÃO 1" em letra pequena, e as letras das alternativas
    numa fonte só delas. A questão 1 começa com "A respeito", que não é a alternativa A.

    `embaralhado`: o rótulo vem na fonte quebrada, como nos cadernos da Caixa de 2010 ("nrVpq_f_6")."""
    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page(width=595, height=842)
    for n in range(2):
        p = doc[n]
        p.insert_font(fontname="dvs", fontfile=str(NORMAL))
        p.insert_text((260, 40), "CESPE/UnB – TIN", fontname="dvs", fontsize=9)
    p = doc[0]
    p.insert_text((46, 80), "Nas questões a seguir, marque, para cada uma, a única opção correta.", fontname="dvs", fontsize=9)
    y = 120
    p.insert_text((28, y), "Texto para as questões de 1 a 2", fontname="dvs", fontsize=10)
    y += 22
    for k, linha in enumerate(TEXTO_MULTIPLA):
        if k % 3 == 0:  # o número da linha, em letra miúda, à esquerda
            p.insert_text((34, y - 1), str(k + 1), fontname="dvs", fontsize=5)
        p.insert_text((46, y), linha, fontname="dvs", fontsize=10)
        y += 14
    y += 16
    for n, (enunciado, alternativas) in MULTIPLA.items():
        if n == 4:  # as duas últimas na página 2
            p, y = doc[1], 80
        p.insert_text((35, y), f"nrVpq_f_{numero(n)}" if embaralhado else f"QUESTÃO {n}", fontname="dvs", fontsize=7)
        y += 18
        p.insert_text((28, y), enunciado, fontname="dvs", fontsize=10)
        y += 22
        for k, alternativa in enumerate(alternativas):
            p.insert_text((28, y), "ABCDE"[k], fontname="cour", fontsize=10)
            p.insert_text((47, y), alternativa, fontname="dvs", fontsize=10)
            y += 15
        y += 16
    doc.save(destino)
    return destino


def gabarito_multipla(destino):
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    p.insert_font(fontname="dvs", fontfile=str(NORMAL))
    p.insert_text((60, 60), "TRIBUNAL INVENTADO DE NUVENS (TIN)", fontname="dvs", fontsize=10)
    p.insert_text((60, 74), "Cargo: Procurador de Nuvens", fontname="dvs", fontsize=10)
    for k, n in enumerate(RESPOSTAS_MULTIPLA):  # a linha dos números, depois a das letras
        p.insert_text((60 + 30 * k, 200), str(n), fontname="dvs", fontsize=9)
    for k, n in enumerate(RESPOSTAS_MULTIPLA):
        p.insert_text((60 + 30 * k, 214), RESPOSTAS_MULTIPLA[n] or "X", fontname="dvs", fontsize=9)
    p.insert_text((60, 300), "GABARITOS OFICIAIS DEFINITIVOS", fontname="dvs", fontsize=10)
    doc.save(destino)
    return destino
