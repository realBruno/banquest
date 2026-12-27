"""MS Concursos: lista, páginas, coleta, gabaritos, leitura e entrada das provas. Tudo inventado:
prefeituras, cargos, textos e questões."""

import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import pymupdf
import pytest

from programa.fontes import msconcursos as ms
from programa.fontes import rede
from programa.regras import bancas, questoes
from testes import prova_msconcursos_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")

SITE = ms.SITE

LISTA = """<html><head><base href="https://www.msconcursos.com.br/antigo/" /></head><body>
<div class="box-concurso"><span>Concurso Público</span> | PREFEITURA MUNICIPAL DE NUVENS ALTAS, MS
 INSCRIÇÕES 10/01/2026 a 10/02/2026 DATA DA PROVA 15/03/2026 <a href="concurso/901/prefeitura-de-nuvens-altas">Saiba mais</a></div>
<div class="box-concurso"><span>Processo Seletivo</span> | PREFEITURA MUNICIPAL DE NUVENS ALTAS, MS
 INSCRIÇÕES 10/01/2026 a 10/02/2026 DATA DA PROVA 16/03/2026 <a href="concurso/902/ps-nuvens-altas">Saiba mais</a></div>
<div class="box-concurso"><span>Certame:</span> | CONCURSO PÚBLICO - EDITAL N° 02/2025 - CÂMARA MUNICIPAL DE VENTO FORTE, SP - OPÇÃO II
 INSCRIÇÕES 01/09/2025 a 01/10/2025 DATA DA PROVA 09 e 16/11/2025 <a href="concurso/903/camara-vento-forte">Saiba mais</a></div>
<div class="box-concurso"><span>Curso de Formação</span> | CURSO DE FORMAÇÃO DE SARGENTOS INVENTADOS
 INSCRIÇÕES 01/09/2025 a 01/10/2025 DATA DA PROVA 01/11/2025 <a href="concurso/904/sargentos">Saiba mais</a></div>
</body></html>"""

CONCURSO = """<html><head><base href="https://www.msconcursos.com.br/antigo/" /></head><body>
<a href="javascript:;">Editais</a>
<a href="admin/arquivos/download/1111--EDITAL N.º 01-2026.pdf">baixar</a>
<a href="admin/arquivos/download/1112--Edital Complementar 05 - GABARITO DEFINITIVO E RESULTADO PRELIMINAR.pdf">baixar</a>
<a href="javascript:;">Provas</a>
<a href="admin/arquivos/download/2221--ANALISTA DE NUVENS.pdf">baixar</a>
<a href="admin/arquivos/download/2222--AUXILIAR DE CHUVAS.pdf">baixar</a>
<a href="admin/arquivos/download/2223--MOTORISTA - PROVA PRÁTICA.pdf">baixar</a>
<a href="javascript:;">Gabaritos Preliminares</a>
<a href="admin/arquivos/download/3331--GABARITO PRELIMINAR - PROVA OBJETIVA.pdf">baixar</a>
<a href="javascript:;">Gabaritos Definitivos</a>
<a href="admin/arquivos/download/4441--GABARITO DEFINITIVO - PROVA OBJETIVA.pdf">baixar</a>
<a href="javascript:;">Resultado Preliminar</a>
<a href="admin/arquivos/download/5551--CLASSIFICAÇÃO PRELIMINAR GERAL.pdf">baixar</a>
</body></html>"""


def test_lista_so_os_concursos():
    lista = ms.ler_lista(LISTA)
    assert [u.rsplit("/", 2)[1] for u, _ in lista] == ["901", "902", "903", "904"]
    assert lista[0][0] == SITE + "concurso/901/prefeitura-de-nuvens-altas"
    assert [ms.e_concurso(t) for _, t in lista] == [True, False, True, False]  # sem processo seletivo nem curso de formação


@pytest.mark.parametrize("titulo, nome, ano, orgao", [
    ("Concurso Público | PREFEITURA MUNICIPAL DE NUVENS ALTAS, MS INSCRIÇÕES 10/01/2026 a 10/02/2026 DATA DA PROVA 15/03/2026",
     "PREFEITURA MUNICIPAL DE NUVENS ALTAS, MS", 2026, "Prefeitura de Nuvens Altas"),
    ("Certame: | CONCURSO PÚBLICO - EDITAL N° 02/2025 - CÂMARA MUNICIPAL DE VENTO FORTE, SP - OPÇÃO II INSCRIÇÕES 01/09/2025 a "
     "01/10/2025 DATA DA PROVA 09 e 16/11/2025", "CONCURSO PÚBLICO - EDITAL N° 02/2025 - CÂMARA MUNICIPAL DE VENTO FORTE, SP - OPÇÃO II",
     2025, "Câmara Municipal de Vento Forte"),
    ("Concurso Público | PREFEITURA DO MUNICÍPIO DE GAROA - RJ - OPÇÃO 2 INSCRIÇÕES 01/11/2016 a 20/11/2016 DATA DA PROVA 22/01/2017",
     "PREFEITURA DO MUNICÍPIO DE GAROA - RJ - OPÇÃO 2", 2017, "Prefeitura de Garoa"),
    ("Concurso Público | PREFEITURA MUNICIPAL DE CHUVISCO, GO. INSCRIÇÕES 24/02/2023 a 15/03/2023 DATA DA PROVA 08 e 09/04/2023",
     "PREFEITURA MUNICIPAL DE CHUVISCO, GO.", 2023, "Prefeitura de Chuvisco"),
])  # fmt: skip
def test_nome_ano_e_orgao_do_concurso(titulo, nome, ano, orgao):
    assert ms.nome_e_ano(titulo) == (nome, ano)
    assert ms.orgao(nome) == orgao


def test_pagina_provas_e_gabarito_definitivo_sem_resultado():
    grupos = ms.ler_pagina(CONCURSO, SITE + "concurso/901/x")
    assert set(grupos) == {"Editais", "Provas", "Gabaritos Preliminares", "Gabaritos Definitivos", "Resultado Preliminar"}
    provas, gabaritos = ms.escolher(grupos)
    assert [ms._nome_do_arquivo(u) for u in provas] == ["ANALISTA DE NUVENS", "AUXILIAR DE CHUVAS"]  # sem a prova prática
    # Só o gabarito definitivo: nem o preliminar, nem o edital que também traz o resultado (tem nomes de candidatos)
    assert [ms._nome_do_arquivo(u) for u in gabaritos] == ["GABARITO DEFINITIVO - PROVA OBJETIVA"]
    assert gabaritos[0] == SITE + "admin/arquivos/download/4441--GABARITO%20DEFINITIVO%20-%20PROVA%20OBJETIVA.pdf"


def _pdf(texto):
    documento = pymupdf.open()
    documento.new_page().insert_text((72, 72), texto)
    return documento.tobytes()


@pytest.fixture
def site(monkeypatch):
    pedidos = []
    paginas = {SITE: LISTA, SITE + "concurso/901/prefeitura-de-nuvens-altas": CONCURSO}

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco in paginas:
            return paginas[endereco].encode()
        if endereco.endswith("camara-vento-forte"):
            raise urllib.error.URLError("demorou")
        if endereco.endswith(".pdf"):
            return _pdf("gabarito" if "GABARITO" in endereco else "prova")
        raise AssertionError(f"pedido inesperado: {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


def test_coleta_baixa_provas_e_gabaritos_definitivos(tmp_path, site):
    totais = ms.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 2, "com_provas": 1, "provas": 2, "gabaritos": 1, "falhas": 1}
    ficha = json.loads((tmp_path / "msconcursos" / "concursos" / "901-prefeitura-de-nuvens-altas.json").read_text(encoding="utf8"))
    assert (ficha["orgao"], ficha["ano"]) == ("Prefeitura de Nuvens Altas", 2026)
    assert [l["cargo"] for l in ficha["linhas"]] == ["ANALISTA DE NUVENS", "AUXILIAR DE CHUVAS"]
    assert ficha["linhas"][0]["prova"]["arquivo"] == "pdf/901-prefeitura-de-nuvens-altas/2221--ANALISTA_DE_NUVENS.pdf"
    assert [g["nome"] for g in ficha["gabaritos"]] == ["GABARITO DEFINITIVO - PROVA OBJETIVA"]
    assert not any(p.endswith(".pdf") and ("PRELIMINAR" in p or "CLASSIFICA" in p or "RESULTADO" in p or "PR%C3%81TICA" in p) for p in site)
    antes = len(site)
    ms.coletar(tmp_path, avisar=lambda m: None)
    assert not [p for p in site[antes:] if p.endswith(".pdf")]  # o que já foi baixado não se baixa de novo


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("msconcursos")
    outro = {n: "A" for n in range(1, 7)}
    return {
        "prova": inventada.prova(pasta / "prova.pdf"),
        "por_cargo": inventada.gabarito_por_cargo(pasta / "por-cargo.pdf"),
        "varios": inventada.gabarito_varios_cargos(pasta / "varios.pdf", [("AUXILIAR DE CHUVAS", None, outro),
                                                                          ("ANALISTA DE NUVENS", None, inventada.respostas_certas())]),
        "tipos": inventada.gabarito_varios_cargos(pasta / "tipos.pdf", [("ANALISTA DE NUVENS", 1, outro),
                                                                        ("ANALISTA DE NUVENS", 2, inventada.respostas_certas())],
                                                  com_numero_da_prova=True),
    }  # fmt: skip


@precisa_da_fonte
def test_prova_sem_capa_com_secoes_textos_e_alternativas_inteiras(pdfs):
    lida = ms.ler_prova(pdfs["prova"], recortar=lambda doc, figura: "x.png")
    q = lida["questoes"]
    assert [x["numero"] for x in q] == [1, 2, 3, 4, 5, 6]  # as instruções numeradas da capa não
    assert all(len(x["alternativas"]) == 4 for x in q)
    assert [x["secao"] for x in q] == ["LÍNGUA PORTUGUESA"] * 2 + ["MATEMÁTICA"] * 2 + ["CONHECIMENTOS ESPECÍFICOS"] * 2
    assert q[0]["enunciado"] == "Segundo o texto, a nuvem"  # sem o negrito, que é só o estilo da banca
    assert q[1]["enunciado"] == "Em “A nuvem ______ esqueceu”, a palavra do texto que falta indica"  # a lacuna fica
    assert q[0]["alternativas"][1] == "choveu no mar, sem querer, porque estava distraída e esqueceu a cidade."  # continuação sem recuo
    assert q[3]["alternativas"][1] == "Todas as gotas do mar inventado, desde que a nuvem esteja distraída e o vento não sopre."  # na página seguinte
    assert q[3]["alternativas"][2] == "Três litros de gotas."
    # "Texto para as próximas duas questões." e o aviso em duas linhas: cada texto só nas suas questões
    assert [x["texto"] for x in q] == [1, 1, None, None, 2, 2]
    assert lida["textos"][1][0].startswith("A nuvem distraída. (Autor inventado). A nuvem distraída esqueceu")
    assert lida["textos"][2][0] == "A chuva caiu de lado, a nuvem caiu de pé."


@precisa_da_fonte
def test_cargo_da_capa(pdfs):
    assert ms.cargo_da_capa(pdfs["prova"]) == "ANALISTA DE NUVENS"


@precisa_da_fonte
def test_gabarito_de_um_cargo_com_anulada(pdfs):
    with pymupdf.open(pdfs["por_cargo"]) as documento:
        blocos = ms.ler_gabarito(documento)
    assert blocos == [{"rotulo": "ANALISTA DE NUVENS", "tipo": None, "respostas": inventada.respostas_certas()}]  # "X" é anulada


@precisa_da_fonte
def test_gabarito_de_varios_cargos_e_numero_da_prova(pdfs):
    with pymupdf.open(pdfs["varios"]) as documento:
        blocos = ms.ler_gabarito(documento)
    assert [(b["rotulo"], b["tipo"]) for b in blocos] == [("AUXILIAR DE CHUVAS", None), ("ANALISTA DE NUVENS", None)]
    assert blocos[1]["respostas"] == inventada.respostas_certas()
    with pymupdf.open(pdfs["tipos"]) as documento:
        blocos = ms.ler_gabarito(documento)
    assert [(b["rotulo"], b["tipo"]) for b in blocos] == [("ANALISTA DE NUVENS", "1"), ("ANALISTA DE NUVENS", "2")]


@precisa_da_fonte
def test_gabarito_de_um_cargo_com_o_orgao_logo_acima_da_tabela(tmp_path):
    """O "CARGO:" da página vale mais que a linha logo acima da tabela, que aí é o nome do órgão."""
    caminho = inventada.gabarito_por_cargo(tmp_path / "g.pdf", cargo="MÉDICO (CHUVA ÁCIDA)", orgao_em_cima=True)
    with pymupdf.open(caminho) as documento:
        assert [b["rotulo"] for b in ms.ler_gabarito(documento)] == ["MÉDICO (CHUVA ÁCIDA)"]


@precisa_da_fonte
def test_gabarito_com_opcao_e_prefeitura_depois_do_cargo(tmp_path):
    """"1- AGENTE DE NUVENS (Prefeitura)" é o nome do cargo; "OPÇÃO I (Prefeitura e Câmara)" não."""
    outro = {n: "A" for n in range(1, 7)}
    caminho = inventada.gabarito_varios_cargos(tmp_path / "g.pdf", [("1- AGENTE DE NUVENS", None, outro),
                                                                    ("ANALISTA DE NUVENS", None, inventada.respostas_certas())], opcao=True)  # fmt: skip
    with pymupdf.open(caminho) as documento:
        blocos = ms.ler_gabarito(documento)
    assert [b["rotulo"] for b in blocos] == ["1- AGENTE DE NUVENS (Prefeitura)", "ANALISTA DE NUVENS (Prefeitura)"]
    gabaritos = [("GABARITO DEFINITIVO - PROVA OBJETIVA - OPÇÃO 1", blocos)]
    assert ms.escolher_gabarito("1- AGENTE DE NUVENS", "", gabaritos) == outro
    assert ms.escolher_gabarito("ANALISTA DE NUVENS", "", gabaritos) == inventada.respostas_certas()


@precisa_da_fonte
def test_tabelas_sem_nome_do_cargo_nunca_se_juntam(tmp_path):
    """Sem nome de cargo que o leitor ache, cada tabela fica sozinha: nenhum cargo recebe as respostas
    de outro, e a prova fica sem gabarito."""
    outro = {n: "A" for n in range(1, 7)}
    caminho = inventada.gabarito_varios_cargos(tmp_path / "g.pdf", [(None, None, outro), (None, None, inventada.respostas_certas())])
    with pymupdf.open(caminho) as documento:
        blocos = ms.ler_gabarito(documento)
    assert [b["respostas"] for b in blocos] == [outro, inventada.respostas_certas()]
    assert ms.escolher_gabarito("ANALISTA DE NUVENS", "", [("GABARITO DEFINITIVO - PROVA OBJETIVA", blocos)]) is None


def test_gabarito_preliminar_nao_vale():
    documento = pymupdf.open()
    documento.new_page().insert_text((72, 72), "Gabarito Preliminar\nQUESTÃO RESPOSTA\n1 A")
    assert ms.ler_gabarito(documento) is None


def _blocos(*pares):
    return [{"rotulo": r, "tipo": t, "respostas": {1: letra, 2: letra, 3: letra, 4: letra, 5: letra}} for r, t, letra in pares]


def test_escolher_o_gabarito_da_prova():
    varios = [("GABARITO DEFINITIVO - PROVA OBJETIVA", _blocos(("AUXILIAR DE CHUVAS", None, "A"), ("ANALISTA DE NUVENS", None, "B")))]
    assert ms.escolher_gabarito("ANALISTA DE NUVENS", "", varios)[1] == "B"
    assert ms.escolher_gabarito("PROVA OBJETIVA", "AUXILIAR DE CHUVAS", varios)[1] == "A"  # o cargo veio da capa
    assert ms.escolher_gabarito("MOTORISTA", "", varios) is None  # nenhum parecido: sem gabarito, nunca o errado
    # Um arquivo por cargo: o cargo no nome do arquivo; "PLANEJ." vale por "PLANEJAMENTO"
    por_cargo = [("GABARITO DEFINITIVO - ANALISTA DE PLANEJ. E ORÇAMENTO", _blocos((None, None, "C"))),
                 ("GABARITO DEFINITIVO - ANALISTA DE CONVÊNIOS", _blocos((None, None, "D")))]  # fmt: skip
    assert ms.escolher_gabarito("ANALISTA DE PLANEJAMENTO E ORÇAMENTO - SUPERIOR - Redação", "", por_cargo)[1] == "C"
    # O número da prova ("prova 02", "PROVA 2") escolhe entre os gabaritos do mesmo cargo
    tipos = [("GABARITO DEFINITIVO RETIFICADO - PROVA OBJETIVA", _blocos(("FISCAL DE CHUVAS", "1", "A"), ("FISCAL DE CHUVAS", "2", "E")))]
    assert ms.escolher_gabarito("FISCAL DE CHUVAS prova 02", "", tipos)[1] == "E"
    so_tipo = [("GABARITO PROVA OBJETIVA 1 - DEFINITIVO", _blocos((None, None, "A"))), ("GABARITO PROVA OBJETIVA 3 - DEFINITIVO", _blocos((None, None, "C")))]
    assert ms.escolher_gabarito("prova-3", "", so_tipo)[1] == "C"
    # O lugar no nome do arquivo ("GAROA - ") não atrapalha; um gabarito só vale para a prova
    assert ms.escolher_gabarito("GAROA - PROCURADOR", "", [("GABARITO DEFINITIVO - PROCURADOR", _blocos((None, None, "B")))], "Garoa")[1] == "B"
    assert ms.escolher_gabarito("PROVA EMOP", "", [("GABARITO DEFINITIVO - PROVA OBJETIVA", _blocos((None, None, "D")))])[1] == "D"
    # Num concurso com vários cargos, um gabarito sem nome de cargo não vale para qualquer prova
    sem_nome = [("GABARITO DEFINITIVO - PROVA OBJETIVA", _blocos((None, None, "D")))]
    assert ms.escolher_gabarito("CONTADOR", "", sem_nome, um_cargo=False) is None


def test_gabarito_retificado_vale_mais_que_o_anterior():
    anterior = ("GABARITO DEFINITIVO - PROVA OBJETIVA", _blocos(("FISCAL DE CHUVAS", "1", "A"), ("FISCAL DE CHUVAS", "2", "B"),
                                                                ("GUARDA DE NUVENS", "1", "C")))  # fmt: skip
    retificado = ("GABARITO DEFINITIVO RETIFICAO - PROVA OBJETIVA", _blocos(("FISCAL DE CHUVAS", "1", "D"), ("FISCAL DE CHUVAS", "2", "E")))
    for ordem in ([anterior, retificado], [retificado, anterior]):
        assert ms.escolher_gabarito("FISCAL DE CHUVAS prova 01", "", ordem)[1] == "D"
        assert ms.escolher_gabarito("FISCAL DE CHUVAS prova 02", "", ordem)[1] == "E"
        assert ms.escolher_gabarito("GUARDA DE NUVENS prova 01", "", ordem)[1] == "C"  # o retificado não tem: vale o anterior
    # Um arquivo por cargo: "GABARITO DEFINITIVO RETIFICADO - MÉDICO (GEADA)" troca "GABARITO DEFINITIVO - MÉDICO (GEADA)"
    por_cargo = [("GABARITO DEFINITIVO - MÉDICO (GEADA)", _blocos((None, None, "A"))),
                 ("GABARITO DEFINITIVO RETIFICADO - MÉDICO (GEADA)", _blocos((None, None, "B"))),
                 ("GABARITO DEFINITIVO - MÉDICO (GARANTIA)", _blocos((None, None, "C")))]  # fmt: skip
    assert ms.escolher_gabarito("GHC3 - MÉDICO (GEADA)", "", por_cargo)[1] == "B"


@pytest.fixture(scope="module")
def fontes(tmp_path_factory, pdfs):
    fontes = tmp_path_factory.mktemp("concurso") / "fontes"
    pasta = fontes / "msconcursos" / "pdf" / "901-nuvens-altas"
    (pasta / "gabaritos").mkdir(parents=True)
    (pasta / "2221--ANALISTA_DE_NUVENS.pdf").write_bytes(pdfs["prova"].read_bytes())
    (pasta / "gabaritos" / "4441--GABARITO_DEFINITIVO_-_PROVA_OBJETIVA.pdf").write_bytes(pdfs["varios"].read_bytes())
    concurso = {"slug": "901-nuvens-altas", "nome": "PREFEITURA MUNICIPAL DE NUVENS ALTAS, MS", "orgao": "Prefeitura de Nuvens Altas",
                "ano": 2026, "url": "", "banca": ms.BANCA, "fora": [],
                "linhas": [{"cargo": "ANALISTA DE NUVENS", "prova": {"url": "", "nome": "ANALISTA DE NUVENS",
                                                                     "arquivo": "pdf/901-nuvens-altas/2221--ANALISTA_DE_NUVENS.pdf", "baixado": True}}],
                "gabaritos": [{"url": "", "nome": "GABARITO DEFINITIVO - PROVA OBJETIVA",
                               "arquivo": "pdf/901-nuvens-altas/gabaritos/4441--GABARITO_DEFINITIVO_-_PROVA_OBJETIVA.pdf", "baixado": True}]}  # fmt: skip
    (fontes / "msconcursos" / "concursos").mkdir()
    (fontes / "msconcursos" / "concursos" / "901-nuvens-altas.json").write_text(json.dumps(concurso), encoding="utf8")
    assert ms.preparar(fontes, avisar=lambda m: None, processos=1) == {"provas": 1, "questoes": 6, "com_gabarito": 1, "sem_texto": 0, "erros": 0}
    return fontes


@precisa_da_fonte
def test_cargo_do_nome_do_concurso_quando_a_prova_so_tem_numero(tmp_path, pdfs):
    """"prova-1", sem cargo na capa: o cargo vem de "CONCURSO PÚBLICO PARA ... ."."""
    pasta = tmp_path / "msconcursos"
    (pasta / "pdf" / "77-nuvens").mkdir(parents=True)
    (pasta / "pdf" / "77-nuvens" / "prova-1.pdf").write_bytes(pdfs["prova"].read_bytes())
    concurso = {"slug": "77-nuvens", "nome": "CONCURSO PÚBLICO PARA VIGIA DE NUVENS DE CLASSE I (FEMININO).", "orgao": "Secretaria das Nuvens",
                "ano": 2017, "linhas": [{"cargo": "prova-1", "prova": {"nome": "prova-1", "arquivo": "pdf/77-nuvens/prova-1.pdf", "baixado": True}}]}  # fmt: skip
    capa_original = ms.cargo_da_capa
    try:
        ms.cargo_da_capa = lambda caminho: ""
        ms.preparar_uma(pasta, concurso, concurso["linhas"][0], [])
    finally:
        ms.cargo_da_capa = capa_original
    lida = json.loads(next((pasta / "lidas").glob("*/*.json")).read_text(encoding="utf8"))
    assert lida["cargo_pagina"] == "Vigia de Nuvens de Classe I (feminino)"


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert ms.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "msconcursos", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 6
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"]) == ("MS Concursos", "Prefeitura de Nuvens Altas", "Analista de Nuvens", 2026)
    for numero, letra in inventada.respostas_certas().items():
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == letra
        assert (q["situacao"] == "anulada") is (letra is None)


@precisa_da_fonte
def test_comandos_aceitam_a_ms_concursos(tmp_path, fontes):
    for comando in (["programa.ler_provas", "msconcursos", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "msconcursos", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
    assert "1 prova" in saida.stdout
