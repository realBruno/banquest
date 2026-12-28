"""Matérias e assuntos: critérios 3 a 8 de classificar.md e as regras da árvore."""

import pytest
from playwright.sync_api import expect

from programa.regras import arvore, respostas
from programa.regras.erros import ErroDeUso
from testes import fabrica

COLAGEM = """Direito Inventado
    Atos de fantasia
        Anulação
        Revogação
    Contratos imaginários
        Formação
        Execução
Matemática das Nuvens
    Contagem
        Nuvens altas
        Nuvens baixas
    Medidas"""

NIVEIS = [0, 1, 2, 2, 1, 2, 2, 0, 1, 2, 2, 1]


def nomes(con):
    """Árvore como lista de (nível, nome), na ordem da tela."""
    nos = arvore.ler(con)
    saida = []

    def descer(pai, nivel):
        for n in sorted((n for n in nos if n["pai"] == pai), key=lambda n: n["ordem"]):
            saida.append((nivel, n["nome"]))
            descer(n["id"], nivel + 1)

    descer(None, 0)
    return saida


def achar(con, nome):
    return con.execute("SELECT id FROM no WHERE nome = ?", (nome,)).fetchone()[0]


def total(con, nome):
    return next(n["total"] for n in arvore.ler(con) if n["nome"] == nome)


@pytest.mark.criterio("classificar.md", 3)
@pytest.mark.parametrize("forma", ["espacos", "tabulacao", "numeracao", "dois_espacos"])
def test_colar_cria_os_niveis_certos(con, forma):
    linhas = [linha.strip() for linha in COLAGEM.split("\n")]
    if forma == "numeracao":
        contagem, prontas = [0, 0, 0], []
        for nivel, nome in zip(NIVEIS, linhas):
            contagem[nivel] += 1
            contagem[nivel + 1 :] = [0] * (2 - nivel)
            prontas.append(f"{'.'.join(map(str, contagem[: nivel + 1]))} {nome}")
    else:
        recuo = {"espacos": "    ", "tabulacao": "\t", "dois_espacos": "  "}[forma]
        prontas = [recuo * nivel + nome for nivel, nome in zip(NIVEIS, linhas)]
    texto = "\n".join(prontas)
    assert arvore.previa_da_colagem(con, texto)["novos"] == 12
    assert nomes(con) == []
    contas, _ = arvore.colar(con, texto)
    assert contas == {"criados": 12, "aproveitados": 0}
    assert nomes(con) == list(zip(NIVEIS, linhas))


@pytest.mark.criterio("classificar.md", 4)
def test_colar_de_novo_nao_duplica(con):
    arvore.colar(con, COLAGEM)
    antes = nomes(con)
    previa = arvore.previa_da_colagem(con, COLAGEM.upper().replace("Ç", "c"))
    assert (previa["novos"], previa["aproveitados"]) == (0, 12)
    contas, _ = arvore.colar(con, COLAGEM.upper())
    assert contas == {"criados": 0, "aproveitados": 12}
    assert nomes(con) == antes


def test_colar_no_formato_de_edital(con):
    """Matéria em linha sem número e assuntos numerados."""
    arvore.colar(
        con, "LÍNGUA INVENTADA:\n1 Leitura de mapas.\n1.1 Legenda;\n2. Escrita\nFÍSICA DE PAPEL\n1) Dobras\n1.1.1 – Vincos"
    )
    assert nomes(con) == [
        (0, "LÍNGUA INVENTADA:"), (1, "Leitura de mapas."), (2, "Legenda;"), (1, "Escrita"),
        (0, "FÍSICA DE PAPEL"), (1, "Dobras"), (2, "Vincos"),
    ]  # fmt: skip


def test_colar_com_marcadores_e_numero_que_faz_parte_do_nome(con):
    arvore.colar(con, "Leis\n  - Lei 8.000 inventada\n  - 2ª fase\n\n  • Lei 9.000 inventada")
    assert nomes(con) == [(0, "Leis"), (1, "Lei 8.000 inventada"), (1, "2ª fase"), (1, "Lei 9.000 inventada")]


def test_numero_simples_com_recuo(con):
    arvore.colar(con, "1. Alfa\n   1. Beta\n   2. Gama\n2. Delta")
    assert nomes(con) == [(0, "Alfa"), (1, "Beta"), (1, "Gama"), (0, "Delta")]


@pytest.mark.criterio("classificar.md", 5)
def test_unir_soma_questoes(con):
    materia, _ = arvore.criar(con, "Direito")
    primeiro, _ = arvore.criar(con, "Atos", materia)
    segundo, _ = arvore.criar(con, "Ato administrativo", materia)
    fabrica.prova(con, 10, no=primeiro)
    fabrica.prova(con, 15, no=segundo, nome="Outra prova")
    arvore.unir(con, primeiro, segundo)
    assert nomes(con) == [(0, "Direito"), (1, "Ato administrativo")]
    assert total(con, "Ato administrativo") == 25 and total(con, "Direito") == 25


def test_unir_junta_filhos_de_mesmo_nome_e_notas(con):
    arvore.colar(con, "A\n  Comum\n    Fundo\n  Só de A\nB\n  Comum")
    a, b = achar(con, "A"), achar(con, "B")
    arvore.guardar_nota(con, a, "nota de A")
    arvore.guardar_nota(con, b, "nota de B")
    arvore.unir(con, a, b)
    assert nomes(con) == [(0, "B"), (1, "Comum"), (2, "Fundo"), (1, "Só de A")]
    assert arvore.pagina(con, b)["nota"] == "nota de B\n\nnota de A"


def test_unir_ao_pai_com_filho_de_mesmo_nome(con):
    arvore.colar(con, "Controle\n  Controle externo\n    Controle externo\n    Tribunal")
    externo = con.execute("SELECT id FROM no WHERE pai = ?", (achar(con, "Controle"),)).fetchone()[0]
    arvore.unir(con, externo, achar(con, "Controle"))
    assert nomes(con) == [(0, "Controle"), (1, "Controle externo"), (1, "Tribunal")]


@pytest.mark.criterio("classificar.md", 6)
def test_excluir_devolve_a_fila_com_as_respostas(con):
    materia, _ = arvore.criar(con, "Direito")
    assunto, _ = arvore.criar(con, "Atos", materia)
    _, codigos = fabrica.prova(con, 8, no=assunto)
    for c in codigos:
        respostas.registrar(con, c, "A")
    assert arvore.impacto(con, assunto)["questoes"] == 8
    arvore.excluir(con, assunto)
    assert con.execute("SELECT count(*) FROM questao WHERE no IS NULL").fetchone()[0] == 8
    assert sum(respostas.totais(con).values()) == 8


@pytest.mark.criterio("classificar.md", 7)
def test_mover_leva_as_respostas_antigas(con):
    """A conta por matéria usa a árvore atual (as estatísticas: test_estatisticas.py)."""
    arvore.colar(con, "Direito\n  Atos\nContabilidade")
    atos, contabilidade = achar(con, "Atos"), achar(con, "Contabilidade")
    _, codigos = fabrica.prova(con, 5, no=atos)
    for c in codigos:
        respostas.registrar(con, c, "A")
    arvore.mover(con, atos, contabilidade)
    dentro = arvore.ramo(con, contabilidade)
    na_nova = con.execute(
        f"SELECT count(*) FROM resposta r JOIN questao q ON q.codigo = r.questao WHERE q.no IN ({','.join('?' * len(dentro))})",
        dentro,
    ).fetchone()[0]
    assert na_nova == 5
    assert (total(con, "Contabilidade"), total(con, "Direito")) == (5, 0)


@pytest.mark.criterio("classificar.md", 8)
def test_nao_move_para_dentro_de_si(con):
    arvore.colar(con, COLAGEM)
    antes = nomes(con)
    for destino in ("Anulação", "Atos de fantasia", "Direito Inventado"):
        with pytest.raises(ErroDeUso, match="dentro dele"):
            arvore.mover(con, achar(con, "Direito Inventado"), achar(con, destino))
    assert nomes(con) == antes


def test_nome_nao_se_repete_no_mesmo_nivel(con):
    direito, _ = arvore.criar(con, "Direito")
    outra, _ = arvore.criar(con, "Outra")
    arvore.criar(con, "Atos", direito)
    solto, _ = arvore.criar(con, "Atos")
    for acao in (
        lambda: arvore.criar(con, "  DIREITO "),
        lambda: arvore.renomear(con, outra, "direíto"),
        lambda: arvore.mover(con, solto, direito),
    ):
        with pytest.raises(ErroDeUso, match="Já existe"):
            acao()


def test_total_soma_os_filhos_sem_repetir(con):
    arvore.colar(con, COLAGEM)
    fabrica.prova(con, 4, no=achar(con, "Anulação"))
    fabrica.prova(con, 3, no=achar(con, "Atos de fantasia"), nome="Segunda")
    fabrica.prova(con, 2, no=achar(con, "Direito Inventado"), nome="Terceira")
    assert [total(con, n) for n in ("Anulação", "Atos de fantasia", "Direito Inventado")] == [4, 7, 9]


def test_tudo_pode_ser_desfeito(con):
    arvore.colar(con, COLAGEM)
    atos = achar(con, "Atos de fantasia")
    _, codigos = fabrica.prova(con, 6, no=atos)
    arvore.guardar_nota(con, atos, "minha nota")
    arvore.criar(con, "Anulação", achar(con, "Contratos imaginários"))
    foto = lambda: (  # noqa: E731
        sorted((n["id"], n["pai"], n["nome"], n["ordem"], n["total"]) for n in arvore.ler(con)),
        con.execute("SELECT nota FROM no WHERE id = ?", (atos,)).fetchone(),
        [tuple(r) for r in con.execute("SELECT codigo, no FROM questao")],
    )
    antes = foto()
    antes = (antes[0], antes[1] and antes[1][0], antes[2])
    acoes = [
        lambda: arvore.criar(con, "Nova")[1],
        lambda: arvore.renomear(con, atos, "Outro nome"),
        lambda: arvore.mover(con, atos, None),
        lambda: arvore.reordenar(con, atos, -1 if arvore.obter(con, atos)["pai"] is None else 1),
        lambda: arvore.unir(con, atos, achar(con, "Contratos imaginários")),
        lambda: arvore.excluir(con, achar(con, "Direito Inventado")),
        lambda: arvore.colar(con, "Direito Inventado\n  Mais um\nOutra matéria")[1],
    ]
    for acao in acoes:
        arvore.desfazer(con, acao())
        depois = foto()
        assert (depois[0], depois[1] and depois[1][0], depois[2]) == antes
    # em sequência, desfazendo do fim para o começo
    registros = [a() for a in acoes[:5]]
    for r in reversed(registros):
        arvore.desfazer(con, r)
    depois = foto()
    assert (depois[0], depois[1] and depois[1][0], depois[2]) == antes


def test_desfazer_mantem_classificacao_mais_nova(con):
    a, _ = arvore.criar(con, "A")
    b, _ = arvore.criar(con, "B")
    c, _ = arvore.criar(con, "C")
    _, codigos = fabrica.prova(con, 2, no=a)
    registro = arvore.unir(con, a, b)
    con.execute("UPDATE questao SET no = ? WHERE codigo = ?", (c, codigos[0]))
    arvore.desfazer(con, registro)
    assert [r[0] for r in con.execute("SELECT no FROM questao ORDER BY codigo")] == [c, a]


# Telas


def nivel(tela, nome):
    return tela.get_by_role("treeitem", name=nome).get_attribute("aria-level")


def test_arvore_vazia_oferece_dois_caminhos(tela):
    tela.ir("arvore")
    tela.get_by_role("button", name="Criar a primeira matéria").click()
    tela.get_by_label("Nome").fill("Direito Inventado")
    tela.keyboard.press("Enter")
    tela.get_by_role("treeitem", name="Direito Inventado, 0 questões").wait_for()


def test_colar_pela_tela_mostra_a_previa(tela, no_ar):
    tela.ir("arvore")
    tela.get_by_role("button", name="Colar uma árvore").click()
    tela.get_by_label("Texto").fill(COLAGEM)
    tela.get_by_text("12 matérias e assuntos novos").wait_for()
    assert [int(n) for n in tela.locator(".previa li").evaluate_all("l => l.map(e => e.dataset.nivel)")] == NIVEIS
    tela.get_by_role("button", name="Criar", exact=True).click()
    tela.get_by_text("12 matérias e assuntos criados").wait_for()
    with no_ar.banco() as con:
        assert len(nomes(con)) == 12


def test_arvore_so_com_o_teclado(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, COLAGEM)
    tela.ir("arvore")
    tela.get_by_role("treeitem").first.focus()
    tecla = tela.keyboard.press
    tecla("ArrowRight"), tecla("ArrowDown")
    foco = "document.activeElement.getAttribute('aria-label')"
    assert tela.evaluate(foco).startswith("Atos de fantasia")
    # mover para outra matéria, buscando sem acento
    tecla("m")
    tela.get_by_role("dialog").wait_for()
    tela.keyboard.type("matematica")
    tecla("Enter")
    tela.get_by_role("dialog").wait_for(state="detached")
    assert tela.evaluate(foco).startswith("Atos de fantasia") and nivel(tela, "Atos de fantasia") == "2"
    with no_ar.banco() as con:
        assert arvore.caminho(con, achar(con, "Atos de fantasia"))[0] == "Matemática das Nuvens"
    # subir na ordem, renomear e desfazer tudo
    tecla("Alt+ArrowUp")
    tela.get_by_role("button", name="Descer").wait_for()
    tecla("F2")
    tela.keyboard.type("Atos renomeados")
    tecla("Enter")
    tela.get_by_role("treeitem", name="Atos renomeados").wait_for()
    for _ in range(3):
        tecla("Control+z")
        tela.wait_for_timeout(150)
    with no_ar.banco() as con:
        assert nomes(con) == list(zip(NIVEIS, [linha.strip() for linha in COLAGEM.split("\n")]))


def test_mover_para_um_filho_nao_e_oferecido(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, COLAGEM)
    tela.ir("arvore")
    tela.get_by_role("treeitem", name="Direito Inventado").click()
    tela.get_by_role("button", name="Mover").click()
    tela.get_by_role("dialog").get_by_role("combobox").fill("anulacao")
    opcao = tela.get_by_role("dialog").get_by_role("treeitem", name="Anulação")
    assert opcao.get_attribute("aria-disabled") == "true"


def test_busca_sem_acento_mostra_os_niveis_acima(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, COLAGEM)
    tela.ir("arvore")
    tela.get_by_label("Buscar matéria ou assunto").fill("REVOGACAO")
    assert "Direito Inventado › Atos de fantasia" in tela.get_by_role("treeitem", name="Revogação").inner_text()
    tela.get_by_label("Buscar matéria ou assunto").fill("dirigíveis")
    tela.get_by_role("button", name="Criar “dirigíveis”").click()
    tela.keyboard.press("Enter")
    tela.get_by_role("treeitem", name="dirigíveis").wait_for()


def test_a_busca_deixa_digitar_a_palavra_inteira(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, COLAGEM)
    tela.ir("arvore")
    busca = tela.get_by_label("Buscar matéria ou assunto")
    busca.click()
    tela.keyboard.type("revogação", delay=30)  # letra por letra, sem clicar de novo no campo
    expect(busca).to_have_value("revogação")
    expect(busca).to_be_focused()
    expect(tela.get_by_role("treeitem")).to_have_count(1)
    tela.keyboard.press("ArrowDown")
    expect(tela.get_by_role("treeitem", name="Revogação")).to_be_focused()


def test_unir_pela_tela_pede_confirmacao_com_totais(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, "Direito\n  Atos\n  Ato administrativo")
        fabrica.prova(con, 10, no=achar(con, "Atos"))
        fabrica.prova(con, 15, no=achar(con, "Ato administrativo"), nome="Outra")
    tela.ir("arvore")
    tela.get_by_role("treeitem", name="Direito").press("ArrowRight")
    tela.get_by_role("treeitem", name="Atos, 10").click()
    tela.get_by_role("button", name="Unir a outro").click()
    tela.get_by_role("dialog").get_by_role("combobox").fill("ato adm")
    tela.keyboard.press("Enter")
    tela.get_by_role("heading", name="Unir os dois?").wait_for()
    texto = tela.get_by_role("dialog").inner_text()
    assert "10 questões" in texto and "15 questões" in texto and "25 questões" in texto
    tela.get_by_role("dialog").get_by_role("button", name="Unir").click()
    tela.get_by_role("treeitem", name="Ato administrativo, 25 questões").wait_for()


def test_arrastar_move(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, "Direito\nAtos")
    tela.ir("arvore")
    tela.get_by_role("treeitem", name="Atos").drag_to(tela.get_by_role("treeitem", name="Direito"))
    tela.locator('[role="treeitem"][aria-level="2"]', has_text="Atos").wait_for()


def test_nota_do_assunto_guarda_sozinha(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, "Direito")
    tela.ir("arvore/1")
    tela.get_by_label("Nota do assunto").fill("Lembrar dos prazos")
    tela.get_by_text("Guardada hoje").wait_for()
    tela.get_by_label("Nota do assunto").type(" e das exceções")
    tela.get_by_role("link", name="Provas").click()  # sai antes de o tempo passar
    tela.get_by_role("heading", name="Provas").wait_for()
    with no_ar.banco() as con:
        assert arvore.pagina(con, 1)["nota"] == "Lembrar dos prazos e das exceções"


def test_ordem_alfabetica_e_volta_para_a_do_usuario(tela, no_ar):
    with no_ar.banco() as con:
        arvore.colar(con, "Zoologia\nÁlgebra\nMúsica")
    tela.ir("arvore")
    ver = lambda: [t.split("\n")[0] for t in tela.get_by_role("treeitem").all_inner_texts()]  # noqa: E731
    assert ver() == ["Zoologia", "Álgebra", "Música"]
    tela.get_by_role("button", name="Ordem alfabética").click()
    tela.locator('[aria-pressed="true"]').wait_for()
    assert ver() == ["Álgebra", "Música", "Zoologia"]
    tela.get_by_role("button", name="Ordem alfabética").click()
    tela.locator('[aria-pressed="false"]').wait_for()
    assert ver() == ["Zoologia", "Álgebra", "Música"]
