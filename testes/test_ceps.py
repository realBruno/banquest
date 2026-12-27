"""CEPS-UFPA: páginas, coleta, leitura e entrada das provas. Tudo inventado: universidades, cargos,
textos e questões."""

import json
import re
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

from programa.fontes import ceps, rede
from programa.regras import bancas, questoes
from testes import prova_ceps_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")

SITE = "https://ceps.ufpa.br/"

MENU = """<html><body><ul class="menu">
<li><a href="/index.php/ps2027">PS 2027</a></li>
<li><a href="/index.php/tae-ufpa-2026">TAE UFPA 2026</a></li>
<li><a href="/index.php/tae-ufopa-2025">TAE UFOPA 2025</a></li>
<li><a href="/index.php/tae-unifesspa-2014">TAE UNIFESSPA 2014</a></li>
<li><a href="/index.php/resmedica2025">PSRM 2025</a></li>
<li><a href="/index.php/tae-ufpa-2026/88-cat-concursos">TAE UFPA 2026</a></li>
<li><a href="/index.php/docentes-30-2026">Visitante ❱ 30/2026</a></li>
</ul></body></html>"""

CONCURSO = """<html><body><div class="item-page">
<a href="/index.php/tae-ufpa-2026/723-editais-avisos">Editais, anexos, avisos</a>
<a href="/index.php/tae-ufpa-2026/757-cat-provas-gabaritos-tae-ufpa-2026">Provas e Gabaritos</a>
<a href="/index.php/tae-ufpa-2026/726-recursos-tae-ufpa-2026">Recursos administrativos</a>
<a href="/index.php/tae-ufpa-2026/727-resultados-red-obj-prat">Prova Redação / Objetiva / Prática</a>
<a href="/index.php/ps2027">PS 2027</a>
</div></body></html>"""

CATEGORIA = """<html><body><div class="item-page">
<a href="/index.php/tae-ufpa-2026/757-cat-provas-gabaritos-tae-ufpa-2026/1460-provas-gabaritos-tae-ufpa2026">TAE UFPA 2026 - Provas e gabaritos por cargos</a>
</div></body></html>"""

PASTA_DOS_PDFS = "/images/conteudo/ConcursoPublico/ufpa2026/provas%20gabaritos/"

ARTIGO = f"""<html><body><nav><a href="/index.php/menu">Menu</a></nav>
<div class="item-page taeUfpa2026">
<h2>TAE UFPA 2026 - Provas e gabaritos por cargos</h2>
<p>Publicado: Segunda, 07 de Agosto de 2026, 16h00 | Acessos: 123</p>
<p>Estão publicados os gabaritos oficiais definitivos do concurso TAE UFPA 2026.</p>
<p><strong>Cargos Nível D (Médio)</strong></p>
<p>Técnico de Marés</p>
<p><a href="{PASTA_DOS_PDFS}nivel_d/provas/TECNICO%20DE%20MARES.pdf">Boletim de questões</a><br>
<a href="{PASTA_DOS_PDFS}nivel_d/gabarito/GABARITO%20PRELIMINAR%20MARES.pdf">Gabarito preliminar</a> (07/08/26 - 16h)<br>
<a href="{PASTA_DOS_PDFS}nivel_d/gabarito/definitivo/GABARITO_DEFINITIVO_MARES.pdf">Gabarito definitivo</a> (21/08/26 - 17h)</p>
<p>Técnico de Laboratório / Área: Ondas</p>
<p><a href="{PASTA_DOS_PDFS}nivel_d/provas/TEC%20LAB%20ONDAS.pdf">Boletim de questões</a><br>
<a href="{PASTA_DOS_PDFS}nivel_d/gabarito/GABARITO%20PRELIMINAR%20ONDAS.pdf">Gabarito preliminar</a></p>
<p>Técnico em Audiovisual Inventado</p>
<p><a href="{PASTA_DOS_PDFS}nivel_d/provas/PROVA%20PRATICA%20AUDIOVISUAL.pdf">Prova prática</a><br>
<a href="{PASTA_DOS_PDFS}nivel_d/gabarito/definitivo/RESULTADO.pdf">Resultado definitivo da prova prática</a></p>
<p><strong>Cargos Nível E (Superior)</strong></p>
<p>ANALISTA DE CORRENTEZAS</p>
<p><a href="{PASTA_DOS_PDFS}nivel_e/povas/101.pdf">Boletim de questões</a><br>
<a href="{PASTA_DOS_PDFS}nivel_e/gabarito/preliminar/101.pdf">Gabarito preliminar</a><br>
<a href="{PASTA_DOS_PDFS}nivel_e/gabarito/definitivo/101.pdf">Gabarito definitivo</a></p>
<p>registrado em: <a href="/index.php/tae-ufpa-2026">TAE UFPA 2026</a></p>
</div>
<footer><a href="/index.php/regimento">Regimento</a></footer></body></html>"""


def test_concursos_de_tecnicos_no_menu():
    assert ceps.concursos_do_menu(MENU) == [("tae-ufpa-2026", "ufpa", 2026), ("tae-ufopa-2025", "ufopa", 2025),
                                            ("tae-unifesspa-2014", "unifesspa", 2014)]  # fmt: skip


def test_paginas_de_provas_do_concurso():
    assert ceps.paginas_de_provas(CONCURSO, SITE + "index.php/tae-ufpa-2026", "tae-ufpa-2026") == [
        SITE + "index.php/tae-ufpa-2026/757-cat-provas-gabaritos-tae-ufpa-2026"]  # sem recursos nem resultados


def test_cada_prova_com_seu_gabarito_definitivo():
    linhas = ceps.ler_pagina(ARTIGO, SITE + "index.php/tae-ufpa-2026/757-x/1460-y")
    assert [(l["cargo"], l["prova"].rsplit("/", 1)[1], l["gabarito"].rsplit("/", 2)[1:]) for l in linhas] == [
        ("Técnico de Marés", "TECNICO%20DE%20MARES.pdf", ["definitivo", "GABARITO_DEFINITIVO_MARES.pdf"]),
        ("ANALISTA DE CORRENTEZAS", "101.pdf", ["definitivo", "101.pdf"]),
    ]  # Ondas só tem o preliminar; a prova prática fica de fora
    assert linhas[0]["prova"] == SITE + PASTA_DOS_PDFS.lstrip("/") + "nivel_d/provas/TECNICO%20DE%20MARES.pdf"


def _pdf(texto):
    import pymupdf

    documento = pymupdf.open()
    documento.new_page().insert_text((72, 72), texto)
    return documento.tobytes()


@pytest.fixture
def site(monkeypatch):
    pedidos = []
    paginas = {SITE: MENU, SITE + "index.php/tae-ufpa-2026": CONCURSO,
               SITE + "index.php/tae-ufpa-2026/757-cat-provas-gabaritos-tae-ufpa-2026": CATEGORIA,
               SITE + "index.php/tae-ufpa-2026/757-cat-provas-gabaritos-tae-ufpa-2026/1460-provas-gabaritos-tae-ufpa2026": ARTIGO,
               SITE + "index.php/tae-ufopa-2025": "<html><div class='item-page'>Nada ainda.</div></html>"}  # fmt: skip

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco in paginas:
            return paginas[endereco].encode()
        if endereco.endswith("tae-unifesspa-2014"):
            raise urllib.error.URLError("demorou")
        if endereco.endswith("101.pdf") and "povas" in endereco:
            raise urllib.error.HTTPError(endereco, 404, "sumiu", {}, None)
        if endereco.endswith(".pdf"):
            return _pdf("gabarito" if "GABARITO" in endereco or "definitivo" in endereco else "prova")
        raise AssertionError(f"pedido inesperado: {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


def test_coleta_baixa_provas_e_gabaritos_definitivos(tmp_path, site):
    totais = ceps.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 3, "com_provas": 1, "provas": 1, "gabaritos": 2, "falhas": 1}
    ficha = json.loads((tmp_path / "ceps" / "concursos" / "tae-ufpa-2026.json").read_text(encoding="utf8"))
    assert (ficha["nome"], ficha["sigla"], ficha["ano"]) == ("Universidade Federal do Pará - UFPA", "UFPA", 2026)
    assert [l["cargo"] for l in ficha["linhas"]] == ["Técnico de Marés", "ANALISTA DE CORRENTEZAS"]
    assert ficha["linhas"][0]["prova"]["arquivo"] == "pdf/tae-ufpa-2026/TECNICO_DE_MARES.pdf"
    assert ficha["linhas"][0]["gabarito"]["arquivo"] == "pdf/tae-ufpa-2026/gabaritos/GABARITO_DEFINITIVO_MARES.pdf"
    assert ficha["linhas"][1]["gabarito"]["arquivo"] == "pdf/tae-ufpa-2026/gabaritos/101-2.pdf"  # mesmo nome da prova
    assert not any(re.search(r"recurso|resultado|PRELIMINAR|preliminar|PRATICA", p) for p in site)
    antes = len(site)
    ceps.coletar(tmp_path, avisar=lambda m: None)
    assert [p for p in site[antes:] if p.endswith(".pdf")] == [SITE + PASTA_DOS_PDFS.lstrip("/") + "nivel_e/povas/101.pdf"]



@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("ceps")
    return {"prova": inventada.prova(pasta / "prova.pdf"), "gabarito": inventada.gabarito(pasta / "gabarito.pdf")}


@precisa_da_fonte
def test_prova_sem_capa_sem_cabecalho_e_sem_redacao(pdfs):
    lida = ceps.ler_prova(pdfs["prova"], recortar=lambda doc, figura: "x.png")
    q = lida["questoes"]
    assert [x["numero"] for x in q] == [1, 2, 3, 4, 5]  # as instruções numeradas da capa e as linhas da redação não
    assert all(len(x["alternativas"]) == 5 for x in q)
    assert [x["secao"] for x in q] == ["Língua portuguesa"] * 2 + ["Conhecimentos específicos"] * 3
    assert q[0]["enunciado"] == "Segundo o texto, a maré inventada sobe"  # sem o cabeçalho e sem o "MARQUE..."
    assert q[1]["alternativas"][4] == "a maré baixa."  # sem o cabeçalho da página seguinte
    assert q[4]["alternativas"][4] == "Quatro."  # sem a proposta de redação
    assert q[0]["texto"] == q[1]["texto"] == 1 and q[2]["texto"] is None
    texto = lida["textos"][1][0]
    assert texto.startswith("Leia atentamente o texto a seguir, para responder às questões de 1 a 2. A maré inventada")
    assert "SECRETARIA INVENTADA DAS MARÉS" in texto and not re.search(r"\b0[1-4]\b", texto)  # sem os números de linha


@pytest.fixture(scope="module")
def modelos(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("ceps-modelos")
    return {"antiga": inventada.prova_antiga(pasta / "antiga.pdf"), "nova": inventada.prova_nova(pasta / "nova.pdf")}


@precisa_da_fonte
def test_modelo_antigo_capa_no_quadro_e_texto_sem_aviso(modelos):
    lida = ceps.ler_prova(modelos["antiga"], recortar=lambda doc, figura: "x.png")
    q = lida["questoes"]
    assert [x["numero"] for x in q] == [1, 2, 3, 4]  # as instruções da capa ("8 Instrução...") não
    assert "Instrução inventada" not in json.dumps(lida, ensure_ascii=False)
    assert [x["secao"] for x in q] == ["Língua portuguesa (conhecimentos básicos)"] * 2 + ["Conhecimentos específicos"] * 2
    assert q[0]["enunciado"] == "Segundo o texto, a maré inventada sobe" and q[0]["texto"] == q[1]["texto"] == 1
    assert lida["textos"][1][0] == (
        "**A MARÉ DE PAPEL**\nA maré inventada sobe duas vezes por dia na baía de faz de conta, onde ninguém mora de verdade. "
        "Os pescadores de mentira esperam a lua cheia. Ninguém sabe ao certo de onde vem tanta água inventada, nem para onde "
        "ela vai depois. Dizem que volta todo dia, pontualmente.\nAutor Inventado. Livro de Papel. Adaptado."
    )  # sem os números de linha, soltos ou grudados, e o título fica no texto, não na seção


@precisa_da_fonte
def test_modelo_antigo_codigo_numerado_fica_como_esta(modelos):
    q = ceps.ler_prova(modelos["antiga"], recortar=lambda doc, figura: "x.png")["questoes"]
    assert "\n1 x = 0\n2 y = 1\n3 enquanto x < 3:\n4 " in q[2]["enunciado"] and q[2]["alternativas"] == ["0", "1", "2", "3", "4"]


@precisa_da_fonte
def test_modelo_novo_numero_sem_negrito_e_secao_sem_negrito(modelos):
    lida = ceps.ler_prova(modelos["nova"], recortar=lambda doc, figura: "x.png")
    q = lida["questoes"]
    assert [x["numero"] for x in q] == list(range(1, 15))  # o número da página ("**2**" no pé) não
    assert all(x["alternativas"] == [f"Resposta {letra} da {x['numero']}." for letra in "ABCDE"] for x in q)
    assert [x["secao"] for x in q] == ["Língua portuguesa (nível d)"] * 8 + ["Conhecimentos específicos (nível d)"] * 6
    assert q[0]["enunciado"] == "Pergunta inventada número 1 sobre a maré?"
    assert q[9]["enunciado"] == "Pergunta inventada número 10, que é comprida e continua na linha de baixo, recuada."
    assert q[11]["enunciado"] == "Sobre a maré inventada, considere as afirmativas.\nI. Ela sobe.\nII. Ela desce."
    assert q[12]["enunciado"] == "Pergunta inventada número 13 sobre a maré?"  # "**__13__**": negrito e sublinhado


@precisa_da_fonte
def test_gabarito_com_resposta_retificada_em_duas_linhas(tmp_path):
    caminho = inventada.gabarito_retificado(tmp_path / "gabarito.pdf")
    assert ceps.gabarito_definitivo(caminho) == inventada.respostas_do_retificado()


@precisa_da_fonte
def test_gabarito_definitivo_com_anulada(pdfs):
    assert ceps.gabarito_definitivo(pdfs["gabarito"]) == inventada.respostas_certas()


@pytest.fixture(scope="module")
def fontes(tmp_path_factory, pdfs):
    fontes = tmp_path_factory.mktemp("concurso") / "fontes"
    pasta = fontes / "ceps" / "pdf" / "tae-ufpa-2026"
    (pasta / "gabaritos").mkdir(parents=True)
    (pasta / "TECNICO_DE_MARES.pdf").write_bytes(pdfs["prova"].read_bytes())
    (pasta / "gabaritos" / "GABARITO_DEFINITIVO_MARES.pdf").write_bytes(pdfs["gabarito"].read_bytes())
    concurso = {"slug": "tae-ufpa-2026", "nome": "Universidade Federal do Pará - UFPA", "sigla": "UFPA", "ano": 2026, "url": "",
                "banca": ceps.BANCA, "fora": [],
                "linhas": [{"cargo": "Técnico de Marés",
                            "prova": {"url": "", "arquivo": "pdf/tae-ufpa-2026/TECNICO_DE_MARES.pdf", "baixado": True},
                            "gabarito": {"url": "", "arquivo": "pdf/tae-ufpa-2026/gabaritos/GABARITO_DEFINITIVO_MARES.pdf", "baixado": True}}]}  # fmt: skip
    (fontes / "ceps" / "concursos").mkdir()
    (fontes / "ceps" / "concursos" / "tae-ufpa-2026.json").write_text(json.dumps(concurso), encoding="utf8")
    assert ceps.preparar(fontes, avisar=lambda m: None, processos=1) == {"provas": 1, "questoes": 5, "com_gabarito": 1, "sem_texto": 0, "erros": 0}
    return fontes


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert ceps.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "ceps", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 5
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"]) == ("CEPS-UFPA", "Universidade Federal do Pará", "Técnico de Marés", 2026)
    for numero, letra in inventada.respostas_certas().items():
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == letra
        assert (q["situacao"] == "anulada") is (letra is None)


@precisa_da_fonte
def test_comandos_aceitam_o_ceps(tmp_path, fontes):
    for comando in (["programa.ler_provas", "ceps", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "ceps", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
    assert "1 prova" in saida.stdout
