"""Fórmulas e botões que saíram do lugar na leitura (programa/regras/formulas.py). Frases inventadas."""

import pytest

from programa.regras import formulas


@pytest.mark.parametrize(
    "texto",
    [
        "A chance de sair uma bola verde é igual a .",
        "Sorteada uma pipa, a chance de ela ser azul é igual a __3__ . 16",
        "Ao se clicar o botão , a janela será fechada.",
        "O valor é dado por , em que m representa a massa da pipa.",
        "[figura 1]\nPara salvar o texto, é suficiente clicar a ferramenta .",
        "As frações somam menos de __2__ do total. 5",
    ],
)
def test_formula_fora_do_lugar(texto):
    assert formulas.desmontada("um texto bom", texto)


@pytest.mark.parametrize(
    "texto",
    [
        "Ao se clicar o botão\n[figura 1]\n, a janela será fechada.",
        "No trecho, a palavra __pipa__ é um substantivo.",
        "A letra __a__ em destaque é uma preposição.",
        "Complete: o menino ( . ) saiu de casa . . . e voltou.",
        "O preço passou de 3,5 para 4,2 reais.",
        "A opção correta é a, e não b.",
        "",
    ],
)
def test_texto_bom_fica(texto):
    assert not formulas.desmontada(texto)


@pytest.mark.parametrize(
    "texto, cortada",
    [
        ("No quintal da escola, a altura da pipa é medida pela", True),
        ("Nesse caso, a chance de o menino acertar é igual a", True),
        ("Nesse caso, a chance de o menino acertar é de 20%.", False),
        ("Pipa azul", False),
        ("O comando a seguir mostra as pipas: select nome from pipas where cor = azul", False),
        ("A área pintada da pipa do menino é representada por\n[figura 1]", False),
    ],
)
def test_frase_que_parou_no_meio(texto, cortada):
    assert formulas.cortada(texto) is cortada


def test_fica_o_que_se_le_antes_da_formula():
    assert formulas.ate_a_formula("Sorteada uma pipa, a chance de ela ser azul é igual a __3__ . 16") == "Sorteada uma pipa, a chance de ela ser azul é igual a […]"
    assert formulas.ate_a_formula("Clicar , e sair") == "" and formulas.ate_a_formula("Uma frase boa.") == "Uma frase boa."


@pytest.mark.parametrize("texto", ["A área da pipa é superior a 3.000 m .", "A chance segue a distribuição com p = ¹ . 2", "A pipa voa a uma altura\n__1__\n4\nda altura da casa."])
def test_pedacos_soltos(texto):
    assert formulas.desmontada(texto)


def test_frase_comum_com_espaco_antes_do_ponto_fica():
    assert not formulas.desmontada("O menino soltou a pipa no quintal .")


def test_alternativa_em_pedacos():
    assert all(formulas.em_pedacos(a) for a in ("cm. π", ". 2 __2 2__", "√ 3 x")) and not any(formulas.em_pedacos(a) for a in ("3 cm.", "32", "x + 2", "A pipa.", "I. e II."))


def test_matriz_e_ponto_solto_sao_formula_desmontada():
    assert formulas.desmontada("Se B = ⎡1 0 z ⎤ e a matriz A + B for simétrica") and formulas.ate_a_formula("Considere a matriz ⎡1 0⎤ dada") == "Considere a matriz […]"
    assert formulas.desmontada("então a integral ( ) > 1400 . .") and not formulas.desmontada("Era uma vez . . .")


def test_a_tabela_que_virou_uma_linha_so():
    achatada = "Considere o balanço da loja inventada.\nclientes 43.000 65.000 estoques 82.000 59.000 imobilizado 98.000 70.000 fornecedores 80.000 46.000 reservas 6.000 4.000 total 1 2"
    assert formulas.tabela_achatada(achatada) == 39 and formulas.desmontada(achatada)
    assert formulas.ate_a_formula(achatada) == "Considere o balanço da loja inventada."
    assert formulas.tabela_achatada("Em 10 de maio de 2014, a loja vendeu 3 canetas, 4 lápis, 5 cadernos, 6 réguas, 7 borrachas e 8 mochilas.") is None


@pytest.mark.parametrize("texto", ["A área da pipa é dada pela expressão , em que x é o lado.", "O modo da oficina pode ser mudado para .", "O menino deve usar as teclas , na oficina."])
def test_vao_no_lugar_da_formula_ou_do_botao(texto):
    assert formulas.desmontada(texto)


def test_fracoes_que_perderam_a_barra():
    assert formulas.fracoes_desfeitas(["1 5", "2 3 .", "1"]) and formulas.fracoes_desfeitas(["\n1 11.", "3π 4"])
    assert not formulas.fracoes_desfeitas(["3 e 5", "10 000", "3 250.", "1/5"]) and not formulas.fracoes_desfeitas(["1 5", "2", "3"])
    assert formulas.desmontada("1 4 ⁄ .") and not formulas.desmontada("1⁄4 da pipa")


def test_duas_colunas_de_associar_misturadas():
    misturada = "Associe as pipas aos donos.\nCOLUNA I COLUNA II\n1. Pipa de ( ) menino que mora\npapel. na rua de cima.\n2. Pipa de ( ) menina da oficina\npano.\n( ) avô inventado\nA ordem é"
    assert formulas.colunas_misturadas(misturada) == misturada.index("\nCOLUNA I")
    certas = ["1. Pipa ( ) menino\n2. Balão ( ) menina\n3. Peteca ( ) avô", "1. Pipa\n2. Balão\n( ) menino\n( ) menina\n( ) avô", "Marque:\n( ) voa\n( ) cai\n( ) roda",
              "I. ( ) A pipa voa.\nE voa alto.\nII. ( ) A pipa cai.\nIII. ( ) A pipa roda."]  # fmt: skip
    assert all(formulas.colunas_misturadas(t) is None for t in certas)
