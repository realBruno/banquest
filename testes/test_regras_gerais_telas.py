"""Regras gerais pelas telas (etapa 7): sem internet, só teclado, número desatualizado e telas estreitas.
Questões inventadas."""

import re
from pathlib import Path

import pytest
from playwright.sync_api import expect

from programa.regras import arvore, cadernos, resolucao, simulados
from testes import fabrica
from testes.conftest import abrir_tela
from testes.test_fluxo_completo import SoTeclado

TELAS = Path(__file__).resolve().parent.parent / "programa" / "telas"
CELULAR = {"width": 360, "height": 740}


def acervo(no_ar):
    """Duas matérias, dois anos e um caderno. Devolve (prova, códigos, caderno)."""
    with no_ar.banco() as con:
        portugues, _ = arvore.criar(con, "Língua Portuguesa")
        logica, _ = arvore.criar(con, "Raciocínio Lógico")
        prova, codigos = fabrica.prova(con, 12, no=portugues, ano=2024, nome="Prova inventada de 2024")
        fabrica.prova(con, 8, no=logica, ano=2023, nome="Prova inventada de 2023")
        (caderno,) = cadernos.criar(con, "Caderno inventado", [{"tipo": "prova", "prova": prova}])
        for i, c in enumerate(codigos[:5]):
            resolucao.responder(con, c, "ABCDE"[(i + 1) % 5] if i % 2 else "A")
    return prova, codigos, caderno


# Critério 1: sem internet, tudo funciona


@pytest.mark.criterio("regras-gerais.md", 1)
def test_sem_internet_filtra_resolve_e_ve_estatisticas(chrome, no_ar):
    _, codigos, _ = acervo(no_ar)
    with abrir_tela(chrome, no_ar) as tela:
        de_fora = []

        def so_o_computador(rota):
            if rota.request.url.startswith(no_ar.endereco):
                rota.continue_()
            else:
                de_fora.append(rota.request.url)
                rota.abort("internetdisconnected")

        tela.context.route("**/*", so_o_computador)
        # Filtra
        tela.ir("filtro")
        tela.locator(".dimensoes").get_by_role("button", name="Ano").click()
        tela.locator(".valores-do-filtro").get_by_role("checkbox", name="2024", exact=True).check()
        expect(tela.locator(".total-do-filtro")).to_have_text("12 questões encontradas")
        # Resolve
        tela.ir(f"resolver/{codigos[8]}")
        expect(tela.get_by_role("heading", name=f"Questão de código {codigos[8]}", level=1)).to_be_visible()
        tela.locator(".resolucao").get_by_role("radio", name=re.compile("^Alternativa E:")).check()
        tela.get_by_role("button", name="Responder").click()
        expect(tela.locator("[data-resultado]")).to_be_visible()
        # Estatísticas
        tela.ir("estatisticas")
        expect(tela.get_by_role("heading", name="Estatísticas", level=1)).to_be_visible()
        expect(tela.locator("main")).to_contain_text("Acerto geral")
        expect(tela.locator("main")).to_contain_text("Resolvidas")
        assert de_fora == []


def test_as_telas_nao_buscam_nada_na_internet():
    """Nenhuma página, folha de estilo ou código das telas aponta para fora do computador."""
    externo = re.compile(r"""(?:src|href|action)\s*=\s*["']\s*(?:https?:)?//|url\(\s*["']?\s*(?:https?:)?//|@import\s+["']?(?:https?:)?//|from\s+["'](?:https?:)?//|import\(\s*["'](?:https?:)?//|fetch\(\s*["'](?:https?:)?//""", re.I)
    achados = []
    for arquivo in TELAS.rglob("*"):
        if arquivo.suffix in (".html", ".css", ".js") and externo.search(arquivo.read_text(encoding="utf-8")):
            achados.append(arquivo.name)
    assert achados == []


# Critério 4: só o teclado, filtro com matéria e ano até gerar o caderno


@pytest.mark.criterio("regras-gerais.md", 4)
def test_so_teclado_monta_filtro_com_materia_e_ano_e_gera_caderno(chrome, no_ar):
    acervo(no_ar)
    with abrir_tela(chrome, no_ar) as tela:
        tela.mouse.move(0, 0)
        t = SoTeclado(tela, None)
        total = tela.locator(".total-do-filtro")
        tela.ir("filtro")
        expect(total).to_have_text("20 questões encontradas")
        t.acionar("Matéria e assunto")
        t.ir_ate("Raciocínio Lógico")
        t.tecla("Space")
        expect(total).to_have_text("8 questões encontradas")
        t.acionar("Ano", voltar=True)
        t.ir_ate("2023")
        t.tecla("Space")
        expect(total).to_have_text("8 questões encontradas")
        assert [x.strip() for x in tela.locator(".ativos > li > span").all_inner_texts()] == ["Matéria: Raciocínio Lógico", "Ano: 2023"] or \
            tela.locator(".ativos > li").count() == 2
        t.ir_ate("Nome do caderno")
        t.tecla("Control+a")
        t.escrever("Caderno só do teclado")
        t.acionar("Gerar caderno")
        # A prévia do filtro também mostra "Questão 1 de 8": o caderno só existe depois que a página dele abre.
        expect(tela.get_by_role("heading", name="Caderno só do teclado", level=1)).to_be_visible()
        expect(tela.locator(".posicao").first).to_have_text("Questão 1 de 8")
    with no_ar.banco() as con:
        assert con.execute("SELECT count(*) FROM caderno WHERE nome = 'Caderno só do teclado'").fetchone()[0] == 1


# Critério 7: o total antigo aparece como desatualizado enquanto recalcula


@pytest.mark.criterio("regras-gerais.md", 7)
def test_total_recalculando_mostra_o_numero_antigo_como_desatualizado(chrome, no_ar):
    acervo(no_ar)
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("filtro")
        total = tela.locator(".total-do-filtro")
        expect(total).to_have_text("20 questões encontradas")
        expect(total).not_to_have_class(re.compile("desatualizado"))
        presos = []

        def devagar(rota):
            presos.append(rota)

        tela.route("**/api/filtro/previa", devagar)
        tela.locator(".dimensoes").get_by_role("button", name="Ano").click()
        tela.locator(".valores-do-filtro").get_by_role("checkbox", name="2023", exact=True).check()
        # A contagem ainda não chegou: o número de antes continua, marcado como desatualizado.
        expect(tela.locator("[data-recalculando]")).to_be_visible()
        expect(tela.locator("[data-recalculando]")).to_have_text("Desatualizado. Recalculando…")
        expect(total).to_have_text("20 questões encontradas")
        expect(total).to_have_class(re.compile("desatualizado"))
        expect(total).to_have_attribute("aria-busy", "true")
        assert tela.evaluate("getComputedStyle(document.querySelector('.total-do-filtro')).fontStyle") == "italic"
        for rota in presos:
            rota.continue_()
        tela.unroute("**/api/filtro/previa")
        expect(total).to_have_text("8 questões encontradas")
        expect(total).not_to_have_class(re.compile("desatualizado"))
        expect(tela.locator("[data-recalculando]")).to_be_hidden()


# Telas estreitas


def _caminhos(prova, codigos, caderno, tentativa):
    return ["inicio", "cadernos", f"caderno/{caderno}", f"caderno/{caderno}/indice", f"caderno/{caderno}/estatisticas",
            f"caderno/{caderno}/gabarito", f"caderno/{caderno}/configuracoes", f"caderno/{caderno}/impressao", "filtro", "busca",
            "revisao", "revisao/estudar", "raio-x", "simulados", f"simulados/novo?prova={prova}", f"simulados/resultado/{tentativa}", "estatisticas",
            "importar", "importar/lote", "provas", "provas/pecas", f"provas/{prova}", f"questao/{codigos[0]}", f"resolver/{codigos[0]}", "arvore", "classificar",
            "lixeira", "preferencias", "preferencias/copia"]


ROLAGEM_LATERAL = """() => {
  const caixas = [...document.querySelectorAll('main *')].filter((el) => {
    const s = getComputedStyle(el);
    return /(auto|scroll)/.test(s.overflowX) && el.scrollWidth > el.clientWidth + 1 && !el.closest('.leitura');
  }).map((el) => el.className);
  return { pagina: document.documentElement.scrollWidth > innerWidth, caixas };
}"""


@pytest.mark.parametrize("largura", [360, 768])
def test_nenhuma_tela_rola_para_o_lado(chrome, no_ar, largura):
    """regras-gerais.md, "Telas": nenhuma tela exige rolagem horizontal, nem dentro de uma caixa."""
    prova, codigos, caderno = acervo(no_ar)
    with no_ar.banco() as con:
        s = simulados.criar(con, {"tipo": "prova", "prova": prova}, "Simulado inventado", 1800)
        t = simulados.comecar(con, s["id"] if isinstance(s, dict) else s)
        tentativa = t["tentativa"] if isinstance(t, dict) and "tentativa" in t else (t["id"] if isinstance(t, dict) else t)
        simulados.marcar(con, tentativa, 1, "B")
        simulados.entregar(con, tentativa)
    with abrir_tela(chrome, no_ar, viewport={"width": largura, "height": 900}) as tela:
        for caminho in _caminhos(prova, codigos, caderno, tentativa):
            tela.ir(caminho)
            tela.wait_for_timeout(250)
            r = tela.evaluate(ROLAGEM_LATERAL)
            assert r == {"pagina": False, "caixas": []}, caminho


def test_no_celular_o_filtro_vai_em_etapas(chrome, no_ar):
    acervo(no_ar)
    with abrir_tela(chrome, no_ar, viewport=CELULAR) as tela:
        tela.ir("filtro")
        etapas = tela.get_by_role("navigation", name="Etapas do filtro")
        expect(etapas).to_be_visible()
        expect(etapas.get_by_role("button", name=re.compile("Dimensão"))).to_have_attribute("aria-current", "step")
        expect(tela.locator(".coluna-dimensoes")).to_be_visible()
        expect(tela.locator(".coluna-valores")).to_be_hidden()
        expect(tela.get_by_role("button", name="Gerar caderno")).to_be_hidden()
        # A barra fica presa embaixo, ao alcance do polegar.
        caixa = etapas.bounding_box()
        assert caixa["y"] + caixa["height"] >= CELULAR["height"] - 2
        # Tocar numa dimensão leva aos valores.
        tela.locator("[data-dimensao=anos]").click()
        expect(etapas.get_by_role("button", name=re.compile("Valores"))).to_have_attribute("aria-current", "step")
        expect(tela.locator(".coluna-dimensoes")).to_be_hidden()
        tela.locator(".valores-do-filtro").get_by_role("checkbox", name="2023", exact=True).check()
        expect(etapas.get_by_role("button", name=re.compile("Resumo"))).to_contain_text("8")
        # Resumo: filtros ativos, total e gerar caderno.
        etapas.get_by_role("button", name=re.compile("Resumo")).click()
        expect(tela.locator(".coluna-ativos")).to_contain_text("2023")
        expect(tela.locator(".total-do-filtro")).to_have_text("8 questões encontradas")
        expect(tela.get_by_role("button", name="Gerar caderno")).to_be_visible()
        expect(tela.locator(".coluna-valores")).to_be_hidden()
        etapas.get_by_role("button", name=re.compile("Dimensão")).click()
        expect(tela.locator(".coluna-dimensoes")).to_be_visible()
    # No computador, tudo junto e sem a barra.
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("filtro")
        expect(tela.get_by_role("navigation", name="Etapas do filtro")).to_be_hidden()
        for parte in (".coluna-dimensoes", ".coluna-valores", ".coluna-ativos"):
            expect(tela.locator(parte)).to_be_visible()


def test_no_celular_as_tabelas_viram_listas(chrome, no_ar):
    prova, _, _ = acervo(no_ar)
    with no_ar.banco() as con:
        s = simulados.criar(con, {"tipo": "prova", "prova": prova}, "Simulado inventado", 1800)
        t = simulados.comecar(con, s["id"] if isinstance(s, dict) else s)
        tentativa = t["tentativa"] if isinstance(t, dict) and "tentativa" in t else (t["id"] if isinstance(t, dict) else t)
        simulados.entregar(con, tentativa)
    with abrir_tela(chrome, no_ar, viewport=CELULAR) as tela:
        for caminho, tabela in [(f"simulados/resultado/{tentativa}", ".questoes-do-resultado"), ("estatisticas", ".tabela-do-desempenho"),
                                ("simulados", "table.vira-lista")]:
            tela.ir(caminho)
            linha = tela.locator(f"{tabela} tbody tr").first
            linha.wait_for()
            assert linha.evaluate("(tr) => getComputedStyle(tr).display") == "block", caminho
            celula = tela.locator(f"{tabela} tbody td[data-rotulo]").first
            rotulo = celula.get_attribute("data-rotulo")
            assert celula.evaluate("(td) => getComputedStyle(td, '::before').content") == f'"{rotulo}: "', caminho
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("estatisticas")
        linha = tela.locator(".tabela-do-desempenho tbody tr").first
        linha.wait_for()
        assert linha.evaluate("(tr) => getComputedStyle(tr).display") == "table-row"


def test_no_celular_a_navegacao_do_caderno_fica_ao_alcance_do_polegar(chrome, no_ar):
    _, _, caderno = acervo(no_ar)
    with abrir_tela(chrome, no_ar, viewport=CELULAR) as tela:
        tela.ir(f"caderno/{caderno}")
        tela.locator(".alternativa-resolver").first.wait_for()
        navegacao = tela.locator(".navegacao-da-questao")
        expect(navegacao.get_by_role("button", name="Próxima", exact=True)).to_be_visible()
        expect(navegacao.get_by_role("button", name="Anterior", exact=True)).to_be_visible()
        expect(navegacao.get_by_role("button", name="Próxima não resolvida")).to_be_hidden()
        caixa = navegacao.bounding_box()
        assert caixa["y"] + caixa["height"] <= CELULAR["height"] + 1 and caixa["y"] > CELULAR["height"] * 0.7
        navegacao.locator(".saltos summary").click()
        expect(navegacao.get_by_role("button", name="Próxima não resolvida")).to_be_visible()
        tela.keyboard.press("Escape")
        expect(navegacao.get_by_role("button", name="Próxima não resolvida")).to_be_hidden()
        navegacao.get_by_role("button", name="Próxima", exact=True).click()
        expect(tela.locator(".posicao").first).to_have_text("Questão 2 de 12")
    with abrir_tela(chrome, no_ar) as tela:  # no computador, junto dos painéis e também presa embaixo
        tela.ir(f"caderno/{caderno}")
        tela.locator(".alternativa-resolver").first.wait_for()
        paineis, navegacao = tela.locator(".paineis").bounding_box(), tela.locator(".navegacao-da-questao").bounding_box()
        assert abs((paineis["y"] + paineis["height"] / 2) - (navegacao["y"] + navegacao["height"] / 2)) < 4


@pytest.mark.parametrize("caminho, aviso", [("importar", "Esta tela é pequena para importar."),
                                            ("arvore", "Esta tela é pequena para reorganizar a árvore.")])
def test_tarefas_de_computador_avisam_no_celular_sem_impedir(chrome, no_ar, caminho, aviso):
    acervo(no_ar)
    with abrir_tela(chrome, no_ar, viewport=CELULAR) as tela:
        tela.ir(caminho)
        expect(tela.get_by_text(aviso)).to_be_visible()
        expect(tela.locator("main button:not([disabled])").first).to_be_enabled()
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir(caminho)
        expect(tela.get_by_text(aviso)).to_be_hidden()


@pytest.mark.parametrize("largura", [768, 1320])
def test_paineis_da_questao_abrem_abaixo_dela(chrome, no_ar, largura):
    """regras-gerais.md, "Telas": no tablet, painéis abaixo da questão; no computador, ao lado ou abaixo."""
    _, _, caderno = acervo(no_ar)
    with abrir_tela(chrome, no_ar, viewport={"width": largura, "height": 900}) as tela:
        tela.ir(f"caderno/{caderno}")
        ultima = tela.locator(".alternativa-resolver").last
        ultima.wait_for()
        tela.get_by_role("button", name="Anotação").click()
        painel = tela.locator("#painel-da-questao")
        expect(painel).to_be_visible()
        expect(painel.locator("textarea")).to_be_focused()
        assert painel.bounding_box()["y"] > ultima.bounding_box()["y"] + ultima.bounding_box()["height"]


def test_no_celular_a_revisao_abre_direto_na_sessao(chrome, no_ar):
    """revisao-unica.md, "Responsividade": no celular, abre direto em revisar agora; filtros num painel."""
    acervo(no_ar)  # 5 respondidas, algumas erradas: há pendentes
    with no_ar.banco() as con:
        pendentes = con.execute("SELECT count(*) FROM (SELECT questao FROM resposta GROUP BY questao HAVING max(id) IN"
                                " (SELECT id FROM resposta WHERE resultado = 'errada'))").fetchone()[0]
        # Sem nada da revisão espaçada para hoje (com ela, o celular abre no estudo: test_espacada_telas.py).
        con.execute("DELETE FROM cartao")
        con.commit()
    assert pendentes > 0
    with abrir_tela(chrome, no_ar, viewport=CELULAR) as tela:
        tela.goto(f"{no_ar.endereco}#/revisao")
        expect(tela).to_have_url(re.compile(r"#/revisao/sessao$"))
        expect(tela.locator("[data-progresso]")).to_contain_text(f"de {pendentes}")
        # A lista e os filtros continuam a um toque.
        tela.get_by_role("link", name="Voltar à revisão").click()
        expect(tela.get_by_role("heading", name="Revisão", level=1)).to_be_visible()
        painel = tela.locator("[data-filtros-da-revisao]")
        expect(painel.locator(".paineis-da-revisao")).to_be_hidden()
        painel.locator("summary").click()
        expect(painel.get_by_role("heading", name="Filtros")).to_be_visible()
        # De novo pelo menu: a sessão em andamento abre direto.
        tela.goto(f"{no_ar.endereco}#/inicio")
        tela.locator("main h1").first.wait_for()
        tela.evaluate("location.hash = '#/revisao'")
        expect(tela).to_have_url(re.compile(r"#/revisao/sessao$"))
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("revisao")
        expect(tela.get_by_role("heading", name="Revisão", level=1)).to_be_visible()
        expect(tela.locator("[data-filtros-da-revisao] .paineis-da-revisao")).to_be_visible()
        expect(tela.locator("[data-filtros-da-revisao] summary")).to_be_hidden()
