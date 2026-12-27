"""NUCEPE-UESPI: coleta, pareamento de prova e gabarito, leitura das provas e entrada nos dados.

Nada aqui usa a rede nem prova de verdade: páginas, prova e gabarito são inventados
(testes/prova_nucepe_em_pdf.py). Critérios de importar.md cobertos, na importação em lote da
NUCEPE-UESPI: 3, 4, 5, 9 e 11.
"""

import json
import subprocess
import sys
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

from programa.fontes import nucepe, rede
from programa.regras import bancas, questoes
from testes import prova_nucepe_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")
SITE = nucepe.SITE
BAIXAR = SITE + "downloads/"

LISTA = f"""<ul>
<li><a href="{SITE}nuvens2026.php">Concurso Público para a Prefeitura Inventada - 2026</a></li>
<li><a href="residencia2026.php">Concurso Público - Residência Médica Inventada 2026</a></li>
<li><a href="{SITE}seletivo2026.php">Processo Seletivo Simplificado Inventado</a></li>
<li><a href="{SITE}substituto2026.php">Concurso Público para Professor Substituto Inventado</a></li>
<li><a href="{SITE}ventos2026.php">Concurso Público para a Guarda dos Ventos - 2026</a></li>
<li><a href="{SITE}nuvens2026.php">de novo</a></li>
<li><a href="https://outro.invalid/fale.php">Fale conosco</a></li>
</ul>"""

# Página de concurso: seções em linhas de tabela e em parágrafos em negrito, um trecho comentado
PAGINA = f"""<table>
<tr><td><strong>Edital</strong></td></tr>
<tr><td><a href="{BAIXAR}nuvens2026/edital_nuvens.pdf">Edital nº 1/2026</a></td></tr>
<tr><td><strong>Prova Escrita Objetiva</strong></td></tr>
<tr><td><a href="{BAIXAR}nuvens2026/Prova_Tipo_A_Agente.pdf">Prova Tipo A - Agente de Nuvens</a></td></tr>
<tr><td><a href="{BAIXAR}nuvens2026/Prova_Tipo_B_Agente.pdf">Prova Tipo B - Agente de Nuvens</a></td></tr>
<tr><td><a href="{BAIXAR}nuvens2026/Prova_Tipo_04_Meteorologia.pdf">Prova Tipo 04 - Perito de Nuvens - Meteorologia</a></td></tr>
<tr><td><a href="{BAIXAR}nuvens2026/Prova_Tipo_A_Fiscal.pdf">Prova Tipo A - Fiscal de Chuva</a></td></tr>
<tr><td><strong>Gabarito Preliminar da Prova Escrita Objetiva</strong></td></tr>
<tr><td><a href="{BAIXAR}nuvens2026/gab_prel_agente.pdf">Agente de Nuvens - Tipo A</a></td></tr>
<tr><td><strong>Gabarito Definitivo da Prova Escrita Objetiva</strong></td></tr>
<tr><td><a href="{BAIXAR}nuvens2026/gab_def_tipoA_agente.pdf">Agente de Nuvens - Tipo A</a></td></tr>
<tr><td><a href="{BAIXAR}nuvens2026/gab_def_tipoB_agente.pdf">Agente de Nuvens - Tipo B</a></td></tr>
<tr><td><a href="{BAIXAR}nuvens2026/GABARITO_DEFINITIVO_TIPO_04_Meteorologia.pdf">Perito de Nuvens - Meteorologia</a></td></tr>
</table>
<p><strong>Prova Escrita Objetiva e Dissertativa</strong></p>
<p><a href="{BAIXAR}nuvens2026/prova_guarda_nuvens2026.pdf">Clique aqui para visualizar</a></p>
<p>Gabarito definitivo da prova do guarda</p>
<p><a href="{BAIXAR}nuvens2026/gabarito_guarda_nuvens2026.pdf">Clique aqui para visualizar</a></p>
<p><strong>Prova Didática</strong> <a href="{BAIXAR}nuvens2026/prova_didatica.pdf">Professor de Nuvens</a></p>
<p><strong>Resultado Final</strong> <a href="{BAIXAR}nuvens2026/resultado.pdf">Resultado</a></p>
<!-- <p><a href="{BAIXAR}nuvens2026/prova_escondida.pdf">Prova escondida</a></p> -->
"""


# Páginas do site


def test_lista_de_paginas_sem_repetir():
    assert nucepe.ler_lista(LISTA) == [
        (f"{SITE}nuvens2026.php", "Concurso Público para a Prefeitura Inventada - 2026"),
        (f"{SITE}residencia2026.php", "Concurso Público - Residência Médica Inventada 2026"),
        (f"{SITE}seletivo2026.php", "Processo Seletivo Simplificado Inventado"),
        (f"{SITE}substituto2026.php", "Concurso Público para Professor Substituto Inventado"),
        (f"{SITE}ventos2026.php", "Concurso Público para a Guarda dos Ventos - 2026"),
    ]


@pytest.mark.parametrize("nome, concurso", [
    ("Concurso Público para a Prefeitura Inventada - 2026", True),
    ("CONCURSO PÚBLICO DA POLÍCIA INVENTADA 2026", True),
    ("Concurso Público - Residência Médica Inventada 2026", False),
    ("Concurso Público para Preceptoria Inventada", False),
    ("Processo Seletivo Simplificado Inventado", False),
    ("Concurso Público para Professor Substituto Inventado", False),
    ("Concurso Público de Remoção de Servidores Inventados", False),
    ("", False),
])  # fmt: skip
def test_o_que_e_concurso(nome, concurso):
    assert nucepe.e_concurso(nome) is concurso


def _links():
    return {nucepe._arquivo(l["url"]): l for l in nucepe.ler_pagina(PAGINA, f"{SITE}nuvens2026.php")}


def test_cada_pdf_com_o_titulo_da_secao_e_sem_o_trecho_comentado():
    links = _links()
    assert links["Prova_Tipo_A_Agente.pdf"]["secao"] == "Prova Escrita Objetiva"
    assert links["gab_def_tipoA_agente.pdf"]["secao"] == "Gabarito Definitivo da Prova Escrita Objetiva"
    assert links["prova_guarda_nuvens2026.pdf"]["secao"] == "Prova Escrita Objetiva e Dissertativa"
    assert links["gabarito_guarda_nuvens2026.pdf"]["secao"] == "Gabarito definitivo da prova do guarda"
    assert links["prova_didatica.pdf"]["secao"] == "Prova Didática"
    assert "prova_escondida.pdf" not in links


def test_o_que_e_prova_e_o_que_e_gabarito():
    tipos = {nome: nucepe.classificar(link) for nome, link in _links().items()}
    assert tipos == {
        "edital_nuvens.pdf": None, "Prova_Tipo_A_Agente.pdf": "prova", "Prova_Tipo_B_Agente.pdf": "prova",
        "Prova_Tipo_04_Meteorologia.pdf": "prova", "Prova_Tipo_A_Fiscal.pdf": "prova",
        "gab_prel_agente.pdf": None,  # preliminar
        "gab_def_tipoA_agente.pdf": "gabarito", "gab_def_tipoB_agente.pdf": "gabarito",
        "GABARITO_DEFINITIVO_TIPO_04_Meteorologia.pdf": "gabarito",
        "prova_guarda_nuvens2026.pdf": "prova",  # a objetiva vem no caderno da dissertativa
        "gabarito_guarda_nuvens2026.pdf": "gabarito",
        "prova_didatica.pdf": None, "resultado.pdf": None,
    }  # fmt: skip


def test_arquivo_sem_nome_de_gabarito_na_secao_do_gabarito_definitivo():
    link = {"url": BAIXAR + "07_perito_de_nuvens_10052026.pdf", "texto": "Perito de Nuvens",
            "secao": "Gabarito Definitivo da Prova Escrita Objetiva"}  # fmt: skip
    assert nucepe.classificar(link) == "gabarito"
    assert nucepe.classificar({**link, "url": BAIXAR + "prova_perito.pdf", "secao": "Gabarito Definitivo"}) == "prova"


@pytest.mark.parametrize("texto, cargo", [
    ("Prova Tipo A - Agente de Nuvens", "Agente de Nuvens"),
    ("Prova Tipo “B” - Agente de Nuvens", "Agente de Nuvens"),
    ("Gabarito Definitivo da Prova Escrita Objetiva de Fiscal de Chuva - Tipo 01", "Fiscal de Chuva"),
    ("Clique aqui para visualizar o gabarito de soldado", "soldado"),
    ("Prova Tipo A", ""),
])  # fmt: skip
def test_cargo_no_texto_do_link(texto, cargo):
    assert nucepe.cargo_do_link(texto) == cargo


def test_tipo_pelo_texto_ou_pelo_nome_do_arquivo():
    assert nucepe.tipo_do_link({"texto": "Prova Tipo “B” - Agente", "url": BAIXAR + "x.pdf"}) == "B"
    assert nucepe.tipo_do_link({"texto": "Perito", "url": BAIXAR + "Prova_Tipo_04_Meteorologia.pdf"}) == "4"
    assert nucepe.tipo_do_link({"texto": "Agente", "url": BAIXAR + "prova_agente.pdf"}) is None


def test_um_tipo_por_cargo_cada_um_com_o_seu_gabarito_definitivo():
    pares = {nucepe._arquivo(p["prova"]["url"]): (p["tipo"], p["gabarito"] and nucepe._arquivo(p["gabarito"]["url"]))
             for p in nucepe.parear(nucepe.ler_pagina(PAGINA, f"{SITE}nuvens2026.php"))}  # fmt: skip
    assert pares == {
        "Prova_Tipo_A_Agente.pdf": ("A", "gab_def_tipoA_agente.pdf"),  # o tipo B são as mesmas questões
        "Prova_Tipo_04_Meteorologia.pdf": ("4", "GABARITO_DEFINITIVO_TIPO_04_Meteorologia.pdf"),  # um cargo, não um tipo
        "Prova_Tipo_A_Fiscal.pdf": ("A", None),  # sem gabarito definitivo
        "prova_guarda_nuvens2026.pdf": (None, "gabarito_guarda_nuvens2026.pdf"),  # o mesmo nome de arquivo
    }


def test_provas_de_pastas_diferentes_nao_se_misturam():
    links = [{"url": BAIXAR + "nuvens2026/Prova_Tipo_A.pdf", "texto": "Prova Tipo A", "secao": "Prova Escrita Objetiva"},
             {"url": BAIXAR + "nuvens2026_1/Prova_Tipo_A.pdf", "texto": "Prova Tipo A", "secao": "Prova Escrita Objetiva"},
             {"url": BAIXAR + "nuvens2026_1/Gabarito_Tipo_A.pdf", "texto": "Gabarito Tipo A", "secao": "Gabarito Definitivo"}]  # fmt: skip
    pares = nucepe.parear(links)
    assert [(p["prova"]["url"].split("/")[-2], p["gabarito"] and p["gabarito"]["url"].split("/")[-2]) for p in pares] == [
        ("nuvens2026", None), ("nuvens2026_1", "nuvens2026_1")]  # fmt: skip


# Coleta


@pytest.fixture
def site(monkeypatch):
    pedidos = []

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco == SITE:
            return LISTA.encode()
        if endereco.endswith("nuvens2026.php"):
            return PAGINA.encode()
        if endereco.endswith("ventos2026.php"):
            raise urllib.error.HTTPError(endereco, 404, "sumiu", {}, None)
        if "Meteorologia" in endereco and "GABARITO" in endereco:
            raise urllib.error.HTTPError(endereco, 404, "sumiu", {}, None)
        if endereco.endswith(".pdf"):
            return b"%PDF-1.4 inventado"
        raise AssertionError(f"pedido inesperado: {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


def test_coleta_baixa_so_provas_com_gabarito_e_nem_abre_o_que_nao_e_concurso(tmp_path, site):
    totais = nucepe.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 1, "com_provas": 1, "provas": 3, "gabaritos": 2, "sem_gabarito": 1, "falhas": 2, "nao_concurso": 3}
    ficha = json.loads((tmp_path / "nucepe" / "concursos" / "nuvens2026.json").read_text())
    assert ficha["banca"] == "NUCEPE-UESPI" and ficha["nome"] == "Concurso Público para a Prefeitura Inventada - 2026"
    assert [(p["cargo"], p["tipo"], p["prova"]["arquivo"], p["gabarito"]["baixado"]) for p in ficha["pares"]] == [
        ("Agente de Nuvens", "A", "pdf/nuvens2026/Prova_Tipo_A_Agente.pdf", True),
        ("Perito de Nuvens - Meteorologia", "4", "pdf/nuvens2026/Prova_Tipo_04_Meteorologia.pdf", False),
        ("", None, "pdf/nuvens2026/prova_guarda_nuvens2026.pdf", True),
    ]  # fmt: skip
    assert ficha["pares"][0]["gabarito"]["arquivo"] == "pdf/nuvens2026/gabaritos/gab_def_tipoA_agente.pdf"
    assert any("sem gabarito" in f["motivo"] for f in ficha["fora"])
    assert not any("residencia" in p or "seletivo" in p or "substituto" in p for p in site)  # nem abre a página
    assert not any(p.endswith(("Tipo_B_Agente.pdf", "Fiscal.pdf", "gab_prel_agente.pdf", "edital_nuvens.pdf")) for p in site)


def test_coleta_retoma_sem_baixar_de_novo(tmp_path, site):
    nucepe.coletar(tmp_path, avisar=lambda m: None)
    site.clear()
    nucepe.coletar(tmp_path, avisar=lambda m: None)
    assert [p for p in site if p.endswith(".pdf")] == [BAIXAR + "nuvens2026/GABARITO_DEFINITIVO_TIPO_04_Meteorologia.pdf"]


# Gabarito


@pytest.fixture(scope="module")
def pasta_inventada(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("nucepe")
    inventada.prova(pasta / "prova.pdf")
    inventada.gabarito(pasta / "gabarito.pdf")
    return pasta


def test_gabarito_com_nula_resposta_alterada_e_cargo_em_duas_linhas(pasta_inventada):
    lido = nucepe.ler_gabarito(pasta_inventada / "gabarito.pdf")
    assert lido == {"respostas": inventada.respostas_certas(), "cargo": "AGENTE DE NUVENS DA PREFEITURA INVENTADA", "tipo": "A"}


def _palavra(x, y, texto):
    return (x, y, x + 6 * len(texto), y + 10, texto)


def test_resposta_de_uma_coluna_nao_vai_para_o_numero_da_outra():
    # 1 e 4 na mesma linha; a resposta do 1 ficou longe dele, mas antes do 4
    palavras = [_palavra(100, 100, "01"), _palavra(200, 101, "B"), _palavra(300, 100, "04"), _palavra(360, 99, "NULA")]
    assert sorted(nucepe._pares_da_tabela(palavras)) == [(1, "B"), (4, None)]
    sem_resposta = [_palavra(100, 100, "01"), _palavra(300, 100, "04"), _palavra(360, 100, "D")]
    assert sorted(nucepe._pares_da_tabela(sem_resposta)) == [(4, "D")]  # o 1 não pega a resposta do 4


def test_gabarito_com_duas_tabelas_diferentes_ou_com_buraco_nao_vale(tmp_path):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    import pymupdf

    um = inventada.gabarito(tmp_path / "um.pdf")
    outro = inventada.gabarito(tmp_path / "outro.pdf", respostas={**inventada.respostas_certas(), 1: "A"}, tipo="B")
    junto = pymupdf.open(um)
    junto.insert_pdf(pymupdf.open(outro))
    junto.save(tmp_path / "junto.pdf")
    assert nucepe.ler_gabarito(tmp_path / "junto.pdf") is None
    com_buraco = {n: "A" for n in (1, 2, 3, 5, 6, 7)}
    assert nucepe.ler_gabarito(inventada.gabarito(tmp_path / "buraco.pdf", respostas=com_buraco)) is None


# Leitura da prova inventada


@pytest.fixture(scope="module")
def lida(pasta_inventada):
    return nucepe.ler_prova(pasta_inventada / "prova.pdf", recortar=lambda doc, figura: f"figura-{round(figura.x0)}")


def _questao(lida, numero):
    return next(q for q in lida["questoes"] if q["numero"] == numero)


def test_le_as_6_questoes_em_ordem_com_5_alternativas(lida):
    assert [q["numero"] for q in lida["questoes"]] == [1, 2, 3, 4, 5, 6]
    assert all(len(q["alternativas"]) == 5 for q in lida["questoes"])
    assert _questao(lida, 6)["alternativas"] == ["Zero.", "Uma.", "Duas.", "Três.", "Quatro."]


def test_capa_instrucoes_e_parte_dissertativa_ficam_de_fora(lida):
    tudo = json.dumps(lida["questoes"], ensure_ascii=False)
    for pedaco in ("Você deve receber", "folha de respostas", "DISSERTATIVA", "formação das nuvens", "RASCUNHO",
                   "CONCURSO PÚBLICO"):  # fmt: skip
        assert pedaco not in tudo
    assert lida["capa"] == {"cargo": "AGENTE DE NUVENS", "data": "2026-05-10"}


def test_lista_numerada_recuada_no_enunciado_nao_e_questao(lida):
    primeira = _questao(lida, 1)
    assert "1. A praça é redonda." in primeira["enunciado"].replace("**", "")
    assert primeira["enunciado"].endswith("Segundo o texto, o relógio da praça")
    assert primeira["alternativas"][2] == "adianta cinco minutos por dia."


def test_ponto_fora_do_negrito_e_numero_sozinho_na_linha(lida):
    assert _questao(lida, 2)["enunciado"].startswith("Considere as afirmações sobre as nuvens")
    assert _questao(lida, 6)["enunciado"].replace("\n", " ") == "Quantas nuvens inventadas cabem numa caixa vazia de chuva?"


def test_lista_a_b_no_enunciado_fica_no_enunciado(lida):
    segunda = _questao(lida, 2)
    assert "a) as nuvens de Vila Inventada são brancas;" in segunda["enunciado"]
    assert segunda["enunciado"].endswith("Assinale a alternativa correta.")
    assert segunda["alternativas"][0] == "Só a afirmação a está correta."


def test_alternativas_maiusculas_e_de_duas_linhas(lida):
    assert _questao(lida, 3)["alternativas"][3] == "Paralização, conforme o uso inventado da gramática de Vila Inventada, que é muito antiga."


def test_numero_da_questao_sem_negrito(lida):
    quarta = _questao(lida, 4)
    assert quarta["enunciado"] == "Quantas sílabas tem a palavra inventada “nuvolário”?"
    assert "Quantas sílabas" not in _questao(lida, 3)["enunciado"]


def test_alternativas_que_perderam_as_letras(lida):
    assert _questao(lida, 5)["alternativas"] == [
        "cinza.", "branca, como todas as outras nuvens inventadas que passam sobre a praça de Vila Inventada no fim da tarde.",
        "azul.", "verde.", "preta."]  # fmt: skip


# Ler e trazer para os dados


def _linha(texto, x0=43, pagina=2, coluna=0, negrito=False):
    simples = texto.replace("**", "")
    return SimpleNamespace(texto=texto, simples=simples, x0=x0, pagina=pagina, coluna=coluna, negrito=negrito, figura=False)


def test_numero_perdido_no_meio_do_texto_nao_toma_o_lugar_das_questoes():
    itens = [_linha("**01.** Leia."), _linha("**02.** Leia."), _linha("**03.** Leia."),
             _linha("Releia o trecho para responder às questões 04 a"), _linha("**06**."),  # o fim da linha de cima
             _linha("**04.** Sobre o trecho"), _linha("**05.** O prefixo"), _linha("**06.** Considere"), _linha("**07.** Marque")]  # fmt: skip
    assert nucepe._questoes_de_verdade(itens) == {0: 1, 1: 2, 2: 3, 5: 4, 6: 5, 7: 6, 8: 7}


def test_numero_sem_negrito_na_outra_coluna_e_erro_de_digitacao_no_numero():
    # a 2 está na coluna da direita, e as vizinhas (1 e 3) na da esquerda; a 4 mostra onde começa a da direita
    itens = [_linha("**01.** Leia."), _linha("2. Sem negrito, na coluna da direita", x0=315, coluna=1),
             _linha("**03.** Leia.", pagina=3), _linha("**04.** Leia.", x0=315, pagina=3, coluna=1),
             _linha("**QUESTÃO 55**", pagina=4, negrito=True), _linha("**06.** Fim.", pagina=4)]  # fmt: skip
    assert nucepe._questoes_de_verdade(itens) == {0: 1, 1: 2, 2: 3, 3: 4, 4: 5, 5: 6}


def montar(destino):
    """Pasta de fontes com um concurso da NUCEPE-UESPI já baixado: a prova do agente e o gabarito."""
    fontes = destino / "fontes"
    pdfs = fontes / "nucepe" / "pdf" / "nuvens2026"
    (pdfs / "gabaritos").mkdir(parents=True)
    inventada.prova(pdfs / "Prova_Tipo_A_Agente.pdf")
    inventada.gabarito(pdfs / "gabaritos" / "gab_def_tipoA_agente.pdf")
    concurso = {"slug": "nuvens2026", "nome": "Concurso Público para a Prefeitura Inventada - 2026", "banca": "NUCEPE-UESPI",
                "url": f"{SITE}nuvens2026.php", "fora": [],
                "pares": [{"cargo": "Agente de Nuvens", "tipo": "A",
                           "prova": {"arquivo": "pdf/nuvens2026/Prova_Tipo_A_Agente.pdf", "baixado": True},
                           "gabarito": {"arquivo": "pdf/nuvens2026/gabaritos/gab_def_tipoA_agente.pdf", "baixado": True}}]}  # fmt: skip
    (fontes / "nucepe" / "concursos").mkdir()
    (fontes / "nucepe" / "concursos" / "nuvens2026.json").write_text(json.dumps(concurso), encoding="utf8")
    return fontes


def test_gabarito_de_outro_tipo_ou_de_outro_cargo_nao_serve(pasta_inventada):
    par = {"cargo": "Agente de Nuvens", "tipo": "A", "prova": {"arquivo": "prova.pdf"}, "gabarito": {"arquivo": "gabarito.pdf", "baixado": True}}
    assert nucepe.gabarito_do_par(pasta_inventada, par)["respostas"] == inventada.respostas_certas()
    assert nucepe.gabarito_do_par(pasta_inventada, {**par, "tipo": "B"}) is None
    assert nucepe.gabarito_do_par(pasta_inventada, {**par, "cargo": "Fiscal de Chuva Forte"}) is None


def test_cargo_escrito_de_outro_jeito_vale_quando_o_arquivo_ou_o_caderno_confirma(pasta_inventada):
    # o link diz "Prof. de Nuvens", o gabarito diz "AGENTE DE NUVENS DA PREFEITURA INVENTADA"
    par = {"cargo": "Prof. Chuva Forte", "tipo": "A", "prova": {"arquivo": "prova.pdf", "url": BAIXAR + "prova_chuva.pdf"},
           "gabarito": {"arquivo": "gabarito.pdf", "url": BAIXAR + "gabarito_chuva.pdf", "baixado": True}}  # fmt: skip
    assert nucepe.gabarito_do_par(pasta_inventada, par) is not None  # o mesmo nome de arquivo
    outro_nome = {**par, "gabarito": {**par["gabarito"], "url": BAIXAR + "gab_def_chuva.pdf"}}
    assert nucepe.gabarito_do_par(pasta_inventada, outro_nome) is None
    inventada.gabarito(pasta_inventada / "caderno4.pdf", tipo="04")
    caderno = {**outro_nome, "tipo": "4", "gabarito": {**outro_nome["gabarito"], "arquivo": "caderno4.pdf"}}
    assert nucepe.gabarito_do_par(pasta_inventada, caderno) is not None  # o mesmo caderno, "Tipo 04"


@pytest.fixture(scope="module")
def fontes(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    fontes = montar(tmp_path_factory.mktemp("concurso"))
    assert nucepe.preparar(fontes, avisar=lambda m: None, processos=1)["com_gabarito"] == 1
    return fontes


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert nucepe.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_pagina_que_deixou_de_ser_concurso_perde_a_leitura(tmp_path):
    fontes = montar(tmp_path)
    nucepe.preparar(fontes, avisar=lambda m: None, processos=1)
    assert bancas.lidas(fontes, "nucepe")
    ficha = fontes / "nucepe" / "concursos" / "nuvens2026.json"
    ficha.write_text(json.dumps({**json.loads(ficha.read_text()), "nome": "Processo Seletivo de Nuvens - 2026"}))
    nucepe.preparar(fontes, avisar=lambda m: None, processos=1)
    assert bancas.lidas(fontes, "nucepe") == []


@precisa_da_fonte
def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "nucepe", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 6
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"]) == (
        "NUCEPE-UESPI", "Prefeitura Inventada", "Agente de Nuvens", 2026)  # fmt: skip
    assert prova["externa"] == "nucepe:pdf/nuvens2026/Prova_Tipo_A_Agente.pdf"
    certas = inventada.respostas_certas()
    for numero in (1, 4, 5, 6):
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == certas[numero]
        assert (q["situacao"] == "anulada") is (certas[numero] is None)


@precisa_da_fonte
def test_comandos_aceitam_a_nucepe(tmp_path, fontes):
    for comando in (["programa.ler_provas", "nucepe", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "nucepe", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
    assert "1 prova" in saida.stdout
