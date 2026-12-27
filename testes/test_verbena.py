"""Instituto Verbena/UFG: lista de concursos, página das provas e gabaritos finais, leitura e entrada
nos dados. Tudo inventado."""

import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest
import pymupdf

from programa.fontes import rede, verbena
from programa.regras import bancas, pdf, questoes
from testes import prova_verbena_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
SITE = verbena.SITE
MARES = SITE + "2026/concurso-mares/"
ANTIGO = "https://centrodeselecao.ufg.br/2026/concurso-mares/"

precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")

LISTA_2026 = """<form action="https://sistemas.institutoverbena.ufg.br/cms/home" method="get">
<select class="form-control" name="ano_ps" id="ano_ps"><option value="2026">2026</option></select>
<select class="form-control" name="id_ps" id="id_ps" size="1" onchange="this.form.submit()">
<option value="">----- Selecione ------</option>
<option value="9001" >CONCURSO PÚBLICO DA CÂMARA MUNICIPAL DE NUVENS - GO</option>
<option value="9002" >PS INSTITUTO VERBENA 2026-1 - AUXILIAR DE NUVENS</option>
<option value="9003" >PROCESSO SELETIVO PARA A SECRETARIA DE CHUVAS</option>
<option value="9004" >CONCURSO TAE UFG - 2026</option>
<option value="9005" >CURSO DE FORMAÇÃO EM GESTÃO DE NUVENS</option>
<option value="9006" >PROCESSO SELETIVO RESIDÊNCIA JURÍDICA 2026</option>
<option value="9007" >CONCURSO PÚBLICO CIDADE INVENTADA - GUARDA CIVIL MUNICIPAL 2026</option>
</select></form>"""


def test_lista_so_dos_concursos():
    assert verbena.ler_lista(LISTA_2026) == [(9001, "CONCURSO PÚBLICO DA CÂMARA MUNICIPAL DE NUVENS - GO"), (9004, "CONCURSO TAE UFG - 2026"),
                                             (9007, "CONCURSO PÚBLICO CIDADE INVENTADA - GUARDA CIVIL MUNICIPAL 2026")]  # fmt: skip


def test_endereco_do_site_do_concurso():
    pagina = '<h4>CONCURSO PÚBLICO DA CÂMARA MUNICIPAL DE NUVENS</h4><a href="https://sistemas.institutoverbena.ufg.br/2026/concurso-nuvens/" target="_blank">Clique aqui para ir direto ao site</a>'
    assert verbena.endereco_do_site(pagina) == "https://sistemas.institutoverbena.ufg.br/2026/concurso-nuvens/"
    assert verbena.endereco_do_site("<p>Sem link</p>") is None


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("verbena")
    return {"prova": inventada.prova(pasta / "prova.pdf"), "gabarito": inventada.gabarito(pasta / "gabarito.pdf")}


@precisa_da_fonte
def test_gabarito_final_em_grade_com_alterada_e_anulada(pdfs):
    assert verbena.gabarito_final(pdfs["gabarito"]) == inventada.respostas_certas()


@precisa_da_fonte
def test_gabarito_preliminar_nao_serve(tmp_path):
    assert verbena.gabarito_final(inventada.gabarito(tmp_path / "g.pdf", titulo="GABARITO PRELIMINAR")) is None


@precisa_da_fonte
def test_disciplinas_do_quadro_da_capa(pdfs):
    with pymupdf.open(pdfs["prova"]) as documento:
        itens = pdf.ler(documento).itens
    assert verbena.secoes_da_capa(itens) == [(1, 3, "Língua Inventada"), (4, 5, "Conhecimentos Específicos do Cargo Inventado")]


@precisa_da_fonte
def test_linha_entre_as_colunas_nao_engole_a_coluna(pdfs):
    with pymupdf.open(pdfs["prova"]) as documento:
        assert not [i for i in pdf.ler(documento).itens if i.figura]


@precisa_da_fonte
def test_prova_inteira_com_secoes(pdfs):
    lida = verbena.ler_prova(pdfs["prova"], recortar=lambda doc, figura: "x.png")
    q = lida["questoes"]
    assert [x["numero"] for x in q] == [1, 2, 3, 4, 5]
    assert all(len(x["alternativas"]) == 4 for x in q)
    assert q[0]["enunciado"] == "Qual é a cor da nuvem inventada?" and q[2]["alternativas"][3] == "Vidro."  # sem o "RASCUNHO"
    assert [x["secao"] for x in q] == ["Língua Inventada"] * 3 + ["Conhecimentos Específicos do Cargo Inventado"] * 2
    assert "Confira se o caderno" not in str(lida)


@pytest.fixture(scope="module")
def com_tracos(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    return inventada.prova_com_tracos(tmp_path_factory.mktemp("verbena-tracos") / "prova.pdf")


@precisa_da_fonte
def test_modelo_com_tracos_le_todas_as_questoes(com_tracos):
    """"▬ QUESTÃO 02 ▬▬▬" no alto da coluna da direita, em várias páginas, não é cabeçalho repetido."""
    q = verbena.ler_prova(com_tracos, recortar=lambda doc, figura: "x.png")["questoes"]
    assert [x["numero"] for x in q] == list(range(1, 9))
    assert all(len(x["alternativas"]) == 4 for x in q)
    assert q[2]["enunciado"] == "Pergunta inventada número 3 sobre a chuva?"
    assert q[1]["alternativas"][3] == "Resposta D da 2."  # sem o "▬ RASCUNHO ▬▬▬" que vem logo depois
    assert "▬" not in json.dumps(q, ensure_ascii=False)


@precisa_da_fonte
def test_modelo_com_tracos_tira_o_rotulo_miudo_do_pe_da_pagina(com_tracos):
    """"Língua Inventada_Médio", em letra miúda no pé da página, não entra no enunciado seguinte."""
    q = verbena.ler_prova(com_tracos, recortar=lambda doc, figura: "x.png")["questoes"]
    assert "_médio" not in json.dumps(q, ensure_ascii=False).lower()
    assert [x["enunciado"] for x in q[3:5]] == ["Pergunta inventada número 4 sobre a nuvem?", "Pergunta inventada número 5 sobre a nuvem?"]
    assert q[2]["alternativas"][3] == "Resposta D da 3."


@precisa_da_fonte
def test_modelo_com_tracos_tira_os_numeros_de_linha_e_junta_o_rotulo_ao_texto(com_tracos):
    lida = verbena.ler_prova(com_tracos, recortar=lambda doc, figura: "x.png")
    assert len(lida["textos"]) == 1
    conteudo = lida["textos"][1][0]
    assert "A nuvem inventada passou devagar sobre a cidade, deixou cair" in conteudo  # sem o "1" e o "2" na frente
    assert conteudo.endswith("que nunca mais passou por ali.")
    assert [x["texto"] for x in lida["questoes"]][:3] == [1, 1, None]


@precisa_da_fonte
def test_modelo_com_tracos_tira_as_secoes_do_quadro_desenhado(com_tracos):
    assert verbena.secoes_do_texto_da_capa(com_tracos) == [(1, 4, "Língua Inventada"), (5, 8, "Conhecimentos Específicos")]
    q = verbena.ler_prova(com_tracos, recortar=lambda doc, figura: "x.png")["questoes"]
    assert [x["secao"] for x in q] == ["Língua Inventada"] * 4 + ["Conhecimentos Específicos"] * 4


@pytest.mark.parametrize("nome, orgao", [
    ("CONCURSO PÚBLICO DA PREFEITURA MUNICIPAL DE MARÉS ALTAS - GO", "Prefeitura de Marés Altas"),
    ("CONCURSO DA PREFEITURA MUNICIPAL DE MARÉS ALTAS - CRONOGRAMA B", "Prefeitura de Marés Altas"),
    ("CONCURSO PÚBLICO DA CÂMARA MUNICIPAL DE NUVENS - GO - 2026", "Câmara Municipal de Nuvens"),
    ("CONCURSO PÚBLICO CIDADE INVENTADA - GUARDA CIVIL MUNICIPAL 2026", "Prefeitura de Cidade Inventada"),
    ("CONCURSO PÚBLICO DA GUARDA MUNICIPAL DA PREFEITURA MUNICIPAL DE VENTOS DE GOIÁS - GO", "Prefeitura de Ventos de Goiás"),
    ("CONCURSO PÚBLICO MUNICIPAL DA CIDADE DE CHUVAS - GO", "Prefeitura de Chuvas"),
    ("CONCURSO TAE UFG - 2026", "Universidade Federal de Goiás - UFG"),
])  # fmt: skip
def test_orgao_pelo_nome_do_concurso(nome, orgao):
    assert verbena.orgao(nome) == orgao


def test_ano_pelo_nome_senao_pelo_site_senao_pela_lista():
    assert verbena.ano("CONCURSO TAE UFG - 2025", MARES, 2024) == 2025
    assert verbena.ano("CONCURSO PÚBLICO DE MARÉS", MARES, 2024) == 2026
    assert verbena.ano("CONCURSO PÚBLICO DE MARÉS", SITE + "concurso-mares/", 2024) == 2024


@pytest.mark.parametrize("arquivo, tipo", [
    ("sistema/provas_gabaritos/gabarito_final/ANALISTA DE MARES.pdf", "gabarito"),
    ("sistema/provas_gabaritos/gabarito_definitivo/analista.pdf", "gabarito"),
    ("sistema/provas_gabaritos/gabarito_preliminar/ANALISTA DE MARES.pdf", None),
    ("sistema/provas_gabaritos/provas/CADERNO-ANALISTA DE MARES.pdf", "prova"),
    ("sistema/provas_gabaritos/prova/analista.pdf", "prova"),
    ("sistema/provas_gabaritos/provas_discursivas/ANALISTA.pdf", None),
    ("sistema/provas_gabaritos/provas/RESPOSTAS ESPERADAS ANALISTA.pdf", None),
    ("sistema/provas_gabaritos/provas/curso_formacao/ANALISTA.pdf", None),
    ("sistema/provas_gabaritos/edital.pdf", None),
    ("sistema/provas_gabaritos/Provas_gabaritos_finais.html", None),
])  # fmt: skip
def test_tipo_do_arquivo_pelo_caminho(arquivo, tipo):
    assert verbena._tipo_do_pdf(MARES + arquivo) == tipo


def _link(caminho, rotulo, base=MARES):
    return f'<a href="{base}sistema/provas_gabaritos/{caminho}" target="_blank">{rotulo}</a>'


FINAIS = f"""<html><head><meta http-equiv="Content-Type" content="text/html; charset=iso-8859-1">
<title>Provas e Gabaritos Finais</title></head><body>
<a href="{MARES}">Início</a> <a href="https://www.cs.ufg.br">Centro de Seleção</a>
<h4>GABARITOS FINAIS</h4>
{_link("gabarito_final/ANALISTA DE MARES.pdf", "Analista de Marés")}
{_link("gabarito_final/AUXILIAR DE ONDAS.pdf", "Auxiliar de Ondas", ANTIGO)}
{_link("gabarito_final/GUARDA DE FAROL TIPOS 1 E 2.pdf", "Guarda de Farol - Tipos 1 e 2")}
<h4>GABARITOS PRELIMINARES</h4>
{_link("gabarito_preliminar/ANALISTA DE MARES.pdf", "Analista de Marés")}
<h4>PROVAS</h4>
{_link("provas/CADERNO-ANALISTA DE MARES.pdf", "Analista de Marés")}
{_link("provas/AUXILIAR DE ONDAS.pdf", "Auxiliar de Ondas", ANTIGO)}
{_link("provas/GUARDA DE FAROL TIPO 1.pdf", "Guarda de Farol - Tipo 1")}
{_link("provas/GUARDA DE FAROL TIPO 2.pdf", "Guarda de Farol - Tipo 2")}
{_link("provas_discursivas/ANALISTA DE MARES.pdf", "Analista de Marés")}
</body></html>"""


def test_pagina_final_junta_prova_e_gabarito_pelo_cargo():
    pares = verbena.ler_pagina(FINAIS, MARES + "sistema/provas_gabaritos/Provas_gabaritos_finais.html")
    assert [(cargo, prova.rsplit("/", 1)[1], gabarito.rsplit("/", 1)[1]) for cargo, prova, gabarito in pares] == [
        ("Analista de Marés", "CADERNO-ANALISTA DE MARES.pdf", "ANALISTA DE MARES.pdf"),
        ("Auxiliar de Ondas", "AUXILIAR DE ONDAS.pdf", "AUXILIAR DE ONDAS.pdf")]  # o farol tem um gabarito para dois tipos  # fmt: skip
    assert "gabarito_final" in pares[0][2] and pares[1][1].startswith(ANTIGO)


def test_mesmo_cargo_em_dois_cronogramas_vai_na_ordem():
    pagina = (_link("gabarito_final/A/ANALISTA.pdf", "Analista") + _link("gabarito_final/B/ANALISTA.pdf", "Analista")
              + _link("provas/A/ANALISTA.pdf", "Analista") + _link("provas/B/ANALISTA.pdf", "Analista"))  # fmt: skip
    pares = verbena.ler_pagina(pagina, MARES)
    assert [(p.split("/")[-2], g.split("/")[-2]) for _, p, g in pares] == [("A", "A"), ("B", "B")]


INICIO = f"""<html><body><h1>Concurso Público da Prefeitura de Marés Altas</h1>
<a href="{MARES}index.php/10-comunicados/182-provas-e-gabaritos-finais.html">Provas e Gabaritos Finais</a>
<a href="{MARES}index.php/10-comunicados/181-provas-e-gabaritos-preliminares.html">Provas e Gabaritos Preliminares</a>
<a href="{MARES}index.php/10-comunicados/183-resultado-final.html">Resultado Final</a>
<a href="{MARES}index.php/10-comunicados/184-provas-e-gabaritos-finais-do-curso-de-formacao.html">Provas e Gabaritos do Curso de Formação</a>
<a href="https://outro.exemplo.br/provas-e-gabaritos">Provas e gabaritos de outro lugar</a>
</body></html>"""
ARTIGO = f'<p>As provas e os gabaritos finais estão disponíveis. <a href="{MARES}sistema/provas_gabaritos/Provas_gabaritos_finais.html">Clique aqui</a></p>'


@pytest.fixture
def site(monkeypatch, pdfs):
    pedidos = []
    paginas = {
        f"{verbena.LISTA}?ano_ps=2026": LISTA_2026.replace("CÂMARA MUNICIPAL DE NUVENS - GO", "PREFEITURA MUNICIPAL DE MARÉS ALTAS - CRONOGRAMA A")
                                                  .replace("CONCURSO TAE UFG - 2026", "CONCURSO PÚBLICO DA PREFEITURA MUNICIPAL DE MARÉS ALTAS - CRONOGRAMA B"),
        f"{verbena.LISTA}?ano_ps=2026&id_ps=9001": f'<a href="{MARES}">Clique aqui para ir direto ao site</a>',
        f"{verbena.LISTA}?ano_ps=2026&id_ps=9004": f'<a href="{MARES}">Clique aqui para ir direto ao site</a>',
        f"{verbena.LISTA}?ano_ps=2026&id_ps=9007": f'<a href="{SITE}2026/concurso-guarda/">Clique aqui para ir direto ao site</a>',
        MARES: INICIO, MARES + "index.php/10-comunicados/182-provas-e-gabaritos-finais.html": ARTIGO,
    }  # fmt: skip
    paginas = {k: v.encode("utf8") for k, v in paginas.items()}
    paginas[MARES + "sistema/provas_gabaritos/Provas_gabaritos_finais.html"] = FINAIS.encode("latin-1")

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco in paginas:
            return paginas[endereco]
        if endereco == SITE + "2026/concurso-guarda/":
            raise urllib.error.URLError("demorou")
        if "AUXILIAR DE ONDAS" in endereco and "provas/" in endereco and not baixar.ja_falhou:
            baixar.ja_falhou = True
            raise urllib.error.HTTPError(endereco, 503, "ocupado", {}, None)
        if "gabarito_final" in endereco:
            return pdfs["gabarito"].read_bytes()
        if endereco.endswith(".pdf"):
            return pdfs["prova"].read_bytes()
        raise AssertionError(f"pedido inesperado: {endereco}")

    baixar.ja_falhou = False
    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


@precisa_da_fonte
def test_coleta_acha_a_pagina_final_pelo_comunicado_e_baixa_os_pares(tmp_path, site):
    totais = verbena.coletar(tmp_path, avisar=lambda m: None, anos=[2026])
    assert totais == {"concursos": 3, "com_provas": 1, "provas": 1, "gabaritos": 2, "falhas": 2, "sem_site": 0}
    ficha = json.loads((tmp_path / "verbena" / "concursos" / "2026-concurso-mares.json").read_text(encoding="utf8"))
    assert ficha["ids"] == [9001, 9004] and ficha["ano"] == 2026  # os dois cronogramas no mesmo site
    assert [l["cargo"] for l in ficha["linhas"]] == ["Analista de Marés", "Auxiliar de Ondas"]
    assert not any(x in p for p in site for x in ("preliminares.html", "resultado", "curso-de-formacao", "outro.exemplo", "provas_discursivas"))
    antes = len(site)
    verbena.coletar(tmp_path, avisar=lambda m: None, anos=[2026])
    assert [p.rsplit("/", 1)[1] for p in site[antes:] if p.endswith(".pdf")] == ["AUXILIAR DE ONDAS.pdf"]  # só o que faltou


@pytest.fixture(scope="module")
def fontes(tmp_path_factory, pdfs):
    fontes = tmp_path_factory.mktemp("concurso") / "fontes"
    pasta = fontes / "verbena" / "pdf" / "2026-concurso-mares"
    (pasta / "gabaritos").mkdir(parents=True)
    (pasta / "CADERNO-ANALISTA_DE_MARES.pdf").write_bytes(pdfs["prova"].read_bytes())
    (pasta / "gabaritos" / "ANALISTA_DE_MARES.pdf").write_bytes(pdfs["gabarito"].read_bytes())
    concurso = {"slug": "2026-concurso-mares", "nome": "CONCURSO PÚBLICO DA PREFEITURA MUNICIPAL DE MARÉS ALTAS - CRONOGRAMA A",
                "url": MARES, "ano": 2026, "ids": [9001], "banca": verbena.BANCA, "fora": [],
                "linhas": [{"cargo": "Analista de Marés",
                            "prova": {"url": "", "arquivo": "pdf/2026-concurso-mares/CADERNO-ANALISTA_DE_MARES.pdf", "baixado": True},
                            "gabarito": {"url": "", "arquivo": "pdf/2026-concurso-mares/gabaritos/ANALISTA_DE_MARES.pdf", "baixado": True}}]}  # fmt: skip
    (fontes / "verbena" / "concursos").mkdir()
    (fontes / "verbena" / "concursos" / "2026-concurso-mares.json").write_text(json.dumps(concurso), encoding="utf8")
    assert verbena.preparar(fontes, avisar=lambda m: None, processos=1) == {"provas": 1, "questoes": 5, "com_gabarito": 1, "sem_texto": 0, "erros": 0}
    return fontes


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert verbena.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "verbena", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 5
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"]) == ("Instituto Verbena/UFG", "Prefeitura de Marés Altas", "Analista de Marés", 2026)
    for numero, letra in inventada.respostas_certas().items():
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == letra
        assert (q["situacao"] == "anulada") is (letra is None)


@precisa_da_fonte
def test_comandos_aceitam_o_verbena(tmp_path, fontes):
    for comando in (["programa.ler_provas", "verbena", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "verbena", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
