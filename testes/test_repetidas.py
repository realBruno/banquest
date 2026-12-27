"""A mesma questão, lida em duas provas, vira uma só. Questões e provas inventadas."""

import subprocess
import sys
from pathlib import Path

import pytest

from programa.regras import arquivos, questoes, repetidas, respostas
from programa.regras.banco import gravacao
from testes import fabrica

TEXTO = "A prefeitura de Vila Inventada contou as nuvens do mês e publicou o resultado no mural da praça, " * 6
ITEM = "O analista de nuvens deve registrar a cor de cada nuvem antes do fim da tarde, sem exceção."


def _item(n, enunciado=ITEM, resposta="C", **mudancas):
    return fabrica.questao(n, "certo_errado", enunciado=enunciado, resposta=resposta, **mudancas)


@pytest.fixture
def duas(con, pasta):
    """Grava a questão em duas provas; devolve (códigos, função que junta e diz o que ficou)."""

    def gravar(a, b, textos=(None, None), figuras=(None, None)):
        codigos = []
        for k, q in enumerate((a, b)):
            _, (codigo,) = fabrica.prova(con, lista=[q], cargo=f"Cargo {k}")
            with gravacao(con):
                if textos[k]:
                    con.execute("UPDATE questao SET texto = ? WHERE codigo = ?", (questoes.criar_texto(con, textos[k], []), codigo))
                if figuras[k]:
                    con.execute("INSERT INTO imagem (arquivo, lugar, questao, ordem) VALUES (?, 'enunciado', ?, 1)",
                                (arquivos.guardar_imagem(pasta, figuras[k]), codigo))  # fmt: skip
            codigos.append(codigo)
        return codigos

    return gravar


def _ficaram(con, codigos):
    return [c for c in codigos if con.execute("SELECT 1 FROM questao WHERE codigo = ?", (c,)).fetchone()]


def test_a_mesma_questao_em_duas_provas_vira_uma(con, pasta, duas):
    a, b = duas(_item(3), _item(8, ITEM.replace(" de nuvens", "  de **nuvens**")), (TEXTO, TEXTO.replace("mural", "mu ral") + "."))
    resumo, juntas = repetidas.juntar(con, pasta)
    assert (resumo["sairam"], resumo["ficaram"]) == (1, 1) and len(_ficaram(con, (a, b))) == 1
    fica = juntas[0][0]
    assert sorted(r[0] for r in con.execute("SELECT numero FROM questao_prova WHERE questao = ?", (fica,))) == [3, 8]
    assert con.execute("SELECT count(*) FROM texto_associado").fetchone()[0] == 1
    assert repetidas.juntar(con, pasta)[0]["sairam"] == 0


def test_fica_a_que_tem_o_texto_e_a_figura(con, pasta, duas):
    a, b = duas(_item(3), _item(8), (None, TEXTO), (None, fabrica.imagem_png(40, 40)))
    repetidas.juntar(con, pasta)
    assert _ficaram(con, (a, b)) == [b]


@pytest.mark.parametrize(
    "outra, textos",
    [
        (_item(8, resposta="E"), (None, None)),  # outra resposta
        (_item(8, ITEM.replace("antes", "depois")), (None, None)),  # outro enunciado
        (_item(8), (TEXTO, "O circo de Vila Inventada vendeu ingressos para a festa das pipas, com desconto. " * 7)),  # outro texto
    ],
)
def test_o_que_e_diferente_nao_se_junta(con, pasta, duas, outra, textos):
    codigos = duas(_item(3), outra, textos)
    assert repetidas.juntar(con, pasta)[0]["sairam"] == 0 and _ficaram(con, codigos) == codigos


def test_item_curto_so_se_junta_com_o_mesmo_texto(con, pasta, duas):
    curto = "Carla é bandeireira."
    codigos = duas(_item(3, curto), _item(8, curto), (TEXTO, None))
    assert repetidas.juntar(con, pasta)[0]["sairam"] == 0 and _ficaram(con, codigos) == codigos


def test_sinal_diferente_e_outra_questao(con, pasta, duas):
    conta = "Se x for o número de nuvens contadas na praça durante a tarde inventada, então x {} 2 em todos os dias."
    codigos = duas(_item(3, conta.format(">")), _item(8, conta.format("<")))
    assert repetidas.juntar(con, pasta)[0]["sairam"] == 0 and _ficaram(con, codigos) == codigos


def test_figuras_diferentes_nao_se_juntam(con, pasta, duas):
    codigos = duas(_item(3), _item(8), figuras=(fabrica.imagem_png(40, 40, (0, 0, 0)), fabrica.imagem_png(40, 40, (250, 250, 250))))
    assert repetidas.juntar(con, pasta)[0]["sairam"] == 0 and _ficaram(con, codigos) == codigos
    a, b = duas(_item(4, ITEM + " Bis."), _item(9, ITEM + " Bis."), figuras=(fabrica.imagem_png(40, 40, (90, 90, 90)), fabrica.imagem_png(42, 41, (92, 92, 92))))
    assert repetidas.juntar(con, pasta)[0]["sairam"] == 1 and len(_ficaram(con, (a, b))) == 1


def test_a_questao_que_tem_algo_seu_fica(con, pasta, duas):
    a, b = duas(_item(3), _item(8))
    respostas.registrar(con, b, "C", origem="previa")
    repetidas.juntar(con, pasta)
    assert _ficaram(con, (a, b)) == [b]
    c, d = duas(_item(3, ITEM + " Outra."), _item(8, ITEM + " Outra."))
    for codigo in (c, d):
        respostas.registrar(con, codigo, "C", origem="previa")
    repetidas.juntar(con, pasta)
    assert _ficaram(con, (c, d)) == [c, d]


def test_a_questao_que_e_so_a_figura_fica(con, pasta, duas):
    so_figura = "A questão, como está na prova impressa:"
    codigos = duas(_item(3, so_figura), _item(8, so_figura), figuras=(fabrica.imagem_png(40, 40), fabrica.imagem_png(41, 41)))
    assert repetidas.juntar(con, pasta)[0]["sairam"] == 0 and _ficaram(con, codigos) == codigos


def test_duas_na_mesma_prova_ficam(con, pasta):
    _, codigos = fabrica.prova(con, lista=[_item(3), _item(8)])
    repetidas.juntar(con, pasta)
    assert _ficaram(con, codigos) == codigos


def test_comando(con, pasta, duas, tmp_path):
    duas(_item(3), _item(8))
    con.commit()
    saida = subprocess.run([sys.executable, "-m", "programa.juntar_repetidas", "--dados", str(pasta), "--fontes", str(tmp_path / "f")],
                           capture_output=True, text=True, cwd=Path(__file__).parent.parent)  # fmt: skip
    assert "1 questão repetida saiu" in saida.stdout, saida.stderr
    assert len(list((tmp_path / "f").glob("repetidas-*.txt"))) == 1
