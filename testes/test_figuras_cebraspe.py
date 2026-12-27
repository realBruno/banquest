"""As figuras e as fórmulas dos cadernos do Cebraspe: cada uma no item ou no texto que a cita. Tudo inventado."""

import pymupdf
import pytest

from programa.fontes import cebraspe
from testes.prova_nucepe_em_pdf import NORMAL, disponivel

pytestmark = pytest.mark.skipif(not disponivel, reason="sem a fonte DejaVu")


class Caderno:
    """Um caderno de uma coluna de itens, escrito linha por linha, com o traço que separa os itens."""

    def __init__(self):
        self.documento = pymupdf.open()
        self.nova_pagina()

    def nova_pagina(self):
        self.pagina = self.documento.new_page(width=595, height=842)
        self.pagina.insert_font(fontname="dvs", fontfile=str(NORMAL))
        self.pagina.insert_text((330, 60), "(a coluna da direita fica vazia)", fontname="dvs", fontsize=10)
        self.y = 60

    def linhas(self, *linhas, x=28):
        for linha in linhas:
            self.pagina.insert_text((x, self.y), linha, fontname="dvs", fontsize=10)
            self.y += 13
        self.y += 5

    def item(self, numero, *linhas):
        self.pagina.insert_text((28, self.y - 0.5), str(numero), fontname="cour", fontsize=8)
        self.linhas(*linhas, x=47)

    def traco(self):
        self.pagina.draw_line((28, self.y - 6), (290, self.y - 6), width=0.8)
        self.y += 12

    def figura(self, altura=60, legenda=None):
        forma = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 40), False)
        forma.set_rect(forma.irect, (60, 120, 200))
        lugar = (90, self.y, 230, self.y + altura)
        self.pagina.insert_image(lugar, pixmap=forma, keep_proportion=False)
        self.y += altura + 12
        if legenda:
            self.linhas(legenda, x=130)
        self.y += 6
        return lugar

    def ler(self, pasta, numeros):
        caminho = pasta / "TIN13_001_01.pdf"
        self.documento.save(caminho)
        lida = cebraspe.ler_prova(caminho, numeros, lambda _, f: (f.pagina, round(f.x0), round(f.y0), round(f.x1), round(f.y1)))
        return {q["numero"]: q for q in lida["questoes"]}, lida["textos"]


def cobre(recorte, lugar, folga=4):
    return recorte[1] <= lugar[0] + folga and recorte[2] <= lugar[1] + folga and recorte[3] >= lugar[2] - folga and recorte[4] >= lugar[3] - folga


def comeco(caderno):
    caderno.linhas("Acerca das nuvens inventadas da vila,", "julgue os itens a seguir.")
    caderno.item(1, "As nuvens da vila mudam de cor nos", "dias de festa.")


def test_a_figura_embaixo_do_item_que_a_cita_e_dele(tmp_path):
    c = Caderno()
    comeco(c)
    c.item(2, "A figura a seguir mostra a torre velha", "da vila inventada.")
    lugar = c.figura(legenda="Figura I")
    c.traco()
    c.linhas("Com relação à chuva imaginária, julgue", "os próximos itens.")
    c.item(3, "A chuva imaginária cai às terças.")
    questoes, textos = c.ler(tmp_path, [1, 2, 3])
    assert len(questoes[2]["imagens"]) == 1 and cobre(questoes[2]["imagens"][0], lugar)
    assert not questoes[3]["imagens"] and "[figura" not in textos[questoes[3]["texto"]][0]
    assert "Figura I" not in textos[questoes[3]["texto"]][0], "a legenda vai na imagem do item"


def test_o_item_continua_embaixo_da_figura_dele(tmp_path):
    c = Caderno()
    comeco(c)
    c.item(2, "A direção da escola encheu com as pipas", "azuis o quadro abaixo.")
    c.figura()
    c.linhas("Há mais de dez formas distintas de", "distribuir as pipas nesse quadro.", x=47)
    c.item(3, "A chuva imaginária cai às terças.")
    questoes, _ = c.ler(tmp_path, [1, 2, 3])
    assert questoes[2]["enunciado"].startswith("A direção da escola") and questoes[2]["enunciado"].endswith("distribuir as pipas nesse quadro.")
    assert len(questoes[2]["imagens"]) == 1 and questoes[3]["texto"] == questoes[1]["texto"]


def test_a_figura_citada_no_texto_nao_fica_no_item_de_cima(tmp_path):
    c = Caderno()
    comeco(c)
    c.item(2, "O caderno azul fica guardado na torre.")
    lugar = c.figura()
    c.linhas("Considerando a figura acima, que mostra", "o relógio da vila, julgue os itens.")
    c.item(3, "O relógio da vila marca meio-dia.")
    questoes, textos = c.ler(tmp_path, [1, 2, 3])
    assert not questoes[2]["imagens"] and questoes[2]["enunciado"] == "O caderno azul fica guardado na torre."
    texto, imagens = textos[questoes[3]["texto"]]
    assert texto.startswith("[figura 1]") and len(imagens) == 1 and cobre(imagens[0], lugar)


def test_desenho_feito_de_tracos_vira_figura_inteira(tmp_path):
    c = Caderno()
    comeco(c)
    c.item(2, "O caderno azul fica guardado na torre.")
    y = c.y
    for k in range(4):
        c.pagina.draw_line((80, y + 14 * k), (220, y + 14 * k), width=0.6)
        c.pagina.draw_line((80 + 40 * k, y), (80 + 40 * k, y + 42), width=0.6)
    c.pagina.insert_text((228, y + 20), "R", fontname="dvs", fontsize=9)
    c.pagina.insert_text((64, y + 20), "v", fontname="dvs", fontsize=9)
    c.y = y + 70
    c.linhas("Considerando o circuito da figura acima,", "julgue os itens que se seguem.")
    c.item(3, "A corrente inventada é nula.")
    questoes, textos = c.ler(tmp_path, [1, 2, 3])
    texto, imagens = textos[questoes[3]["texto"]]
    assert not questoes[2]["imagens"] and len(imagens) == 1 and cobre(imagens[0], (80, y, 200, y + 42), folga=6)
    assert "julgue os itens que se seguem." in texto


def test_o_item_cortado_por_uma_formula_mostra_a_prova_impressa(tmp_path):
    c = Caderno()
    comeco(c)
    c.item(2, "A altura da pipa inventada, em metros,", "é dada pela equação")
    lugar = c.figura(altura=22)
    c.linhas("em que t representa o tempo de voo.")
    c.traco()
    c.linhas("Com relação à chuva imaginária, julgue", "os próximos itens.")
    c.item(3, "A chuva imaginária cai às terças.")
    questoes, textos = c.ler(tmp_path, [1, 2, 3])
    assert questoes[2]["enunciado"].startswith("A altura da pipa inventada") and "[figura 1]" in questoes[2]["enunciado"]
    assert len(questoes[2]["imagens"]) == 1 and cobre(questoes[2]["imagens"][0], (*lugar[:3], lugar[3] + 20)), "o recorte vai até o fim do item"
    assert textos[questoes[3]["texto"]][0] == "Com relação à chuva imaginária, julgue os próximos itens."


def test_texto_com_o_vao_da_formula_mostra_a_prova_impressa(tmp_path):
    c = Caderno()
    c.linhas("O consumo de chuva da vila, em litros,", "é estimado pela equação , em que t = 0", "representa o ano da primeira festa.", x=46)
    c.linhas("Com base nessas informações, julgue os", "itens a seguir.")
    c.item(1, "O consumo cresce com o tempo.")
    c.item(2, "Em t = 1, o consumo é nulo.")
    c.item(3, "O consumo nunca diminui.")
    questoes, textos = c.ler(tmp_path, [1, 2, 3])
    texto, imagens = textos[questoes[1]["texto"]]
    assert "O texto, como está na prova impressa:\n[figura 1]" in texto and len(imagens) == 1
    assert texto.endswith("julgue os itens a seguir.") and "é estimado pela equação […]" in texto


def test_anteriormente_nao_chama_o_texto_de_antes(tmp_path):
    c = Caderno()
    c.linhas("As nuvens inventadas mudam de cor", "conforme o humor dos moradores.")
    c.linhas("Autor Inventado. Crônicas.")
    c.linhas("Com base no texto acima, julgue os itens.")
    c.item(1, "As nuvens mudam de cor.")
    c.item(2, "Os moradores não têm humor.")
    c.linhas("Considere uma urna com as pipas citadas", "anteriormente. Julgue os próximos itens.")
    c.item(3, "Há mais pipas azuis que verdes.")
    questoes, textos = c.ler(tmp_path, [1, 2, 3])
    assert "humor dos moradores" in textos[questoes[1]["texto"]][0]
    assert "humor dos moradores" not in textos[questoes[3]["texto"]][0]


def test_a_sobra_do_item_nao_vira_texto_de_apoio(tmp_path):
    c = Caderno()
    comeco(c)
    c.item(2, "O comprimento da ponte inventada, medido em um dia frio,", "é maior que")
    c.linhas("3.000 m .", x=150)
    c.y += 10
    c.item(3, "A ponte inventada tem duas pistas em cada sentido.")
    questoes, textos = c.ler(tmp_path, [1, 2, 3])
    assert questoes[3]["texto"] == questoes[2]["texto"] and not any("3.000" in t[0] for t in textos.values())
    assert questoes[2]["imagens"] and "impressa" in questoes[2]["enunciado"], "a prova impressa mostra o item inteiro"


def test_depois_do_traco_comeca_outro_texto_mesmo_recuado(tmp_path):
    c = Caderno()
    comeco(c)
    c.item(2, "A ponte inventada foi pintada de verde no ano passado.")
    c.traco()
    c.linhas("e o lago inventado tem dois metros, julgue os itens", x=47)
    c.linhas("a seguir.")
    c.item(3, "O lago inventado seca no verão.")
    questoes, textos = c.ler(tmp_path, [1, 2, 3])
    assert questoes[2]["enunciado"] == "A ponte inventada foi pintada de verde no ano passado."
    assert "lago inventado tem dois metros" in textos[questoes[3]["texto"]][0]


def test_a_tabela_da_outra_pagina_nao_entra_no_item(tmp_path):
    c = Caderno()
    comeco(c)
    c.item(2, "A loja inventada fechou o ano com lucro, sem empréstimo.")
    c.nova_pagina()
    c.linhas("saldo", x=47)
    c.linhas("conta caixa 100", "Com base no quadro acima, julgue o item a seguir.")
    c.item(3, "A loja inventada tem 100 reais em caixa.")
    questoes, _ = c.ler(tmp_path, [1, 2, 3])
    assert questoes[2]["enunciado"] == "A loja inventada fechou o ano com lucro, sem empréstimo."
