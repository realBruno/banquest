"""FUNCERN: lista, páginas, coleta, gabaritos, leitura e entrada das provas. Tudo inventado:
prefeituras, cargos, textos e questões."""

import json
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

from programa.fontes import funcern
from programa.fontes import rede
from programa.regras import bancas, questoes
from testes import prova_funcern_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")

SITE = funcern.SITE


def _cartao(endereco, titulo, situacao="Finalizado", edital="Edital 001/2026"):
    return f"""<article class="card"><span class="badge">{situacao}</span>
<h3 class="text-lg">{titulo}</h3><p class="text-sm text-base-content/70">{edital}</p>
<a href="{endereco}">Ver detalhes</a></article>"""


LISTA = f"""<html><body>
{_cartao("/concursos/concurso-publico-nuvens-altasrn/", "Concurso Público Nuvens Altas/RN")}
{_cartao("/concursos/selecao-de-bolsistas-nuvens/", "Seleção de bolsistas para o projeto Nuvens")}
{_cartao("/concursos/processo-seletivo-vento/", "Processo Seletivo Simplificado Vento Forte")}
{_cartao("/concursos/concurso-publico-guarda-vento-rn/", "Concurso Público Guarda Municipal Vento Forte - RN")}
<a href="?page=2">2</a><a href="?page=3">3</a></body></html>"""

LISTA_2 = f"""<html><body>{_cartao("/concursos/ifrn-concursos-tae/", "IFRN | Concursos Públicos para Técnico-Administrativos em Educação")}
<a href="?page=1">1</a><a href="?page=3">3</a></body></html>"""

LISTA_3 = f"""<html><body>{_cartao("/concursos/estagio-funcern/", "SELEÇÃO PARA ESTÁGIO FUNCERN")}</body></html>"""


def _linha(endereco, nome, data):
    return f"""<tr><td><a class="inline-flex" href="{endereco}"><svg></svg><span class="text-secondary">{nome}</span></a></td>
<td class="px-3 text-right">{data}</td></tr>"""


CONCURSO = f"""<html><body><table>
{_linha("/documents/901/Edital_001_2026.pdf", "Edital 001/2026", "10/01/2026")}
{_linha("/documents/950/Gabarito_preliminar.pdf", "Gabarito Oficial Preliminar", "15/03/2026")}
{_linha("/noticias/cadernos-de-provas-nuvens-altas/", "Cadernos de Provas | Concurso Público Nuvens Altas", "16/03/2026")}
{_linha("/documents/980/Gabarito_Oficial_Definitivo.pdf", "Gabarito Oficial Definitivo", "02/04/2026")}
{_linha("/documents/990/Resultado_Provas_Objetivas.pdf", "Resultado das Provas Objetivas", "10/04/2026")}
{_linha("/documents/991/Resultado_Final.pdf", "RESULTADO FINAL", "01/05/2026")}
{_linha("/documents/992/Gabarito_Definitivo_Prova_Pratica.pdf", "Gabarito Definitivo - Prova Prática", "02/05/2026")}
</table></body></html>"""

NOTICIA = """<html><body><h1>Cadernos de Provas</h1><ul>
<li><a href="/documents/961/CPG_01__NF_AUXILIAR_DE_CHUVAS.pdf">CPG 01 – NF AUXILIAR DE CHUVAS</a></li>
<li><a href="/documents/962/CPG_03__NM_ANALISTA_DE_NUVENS.pdf">CPG 03 – NM ANALISTA DE NUVENS</a></li>
</ul><a href="/noticias/">Notícias</a></body></html>"""

GUARDA = f"""<html><body><table>
{_linha("/documents/700/Gabarito_preliminar.pdf", "Gabarito Oficial Preliminar", "20/10/2025")}
{_linha("https://drive.google.com/drive/folders/abc", "Cadernos de Provas", "21/10/2025")}
{_linha("/documents/720/Gabarito_definitivo.pdf", "Gabarito Oficial Definitivo", "05/11/2025")}
</table></body></html>"""

TAE = f"""<html><body><table>
{_linha("/documents/1238/Gabarito_preliminar.pdf", "Gabarito Preliminar Oficial", "09/11/2023")}
{_linha("/documents/1239/TAE_caderno_unico.pdf", "Caderno de Prova", "10/11/2023")}
{_linha("/documents/1262/Gabarito_definitivo.pdf", "Gabarito Definitivo Oficial", "05/01/2024")}
</table></body></html>"""


def test_lista_os_cartoes_e_as_paginas():
    cartoes, ultima = funcern.ler_lista(LISTA)
    assert ultima == 3
    assert [c[0] for c in cartoes][:2] == [SITE + "concursos/concurso-publico-nuvens-altasrn/", SITE + "concursos/selecao-de-bolsistas-nuvens/"]
    assert cartoes[0][1:] == ("Concurso Público Nuvens Altas/RN", "Finalizado", "Edital 001/2026")
    assert [funcern.e_concurso(c[1]) for c in cartoes] == [True, False, False, True]


@pytest.mark.parametrize("titulo, certo", [
    ("Concurso Público Nuvens Altas/RN", True),
    ("IFRN | Concursos Públicos para Técnico-Administrativos em Educação", True),
    ("Seleção de bolsistas para atuar no projeto Nuvens", False),
    ("SELEÇÃO PARA ESTÁGIO FUNCERN - Área de Contabilidade", False),
    ("Processo Seletivo Simplificado Vento Forte", False),
    ("Exame de Proficiência em Língua Inventada", False),
    ("IFRN | Curso Técnico Integrado - Ingresso 2026", False),
])  # fmt: skip
def test_so_concursos_publicos(titulo, certo):
    assert funcern.e_concurso(titulo) is certo


@pytest.mark.parametrize("titulo, orgao", [
    ("Concurso Público Nuvens Altas/RN", "Prefeitura de Nuvens Altas"),
    ("Concurso Público Município de Vento Forte/RN", "Prefeitura de Vento Forte"),
    ("Concurso Público Guarda Municipal Vento Forte - RN", "Prefeitura de Vento Forte"),
    ("Concurso Público Da Prefeitura Municipal De Chuva Miúda/RN", "Prefeitura de Chuva Miúda"),
    ("CONCURSO PÚBLICO CHUVA MIÚDA/RN | AGENTE MUNICIPAL DE TRÂNSITO", "Prefeitura de Chuva Miúda"),
    ("Concurso Público Vento Forte - RN (Guarda Civil Municipal)", "Prefeitura de Vento Forte"),
    ("Concurso Público para Câmara Municipal de Natal - RN", "Câmara Municipal de Natal"),
    ("IFRN | Concursos Públicos para Técnico-Administrativos em Educação", "Instituto Federal do Rio Grande do Norte - IFRN"),
    ("Concurso Público Prefeitura / Câmaras Municipais do Seridó", "Prefeituras e Câmaras Municipais do Seridó"),
])  # fmt: skip
def test_orgao_do_concurso(titulo, orgao):
    assert funcern.orgao(titulo) == orgao


def test_pagina_cadernos_e_gabarito_definitivo_sem_resultado():
    url = SITE + "concursos/concurso-publico-nuvens-altasrn/"
    pagina = funcern.ler_pagina(CONCURSO, url)
    assert pagina["noticias"] == [SITE + "noticias/cadernos-de-provas-nuvens-altas/"]
    assert pagina["cadernos"] == []
    # nem o preliminar, nem a prova prática, nem os resultados (que têm nomes de candidatos)
    assert pagina["gabaritos"] == [(SITE + "documents/980/Gabarito_Oficial_Definitivo.pdf", "Gabarito Oficial Definitivo")]
    assert pagina["ano"] == 2026  # a data do primeiro gabarito, que sai logo depois da prova
    # caderno direto na página; cadernos no Google Drive ficam de fora
    assert funcern.ler_pagina(TAE, url)["cadernos"] == [(SITE + "documents/1239/TAE_caderno_unico.pdf", "Caderno de Prova")]
    assert funcern.ler_pagina(TAE, url)["ano"] == 2023
    guarda = funcern.ler_pagina(GUARDA, url)
    assert guarda["cadernos"] == [] and guarda["fora"] == ["https://drive.google.com/drive/folders/abc"]


def test_noticia_com_um_caderno_por_cargo():
    url = SITE + "noticias/cadernos-de-provas-nuvens-altas/"
    assert funcern.ler_noticia(NOTICIA, url) == [(SITE + "documents/961/CPG_01__NF_AUXILIAR_DE_CHUVAS.pdf", "CPG 01 – NF AUXILIAR DE CHUVAS"),
                                                 (SITE + "documents/962/CPG_03__NM_ANALISTA_DE_NUVENS.pdf", "CPG 03 – NM ANALISTA DE NUVENS")]  # fmt: skip


@pytest.mark.parametrize("nome, numeros, cargo", [
    ("CPG 01 – NM AGENTE DE NUVENS", [1], "AGENTE DE NUVENS"),
    ("TAE – CARGO 18 NS TÉCNICO EM CHUVAS", [18], "TÉCNICO EM CHUVAS"),
    ("CPJS – 02 NS PROFESSOR DE GEOGRAFIA INVENTADA", [2], "PROFESSOR DE GEOGRAFIA INVENTADA"),
    ("CAM 01/126 – NS PROFESSOR DE NUVENS / PROFESSOR DE CHUVAS", [1, 126], "PROFESSOR DE NUVENS / PROFESSOR DE CHUVAS"),
    ("CPG 09, 10 e 11 – NM AGENTE DE SAÚDE INVENTADA", [9, 10, 11], "AGENTE DE SAÚDE INVENTADA"),
    ("CPG – 05_06 NF AUXILIAR DE VENTOS", [5, 6], "AUXILIAR DE VENTOS"),
    ("CPCP – 20 : 64 PROFESSOR DE NUVENS", [20, 64], "PROFESSOR DE NUVENS"),
    ("CPJUS 37 – NF CPJUS 38 – NF AUXILIAR DE VENTOS", [37, 38], "AUXILIAR DE VENTOS"),
    ("Nº 52 Turismólogo de Nuvens - Superior", [52], "Turismólogo de Nuvens"),
    ("Caderno de Provas - CARGO 7", [7], ""),
    ("Caderno de Prova", [], ""),
    ("Cadernos de Provas", [], ""),
])  # fmt: skip
def test_numero_e_nome_do_cargo_do_caderno(nome, numeros, cargo):
    assert funcern.numeros_do_cargo(nome) == numeros
    assert funcern.cargo_do_caderno(nome) == cargo


def _pdf(tipo):
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 50), f"{tipo} inventado")
    return doc.tobytes()


@pytest.fixture
def site(monkeypatch):
    paginas = {
        funcern.LISTA: LISTA, funcern.LISTA + "?page=2": LISTA_2, funcern.LISTA + "?page=3": LISTA_3,
        SITE + "concursos/concurso-publico-nuvens-altasrn/": CONCURSO,
        SITE + "noticias/cadernos-de-provas-nuvens-altas/": NOTICIA,
        SITE + "concursos/concurso-publico-guarda-vento-rn/": GUARDA,
        SITE + "concursos/ifrn-concursos-tae/": TAE,
    }  # fmt: skip
    pedidos = []

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco in paginas:
            return paginas[endereco].encode()
        if endereco.endswith(".pdf") and "/documents/" in endereco:
            return _pdf("gabarito" if "abarito" in endereco else "caderno")
        raise AssertionError(f"pedido inesperado: {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


def test_coleta_baixa_cadernos_e_gabaritos_definitivos(tmp_path, site):
    totais = funcern.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 3, "com_provas": 2, "provas": 3, "gabaritos": 2, "falhas": 0}
    ficha = json.loads((tmp_path / "funcern" / "concursos" / "concurso-publico-nuvens-altasrn.json").read_text(encoding="utf8"))
    assert (ficha["orgao"], ficha["ano"], ficha["banca"]) == ("Prefeitura de Nuvens Altas", 2026, "FUNCERN")
    assert [(l["cargo"], l["numeros"]) for l in ficha["linhas"]] == [("AUXILIAR DE CHUVAS", [1]), ("ANALISTA DE NUVENS", [3])]
    assert ficha["linhas"][1]["prova"]["arquivo"] == "pdf/concurso-publico-nuvens-altasrn/CPG_03__NM_ANALISTA_DE_NUVENS.pdf"
    assert ficha["linhas"][1]["prova"]["documento"] == 962
    assert [(g["nome"], g["documento"]) for g in ficha["gabaritos"]] == [("Gabarito Oficial Definitivo", 980)]
    assert not any("drive.google" in p for p in site)
    assert not any("Resultado" in p or "preliminar" in p or "Pratica" in p for p in site)  # nada com nomes de candidatos
    antes = len(site)
    funcern.coletar(tmp_path, avisar=lambda m: None)
    assert not [p for p in site[antes:] if p.endswith(".pdf")]  # o que já foi baixado não se baixa de novo


def test_coleta_para_quando_o_site_recusa(tmp_path, monkeypatch):
    def baixar(endereco, **_):
        raise rede.Recusado("403")

    monkeypatch.setattr(rede, "baixar", baixar)
    with pytest.raises(rede.Recusado):
        funcern.coletar(tmp_path, avisar=lambda m: None)


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("funcern")
    outro = {n: "A" for n in range(1, 7)}
    return {
        "caderno": inventada.prova(pasta / "caderno.pdf"),
        "gabarito": inventada.gabarito(pasta / "gabarito.pdf", [("nº 1 Auxiliar de Chuvas - Fundamental", outro),
                                                               ("nº 3 Analista de Nuvens - Médio", inventada.respostas_certas())]),
        "dois": inventada.gabarito(pasta / "dois.pdf", [("nº 1 Auxiliar de Chuvas - Fundamental", outro),
                                                       ("nº 3 Analista de Nuvens - Médio", inventada.respostas_certas())], por_pagina=2),
    }  # fmt: skip


@precisa_da_fonte
def test_caderno_sem_capa_com_secoes_textos_e_alternativas_inteiras(pdfs):
    lida = funcern.ler_prova(pdfs["caderno"], recortar=lambda doc, figura: "x.png")
    q = lida["questoes"]
    assert [x["numero"] for x in q] == [1, 2, 3, 4, 5, 6]  # as instruções da capa não
    assert all(len(x["alternativas"]) == 4 for x in q)
    # "QUESTÕES DE MÚLTIPLA ESCOLHA – LÍNGUA PORTUGUESA" -> "LÍNGUA PORTUGUESA"; o título do texto não é seção
    assert [x["secao"] for x in q] == ["LÍNGUA PORTUGUESA"] * 2 + ["MATEMÁTICA"] + ["CONHECIMENTOS ESPECÍFICOS"] * 3
    assert q[0]["enunciado"] == "Segundo o texto, a nuvem"
    assert q[0]["alternativas"][0] == "choveu na cidade."  # sem o "A)"
    assert q[0]["alternativas"][1] == "choveu no mar, sem querer, porque estava distraída e esqueceu a cidade."  # a continuação
    assert q[5]["enunciado"] == "**Considere o parágrafo:** quem caiu de pé foi"  # o negrito passava do número
    # "As questões de 01 a 02 referem-se..." e "Para responder as questões 04, 05 e 06, considere o parágrafo abaixo."
    assert [x["texto"] for x in q] == [1, 1, None, 2, 2, 2]
    assert "A nuvem distraída" in lida["textos"][1][0]
    assert lida["textos"][2][0] == "A chuva caiu de lado, a nuvem caiu de pé, e o vento inventado contou tudo ao mar."


@pytest.mark.parametrize("aviso, certo", [
    ("Para responder as questões 11, 12 e 13, considere o parágrafo abaixo.", "**As questões de 11 a 13 referem-se ao texto a seguir.**"),
    ("Para responder às questões 5 e 6, leia o trecho a seguir.", "**As questões de 5 a 6 referem-se ao texto a seguir.**"),
    ("Para responder às próximas duas questões, considere o texto.", "**Leia o texto para responder às próximas duas questões.**"),
    ("Para responder às questões de 14 a 16, considere a tirinha.", "**As questões de 14 a 16 referem-se ao texto a seguir.**"),
    ("As questões de 01 a 10 referem-se ao texto a seguir.", None),  # o leitor comum já entende
    ("Para responder as questões 3, 7 e 9, considere o quadro.", None),  # números salteados: melhor não ligar
])  # fmt: skip
def test_aviso_para_o_leitor(aviso, certo):
    assert funcern._aviso_para_o_leitor(aviso) == certo


@precisa_da_fonte
def test_numero_e_cargo_da_capa(pdfs):
    assert funcern.numeros_da_capa(pdfs["caderno"]) == [3]
    assert funcern.cargo_da_capa(pdfs["caderno"]) == "ANALISTA DE NUVENS"


@precisa_da_fonte
@pytest.mark.parametrize("qual", ["gabarito", "dois"])
def test_gabarito_um_bloco_por_cargo_com_anulada(pdfs, qual):
    with pymupdf.open(pdfs[qual]) as documento:
        blocos = funcern.ler_gabarito(documento)
    assert [(b["numeros"], b["rotulo"]) for b in blocos] == [([1], "Auxiliar de Chuvas - Fundamental"), ([3], "Analista de Nuvens - Médio")]
    assert blocos[1]["respostas"] == inventada.respostas_certas()  # "X" é anulada


@precisa_da_fonte
def test_gabarito_preliminar_nao_vale(tmp_path):
    caminho = inventada.gabarito(tmp_path / "p.pdf", [("nº 3 Analista de Nuvens - Médio", inventada.respostas_certas())], titulo="Gabarito Oficial Preliminar")
    with pymupdf.open(caminho) as documento:
        assert funcern.ler_gabarito(documento) is None


@precisa_da_fonte
def test_gabarito_com_fi_numa_letra_so(tmp_path):
    """"Deﬁnitivo" com "ﬁ" num caractere só (ligadura), como sai de alguns PDFs."""
    caminho = inventada.gabarito(tmp_path / "f.pdf", [("nº 3 Analista de Nuvens - Médio", inventada.respostas_certas())], titulo="Gabarito Oﬁcial Deﬁnitivo")
    with pymupdf.open(caminho) as documento:
        assert funcern.ler_gabarito(documento)[0]["respostas"] == inventada.respostas_certas()


@precisa_da_fonte
def test_tabelas_sem_rotulo_nunca_se_juntam(tmp_path):
    """Uma tabela sem "nº" em cima não vira a continuação da anterior (seria a resposta de outro cargo)."""
    outro = {n: "A" for n in range(1, 7)}
    caminho = inventada.gabarito(tmp_path / "g.pdf", [("nº 3 Analista de Nuvens - Médio", inventada.respostas_certas()), ("", outro)])
    with pymupdf.open(caminho) as documento:
        blocos = funcern.ler_gabarito(documento)
    assert [b["numeros"] for b in blocos] == [[3]]
    assert blocos[0]["respostas"] == inventada.respostas_certas()


@precisa_da_fonte
def test_gabarito_de_um_cargo_so_sem_numero(tmp_path):
    """Concurso de um cargo só: a tabela não tem "nº" em cima. Vale, se for a única."""
    caminho = inventada.gabarito(tmp_path / "g.pdf", [("", inventada.respostas_certas())])
    with pymupdf.open(caminho) as documento:
        blocos = funcern.ler_gabarito(documento)
    assert [(b["numeros"], b["respostas"]) for b in blocos] == [([], inventada.respostas_certas())]
    linha = {"cargo": "GUARDA DE NUVENS", "numeros": [], "prova": {"documento": 1}}
    assert funcern.escolher_gabarito(linha, [(2, blocos)])[0] == inventada.respostas_certas()


@precisa_da_fonte
def test_um_rotulo_para_varios_cargos(tmp_path):
    """"nº 1 Auxiliar de Chuvas nº 9 Auxiliar de Ventos": a mesma prova para os dois cargos, numa linha
    ou em duas."""
    caminho = inventada.gabarito(tmp_path / "g.pdf", [
        ("nº 1 Auxiliar de Chuvas - Vila Seca nº 9 Auxiliar de Chuvas - Vila Molhada", {n: "A" for n in range(1, 7)}),
        (["nº 3 Analista de Nuvens - Vila Seca - Médio", "nº 12 Analista de Nuvens - Vila Molhada - Médio"], inventada.respostas_certas()),
    ])  # fmt: skip
    with pymupdf.open(caminho) as documento:
        blocos = funcern.ler_gabarito(documento)
    assert [b["numeros"] for b in blocos] == [[1, 9], [3, 12]]
    assert blocos[1]["respostas"] == inventada.respostas_certas()


def _bloco(numeros, rotulo, letra):
    return {"numeros": numeros, "rotulo": rotulo, "respostas": {n: letra for n in range(1, 6)}}


def test_escolher_o_gabarito_do_caderno():
    gabaritos = [(980, [_bloco([1], "Auxiliar de Chuvas - Fundamental", "A"), _bloco([3], "Analista de Nuvens - Médio", "B"),
                        _bloco([4], "Analista de Nuvens Rurais - Médio", "C"), _bloco([5], "Analista de Nuvens Urbanas - Médio", "C"),
                        _bloco([7], "Vigia de Ventos - Médio", "D")])]  # fmt: skip
    linha = {"cargo": "ANALISTA DE NUVENS", "numeros": [3], "prova": {"documento": 962}}
    assert funcern.escolher_gabarito(linha, gabaritos)[0][1] == "B"
    # o mesmo caderno para dois cargos, com o mesmo gabarito
    assert funcern.escolher_gabarito({**linha, "numeros": [4, 5]}, gabaritos)[0][1] == "C"
    # o mesmo caderno com gabaritos diferentes, e os nomes dos dois servem: melhor nenhum
    assert funcern.escolher_gabarito({**linha, "numeros": [3, 4]}, gabaritos)[0] is None
    # ... a não ser que o nome de um deles seja o do caderno: "Nº 4, 5, 7 Analista de Nuvens", mas o nº 7 é vigia
    assert funcern.escolher_gabarito({**linha, "numeros": [4, 5, 7]}, gabaritos)[0][1] == "C"
    # o número diz um cargo e o nome diz outro: melhor nenhum
    assert funcern.escolher_gabarito({**linha, "numeros": [7]}, gabaritos)[0] is None
    # número que não está no gabarito
    assert funcern.escolher_gabarito({**linha, "numeros": [9]}, gabaritos)[0] is None
    # caderno sem número: só quando o gabarito tem um cargo só
    assert funcern.escolher_gabarito({**linha, "numeros": []}, gabaritos)[0] is None
    assert funcern.escolher_gabarito({**linha, "numeros": []}, [(980, [_bloco([1], "Guarda Municipal", "E")])])[0][1] == "E"


def test_prova_aplicada_de_novo_pega_o_gabarito_publicado_depois_do_seu_caderno():
    """O cargo 7 fez a prova de novo: o caderno novo (968) tem o gabarito novo (980); o antigo (877), o de 908."""
    gabaritos = [(908, [_bloco([7], "Pregoeiro", "A")]), (980, [_bloco([7], "Pregoeiro", "B")])]
    antigo = {"cargo": "PREGOEIRO", "numeros": [7], "prova": {"documento": 877}}
    assert funcern.escolher_gabarito(antigo, gabaritos)[0][1] == "A"
    assert funcern.escolher_gabarito({**antigo, "prova": {"documento": 968}}, gabaritos)[0][1] == "B"
    assert funcern.escolher_gabarito({**antigo, "prova": {"documento": 999}}, gabaritos)[0][1] == "B"  # depois de todos: o mais novo


@pytest.fixture(scope="module")
def fontes(tmp_path_factory, pdfs):
    fontes = tmp_path_factory.mktemp("concurso") / "fontes"
    pasta = fontes / "funcern" / "pdf" / "concurso-nuvens-altas"
    (pasta / "gabaritos").mkdir(parents=True)
    (pasta / "CPG_03__NM_ANALISTA_DE_NUVENS.pdf").write_bytes(pdfs["caderno"].read_bytes())
    (pasta / "gabaritos" / "Gabarito_Oficial_Definitivo.pdf").write_bytes(pdfs["gabarito"].read_bytes())
    concurso = {"slug": "concurso-nuvens-altas", "nome": "Concurso Público Nuvens Altas/RN", "orgao": "Prefeitura de Nuvens Altas",
                "ano": 2026, "url": "", "banca": funcern.BANCA, "fora": [],
                "linhas": [{"cargo": "ANALISTA DE NUVENS", "numeros": [3],
                            "prova": {"url": "", "nome": "CPG 03 – NM ANALISTA DE NUVENS", "documento": 962,
                                      "arquivo": "pdf/concurso-nuvens-altas/CPG_03__NM_ANALISTA_DE_NUVENS.pdf", "baixado": True}}],
                "gabaritos": [{"url": "", "nome": "Gabarito Oficial Definitivo", "documento": 980,
                               "arquivo": "pdf/concurso-nuvens-altas/gabaritos/Gabarito_Oficial_Definitivo.pdf", "baixado": True}]}  # fmt: skip
    (fontes / "funcern" / "concursos").mkdir()
    (fontes / "funcern" / "concursos" / "concurso-nuvens-altas.json").write_text(json.dumps(concurso), encoding="utf8")
    assert funcern.preparar(fontes, avisar=lambda m: None, processos=1) == {"provas": 1, "questoes": 6, "com_gabarito": 1, "sem_texto": 0, "erros": 0}
    return fontes


@precisa_da_fonte
def test_caderno_unico_pega_o_cargo_da_capa(tmp_path, pdfs):
    """"Caderno de Prova", sem número nem cargo no nome: o número e o cargo vêm da capa."""
    pasta = tmp_path / "funcern"
    (pasta / "pdf" / "guarda").mkdir(parents=True)
    (pasta / "pdf" / "guarda" / "caderno.pdf").write_bytes(pdfs["caderno"].read_bytes())
    concurso = {"slug": "guarda", "nome": "Concurso Público Guarda", "orgao": "Prefeitura de Vento Forte", "ano": 2025,
                "linhas": [{"cargo": "Caderno de Prova", "numeros": [], "prova": {"nome": "Caderno de Prova", "documento": 1,
                                                                                  "arquivo": "pdf/guarda/caderno.pdf", "baixado": True}}]}  # fmt: skip
    with pymupdf.open(pdfs["gabarito"]) as documento:
        gabaritos = [(2, funcern.ler_gabarito(documento))]
    funcern.preparar_uma(pasta, concurso, concurso["linhas"][0], gabaritos)
    lida = json.loads(next((pasta / "lidas").glob("*/*.json")).read_text(encoding="utf8"))
    assert lida["cargo_pagina"] == "Analista de Nuvens"
    assert lida["gabarito"]["respostas"]["1"] == "B"


@precisa_da_fonte
def test_questao_cuja_materia_o_gabarito_trocou_fica_sem_resposta(tmp_path, pdfs):
    """O gabarito diz "INFORMÁTICA" onde o caderno tem "MATEMÁTICA" (a questão 3): a resposta dela não
    serve, e ela fica de fora; as outras entram."""
    caminho = inventada.gabarito(tmp_path / "g.pdf", [("nº 3 Analista de Nuvens - Médio", inventada.respostas_certas())],
                                 materias=("LÍNGUA PORTUGUESA - MÉDIO", "INFORMÁTICA", "CONHECIMENTOS ESPECÍFICOS"))  # fmt: skip
    with pymupdf.open(caminho) as documento:
        gabaritos = [(2000, funcern.ler_gabarito(documento))]
    pasta = tmp_path / "funcern"
    (pasta / "pdf" / "nuvens").mkdir(parents=True)
    (pasta / "pdf" / "nuvens" / "caderno.pdf").write_bytes(pdfs["caderno"].read_bytes())
    concurso = {"slug": "nuvens", "nome": "Concurso Público Nuvens", "orgao": "Prefeitura de Nuvens Altas", "ano": 2026,
                "linhas": [{"cargo": "ANALISTA DE NUVENS", "numeros": [3], "prova": {"nome": "CPG 03 – NM ANALISTA DE NUVENS",
                                                                                     "documento": 1, "arquivo": "pdf/nuvens/caderno.pdf", "baixado": True}}]}  # fmt: skip
    funcern.preparar_uma(pasta, concurso, concurso["linhas"][0], gabaritos)
    lida = json.loads(next((pasta / "lidas").glob("*/*.json")).read_text(encoding="utf8"))
    assert sorted(lida["gabarito"]["respostas"]) == ["1", "2", "4", "5", "6"]
    assert "INFORMÁTICA" in lida["sem_resposta"]["3"]
    aceitas, problemas = bancas.conferir(lida)
    assert [q["numero"] for q in aceitas] == [1, 2, 4, 5, 6]


@precisa_da_fonte
def test_caderno_publicado_duas_vezes_e_uma_prova_so(tmp_path, pdfs):
    pasta = tmp_path / "funcern"
    (pasta / "pdf" / "natal").mkdir(parents=True)
    for nome in ("caderno.pdf", "caderno-2.pdf"):
        (pasta / "pdf" / "natal" / nome).write_bytes(pdfs["caderno"].read_bytes())
    linhas = [{"cargo": "", "numeros": [7], "prova": {"nome": "Caderno de Provas - CARGO 7", "documento": 968, "arquivo": "pdf/natal/caderno.pdf", "baixado": True}},
              {"cargo": "X", "numeros": [7], "prova": {"nome": "CCMN 07 – NS X", "documento": 877, "arquivo": "pdf/natal/caderno-2.pdf", "baixado": True}}]  # fmt: skip
    assert [l["prova"]["documento"] for l in funcern._sem_copias(pasta, linhas)] == [968]


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert funcern.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "funcern", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 6
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"]) == ("FUNCERN", "Prefeitura de Nuvens Altas", "Analista de Nuvens", 2026)
    for numero, letra in inventada.respostas_certas().items():
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == letra
        assert (q["situacao"] == "anulada") is (letra is None)


@precisa_da_fonte
def test_comandos_aceitam_a_funcern(tmp_path, fontes):
    for comando in (["programa.ler_provas", "funcern", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "funcern", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
    assert "1 prova" in saida.stdout
