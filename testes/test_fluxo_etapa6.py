"""O caminho da etapa 6 só com o teclado, nos dois temas: da página da prova à preparação, o simulado com
as teclas (marcar, riscar, rever, mapa), a entrega com a confirmação, o resultado e o refazer.

Com FOTOS=pasta, guarda uma foto de cada passo, para conferir a aparência.
"""

import os
import re
from pathlib import Path

import pytest
from playwright.sync_api import expect

from programa.regras import arvore
from testes import fabrica
from testes.conftest import abrir_tela
from testes.test_fluxo_completo import SoTeclado


def gabarito(con, codigo):
    return con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_simulado_so_com_o_teclado(chrome, no_ar, tema):
    fotos = Path(os.environ["FOTOS"]) / f"etapa6-{tema}" if os.environ.get("FOTOS") else None
    if fotos:
        fotos.mkdir(parents=True, exist_ok=True)
    with no_ar.banco() as con:
        materia, _ = arvore.criar(con, "Matéria inventada")
        lista = [fabrica.questao(n, parte="Conhecimentos gerais") for n in range(1, 4)]
        lista += [fabrica.questao(n, parte="Conhecimentos específicos") for n in range(4, 7)]
        prova, codigos = fabrica.prova(con, lista=lista, no=materia, nome="Prova inventada do teclado")
        certas = [gabarito(con, c) for c in codigos]

    with abrir_tela(chrome, no_ar, color_scheme=tema) as tela:
        tela.mouse.move(0, 0)
        t = SoTeclado(tela, fotos)

        # Da prova à preparação.
        tela.ir(f"provas/{prova}")
        t.acionar("Fazer simulado")
        t.titulo("Novo simulado")
        expect(tela.locator("[data-questoes]")).to_have_text("6 questões entram no simulado.")
        t.ir_ate("Mínimo em percentual em Conhecimentos gerais")
        t.escrever("50")
        t.foto("preparacao")
        t.acionar("Começar")

        # O simulado: a primeira questão recebe o foco, e o relógio corre.
        expect(tela.locator("[data-posicao]")).to_have_text("Questão 1 de 6 · Conhecimentos gerais")
        expect(tela.locator("[data-posicao]")).to_be_focused()
        t.tecla(certas[0].lower())
        expect(tela.locator("[data-marca]")).to_contain_text(f"Marcada: {certas[0]}")
        t.tecla("ArrowRight")
        expect(tela.locator("[data-posicao]")).to_have_text("Questão 2 de 6 · Conhecimentos gerais")
        errada = next(letra for letra in "ABCDE" if letra != certas[1])
        t.tecla(errada.lower(), errada.lower())  # marca e, na segunda vez, risca
        expect(tela.locator(f'.alternativa-resolver[data-letra="{errada}"]')).to_have_class(re.compile("riscada"))
        t.tecla(errada.lower())  # na riscada, volta a marcar
        expect(tela.locator("[data-marca]")).to_contain_text(f"Marcada: {errada}")
        t.tecla("r")
        expect(tela.locator("[data-rever]")).to_have_attribute("aria-pressed", "true")
        t.foto("questao-marcada-para-rever")

        # O mapa: M leva ao número da questão atual; Tab anda pelos números; Enter abre a questão.
        t.tecla("m")
        expect(tela.locator('.numero-do-mapa[data-numero="2"]')).to_be_focused()
        assert t.foco_visivel()
        t.tecla("Tab", "Tab", "Tab")
        expect(tela.locator('.numero-do-mapa[data-numero="5"]')).to_be_focused()
        t.tecla("Enter")
        expect(tela.locator("[data-posicao]")).to_have_text("Questão 5 de 6 · Conhecimentos específicos")
        expect(tela.locator("[data-posicao]")).to_be_focused()
        t.tecla(certas[4].lower())
        expect(tela.locator('.numero-do-mapa[data-numero="5"]')).to_have_class(re.compile("marcada"))
        t.foto("mapa")

        # Entregar não tem tecla única: Tab até o botão; a confirmação diz o que falta.
        t.acionar("Entregar", voltar=True)
        expect(tela.locator("[data-confirmacao]")).to_have_text("Ficam 3 questões em branco e 1 para rever.")
        t.foto("confirmar-entrega")
        t.acionar("Entregar")
        t.titulo("Resultado: Prova inventada do teclado · Banca Fictícia · 2025")
        expect(tela.locator('[data-total="Certas"]')).to_have_text("2")
        expect(tela.locator('[data-total="Erradas"]')).to_have_text("1")
        expect(tela.locator('tr[data-parte="Conhecimentos gerais"]')).to_contain_text("Abaixo do mínimo")
        t.foto("resultado")

        # Refazer: começa em branco.
        t.acionar("Refazer")
        expect(tela.locator("[data-tentativa]")).to_contain_text("2ª tentativa")
        expect(tela.locator(".numero-do-mapa.marcada")).to_have_count(0)
        for i, letra in enumerate(certas):
            t.tecla(letra.lower())
            if i < len(certas) - 1:
                t.tecla("ArrowRight")
                expect(tela.locator("[data-posicao]")).to_contain_text(f"Questão {i + 2} de 6")
        expect(tela.locator(".numero-do-mapa.marcada")).to_have_count(6)
        t.acionar("Entregar", voltar=True)
        expect(tela.locator("[data-confirmacao]")).to_have_text("Nenhuma questão em branco e nenhuma para rever.")
        t.acionar("Entregar")
        expect(tela.locator("[data-tentativas] tbody tr")).to_have_count(2)
        expect(tela.locator('[data-total="Nota"]')).to_have_text("100%")
        t.foto("resultado-da-segunda")

        # O histórico mostra as duas tentativas.
        t.acionar("Voltar aos simulados")
        t.titulo("Simulados")
        expect(tela.locator(".simulado-do-historico tbody tr")).to_have_count(2)
        t.foto("historico")
