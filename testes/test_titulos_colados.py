"""Títulos de partes da prova colados na questão (programa/regras/titulos_colados.py). Textos inventados."""

import pytest

from programa.regras import titulos_colados as t

FRASE = "Assinale a opção correta sobre a pipa azul do menino."


@pytest.mark.parametrize(
    "antes",
    [
        "CONHECIMENTOS ESPECÍFICOS\n", "**CONHECIMENTOS ESPECÍFICOS**\n", "LÍNGUA PORTUGUESA.\n", "PREFEITURA DA TORRE/2024 CONCURSO PÚBLICO\n",
        "CONCURSO PÚBLICO\n**CONHECIMENTOS GERAIS**\n", "CONHECIMENTOS GERAIS\n**LEGISLAÇÃO ESPECÍFICA**\n", "BLOCO II\n", "**CONCURSO PÚBLICO**\n**TORRE DO SUL/2024**\n", "**CONHECIMENTOS ESPECÍFICOS – 30 Questões**\n", "**200, 201 e 202**\n**LEGISLAÇÃO APLICADA**\n", "MATEMÁTICA\n",
        ".\n(D) coragem, calma e cortesia .\nCONHECIMENTOS ESPECÍFICOS\n", "a nuvem do quintal. (C) o vento; (D) a chuva. (E) o sol\nCONHECIMENTOS ESPECÍFICOS\n",
    ],
)  # fmt: skip
def test_titulo_no_comeco_sai(antes):
    assert t.do_comeco(antes + FRASE) == FRASE


@pytest.mark.parametrize(
    "texto",
    [
        "A PIPA E O VENTO\n" + FRASE, "TEXTO I\n" + FRASE, "HISTÓRIA DE UMA PIPA\n" + FRASE, "Associe o conhecimento ao conceito.\n**CONHECIMENTOS**\n1 - Pipa 2 - Nuvem",
        "CONHECIMENTOS ESPECÍFICOS", "CONHECIMENTOS ESPECÍFICOS\nda pipa são importantes para o menino do quintal.", "SELECT NOME\nFROM PIPAS\n" + FRASE, FRASE,
    ],
)  # fmt: skip
def test_outros_comecos_ficam(texto):
    assert t.do_comeco(texto) == texto


@pytest.mark.parametrize(
    "depois",
    ["\nCONHECIMENTOS ESPECÍFICOS", "\nNOÇÕES DE DIREITO PENAL E\nDIREITO CIVIL", "\nSISTEMAS HIDRÁULICOS DE SANEAMENTO", "\nLEGISLAÇÃO DA CIDADE DA TORRE\nAs questões abaixo são da lei das pipas.", "\nBLOCO II"],
)  # fmt: skip
def test_titulo_no_fim_sai(depois):
    assert t.do_fim("A pipa azul voa." + depois) == "A pipa azul voa."


@pytest.mark.parametrize(
    "texto",
    ["o menino trabalha no\nMINISTÉRIO DAS NUVENS.", "A sigla é\nOSCIP.", "Marque a\nCORRETA.", "SELECT NOME\nFROM PIPA;", "V, F, V.\nV, V, F.", "DIREITO CIVIL", "A pipa voa."],
)  # fmt: skip
def test_outros_fins_ficam(texto):
    assert t.do_fim(texto) == texto


def test_alternativa_curta_com_o_titulo_na_mesma_linha():
    assert t.do_fim("72% CONHECIMENTOS SOBRE A TORRE") == "72%" and t.do_fim("32 NOÇÕES DE PIPAS") == "32" and t.do_fim("80,0% DOS MENINOS") == "80,0% DOS MENINOS"


def test_texto_sem_as_instrucoes_da_prova():
    apoio = "Conta uma lenda inventada que a pipa azul do menino voou por cima da torre."
    assert t.do_texto("Marque na folha de respostas.\nPROVA OBJETIVA\n" + apoio) == apoio
    assert t.do_texto("CONHECIMENTOS COMPLEMENTARES\n" + apoio) == apoio and t.do_texto(apoio) == apoio
    assert t.do_texto("Uma pipa.\nLÍNGUA PORTUGUESA\n" + apoio) == "Uma pipa.\nLÍNGUA PORTUGUESA\n" + apoio


def test_questao_de_multipla_e_item():
    assert t.arrumar("BLOCO II\n" + FRASE, ["azul.", "verde.\nDIREITO CIVIL"]) == (FRASE, ["azul.", "verde."])
    assert t.arrumar("A pipa voa.\nCONHECIMENTOS ESPECÍFICOS", []) == ("A pipa voa.", [])


def test_instrucoes_da_prova_saem_da_frente_do_texto():
    apoio = "A horta inventada da escola tem couve, alface e um pé de jiló.\n\nCom base no texto, julgue os itens."
    instrucoes = (
        "não receberão pontuação negativa. Use a folha de respostas, único documento válido para a correção das suas provas objetivas.\n"
        "• Os dados da situação hipotética deverão ser considerados premissa(s) para o julgamento da assertiva proposta.\n"
        "• Eventuais espaços livres poderão ser utilizados para anotações, rascunhos etc.\n")
    assert t.do_texto(instrucoes + apoio) == apoio and t.do_texto(instrucoes + "CONHECIMENTOS BÁSICOS\n" + apoio) == apoio
    assert t.do_texto(apoio.replace(" Com", " ! F i m D o T e x t o ! Com").replace("\n\n", " ! F i m D o T e x t o !\n\n")) == apoio


def test_primeira_linha_do_paragrafo_volta_para_o_resto_dele():
    assert t.do_texto("Joana resolveu plantar no quintal\n\ncouve e alface.") == "Joana resolveu plantar no quintal couve e alface."
    for certo in ("Plantar é bom.\n\ne colher também.", "Texto 1\n\nJoana plantou couve."):
        assert t.do_texto(certo) == certo
