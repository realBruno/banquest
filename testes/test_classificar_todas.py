"""Classificar todas as questões sem matéria (pedido do usuário em 23/12/2026). Só questões inventadas."""

import random

import pytest
from playwright.sync_api import expect

from programa.regras import aprendiz, arvore, classificacao, classificar_todas
from testes import fabrica
from testes.conftest import abrir_tela
from testes.test_arvore import COLAGEM, achar
from testes.test_sugestao import DIREITO, NUVENS


def tema(palavras, n, sorteio, **outros):
    escolhidas = sorteio.sample(palavras, 5)
    return fabrica.questao(n, enunciado=f"No caso {sorteio.randrange(10**6)}, sobre {', '.join(escolhidas)}, marque a certa.",
                           alternativas=[{"texto": f"{p} {sorteio.randrange(1000)}"} for p in sorteio.sample(palavras, 5)], **outros)  # fmt: skip


def montar(con):
    """240 questões classificadas e uma prova sem matéria: direito, direito, uma que não diz nada, direito; nuvens."""
    sorteio = random.Random(7)
    arvore.colar(con, COLAGEM)
    anulacao, altas = achar(con, "Anulação"), achar(con, "Nuvens altas")
    for k in range(6):
        fabrica.prova(con, lista=[tema(DIREITO, n, sorteio) for n in range(1, 21)], no=anulacao, cargo=f"Cargo A{k}")
        fabrica.prova(con, lista=[tema(NUVENS, n, sorteio) for n in range(1, 21)], no=altas, cargo=f"Cargo B{k}")
    muda = fabrica.questao(3, enunciado="Xyzzy plugh frobozz quux?", alternativas=[{"texto": t} for t in ("ab", "cd", "ef", "gh", "ij")])
    lista = [tema(DIREITO, 1, sorteio), tema(DIREITO, 2, sorteio), muda, tema(DIREITO, 4, sorteio), tema(NUVENS, 5, sorteio)]
    _, sem = fabrica.prova(con, lista=lista, cargo="Cargo C")
    return anulacao, altas, sem


def materia(con, no):
    return classificar_todas._materias(con)[no] or no


def nos(con, codigos):
    return [con.execute("SELECT no FROM questao WHERE codigo = ?", (c,)).fetchone()[0] for c in codigos]


def rodar(con, pasta):
    palpites = classificar_todas.calcular(pasta / "dados.sqlite", processos=1)
    return classificar_todas.aplicar(con, palpites)


# As pistas


def test_pistas_usam_o_comando_a_secao_e_o_cargo():
    so_item = aprendiz.pistas("A nuvem está certa.")
    com_comando = aprendiz.pistas("A nuvem está certa.", texto="Acerca do poder de polícia, julgue os itens.", secao="Direito", cargo="Fiscal")
    assert set(so_item) < set(com_comando)


def test_numero_da_lei_com_ponto_e_sem_ponto_e_a_mesma_pista():
    assert set(aprendiz.pistas("lei 8.112")) == set(aprendiz.pistas("lei 8112"))


# A escolha


def test_todas_ganham_materia_e_a_que_nao_diz_nada_vai_com_as_vizinhas(con, pasta):
    anulacao, altas, sem = montar(con)
    r = rodar(con, pasta)
    assert r["materia"] == 5
    ficaram = nos(con, sem)
    assert None not in ficaram
    assert [materia(con, n) for n in ficaram] == [materia(con, anulacao)] * 4 + [materia(con, altas)]


def test_a_que_so_tem_a_materia_ganha_o_assunto(con, pasta):
    anulacao, _, sem = montar(con)
    con.execute("UPDATE questao SET no = ? WHERE codigo = ?", (materia(con, anulacao), sem[0]))
    con.commit()
    assert rodar(con, pasta)["assunto"] == 1
    assert nos(con, sem[:1]) == [anulacao]


def test_o_que_o_usuario_classificou_nao_muda(con, pasta):
    anulacao, altas, sem = montar(con)
    palpites = classificar_todas.calcular(pasta / "dados.sqlite", processos=1)
    classificacao.classificar(con, [sem[0]], altas)  # enquanto o programa calculava
    assert classificar_todas.aplicar(con, palpites)["materia"] == 4
    assert nos(con, sem[:1]) == [altas]


def test_sem_exemplos_que_bastem_nao_escolhe_nada(con, pasta):
    arvore.colar(con, COLAGEM)
    fabrica.prova(con, lista=[fabrica.questao(1)], cargo="Cargo C")
    assert rodar(con, pasta) == {"materia": 0, "assunto": 0, "conferir": 0}


# Conferir


@pytest.fixture
def incerta(con, pasta):
    anulacao, altas, sem = montar(con)
    rodar(con, pasta)
    con.execute("UPDATE palpite SET chance = 0.4 WHERE questao = ?", (sem[2],))
    con.commit()
    return anulacao, altas, sem


def test_as_incertas_aparecem_para_conferir_com_a_chance(con, incerta):
    _, _, sem = incerta
    fila = classificacao.fila(con, "conferir", limite=10)
    assert [(q["codigo"], q["chance"]) for q in fila["questoes"]] == [(sem[2], 0.4)] and fila["restam"] == 1


def test_conferir_tira_da_lista_e_desfazer_devolve(con, incerta):
    _, _, sem = incerta
    (no,) = nos(con, [sem[2]])
    anteriores = classificacao.classificar(con, [sem[2]], no)
    assert classificacao.restam(con, "conferir") == 0
    classificacao.desfazer(con, anteriores, no)
    assert classificacao.restam(con, "conferir") == 1


def test_corrigir_a_materia_tira_da_lista(con, incerta):
    _, altas, sem = incerta
    classificacao.classificar(con, [sem[2]], altas)
    assert classificacao.restam(con, "conferir") == 0 and nos(con, [sem[2]]) == [altas]


def test_rodar_de_novo_refaz_as_incertas_e_respeita_as_conferidas(con, pasta, incerta):
    _, altas, sem = incerta
    assert rodar(con, pasta)["materia"] >= 1  # a incerta entra de novo na conta
    con.execute("UPDATE palpite SET chance = 0.4 WHERE questao = ?", (sem[2],))
    classificacao.classificar(con, [sem[2]], altas)
    rodar(con, pasta)
    assert nos(con, [sem[2]]) == [altas]


def test_unir_materias_leva_a_questao_ainda_por_conferir(con, incerta):
    _, altas, sem = incerta
    (de,) = nos(con, [sem[2]])
    with arvore._Registro(con, "Unir") as registro:
        registro.levar_questoes(de, altas)
    assert nos(con, [sem[2]]) == [altas] and classificacao.restam(con, "conferir") == 1
    arvore.desfazer(con, registro.dados)
    assert nos(con, [sem[2]]) == [de] and classificacao.restam(con, "conferir") == 1


# Na tela


def test_classificar_todas_e_conferir_na_tela(chrome, no_ar, monkeypatch):
    monkeypatch.setattr(classificar_todas, "CONFERIR", 1.01)
    monkeypatch.setitem(classificacao.RECORTES, "conferir", classificacao.RECORTES["conferir"].replace("< 0.7", "< 1.01"))
    with no_ar.banco() as con:
        _, altas, sem = montar(con)
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("classificar")
        tela.get_by_role("button", name="Classificar todas").click()
        tela.get_by_role("dialog").get_by_role("button", name="Classificar todas").click()
        aviso = tela.locator("#avisos")
        expect(aviso).to_contain_text("5 questões ganharam matéria", timeout=60000)
        bloco = tela.locator("[data-conferir]")
        expect(bloco).to_contain_text("O programa escolheu: ")
        expect(bloco).to_contain_text("Chance de estar certa: ")
        bloco.get_by_role("button", name="Está certa").click()
        expect(aviso).to_contain_text("1 questão conferida.")
        expect(tela.get_by_role("status").filter(has_text="Restam 4 questões")).to_be_visible()
        tela.get_by_role("button", name="Em lista").click()
        expect(tela.locator("[data-chance]")).to_have_count(4)
        tela.get_by_label("Marcar todas as mostradas").check()
        tela.get_by_role("button", name="As marcadas estão certas").click()
        expect(tela.get_by_role("heading", name="Nada para conferir")).to_be_visible()
    with no_ar.banco() as con:
        assert None not in nos(con, sem)


def test_cancelar_no_meio_nao_muda_nada(chrome, no_ar):
    with no_ar.banco() as con:
        montar(con)
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("classificar")
        tela.get_by_role("button", name="Classificar todas").click()
        tela.get_by_role("dialog").get_by_role("button", name="Classificar todas").click()
        tela.get_by_role("button", name="Cancelar").click()
        expect(tela.locator("#avisos")).to_contain_text("Cancelado. Nenhuma questão mudou.", timeout=20000)
    with no_ar.banco() as con:
        assert con.execute("SELECT count(*) FROM questao WHERE no IS NULL").fetchone()[0] == 5
