"""O caminho da etapa 3 só com o teclado: trazer o PDF de uma prova inventada de duas colunas, ler,
conferir com a página original ao lado, trazer o gabarito em PDF escolhendo a versão e gravar.
Nos dois temas.

Com FOTOS=pasta, guarda uma foto de cada passo, para conferir a aparência.
"""

import os
from pathlib import Path

import pytest

from testes import pdf_inventado as inventado
from testes.conftest import abrir_tela
from testes.test_fluxo_completo import SoTeclado

DADOS = (("Prova inventada de bandeiras", "Prefeitura de Vila Inventada", "Agente de praça", "Banca Inventada", "2025"))


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_ler_pdf_conferir_e_gravar_so_com_o_teclado(chrome, no_ar, tmp_path, tema):
    fotos = Path(os.environ["FOTOS"]) / f"etapa3-{tema}" if os.environ.get("FOTOS") else None
    if fotos:
        fotos.mkdir(parents=True, exist_ok=True)
    (tmp_path / "prova.pdf").write_bytes(inventado.prova(colunas=2, figura_na=9))
    respostas = {n: "ABCDE"[n % 5] for n in range(1, 41)}
    outra = {n: "EDCBA"[n % 5] for n in range(1, 41)}
    (tmp_path / "gabarito.pdf").write_bytes(inventado.gabarito_pdf([("Tipo 1 - Branca", respostas), ("Tipo 2 - Amarela", outra)]))

    with abrir_tela(chrome, no_ar, color_scheme=tema) as tela:
        tela.mouse.move(0, 0)
        t = SoTeclado(tela, fotos)

        # Começar pelo PDF
        tela.ir("importar")
        t.acionar("Ler PDF da prova")
        t.titulo("Dados da prova")
        for valor in DADOS:
            t.escrever(valor)
            t.tecla("Tab")
        t.acionar("Continuar")
        t.titulo(DADOS[0])
        t.ir_ate("Arquivo da prova")
        with tela.expect_file_chooser() as escolha:
            t.tecla("Enter")
        escolha.value.set_files(tmp_path / "prova.pdf")
        t.esperar("O texto é legível.")
        t.foto("arquivo-escolhido")
        t.ir_ate("Versão do arquivo")
        t.escrever("Tipo 1")
        t.acionar("Ler a prova")  # o Tab segue para o próximo controle e chega no botão

        # Fim da leitura: o resumo, com o foco no próximo passo
        t.titulo("40 questões lidas em 6 páginas")
        t.foto("fim-da-leitura")
        assert tela.evaluate("() => document.activeElement.innerText").startswith("Conferir as questões")
        t.tecla("Enter")

        # Conferir: a página original ao lado leva ao trecho
        t.esperar("0 de 40 questões confirmadas")
        t.titulo("Questão 1")
        tela.locator(".painel-original .destaque").first.wait_for()
        t.foto("conferencia-com-original")
        t.ir_ate("Próxima página")
        t.tecla("Enter")
        t.esperar("Página 3 de 6")
        t.ir_ate("Página anterior", voltar=True)
        t.tecla("Enter")
        t.esperar("Página 2 de 6")
        # A figura da questão 9 veio do PDF, no enunciado
        tela.locator(".questoes-lidas").focus()
        for _ in range(8):
            t.tecla("ArrowDown")
        t.titulo("Questão 9")
        assert tela.locator('[data-campo="Enunciado"] ul.imagens img').count() == 1
        t.foto("figura-lida")

        # Gabarito em PDF, com a versão do arquivo da prova já escolhida
        t.ir_ate("Gabarito", voltar=True)
        t.tecla("Enter")
        # A caixa abre com o foco no campo do texto; só então se volta ao PDF, que fica antes dele.
        tela.wait_for_function("() => document.activeElement && document.activeElement.tagName === 'TEXTAREA'")
        t.ir_ate("PDF do gabarito", voltar=True)
        with tela.expect_file_chooser() as escolha:
            t.tecla("Enter")
        escolha.value.set_files(tmp_path / "gabarito.pdf")
        t.esperar("gabarito.pdf: 2 versões.")
        t.esperar("40 respostas lidas para 40 questões.")
        assert tela.get_by_label("Versão da sua prova").input_value() == "0"
        t.foto("gabarito-em-pdf")
        t.ir_ate("Preliminar")
        t.tecla("ArrowRight")  # Definitivo
        t.acionar("Aplicar gabarito")
        t.esperar("Gabarito aplicado a 40 questões")

        # Gravar
        t.acionar("Revisar e gravar", voltar=True)
        t.titulo("Revisar e gravar")
        t.foto("resumo")
        t.acionar("Gravar 40 questões")
        t.titulo("40 questões gravadas")
        t.foto("gravadas")
