"""Reportar uma questão que parece errada: as regras, a cópia de segurança, o comando de leitura e as telas."""

import json
import re
import sqlite3
import urllib.request

import pytest
from playwright.sync_api import expect

from programa import reportadas
from programa.regras import banco, cadernos, copia, provas, questoes, repetidas, reportes, resolucao
from programa.regras.erros import ErroDeUso, NaoEncontrado
from testes import fabrica
from testes.conftest import abrir_tela

CELULAR = {"width": 390, "height": 844}


# As regras


def test_reportar_trocar_e_retirar(con):
    _, (a, b) = fabrica.prova(con, 2)
    antes = questoes.carregar(con, a)
    assert resolucao.questao(con, a)["reporte"] is None and reportes.quantos(con) == 0
    r = reportes.reportar(con, a, ["figura", "resposta", "figura"], "  Parece ser a D.  ")
    assert (r["motivos"], r["texto"], r["resolvido_em"]) == (["resposta", "figura"], "Parece ser a D.", None)
    assert resolucao.questao(con, a)["reporte"] == r and resolucao.questao(con, b)["reporte"] is None
    assert questoes.carregar(con, a) == antes  # reportar não muda a questão
    # De novo na mesma questão: troca o que estava escrito, sem criar outro.
    outro = reportes.reportar(con, a, ["texto"], None)
    assert (outro["id"], outro["motivos"], outro["texto"], outro["criado_em"]) == (r["id"], ["texto"], "", r["criado_em"])
    assert reportes.quantos(con) == 1
    reportes.retirar(con, a)
    assert reportes.quantos(con) == 0 and reportes.ver(con)["abertos"] == reportes.ver(con)["resolvidos"] == []


def test_reporte_precisa_de_um_motivo_ou_de_um_texto(con):
    _, (a,) = fabrica.prova(con, 1)
    for motivos, texto in (([], ""), ([], "   "), (["preguica"], "x"), ("texto", "x"), (None, "x"), ([1], "x"), ([["texto"]], "x"),
                           (["texto"], 5), (["texto"], "a" * 5001)):  # fmt: skip
        with pytest.raises(ErroDeUso):
            reportes.reportar(con, a, motivos, texto)
    with pytest.raises(NaoEncontrado):
        reportes.reportar(con, a + 999, ["texto"])
    assert reportes.quantos(con) == 0
    assert reportes.reportar(con, a, [], "Só o texto basta.")["motivos"] == []


def test_resolver_guarda_o_que_foi_feito_e_reabrir_volta(con):
    _, (a, b) = fabrica.prova(con, 2)
    r = reportes.reportar(con, a, ["resposta"], "Acho que é a D.")
    reportes.reportar(con, b, ["texto"])
    assert [x["questao"] for x in reportes.listar(con)] == [a, b]
    feito = reportes.resolver(con, r["id"], "A resposta passou de B para D.")
    assert feito["resolvido_em"] and feito["solucao"] == "A resposta passou de B para D."
    assert [x["questao"] for x in reportes.listar(con)] == [b]
    assert [(x["questao"], x["solucao"]) for x in reportes.listar(con, resolvidos=True)] == [(a, "A resposta passou de B para D.")]
    assert resolucao.questao(con, a)["reporte"] is None
    with pytest.raises(ErroDeUso):
        reportes.resolver(con, r["id"], "de novo")
    reportes.retirar(con, a)  # o histórico não sai
    assert len(reportes.listar(con, resolvidos=True)) == 1
    # Reportada outra vez: o antigo não reabre por cima do novo.
    novo = reportes.reportar(con, a, ["figura"])
    assert novo["id"] != r["id"]
    with pytest.raises(ErroDeUso):
        reportes.reabrir(con, r["id"])
    reportes.retirar(con, a)
    assert reportes.reabrir(con, r["id"])["solucao"] is None
    assert resolucao.questao(con, a)["reporte"]["texto"] == "Acho que é a D."
    with pytest.raises(NaoEncontrado):
        reportes.resolver(con, 999)


def test_a_lista_diz_de_que_prova_e(con):
    _, (a,) = fabrica.prova(con, 1, lista=[fabrica.questao(37)])
    reportes.reportar(con, a, ["texto"])
    (r,) = reportes.listar(con)
    assert (r["numero"], r["prova"]) == (37, "Banca Fictícia · Prefeitura de Vila Inventada · Analista de Nuvens · 2025")
    assert r["inicio"].startswith("Na cidade inventada número 37")


def test_questao_da_prova_na_lixeira_nao_conta(con):
    prova, (a,) = fabrica.prova(con, 1)
    reportes.reportar(con, a, ["texto"])
    provas.excluir(con, prova)
    assert reportes.quantos(con) == 0 and reportes.listar(con) == []
    provas.restaurar(con, prova)
    assert reportes.quantos(con) == 1


def test_juntar_repetidas_nao_apaga_a_reportada(con, pasta):
    iguais = [fabrica.prova(con, 1, nome=f"Prova {n}")[1][0] for n in range(2)]
    reportes.reportar(con, iguais[1], ["texto"])
    assert repetidas.juntar(con, pasta)[0]["sairam"] == 1
    assert reportes.aberto(con, iguais[1])


def test_banco_do_formato_11_ganha_a_tabela_sem_perder_nada(pasta):
    con = banco.abrir(pasta)
    _, codigos = fabrica.prova(con, 3)
    con.executescript("DROP TABLE reporte; DROP INDEX questao_raio_x; PRAGMA user_version = 11;")
    con.close()
    banco.preparar(pasta)
    con = banco.abrir(pasta)
    assert banco.formato_do_banco(con) == banco.formato_atual() >= 12
    assert [r[0] for r in con.execute("SELECT codigo FROM questao ORDER BY codigo")] == sorted(codigos)
    assert reportes.reportar(con, codigos[0], ["texto"])
    con.close()
    assert list((pasta / "antes-de-restaurar").glob("antes-do-formato-*.sqlite"))


def test_a_copia_de_seguranca_leva_os_reportes(con, pasta, tmp_path):
    _, (a, b) = fabrica.prova(con, 2)
    reportes.reportar(con, a, ["figura"], "Falta o gráfico.")
    destino = tmp_path / "copias"
    destino.mkdir()
    feita = copia.criar(con, pasta, destino)
    assert copia.ver(feita["arquivo"])["totais"]["reportes"] == 1
    assert copia.totais(con)["reportes"] == 1
    assert copia.frase_das_perdas(dict.fromkeys(copia._IDENTIDADE, 0) | {"reportes": 2}) == "2 reportes"
    assert b


def test_o_comando_mostra_tudo_para_corrigir(con, pasta, capsys, monkeypatch):
    q = fabrica.questao(4)
    _, (a, b) = fabrica.prova(con, lista=[q, fabrica.questao(5)])
    reportes.reportar(con, a, ["resposta"], "Acho que é a D.")
    monkeypatch.setattr("sys.argv", ["reportadas", "--dados", str(pasta)])
    reportadas.main()
    saida = capsys.readouterr().out
    for pedaco in (f"Questão {a}", "A resposta parece errada", "Acho que é a D.", "questão 4", q["enunciado"], "  A) A bandeira 4 é de cor azul.",
                   f"Resposta: {q['resposta']}", "1 questão à espera de correção"):  # fmt: skip
        assert pedaco in saida
    assert f"Questão {b}" not in saida
    reportes.retirar(con, a)
    reportadas.main()
    assert capsys.readouterr().out == "Nenhuma questão à espera de correção.\n"


# As telas


def reporte_de(no_ar, codigo):
    with no_ar.banco() as con:
        return reportes.aberto(con, codigo)


def test_reportar_pelo_botao_e_ver_na_lista(tela, no_ar):
    with no_ar.banco() as con:
        _, (a, _) = fabrica.prova(con, 2)
    tela.ir(f"resolver/{a}")
    conta = tela.locator('#menu [data-conta="reportadas"]')
    expect(conta).to_be_hidden()
    abrir = tela.locator('[data-painel="reporte"]')
    expect(abrir).to_have_accessible_name("Reportar")
    abrir.click()
    painel = tela.locator("[data-reporte]")
    enviar = painel.get_by_role("button", name="Reportar", exact=True)
    expect(enviar).to_be_disabled()  # falta dizer o que parece errado
    painel.get_by_label("A resposta parece errada").check()
    painel.get_by_label("O que você viu (opcional)").fill("Acho que é a D.")
    enviar.click()
    expect(painel).to_have_count(0)
    expect(abrir).to_have_accessible_name("Reportada, à espera de correção")
    expect(conta).to_have_text("1")
    assert reporte_de(no_ar, a)["motivos"] == ["resposta"]

    tela.ir("reportadas")
    item = tela.locator(f'[data-secao="abertos"] [data-reporte="{a}"]')
    expect(item).to_contain_text("A resposta parece errada")
    expect(item).to_contain_text("Acho que é a D.")
    item.get_by_role("link", name=f"Editar a questão {a}").click()
    tela.get_by_role("link", name="Voltar às reportadas").click()
    item.get_by_role("button", name=f"Marcar a questão {a} como resolvida").click()
    tela.get_by_label("O que foi feito (opcional)").fill("A resposta passou de B para D.")
    tela.locator("dialog").get_by_role("button", name="Marcar como resolvida").click()
    expect(tela.locator('[data-secao="abertos"]')).to_contain_text("Nenhuma questão à espera de correção.")
    expect(conta).to_be_hidden()
    tela.get_by_text("1 reporte resolvido").click()
    resolvido = tela.locator(f'[data-secao="resolvidos"] [data-reporte="{a}"]')
    expect(resolvido).to_contain_text("O que foi feito: A resposta passou de B para D.")
    resolvido.get_by_role("button", name=f"Reabrir o reporte da questão {a}").click()
    expect(item).to_be_visible()
    item.get_by_role("button", name=f"Retirar o reporte da questão {a}").click()
    tela.locator("dialog").get_by_role("button", name="Retirar").click()
    expect(item).to_have_count(0)
    assert reporte_de(no_ar, a) is None


def test_reportar_pelo_teclado_no_caderno_mudar_e_retirar(tela, no_ar):
    with no_ar.banco() as con:
        prova, (a, b) = fabrica.prova(con, 2)
        (caderno,) = cadernos.criar(con, "Caderno inventado", [{"tipo": "prova", "prova": prova}])
    tela.ir(f"caderno/{caderno}")
    expect(tela.locator("article")).to_have_attribute("data-codigo", str(a))
    tela.keyboard.press("q")
    painel = tela.locator("[data-reporte]")
    expect(painel.get_by_label("A resposta parece errada")).to_be_focused()
    painel.get_by_label("Matéria ou assunto errado").check()
    painel.get_by_role("button", name="Reportar", exact=True).click()
    abrir = tela.locator('[data-painel="reporte"]')
    expect(abrir).to_contain_text("Reportada")
    # Só esta questão ficou marcada.
    tela.locator("article").click(position={"x": 5, "y": 5})
    tela.keyboard.press("ArrowRight")
    expect(tela.locator("article")).to_have_attribute("data-codigo", str(b))
    expect(abrir).to_have_accessible_name("Reportar")
    tela.keyboard.press("ArrowLeft")
    expect(abrir).to_contain_text("Reportada")
    # De novo: vem preenchido, dá para mudar e para retirar. Texto escrito e não salvo pede confirmação.
    abrir.click()
    expect(painel.get_by_label("Matéria ou assunto errado")).to_be_checked()
    painel.get_by_label("O que você viu (opcional)").fill("É de Geografia.")
    tela.get_by_role("button", name="Fechar reportar um erro nesta questão").click()
    tela.locator("dialog").get_by_role("button", name="Cancelar").click()
    painel.get_by_role("button", name="Salvar o reporte").click()
    expect(painel).to_have_count(0)
    assert reporte_de(no_ar, a)["texto"] == "É de Geografia."
    abrir.click()
    painel.get_by_role("button", name="Retirar o reporte").click()
    expect(abrir).to_have_accessible_name("Reportar")
    assert reporte_de(no_ar, a) is None


def test_reportar_na_tela_do_celular_sem_rolar_para_o_lado(chrome, no_ar):
    with no_ar.banco() as con:
        _, (a,) = fabrica.prova(con, 1)
    with abrir_tela(chrome, no_ar, viewport=CELULAR, has_touch=True, is_mobile=True) as tela:
        tela.ir(f"resolver/{a}")
        tela.locator('[data-painel="reporte"]').tap()
        painel = tela.locator("[data-reporte]")
        painel.get_by_label("Figura faltando ou errada").tap()
        painel.get_by_role("button", name="Reportar", exact=True).tap()
        expect(painel).to_have_count(0)
        assert reporte_de(no_ar, a)["motivos"] == ["figura"]
        tela.ir("reportadas")
        expect(tela.locator(f'[data-reporte="{a}"]')).to_be_visible()
        assert tela.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def test_o_estado_diz_quantas_ha(no_ar):
    with no_ar.banco() as con:
        _, (a, b) = fabrica.prova(con, 2)
        reportes.reportar(con, a, ["texto"])
        reportes.resolver(con, reportes.reportar(con, b, ["texto"])["id"])
    with urllib.request.urlopen(f"{re.sub(r'/$', '', no_ar.endereco)}/api/estado") as r:
        assert json.load(r)["totais"]["reportadas"] == 1
    assert sqlite3.sqlite_version_info >= (3, 24)  # o "ON CONFLICT" com condição
