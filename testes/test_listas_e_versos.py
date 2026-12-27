"""Listas com o recuo ao contrário, itens sem ponto e versos: cada um na sua linha. Textos inventados."""

import pytest

from programa.regras import pdf


def _linhas(*tudo, x0=50.0, largura=5.0):
    """(recuo, texto[, fim]) de cima para baixo; o fim é o da letra, se não vier."""
    saida = []
    for k, (recuo, texto, *fim) in enumerate(tudo):
        esquerda = x0 + recuo
        saida.append(pdf.Linha(0, esquerda, 100 + 12 * k, fim[0] if fim else esquerda + largura * len(texto), 110 + 12 * k, texto, texto, 10, False, 0, recuo))
    return saida


CHEIA = 300


def test_item_com_o_recuo_ao_contrario_nao_quebra_no_meio():
    texto = pdf.juntar_linhas(_linhas(
        (0, "Sobre a pipa inventada, considere as afirmações:", CHEIA),
        (0, "I a pipa azul voa como pressuposto do Estado", CHEIA), (20, "Democrático dos ventos, fundado no", CHEIA), (20, "sopro geral.", 110),
        (0, "II os aspectos históricos das pipas dos", CHEIA), (20, "povos da praia inventada.", 200),
        (0, "III utilizar a pipa sem linha.", 210),
        (0, "Estão corretos, apenas:", 170)))  # fmt: skip
    assert texto.split("\n") == [
        "Sobre a pipa inventada, considere as afirmações:",
        "I a pipa azul voa como pressuposto do Estado Democrático dos ventos, fundado no sopro geral.",
        "II os aspectos históricos das pipas dos povos da praia inventada.",
        "III utilizar a pipa sem linha.",
        "Estão corretos, apenas:",
    ]


@pytest.mark.parametrize("marca", ["( )", "(...)", "(__)", "2-", "iii)"])
def test_marcadores_que_comecam_item(marca):
    texto = pdf.juntar_linhas(_linhas(
        (0, "Marque o que se diz da pipa.", 190), (0, f"{marca} A pipa inventada estabelece quais ventos", CHEIA), (15, "devem ser soprados.", 150),
        (0, f"{marca} A pipa inventada voa.", 170)))  # fmt: skip
    assert texto.split("\n") == ["Marque o que se diz da pipa.", f"{marca} A pipa inventada estabelece quais ventos devem ser soprados.", f"{marca} A pipa inventada voa."]


def test_marca_num_pedaco_e_texto_noutro():
    linhas = [pdf.Linha(0, 50, 100, 200, 110, "Julgue as frases.", "Julgue as frases.", 10, False, 0, 0)]
    for k, (texto, segue) in enumerate((("A NR inventada estabelece quais pipas", "são azuis."), ("A NR inventada estabelece os limites", "do vento."))):
        y = 115 + 30 * k
        linhas += [pdf.Linha(0, 50, y, 62, y + 10, "( )", "( )", 10, False, 0, 0), pdf.Linha(0, 80, y, 300, y + 10, texto, texto, 10, False, 0, 30),
                   pdf.Linha(0, 80, y + 12, 140, y + 22, segue, segue, 10, False, 0, 30)]  # fmt: skip
    assert pdf.juntar_linhas(linhas).split("\n") == [
        "Julgue as frases.", "( ) A NR inventada estabelece quais pipas são azuis.", "( ) A NR inventada estabelece os limites do vento."]  # fmt: skip


def test_v_e_f_entre_parenteses_no_meio_da_frase_nao_sao_itens():
    texto = pdf.juntar_linhas(_linhas((0, "Avalie as frases sobre a pipa e assinale", CHEIA), (0, "(V) para a verdadeira e (F) para a falsa.", 260)))
    assert texto == "Avalie as frases sobre a pipa e assinale (V) para a verdadeira e (F) para a falsa."


def test_numero_que_continua_a_frase_nao_e_item():
    texto = pdf.juntar_linhas(_linhas((0, "A lei inventada foi aprovada em", CHEIA), (0, "1 turno e depois confirmada em", CHEIA), (0, "2 turnos pela câmara das pipas.", 210)))
    assert texto == "A lei inventada foi aprovada em 1 turno e depois confirmada em 2 turnos pela câmara das pipas."


def test_versos_ficam_cada_um_na_sua_linha():
    versos = ["Quero a pipa no telhado", "Quero o vento, quero o sol", "Quero a rua", "Quero a linha bem comprida", "E o menino a correr"]
    texto = pdf.juntar_linhas(_linhas(
        (0, "Leia os versos inventados a seguir, de um poeta que não existe", 360), (0, "em livro nenhum da praia.", 180), *[(0, v) for v in versos],
        (0, "Considerando os versos acima, assinale o que o poeta inventado", 360), (0, "mais deseja na vida.", 150)))  # fmt: skip
    linhas = texto.split("\n")
    assert linhas[0] == "Leia os versos inventados a seguir, de um poeta que não existe em livro nenhum da praia."
    assert linhas[1:6] == versos
    assert linhas[6] == "Considerando os versos acima, assinale o que o poeta inventado mais deseja na vida."


def test_paragrafo_comum_continua_inteiro():
    frases = ["A pipa inventada pela Companhia de Ventos do", "Norte foi solta na praia de Itapuã, onde o", "Menino do Rio corria com Maria da Glória e", "Pedro, que segurava a linha comprida da", "Companhia, até o fim da tarde."]
    assert pdf.juntar_linhas(_linhas(*[(0, f, 268 + (3 * k) % 7) for k, f in enumerate(frases[:-1])], (0, frases[-1], 200))) == " ".join(frases)


def test_item_comprido_da_lista_continua_na_linha_de_baixo():
    texto = pdf.juntar_linhas(_linhas(
        (0, "Relacione.", 100), (0, "1. Departamento das Pipas de Transportes", CHEIA), (12, "(DPT)", 90), (0, "2. Ministério dos Ventos", 170),
        (0, "3. Companhia das Linhas", 165), (0, "4. Empresa de Rabiolas de Belo Vento", CHEIA), (12, "(EBV)", 90)))  # fmt: skip
    assert texto.split("\n") == ["Relacione.", "1. Departamento das Pipas de Transportes (DPT)", "2. Ministério dos Ventos", "3. Companhia das Linhas",
                                 "4. Empresa de Rabiolas de Belo Vento (EBV)"]  # fmt: skip
