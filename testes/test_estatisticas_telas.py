"""Telas das estatísticas, do painel, da revisão e das preferências de estudo (etapa 5). Questões inventadas."""

import pytest
from playwright.sync_api import expect

from programa.regras import arvore, cadernos, estatisticas, favoritas, preferencias, resolucao, revisao
from testes import fabrica
from testes.conftest import abrir_tela


def certa(con, codigo):
    return con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]


def errada(con, codigo):
    return next(letra for letra in "ABCDE" if letra != certa(con, codigo))


def responder(con, codigo, acerto=True, caderno=None):
    return resolucao.responder(con, codigo, certa(con, codigo) if acerto else errada(con, codigo), caderno=caderno)


def duas_materias(con):
    """Duas matérias com 4 questões cada. Devolve os nós e os códigos de cada uma."""
    arvore.colar(con, "Língua Inventada\n  Crase fictícia\nMatemática das nuvens")
    nos = {nome: i for i, nome in con.execute("SELECT id, nome FROM no")}
    _, lingua = fabrica.prova(con, 4, no=nos["Crase fictícia"], nome="Prova de língua")
    _, nuvens = fabrica.prova(con, 4, no=nos["Matemática das nuvens"], nome="Prova de nuvens", banca="Banca Imaginária")
    return nos, lingua, nuvens


def total(tela, nome):
    return tela.locator(f"[data-totais] dd[data-total='{nome}']")


ACOES = ("Usar como filtro", "Criar caderno com todas", "Criar caderno com as erradas", "Exportar para planilha")


# Estatísticas


@pytest.mark.criterio("estatisticas.md", 1)
def test_desempenho_abre_em_7_dias_com_as_respostas_de_hoje(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, nuvens = duas_materias(con)
        for c in lingua[:3]:
            responder(con, c)
        responder(con, nuvens[0], acerto=False)
    tela.ir("estatisticas/desempenho")
    expect(tela.get_by_label("Período")).to_have_value("7")
    expect(total(tela, "Resolvidas")).to_have_text("4")
    expect(total(tela, "Acertos")).to_have_text("3")
    expect(total(tela, "Erros")).to_have_text("1")
    expect(tela.locator("[data-geral]")).to_have_text("75%")


@pytest.mark.criterio("estatisticas.md", 7)
def test_sem_linha_marcada_as_acoes_ficam_desligadas(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, _ = duas_materias(con)
        responder(con, lingua[0])
        responder(con, lingua[1], acerto=False)
    tela.ir("estatisticas/desempenho")
    tela.get_by_role("checkbox", name="Marcar Língua Inventada").wait_for()
    for nome in ACOES:
        expect(tela.get_by_role("button", name=nome)).to_be_disabled()
    tela.get_by_role("checkbox", name="Marcar Língua Inventada").check()
    for nome in ACOES:
        expect(tela.get_by_role("button", name=nome)).to_be_enabled()


@pytest.mark.criterio("estatisticas.md", 8)
def test_materia_marcada_soma_3_resolvidas_2_acertos_1_erro(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, nuvens = duas_materias(con)
        responder(con, lingua[0])
        responder(con, lingua[1])
        responder(con, lingua[2], acerto=False)
        responder(con, nuvens[0])
    tela.ir("estatisticas/desempenho")
    tela.get_by_role("checkbox", name="Marcar Língua Inventada").check()
    expect(tela.locator("[data-somas]")).to_have_text("Marcadas: 3 resolvidas, 2 acertos, 1 erro.")


@pytest.mark.criterio("estatisticas.md", 13)
def test_pasta_sem_respostas_mostra_nenhum_resultado(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, _ = duas_materias(con)
        pasta = cadernos.criar_pasta(con, "Pasta vazia")
        cadernos.de_codigos(con, "Caderno parado", lingua[:2], pasta)
        responder(con, lingua[0])  # fora de cadernos
    tela.ir("estatisticas/desempenho")
    expect(total(tela, "Resolvidas")).to_have_text("1")
    tela.locator("summary", has_text="Pasta:").click()
    tela.get_by_role("button", name="Desmarcar todas").click()
    tela.get_by_role("checkbox", name="Pasta vazia", exact=True).check()
    tela.get_by_role("button", name="Filtrar").click()
    expect(tela.locator("[data-sem-resultado]")).to_contain_text("Nenhuma resposta com estes filtros")
    for nome in ACOES:
        expect(tela.get_by_role("button", name=nome)).to_be_disabled()


@pytest.mark.criterio("estatisticas.md", 14)
def test_usar_como_filtro_abre_o_filtro_so_com_a_materia(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, nuvens = duas_materias(con)
        responder(con, lingua[0])
        responder(con, nuvens[0])
    tela.ir("estatisticas/desempenho")
    tela.get_by_role("checkbox", name="Marcar Matemática das nuvens").check()
    tela.get_by_role("button", name="Usar como filtro").click()
    tela.get_by_role("dialog", name="Usar como filtro").get_by_role("button", name="Abrir o filtro").click()
    tela.wait_for_url("**#/filtro**")
    expect(tela.locator(".total-do-filtro")).to_have_text("4 questões encontradas")
    expect(tela.locator(".ativos > li")).to_have_count(1)
    expect(tela.locator(".ativos > li").first).to_contain_text("Matemática das nuvens")


def test_evolucao_e_atividades_mostram_os_numeros_em_tabela(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, nuvens = duas_materias(con)
        responder(con, lingua[0])
        responder(con, nuvens[0], acerto=False)
        responder(con, nuvens[1])
    tela.ir("estatisticas/evolucao")
    tela.get_by_text("Ver os números em tabela").click()
    expect(tela.locator(".tabela-equivalente tbody tr")).to_have_count(7)  # 7 dias, com os dias sem estudo
    tela.get_by_role("link", name="Atividades").click()
    expect(tela.locator(".barras-deitadas li")).to_have_count(2)
    expect(tela.locator(".barras-deitadas")).to_contain_text("Matemática das nuvens")


def test_dificuldade_sem_respostas_fica_desligada_e_explicada(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, _ = duas_materias(con)
        responder(con, lingua[0])
        responder(con, lingua[1], acerto=False)
    tela.ir("estatisticas/desempenho")
    tela.locator("summary", has_text="Dificuldade:").click()
    painel = tela.locator("details[open] .painel-da-escolha")
    expect(painel.locator("[data-sem-faixa]")).to_contain_text("Nenhuma questão respondida tem faixa de dificuldade")
    expect(painel.get_by_role("checkbox", name="Fácil 0 respostas", exact=True)).to_be_disabled()
    expect(painel.get_by_role("checkbox", name="Sem dificuldade 2 respostas", exact=True)).to_be_enabled()


# Painel


@pytest.mark.criterio("painel.md", 1)
def test_atalho_aparece_no_painel_e_pode_sair(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, _ = duas_materias(con)
        caderno = cadernos.de_codigos(con, "Caderno com atalho", lingua, None)
        cadernos.ligar_atalho(con, caderno)
    tela.ir("inicio")
    tela.get_by_role("button", name="Atalhos").click()
    item = tela.locator("[data-caderno='Caderno com atalho']")
    expect(item.get_by_role("link", name="Caderno com atalho")).to_be_visible()
    item.get_by_role("button", name="Remover o atalho de Caderno com atalho").click()
    expect(item).to_have_count(0)
    expect(tela.locator("[data-incentivo]")).to_be_visible()
    with no_ar.banco() as con:
        assert con.execute("SELECT atalho FROM caderno WHERE id = ?", (caderno,)).fetchone()[0] == 0


@pytest.mark.criterio("painel.md", 2)
def test_sem_atalhos_o_painel_incentiva_a_criar_um_caderno(tela, no_ar):
    with no_ar.banco() as con:
        duas_materias(con)
    tela.ir("inicio")
    tela.get_by_role("button", name="Atalhos").click()
    expect(tela.locator("[data-incentivo]")).to_contain_text("crie um caderno novo pelo filtro")
    expect(tela.get_by_role("link", name="Criar caderno")).to_be_visible()


@pytest.mark.criterio("painel.md", 3)
@pytest.mark.criterio("painel.md", 4)
def test_dia_com_5_acertos_sem_marca_e_com_resumo(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, nuvens = duas_materias(con)
        for c in lingua + nuvens[:1]:
            responder(con, c)
        responder(con, nuvens[1], acerto=False)
        hoje = estatisticas.hoje().isoformat()
    tela.ir("inicio")
    dia = tela.locator(f"[data-dia='{hoje}']")
    dia.wait_for()
    expect(dia).not_to_have_class("cumprida")
    assert "5 acertos" in dia.get_attribute("aria-label")
    assert "meta cumprida" not in dia.get_attribute("aria-label")
    dia.click()
    resumo = tela.locator(f"[data-resumo-do-dia='{hoje}']")
    expect(resumo.locator("dd[data-total=Respostas]")).to_have_text("6")
    expect(resumo.locator("dd[data-total=Acertos]")).to_have_text("5")
    expect(resumo.locator("dd[data-total=Erros]")).to_have_text("1")
    expect(resumo).to_contain_text("Meta de 10 acertos não cumprida.")
    expect(resumo.locator("tbody tr")).to_have_count(2)
    expect(resumo.locator("tbody")).to_contain_text("Língua Inventada")
    expect(resumo.locator("tbody")).to_contain_text("Matemática das nuvens")


def test_dia_tambem_se_escolhe_pelo_campo_de_data(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, _ = duas_materias(con)
        responder(con, lingua[0])
        hoje = estatisticas.hoje().isoformat()
    tela.ir("inicio")
    tela.get_by_label("Ver o resumo de um dia").fill(hoje)
    tela.get_by_role("button", name="Ver o dia").click()
    expect(tela.locator(f"[data-resumo-do-dia='{hoje}'] dd[data-total=Acertos]")).to_have_text("1")


@pytest.mark.criterio("painel.md", 5)
def test_bloco_de_7_dias_recolhido_ao_abrir_tem_os_numeros_do_desempenho(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, nuvens = duas_materias(con)
        for c in lingua[:3]:
            responder(con, c)
        responder(con, nuvens[0], acerto=False)
        responder(con, nuvens[1], acerto=False)
        preferencias.guardar(con, {"painel.recolhidos": ["desempenho"]})
    tela.ir("estatisticas/desempenho")
    esperado = {nome: total(tela, nome).inner_text() for nome in ("Resolvidas", "Acertos", "Erros")}
    esperado["Acerto"] = tela.locator("[data-geral]").inner_text()
    tela.ir("inicio")
    bloco = tela.locator("[data-bloco=desempenho]")
    titulo = bloco.get_by_role("button", name="Últimos 7 dias")
    expect(titulo).to_have_attribute("aria-expanded", "false")
    expect(bloco.locator("[data-sete-dias]")).to_have_count(0)
    titulo.click()
    expect(titulo).to_have_attribute("aria-expanded", "true")
    numeros = bloco.locator("[data-sete-dias]")
    expect(numeros.locator("dd[data-total=Respostas]")).to_have_text(esperado["Resolvidas"])
    expect(numeros.locator("dd[data-total=Acertos]")).to_have_text(esperado["Acertos"])
    expect(numeros.locator("dd[data-total=Erros]")).to_have_text(esperado["Erros"])
    expect(numeros.locator("dd[data-total=Acerto]")).to_have_text(esperado["Acerto"])
    tela.wait_for_timeout(300)
    with no_ar.banco() as con:
        assert preferencias.ler(con, "painel.recolhidos") == []


def test_painel_vazio_mostra_os_tres_passos(tela, no_ar):
    tela.ir("inicio")
    passos = tela.locator("[data-passos] ol > li")
    expect(passos).to_have_count(3)
    expect(passos.nth(0)).to_contain_text("Importar uma prova")
    expect(passos.nth(1)).to_contain_text("Classificar por matéria e assunto")
    expect(passos.nth(2)).to_contain_text("Criar o primeiro caderno")


# Revisão


def favoritas_do_grupo(no_ar, quantas=2, anotar=True):
    with no_ar.banco() as con:
        _, lingua, _ = duas_materias(con)
        grupo = favoritas.criar_grupo(con, "Grupo novo")
        for c in lingua[:quantas]:
            favoritas.favoritar(con, c, grupo)
        if anotar:
            resolucao.guardar_anotacao(con, lingua[0], "Lembrar do macete inventado para a crase de mentira.")
    return lingua


@pytest.mark.criterio("revisao.md", 1)
@pytest.mark.criterio("revisao.md", 2)
def test_grupo_novo_mostra_questao_anotacao_e_comeco_do_texto(tela, no_ar):
    lingua = favoritas_do_grupo(no_ar, quantas=1)
    tela.ir("revisao")
    tela.get_by_role("checkbox", name="Erradas pendentes (0)").uncheck()
    tela.get_by_role("checkbox", name="Favoritas (1)").check()
    grupo = tela.locator(".grupos-da-revisao li").filter(has_text="Grupo novo")
    expect(grupo).to_contain_text("1 questão · 1 anotação")
    linha = tela.locator(f"tr[data-codigo='{lingua[0]}']")
    expect(linha).to_contain_text("Favorita: Grupo novo")
    expect(linha.locator(".anotacao-da-lista")).to_contain_text("Lembrar do macete inventado")


@pytest.mark.criterio("revisao.md", 3)
@pytest.mark.criterio("revisao.md", 4)
def test_modo_uma_por_vez_mostra_a_questao_inteira_sem_resposta(tela, no_ar):
    lingua = favoritas_do_grupo(no_ar, anotar=False)
    with no_ar.banco() as con:
        caderno = cadernos.de_codigos(con, "Caderno antigo", lingua[:2], None)
        responder(con, lingua[0], caderno=caderno)  # já respondida num caderno
    tela.ir("revisao")
    tela.get_by_role("checkbox", name="Erradas pendentes (0)").uncheck()
    tela.get_by_role("checkbox", name="Favoritas (2)").check()
    expect(tela.locator("[data-total]")).to_have_text("2 questões")
    tela.get_by_role("radio", name="Uma questão por vez").check()
    expect(tela.locator(".barra-da-previa .posicao")).to_have_text("Questão 1 de 2")
    expect(tela.locator(".alternativa-resolver")).to_have_count(5)
    expect(tela.locator("[data-resultado]")).to_have_count(0)  # sem resposta, mesmo respondida no caderno
    tela.locator(".alternativa-resolver").nth(0).click()
    tela.get_by_role("button", name="Responder", exact=True).click()
    expect(tela.locator("[data-resultado]")).to_be_visible()
    with no_ar.banco() as con:
        origens = [r[0] for r in con.execute("SELECT origem FROM resposta ORDER BY id")]
    assert origens == ["caderno", "previa"]


@pytest.mark.criterio("revisao.md", 5)
def test_criar_caderno_sem_questao_marcada_deixa_o_botao_desligado(tela, no_ar):
    favoritas_do_grupo(no_ar)
    tela.ir("revisao")
    tela.get_by_role("checkbox", name="Favoritas (2)").check()
    tela.get_by_role("button", name="Criar caderno").click()
    caixa = tela.get_by_role("dialog", name="Criar caderno com a revisão")
    expect(caixa.get_by_role("button", name="Criar e abrir")).to_be_enabled()  # a lista inteira
    caixa.get_by_role("radio", name="Só as marcadas (0)").check()
    expect(caixa.get_by_role("button", name="Criar e abrir")).to_be_disabled()
    expect(caixa.locator("[data-resumo]")).to_contain_text("Nenhuma questão marcada")
    caixa.get_by_role("button", name="Cancelar").click()


def test_caderno_da_revisao_com_as_marcadas(tela, no_ar):
    lingua = favoritas_do_grupo(no_ar, quantas=3, anotar=False)
    tela.ir("revisao")
    tela.get_by_role("checkbox", name="Favoritas (3)").check()
    tela.get_by_role("checkbox", name=f"Marcar a questão {lingua[1]}").check()
    expect(tela.locator("[data-marcadas]")).to_contain_text("1 marcada")
    tela.get_by_role("button", name="Criar caderno").click()
    caixa = tela.get_by_role("dialog", name="Criar caderno com a revisão")
    expect(caixa.get_by_role("radio", name="Só as marcadas (1)")).to_be_checked()
    caixa.get_by_label("Nome do caderno").fill("Revisão marcada")
    caixa.get_by_role("button", name="Criar e abrir").click()
    tela.wait_for_url("**#/caderno/**")
    with no_ar.banco() as con:
        itens = con.execute("SELECT ci.questao, ci.resposta FROM caderno_item ci JOIN caderno c ON c.id = ci.caderno WHERE c.nome = 'Revisão marcada'").fetchall()
    assert [tuple(i) for i in itens] == [(lingua[1], None)]


@pytest.mark.criterio("revisao-unica.md", 7)
def test_nada_a_rever_desliga_as_acoes_e_explica(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, _ = duas_materias(con)
        responder(con, lingua[0])
    tela.ir("revisao")
    expect(tela.locator("[data-nada]")).to_contain_text("Nada a rever por enquanto")
    expect(tela.get_by_role("button", name="Revisar agora")).to_be_disabled()
    expect(tela.get_by_role("button", name="Criar caderno")).to_be_disabled()
    expect(tela.get_by_text("Não há nada para rever, então não dá para começar uma sessão nem criar caderno.")).to_be_visible()


def test_filtro_sem_resultado_oferece_limpar(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, _ = duas_materias(con)
        responder(con, lingua[0], acerto=False)
    tela.ir("revisao")
    expect(tela.locator("[data-total]")).to_have_text("1 questão")
    tela.get_by_label("Mínimo de erros").fill("3")
    tela.get_by_label("Mínimo de erros").press("Enter")
    tela.get_by_label("Mínimo de erros").blur()
    expect(tela.locator("[data-sem-resultado]")).to_contain_text("Sem os filtros, são 1 questão.")
    tela.locator("[data-sem-resultado]").get_by_role("button", name="Limpar filtros").click()
    expect(tela.locator("[data-total]")).to_have_text("1 questão")


@pytest.mark.criterio("revisao-unica.md", 4)
def test_sessao_pela_tela_acerta_e_oferece_repetir_a_errada(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, _ = duas_materias(con)
        for c in lingua[:2]:
            responder(con, c, acerto=False)
        gabarito = {c: certa(con, c) for c in lingua[:2]}
        erro = {c: errada(con, c) for c in lingua[:2]}
    tela.ir("revisao")
    tela.get_by_role("button", name="Revisar agora").click()
    tela.wait_for_url("**#/revisao/sessao")
    progresso = tela.locator("[data-progresso]")
    expect(progresso).to_have_text("0 respondidas de 2 · 0 acertos · 0 saíram das pendentes")
    for vez in range(2):
        tela.locator(".alternativa-resolver").first.wait_for()
        texto = tela.locator("main").inner_text()
        atual = next(c for c in lingua[:2] if f"Código {c}." in texto)
        letra = gabarito[atual] if vez == 0 else erro[atual]
        tela.locator(f".alternativa-resolver[data-letra='{letra}']").click()
        tela.get_by_role("button", name="Responder", exact=True).click()
        expect(tela.locator("[data-resultado]")).to_be_visible()
        if vez == 0:
            expect(progresso).to_have_text("1 respondida de 2 · 1 acerto · 1 saiu das pendentes")
            tela.get_by_role("button", name="Próxima questão da prévia").click()
    tela.get_by_role("button", name="Terminar a sessão").click()
    resumo = tela.locator("[data-resumo-da-sessao]")
    expect(resumo).to_contain_text("Continuam pendentes")
    tela.get_by_role("button", name="Repetir as 1 que errei de novo").click()
    expect(tela.locator(".barra-da-previa .posicao")).to_have_text("Questão 1 de 1")


@pytest.mark.criterio("revisao-unica.md", 6)
def test_sessao_na_questao_4_reabre_na_questao_4(chrome, no_ar):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 10)
        for c in codigos:
            responder(con, c, acerto=False)
        revisao.iniciar(con, codigos)
        revisao.ir(con, 3)
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("revisao")
        expect(tela.locator("[data-sessao]")).to_contain_text("questão 4 de 10")
        tela.get_by_role("link", name="Retomar a sessão").click()
        expect(tela.locator(".barra-da-previa .posicao")).to_have_text("Questão 4 de 10")
        tela.get_by_role("button", name="Próxima questão da prévia").click()
        expect(tela.locator(".barra-da-previa .posicao")).to_have_text("Questão 5 de 10")
        tela.wait_for_timeout(300)
    # Outro navegador, do zero: a posição vem dos dados, não da tela.
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("revisao/sessao")
        expect(tela.locator(".barra-da-previa .posicao")).to_have_text("Questão 5 de 10")


# Preferências de estudo


@pytest.mark.criterio("conta.md", 6)
def test_placar_desligado_nas_preferencias_some_do_caderno(tela, no_ar):
    with no_ar.banco() as con:
        _, lingua, _ = duas_materias(con)
        caderno = cadernos.de_codigos(con, "Caderno sem placar", lingua, None)
    tela.ir("preferencias")
    tela.locator("[data-preferencia='ocultar.placar']").get_by_role("radio", name="Não").check()
    tela.wait_for_timeout(300)
    with no_ar.banco() as con:
        assert preferencias.ler(con, "ocultar.placar") is True
    tela.ir(f"caderno/{caderno}")
    tela.locator(".alternativa-resolver").first.click()
    tela.get_by_role("button", name="Responder", exact=True).click()
    expect(tela.locator("[data-resultado]")).to_be_visible()
    expect(tela.locator("[data-placar]")).to_have_count(0)
    expect(tela.locator("[data-ocultavel=placar]")).to_contain_text("Placar oculto")


def test_meta_diaria_pelas_preferencias(tela, no_ar):
    tela.ir("preferencias")
    meta = tela.get_by_label("Meta diária de acertos")
    expect(meta).to_have_value("10")
    meta.fill("250")
    tela.get_by_role("button", name="Salvar a meta").click()
    expect(tela.get_by_text("A meta diária vai de 1 a 200 acertos.")).to_be_visible()
    tela.keyboard.press("Escape")
    meta.fill("12")
    tela.get_by_role("button", name="Salvar a meta").click()
    expect(tela.get_by_text("Meta diária: 12 acertos.", exact=False)).to_be_visible()
    with no_ar.banco() as con:
        assert estatisticas.meta(con) == 12


@pytest.mark.parametrize("animacao", [True, False])
def test_comemoracao_da_meta_so_com_a_animacao_ligada(tela, no_ar, animacao):
    with no_ar.banco() as con:
        _, codigos = fabrica.prova(con, 3)
        estatisticas.mudar_meta(con, 2)
        preferencias.guardar(con, {"sequencia.animacao": animacao})
        responder(con, codigos[0])
        letra = certa(con, codigos[1])
    tela.ir(f"resolver/{codigos[1]}")
    tela.locator(f".alternativa-resolver[data-letra='{letra}']").click()
    tela.get_by_role("button", name="Responder", exact=True).click()
    expect(tela.locator("[data-resultado=certa]")).to_be_visible()
    if animacao:
        expect(tela.locator("[data-comemoracao]")).to_contain_text("Meta do dia cumprida: 2 acertos.")
    else:
        tela.wait_for_timeout(500)
        expect(tela.locator("[data-comemoracao]")).to_have_count(0)
