"""Telas do filtro, da busca, da página da prova e da lista de provas (etapa 4). Questões inventadas."""

import json

import pytest
from playwright.sync_api import expect

from programa.regras import arvore, cadernos
from testes import fabrica


def questoes(n0, quantas, **mudancas):
    return [fabrica.questao(n, **mudancas) for n in range(n0, n0 + quantas)]


def acervo(no_ar):
    with no_ar.banco() as con:
        fabrica.prova(con, lista=questoes(1, 10), ano=2023, nome="Prova A", cargo="Cargo A")
        fabrica.prova(con, lista=questoes(11, 6), ano=2024, nome="Prova B", cargo="Cargo B")
        fabrica.prova(con, lista=questoes(21, 4), ano=2024, banca="Banca Imaginária", nome="Prova C", cargo="Cargo C")


def total(tela, texto):
    expect(tela.locator(".total-do-filtro")).to_have_text(texto)


def dimensao(tela, nome):
    tela.locator(".dimensoes").get_by_role("button", name=nome).click()


def marcar(tela, nome):
    tela.locator(".valores-do-filtro").get_by_role("checkbox", name=nome, exact=True).check()


def ativos(tela):
    return [t.strip() for t in tela.locator(".ativos > li > span").all_inner_texts()]


@pytest.fixture
def filtro(tela):
    """Cada teste abre um navegador novo: o filtro guardado na sessão começa vazio."""
    return tela


@pytest.mark.criterio("filtro.md", 4)
def test_sem_filtro_gerar_desabilitado_e_avancadas_fechadas(filtro, no_ar):
    acervo(no_ar)
    filtro.ir("filtro")
    total(filtro, "20 questões encontradas")
    expect(filtro.get_by_role("button", name="Gerar caderno")).to_be_disabled()
    expect(filtro.locator(".dimensoes").get_by_role("button", name="Opções avançadas")).to_be_disabled()
    expect(filtro.get_by_text("As opções avançadas abrem depois de escolher algum filtro.")).to_be_visible()
    expect(filtro.locator(".previa-do-filtro")).to_have_count(0)
    dimensao(filtro, "Ano")
    marcar(filtro, "2024")
    expect(filtro.locator(".dimensoes").get_by_role("button", name="Opções avançadas")).to_be_enabled()
    expect(filtro.get_by_role("button", name="Gerar caderno")).to_be_enabled()


@pytest.mark.criterio("filtro.md", 1)
@pytest.mark.criterio("filtro.md", 2)
def test_ano_soma_e_banca_restringe_na_tela(filtro, no_ar):
    acervo(no_ar)
    filtro.ir("filtro")
    dimensao(filtro, "Ano")
    marcar(filtro, "2023")
    total(filtro, "10 questões encontradas")
    marcar(filtro, "2024")
    total(filtro, "20 questões encontradas")
    expect(filtro.locator(".barra-da-previa .posicao")).to_have_text("Questão 1 de 20")
    dimensao(filtro, "Banca")
    marcar(filtro, "Banca Imaginária")
    total(filtro, "4 questões encontradas")
    assert ativos(filtro) == ["Banca: Banca Imaginária", "Ano: 2023", "Ano: 2024"]
    filtro.get_by_role("button", name="Tirar Banca: Banca Imaginária").click()
    total(filtro, "20 questões encontradas")


@pytest.mark.criterio("filtro.md", 3)
def test_ramo_inteiro_substitui_os_filhos_e_os_desabilita(filtro, no_ar):
    with no_ar.banco() as con:
        direito = arvore.criar(con, "Direito")[0]
        atos = arvore.criar(con, "Atos", pai=direito)[0]
        prazos = arvore.criar(con, "Prazos", pai=atos)[0]
        forma = arvore.criar(con, "Forma", pai=atos)[0]
        fabrica.prova(con, lista=questoes(1, 3), no=prazos)
        fabrica.prova(con, lista=questoes(4, 2), no=forma, nome="Outra")
    filtro.ir("filtro")
    valores = filtro.locator(".valores-do-filtro")
    valores.get_by_role("button", name="Direito").click()
    valores.get_by_role("button", name="Atos").click()
    marcar(filtro, "Prazos")
    total(filtro, "3 questões encontradas")
    assert ativos(filtro) == ["Matéria e assunto: Direito › Atos › Prazos"]
    marcar(filtro, "Tudo de Atos")
    total(filtro, "5 questões encontradas")
    assert ativos(filtro) == ["Matéria e assunto: Direito › Atos"]
    expect(valores.get_by_role("checkbox", name="Prazos", exact=True)).to_be_disabled()
    expect(valores.get_by_role("checkbox", name="Forma", exact=True)).to_be_disabled()
    expect(valores.get_by_role("checkbox", name="Prazos", exact=True)).to_be_checked()


@pytest.mark.criterio("filtro.md", 5)
def test_sem_resultado_avisa_e_os_filtros_ficam(filtro, no_ar):
    acervo(no_ar)
    filtro.ir("filtro")
    dimensao(filtro, "Ano")
    marcar(filtro, "2023")
    dimensao(filtro, "Banca")
    marcar(filtro, "Banca Imaginária")
    total(filtro, "0 questões encontradas")
    expect(filtro.get_by_role("heading", name="Nenhuma questão com esta combinação")).to_be_visible()
    expect(filtro.get_by_role("button", name="Gerar caderno")).to_be_disabled()
    expect(filtro.get_by_role("button", name="Editar quantidades")).to_be_disabled()
    expect(filtro.get_by_role("button", name="Calcular dificuldade")).to_be_disabled()
    assert ativos(filtro) == ["Banca: Banca Imaginária", "Ano: 2023"]


@pytest.mark.criterio("filtro.md", 7)
@pytest.mark.criterio("filtro.md", 8)
def test_quantidades_repartem_o_total_e_corrigem_o_excesso(filtro, no_ar):
    with no_ar.banco() as con:
        nos = [arvore.criar(con, nome)[0] for nome in ("Português", "Matemática", "Informática")]
        for no, quantas, nome in zip(nos, (400, 200, 100), "XYZ"):
            fabrica.prova(con, quantas, no=no, nome=f"Prova {nome}")
    filtro.ir("filtro")
    dimensao(filtro, "Ano")
    marcar(filtro, "2025")
    total(filtro, "700 questões encontradas")
    filtro.get_by_role("button", name="Editar quantidades").click()
    campo_total = filtro.get_by_label("Total do caderno")
    expect(campo_total).to_have_value("700")
    campo_total.fill("20")
    campo_total.press("Enter")
    linhas = filtro.locator(".tabela-de-quantidades tbody input")
    expect(linhas.nth(0)).to_have_value("11")
    assert sum(int(v) for v in linhas.evaluate_all("l => l.map((e) => e.value)")) == 20
    campo_total.fill("9999")
    campo_total.press("Enter")
    expect(campo_total).to_have_value("700")
    filtro.get_by_role("button", name="Cancelar").click()
    expect(filtro.locator(".barra-da-previa .posicao")).to_have_text("Questão 1 de 700")
    # Aplicadas, as quantidades valem na geração.
    filtro.get_by_role("button", name="Editar quantidades").click()
    campo_total.fill("10")
    campo_total.press("Enter")
    filtro.get_by_role("button", name="Usar estas quantidades").click()
    expect(filtro.get_by_text("O caderno vai ter 10 questões, nas quantidades escolhidas por matéria.")).to_be_visible()
    filtro.get_by_role("button", name="Gerar caderno").click()
    filtro.wait_for_url("**#/caderno/*")
    caderno = int(filtro.url.rsplit("/", 1)[1])
    with no_ar.banco() as con:
        assert len(cadernos.codigos_do_caderno(con, caderno)) == 10


@pytest.mark.criterio("filtro.md", 9)
def test_filtro_salvo_volta_com_os_mesmos_criterios(filtro, no_ar):
    acervo(no_ar)
    filtro.ir("filtro")
    dimensao(filtro, "Ano")
    marcar(filtro, "2024")
    filtro.get_by_role("button", name="Sem anuladas").click()
    total(filtro, "10 questões encontradas")
    filtro.get_by_role("button", name="Salvar filtro").click()
    filtro.get_by_role("dialog").get_by_label("Nome do filtro").fill("Provas de 2024")
    filtro.get_by_role("dialog").get_by_role("button", name="Salvar").click()
    expect(filtro.get_by_text("Filtro “Provas de 2024” salvo.")).to_be_visible()
    # Outra visita, com o acervo maior.
    with no_ar.banco() as con:
        fabrica.prova(con, lista=questoes(31, 5), ano=2024, nome="Prova D")
    filtro.evaluate("sessionStorage.clear()")
    filtro.reload()
    filtro.locator("main h1").wait_for()
    total(filtro, "25 questões encontradas")
    assert ativos(filtro) == []
    filtro.get_by_role("button", name="Filtros salvos").click()
    filtro.get_by_role("button", name="Carregar o filtro Provas de 2024").click()
    total(filtro, "15 questões encontradas")
    assert ativos(filtro) == ["Ano: 2024", "Sem as anuladas"]


@pytest.mark.criterio("filtro.md", 10)
def test_gerar_sem_serie_cria_na_pasta_e_abre_na_questao_1(filtro, no_ar):
    acervo(no_ar)
    with no_ar.banco() as con:
        pasta = cadernos.criar_pasta(con, "Concursos de 2024")
    filtro.ir("filtro")
    dimensao(filtro, "Ano")
    marcar(filtro, "2024")
    filtro.get_by_label("Nome do caderno").fill("Questões de 2024")
    filtro.get_by_label("Pasta").select_option(label="Concursos de 2024")
    filtro.get_by_role("button", name="Gerar caderno").click()
    filtro.wait_for_url("**#/caderno/*")
    expect(filtro.locator(".posicao").first).to_have_text("Questão 1 de 10")
    caderno = int(filtro.url.rsplit("/", 1)[1])
    with no_ar.banco() as con:
        dados = cadernos.obter(con, caderno)
        assert (dados["nome"], dados["pasta"]) == ("Questões de 2024", pasta)


@pytest.mark.criterio("filtro.md", 11)
def test_serie_fica_na_pagina_e_nao_repete(filtro, no_ar):
    with no_ar.banco() as con:
        fabrica.prova(con, 70)
    filtro.ir("filtro")
    dimensao(filtro, "Ano")
    marcar(filtro, "2025")
    total(filtro, "70 questões encontradas")
    filtro.get_by_label("Nome do caderno").fill("Série")
    filtro.get_by_label("Em série").check()
    filtro.get_by_label("Questões por caderno").fill("20")
    filtro.get_by_role("button", name="Gerar caderno").click()
    total(filtro, "Restam 50 questões")
    expect(filtro.locator(".avisos")).to_contain_text("Caderno “Série 1” criado na pasta")
    expect(filtro.locator(".avisos")).to_contain_text("Restam 50 questões.")
    assert "#/filtro" in filtro.url
    filtro.get_by_role("button", name="Gerar caderno").click()
    total(filtro, "Restam 30 questões")
    with no_ar.banco() as con:
        ids = [r[0] for r in con.execute("SELECT id FROM caderno ORDER BY id")]
        primeiro, segundo = (set(cadernos.codigos_do_caderno(con, i)) for i in ids)
    assert len(primeiro) == len(segundo) == 20 and not primeiro & segundo
    # Sair encerra a série, com aviso antes (D13): cancelar fica na página.
    filtro.evaluate("location.hash = '#/cadernos'")
    caixa = filtro.get_by_role("dialog")
    expect(caixa).to_contain_text("Sair e encerrar a série?")
    caixa.get_by_role("button", name="Cancelar").click()
    assert "#/filtro" in filtro.url
    total(filtro, "Restam 30 questões")


def test_termo_sem_resultado_avisa_e_termos_somam(filtro, no_ar):
    """D12, e filtro.md 14 pela tela."""
    with no_ar.banco() as con:
        lista = questoes(1, 6)
        lista[0]["enunciado"] = "O pirilampo brilha na praça?"
        lista[1]["enunciado"] = "Os pirilampos e o sabiá cantam?"
        lista[2]["alternativas"][1]["texto"] = "Um sabiá azul."
        fabrica.prova(con, lista=lista)
    filtro.ir("filtro")
    dimensao(filtro, "Enunciado")
    termo = filtro.get_by_label("Palavra ou trecho do enunciado")
    termo.fill("submarino")
    termo.press("Enter")
    expect(filtro.get_by_text("Nenhuma questão tem “submarino”. O termo não entrou na lista.")).to_be_visible()
    assert ativos(filtro) == []
    termo.fill("pirilampo")
    termo.press("Enter")
    total(filtro, "2 questões encontradas")
    termo.fill("sabia")
    termo.press("Enter")
    total(filtro, "3 questões encontradas")
    assert ativos(filtro) == ["Enunciado: “pirilampo”", "Enunciado: “sabia”"]
    filtro.locator(".valores-do-filtro").get_by_role("checkbox", name="pirilampo").uncheck()
    total(filtro, "2 questões encontradas")
    expect(filtro.locator(".valores-do-filtro").get_by_role("checkbox", name="pirilampo")).to_be_visible()


def test_dificuldade_media_e_as_de_fora(filtro, no_ar):
    """D6."""
    with no_ar.banco() as con:
        lista = questoes(1, 3)
        lista[0]["dificuldade"], lista[1]["dificuldade"] = 4, 5
        fabrica.prova(con, lista=lista)
    filtro.ir("filtro")
    filtro.get_by_role("button", name="Calcular dificuldade").click()
    expect(filtro.locator(".dificuldade")).to_contain_text("Difícil (média 4,5 de 1 a 5), com 2 questões que têm faixa. Uma questão sem faixa ficou de fora da média.")


def test_faixa_sem_questoes_fica_desligada_e_explicada(filtro, no_ar):
    """As provas oficiais não trazem dificuldade: a faixa vazia fica desligada, com o número à vista."""
    with no_ar.banco() as con:
        fabrica.prova(con, lista=questoes(1, 4))
    filtro.ir("filtro")
    dimensao(filtro, "Ano")
    marcar(filtro, "2025")
    dimensao(filtro, "Opções avançadas")
    valores = filtro.locator(".valores-do-filtro")
    expect(valores.locator("[data-sem-faixa]")).to_contain_text("As provas oficiais não trazem essa informação")
    expect(valores.get_by_role("checkbox", name="Fácil", exact=True)).to_be_disabled()
    expect(valores.get_by_role("checkbox", name="Sem dificuldade", exact=True)).to_be_enabled()
    expect(valores.get_by_role("checkbox", name="Sem dificuldade", exact=True)).to_have_accessible_description("4 questões")
    with no_ar.banco() as con:
        con.execute("UPDATE questao SET dificuldade = 2 WHERE codigo = (SELECT min(codigo) FROM questao)")
    marcar(filtro, "Sem dificuldade")
    total(filtro, "3 questões encontradas")  # uma acabou de ganhar faixa
    dimensao(filtro, "Ano")
    filtro.locator(".valores-do-filtro").get_by_role("checkbox", name="2025", exact=True).uncheck()
    dimensao(filtro, "Opções avançadas")
    expect(valores.get_by_role("checkbox", name="Fácil", exact=True)).to_be_enabled()
    expect(valores.get_by_role("checkbox", name="Fácil", exact=True)).to_have_accessible_description("1 questão")
    expect(valores.locator("[data-sem-faixa]")).to_have_count(0)


def test_previa_responde_de_verdade_e_anda(filtro, no_ar):
    """filtro.md, prévia: a resposta entra no histórico e tira a questão de "sem as resolvidas"."""
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 3)
    filtro.ir("filtro")
    dimensao(filtro, "Ano")
    marcar(filtro, "2025")
    expect(filtro.locator(".barra-da-previa .posicao")).to_have_text("Questão 1 de 3")
    previa = filtro.locator(".previa-do-filtro")
    expect(previa).to_contain_text(f"Código {codigos[2]}")
    expect(previa.locator(".alternativa-resolver")).to_have_count(5)  # a questão carregou
    previa.locator("article").focus()
    filtro.keyboard.press("c")  # a questão 3 tem gabarito D: erra
    filtro.keyboard.press("Enter")
    expect(previa.locator("[data-resultado=errada]")).to_be_visible()
    filtro.get_by_role("button", name="Sem anuladas").focus()
    filtro.keyboard.press("a")  # fora da prévia, letra não marca nada
    filtro.get_by_role("button", name="Próxima questão da prévia").click()
    expect(previa).to_contain_text(f"Código {codigos[1]}")
    expect(previa.locator(".alternativa-resolver")).to_have_count(5)
    with no_ar.banco() as con:
        assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 1
    dimensao(filtro, "Opções avançadas")
    marcar(filtro, "Sem as resolvidas")
    total(filtro, "2 questões encontradas")


@pytest.mark.criterio("filtro.md", 12)
@pytest.mark.criterio("filtro.md", 13)
def test_busca_por_codigo_e_sem_resultado(tela, no_ar):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 3)
    tela.ir("busca")
    expect(tela.get_by_role("button", name="Buscar")).to_be_disabled()
    campo = tela.get_by_label("Trecho do enunciado ou código")
    campo.fill(f"#{codigos[1]}")
    campo.press("Enter")
    expect(tela.locator(".total-do-filtro")).to_have_text("1 questão encontrada")
    expect(tela.locator(".previa-do-filtro")).to_contain_text(f"Código {codigos[1]}")
    expect(tela.get_by_role("button", name="Gerar caderno")).to_be_enabled()
    campo.fill("submarino")
    tela.get_by_role("button", name="Buscar").click()
    expect(tela.locator(".total-do-filtro")).to_have_text("Nenhuma questão encontrada com “submarino”.")
    expect(tela.locator(".previa-do-filtro")).to_have_count(0)
    expect(tela.get_by_role("button", name="Gerar caderno")).to_be_disabled()
    campo.fill("BANDEIRA hasteada")
    campo.press("Enter")
    expect(tela.locator(".total-do-filtro")).to_have_text("3 questões encontradas")
    tela.get_by_role("button", name="Gerar caderno").click()
    tela.get_by_role("dialog").get_by_role("button", name="Criar e abrir").click()
    expect(tela.locator(".posicao").first).to_have_text("Questão 1 de 3")


def partes(no_ar):
    lista = questoes(1, 30, parte="Conhecimentos específicos") + questoes(31, 10, parte="Conhecimentos gerais")
    with no_ar.banco() as con:
        prova, _ = fabrica.prova(con, lista=lista, ano=2019, cargo="Fiscal de Nuvens")
        fabrica.prova(con, 5, ano=2019, cargo="Outro cargo", nome="Outra prova")
    return prova


@pytest.mark.criterio("simulados.md", 5)
def test_grade_da_prova_separa_as_partes_com_o_total(tela, no_ar):
    prova = partes(no_ar)
    tela.ir(f"provas/{prova}")
    titulos = tela.locator(".titulo-da-parte")
    expect(titulos).to_have_text(["Conhecimentos específicos · 30 questões", "Conhecimentos gerais · 10 questões"])
    tela.get_by_label("Agrupar").select_option(label="Por matéria")
    expect(titulos).to_have_text(["Sem matéria · 40 questões"])
    expect(tela.get_by_role("link", name="Resolver a questão 31")).to_be_visible()


@pytest.mark.criterio("simulados.md", 6)
def test_resolver_a_prova_abre_o_filtro_sem_criar_caderno(filtro, no_ar):
    prova = partes(no_ar)
    filtro.ir(f"provas/{prova}")
    filtro.get_by_role("link", name="Resolver", exact=True).click()
    total(filtro, "40 questões encontradas")
    assert ativos(filtro) == ["Cargo: Fiscal de Nuvens (Prefeitura de Vila Inventada)", "Ano: 2019", "Sem as próprias"]
    with no_ar.banco() as con:
        assert con.execute("SELECT count(*) FROM caderno").fetchone()[0] == 0


@pytest.mark.criterio("simulados.md", 1)
@pytest.mark.criterio("simulados.md", 2)
def test_busca_de_provas_com_botao(tela, no_ar):
    acervo(no_ar)
    tela.ir("provas")
    buscar = tela.get_by_role("button", name="Buscar", exact=True)
    expect(buscar).to_be_disabled()
    tela.get_by_label("Buscar prova").fill("xilofone")
    expect(buscar).to_be_enabled()
    buscar.click()
    expect(tela.get_by_role("heading", name="Nenhuma prova com “xilofone”")).to_be_visible()
    expect(tela.locator("table.vira-lista")).to_be_hidden()
    tela.get_by_label("Buscar prova").fill("imaginaria")
    tela.get_by_label("Buscar prova").press("Enter")
    expect(tela.locator("table.vira-lista tbody tr")).to_have_count(1)


def test_tudo_pelo_teclado_monta_o_filtro(filtro, no_ar):
    """filtro.md, acessibilidade: dimensões e valores recebem foco, e o foco fica ao marcar."""
    acervo(no_ar)
    filtro.ir("filtro")
    filtro.locator(".dimensoes").get_by_role("button", name="Ano").focus()
    filtro.keyboard.press("Enter")
    expect(filtro.locator(".valores-do-filtro input").first).to_be_focused()
    filtro.keyboard.press("Space")
    total(filtro, "10 questões encontradas")
    expect(filtro.locator(".valores-do-filtro").get_by_role("checkbox", name="2024")).to_be_focused()
    filtro.keyboard.press("Tab")
    filtro.keyboard.press("Space")
    total(filtro, "20 questões encontradas")
    assert json.loads(filtro.evaluate("sessionStorage.getItem('filtro.criterios')"))["anos"] == [2024, 2023]


def test_editar_os_filtros_do_caderno_pela_tela(filtro, no_ar):
    """cadernos.md: editar filtros abre o filtro preenchido, com salvar alterações e cancelar (D16)."""
    acervo(no_ar)
    with no_ar.banco() as con:
        from programa.regras import filtro as regras_filtro

        caderno = regras_filtro.gerar(con, {"anos": [2024]}, "Caderno de 2024")["caderno"]
    filtro.ir(f"caderno/{caderno}/configuracoes")
    filtro.get_by_role("link", name="Editar filtros").click()
    expect(filtro.get_by_role("heading", name="Editar os filtros do caderno")).to_be_visible()
    total(filtro, "10 questões encontradas")
    assert ativos(filtro) == ["Ano: 2024"]
    expect(filtro.get_by_text("Com estes filtros, o caderno não muda.")).to_be_visible()
    dimensao(filtro, "Banca")
    marcar(filtro, "Banca Fictícia")
    expect(filtro.get_by_text("Com estes filtros, entram 0 questões e saem 4. O caderno fica com 6 questões.")).to_be_visible()
    filtro.get_by_role("button", name="Salvar alterações").click()
    expect(filtro.locator(".avisos")).to_contain_text("Filtros salvos. Entraram 0 questões e saíram 4.")
    expect(filtro.get_by_text("Banca: Banca Fictícia")).to_be_visible()
    with no_ar.banco() as con:
        assert len(cadernos.codigos_do_caderno(con, caderno)) == 6
    # Copiar leva os filtros para um caderno novo, sem mexer neste.
    filtro.get_by_role("link", name="Copiar os filtros para um caderno novo").click()
    expect(filtro.get_by_role("heading", name="Filtro de questões")).to_be_visible()
    total(filtro, "6 questões encontradas")
    expect(filtro.get_by_role("button", name="Gerar caderno")).to_be_enabled()
