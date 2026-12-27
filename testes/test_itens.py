"""Os itens "( )" de marcar V ou F, ou de numerar, cada um na sua linha (questões inventadas)."""

import json

import pytest

from programa.regras import atualizar_textos, bancas, classificador, correcao
from programa.regras.banco import gravacao
from programa.regras.texto import impressao, separar_itens
from testes.test_atualizar_textos import _lida, _questao

V_OU_F = "Sobre as pipas, marque V para as afirmativas verdadeiras e F para as falsas."


@pytest.mark.parametrize("grudado, certo", [
    (f"{V_OU_F} ( ) A pipa voa com vento. ( ) A pipa nada no rio. ( ) A pipa tem rabiola. As afirmativas são, respectivamente,",
     f"{V_OU_F}\n( ) A pipa voa com vento.\n( ) A pipa nada no rio.\n( ) A pipa tem rabiola.\nAs afirmativas são, respectivamente,"),
    ("Relacione.\n1. Pipa\n2. Peão ( ) voa ( ) roda Assinale a opção que indica a relação correta.",
     "Relacione.\n1. Pipa\n2. Peão\n( ) voa\n( ) roda\nAssinale a opção que indica a relação correta."),
    (f"{V_OU_F}\n(\n) A pipa voa. (\n) A pipa nada.", f"{V_OU_F}\n( ) A pipa voa.\n( ) A pipa nada."),
    ("Numere. (__) 0x0 = 1 (__) 1x1 = 1\nA sequência correta é", "Numere.\n( ) 0x0 = 1\n( ) 1x1 = 1\nA sequência correta é"),
    ("Marque.\n( ) O vento que sopra do mar para a terra de dia é a\nbrisa das pipas. ( ) A noite é escura.",
     "Marque.\n( ) O vento que sopra do mar para a terra de dia é a brisa das pipas.\n( ) A noite é escura."),
    ("Preencha os parênteses ( ) com V ou F. ( ) A pipa voa. ( ) A pipa nada.", "Preencha os parênteses ( ) com V ou F.\n( ) A pipa voa.\n( ) A pipa nada."),
    ("Marque. 1. ( ) A pipa voa. 2. ( ) A pipa nada.", "Marque.\n1. ( ) A pipa voa.\n2. ( ) A pipa nada."),
    ("Associe. ( ) .pipa ( ) %i ( ) “vento”", "Associe.\n( ) .pipa\n( ) %i\n( ) “vento”"),
])  # fmt: skip
def test_cada_item_na_sua_linha(grudado, certo):
    assert separar_itens(grudado) == certo
    assert separar_itens(certo) == certo
    assert impressao("multipla", grudado.replace("(__)", "( )"), []) == impressao("multipla", certo, [])


@pytest.mark.parametrize("texto", [
    "A fonte é v t t\n( ) cos( )\n= + °\n5 10 e a corrente i t t ( ) cos( ) = 2",
    "A média é ∑ ( ̅) ( ) ( ) da amostra de pipas.",
    "User = GetPipa( ) Password = GetVento( ) if User == 1",
    "O código chama new Pipa() e depois pipa.voar().",
    "Só um parêntese vazio ( ) aqui.",
])
def test_formula_e_codigo_ficam_como_estao(texto):
    assert separar_itens(texto) == texto


def test_corrigir_textos_separa_os_itens_do_banco_menos_na_questao_que_voce_mudou(con, pasta, tmp_path):
    destino = tmp_path / "fontes" / "fcc" / "lidas"
    (destino / "imagens").mkdir(parents=True)
    (destino / "pipas1.json").write_text(json.dumps(_lida()), encoding="utf8")
    bancas.trazer(con, pasta, tmp_path / "fontes", "fcc", modelo=classificador.Classificador())
    grudado = f"{V_OU_F} ( ) A pipa voa. ( ) A pipa nada."
    with gravacao(con):
        con.execute("UPDATE questao SET enunciado = ? WHERE codigo IN (?, ?)", (grudado, _questao(con, 1)["codigo"], _questao(con, 2)["codigo"]))
        con.execute("UPDATE questao SET alterada_em = '2027-01-01T10:00:00' WHERE codigo = ?", (_questao(con, 2)["codigo"],))
    resumo, _ = correcao.corrigir(con, so_hifens=True)
    assert resumo["itens"] == 1
    assert _questao(con, 1)["enunciado"] == f"{V_OU_F}\n( ) A pipa voa.\n( ) A pipa nada." and _questao(con, 2)["enunciado"] == grudado
    assert _questao(con, 1)["alterada_em"] == _questao(con, 1)["criada_em"]


def test_a_leitura_nova_arruma_as_linhas_sem_mudar_as_letras(con, pasta, tmp_path):
    destino = tmp_path / "fontes" / "fcc" / "lidas"
    (destino / "imagens").mkdir(parents=True)
    inteira = "O vento da tarde, que vem do mar, levanta a __pipa__ do Raul. Sobre isso, é correto dizer que voa"

    def gravar(**questoes):
        (destino / "pipas1.json").write_text(json.dumps(_lida(questoes={3: {"enunciado": questoes["tres"]}, 4: {"enunciado": questoes["quatro"]}})), encoding="utf8")

    partida = inteira.replace("vem do mar", "vem do\nmar")
    gravar(tres=partida, quatro=partida)
    bancas.trazer(con, pasta, tmp_path / "fontes", "fcc", modelo=classificador.Classificador())
    gravar(tres=inteira, quatro=inteira.replace("__", ""))
    resumo, _ = atualizar_textos.atualizar(con, pasta, tmp_path / "fontes", "fcc")
    assert resumo["forma"] == 1 and _questao(con, 3)["enunciado"] == inteira
    assert _questao(con, 4)["enunciado"] == partida  # a leitura nova perdeu o sublinhado: fica a velha
    assert atualizar_textos.atualizar(con, pasta, tmp_path / "fontes", "fcc")[0]["questoes"] == 0
