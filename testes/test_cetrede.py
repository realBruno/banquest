"""CETREDE: página do concurso, pacotes, coleta, gabaritos, escolha do cargo, leitura e entrada das provas.
Tudo inventado: prefeituras, cargos, textos e questões."""

import json
import shutil
import subprocess
import sys
import urllib.error
import zipfile
from io import BytesIO
from pathlib import Path

import pymupdf
import pytest

from programa.fontes import cetrede, msconcursos, rede
from programa.regras import bancas, questoes
from testes import prova_cetrede_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")
precisa_do_unrar = pytest.mark.skipif(not shutil.which("unrar"), reason="sem o unrar no sistema")

BASE = cetrede.SITE + "Concursos_PDF/002_Concurso/"
LINKS = [
    ("Edital de abertura", BASE + "002_Edital.pdf"),
    ("Gabaritos Preliminares – Nível Superior", BASE + "002_GABP_Superior.pdf"),
    ("Provas – Nível Superior", BASE + "002_PROV_Superior.rar"),
    ("Provas – Nível Médio", BASE + "002_PROV_Medio.pdf"),
    ("Prova do Curso de Formação", BASE + "002_PROV_CURSO.pdf"),
    ("Gabaritos Oficiais – Nível Superior", BASE + "002_GABO_Superior.pdf"),
    ("Republicação dos Gabaritos Oficiais – Nível Superior", BASE + "002_GABO_SuperiorR01.pdf"),
    ("Gabaritos Oficiais – Nível Médio", BASE + "002_GABO_Medio.pdf"),
    ("Notas Finais por Ordem de Classificação", BASE + "002_NFPO_Superior.pdf"),
    ("Resultado dos Títulos", BASE + "002_Titulos.pdf"),
]


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("cetrede")
    outro = {n: "A" for n in range(3, 7)}
    certas = inventada.respostas_certas()
    gerais = {n: certas[n] for n in (1, 2)}
    especificas = {n: certas[n] for n in range(3, 7)}
    return {
        "caderno": inventada.caderno(pasta / "caderno.pdf"),
        "medio": inventada.caderno(pasta / "medio.pdf", cargo="AUXILIAR DE CHUVAS"),
        "gabarito": inventada.gabarito(pasta / "gabarito.pdf", [(None, gerais, [("AGENTE DE VENTOS", outro), ("ANALISTA DE NUVENS", especificas)])]),
        "gerais": gerais, "especificas": especificas,
    }  # fmt: skip


def _ler(caminho):
    with pymupdf.open(caminho) as documento:
        return cetrede.ler_gabarito(documento)


# A página do concurso


@precisa_da_fonte
def test_pagina_do_concurso_so_provas_e_gabaritos_oficiais():
    corpo = inventada.pagina_do_concurso("Concurso Público de Nuvens Altas - CE", "executar o Concurso Público", LINKS)
    with pymupdf.open(stream=corpo, filetype="pdf") as documento:
        pagina = cetrede.ler_pagina(documento)
    assert pagina["titulo"] == "Concurso Público de Nuvens Altas - CE"
    assert pagina["e_concurso"]
    assert [(p["grupo"], p["url"].rsplit("/", 1)[-1]) for p in pagina["provas"]] == [("Superior", "002_PROV_Superior.rar"), ("Medio", "002_PROV_Medio.pdf")]
    assert [(g["grupo"], g["republicacao"]) for g in pagina["gabaritos"]] == [("Superior", False), ("Superior", True), ("Medio", False)]


@precisa_da_fonte
@pytest.mark.parametrize("titulo, frase", [("Seleção Pública para Agente Comunitário de Saúde de Nuvens - CE", "executar a Seleção Pública"),
                                           ("Prefeitura de Nuvens – CE PROCESSO SELETIVO SIMPLIFICADO (PSS)", "executar o Processo Seletivo"),
                                           ("Seleção Pública dos Gestores Escolares", "executar o Concurso Público")])  # fmt: skip
def test_selecao_e_processo_seletivo_nao_sao_concurso(titulo, frase):
    corpo = inventada.pagina_do_concurso(titulo, frase, LINKS)
    with pymupdf.open(stream=corpo, filetype="pdf") as documento:
        assert not cetrede.ler_pagina(documento)["e_concurso"]


# Os pacotes


@precisa_da_fonte
@precisa_do_unrar
def test_pacote_rar_so_pdfs_e_sem_pastas(tmp_path, pdfs):
    caderno = pdfs["caderno"].read_bytes()
    pacote = inventada.rar([("NIVEL SUPERIOR/ANALISTA DE NUVENS.pdf", caderno), ("Leia-me.txt", b"oi"),
                            ("../../FUGA.pdf", caderno), ("ESTRAGADO.pdf", b"nada")])  # fmt: skip
    destino = tmp_path / "pdf" / "002" / "Superior"
    assert cetrede.extrair(pacote, destino) == [("ANALISTA DE NUVENS.pdf", "ANALISTA_DE_NUVENS.pdf"), ("FUGA.pdf", "FUGA.pdf")]
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.pdf")) == [
        "pdf/002/Superior/ANALISTA_DE_NUVENS.pdf", "pdf/002/Superior/FUGA.pdf"]  # nada fora da pasta  # fmt: skip


@precisa_da_fonte
def test_pacote_zip_tambem(tmp_path, pdfs):
    corpo = BytesIO()
    with zipfile.ZipFile(corpo, "w") as pacote:
        pacote.writestr("Médio/AUXILIAR DE CHUVAS.pdf", pdfs["medio"].read_bytes())
        pacote.writestr("AUXILIAR DE CHUVAS.pdf", pdfs["medio"].read_bytes())  # o mesmo nome: ganha um número
    assert cetrede.extrair(corpo.getvalue(), tmp_path / "Medio") == [("AUXILIAR DE CHUVAS.pdf", "AUXILIAR_DE_CHUVAS.pdf"),
                                                                     ("AUXILIAR DE CHUVAS.pdf", "AUXILIAR_DE_CHUVAS-2.pdf")]  # fmt: skip


# A coleta


@pytest.fixture
def site(monkeypatch, pdfs):
    paginas = {
        cetrede.endereco_da_pagina(2): inventada.pagina_do_concurso("Concurso Público de Nuvens Altas - CE", "executar o Concurso Público", LINKS),
        cetrede.endereco_da_pagina(3): inventada.pagina_do_concurso("Seleção Pública de Nuvens Altas - CE", "executar a Seleção Pública", LINKS),
        BASE + "002_PROV_Superior.rar": inventada.rar([("ANALISTA DE NUVENS.pdf", pdfs["caderno"].read_bytes())]),
        BASE + "002_PROV_Medio.pdf": pdfs["medio"].read_bytes(),
        BASE + "002_GABO_Superior.pdf": pdfs["gabarito"].read_bytes(),
        BASE + "002_GABO_SuperiorR01.pdf": pdfs["gabarito"].read_bytes(),
        BASE + "002_GABO_Medio.pdf": pdfs["gabarito"].read_bytes(),
    }  # fmt: skip
    pedidos = []

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco in paginas:
            return paginas[endereco]
        if "_Concurso" in endereco:
            raise urllib.error.HTTPError(endereco, 404, "Not Found", {}, None)
        raise AssertionError(f"pedido inesperado: {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


@precisa_da_fonte
@precisa_do_unrar
def test_coleta_procura_pelo_numero_e_baixa_cadernos_e_gabaritos_oficiais(tmp_path, site):
    totais = cetrede.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 1, "com_provas": 1, "provas": 2, "gabaritos": 3, "falhas": 0}
    paginas = [p for p in site if p.endswith(tuple(f"Concurso{n:03d}.pdf" for n in range(1, 500)))]
    assert len(paginas) == 60  # para 30 números depois de max(última achada, 30)
    ficha = json.loads((tmp_path / "cetrede" / "concursos" / "002.json").read_text(encoding="utf8"))
    assert (ficha["nome"], ficha["banca"]) == ("Concurso Público de Nuvens Altas - CE", "CETREDE")
    assert [(l["grupo"], l["prova"]["nome"], l["prova"]["arquivo"]) for l in ficha["linhas"]] == [
        ("Superior", "ANALISTA DE NUVENS.pdf", "pdf/002/Superior/ANALISTA_DE_NUVENS.pdf"),
        ("Medio", "002_PROV_Medio.pdf", "pdf/002/Medio/002_PROV_Medio.pdf")]  # fmt: skip
    assert [g["arquivo"] for g in ficha["gabaritos"]] == ["pdf/002/gabaritos/002_GABO_Superior.pdf", "pdf/002/gabaritos/002_GABO_SuperiorR01.pdf",
                                                          "pdf/002/gabaritos/002_GABO_Medio.pdf"]  # fmt: skip
    assert not (tmp_path / "cetrede" / "concursos" / "003.json").exists()  # a seleção fica de fora
    assert not any(x in p for p in site for x in ("GABP", "NFPO", "Titulos", "CURSO", "Edital"))  # nada com nomes de candidatos
    antes = len(site)
    assert cetrede.coletar(tmp_path, avisar=lambda m: None)["provas"] == 2
    assert not [p for p in site[antes:] if "_PROV_" in p or "_GABO_" in p]  # o que já foi baixado não se baixa de novo


def test_coleta_para_quando_o_site_recusa(tmp_path, monkeypatch):
    def baixar(endereco, **_):
        raise rede.Recusado("403")

    monkeypatch.setattr(rede, "baixar", baixar)
    with pytest.raises(rede.Recusado):
        cetrede.coletar(tmp_path, avisar=lambda m: None)


# Os gabaritos


@precisa_da_fonte
def test_gabarito_gerais_e_cargos(pdfs):
    lido = _ler(pdfs["gabarito"])
    assert (lido["orgao"], lido["ano"]) == ("PREFEITURA MUNICIPAL DE NUVENS ALTAS", 2026)
    respostas = dict(cetrede.respostas_dos_cargos(lido))
    assert list(respostas) == ["AGENTE DE VENTOS", "ANALISTA DE NUVENS"]
    assert respostas["ANALISTA DE NUVENS"] == inventada.respostas_certas()  # gerais + as dele; NULA é anulada
    assert respostas["AGENTE DE VENTOS"] == {**pdfs["gerais"], 3: "A", 4: "A", 5: "A", 6: "A"}


@precisa_da_fonte
def test_cada_cargo_usa_os_gerais_do_seu_turno(tmp_path):
    caminho = inventada.gabarito(tmp_path / "g.pdf", [("AGENTE DE VENTOS", {1: "A", 2: "B"}, [("AGENTE DE VENTOS", {3: "C"})]),
                                                     ("ANALISTA DE NUVENS / AUXILIAR DE CHUVAS", {1: "D", 2: "E"},
                                                      [("ANALISTA DE NUVENS", {3: "A"}), ("AUXILIAR DE CHUVAS", {3: "B"})])])  # fmt: skip
    assert cetrede.respostas_dos_cargos(_ler(caminho)) == [("AGENTE DE VENTOS", {1: "A", 2: "B", 3: "C"}),
                                                          ("ANALISTA DE NUVENS", {1: "D", 2: "E", 3: "A"}),
                                                          ("AUXILIAR DE CHUVAS", {1: "D", 2: "E", 3: "B"})]  # fmt: skip


@precisa_da_fonte
def test_republicacao_so_dos_gerais_vale_para_todos(tmp_path, pdfs):
    original = _ler(pdfs["gabarito"])
    caminho = inventada.gabarito(tmp_path / "r.pdf", [(None, {1: None, 2: "A"}, [])],
                                 titulo="REPUBLICAÇÃO DOS GABARITOS OFICIAIS\nDOS CARGOS ABAIXO – NA DATA DE 18/10/2026")  # fmt: skip
    junto = dict(cetrede.respostas_dos_cargos(cetrede.juntar(original, _ler(caminho))))
    assert junto["ANALISTA DE NUVENS"] == {**inventada.respostas_certas(), 1: None, 2: "A"}
    assert junto["AGENTE DE VENTOS"][1] is None
    assert dict(cetrede.respostas_dos_cargos(original))["ANALISTA DE NUVENS"][1] == "B"  # o original fica como estava


@precisa_da_fonte
def test_republicacao_de_um_cargo_troca_so_ele(tmp_path, pdfs):
    original = _ler(pdfs["gabarito"])
    caminho = inventada.gabarito(tmp_path / "r.pdf", [(None, None, [("AGENTE DE VENTOS", {3: "E", 4: "E", 5: "E", 6: "E"}),
                                                                   ("FISCAL DE BRISAS", {3: "B", 4: "B", 5: "B", 6: "B"})])])  # fmt: skip
    junto = dict(cetrede.respostas_dos_cargos(cetrede.juntar(original, _ler(caminho))))
    assert junto["AGENTE DE VENTOS"] == {**pdfs["gerais"], 3: "E", 4: "E", 5: "E", 6: "E"}
    assert junto["ANALISTA DE NUVENS"] == inventada.respostas_certas()
    assert junto["FISCAL DE BRISAS"] == {**pdfs["gerais"], 3: "B", 4: "B", 5: "B", 6: "B"}  # cargo novo, com os gerais do original


@precisa_da_fonte
def test_aviso_da_banca_entre_os_cargos_nao_entra_no_nome(tmp_path):
    caminho = inventada.gabarito(tmp_path / "g.pdf", [(None, {1: "A"}, [
        ("ANALISTA DE NUVENS – INGLÊS", None),
        "DEVIDO A PROBLEMAS TÉCNICOS NA PROVA DE CONHECIMENTOS ESPECÍFICOS PARA ANALISTA DE NUVENS – INGLÊS,",
        "A MESMA FOI ANULADA E SERÁ REPETIDA NO DIA 19 DE DEZEMBRO DE 2026.",
        ("ANALISTA DE NUVENS – LIBRAS", {2: "B"})])])  # fmt: skip
    assert cetrede.respostas_dos_cargos(_ler(caminho)) == [("ANALISTA DE NUVENS – LIBRAS", {1: "A", 2: "B"})]


@precisa_da_fonte
def test_gabarito_sem_titulos_so_o_cargo_e_as_linhas(tmp_path):
    caminho = inventada.gabarito(tmp_path / "g.pdf", [(None, None, [("GUARDA DE NUVENS", {1: "C", 2: None})])], nivel="MÉDIO", titulos=False)
    assert cetrede.respostas_dos_cargos(_ler(caminho)) == [("GUARDA DE NUVENS", {1: "C", 2: None})]


@precisa_da_fonte
def test_cargo_no_titulo_e_especificas_sem_nome(tmp_path):
    caminho = inventada.gabarito(tmp_path / "g.pdf", [(None, {1: "A", 2: "B"}, [("", {3: "C", 4: None})])], cargo_no_titulo="AGENTE DE NUVENS")
    assert cetrede.respostas_dos_cargos(_ler(caminho)) == [("AGENTE DE NUVENS", {1: "A", 2: "B", 3: "C", 4: None})]


@precisa_da_fonte
def test_gabarito_preliminar_com_nome_de_oficial_nao_vale(tmp_path, pdfs):
    """O arquivo se chama GABO (oficial), mas o título diz "GABARITOS PRELIMINARES": fica de fora."""
    pasta = tmp_path / "cetrede"
    (pasta / "pdf" / "002" / "gabaritos").mkdir(parents=True)
    inventada.gabarito(pasta / "pdf" / "002" / "gabaritos" / "002_GABO_Medio.pdf", [(None, pdfs["gerais"], [("ANALISTA DE NUVENS", pdfs["especificas"])])],
                       titulo="GABARITOS PRELIMINARES")  # fmt: skip
    (pasta / "pdf" / "002" / "gabaritos" / "002_GABO_Superior.pdf").write_bytes(pdfs["gabarito"].read_bytes())
    assert _ler(pasta / "pdf" / "002" / "gabaritos" / "002_GABO_Medio.pdf")["preliminar"]
    concurso = {"gabaritos": [{"grupo": g, "arquivo": f"pdf/002/gabaritos/002_GABO_{g}.pdf", "baixado": True} for g in ("Medio", "Superior")]}
    assert list(cetrede._gabaritos_do_concurso(pasta, concurso)) == ["Superior"]


def test_linha_de_letras_que_nao_bate_estraga_so_aquele_cargo():
    lido = {"orgao": "", "ano": 2026, "gerais": [{"respostas": {1: "A"}, "quebrado": False}],
            "cargos": [{"rotulo": "A", "geral": 0, "respostas": {2: "B"}, "quebrado": True},
                       {"rotulo": "B", "geral": 0, "respostas": {2: "C"}, "quebrado": False}]}  # fmt: skip
    assert cetrede.respostas_dos_cargos(lido) == [("B", {1: "A", 2: "C"})]


# A escolha do cargo


def test_escolher_o_cargo_pelo_nome():
    candidatos = [("CIRURGIÃO DENTISTA", {1: "A"}), ("CIRURGIÃO DENTISTA – HOSPITAL", {1: "B"}), ("FISCAL DE TRIBUTOS MUNICIPAIS", {1: "C"}),
                  ("MOTORISTA ( CATEGORIA D )", {1: "D"})]  # fmt: skip
    assert cetrede.escolher(["CIRURGIÃO DENTISTA"], candidatos)[0] == {1: "A"}
    assert cetrede.escolher(["CIRURGIÃO DENTISTA - HOSPITAL"], candidatos)[0] == {1: "B"}
    assert cetrede.escolher(["FISCAL DE TRIBUTO MUNICIPAIS"], candidatos)[0] == {1: "C"}  # o nome do arquivo com erro
    assert cetrede.escolher(["MOTORISTA (CATEGORIA D)"], candidatos)[0] == {1: "D"}
    assert cetrede.escolher(["Modelo Para Arquivos - Copia", ""], candidatos)[0] is None  # o arquivo-modelo que veio no pacote
    assert cetrede.escolher(["PROFESSOR PEB II - GEOGRAFIA - OK"], [("PROFESSOR DE EDUCAÇÃO BÁSICA II - GEOGRAFIA", {1: "A"}),
                                                                ("PROFESSOR DE EDUCAÇÃO BÁSICA II - HISTÓRIA", {1: "B"})])[0] == {1: "A"}  # fmt: skip
    assert cetrede.escolher(["PROFESSOR PEB II - LÍNGUA INGLESA"], [("PROFESSOR DE EDUCAÇÃO BÁSICA II - LINGUAGENS E CÓDIGOS – LÍNGUA INGLESA", {1: "C"}),
                                                                ("PROFESSOR DE EDUCAÇÃO BÁSICA II - LINGUAGENS E CÓDIGOS – LÍNGUA PORTUGUESA", {1: "D"})])[0] == {1: "C"}  # fmt: skip
    assert cetrede.escolher(["CIRURGIÃO DENTISTA - PROTESISTA"], [("CIRURGIÃO DENTISTA", {1: "A"})])[0] is None  # o nome do caderno é que precisa caber no do gabarito
    assert cetrede.escolher(["TÉCNICO EM ARQUITETURA E PESCA", "TÉCNICO EM AQUICULTURA E PESCA"],
                            [("TÉCNICO EM AQUICULTURA E PESCA", {1: "E"})])[0] == {1: "E"}  # o cabeçalho com erro, o arquivo certo  # fmt: skip


def test_caderno_sozinho_aceita_o_unico_gabarito_do_grupo():
    assert cetrede.escolher(["002_PROV_Medio", ""], [("", {1: "A"})], sozinho=True)[0] == {1: "A"}  # só gerais
    assert cetrede.escolher(["002_PROV_Medio", "OPERADOR DE MOTOSSERRA"], [("OPERADOR DE MOTOSERRA", {1: "B"})], sozinho=True)[0] == {1: "B"}
    assert cetrede.escolher(["002_PROV_Medio", ""], [("", {1: "A"})], sozinho=False)[0] is None


def test_grupo_primeiro_depois_vizinhos_e_no_resto_so_nome_igual():
    def lido(*cargos):
        return {"orgao": "", "ano": 2026, "gerais": [{"respostas": {1: "A"}, "quebrado": False}],
                "cargos": [{"rotulo": r, "geral": 0, "respostas": {2: x}, "quebrado": False} for r, x in cargos]}  # fmt: skip

    gabaritos = {"Superior": lido(("ANALISTA DE NUVENS", "B")), "MedioM": lido(("AGENTE DE VENTOS", "C")),
                 "MedioT": lido(("AUXILIAR DE CHUVAS", "D")), "Magisterio": lido(("ANALISTA DE NUVEM", "E"), ("FISCAL", "A"))}  # fmt: skip
    assert cetrede.escolher_no_concurso("Superior", ["ANALISTA DE NUVENS"], gabaritos)[::2] == ({1: "A", 2: "B"}, "Superior")
    assert cetrede.escolher_no_concurso("Medio", ["AUXILIAR DE CHUVAS"], gabaritos)[::2] == ({1: "A", 2: "D"}, "MedioT")
    assert cetrede.escolher_no_concurso("Fundamental", ["FISCAL"], gabaritos)[::2] == ({1: "A", 2: "A"}, "Magisterio")
    assert cetrede.escolher_no_concurso("Fundamental", ["AGENTE DE VENTO"], gabaritos)[0] is None  # noutro grupo, só com o nome igual


def test_gabarito_precisa_ter_resposta_para_quase_todas_as_questoes_do_caderno():
    """A prova de inglês foi anulada e refeita: o gabarito da prova nova (só de 41 a 60) não serve para o
    caderno antigo, de 60 questões."""
    gabaritos = {"MagisterioING": {"orgao": "", "ano": 2021, "gerais": [],
                                   "cargos": [{"rotulo": "PROFESSOR PEB II – LÍNGUA INGLESA", "geral": None, "respostas": {n: "A" for n in range(41, 61)}, "quebrado": False}]}}  # fmt: skip
    assert cetrede.escolher_no_concurso("Magisterio", ["PROFESSOR PEB II - INGLÊS"], gabaritos, numeros=set(range(1, 61)))[0] is None
    assert cetrede.escolher_no_concurso("Magisterio", ["PROFESSOR PEB II - LÍNGUA INGLESA"], gabaritos, numeros=set(range(41, 61)))[0] is not None


# O caderno


@precisa_da_fonte
def test_cabecalho_do_caderno_e_nome_do_cargo(pdfs):
    assert cetrede.cabecalho(pdfs["caderno"]) == {"orgao": "PREFEITURA MUNICIPAL DE NUVENS ALTAS", "uf": "CE", "cargo": "ANALISTA DE NUVENS", "ano": 2026}
    assert cetrede.nome_do_cargo("MOTORISTA (CATEGORIA AB )") == "Motorista (Categoria AB)"
    assert cetrede.nome_do_cargo("CIRURGIÃO DENTISTA – HOSPITAL") == "Cirurgião Dentista – Hospital"
    assert cetrede.nome_do_cargo("PROFESSOR – PEB II – AEE") == "Professor – PEB II – AEE"
    assert cetrede.nome_do_cargo("PSICÓLOGO – NASF") == "Psicólogo – NASF"
    assert cetrede.nome_do_cargo("PROFESSOR – PEB II – EDUCAÇÃO FÍSICA") == "Professor – PEB II – Educação Física"


@pytest.fixture(scope="module")
def fontes(tmp_path_factory, pdfs):
    fontes = tmp_path_factory.mktemp("concurso") / "fontes"
    pasta = fontes / "cetrede" / "pdf" / "002"
    (pasta / "Superior").mkdir(parents=True)
    (pasta / "gabaritos").mkdir()
    (pasta / "Superior" / "ANALISTA_DE_NUVENS.pdf").write_bytes(pdfs["caderno"].read_bytes())
    (pasta / "Superior" / "COPIA.pdf").write_bytes(pdfs["caderno"].read_bytes())  # o mesmo arquivo de novo: uma prova só
    (pasta / "gabaritos" / "002_GABO_Superior.pdf").write_bytes(pdfs["gabarito"].read_bytes())
    concurso = {"slug": "002", "numero": 2, "nome": "Concurso Público de Nuvens Altas - CE", "url": "", "banca": cetrede.BANCA, "fora": [],
                "linhas": [{"grupo": "Superior", "prova": {"url": "", "nome": "ANALISTA DE NUVENS.pdf", "arquivo": "pdf/002/Superior/ANALISTA_DE_NUVENS.pdf", "baixado": True}},
                           {"grupo": "Superior", "prova": {"url": "", "nome": "COPIA.pdf", "arquivo": "pdf/002/Superior/COPIA.pdf", "baixado": True}}],
                "gabaritos": [{"url": "", "grupo": "Superior", "republicacao": False, "arquivo": "pdf/002/gabaritos/002_GABO_Superior.pdf", "baixado": True}]}  # fmt: skip
    (fontes / "cetrede" / "concursos").mkdir()
    (fontes / "cetrede" / "concursos" / "002.json").write_text(json.dumps(concurso), encoding="utf8")
    assert cetrede.preparar(fontes, avisar=lambda m: None, processos=1) == {"provas": 1, "questoes": 6, "com_gabarito": 1, "sem_texto": 0, "erros": 0}
    return fontes


@precisa_da_fonte
def test_leitura_com_orgao_cargo_ano_e_gabarito(fontes):
    lida = json.loads((fontes / "cetrede" / "lidas" / "002" / "Superior" / "ANALISTA_DE_NUVENS.json").read_text(encoding="utf8"))
    assert (lida["banca"], lida["concurso"], lida["cargo_pagina"], lida["ano"]) == ("CETREDE", "Prefeitura Municipal de Nuvens Altas/CE", "Analista de Nuvens", 2026)
    assert lida["gabarito"]["respostas"] == {str(n): r for n, r in inventada.respostas_certas().items()}
    assert lida["gabarito_de"] == "Superior: ANALISTA DE NUVENS"
    assert lida["questoes"][1]["enunciado"] == "Em “A nuvem ______ esqueceu”, a palavra do texto que falta indica"
    assert [q["texto"] for q in lida["questoes"]] == [1, 1, None, None, None, None]
    aceitas, problemas = bancas.conferir(lida)
    assert len(aceitas) == 6 and not problemas


@precisa_da_fonte
def test_caderno_so_da_parte_especifica_comeca_em_41(tmp_path, pdfs):
    """O caderno da prova refeita tem só as questões 41 a 46; o gabarito do cargo vai de 1 a 46 (os gerais
    valem da primeira aplicação). As questões ficam com os números do caderno, e o gabarito, só com eles."""
    caminho = inventada.caderno(tmp_path / "c41.pdf", inicio=41)
    lida = msconcursos.ler_prova(caminho)
    assert [q["numero"] for q in lida["questoes"]] == list(range(41, 47))
    assert lida["questoes"][1]["enunciado"] == "Em “A nuvem ______ esqueceu”, a palavra do texto que falta indica"
    assert [len(q["alternativas"]) for q in lida["questoes"]] == [5] * 6
    pasta = tmp_path / "cetrede"
    (pasta / "pdf" / "002" / "SuperiorING").mkdir(parents=True)
    (pasta / "pdf" / "002" / "gabaritos").mkdir()
    (pasta / "pdf" / "002" / "SuperiorING" / "002_PROV_SuperiorING.pdf").write_bytes(caminho.read_bytes())
    certas = {n + 40: r for n, r in inventada.respostas_certas().items()}
    inventada.gabarito(pasta / "pdf" / "002" / "gabaritos" / "002_GABO_SuperiorING.pdf",
                       [(None, {n: "A" for n in range(1, 41)}, [("ANALISTA DE NUVENS", certas)])])  # fmt: skip
    concurso = {"slug": "002", "numero": 2, "nome": "", "url": "", "banca": cetrede.BANCA, "fora": [],
                "linhas": [{"grupo": "SuperiorING", "prova": {"url": "", "nome": "002_PROV_SuperiorING.pdf", "arquivo": "pdf/002/SuperiorING/002_PROV_SuperiorING.pdf", "baixado": True}}],
                "gabaritos": [{"url": "", "grupo": "SuperiorING", "republicacao": False, "arquivo": "pdf/002/gabaritos/002_GABO_SuperiorING.pdf", "baixado": True}]}  # fmt: skip
    (pasta / "concursos").mkdir()
    (pasta / "concursos" / "002.json").write_text(json.dumps(concurso), encoding="utf8")
    assert cetrede.preparar(tmp_path, avisar=lambda m: None, processos=1)["com_gabarito"] == 1
    lida = json.loads((pasta / "lidas" / "002" / "SuperiorING" / "002_PROV_SuperiorING.json").read_text(encoding="utf8"))
    assert lida["gabarito"]["respostas"] == {str(n): r for n, r in certas.items()}
    aceitas, problemas = bancas.conferir(lida)
    assert len(aceitas) == 6 and not problemas


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert cetrede.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "cetrede", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 6
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"]) == ("CETREDE", "Prefeitura Municipal de Nuvens Altas/CE", "Analista de Nuvens", 2026)
    for numero, letra in inventada.respostas_certas().items():
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == letra
        assert (q["situacao"] == "anulada") is (letra is None)


@precisa_da_fonte
def test_comandos_aceitam_a_cetrede(tmp_path, fontes):
    for comando in (["programa.ler_provas", "cetrede", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "cetrede", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
    assert "1 prova" in saida.stdout
    ajuda = subprocess.run([sys.executable, "-m", "programa.coletar", "--help"], cwd=PROJETO, capture_output=True, text=True, timeout=60)
    assert "cetrede" in ajuda.stdout
