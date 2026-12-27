"""O caminho da etapa 5 só com o teclado, nos dois temas: o dia no calendário do painel, recolher e abrir
o bloco dos 7 dias, marcar uma matéria nas estatísticas e usá-la como filtro, andar na linha do tempo,
fazer uma sessão de revisão e mudar a meta diária.

Com FOTOS=pasta, guarda uma foto de cada passo, para conferir a aparência.
"""

import os
import re
from pathlib import Path

import pytest
from playwright.sync_api import expect

from programa.regras import arvore, estatisticas, resolucao
from testes import fabrica
from testes.conftest import abrir_tela
from testes.test_fluxo_completo import SoTeclado

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def gabarito(con, codigo):
    return con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_estatisticas_painel_e_revisao_so_com_o_teclado(chrome, no_ar, tema):
    fotos = Path(os.environ["FOTOS"]) / f"etapa5-{tema}" if os.environ.get("FOTOS") else None
    if fotos:
        fotos.mkdir(parents=True, exist_ok=True)
    with no_ar.banco() as con:
        arvore.colar(con, "Língua Inventada\n  Crase fictícia\nMatemática das nuvens")
        nos = {nome: i for i, nome in con.execute("SELECT id, nome FROM no")}
        _, lingua = fabrica.prova(con, 4, no=nos["Crase fictícia"], nome="Prova de língua")
        _, nuvens = fabrica.prova(con, 4, no=nos["Matemática das nuvens"], nome="Prova de nuvens")
        certas = {c: gabarito(con, c) for c in lingua + nuvens}
        for c in lingua[:2] + nuvens[:1]:
            resolucao.responder(con, c, certas[c])
        for c in lingua[2:]:
            resolucao.responder(con, c, "A" if certas[c] != "A" else "B")
        hoje = estatisticas.hoje()
    rotulo_de_hoje = f"{hoje.day} de {MESES[hoje.month - 1]} de {hoje.year}"

    with abrir_tela(chrome, no_ar, color_scheme=tema) as tela:
        tela.mouse.move(0, 0)
        t = SoTeclado(tela, fotos)

        # Painel: o dia de hoje no calendário abre o resumo do dia, e o foco vai para ele.
        tela.ir("inicio")
        t.ir_ate(rotulo_de_hoje)
        t.tecla("Enter")
        resumo = tela.locator(f"[data-resumo-do-dia='{hoje.isoformat()}']")
        expect(resumo.locator("dd[data-total=Acertos]")).to_have_text("3")
        expect(resumo.locator("dd[data-total=Erros]")).to_have_text("2")
        expect(resumo.get_by_role("heading", name=f"Resumo de {rotulo_de_hoje}")).to_be_focused()
        t.foto("painel-resumo-do-dia")

        # O bloco dos 7 dias recolhe e abre com Enter no título.
        t.acionar("Últimos 7 dias")
        expect(tela.locator("[data-sete-dias]")).to_have_count(0)
        t.tecla("Enter")
        expect(tela.locator("[data-sete-dias] dd[data-total=Respostas]")).to_have_text("5")
        t.foto("painel-sete-dias")

        # Estatísticas pelo menu: marca uma matéria e usa como filtro.
        t.acionar("Estatísticas", voltar=True)
        t.titulo("Estatísticas")
        expect(tela.locator("[data-totais] dd[data-total=Resolvidas]")).to_have_text("5")
        t.ir_ate("Marcar Língua Inventada")
        t.tecla("Space")
        expect(tela.locator("[data-somas]")).to_have_text("Marcadas: 4 resolvidas, 2 acertos, 2 erros.")
        t.foto("desempenho-marcado")
        t.acionar("Usar como filtro")
        expect(tela.get_by_role("dialog", name="Usar como filtro")).to_be_visible()
        t.acionar("Abrir o filtro")
        t.titulo("Filtro de questões")
        expect(tela.locator(".ativos > li")).to_have_count(1)
        expect(tela.locator(".total-do-filtro")).to_have_text("4 questões encontradas")

        # Evolução: a linha do tempo anda com as setas e mostra o dia.
        tela.ir("estatisticas/evolucao")
        t.ir_ate("Linha do tempo")
        t.tecla("ArrowLeft")
        dica = tela.locator(".dica-do-grafico")
        expect(dica).to_be_visible()
        expect(dica).to_contain_text("Acertos")
        t.foto("evolucao-com-dica")
        t.tecla("Escape")

        # Revisão: começa a sessão com as 2 pendentes, acerta uma e termina.
        t.acionar("Revisão", voltar=True)
        t.titulo("Revisão")
        expect(tela.locator("[data-total]")).to_have_text("2 questões")
        t.acionar("Revisar agora")
        t.titulo("Sessão de revisão")
        expect(tela.locator(".alternativa-resolver")).to_have_count(5)
        codigo = int(re.search(r"Código (\d+)\.", tela.locator("main").inner_text()).group(1))
        t.ir_ate("Próxima questão da prévia")
        t.tecla(certas[codigo].lower())
        t.acionar("Responder")
        expect(tela.locator("[data-resultado=certa]")).to_be_visible()
        expect(tela.locator("[data-progresso]")).to_have_text("1 respondida de 2 · 1 acerto · 1 saiu das pendentes")
        t.foto("sessao-respondida")
        t.acionar("Terminar a sessão", voltar=True)
        expect(tela.get_by_role("dialog", name="Terminar a sessão")).to_be_visible()
        t.acionar("Terminar")
        expect(tela.locator("[data-resumo-da-sessao]")).to_contain_text("Saíram das pendentes")
        t.foto("resumo-da-sessao")

        # Preferências: a meta diária muda pelo teclado.
        tela.ir("preferencias")
        t.ir_ate("Meta diária de acertos")
        t.tecla("Control+a")
        t.escrever("4")
        t.tecla("Enter")
        expect(tela.get_by_text("Meta diária: 4 acertos.", exact=False)).to_be_visible()
        t.foto("preferencias-meta")
    with no_ar.banco() as con:
        assert estatisticas.meta(con) == 4
