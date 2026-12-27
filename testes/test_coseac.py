"""COSEAC-UFF: páginas de provas pelo mapa do site, tabela com a prova e o gabarito final, leitura e
entrada nos dados. Tudo inventado."""

import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

from programa.fontes import coseac, rede
from programa.regras import bancas, questoes
from testes import prova_coseac_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")
SITE = coseac.SITE
SUBIR = SITE + "wp-content/uploads/2026/03/"

MAPA = [SITE + s + "/" for s in (
    "femar-2026-provas", "uff2026-provas", "pmnsmf2026provas", "trm2026-provas", "trm2026-provasanteriores", "fmc2026-1-provas",
    "coremu2026-provas", "faetec-2026-1-provas", "coluni-2026-provas", "the2026-provas", "passaporte-universitario-2026-provas",
    "concurso-uff-2026-provas-e-gabaritos-do-dia-16-4", "pss-mares-2026-provas")]  # fmt: skip

FEMAR = f"""<html><head><title>FEMAR 2026-Provas | COSEAC</title></head><body>
<h3><strong>Concurso da Fundação Inventada de Marés &#8211; FEMAR &#8211; Edital 1/2026</strong></h3>
<table>
<tr><td><h5><strong>Emprego</strong></h5></td><td><h5><strong>Prova</strong></h5></td>
<td><h5><strong>Gabarito Final(após recursos)</strong></h5></td><td><h5><strong>Respostas dos Recursos</strong></h5></td></tr>
<tr><td><h5>Analista de Marés</h5></td><td><h5><a href="/wp-content/uploads/2026/03/Prova_Analista_de_Mares.pdf">Prova em PDF</a></h5></td>
<td><h5><a href="/wp-content/uploads/2026/03/Gabarito_Final_Analista_de_Mares.pdf">Gabarito Final em PDF</a></h5></td>
<td><h5><a href="/wp-content/uploads/2026/03/RespostaRecurso_Analista_de_Mares.pdf">Resposta do Recurso em PDF</a></h5></td></tr>
<tr><td><h5>Auxiliar de Ondas</h5></td><td><h5><a href="/wp-content/uploads/2026/03/Prova_Auxiliar_de_Ondas.pdf">Prova em PDF</a></h5></td>
<td><h5><a href="/wp-content/uploads/2026/03/Gabarito_Final_Auxiliar_de_Ondas.pdf">Gabarito Final em PDF</a></h5></td><td></td></tr>
</table></body></html>"""

UFF = f"""<html><body><h4><strong>Concurso Público para cargos técnico-administrativos &#8211; 2026</strong></h4>
<table><tr class="row-1"><th>Cargo</th><th>Nível de Classificação</th><th>Prova</th><th>Gabarito</th></tr>
<tr><td><strong>Biólogo Inventado</strong></td><td><strong>E</strong></td>
<td><a href="{SUBIR}UFF_Edital_2026_BIOLOGO.pdf" title="Prova - Biólogo"><p>Prova - Biólogo</p></a></td>
<td><a href="{SUBIR}UFF_2026_gabarito_preliminar_Biologo.pdf"><p>Gabarito Preliminar - Biólogo</p></a></td></tr>
<tr><td><strong>Contador Inventado</strong></td><td><strong>E</strong></td>
<td><a href="{SUBIR}UFF_Edital_2026_CONTADOR.pdf" title="Prova - Contador"><p>Prova - Contador</p></a></td>
<td><a href="{SUBIR}UFF_2026_gabarito_Contador.pdf"><p>Gabarito Final - Contador</p></a></td></tr>
</table></body></html>"""

FAZENDA = f"""<html><body><h4><strong>Concurso Público da Secretaria Inventada de Fazenda &#8211; cargo de Contador de Conchas &#8211; Edital 1/2026</strong></h4>
<table><tr><td><a href="{SUBIR}SMF_2026_Contador_ProvaObjetiva.pdf">Prova Objetiva em PDF</a></td>
<td><a href="{SUBIR}SMF_2026_Respostarecurso_GABARITO.pdf">Gabarito Final em PDF</a></td>
<td><a href="{SUBIR}SMF_2026_Contador_ProvaDiscursiva.pdf">Prova Discursiva em PDF</a></td></tr>
<tr><td>Administração Pública</td><td><a href="{SUBIR}SMF_2026_Recurso_Adm.pdf">Respostas dos recursos</a></td></tr></table>
</body></html>"""

PSS = """<html><body><h4><strong>Processo Seletivo Simplificado de Marés &#8211; Edital 4/2026</strong></h4>
<table><tr><td>Cargo</td><td>Prova</td><td>Gabarito Final</td></tr>
<tr><td>Enfermeiro</td><td><a href="/x/PSS_ENFERMEIRO.pdf"> </a></td><td><a href="/x/PSS_ENFERMEIRO_GABARITO_FINAL.pdf"> </a></td></tr></table>
</body></html>"""


def test_paginas_de_provas_so_dos_concursos():
    assert coseac.paginas_de_provas(MAPA) == [SITE + "femar-2026-provas/", SITE + "uff2026-provas/", SITE + "pmnsmf2026provas/",
                                              SITE + "pss-mares-2026-provas/"]  # fmt: skip


def test_tabela_com_o_gabarito_final_de_cada_cargo():
    linhas = coseac.ler_pagina(FEMAR, SITE + "femar-2026-provas/")
    assert [(l["cargo"], l["prova"].rsplit("/", 1)[-1], l["gabarito"].rsplit("/", 1)[-1]) for l in linhas] == [
        ("Analista de Marés", "Prova_Analista_de_Mares.pdf", "Gabarito_Final_Analista_de_Mares.pdf"),
        ("Auxiliar de Ondas", "Prova_Auxiliar_de_Ondas.pdf", "Gabarito_Final_Auxiliar_de_Ondas.pdf")]  # fmt: skip
    assert coseac.titulo_da_pagina(FEMAR) == "Concurso da Fundação Inventada de Marés – FEMAR – Edital 1/2026"


def test_gabarito_preliminar_nao_serve_e_edital_no_nome_da_prova_nao_atrapalha():
    (linha,) = coseac.ler_pagina(UFF, SITE + "uff2026-provas/")
    assert (linha["cargo"], linha["prova"]) == ("Contador Inventado", SUBIR + "UFF_Edital_2026_CONTADOR.pdf")


def test_cargo_unico_sem_tabela_de_cargos():
    (linha,) = coseac.ler_pagina(FAZENDA, SITE + "pmnsmf2026provas/")
    assert linha["prova"].endswith("ProvaObjetiva.pdf") and linha["gabarito"].endswith("Respostarecurso_GABARITO.pdf")
    assert coseac.cargo_do_titulo(coseac.titulo_da_pagina(FAZENDA)) == "Contador de Conchas"


@pytest.mark.parametrize("arquivo, cargo", [("ConcursoSMF_2026_Contador_ProvaObjetiva.pdf", "Contador"),
                                            ("PMN_2026_AnalistaDeConchas-Prova.pdf", "Analista De Conchas")])  # fmt: skip
def test_cargo_pelo_nome_do_arquivo(arquivo, cargo):
    assert coseac.cargo_do_arquivo(SUBIR + arquivo) == cargo


def test_titulo_sem_a_palavra_concurso():
    pagina = "<h4><strong>Provas</strong></h4><h4>Secretaria Inventada de Conchas &#8211; 2026</h4><h5>Prova</h5>"
    assert coseac.titulo_da_pagina(pagina) == "Secretaria Inventada de Conchas – 2026"


@pytest.mark.parametrize("slug, titulo, orgao, ano", [
    ("femar-2023-provas", "Concurso da Fundação Estatal de Saúde de Maricá – FEMAR – Edital 1/2023", "Fundação Estatal de Saúde de Maricá - FEMAR", 2023),
    ("concurso-uff-2025-provas", "Concurso UFF 2025", "Universidade Federal Fluminense - UFF", 2025),
    ("pmn-fme-2023-provas", "Concurso da FME", "Fundação Municipal de Educação de Niterói - FME", 2023),
    ("seaprj2024-provas", "Concurso para Inspetor de Polícia Penal", "Secretaria de Estado de Administração Penitenciária do Rio de Janeiro - SEAP/RJ", 2024),
])  # fmt: skip
def test_orgao_e_ano(slug, titulo, orgao, ano):
    assert coseac.orgao(slug, titulo) == orgao
    assert coseac.ano(slug, titulo) == ano


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("coseac")
    return {"prova": inventada.prova(pasta / "prova.pdf"), "gabarito": inventada.gabarito(pasta / "gabarito.pdf")}


@precisa_da_fonte
def test_prova_sem_capa_sem_numeros_de_linha_e_com_secoes(pdfs):
    lida = coseac.ler_prova(pdfs["prova"], recortar=lambda doc, figura: "x.png")
    q = lida["questoes"]
    assert [x["numero"] for x in q] == [1, 2, 3, 4, 5]
    assert all(len(x["alternativas"]) == 5 for x in q)
    assert q[0]["alternativas"][1] == "devagar." and q[4]["alternativas"][4] == "Dourada."  # sem "****" e sem o rascunho
    assert q[3]["alternativas"][2] == "O que aparece nas linhas 3 e 4 do Texto 1)"
    assert q[4]["enunciado"] == "**“Água inventada”** é de que cor?"
    assert [x["secao"] for x in q] == ["Língua Portuguesa"] * 2 + ["Conhecimentos Específicos"] * 3
    texto = lida["textos"][q[0]["texto"]][0]
    assert "O pescador contou as ondas uma a uma" in texto and "e o mar apagou todos eles sem pressa." in texto
    assert not any(n in texto.replace("\n", " ").split() for n in ("5", "10", "15", "**5**", "**10**"))
    assert "Confira se o caderno" not in str(lida)


@precisa_da_fonte
def test_gabarito_final_em_duas_colunas(pdfs):
    assert coseac.gabarito_final(pdfs["gabarito"]) == inventada.respostas_certas()


@precisa_da_fonte
def test_gabarito_que_diz_preliminar_nao_serve(tmp_path):
    assert coseac.gabarito_final(inventada.gabarito(tmp_path / "g.pdf", titulo="GABARITO PRELIMINAR")) is None


@precisa_da_fonte
def test_prova_em_colunas_sem_negrito_nos_numeros(tmp_path):
    lida = coseac.ler_prova(inventada.prova_em_colunas(tmp_path / "p.pdf"), recortar=lambda doc, figura: "x.png")
    q = lida["questoes"]
    assert [x["numero"] for x in q] == [1, 2, 3, 4, 5]  # o "03" no alto da coluna e o "05" fora de ordem
    assert all(len(x["alternativas"]) == 5 for x in q)
    assert q[0]["enunciado"] == "O vento inventado sopra de onde?"  # sem a capa e sem o "BLOCO 1"
    assert {x["secao"] for x in q} == {"Conhecimentos inventados"}
    assert q[2]["alternativas"][3] == ("Depende da direção da serra e da hora em que a tempestade inventada "
                                        "começou, segundo o texto.")  # continua na página seguinte  # fmt: skip
    assert q[2]["alternativas"][4] == "Cem nós."
    assert q[3]["alternativas"] == ["Norte.", "Sul.", "Leste.", "Oeste.", "Nenhuma."]  # duas por linha
    assert q[4]["enunciado"] == "De que cor é o vento inventado?"
    assert q[4]["alternativas"][4] == "Laranja."  # sem o "3" do pé da página


@precisa_da_fonte
def test_gabarito_com_anuladas_e_alterada_nas_notas(tmp_path):
    assert coseac.gabarito_final(inventada.gabarito_com_notas(tmp_path / "g.pdf")) == inventada.respostas_com_notas()


@pytest.fixture
def site(monkeypatch, pdfs):
    pedidos = []
    paginas = {coseac.MAPA: f"<sitemapindex><sitemap><loc>{SITE}wp-sitemap-posts-page-1.xml</loc></sitemap>"
                            f"<sitemap><loc>{SITE}wp-sitemap-users-1.xml</loc></sitemap></sitemapindex>",
               SITE + "wp-sitemap-posts-page-1.xml": "<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in MAPA) + "</urlset>",
               SITE + "femar-2026-provas/": FEMAR, SITE + "uff2026-provas/": UFF, SITE + "pss-mares-2026-provas/": PSS}  # fmt: skip

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco in paginas:
            return paginas[endereco].encode()
        if endereco.endswith("pmnsmf2026provas/"):
            raise urllib.error.URLError("demorou")
        if endereco.endswith("Prova_Auxiliar_de_Ondas.pdf"):
            raise urllib.error.HTTPError(endereco, 404, "sumiu", {}, None)
        if "Gabarito" in endereco:
            return pdfs["gabarito"].read_bytes()
        if endereco.endswith(".pdf"):
            return pdfs["prova"].read_bytes()
        raise AssertionError(f"pedido inesperado: {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


@precisa_da_fonte
def test_coleta_baixa_provas_e_gabaritos_finais(tmp_path, site):
    totais = coseac.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 2, "com_provas": 2, "provas": 2, "gabaritos": 3, "falhas": 2, "nao_concurso": 1}
    ficha = json.loads((tmp_path / "coseac" / "concursos" / "femar-2026-provas.json").read_text(encoding="utf8"))
    assert [l["cargo"] for l in ficha["linhas"]] == ["Analista de Marés", "Auxiliar de Ondas"]
    assert not any("users" in p or "PSS_" in p or "RespostaRecurso" in p for p in site)
    antes = len(site)
    coseac.coletar(tmp_path, avisar=lambda m: None)
    assert [p for p in site[antes:] if p.endswith(".pdf")] == [SUBIR + "Prova_Auxiliar_de_Ondas.pdf"]  # só o que faltou


@pytest.fixture(scope="module")
def fontes(tmp_path_factory, pdfs):
    fontes = tmp_path_factory.mktemp("concurso") / "fontes"
    pasta = fontes / "coseac" / "pdf" / "femar-2026-provas"
    (pasta / "gabaritos").mkdir(parents=True)
    (pasta / "Prova_Analista_de_Mares.pdf").write_bytes(pdfs["prova"].read_bytes())
    (pasta / "gabaritos" / "Gabarito_Final_Analista_de_Mares.pdf").write_bytes(pdfs["gabarito"].read_bytes())
    concurso = {"slug": "femar-2026-provas", "nome": "Concurso da Fundação Estatal de Saúde de Maricá – FEMAR – Edital 1/2026", "url": "",
                "banca": coseac.BANCA, "fora": [],
                "linhas": [{"cargo": "Analista de Marés",
                            "prova": {"url": SUBIR + "Prova_Analista_de_Mares.pdf", "arquivo": "pdf/femar-2026-provas/Prova_Analista_de_Mares.pdf", "baixado": True},
                            "gabarito": {"url": "", "arquivo": "pdf/femar-2026-provas/gabaritos/Gabarito_Final_Analista_de_Mares.pdf", "baixado": True}}]}  # fmt: skip
    (fontes / "coseac" / "concursos").mkdir()
    (fontes / "coseac" / "concursos" / "femar-2026-provas.json").write_text(json.dumps(concurso), encoding="utf8")
    assert coseac.preparar(fontes, avisar=lambda m: None, processos=1) == {"provas": 1, "questoes": 5, "com_gabarito": 1, "sem_texto": 0, "erros": 0}
    return fontes


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert coseac.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "coseac", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 5
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"]) == ("COSEAC-UFF", "Fundação Estatal de Saúde de Maricá", "Analista de Marés", 2026)
    for numero, letra in inventada.respostas_certas().items():
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == letra
        assert (q["situacao"] == "anulada") is (letra is None)


@precisa_da_fonte
def test_comandos_aceitam_a_coseac(tmp_path, fontes):
    for comando in (["programa.ler_provas", "coseac", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "coseac", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
    assert "1 prova" in saida.stdout


def test_cargo_da_capa_quando_a_pagina_nao_diz(tmp_path):
    import pymupdf

    documento = pymupdf.open()
    pagina = documento.new_page(width=595, height=842)
    pagina.insert_text((60, 100), "SECRETARIA INVENTADA DAS MARÉS", fontname="helv", fontsize=12)
    pagina.insert_text((60, 160), "Cargo: Inspetor de Marés Inventadas ", fontname="helv", fontsize=12)
    pagina.insert_text((60, 190), "Nível: Superior", fontname="helv", fontsize=12)
    documento.save(tmp_path / "prova.pdf")
    assert coseac.cargo_da_capa(tmp_path / "prova.pdf") == "Inspetor de Marés Inventadas"
    assert coseac.cargo_da_capa(tmp_path / "nao-existe.pdf") == ""
