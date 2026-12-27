"""O caminho da etapa 2 só com o teclado: resolver uma prova, ver as estatísticas, criar o caderno
dos erros, refazer, enviar pelo gabarito, organizar em pasta e conferir no início. Nos dois temas.

Com FOTOS=pasta, guarda uma foto de cada passo, para conferir a aparência.
"""

import os
from pathlib import Path

import pytest
from playwright.sync_api import expect

from programa.regras import provas
from testes import fabrica
from testes.conftest import abrir_tela
from testes.test_fluxo_completo import SoTeclado


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_resolver_estudar_os_erros_e_organizar(chrome, no_ar, tema):
    fotos = Path(os.environ["FOTOS"]) / f"etapa2-{tema}" if os.environ.get("FOTOS") else None
    if fotos:
        fotos.mkdir(parents=True, exist_ok=True)
    lista = [fabrica.questao(n) for n in range(1, 9)]
    lista.append(fabrica.questao(9, tipo="certo_errado", alternativas=[]))
    lista.append(fabrica.questao(10, situacao="anulada"))
    with no_ar.banco() as con:
        prova, codigos = fabrica.prova(con, lista=lista, nome="Prova inventada de bandeiras")
        provas.obter(con, prova)

    with abrir_tela(chrome, no_ar, color_scheme=tema) as tela:
        tela.mouse.move(0, 0)
        t = SoTeclado(tela, fotos)
        placar = tela.locator("[data-placar]")

        # Resolver a prova: o caderno nasce e abre na questão 1.
        tela.ir(f"provas/{prova}")
        t.acionar("Criar caderno")
        t.esperar("O caderno vai ter 10 questões.")
        t.foto("criar-caderno")
        t.acionar("Criar e abrir")
        expect(tela.locator(".posicao")).to_have_text("Questão 1 de 10")

        # Questão 1 (gabarito B): acerta. Questão 2 (C): erra. Questão 3 (D): acerta.
        for n, letra, resultado in ((1, "b", "certa"), (2, "a", "errada"), (3, "d", "certa")):
            expect(tela.locator(".posicao")).to_have_text(f"Questão {n} de 10")
            t.tecla(letra, "Enter")
            expect(tela.locator(f"[data-resultado={resultado}]")).to_be_visible()
            t.foto(f"resposta-{resultado}")
            t.tecla("ArrowRight")
        # Questão 4: marca e não envia. A tecla da mesma letra, de novo, riscaria.
        expect(tela.locator(".posicao")).to_have_text("Questão 4 de 10")
        t.tecla("e")
        expect(tela.locator("[data-pendentes]")).to_contain_text("1 questão marcada e não enviada.")
        t.tecla("n")
        expect(tela.locator(".posicao")).to_have_text("Questão 5 de 10")
        expect(placar).to_have_text("3 resolvidas · 2 acertos · 1 erro · 66,67% de acerto")
        # Os painéis abrem e fecham pela tecla.
        t.tecla("i")
        expect(tela.locator("#painel-da-questao")).to_contain_text("Banca")
        t.foto("painel-informacoes")
        t.tecla("i")
        # A anulada avisa e não aceita resposta.
        t.ir_ate("Número da questão")
        t.escrever("10")
        t.tecla("Enter")
        expect(tela.locator("[data-anulada]")).to_be_visible()
        expect(tela.get_by_role("button", name="Responder")).to_have_count(0)
        t.foto("anulada")

        # Estatísticas: 2 acertos em 9 que aceitam resposta.
        t.acionar("Estatísticas", voltar=True)
        expect(tela.locator("[data-percentual]")).to_have_text("22,22%")
        t.foto("estatisticas")
        t.acionar("Criar caderno: erros")
        t.esperar("O caderno vai ter 1 questão.")
        t.acionar("Criar e abrir")
        expect(tela.locator("main h1")).to_have_text("Erros de Prova inventada de bandeiras")
        expect(tela.locator(".posicao")).to_have_text("Questão 1 de 1")
        t.tecla("c", "Enter")
        expect(tela.locator("[data-resultado=certa]")).to_be_visible()

        # De volta ao caderno da prova: a questão 2 continua errada lá.
        t.acionar("Cadernos")
        t.titulo("Cadernos")
        t.foto("cadernos")
        t.acionar("Meus cadernos")
        t.acionar("Prova inventada de bandeiras")
        expect(tela.locator(".posicao")).to_have_text("Questão 10 de 10")
        # Gabarito: envia a questão 4, que estava marcada.
        t.acionar("Gabarito", voltar=True)
        t.esperar("Enviar 1 resposta marcada")
        t.foto("gabarito")
        t.acionar("Enviar 1 resposta marcada")
        expect(tela.locator(".gabarito-do-caderno tbody tr").nth(3)).to_contain_text("Acerto")
        expect(tela.locator(".gabarito-do-caderno tbody tr").nth(1)).to_contain_text("Erro")

        # Configurações: atalho no início e mudar de pasta.
        t.acionar("Configurações", voltar=True)
        t.acionar("Criar atalho no início")
        t.esperar("Atalho criado.")
        t.acionar("Início")
        t.titulo("10 questões para estudar")
        expect(tela.locator("[data-recentes]")).to_contain_text("Erros de Prova inventada de bandeiras")
        t.acionar("Atalhos")  # painel.md: recentes ou atalhos, trocados no lugar
        expect(tela.locator("[data-atalhos]")).to_contain_text("Prova inventada de bandeiras")
        t.foto("inicio")
