"""CEV-UECE: lista de concursos, páginas com eventos, gabarito definitivo dentro do comunicado,
pareamento da prova com a tabela do cargo, leitura e entrada nos dados. Tudo inventado."""

import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import pymupdf
import pytest

from programa.fontes import rede, uece
from programa.regras import bancas, questoes
from testes import prova_uece_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")
SITE = uece.SITE
SUBIR = SITE + "wp-content/uploads/2026/06/"

LISTA = f"""<ul>
<li><a href="{SITE}concurso-vila-inventada-2026/">Concurso Público de Vila Inventada 2026</a></li>
<li><a href="{SITE}2026/06/30/concurso-vila-inventada-2026-2a-parte/">Concurso Público de Vila Inventada 2026 – 2a parte</a></li>
<li><a href="{SITE}selecao-nuvens-2026/">Seleção Pública de Nuvens 2026</a></li>
<li><a href="{SITE}certificacao-gestores/">Processo de Certificação de Gestores Inventados</a></li>
<li><a href="{SITE}professoradjunto2026/">Concurso Professor Adjunto da Funece 2026</a></li>
<li><a href="{SITE}concurso-ventos-2026/">Concurso da Guarda dos Ventos 2026</a></li>
<li><a href="{SITE}wp-admin/">Concurso no painel</a></li>
<li><a href="{SITE}2026/06/01/noticia/">Notícia sobre o vestibular</a></li>
</ul>"""
INICIO = f"""<p><a href="{SITE}concurso-vila-inventada-2026">Concurso Público de Vila Inventada 2026</a></p>
<p><a href="{SITE}">Início</a></p>"""

# A página do concurso: o comunicado com o gabarito definitivo, o preliminar, a prova final do curso
# de formação e os formulários de títulos
PAGINA = f"""<html><head><title>Concurso Público de Vila Inventada 2026 - Comissão Executiva do Vestibular - UECE</title></head>
<body><div class="entry-content">
<p><a href="{SUBIR}comunicado99.2026.pdf"><strong>20/06/2026 (18:30) &#8211; Comunicado Nº 99/2026-CEV/UECE</strong></a></p>
<p>Dispõe sobre o resultado da análise dos recursos e os gabaritos oficiais definitivos e dá outras informações.</p>
<p><a href="{SUBIR}rotulotitulos.pdf">• Rótulo de Identificação de Envelope</a></p>
<hr />
<p><strong>15/06/2026 (10:00) &#8211; Prova Final do Curso de Formação</strong></p>
<p><a href="{SUBIR}provafinalg1.pdf">• Prova Gabarito 1</a></p>
<hr />
<p><strong>01/06/2026 (21:00) &#8211; Comunicado Nº 80/2026</strong></p>
<p>Dispõe sobre a convocação para a prova e dá outras informações.</p>
<p><a href="{SUBIR}comunicado80.2026.pdf">• Comunicado</a></p>
</div></body></html>"""
PAGINA_2 = f"""<html><head><title>Concurso Público de Vila Inventada 2026 – 2a parte - Comissão Executiva do Vestibular</title></head>
<body><div class="entry-content">
<p><strong>31/05/2026 (22:07) &#8211; Provas Objetivas do Concurso</strong></p>
<p><a href="{SUBIR}vila01agenteg1.pdf">01. AGENTE DE NUVENS – GABARITO 1</a></p>
<p><a href="{SUBIR}vila01agenteg2.pdf">01. AGENTE DE NUVENS – GABARITO 2</a></p>
<p><a href="{SUBIR}vila02fiscalg1.pdf">02. FISCAL DE CHUVA – GABARITO 1</a></p>
<p><a href="{SUBIR}vilagabpre.pdf">• Gabarito Oficial Preliminar</a></p>
<p><a href="{SUBIR}vila03praticag1.pdf">03. Prova Prática de Nuvens – Gabarito 1</a></p>
</div></body></html>"""


def test_lista_de_concursos_sem_repetir_e_sem_o_painel():
    paginas = uece.ler_lista(LISTA + INICIO)
    assert [u for u, _ in paginas] == [
        f"{SITE}concurso-vila-inventada-2026/", f"{SITE}2026/06/30/concurso-vila-inventada-2026-2a-parte/",
        f"{SITE}selecao-nuvens-2026/", f"{SITE}certificacao-gestores/", f"{SITE}professoradjunto2026/", f"{SITE}concurso-ventos-2026/",
    ]  # fmt: skip


@pytest.mark.parametrize(
    "nome, concurso",
    [("Concurso Público de Vila Inventada 2026", True), ("Agente Penitenciário – 2a Parte", True), ("Guarda Civil Municipal de Nuvens 2021", True),
     ("Seleção Pública de Nuvens 2026", False), ("Processo de Certificação de Gestores Inventados", False),
     ("Concurso Professor Adjunto da Funece 2026", False), ("Cadastro de Docentes para Banca Examinadora de Aula em Concurso", False)],
)  # fmt: skip
def test_o_que_e_concurso(nome, concurso):
    assert uece.e_concurso(nome) is concurso


def test_as_partes_sao_do_mesmo_concurso_e_o_orgao_vem_do_nome():
    assert uece.grupo("Concurso Tianguá Inventado 2016 – 3a parte") == "Concurso Tianguá Inventado 2016"
    assert uece.grupo("Concurso para Guarda Municipal Inventada – 2013 – 1a parte – B") == "Concurso para Guarda Municipal Inventada – 2013"
    assert uece.orgao("Concurso para Soldado da PMCE 2025") == "Polícia Militar do Ceará - PMCE"
    assert uece.orgao("Concurso Público de Vila Inventada 2026") == "Vila Inventada"


@pytest.mark.parametrize(
    "texto, evento, cargo",
    [("68. ARQUITETO – GABARITO 1", "", "ARQUITETO"), ("14 a 42. AGENTE DE NUVENS – GABARITO 1", "", "AGENTE DE NUVENS"),
     ("Cód 01 – Analista de Nuvens – Gabarito 1", "", "Analista de Nuvens"), ("• GABARITO 1 – LINGUAGENS", "", "LINGUAGENS"),
     ("Prova Objetiva – Gabarito 1", "", ""), ("• Prova de Gabarito 1", "", ""),
     ("• Gabarito 1", "11/01/2015 – Prova para o cargo de Professor de Nuvens • Gabarito 1", "Professor de Nuvens"),
     ("Caderno de Prova – Socioeducador Inventado – Gabarito 1", "", "Socioeducador Inventado")],
)  # fmt: skip
def test_cargo_no_texto_do_link(texto, evento, cargo):
    assert uece.cargo_do_link(texto, evento) == cargo


def test_pagina_com_provas_do_caderno_1_e_comunicados_de_gabarito_definitivo():
    pagina = uece.ler_pagina(PAGINA_2)
    assert pagina["titulo"] == "Concurso Público de Vila Inventada 2026 – 2a parte"
    assert [(p["url"].rsplit("/", 1)[-1], p["cargo"], p["data"]) for p in pagina["provas"]] == [
        ("vila01agenteg1.pdf", "AGENTE DE NUVENS", "2026-05-31"), ("vila02fiscalg1.pdf", "FISCAL DE CHUVA", "2026-05-31")]  # fmt: skip
    pagina = uece.ler_pagina(PAGINA)
    assert pagina["provas"] == []  # a prova final do curso de formação fica de fora
    assert [(c["url"].rsplit("/", 1)[-1], c["data"]) for c in pagina["comunicados"]] == [("comunicado99.2026.pdf", "2026-06-20")]


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("uece")
    return {"prova": inventada.prova(pasta / "prova.pdf"), "comunicado": inventada.comunicado(pasta / "comunicado.pdf")}


def test_gabarito_definitivo_dentro_do_comunicado(pdfs):
    with pymupdf.open(pdfs["comunicado"]) as documento:
        tabelas = uece.ler_gabaritos(documento)
    assert [(t["cargo"], t["gabarito"]) for t in tabelas] == [
        ("CÓDIGO 1: AGENTE DE NUVENS", 1), ("CÓDIGO 1: AGENTE DE NUVENS", 2), ("Fiscal de Chuva", 1),
        ("Professor de Linguagens e Nuvens - Português e Inglês", 1), ("", 1)]  # fmt: skip
    assert tabelas[3]["respostas"][1] == "D" and tabelas[4]["respostas"][1] == "B"  # o sem nome não fica com o nome do de cima
    assert tabelas[0]["respostas"] == inventada.respostas_certas()  # "Nula" é a anulada; a observação não é cargo
    assert tabelas[2]["respostas"] == inventada.respostas_do_fiscal()  # 10 questões em duas filas; o preliminar não vale


@pytest.mark.parametrize(
    "linha, antes, numero, vale",
    [("AGENTE FISCAL - GABARITO DEFINITIVO 1", "AGENTE FISCAL -", "1", True), ("GABARITO Nº 2 – DEFINITIVO", "", "2", True),
     ("Procurador de Nuvens - Gabarito 3 (após recursos)", "Procurador de Nuvens -", "3", True),
     ("GABARITO 1 – PRELIMINAR", "", "1", False), ("FISCAL - GABARITO PRELIMINAR 4", "FISCAL -", "4", False)],
)  # fmt: skip
def test_titulo_da_tabela_do_comunicado(linha, antes, numero, vale):
    titulo = uece._TITULO.search(linha)
    assert (titulo["antes"].strip(), titulo["numero"]) == (antes, numero)
    assert ((titulo["tipo"] or titulo["depois"] or "").upper() != "PRELIMINAR") is vale


@pytest.mark.parametrize(
    "linha, cargo",
    [("PESQUISADOR – RECURSOS AMBIENTAIS – ANÁLISE DE NUVENS COM O USO", True), ("CÓDIGO 6:", True),
     ("PROFESSOR: LÍNGUA INVENTADA CÓDIGO 11", True), ("A RESPOSTA DA QUESTÃO 19 FOI OFICIALMENTE ALTERADA DE A PARA B.", False),
     ("GABARITOS APÓS RECURSOS", False), ("Gabaritos Oficiais Definitivos das Provas do Concurso de Vila Inventada.", False)],
)  # fmt: skip
def test_linha_de_cargo_acima_da_tabela(linha, cargo):
    assert uece._parece_titulo(linha) is cargo


def test_do_comunicado_so_ficam_as_paginas_das_tabelas(pdfs, tmp_path):
    destino = tmp_path / "gabarito.pdf"
    assert uece.guardar_paginas_do_gabarito(pdfs["comunicado"].read_bytes(), destino) == 5
    with pymupdf.open(destino) as guardado:
        texto = "".join(p.get_text() for p in guardado)
        assert guardado.page_count == 2  # a do anexo e a das tabelas dos professores
        assert "GABARITO 1" in texto and "Fulano" not in texto and "01/01/1990" not in texto
    assert uece.guardar_paginas_do_gabarito(pdfs["prova"].read_bytes(), tmp_path / "nada.pdf") == 0
    assert not (tmp_path / "nada.pdf").exists()


def _tabela(cargo, data, letra="A"):
    return {"cargo": cargo, "gabarito": 1, "respostas": {1: letra}, "data": data}


def test_prova_recebe_a_tabela_do_seu_cargo_e_a_do_comunicado_mais_novo():
    tabelas = [_tabela("CÓDIGO 1: AGENTE DE NUVENS", "2026-06-01", "A"), _tabela("FISCAL DE CHUVA", "2026-06-01"),
               _tabela("AGENTE DE NUVENS", "2026-06-20", "B")]  # fmt: skip
    assert uece.gabarito_da_prova({"cargo": "Agente de Nuvens"}, tabelas, 2)["respostas"] == {1: "B"}
    assert uece.gabarito_da_prova({"cargo": "Fiscal de Chuva"}, tabelas, 2)["cargo"] == "FISCAL DE CHUVA"
    assert uece.gabarito_da_prova({"cargo": "Guarda de Ventos"}, tabelas, 2) is None
    assert uece.gabarito_da_prova({"cargo": ""}, tabelas, 2) is None


def test_caderno_de_outro_tipo_recebe_o_gabarito_do_seu_tipo():
    """Quase sempre a banca publica o caderno 1; quando publica outro, o número está no fim do nome do arquivo."""
    tabelas = [{**_tabela("AGENTE DE NUVENS", "2026-06-01", letra), "gabarito": n} for n, letra in ((1, "A"), (2, "B"), (4, "D"))]
    resposta = lambda arquivo: (uece.gabarito_da_prova({"cargo": "Agente de Nuvens", "arquivo": arquivo}, tabelas, 3) or {"respostas": {}})["respostas"].get(1)
    assert [resposta(f"pdf/x/{nome}.pdf") for nome in ("cod01gab4", "agentenuvensg2", "agentenuvensg1", "agentenuvens", "cod04")] == ["D", "B", "A", "A", "A"]
    assert resposta("pdf/x/agentenuvensg3.pdf") is None  # o gabarito 3 não saiu: antes sem gabarito do que com o errado


def test_cargo_escrito_de_outro_jeito_na_tabela():
    tabelas = [_tabela("PROFESSOR DE EDUCAÇÃO BÁSICA NÍVEL II - CIÊNCIAS", "2026-06-01", "A"),
               _tabela("PROFESSOR DE EDUCAÇÃO BÁSICA NÍVEL II - MATEMÁTICA", "2026-06-01", "B"),
               _tabela("ENSINO FUNDAMENTAL DO 6º AO 9º ANO E ENSINO MÉDIO CIÊNCIAS DA NATUREZA", "2026-06-01", "C"),
               _tabela("PROFESSOR DE ENSINO FUNDAMENTAL DO 1º AO 5º ANO", "2026-06-01", "D"),
               _tabela("PROFESSOR DE ENSINO FUNDAMENTAL DO 6º AO 9º ANO – MATEMÁTICA", "2026-06-01", "E")]  # fmt: skip
    resposta = lambda cargo: (uece.gabarito_da_prova({"cargo": cargo}, tabelas, 9) or {"respostas": {}})["respostas"].get(1)
    assert resposta("PEB II – Ciencias") == "A"  # "PEB" por extenso
    assert resposta("CIÊNCIAS DA NATUREZA") == "C"  # o nome curto cabe inteiro no comprido
    assert resposta("Professor de Ensino Fundamental Anos Iniciais (1º ao 5º)") == "D"  # "anos" e "ano"
    assert resposta("Professor de Nuvens") is None


def test_prova_unica_aceita_a_tabela_sem_cargo_e_cargos_empatados_nao_servem():
    assert uece.gabarito_da_prova({"cargo": ""}, [_tabela("", "2026-06-01")], 1) is not None
    empate = [_tabela("PROFESSOR DE NUVENS", "2026-06-01"), _tabela("PROFESSOR DE CHUVA", "2026-06-01")]
    assert uece.gabarito_da_prova({"cargo": "Professor"}, empate, 2) is None


def test_le_a_prova_com_quadro_de_rascunho_e_lista_pouco_recuada(pdfs):
    from programa.fontes import nucepe

    lida = nucepe.ler_prova(pdfs["prova"], recortar=lambda doc, figura: b"")
    assert [q["numero"] for q in lida["questoes"]] == [1, 2, 3, 4, 5]
    assert all(len(q["alternativas"]) == 4 for q in lida["questoes"])
    primeira = lida["questoes"][0]
    assert primeira["enunciado"].startswith("Sobre as nuvens de Vila Inventada")
    assert "1. As nuvens chovem às terças." in primeira["enunciado"]
    assert lida["questoes"][1]["alternativas"][3] == "Quatro."  # o "R A S C U N H O" não entra
    quarta = lida["questoes"][3]
    assert "1. Feira de nuvens;" in quarta["enunciado"] and quarta["alternativas"][1] == "3, 2, 1."  # a lista sem zero não corta


def test_questao_perdida_no_meio_entra_vazia_e_as_seguintes_continuam():
    from types import SimpleNamespace

    from programa.fontes import fgv, nucepe

    def linha(texto, y, pagina=1):
        return SimpleNamespace(texto=texto, simples=texto.replace("**", ""), figura=False, pagina=pagina, coluna=0,
                               x0=43, x1=250, y0=y, y1=y + 9, negrito=texto.startswith("**"), tamanho=9, recuo=None)  # fmt: skip

    itens = [linha("**01.** Primeira pergunta inventada?", 100), linha("A) Sim.", 112), linha("B) Não.", 124),
             linha("texto embaralhado da segunda, sem número", 140),
             linha("**03.** Terceira pergunta inventada?", 160), linha("A) Sim.", 172), linha("B) Não.", 184)]  # fmt: skip
    saida = nucepe._ajustar([(595, 842), (595, 842)])(itens, b"", None)
    assert [i.texto for i in saida if i.texto.startswith("**")] == ["**1.** Primeira pergunta inventada?", "**2.**",
                                                                     "**3.** Terceira pergunta inventada?"]  # fmt: skip
    vazia = next(i for i in saida if i.texto == "**2.**")
    assert fgv._numero_da_questao(vazia, 2) is not None  # a 2 entra vazia, e a leitura segue para a 3


# Coleta com um site de mentira


@pytest.fixture
def site(monkeypatch, pdfs):
    pedidos = []

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco == uece.LISTAS[0]:
            return LISTA.encode()
        if endereco == SITE:
            return INICIO.encode()
        if endereco.endswith("concurso-vila-inventada-2026/"):
            return PAGINA.encode()
        if endereco.endswith("concurso-vila-inventada-2026-2a-parte/"):
            return PAGINA_2.encode()
        if endereco.endswith("concurso-ventos-2026/"):
            raise urllib.error.HTTPError(endereco, 404, "sumiu", {}, None)
        if endereco.endswith("comunicado99.2026.pdf"):
            return pdfs["comunicado"].read_bytes()
        if endereco.endswith("vila02fiscalg1.pdf"):
            raise urllib.error.HTTPError(endereco, 404, "sumiu", {}, None)
        if endereco.endswith(".pdf"):
            return pdfs["prova"].read_bytes()
        raise AssertionError(f"pedido inesperado: {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


def test_coleta_junta_as_partes_e_guarda_so_as_paginas_do_gabarito(tmp_path, site):
    totais = uece.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 2, "com_provas": 1, "provas": 1, "comunicados": 1, "com_gabarito": 1, "falhas": 2, "nao_concurso": 3}
    ficha = json.loads((tmp_path / "uece" / "concursos" / "concurso-publico-de-vila-inventada-2026.json").read_text())
    assert ficha["banca"] == "CEV-UECE" and ficha["nome"] == "Concurso Público de Vila Inventada 2026"
    assert [(p["cargo"], p["baixado"]) for p in ficha["provas"]] == [("AGENTE DE NUVENS", True), ("FISCAL DE CHUVA", False)]
    comunicado = ficha["comunicados"][0]
    assert comunicado["tabelas"] == 5 and comunicado["data"] == "2026-06-20"
    with pymupdf.open(tmp_path / "uece" / comunicado["arquivo"]) as guardado:
        assert guardado.page_count == 2
    assert not any(p.endswith(("g2.pdf", "gabpre.pdf", "provafinalg1.pdf", "praticag1.pdf", "rotulotitulos.pdf", "comunicado80.2026.pdf")) for p in site)
    assert not any("selecao" in p or "certificacao" in p or "professoradjunto" in p for p in site)  # nem abre a página


def test_coleta_retoma_sem_baixar_de_novo(tmp_path, site):
    uece.coletar(tmp_path, avisar=lambda m: None)
    site.clear()
    uece.coletar(tmp_path, avisar=lambda m: None)
    assert [p for p in site if p.endswith(".pdf")] == [SUBIR + "vila02fiscalg1.pdf"]  # só o que falhou


# Leitura e entrada nos dados


def montar(destino):
    """Pasta de fontes com o concurso inventado já baixado: a prova do agente e o comunicado reduzido."""
    fontes = destino / "fontes"
    pdfs = fontes / "uece" / "pdf" / "vila"
    (pdfs / "gabaritos").mkdir(parents=True)
    inventada.prova(pdfs / "vila01agenteg1.pdf")
    uece.guardar_paginas_do_gabarito(inventada.comunicado(destino / "comunicado.pdf").read_bytes(), pdfs / "gabaritos" / "comunicado99.pdf")
    concurso = {"slug": "vila", "nome": "Concurso Público de Vila Inventada 2026", "banca": "CEV-UECE", "paginas": [], "fora": [],
                "provas": [{"url": SUBIR + "vila01agenteg1.pdf", "texto": "01. AGENTE DE NUVENS – GABARITO 1", "cargo": "AGENTE DE NUVENS",
                            "data": "2026-05-31", "arquivo": "pdf/vila/vila01agenteg1.pdf", "baixado": True}],
                "comunicados": [{"url": SUBIR + "comunicado99.2026.pdf", "data": "2026-06-20", "arquivo": "pdf/vila/gabaritos/comunicado99.pdf", "tabelas": 3}]}  # fmt: skip
    (fontes / "uece" / "concursos").mkdir()
    (fontes / "uece" / "concursos" / "vila.json").write_text(json.dumps(concurso), encoding="utf8")
    return fontes


@pytest.fixture(scope="module")
def fontes(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    fontes = montar(tmp_path_factory.mktemp("concurso"))
    assert uece.preparar(fontes, avisar=lambda m: None, processos=1) == {"provas": 1, "questoes": 5, "com_gabarito": 1, "sem_texto": 0, "erros": 0}
    return fontes


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert uece.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "uece", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 5
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"]) == ("CEV-UECE", "Vila Inventada", "Agente de Nuvens", 2026)
    assert prova["externa"] == "uece:pdf/vila/vila01agenteg1.pdf"
    certas = inventada.respostas_certas()
    for numero in certas:
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == certas[numero]
        assert (q["situacao"] == "anulada") is (certas[numero] is None)


@precisa_da_fonte
def test_comandos_aceitam_a_uece(tmp_path, fontes):
    for comando in (["programa.ler_provas", "uece", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "uece", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
    assert "1 prova" in saida.stdout
