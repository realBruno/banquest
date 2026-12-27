"""O caminho da etapa 7 pelo celular, nos dois temas: o computador liga o acesso, o celular pede, o código
curto autoriza; no celular, o filtro em etapas gera um caderno, a questão é respondida (uma delas sem
conexão), as estatísticas e a cópia aparecem; no fim, o computador remove o aparelho.

Com FOTOS=pasta, guarda uma foto de cada passo (do celular e do computador), para conferir a aparência.
"""

import os
import re
from pathlib import Path

import pytest
from playwright.sync_api import expect

from programa.regras import arvore, preferencias
from testes import fabrica
from testes.conftest import abrir_tela
from testes.test_celular import porta_livre
from testes.test_celular_telas import CELULAR, NAVEGADOR


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_celular_do_pedido_ao_caderno(chrome, no_ar, tema):
    fotos = Path(os.environ["FOTOS"]) / f"etapa7-{tema}" if os.environ.get("FOTOS") else None
    if fotos:
        fotos.mkdir(parents=True, exist_ok=True)
    passo = [0]

    def foto(pagina, nome):
        passo[0] += 1
        if fotos:
            pagina.screenshot(path=fotos / f"{passo[0]:02}-{nome}.png")

    porta = porta_livre()
    with no_ar.banco() as con:
        preferencias.guardar(con, {"celular.porta": porta})
        portugues, _ = arvore.criar(con, "Língua Portuguesa")
        logica, _ = arvore.criar(con, "Raciocínio Lógico")
        fabrica.prova(con, 10, no=portugues, ano=2024, nome="Prova inventada de português")
        _, codigos = fabrica.prova(con, 6, no=logica, ano=2023, nome="Prova inventada de lógica")

    contexto = chrome.new_context(base_url=f"http://127.0.0.1:{porta}", locale="pt-BR", viewport=CELULAR, user_agent=NAVEGADOR,
                                  is_mobile=True, has_touch=True, color_scheme=tema)
    fone = contexto.new_page()
    fone.set_default_timeout(8000)
    erros = []
    fone.on("pageerror", lambda e: erros.append(str(e)))
    try:
        with abrir_tela(chrome, no_ar, color_scheme=tema) as computador:
            # Desligado, o celular fica sem resposta.
            with pytest.raises(Exception):
                fone.goto("/", timeout=3000)

            # O computador liga o acesso.
            computador.ir("preferencias")
            secao = computador.locator("[data-celular]")
            secao.get_by_role("group", name="Permitir o acesso pela rede de casa").get_by_role("radio", name="Sim").check()
            expect(secao.locator("[data-enderecos]")).to_contain_text(f":{porta}/")
            secao.scroll_into_view_if_needed()
            foto(computador, "computador-acesso-ligado")

            # O celular pede acesso e mostra o código.
            fone.goto("/")
            expect(fone.get_by_role("heading", name="Este aparelho ainda não tem acesso")).to_be_visible()
            foto(fone, "celular-sem-acesso")
            fone.get_by_role("button", name="Pedir acesso").click()
            codigo = fone.locator("[data-codigo]")
            expect(codigo).to_have_text(re.compile(r"^\d{3} \d{3}$"))
            foto(fone, "celular-codigo")

            # O computador digita o código.
            campo = secao.get_by_role("textbox", name="Código mostrado em Android · Chrome")
            campo.fill(codigo.inner_text())
            foto(computador, "computador-pedido")
            campo.press("Enter")
            expect(secao.locator("[data-aparelho]")).to_contain_text("Android · Chrome")
            foto(computador, "computador-autorizado")

            # O celular entra.
            expect(fone.locator("html")).to_have_attribute("data-onde", "rede")
            expect(fone.get_by_role("heading", name="16 questões para estudar", level=1)).to_be_visible()
            foto(fone, "celular-inicio")

            # Filtro em etapas: dimensão, valores, resumo.
            fone.goto(f"http://127.0.0.1:{porta}/#/filtro")
            expect(fone.get_by_role("heading", name="Filtro de questões", level=1)).to_be_visible()
            foto(fone, "celular-filtro-dimensao")
            fone.locator("[data-dimensao=nos]").click()
            fone.locator(".valores-do-filtro").get_by_role("checkbox", name="Raciocínio Lógico").check()
            expect(fone.locator("[data-conta-da-etapa]")).to_have_text("6")
            foto(fone, "celular-filtro-valores")
            fone.get_by_role("navigation", name="Etapas do filtro").get_by_role("button", name=re.compile("Resumo")).click()
            expect(fone.locator(".total-do-filtro")).to_have_text("6 questões encontradas")
            fone.get_by_label("Nome do caderno").fill("Caderno do celular")
            foto(fone, "celular-filtro-resumo")
            fone.get_by_role("button", name="Gerar caderno").click()
            expect(fone.get_by_role("heading", name="Caderno do celular", level=1)).to_be_visible()
            expect(fone.locator(".resolucao .posicao").first).to_have_text("Questão 1 de 6")

            # Responde a primeira com conexão.
            primeira = fone.locator(".alternativa-resolver").first
            primeira.wait_for()
            fone.get_by_role("radio", name=re.compile("^Alternativa B:")).check()
            foto(fone, "celular-questao")
            fone.get_by_role("button", name="Responder").click()
            expect(fone.locator("[data-resultado]")).to_be_visible()
            foto(fone, "celular-respondida")

            # A segunda, sem conexão: fica guardada e vai quando a rede volta.
            fone.locator(".navegacao-da-questao").get_by_role("button", name="Próxima", exact=True).click()
            expect(fone.locator(".posicao").first).to_have_text("Questão 2 de 6")
            fone.get_by_role("radio", name=re.compile("^Alternativa C:")).check()
            contexto.set_offline(True)
            fone.get_by_role("button", name="Responder").click()
            expect(fone.locator("[data-guardada]")).to_be_visible()
            foto(fone, "celular-sem-conexao")
            contexto.set_offline(False)
            expect(fone.locator("[data-resultado]")).to_be_visible(timeout=12000)
            foto(fone, "celular-conexao-voltou")
            with no_ar.banco() as con:
                assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 2

            # Estatísticas e cópia (só a situação).
            fone.goto(f"http://127.0.0.1:{porta}/#/estatisticas")
            expect(fone.locator("main")).to_contain_text("Acerto geral")
            foto(fone, "celular-estatisticas")
            fone.goto(f"http://127.0.0.1:{porta}/#/preferencias/copia")
            expect(fone.locator("[data-so-situacao]")).to_be_visible()
            expect(fone.get_by_role("heading", name="Cópia automática")).to_have_count(0)
            foto(fone, "celular-copia")
            fone.goto(f"http://127.0.0.1:{porta}/#/preferencias")
            expect(fone.locator("[data-celular]")).to_contain_text("aparelho autorizado")

            # O computador remove o aparelho: o celular volta ao pedido.
            computador.ir("preferencias")
            secao.get_by_role("button", name="Remover Android · Chrome").click()
            computador.get_by_role("dialog").get_by_role("button", name="Remover").click()
            expect(secao.locator("[data-sem-aparelhos]")).to_be_visible()
            fone.goto(f"http://127.0.0.1:{porta}/#/inicio")
            expect(fone.get_by_role("heading", name="Este aparelho ainda não tem acesso")).to_be_visible()
            foto(fone, "celular-removido")
    finally:
        contexto.close()
    assert erros == []
