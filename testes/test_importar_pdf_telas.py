"""Importação de PDF na tela (etapa 3): critérios 1, 2, 3 e 6 de importar.md, com PDFs inventados."""

import time

import pymupdf
import pytest

from programa.regras import importacao, leitor
from testes import fabrica
from testes import pdf_inventado as inventado
from testes.conftest import abrir_tela


def comecar(tela, no_ar, tmp_path, conteudo, nome="prova.pdf"):
    """Rascunho de PDF com o arquivo escolhido na tela."""
    arquivo = tmp_path / nome
    arquivo.write_bytes(conteudo)
    with no_ar.banco() as con:
        imp = importacao.criar(con, "pdf", fabrica.dados())
    tela.ir(f"importar/{imp}")
    tela.locator("#arquivo-prova").set_input_files(arquivo)
    tela.locator('[data-arquivo="prova"]').filter(has_text="páginas").wait_for()
    return imp


def ler_e_conferir(tela, total=40, paginas=8):
    tela.get_by_role("button", name="Ler a prova").click()
    tela.get_by_role("heading", name=f"{total} questões lidas em {paginas} páginas").wait_for()
    tela.get_by_role("button", name="Conferir as questões").click()
    tela.get_by_text(f"0 de {total} questões confirmadas").wait_for()


def abrir_questao(tela, numero):
    tela.locator(f'.questao-lida:has(.numeros:text-is("{numero}"))').click()
    tela.get_by_role("heading", name=f"Questão {numero}", exact=True).wait_for()


@pytest.mark.criterio("importar.md", 1)
def test_pdf_de_uma_coluna_lista_as_40_em_ordem(tela, no_ar, tmp_path):
    comecar(tela, no_ar, tmp_path, inventado.prova(colunas=1))
    assert "8 páginas" in tela.locator('[data-arquivo="prova"]').inner_text()
    assert "O texto é legível" in tela.locator('[data-arquivo="prova"]').inner_text()
    ler_e_conferir(tela)
    assert tela.locator(".questao-lida .numeros").all_inner_texts() == [str(n) for n in range(1, 41)]
    abrir_questao(tela, 12)
    assert tela.get_by_label("Enunciado", exact=True).input_value() == inventado.enunciado(12)


@pytest.mark.criterio("importar.md", 2)
def test_pdf_de_duas_colunas_da_a_mesma_ordem_e_os_mesmos_textos(tela, no_ar, tmp_path):
    comecar(tela, no_ar, tmp_path, inventado.prova(colunas=2))
    ler_e_conferir(tela, paginas=6)
    assert tela.locator(".questao-lida .numeros").all_inner_texts() == [str(n) for n in range(1, 41)]
    for n in (7, 26, 40):
        abrir_questao(tela, n)
        assert tela.get_by_label("Enunciado", exact=True).input_value() == inventado.enunciado(n)
        assert tela.get_by_label("Alternativa E", exact=True).input_value() == inventado.alternativas(n)[4]


@pytest.mark.criterio("importar.md", 3)
def test_corrigir_o_texto_de_1_a_5_na_conferencia_muda_nas_cinco(tela, no_ar, tmp_path):
    imp = comecar(tela, no_ar, tmp_path, inventado.prova(colunas=2))
    ler_e_conferir(tela, paginas=6)
    abrir_questao(tela, 1)
    texto = tela.get_by_role("textbox", name="Texto associado", exact=True)
    assert "armário de madeira" in texto.input_value()
    assert tela.get_by_text("Vale para as questões 1, 2, 3, 4, 5. Corrigir aqui corrige em todas.").is_visible()
    texto.press("End")
    texto.press("Control+End")
    texto.type(" Corrigido na conferência.")
    abrir_questao(tela, 4)
    assert tela.get_by_role("textbox", name="Texto associado", exact=True).input_value().endswith("Corrigido na conferência.")
    abrir_questao(tela, 6)
    assert tela.get_by_role("button", name="Ligar um texto associado").is_visible()

    def textos_das_cinco():
        with no_ar.banco() as con:
            aberta = importacao.abrir(con, imp)
        por_id = {t["id"]: t["conteudo"] for t in aberta["textos"]}
        return [por_id[q["texto"]] for q in aberta["questoes"][:5]]

    # A tela grava sozinha, instantes depois de a pessoa parar de digitar.
    limite = time.monotonic() + 15
    while not all(t.endswith("Corrigido na conferência.") for t in textos_das_cinco()):
        assert time.monotonic() < limite, "a correção não chegou ao banco"
        tela.wait_for_timeout(100)


def test_pagina_original_ao_lado_leva_ao_trecho(tela, no_ar, tmp_path):
    imp = comecar(tela, no_ar, tmp_path, inventado.prova(colunas=2))
    ler_e_conferir(tela, paginas=6)
    with no_ar.banco() as con:
        origem = {q["numero"]: q["origem"][0]["pagina"] for q in importacao.abrir(con, imp)["questoes"]}
    painel = tela.locator(".painel-original")
    for n in (1, 26, 40):
        abrir_questao(tela, n)
        painel.get_by_text(f"Página {origem[n]} de 6").wait_for()
        assert painel.locator(".destaque:not(.do-texto)").count() >= 1
    tela.wait_for_function("() => document.querySelector('.pagina-original').naturalWidth > 0")
    # A questão com texto destaca também o texto, com outro traço.
    abrir_questao(tela, 2)
    assert painel.locator(".destaque.do-texto").count() >= 1
    # As setas da lista também levam a página.
    tela.locator(".questoes-lidas").focus()
    tela.keyboard.press("End")
    tela.get_by_role("heading", name="Questão 40", exact=True).wait_for()
    painel.get_by_text(f"Página {origem[40]} de 6").wait_for()
    # A página aumenta para ler melhor, e a destacada continua à vista.
    largura = tela.locator(".folha-original").bounding_box()["width"]
    painel.get_by_role("button", name="Aumentar a página").click()
    painel.get_by_text("150%").wait_for()
    assert tela.locator(".folha-original").bounding_box()["width"] > largura * 1.4
    painel.get_by_role("button", name="Diminuir a página").click()
    painel.get_by_text("100%").wait_for()
    # A aba ao lado mostra a prévia.
    tela.get_by_role("tab", name="Como vai ficar").click()
    assert tela.locator(".previa-lateral").is_visible() and not painel.is_visible()
    tela.get_by_role("tab", name="Página original").click()
    assert painel.is_visible()


def test_recortar_da_pagina_insere_no_campo_escolhido(tela, no_ar, tmp_path):
    comecar(tela, no_ar, tmp_path, inventado.prova(quantas=6))
    ler_e_conferir(tela, total=6, paginas=3)
    abrir_questao(tela, 3)
    tela.get_by_label("Alternativa B", exact=True).focus()
    tela.get_by_role("button", name="Recortar").click()
    tela.get_by_text("O recorte entra em: Alternativa B").wait_for()
    caixa = tela.locator(".folha-original").bounding_box()
    tela.mouse.move(caixa["x"] + 60, caixa["y"] + 120)
    tela.mouse.down()
    tela.mouse.move(caixa["x"] + 260, caixa["y"] + 220, steps=5)
    tela.mouse.up()
    tela.get_by_text("A figura entrou em: Alternativa B.").first.wait_for()
    alternativa = tela.locator('[data-campo="Alternativa B"]')
    assert alternativa.locator("ul.imagens img").count() == 1
    assert alternativa.get_by_label("Descrição da figura 1 (opcional)").is_visible()
    # Sem o mouse, a mesma figura entra por um arquivo de imagem, pelo botão do campo.
    assert alternativa.get_by_role("button", name="Inserir imagem em Alternativa B").is_visible()


@pytest.mark.criterio("importar.md", 6)
def test_pdf_so_de_imagem_avisa_antes_de_ler_e_oferece_a_digitacao(tela, no_ar, tmp_path):
    imp = comecar(tela, no_ar, tmp_path, inventado.so_imagem(inventado.prova(quantas=8)), "escaneada.pdf")
    aviso = tela.get_by_role("alert")
    assert "Este PDF é só imagem" in aviso.inner_text()
    assert "Não há texto legível" in tela.locator('[data-arquivo="prova"]').inner_text()
    assert tela.get_by_role("button", name="Ler a prova").is_disabled()
    digitar = tela.get_by_role("button", name="Digitar com a página ao lado")
    assert digitar.evaluate("e => e === document.activeElement")  # o foco vai para o que dá para fazer
    digitar.click()
    tela.get_by_role("heading", name="Questão 1", exact=True).wait_for()
    tela.locator(".painel-original").get_by_text("Página 1 de 3").wait_for()
    tela.wait_for_function("() => document.querySelector('.pagina-original').naturalWidth > 0")
    with no_ar.banco() as con:
        assert importacao.abrir(con, imp)["caminho"] == "digitacao"


def test_cancelar_a_leitura_volta_aos_arquivos(tela, no_ar, tmp_path, monkeypatch):
    ler = leitor.ler

    def devagar(conteudo, andamento=None):
        def lento(pagina, total):
            time.sleep(0.4)
            andamento(pagina, total)

        return ler(conteudo, lento)

    monkeypatch.setattr(leitor, "ler", devagar)
    imp = comecar(tela, no_ar, tmp_path, inventado.prova())
    tela.get_by_role("button", name="Ler a prova").click()
    tela.get_by_text("Lendo a página").first.wait_for()
    tela.get_by_role("button", name="Cancelar leitura").click()
    tela.get_by_text("Leitura cancelada. Nada foi gravado").wait_for()
    assert tela.get_by_role("button", name="Ler a prova").is_enabled()
    assert "8 páginas" in tela.locator('[data-arquivo="prova"]').inner_text()
    with no_ar.banco() as con:
        assert not importacao.abrir(con, imp)["lida"]


def test_arquivo_protegido_mostra_o_motivo_e_os_dados_continuam(tela, no_ar, tmp_path):
    documento = pymupdf.open(stream=inventado.prova(quantas=2), filetype="pdf")
    (tmp_path / "trancado.pdf").write_bytes(documento.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y"))
    with no_ar.banco() as con:
        imp = importacao.criar(con, "pdf", fabrica.dados(nome="Prova com senha"))
    tela.ir(f"importar/{imp}")
    tela.locator("#arquivo-prova").set_input_files(tmp_path / "trancado.pdf")
    janela = tela.get_by_role("dialog")
    janela.get_by_text("O arquivo está protegido por senha.").wait_for()
    assert janela.get_by_text("Os dados da prova continuam preenchidos.").is_visible()
    janela.get_by_role("button", name="Entendi").click()
    assert tela.get_by_role("heading", name="Prova com senha").is_visible()
    assert tela.get_by_role("button", name="Ler a prova").is_disabled()


def test_comecar_pelo_inicio_da_importacao(tela, no_ar, tmp_path):
    tela.ir("importar")
    tela.get_by_role("link", name="Ler PDF da prova").click()
    tela.get_by_role("heading", name="Dados da prova").wait_for()
    assert tela.get_by_text("Depois disto, você escolhe o arquivo da prova.").is_visible()
    for rotulo, valor in (("Nome da prova", "Prova inventada"), ("Órgão", "Prefeitura de Vila Inventada"),
                          ("Cargo", "Agente inventado"), ("Banca", "Banca Inventada"), ("Ano", "2025")):  # fmt: skip
        tela.get_by_label(rotulo, exact=True).fill(valor)
    tela.get_by_role("button", name="Continuar").click()
    tela.get_by_role("heading", name="Prova inventada").wait_for()
    (tmp_path / "prova.pdf").write_bytes(inventado.prova(quantas=10))
    tela.locator("#arquivo-prova").set_input_files(tmp_path / "prova.pdf")
    tela.get_by_label("Versão do arquivo (opcional)").fill("Tipo 1")
    tela.get_by_label("Versão do arquivo (opcional)").press("Tab")
    ler_e_conferir(tela, total=10, paginas=3)
    tela.ir("importar")
    tela.get_by_text("Continuar de onde parou").wait_for()
    assert "PDF" in tela.locator(".lista li").first.inner_text()


def test_tela_estreita_vira_duas_abas(chrome, no_ar, tmp_path):
    with abrir_tela(chrome, no_ar, viewport={"width": 360, "height": 740}) as tela:
        comecar(tela, no_ar, tmp_path, inventado.prova(quantas=6))
        ler_e_conferir(tela, total=6, paginas=3)
        questao, original = tela.locator(".coluna-da-questao"), tela.locator(".coluna-do-original")
        assert questao.is_visible() and not original.is_visible()
        tela.get_by_role("tab", name="Original", exact=True).click()
        assert original.is_visible() and not questao.is_visible()
        assert tela.locator(".pagina-original").bounding_box()["width"] <= 360
        tela.get_by_role("tab", name="Questão", exact=True).click()
        assert questao.is_visible()
        largura = tela.evaluate("() => document.documentElement.scrollWidth")
        assert largura <= 360


def test_gabarito_em_pdf_escolhe_a_versao_na_conferencia(tela, no_ar, tmp_path):
    imp = comecar(tela, no_ar, tmp_path, inventado.prova())
    tela.get_by_label("Versão do arquivo (opcional)").fill("Tipo 2")
    tela.get_by_label("Versão do arquivo (opcional)").press("Tab")
    ler_e_conferir(tela)
    tipo1 = {n: "ABCDE"[n % 5] for n in range(1, 41)}
    tipo2 = {n: "EDCBA"[n % 5] for n in range(1, 41)}
    (tmp_path / "gabarito.pdf").write_bytes(inventado.gabarito_pdf([("Tipo 1 - Branca", tipo1), ("Tipo 2 - Amarela", tipo2)]))
    tela.get_by_role("button", name="Gabarito", exact=True).click()
    tela.get_by_label("PDF do gabarito (opcional)").set_input_files(tmp_path / "gabarito.pdf")
    tela.get_by_text("gabarito.pdf: 2 versões.").wait_for()
    assert tela.get_by_label("Versão da sua prova").input_value() == "1"  # a versão do arquivo da prova
    tela.get_by_text("40 respostas lidas para 40 questões.").wait_for()
    tela.get_by_label("Versão da sua prova").select_option(label="Tipo 1 - Branca (40 respostas)")
    tela.get_by_role("button", name="Aplicar gabarito").click()
    tela.get_by_text("Gabarito aplicado a 40 questões").wait_for()
    with no_ar.banco() as con:
        respostas = {q["numero"]: q["resposta"] for q in importacao.abrir(con, imp)["questoes"]}
    assert respostas == tipo1


def test_gravada_guarda_os_pdfs_na_pagina_da_prova(tela, no_ar, tmp_path):
    imp = comecar(tela, no_ar, tmp_path, inventado.prova(quantas=5))
    ler_e_conferir(tela, total=5, paginas=2)
    with no_ar.banco() as con:
        prova = importacao.gravar(con, imp)["prova"]
    tela.ir(f"provas/{prova}")
    tela.get_by_text("Prova: ").wait_for()
    link = tela.get_by_role("link", name="prova.pdf")
    resposta = tela.request.get(link.get_attribute("href"))
    assert resposta.ok and resposta.body().startswith(b"%PDF")


@pytest.mark.criterio("importar.md", 9)
def test_mesma_prova_avisa_antes_de_escolher_o_pdf(tela, no_ar):
    from testes.test_importar import preencher_dados

    with no_ar.banco() as con:
        fabrica.prova(con, 3)
    preencher_dados(tela, "pdf")
    tela.get_by_role("dialog").get_by_role("heading", name="Você já tem esta prova").wait_for()
    assert tela.locator("#arquivo-prova").count() == 0, "o aviso vem antes da escolha do arquivo"
