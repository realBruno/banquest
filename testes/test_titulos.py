"""A matéria que o título impresso na prova diz (programa/regras/titulos.py)."""

import pytest

from programa.regras import titulos

MATERIAS = {n: k for k, n in enumerate(
    ["Língua Portuguesa", "Raciocínio Lógico", "Matemática", "Direito Constitucional", "Direito Administrativo", "Direito Processual do Trabalho",
     "Direito Processual Civil", "Administração Pública", "Língua Inglesa", titulos.DO_ORGAO], 1)}  # fmt: skip


@pytest.mark.parametrize(("titulo", "materia"), [
    ("Noções de Direito Processual do Trabalho", "Direito Processual do Trabalho"),
    ("**DIREITO CONSTITUCIONAL**", "Direito Constitucional"),
    ("2. Noções Básicas de Direito Administrativo", "Direito Administrativo"),
    ("Português", "Língua Portuguesa"),
    ("Língua Portuguesa/Redação Oficial", "Língua Portuguesa"),
    ("Raciocínio Lógico-Matemático", "Raciocínio Lógico"),
    ("Matemática II", "Matemática"),
    ("Regimento Interno do Tribunal da Vila das Nuvens", titulos.DO_ORGAO),
    ("LEGISLAÇÃO ESPECÍFICA DA VILA DAS NUVENS", titulos.DO_ORGAO),
    ("LEGISLAÇÃO ESPECÍFICA", None),  # não diz de quê
    ("Direito Constitucional e Administrativo", None),  # duas matérias
    ("Matemática e Raciocínio Lógico", None),
    ("CONHECIMENTOS ESPECÍFICOS", None),
    ("Noções de Direito", None),
    ("", None),
])  # fmt: skip
def test_materia_do_titulo(titulo, materia):
    assert titulos.materia_do_titulo(titulo, MATERIAS) == MATERIAS.get(materia)


def _ate_onde(nome, escolhidas, combinam=()):
    return titulos.onde_vale(nome, [(e, k in combinam) for k, e in enumerate(escolhidas)])


def test_onde_o_titulo_vale():
    dpt, dpc, inf = "Direito Processual do Trabalho", "Direito Processual Civil", "Informática"
    assert _ate_onde(dpt, [dpc] * 8) == 8
    assert _ate_onde(dpt, [dpt, dpc, inf, inf, inf]) == 2
    assert _ate_onde(dpt, [dpt, dpc, dpc, inf, inf]) == 5
    assert _ate_onde(dpt, [dpt, dpt, "Medicina", dpt, inf, "Economia", dpc, dpt]) == 8  # soltas no meio não cortam
    assert _ate_onde(dpt, [dpt, dpt, dpc, "Medicina", inf, "Economia", "Medicina"]) == 3  # a parte específica, misturada
    assert _ate_onde("Língua Inglesa", ["Medicina"] * 25, combinam=range(8)) == 8
    assert _ate_onde("Língua Inglesa", ["Medicina"] * 25) == 0
    assert _ate_onde("Informática", ["Tecnologia da Informação"] * 10) == 10
    assert _ate_onde("Informática", ["Tecnologia da Informação"] * 20) == 0  # cargo de TI
    assert _ate_onde("Atualidades", ["História"] * 5) == 5
    assert _ate_onde("Atualidades", ["História"] * 30) == 0
    assert _ate_onde(dpt, []) == 0


def test_a_questao_combina_com_o_titulo():
    assert titulos.combina("Língua Inglesa", "According to the text, the cloud is", ["a friend of the wind", "sad and slow"])
    assert titulos.combina("Língua Inglesa", "Segundo o autor,", ["sim"], apoio="The wind and the cloud are friends of the lighthouse in that town.")
    assert not titulos.combina("Língua Inglesa", "Qual remédio inventado cura a nuvem?", ["o azul", "o verde"])
    assert titulos.combina("Língua Portuguesa", "O sinal de crase está certo em:")
    assert not titulos.combina("Língua Portuguesa", "Qual é a pressão da nuvem?")


@pytest.mark.parametrize(("enunciado", "sim"), [
    ("Na vila das Nuvens, cabe recurso de revista da decisão que", True),
    ("Ana ajuizou reclamações trabalhistas na vila. O juiz deve", True),
    ("Segundo a CLT, a audiência inventada", True),
    ("O reclamado da reclamação constitucional deve", False),
    ("Cabe agravo de instrumento na vila das Nuvens quando", False),
])  # fmt: skip
def test_processo_do_trabalho(enunciado, sim):
    assert titulos.e_processo_do_trabalho(enunciado, ["sim", "não"]) is sim


@pytest.mark.parametrize(("enunciado", "sim"), [
    ("Seria mantida a correção gramatical do texto se a vírgula inventada fosse retirada.", True),
    ("A palavra “nuvem” (R.4) está empregada como adjetivo.", True),
    ("A frase em que a concordância do verbo está de acordo com a norma-padrão da Língua Portuguesa é:", True),
    ("No código, a variável “nuvem” (R.4) recebe o valor 5.", False),
    ("O verificador aponta erros de acentuação gráfica no editor de textos inventado.", False),
    ("A nuvem inventada chove de acordo com a lei.", False),
    ("Preservam-se os sentidos originais dessas práticas da vila.", False),
])  # fmt: skip
def test_de_portugues(enunciado, sim):
    assert titulos.e_de_portugues(enunciado) is sim


def test_lingua_do_texto():
    assert titulos.lingua_do_texto("The invented cloud is the friend of the wind and it was seen in that town by a man who had come from the north with " * 2) == "Língua Inglesa"
    assert titulos.lingua_do_texto("La nube inventada es amiga del viento y los niños la miran por la tarde en el pueblo, pero muy pocos la ven al amanecer con su abuela " * 2) == "Língua Espanhola"
    assert titulos.lingua_do_texto("A nuvem inventada é amiga do vento e os meninos olham para ela de tarde na vila, mas são poucos os que a veem de manhã com uma avó " * 2) == "Língua Portuguesa"
    assert titulos.lingua_do_texto("The cloud") is None
