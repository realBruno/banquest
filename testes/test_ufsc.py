"""COPERVE-UFSC: lista de concursos, tabela de provas e gabaritos, gabarito definitivo ou preliminar
com o comunicado de alterações, a língua estrangeira escolhida, leitura e entrada nos dados. Tudo
inventado."""

import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import pymupdf
import pytest

from programa.fontes import rede, ufsc
from programa.regras import bancas, questoes
from testes import prova_ufsc_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")

NOVO = "https://999ddp2026.concursos.ufsc.br/"
VELHO = "http://998ddp2016.paginas.ufsc.br/"
ARQ_NOVO = NOVO + "files/2026/05/"
ARQ_VELHO = "http://998ddp2016.paginas.ufsc.br/files/2016/04/"

LISTA = f"""<ul>
<li><a href="{NOVO}">Concurso Público da UFSC – Edital nº 999/2026/DDP</a></li>
<li><a href="{VELHO}">Concurso Público da UFSC – Edital nº 998/DDP/2016</a></li>
<li><a href="https://php.coperve.ufsc.br/cpdo/editais.php">Concurso Público da UFSC – Editais nº 001 e 002/DDP/2015</a></li>
<li><a href="https://php.coperve.ufsc.br/cpdo/editais.php">Concurso Público da UFSC – Edital nº 003/DDP/2015</a></li>
<li><a href="https://997ddp2014.paginas.ufsc.br/">Concurso Público HU/UFSC - Edital nº 997/DDP/2014</a></li>
<li><a href="https://coperve.ufsc.br/vestibular/">Vestibular UFSC</a></li>
</ul>"""

INICIO_NOVO = f"""<html><body>
<a href="{NOVO}resultados/provas-e-gabaritos-tae/">Provas e Gabaritos</a>
<a href="{NOVO}inscricoes/">Inscrições</a>
<a href="https://outro.site.br/provas/">Provas de outro lugar</a>
<a href="{ARQ_NOVO}Comunicado-Oficial-TAES-2026.pdf">Comunicado oficial – alterações de gabarito</a>
<a href="{ARQ_NOVO}Edital-999-2026.pdf">Edital</a>
</body></html>"""

PROVAS_NOVO = f"""<html><body><table>
<tr><td>Cargo</td><td>Prova Objetiva</td><td>Gabarito Objetiva</td></tr>
<tr><td>Analista de Nuvens</td><td><a href="{ARQ_NOVO}analista_de_nuvens.pdf">Prova Objetiva</a></td>
<td><a href="{ARQ_NOVO}gabarito_99_analista_de_nuvens_espanhol_definitivo.pdf">Espanhol</a>
<a href="{ARQ_NOVO}gabarito_99_analista_de_nuvens_ingles_definitivo.pdf">Inglês</a></td></tr>
<tr><td>Auxiliar de Garoa</td><td><a href="{ARQ_NOVO}auxiliar_de_garoa.pdf">Prova Objetiva</a></td><td></td></tr>
</table></body></html>"""

INICIO_VELHO = f"""<html><body>
<a href="{VELHO}provas-e-gabaritos/">Provas e Gabaritos</a>
<a href="{ARQ_VELHO}Comunicado-Oficial.pdf">Comunicado Oficial – Alteração de Gabarito [PDF]</a>
<a href="{ARQ_VELHO}Comunicado-dissertativa.pdf">Comunicado Oficial – Gabarito da prova dissertativa</a>
</body></html>"""

PROVAS_VELHO = f"""<html><body><table>
<tr><th>CAMPO DE CONHECIMENTO</th><th>PROVA OBJETIVA</th><th>GABARITO</th><th>PROVA DISSERTATIVA</th><th>GABARITO</th></tr>
<tr><td>Meteorologia Inventada</td>
<td><a title="prova" href="{ARQ_VELHO}meteorologia.pdf"> </a></td>
<td><a title="gabarito" href="{ARQ_VELHO}meteorologia_gab.pdf"> </a></td>
<td><a title="prova" href="{ARQ_VELHO}meteorologia_2.pdf"> </a></td>
<td><a title="gabarito" href="{ARQ_VELHO}meteorologia_discursiva_gab.pdf"> </a></td></tr>
</table></body></html>"""


def test_lista_so_tem_concursos_com_pagina_propria():
    lista = ufsc.ler_lista(LISTA)
    assert [nome for _, nome in lista] == ["Concurso Público da UFSC – Edital nº 999/2026/DDP", "Concurso Público da UFSC – Edital nº 998/DDP/2016",
                                           "Concurso Público HU/UFSC - Edital nº 997/DDP/2014"]  # fmt: skip
    assert ufsc.orgao(lista[2][1]) == "Hospital Universitário da UFSC - HU/UFSC"
    assert ufsc.orgao(lista[0][1]) == "Universidade Federal de Santa Catarina - UFSC"
    assert ufsc.ano_do_edital(lista[1][1]) == 2016


def test_pagina_de_provas_do_mesmo_concurso():
    assert ufsc.paginas_de_provas(INICIO_NOVO, NOVO) == [NOVO + "resultados/provas-e-gabaritos-tae/"]
    assert ufsc.paginas_de_provas(INICIO_VELHO, VELHO) == ["https://998ddp2016.paginas.ufsc.br/provas-e-gabaritos/"]


def test_tabela_junta_prova_e_gabarito_do_cargo():
    linhas = ufsc.ler_tabelas(PROVAS_NOVO, NOVO)
    assert len(linhas) == 1  # o auxiliar não tem gabarito
    linha = linhas[0]
    assert linha["cargo"] == "Analista de Nuvens" and linha["provas"] == [ARQ_NOVO + "analista_de_nuvens.pdf"]
    assert [(g["lingua"], g["definitivo"]) for g in linha["gabaritos"]] == [("espanhol", True), ("ingles", True)]
    assert ufsc.escolher_gabarito(linha["gabaritos"])["lingua"] == "ingles"


def test_tabela_antiga_sem_texto_nos_links_e_sem_a_dissertativa():
    (linha,) = ufsc.ler_tabelas(PROVAS_VELHO, VELHO)
    assert linha["cargo"] == "Meteorologia Inventada"
    assert linha["provas"] == [ARQ_VELHO + "meteorologia.pdf"]  # a dissertativa ("_2") fica pela coluna
    assert [g["url"] for g in linha["gabaritos"]] == [ARQ_VELHO + "meteorologia_gab.pdf"]
    assert linha["gabaritos"][0]["definitivo"] is False


def test_tabela_com_o_cargo_numa_linha_propria_e_titulo_de_link_trocado():
    tabela = f"""<table>
<tr><td>Cargo: Assistente de Garoa</td></tr>
<tr><td>Prova Objetiva</td><td>Gabarito Definitivo</td></tr>
<tr><td><a href="{ARQ_NOVO}Assistente-de-Garoa.pdf"> </a></td><td><a href="{ARQ_NOVO}gabarito_77_assistente_de_garoa.pdf"> </a></td></tr>
</table><table>
<tr><td>CARGO</td><td>PROVA</td><td>GABARITO</td></tr>
<tr><td>Educação Inventada</td><td><a title="gabarito" href="{ARQ_VELHO}educacao_inventada.pdf"> </a></td>
<td><a title="gabarito" href="{ARQ_VELHO}educacao_inventada_gab.pdf"> </a></td></tr>
</table>"""
    garoa, educacao = ufsc.ler_tabelas(tabela, NOVO)
    assert garoa["cargo"] == "Assistente de Garoa" and garoa["gabaritos"][0]["definitivo"] is True  # pelo cabeçalho
    assert educacao["provas"] == [ARQ_VELHO + "educacao_inventada.pdf"]  # a coluna diz que é a prova
    assert [g["url"] for g in educacao["gabaritos"]] == [ARQ_VELHO + "educacao_inventada_gab.pdf"]


def test_pagina_de_recursos_tambem_e_lida_por_causa_do_comunicado():
    pagina = f'<a href="{NOVO}recursos/">Recursos</a><a href="{NOVO}prova-de-titulos/">Prova de Títulos</a>'
    assert ufsc.paginas_de_provas(pagina, NOVO) == [NOVO + "recursos/"]


def test_pagina_do_resultado_da_objetiva_e_dissertativa_tambem_e_lida():
    pagina = (f'<a href="{NOVO}resultado-prova-objetiva-e-dissertativa/">Resultado – Prova Objetiva e Dissertativa</a>'
              f'<a href="{NOVO}prova-dissertativa/">Prova Dissertativa</a>')  # fmt: skip
    assert ufsc.paginas_de_provas(pagina, NOVO) == [NOVO + "resultado-prova-objetiva-e-dissertativa/"]


def test_comunicados_de_alteracao_de_gabarito():
    assert ufsc.comunicados_de_gabarito(INICIO_NOVO, NOVO) == [ARQ_NOVO + "Comunicado-Oficial-TAES-2026.pdf"]
    assert ufsc.comunicados_de_gabarito(INICIO_VELHO, VELHO) == [ARQ_VELHO + "Comunicado-Oficial.pdf"]  # sem a dissertativa
    texto = '<a href="x/Comunicado-Oficial_AlteraGabarito_015dd92016.pdf">Comunicado</a>'
    assert ufsc.comunicados_de_gabarito(texto, VELHO) == [VELHO + "x/Comunicado-Oficial_AlteraGabarito_015dd92016.pdf"]


@pytest.mark.parametrize("gabaritos, esperado", [
    ([{"lingua": "espanhol", "definitivo": True}, {"lingua": "ingles", "definitivo": True}], ("ingles", True)),
    ([{"lingua": None, "definitivo": False}, {"lingua": None, "definitivo": True}], (None, True)),
    ([{"lingua": "espanhol", "definitivo": True}], ("espanhol", True)),
])  # fmt: skip
def test_escolha_do_gabarito(gabaritos, esperado):
    g = ufsc.escolher_gabarito(gabaritos)
    assert (g["lingua"], g["definitivo"]) == esperado


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("ufsc")
    return {
        "prova": inventada.prova(pasta / "prova.pdf"),
        "dissertativa": inventada.prova_dissertativa(pasta / "dissertativa.pdf"),
        "ingles": inventada.gabarito_moderno(pasta / "ingles.pdf", "Inglês", inventada.respostas_do_ingles()),
        "espanhol": inventada.gabarito_moderno(pasta / "espanhol.pdf", "Espanhol", inventada.respostas_do_espanhol()),
        "professor": inventada.gabarito_antigo(pasta / "professor.pdf", inventada.respostas_preliminares_do_professor()),
        "comunicado": inventada.comunicado(pasta / "comunicado.pdf"),
    }


@precisa_da_fonte
def test_gabarito_em_lista_e_em_duas_colunas(pdfs):
    with pymupdf.open(pdfs["ingles"]) as d:
        assert ufsc.ler_gabarito(d)["respostas"] == inventada.respostas_do_ingles()
    with pymupdf.open(pdfs["professor"]) as d:
        assert ufsc.ler_gabarito(d)["respostas"] == inventada.respostas_preliminares_do_professor()
    with pymupdf.open(pdfs["comunicado"]) as d:
        assert ufsc.ler_gabarito(d) is None  # texto sem a lista de respostas


def test_gabarito_com_questao_alterada_e_lista_incompleta():
    documento = pymupdf.open()
    pagina = documento.new_page()
    linhas = ["QUESTÃO ALTERNATIVA"] + [f"{n} {'Alterada de A para D' if n == 4 else 'Anulada' if n == 2 else 'C'}" for n in range(1, 7)]
    for k, linha in enumerate(linhas):
        pagina.insert_text((50, 60 + 14 * k), linha, fontname="helv", fontsize=10)
    assert ufsc.ler_gabarito(documento)["respostas"] == {1: "C", 2: None, 3: "C", 4: "D", 5: "C", 6: "C"}
    documento = pymupdf.open()
    pagina = documento.new_page()
    for k, linha in enumerate(["1 A", "2 B", "4 C", "5 D", "6 E", "7 A"]):  # falta a 3: a fonte não se leu direito
        pagina.insert_text((50, 60 + 14 * k), linha, fontname="helv", fontsize=10)
    assert ufsc.ler_gabarito(documento) is None


@precisa_da_fonte
def test_comunicado_diz_o_que_muda_e_em_qual_prova(pdfs):
    with pymupdf.open(pdfs["comunicado"]) as d:
        assert ufsc.ler_comunicado(d) == [{"mudancas": {2: None}, "alvo": "Meteorologia Inventada", "comum": False},
                                          {"mudancas": {4: "E"}, "alvo": "Meteorologia Inventada", "comum": False}]  # fmt: skip


def _comunicado(*linhas):
    documento = pymupdf.open()
    pagina = documento.new_page()
    for k, linha in enumerate(("COMUNICADO OFICIAL", "resolve:", *linhas)):
        pagina.insert_text((50, 60 + 14 * k), linha, fontname="helv", fontsize=10)
    return ufsc.ler_comunicado(documento)


def test_comunicado_com_varias_questoes_e_partes_que_nao_se_entendem():
    partes = _comunicado("1. Alterar o gabarito da questao 08, de E para D e da questao 35, de D para A, da",
                         "prova objetiva para o campo de conhecimento de Geografia Inventada.",
                         "2. Alterar o gabarito da questao 20 da prova para o campo de conhecimento de",
                         "Historia Inventada, de A para D.",
                         "3. Anular a questao 9 de Lingua Portuguesa para todos os cargos de nivel superior;",
                         "4. Retificar o resultado da prova pratica.",
                         "5. Manter o gabarito das demais questoes.")  # fmt: skip
    assert partes[0] == {"mudancas": {8: "D", 35: "A"}, "alvo": "Geografia Inventada", "comum": False}
    assert partes[1] == {"mudancas": {20: "D"}, "alvo": "Historia Inventada", "comum": False}
    assert partes[2]["comum"] is True
    assert "duvida" in partes[3] and len(partes) == 4


def _linhas(*cargos, definitivo=False):
    return [{"cargo": c, "gabarito": {"definitivo": definitivo}} for c in cargos]


def _lido(respostas, definitivo=False):
    return {"respostas": dict(respostas), "definitivo": definitivo}


def test_definitivo_vale_como_esta_e_preliminar_so_com_o_comunicado():
    certas = {1: "A", 2: "B", 3: "C", 4: "B", 5: "D"}
    linhas = _linhas("Meteorologia Inventada", "Geografia Inventada")
    lidos = [_lido(certas), _lido(certas)]
    alteracoes = [{"mudancas": {2: None}, "alvo": "Meteorologia Inventada", "comum": False},
                  {"mudancas": {4: "E"}, "alvo": "Meteorologia Inventada", "comum": False}]  # fmt: skip
    meteorologia, geografia = ufsc.gabaritos_do_concurso(linhas, lidos, alteracoes)
    assert meteorologia == {1: "A", 2: None, 3: "C", 4: "E", 5: "D"}
    assert geografia == certas  # "manter o gabarito das demais"
    assert ufsc.gabaritos_do_concurso(linhas, lidos, None) == [None, None]  # sem comunicado não se sabe
    assert ufsc.gabaritos_do_concurso(_linhas("A", "B", definitivo=True), lidos, None) == [certas, certas]


@pytest.mark.parametrize("alteracao", [
    {"duvida": "Retificar o resultado"},
    {"mudancas": {9: None}, "alvo": "", "comum": True},
    {"mudancas": {9: None}, "alvo": "Física Inventada", "comum": False},  # não é de nenhum cargo
    {"mudancas": {9: None}, "alvo": "Educação", "comum": False},  # serve aos dois
])  # fmt: skip
def test_alteracao_sem_dona_certa_deixa_os_preliminares_sem_gabarito(alteracao):
    linhas = _linhas("Educação Infantil", "Educação Especial")
    lidos = [_lido({n: "A" for n in range(1, 11)})] * 2
    assert ufsc.gabaritos_do_concurso(linhas, lidos, [alteracao]) == [None, None]


def test_concurso_de_uma_prova_so_aceita_alteracao_sem_cargo():
    lidos = [_lido({n: "A" for n in range(1, 31)})]
    (respostas,) = ufsc.gabaritos_do_concurso(_linhas("Assistente Inventado"), lidos, [{"mudancas": {22: None}, "alvo": "", "comum": False}])
    assert respostas[22] is None and respostas[21] == "A"


def test_numeros_de_linha_de_5_em_5_e_lista_de_associar_que_fica():
    from types import SimpleNamespace

    def item(texto, y, x=45):
        return SimpleNamespace(texto=texto, simples=texto, figura=False, negrito=False, pagina=1, x0=x, x1=x + 200, y0=y)

    itens = [item("5 linha cinco do texto", 100), item("linha seis", 112, 80), item("10 linha dez", 160),
             item("15 linha quinze", 220), item("1 – Nuvem", 300), item("2 – Chuva", 312), item("3 – Vento", 324)]  # fmt: skip
    assert ufsc._numeros_de_linha(itens) == {0: "linha cinco do texto", 2: "linha dez", 3: "linha quinze"}


@precisa_da_fonte
def test_prova_inventada_com_a_lingua_do_gabarito(pdfs):
    for lingua, terceira in (("ingles", "According to the invented text, the cloud:"), ("espanhol", "Según el texto inventado, la nube:")):
        lida = ufsc.ler_prova(pdfs["prova"], recortar=lambda doc, figura: "x.png", lingua=lingua)
        questoes_lidas = lida["questoes"]
        assert [q["numero"] for q in questoes_lidas] == [1, 2, 3, 4, 5]
        assert all(len(q["alternativas"]) == 5 for q in questoes_lidas)
        assert questoes_lidas[2]["enunciado"] == terceira
        assert questoes_lidas[1]["alternativas"][4] == "O texto não diz."  # o "ATENÇÃO" não entra
        assert questoes_lidas[4]["alternativas"][4] == "Roxa."  # nem a grade de respostas
        assert [q["secao"] for q in questoes_lidas] == ["LÍNGUA PORTUGUESA"] * 2 + [lingua.replace("ingles", "INGLÊS").upper()] + ["CONHECIMENTOS ESPECÍFICOS"] * 2
    texto = lida["textos"][questoes_lidas[0]["texto"]][0]
    assert "As nuvens inventadas passeiam devagar sobre a vila, sem pressa de chover" in texto
    assert "esperam a chuva que nunca chega" in texto and not any(n in texto for n in ("01", "02", "03", "04"))
    assert "tempo total" not in str(lida)  # a capa fica de fora


@precisa_da_fonte
def test_prova_dissertativa_pelo_que_diz_a_capa(pdfs):
    assert ufsc.e_objetiva(pdfs["prova"]) is True
    assert ufsc.e_objetiva(pdfs["dissertativa"]) is False


@pytest.fixture
def site(monkeypatch, pdfs):
    pedidos = []
    arquivos = {"analista_de_nuvens.pdf": "prova", "meteorologia.pdf": "prova", "gabarito_99_analista_de_nuvens_ingles_definitivo.pdf": "ingles",
                "gabarito_99_analista_de_nuvens_espanhol_definitivo.pdf": "espanhol", "meteorologia_gab.pdf": "professor",
                "Comunicado-Oficial.pdf": "comunicado", "Comunicado-Oficial-TAES-2026.pdf": "comunicado"}  # fmt: skip
    paginas = {ufsc.LISTA: LISTA, NOVO: INICIO_NOVO, NOVO + "resultados/provas-e-gabaritos-tae/": PROVAS_NOVO,
               VELHO: INICIO_VELHO, "https://998ddp2016.paginas.ufsc.br/provas-e-gabaritos/": PROVAS_VELHO}  # fmt: skip

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco in paginas:
            return paginas[endereco].encode()
        if endereco.startswith("https://997ddp2014"):
            raise urllib.error.URLError("certificado")
        nome = endereco.rsplit("/", 1)[-1]
        if nome in arquivos:
            return pdfs[arquivos[nome]].read_bytes()
        raise AssertionError(f"pedido inesperado: {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


@precisa_da_fonte
def test_coleta_baixa_prova_gabarito_da_lingua_e_comunicados(tmp_path, site):
    totais = ufsc.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 3, "com_provas": 2, "provas": 2, "gabaritos": 2, "comunicados": 2, "falhas": 1}
    novo = json.loads((tmp_path / "ufsc" / "concursos" / "999ddp2026.json").read_text(encoding="utf8"))
    (linha,) = novo["linhas"]
    assert linha["gabarito"]["lingua"] == "ingles" and linha["gabarito"]["arquivo"].endswith("ingles_definitivo.pdf")
    assert not any("espanhol" in p for p in site)  # o gabarito do espanhol nem é baixado
    velho = json.loads((tmp_path / "ufsc" / "concursos" / "998ddp2016.json").read_text(encoding="utf8"))
    assert [c["arquivo"] for c in velho["comunicados"]] == ["pdf/998ddp2016/comunicados/Comunicado-Oficial.pdf"]
    antes = len(site)
    assert ufsc.coletar(tmp_path, avisar=lambda m: None)["provas"] == 2
    assert not any(p.endswith(".pdf") for p in site[antes:])  # o que já foi baixado fica


@pytest.fixture(scope="module")
def fontes(tmp_path_factory, pdfs):
    """Pasta de fontes com os dois concursos inventados já baixados e lidos."""
    fontes = tmp_path_factory.mktemp("concurso") / "fontes"
    banca = fontes / "ufsc"
    for slug, linha, comunicados in (
        ("999ddp2026", {"cargo": "Analista de Nuvens", "prova": ("analista_de_nuvens.pdf", "prova"),
                        "gabarito": ("gabaritos/gabarito_99_analista_de_nuvens_ingles_definitivo.pdf", "ingles", "ingles", True)}, []),
        ("998ddp2016", {"cargo": "Meteorologia Inventada", "prova": ("meteorologia.pdf", "prova"),
                        "gabarito": ("gabaritos/meteorologia_gab.pdf", "professor", None, False)}, ["comunicados/Comunicado-Oficial.pdf"]),
    ):  # fmt: skip
        pasta = banca / "pdf" / slug
        (pasta / "gabaritos").mkdir(parents=True)
        (pasta / "comunicados").mkdir()
        (pasta / linha["prova"][0]).write_bytes(pdfs[linha["prova"][1]].read_bytes())
        arquivo, qual, lingua, definitivo = linha["gabarito"]
        (pasta / arquivo).write_bytes(pdfs[qual].read_bytes())
        for c in comunicados:
            (pasta / c).write_bytes(pdfs["comunicado"].read_bytes())
        ano = slug[-4:]
        concurso = {"slug": slug, "nome": f"Concurso Público da UFSC – Edital nº {slug[:3]}/{ano}/DDP", "url": "", "banca": ufsc.BANCA, "fora": [],
                    "linhas": [{"cargo": linha["cargo"],
                                "prova": {"url": f"https://x.ufsc.br/files/{ano}/05/{linha['prova'][0]}", "arquivo": f"pdf/{slug}/{linha['prova'][0]}", "baixado": True},
                                "gabarito": {"url": "", "lingua": lingua, "definitivo": definitivo, "arquivo": f"pdf/{slug}/{arquivo}", "baixado": True}}],
                    "comunicados": [{"url": "", "arquivo": f"pdf/{slug}/{c}", "baixado": True} for c in comunicados]}  # fmt: skip
        (banca / "concursos").mkdir(exist_ok=True)
        (banca / "concursos" / f"{slug}.json").write_text(json.dumps(concurso), encoding="utf8")
    assert ufsc.preparar(fontes, avisar=lambda m: None, processos=1) == {"provas": 2, "questoes": 10, "com_gabarito": 2, "sem_texto": 0, "erros": 0}
    return fontes


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert ufsc.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_provas_entram_com_orgao_cargo_ano_e_respostas_definitivas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "ufsc", modelo=modelo)
    assert resumo["provas"] == 2
    provas = {p["cargo"]: p for p in con.execute("SELECT * FROM prova")}
    analista, professor = provas["Analista de Nuvens"], provas["Meteorologia Inventada"]
    assert (analista["banca"], analista["orgao"], analista["ano"]) == ("COPERVE-UFSC", "Universidade Federal de Santa Catarina", 2026)
    assert professor["ano"] == 2016 and analista["externa"] == "ufsc:pdf/999ddp2026/analista_de_nuvens.pdf"
    for prova, certas in ((analista, inventada.respostas_do_ingles()), (professor, inventada.respostas_definitivas_do_professor())):
        for numero, letra in certas.items():
            codigo = con.execute("SELECT questao FROM questao_prova WHERE prova = ? AND numero = ?", (prova["id"], numero)).fetchone()[0]
            q = questoes.carregar(con, codigo)
            assert q["resposta"] == letra
            assert (q["situacao"] == "anulada") is (letra is None)


@precisa_da_fonte
def test_comandos_aceitam_a_ufsc(tmp_path, fontes):
    for comando in (["programa.ler_provas", "ufsc", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "ufsc", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
    assert "2 provas" in saida.stdout
