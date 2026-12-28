"""O caminho da etapa 4 só com o teclado, nos dois temas: buscar a prova, abrir a grade, resolver pelo
filtro, montar o filtro (ano e matéria), responder na prévia, repartir as quantidades, gerar o caderno
e achar uma questão pela busca com o código.

Com FOTOS=pasta, guarda uma foto de cada passo, para conferir a aparência.
"""

import os
from pathlib import Path

import pytest
from playwright.sync_api import expect

from programa.regras import arvore
from testes import fabrica
from testes.conftest import abrir_tela
from testes.test_fluxo_completo import SoTeclado


def questoes(n0, quantas, **mudancas):
    return [fabrica.questao(n, **mudancas) for n in range(n0, n0 + quantas)]


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_filtro_busca_e_prova_so_com_o_teclado(chrome, no_ar, tema):
    fotos = Path(os.environ["FOTOS"]) / f"etapa4-{tema}" if os.environ.get("FOTOS") else None
    if fotos:
        fotos.mkdir(parents=True, exist_ok=True)
    with no_ar.banco() as con:
        arvore.colar(con, "Direito Inventado\n  Atos de fantasia\n  Contratos imaginários\nMatemática das nuvens")
        atos = con.execute("SELECT id FROM no WHERE nome = 'Atos de fantasia'").fetchone()[0]
        contratos = con.execute("SELECT id FROM no WHERE nome = 'Contratos imaginários'").fetchone()[0]
        nuvens = con.execute("SELECT id FROM no WHERE nome = 'Matemática das nuvens'").fetchone()[0]
        fabrica.prova(con, lista=questoes(1, 12), no=atos, ano=2023, nome="Prova antiga", cargo="Agente de praça")
        lista = questoes(1, 8, parte="Conhecimentos específicos") + questoes(9, 4, parte="Conhecimentos gerais")
        _, codigos = fabrica.prova(con, lista=lista, no=contratos, ano=2024, nome="Prova de faróis", cargo="Guardião de farol")
        fabrica.prova(con, lista=questoes(1, 6), no=nuvens, ano=2024, nome="Prova das nuvens", cargo="Guardião de farol", banca="Banca Imaginária")

    with abrir_tela(chrome, no_ar, color_scheme=tema) as tela:
        tela.mouse.move(0, 0)
        t = SoTeclado(tela, fotos)
        total = tela.locator(".total-do-filtro")

        # Lista de provas: buscar com o botão (Enter) e abrir a prova.
        tela.ir("provas")
        t.ir_ate("Buscar prova")
        t.escrever("farois")
        t.tecla("Enter")
        expect(tela.locator("table.vira-lista tbody tr")).to_have_count(1)
        t.acionar("Prova de faróis")
        t.titulo("Prova de faróis")
        expect(tela.locator(".titulo-da-parte")).to_have_text(["Conhecimentos específicos · 8 questões", "Conhecimentos gerais · 4 questões"])
        t.foto("grade-da-prova")

        # Resolver abre o filtro com ano e cargo, sem criar caderno: 12 desta prova + 6 da outra do mesmo cargo e ano.
        t.acionar("Resolver")
        t.titulo("Filtro de questões")
        expect(total).to_have_text("18 questões encontradas")
        t.foto("filtro-da-prova")

        # Banca: só a Banca Fictícia.
        t.acionar("Banca")
        t.ir_ate("Banca Fictícia")
        t.tecla("Space")
        expect(total).to_have_text("12 questões encontradas")

        # Matéria: pesquisa sem acento e escolhe o assunto.
        t.acionar("Matéria e assunto", voltar=True)
        t.escrever("contratos")
        expect(tela.locator(".valores-do-filtro").get_by_role("checkbox", name="Direito Inventado › Contratos imaginários")).to_be_visible()
        t.ir_ate("Direito Inventado › Contratos imaginários")
        t.tecla("Space")
        expect(total).to_have_text("12 questões encontradas")
        expect(tela.locator(".ativos > li")).to_have_count(5)
        t.foto("filtro-montado")

        # Prévia: anda e responde, com o foco dentro dela.
        t.acionar("Próxima")
        expect(tela.locator(".previa-do-filtro .posicao")).to_have_text("Questão 2 de 12")
        expect(tela.locator(".previa-do-filtro .alternativa-resolver")).to_have_count(5)
        t.tecla("a")  # o foco está no botão da prévia: a letra marca a alternativa
        t.acionar("Responder")
        expect(tela.locator(".previa-do-filtro [data-resultado]")).to_be_visible()
        t.foto("previa-respondida")

        # Quantidades: o total vira 5.
        t.acionar("Editar quantidades", voltar=True)
        t.ir_ate("Total do caderno")
        t.tecla("Control+a")
        t.escrever("5")
        t.tecla("Enter")
        expect(tela.get_by_text("O caderno vai ter 5 de 12 questões.")).to_be_visible()
        t.foto("quantidades")
        t.acionar("Usar estas quantidades")
        expect(tela.get_by_text("O caderno vai ter 5 questões, nas quantidades escolhidas por matéria.")).to_be_visible()

        # Gerar: o caderno abre na questão 1.
        t.ir_ate("Nome do caderno")
        t.tecla("Control+a")
        t.escrever("Caderno do teclado")
        t.acionar("Gerar caderno")
        expect(tela.locator(".posicao").first).to_have_text("Questão 1 de 5")
        t.foto("caderno-gerado")

        # Busca pelo código, com cerquilha.
        tela.ir("busca")
        expect(tela.get_by_label("Trecho do enunciado ou código")).to_be_focused()
        t.escrever(f"#{codigos[3]}")
        t.tecla("Enter")
        expect(tela.locator(".total-do-filtro")).to_have_text("1 questão encontrada")
        expect(tela.locator(".previa-do-filtro article")).to_have_attribute("data-codigo", str(codigos[3]))
        t.foto("busca-por-codigo")
