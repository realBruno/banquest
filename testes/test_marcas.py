"""Marcas de negrito, itálico e sublinhado sem par (programa/regras/marcas.py). Frases inventadas."""

import pytest

from programa.regras import marcas


@pytest.mark.parametrize(
    "errado, certo",
    [
        ("estão inclusos** no projeto.", "**estão inclusos** no projeto."),
        ("Tomada de contas:** é um exemplo.", "**Tomada de contas:** é um exemplo."),
        ("**A alternativa inteira em destaque.", "**A alternativa inteira em destaque.**"),
        ("**Um negrito que passa\nde uma linha** para a outra.", "**Um negrito que passa**\n**de uma linha** para a outra."),
        ("as atividades de ** ensino usam jogos", "as atividades de ensino usam jogos"),
        ("*o menino __correu__**, e a menina riu.*", "*o menino __correu__, e a menina riu.*"),
        ("*__Cola__**r* e *__Copiar__*", "*__Cola__r* e *__Copiar__*"),
        ("Observe a figura *a seguir**.*", "Observe a figura *a seguir.*"),
        ("um texto simples*.*", "um texto simples."),
        ("a soma S*n* dos termos", "a soma Sn dos termos"),
        ("I**-frio; **II**-quente", "**I**-frio; **II**-quente"),
        ("III e IV.__", "__III e IV.__"),
    ],
)
def test_a_marca_sem_par_se_resolve(errado, certo):
    assert marcas.arrumar(errado) == certo
    assert marcas.arrumar(certo) == certo


@pytest.mark.parametrize(
    "texto",
    [
        "um **par** e *outro* e __mais um__",
        "=(A1*A2)+A3",
        "=(1,02 ** 2)",
        "SELECT * FROM aluno",
        "O valor E(X*Y = y) cresce",
        "* em reais por unidade",
        "ficou na praça* no fim da tarde",
        "copiar *.txt para a pasta",
        "( __ ) Primeira afirmação ____ e segunda",
        "Nome_Estado ** Nome_Pacote",
        "for (i = 0; i < n; i++) { x = x*i; }",
        "Exibe “*10, 20, *40”.",
        "",
    ],
)
def test_o_que_nao_e_marca_fica(texto):
    assert marcas.arrumar(texto) == texto


@pytest.mark.parametrize(
    "errado, certo",
    [
        ("Sobre as abelhas, é **CORRETO**afirmar que:", "Sobre as abelhas, é **CORRETO** afirmar que:"),
        ("Marque o item**INCORRETO**para as abelhas", "Marque o item **INCORRETO** para as abelhas"),
        ("É __CORRETO__o que se diz em", "É __CORRETO__ o que se diz em"),
        ("Complete **CORRETAMENTE**a frase", "Complete **CORRETAMENTE** a frase"),
        ("**CORRETO**s", "**CORRETO**s"),
        ("**Assinale**CORRETO**assim**", "**Assinale**CORRETO**assim**"),
        ("está **CORRETO**, (**ERRADO**) ou **CORRETO**.", "está **CORRETO**, (**ERRADO**) ou **CORRETO**."),
    ],
)
def test_a_palavra_em_destaque_nao_fica_grudada(errado, certo):
    assert marcas.arrumar(errado) == certo


def test_a_lacuna_do_programa_e_a_seta_que_so_existem_na_fonte():
    assert marcas.arrumar("float nuvem;\n\uf04bI \uf04b } A lacuna \uf04bII\uf04b fica") == "float nuvem;\n...I... } A lacuna ...II... fica"
    assert marcas.arrumar("ID \uf0e0 Nome") == "ID → Nome"


def test_o_negrito_que_fecha_e_abre_no_mesmo_lugar():
    assert marcas.arrumar("assinale a afirmativa **__incorreta__****.**") == "assinale a afirmativa **__incorreta__.**"
    assert marcas.arrumar("alelos **At****A**") == "alelos **AtA**"
    assert marcas.arrumar("***Pipa**: brinquedo. ****Vento**: ar.") == "***Pipa**: brinquedo. ****Vento**: ar."


def test_negrito_do_numero_que_fechou_depois_da_lacuna_do_comeco():
    assert marcas.arrumar("_____** voou sobre a vila.\nAssinale a certa.") == "_____ voou sobre a vila.\nAssinale a certa."
    assert marcas.arrumar("_____** voou** sobre a vila.") == "_____** voou** sobre a vila."
