"""Fundação CEFETMINAS: lista (formulário ASP.NET), página do concurso, coleta, gabaritos, escolha do
cargo, leitura e entrada das provas. Tudo inventado: instituto, cargos, textos e questões."""

import io
import json
import urllib.error
import zipfile

import pytest

from programa.fontes import cefetminas, rede
from testes import prova_cefetminas_em_pdf as inventada

S = cefetminas.SITE
DOC = S + "/documentos/"
DETALHE = S + "/site/processo_seletivo_detalhes.aspx?id="


# A lista e a página do concurso


@pytest.mark.parametrize("nome", [
    "IFX - Instituto Federal Inventado - Concurso Público para Docentes (PEBTT)",
    "CONCURSO PÚBLICO PARA TÉCNICOS ADMINISTRATIVOS EM EDUCAÇÃO DO IFX - EDITAL 99/2026",
    "Concurso Público Prefeitura Municipal de Vila Inventada",
])  # fmt: skip
def test_concurso_pelo_nome(nome):
    assert cefetminas.e_concurso(nome)


@pytest.mark.parametrize("nome", [
    "IFX - Processo Seletivo Cursos Técnicos Integrados 2027/1", "UNIX - Processo Seletivo Seriado - Primeira Etapa",
    "PSS VILA INVENTADA/MG - Professores, Coordenador e Técnicos", "VESTIBULAR UNIX 2027", "INGRESSO 2027 - CURSOS TÉCNICOS DO IFX",
    "IFX - Processo Seletivo Unificado - PSU Graduação 2027", "PROCESSO SELETIVO SIMPLIFICADO PREFEITURA DE VILA INVENTADA",
    "Prefeitura Municipal de Vila Inventada - Cargo Monitor de Creche", "PS VILA INVENTADA/MG - Alunos",
])  # fmt: skip
def test_o_que_nao_e_concurso_fica_de_fora(nome):
    assert not cefetminas.e_concurso(nome, inventada.concurso(nome, [], texto="Concurso público").decode())


def test_sem_concurso_no_nome_vale_o_que_a_pagina_diz():
    nome = "FACULDADE INVENTADA - CARGOS TÉCNICOS"
    assert cefetminas.e_concurso(nome, inventada.concurso(nome, [], texto="Edital do concurso público 1/2027").decode())
    assert not cefetminas.e_concurso(nome, inventada.concurso(nome, [], texto="Escolha de bolsistas").decode())  # o "concurso público" do script não conta
    assert not cefetminas.e_concurso(nome)


def test_lista_e_formulario_da_pagina_seguinte():
    pagina = inventada.lista([("AAA111", "IFX - Concurso Público para Docentes"), ("BBB222", "VESTIBULAR UNIX")], pagina=1, total=2).decode()
    processos, atual, total = cefetminas.ler_lista(pagina)
    assert processos == [(DETALHE + "AAA111", "IFX - Concurso Público para Docentes"), (DETALHE + "BBB222", "VESTIBULAR UNIX")]
    assert (atual, total) == (1, 2)
    dados = cefetminas.proxima_pagina(pagina)
    assert dados == {"__VIEWSTATE": "estado-1", "__EVENTVALIDATION": "valida&cao", "__EVENTTARGET": "", "__EVENTARGUMENT": "",
                     "ctl00$ContentPlaceHolder1$btnProximo": "»"}  # fmt: skip  (sem os campos de login)
    assert cefetminas.proxima_pagina(inventada.lista([], pagina=2, total=2).decode()) is None


def test_pagina_do_concurso_so_cadernos_objetivos_e_gabaritos_finais():
    pagina = inventada.concurso("IFX", [
        ("Gabarito Final da Prova Objetiva - PEBTT", "../documentos/GabaritoFinal1.pdf", "07/02/2027 09:37:00"),
        ("Gabarito Final da Prova Objetiva Retificado - Nuvens", "../documentos/GabaritoRet.pdf", "13/02/2027 10:00:00"),
        ("Retificação gabaritos após análise de recursos", "../documentos/Ret2.pdf", "14/02/2027 10:00:00"),
        ("Justificativa de retificação Gabarito Final - Cargo Nuvens", "../documentos/JustRet.pdf", "14/02/2027 10:00:00"),
        ("Gabarito Preliminar da Prova Objetiva - PEBTT", "../documentos/GabaritoPre.pdf", "25/01/2027 18:00:00"),
        ("Gabarito da Prova Objetiva TAE", "../documentos/GabaritoSemFinal.pdf", "25/01/2027 18:00:00"),
        ("Justificativas de alterações de gabaritos", "../documentos/Just.pdf", "07/02/2027 09:00:00"),
        ("Resultado Final Prova Objetiva Ampla Concorrência", "../documentos/Resultado.pdf", "10/02/2027 09:00:00"),
        ("Resultado dos recursos contra gabarito - Nível fundamental", "../documentos/Rec.pdf", "10/02/2027 09:00:00"),
        ("Caderno de Prova - Nuvens", "../documentos/CadernoNuvens.pdf", "24/01/2027 20:00:00"),
        ("Cadernos de Provas Objetivas TAE", "../documentos/Pacote.zip", "24/01/2027 20:00:00"),
        ("Caderno de Prova Dissertativa - Nível Médio", "../documentos/Dissertativa.pdf", "24/01/2027 20:00:00"),
        ("Caderno Prova Discursiva Nível Superior - Auditor", "../documentos/Discursiva.pdf", "24/01/2027 20:00:00"),
        ("Edital de Convocação para Prova Objetiva", "../documentos/Convocacao.pdf", "10/01/2027 20:00:00"),
    ]).decode()  # fmt: skip
    documentos = cefetminas.ler_concurso(pagina, DETALHE + "AAA111")
    assert [(d["titulo"], d["url"], d["data"]) for d in documentos["cadernos"]] == [
        ("Caderno de Prova - Nuvens", DOC + "CadernoNuvens.pdf", "2027-01-24"),
        ("Cadernos de Provas Objetivas TAE", DOC + "Pacote.zip", "2027-01-24")]  # fmt: skip
    assert [d["titulo"] for d in documentos["gabaritos"]] == [
        "Gabarito Final da Prova Objetiva - PEBTT", "Gabarito Final da Prova Objetiva Retificado - Nuvens",
        "Retificação gabaritos após análise de recursos"]  # fmt: skip


def test_nome_de_arquivo_de_zip_feito_no_windows():
    assert cefetminas.nome_no_pacote("IFX - TAE - MÉDIO - Assistente em Administraç╞o.pdf") == "IFX - TAE - MÉDIO - Assistente em Administração.pdf"
    assert cefetminas.nome_no_pacote("Técnico em Química.pdf") == "Técnico em Química.pdf"


# A coleta


def _zip_do_windows():
    """Um ZIP com dois PDFs, um deles com nome em cp850 e sem a marca de UTF-8 (como o Windows grava)."""
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w") as pacote:
        pacote.writestr("IFX - TAE - Assistente em AdministraXYo.pdf", b"%PDF-1.4 assistente")
        pacote.writestr("IFX - TAE - Auxiliar de Nuvens.pdf", b"%PDF-1.4 auxiliar")
    return memoria.getvalue().replace(b"AdministraXYo", "Administração".encode("cp850"))


@pytest.fixture
def site(monkeypatch):
    paginas = {
        ("GET", cefetminas.LISTA): inventada.lista([("AAA111", "IFX - Instituto Federal Inventado - Concurso Público para Docentes"),
                                                    ("BBB222", "IFX - Processo Seletivo Cursos Técnicos 2027"),
                                                    ("CCC333", "PREFEITURA DE VILA INVENTADA - EDITAL 001/2026")], pagina=1, total=2),
        ("POST", cefetminas.LISTA): inventada.lista([("DDD444", "Câmara Municipal de Nuvem - Concurso Público"),
                                                     ("EEE555", "FACULDADE INVENTADA - CARGOS TÉCNICOS")], pagina=2, total=2),
        ("GET", DETALHE + "AAA111"): inventada.concurso("IFX", [
            ("Gabarito Final da Prova Objetiva - PEBTT", "../documentos/GabaritoFinal1.pdf", "07/02/2027 09:37:00"),
            ("Gabarito Preliminar da Prova Objetiva - PEBTT", "../documentos/GabaritoPre.pdf", "25/01/2027 18:00:00"),
            ("Resultado Final Prova Objetiva", "../documentos/Resultado.pdf", "10/02/2027 09:00:00"),
            ("Caderno de Prova - Nuvens", "../documentos/CadernoNuvens.pdf", "24/01/2027 20:00:00"),
            ("Caderno de Prova - Antigo", "../documentos/CadernoAntigo.pdf", "24/01/2027 20:00:00"),
            ("Cadernos de Provas Objetivas TAE", "../documentos/Pacote.zip", "24/01/2027 20:00:00"),
            ("Caderno de Prova Dissertativa - Nível Médio", "../documentos/Dissertativa.pdf", "24/01/2027 20:00:00")]),
        ("GET", DETALHE + "CCC333"): inventada.concurso("VILA", [("Caderno de Prova - Gari", "../documentos/Gari.pdf", "01/03/2027 10:00:00")],
                                                         texto="Concurso público para cargos da prefeitura"),
        ("GET", DETALHE + "DDD444"): inventada.concurso("NUVEM", []),
        ("GET", DETALHE + "EEE555"): inventada.concurso("FACULDADE", [("Caderno de Prova - X", "../documentos/X.pdf", "01/03/2027 10:00:00")]),
        ("GET", DOC + "GabaritoFinal1.pdf"): b"%PDF-1.4 gabarito",
        ("GET", DOC + "CadernoNuvens.pdf"): b"%PDF-1.4 nuvens",
        ("GET", DOC + "Pacote.zip"): _zip_do_windows(),
    }  # fmt: skip
    pedidos = []

    def baixar(endereco, pausa=rede.PAUSA, dados=None, **_):
        assert pausa == 2
        metodo = "GET" if dados is None else "POST"
        pedidos.append((metodo, endereco))
        if metodo == "POST":
            assert dados["__VIEWSTATE"] == "estado-1" and "ctl00$ContentPlaceHolder1$btnProximo" in dados
        if endereco == DOC + "CadernoAntigo.pdf":
            raise urllib.error.HTTPError(endereco, 404, "não encontrado", {}, None)
        if (metodo, endereco) in paginas:
            return paginas[(metodo, endereco)]
        raise AssertionError(f"pedido inesperado: {metodo} {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


def test_coleta_baixa_so_cadernos_e_gabaritos_finais(tmp_path, site):
    avisos = []
    totais = cefetminas.coletar(tmp_path, avisar=avisos.append)
    assert totais == {"concursos": 3, "com_provas": 1, "provas": 3, "gabaritos": 1, "falhas": 1}
    fichas = sorted((tmp_path / "cefetminas" / "concursos").glob("*.json"))
    assert [f.name for f in fichas] == ["IFX-Instituto-Federal-Inventado-Concurso-Publico-para-Docent-AAA111.json"]
    ficha = json.loads(fichas[0].read_text(encoding="utf8"))
    assert (ficha["banca"], ficha["url"]) == ("Fundação CEFETMINAS", DETALHE + "AAA111")
    pasta = "pdf/" + ficha["slug"] + "/cadernos/"
    assert [(l["prova"]["nome"], l["prova"]["arquivo"], l["data"]) for l in ficha["linhas"]] == [
        ("Caderno de Prova - Nuvens", pasta + "CadernoNuvens.pdf", "2027-01-24"),
        ("IFX - TAE - Assistente em Administração.pdf", pasta + "Pacote/IFX_-_TAE_-_Assistente_em_Administrac_o.pdf", "2027-01-24"),
        ("IFX - TAE - Auxiliar de Nuvens.pdf", pasta + "Pacote/IFX_-_TAE_-_Auxiliar_de_Nuvens.pdf", "2027-01-24")]  # fmt: skip
    assert ficha["linhas"][1]["prova"]["publicacao"] == "Cadernos de Provas Objetivas TAE"
    assert [(g["nome"], g["data"]) for g in ficha["gabaritos"]] == [("Gabarito Final da Prova Objetiva - PEBTT", "2027-02-07")]
    assert ficha["fora"] == [{"url": DOC + "CadernoAntigo.pdf", "motivo": "o arquivo não abriu (404)"}]
    assert (tmp_path / "cefetminas" / pasta / "Pacote" / "IFX_-_TAE_-_Auxiliar_de_Nuvens.pdf").read_bytes() == b"%PDF-1.4 auxiliar"
    assert not [p for _, p in site if any(x in p for x in ("Resultado", "Pre.pdf", "Dissertativa", "BBB222", "X.pdf", "Gari"))]
    assert ("POST", cefetminas.LISTA) in site
    assert any("VILA INVENTADA" in a and "sem cadernos com gabarito final" in a for a in avisos)
    antes = len(site)
    assert cefetminas.coletar(tmp_path, avisar=lambda m: None)["provas"] == 3
    assert not [p for _, p in site[antes:] if "/documentos/" in p]  # nem o que já veio, nem o que saiu do servidor (404)


def test_falha_passageira_tenta_de_novo_na_proxima_coleta(tmp_path, site, monkeypatch):
    original = rede.baixar
    falhou = []

    def instavel(endereco, **kw):
        if endereco.endswith("CadernoNuvens.pdf") and not falhou:
            falhou.append(endereco)
            raise urllib.error.URLError("caiu")
        return original(endereco, **kw)

    monkeypatch.setattr(rede, "baixar", instavel)
    assert cefetminas.coletar(tmp_path, avisar=lambda m: None)["provas"] == 2
    assert cefetminas.coletar(tmp_path, avisar=lambda m: None)["provas"] == 3


def test_coleta_para_quando_o_site_recusa(tmp_path, monkeypatch):
    def baixar(endereco, **_):
        raise rede.Recusado("403")

    monkeypatch.setattr(rede, "baixar", baixar)
    with pytest.raises(rede.Recusado):
        cefetminas.coletar(tmp_path, avisar=lambda m: None)


# Os gabaritos

import subprocess  # noqa: E402
import sys  # noqa: E402
from pathlib import Path  # noqa: E402

import pymupdf  # noqa: E402

from programa.regras import bancas, questoes  # noqa: E402
from testes.test_bancas import modelo_inventado  # noqa: E402

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")


def _ler(caminho):
    with pymupdf.open(caminho) as documento:
        return cefetminas.ler_gabarito(documento)


@precisa_da_fonte
def test_gabarito_do_sistema_com_anulada_e_resposta_trocada(tmp_path):
    caminho = inventada.gabarito_do_sistema(tmp_path / "g.pdf", [("SUPERIOR - Nuvens", inventada.respostas_certas(), (5, 6)),
                                                                  ("MÉDIO - Agente de Ventos", {1: "A", 2: "B"}, ())])  # fmt: skip
    assert _ler(caminho) == [{"rotulo": "SUPERIOR - Nuvens", "respostas": inventada.respostas_certas(), "tipo": "1"},  # a continuação na outra página vale
                             {"rotulo": "MÉDIO - Agente de Ventos", "respostas": {1: "A", 2: "B"}, "tipo": "1"}]  # fmt: skip


@precisa_da_fonte
def test_um_sem_o_selo_tambem_e_anulada(tmp_path):
    caminho = inventada.gabarito_do_sistema(tmp_path / "g.pdf", [("SUPERIOR - Nuvens", inventada.respostas_certas(), ())], selo=False)
    assert _ler(caminho)[0]["respostas"] == inventada.respostas_certas()


@precisa_da_fonte
def test_bloco_sem_a_linha_do_cargo_nao_pega_o_cabecalho(tmp_path):
    caminho = inventada.gabarito_do_sistema(tmp_path / "g.pdf", [("MÉDIO - Agente de Ventos", {1: "A"}, ()), ("", {1: "B"}, ()), ("SUPERIOR - Nuvens", {1: "C"}, ())])
    assert [b["rotulo"] for b in _ler(caminho)] == ["MÉDIO - Agente de Ventos", "", "SUPERIOR - Nuvens"]


@precisa_da_fonte
def test_gabarito_em_tabela_com_nivel_e_cargo_em_cada_linha(tmp_path):
    caminho = inventada.gabarito_com_cargo(tmp_path / "g.pdf", [("ENSINO MÉDIO", "Agente de Ventos", {1: "A", 2: None}),
                                                                 ("ENSINO SUPERIOR", "Analista de Nuvens", {1: "C", 2: "E"})])  # fmt: skip
    assert _ler(caminho) == [{"rotulo": "ENSINO MÉDIO - Agente de Ventos", "respostas": {1: "A", 2: None}},
                             {"rotulo": "ENSINO SUPERIOR - Analista de Nuvens", "respostas": {1: "C", 2: "E"}}]  # fmt: skip


@precisa_da_fonte
def test_letra_escrita_duas_vezes_no_mesmo_lugar_vale_uma(tmp_path):
    caminho = inventada.gabarito_do_sistema(tmp_path / "g.pdf", [("SUPERIOR - Nuvens", {1: "A", 2: "B", 3: "C", 4: "D", 5: "E"}, ())], dobradas=(2, 5))
    assert _ler(caminho) == [{"rotulo": "SUPERIOR - Nuvens", "respostas": {1: "A", 2: "B", 3: "C", 4: "D", 5: "E"}, "tipo": "1"}]


@pytest.mark.parametrize("texto, serve", [
    ("SUPERIOR - Analista de Nuvens", True), ("SUPERIOR - Edição, videografismo e finalização das Nuvens", True), ("MÉDIO - Téc. em Ventos", True),
    ("se originam direitos. Isso ocorre, pois a Administração está vinculada à lei. Assim, devendo exercer", False), ("x" * 101, False),
])  # fmt: skip
def test_texto_por_cima_da_linha_do_cargo_nao_vira_nome(texto, serve):
    assert cefetminas._parece_cargo(texto) is serve


@precisa_da_fonte
def test_gabarito_com_um_texto_no_lugar_do_cargo_fica_sem_nome(tmp_path):
    frase = "Assim se faz. Isso ocorre, pois a nuvem está vinculada ao vento. Daí a chuva."
    caminho = inventada.gabarito_do_sistema(tmp_path / "g.pdf", [(frase, {1: "A", 2: "B"}, ())])
    assert _ler(caminho) == [{"rotulo": "", "respostas": {1: "A", 2: "B"}, "tipo": "1"}]  # o nome vem do arquivo


@precisa_da_fonte
def test_gabarito_do_sistema_com_os_tipos_1_e_2(tmp_path):
    caminho = inventada.gabarito_do_sistema(tmp_path / "g.pdf", [("SUPERIOR - Nuvens", {1: "A", 2: "B", 3: "C"}, (), 1),
                                                                 ("SUPERIOR - Nuvens", {1: "C", 2: "A", 3: "B"}, (), 2)])  # fmt: skip
    assert _ler(caminho) == [{"rotulo": "SUPERIOR - Nuvens", "respostas": {1: "A", 2: "B", 3: "C"}, "tipo": "1"},
                             {"rotulo": "SUPERIOR - Nuvens", "respostas": {1: "C", 2: "A", 3: "B"}, "tipo": "2"}]  # fmt: skip


@precisa_da_fonte
def test_tabela_com_o_tipo_de_prova_faz_um_bloco_por_tipo(tmp_path):
    caminho = inventada.gabarito_com_cargo(tmp_path / "g.pdf", [("NÍVEL SUPERIOR", "Contador de Nuvens", {1: "A", 2: "B"}, 1),
                                                                ("NÍVEL SUPERIOR", "Contador de Nuvens", {1: "C", 2: "D"}, 2)])  # fmt: skip
    assert _ler(caminho) == [{"rotulo": "NÍVEL SUPERIOR - Contador de Nuvens", "respostas": {1: "A", 2: "B"}, "tipo": "1"},
                             {"rotulo": "NÍVEL SUPERIOR - Contador de Nuvens", "respostas": {1: "C", 2: "D"}, "tipo": "2"}]  # fmt: skip


def test_nome_do_cargo_que_transborda_da_celula():
    """O nome que não cabe passa para a linha de baixo e as letras que descem ("q") caem na célula seguinte:
    vale o bloco cujas linhas têm as mesmas letras (espaços não contam), com o nome da primeira linha; o
    bloco com uma letra a mais em algumas linhas fica de fora."""
    linhas = [("Nuvens / Cirurgia de GrandesNuvens", None, 1, "E"), ("Nuvens / Cirur gia de Grandes Nuvens", None, 2, "A"),
              ("Nuvens / Cirurgia de Pe uenasNuvens", None, 1, "C"), ("Nuvqens / Cirurgia de Pe uenasNuvens", None, 2, "D"),
              ("Ventos", None, 1, "B"), ("Ventos", None, 2, None)]  # fmt: skip
    assert cefetminas._blocos_da_tabela(linhas) == [{"rotulo": "Nuvens / Cirurgia de GrandesNuvens", "respostas": {1: "E", 2: "A"}},
                                                    {"rotulo": "Ventos", "respostas": {1: "B", 2: None}}]  # fmt: skip


def test_tabela_sem_a_coluna_do_cargo_nao_vale():
    assert cefetminas._blocos_da_tabela([("", None, 1, "A"), ("", None, 2, "B"), ("", None, 1, "C"), ("", None, 2, "D")]) == []


def test_tipo_novo_abre_outro_bloco_mesmo_sem_o_numero_voltar():
    linhas = [("Nuvens", "1", 1, "A"), ("Nuvens", "2", 2, "B")]
    assert cefetminas._blocos_da_tabela(linhas) == [{"rotulo": "Nuvens", "respostas": {1: "A"}, "tipo": "1"},
                                                    {"rotulo": "Nuvens", "respostas": {2: "B"}, "tipo": "2"}]  # fmt: skip


@pytest.mark.parametrize("nome, tipo", [("Caderno de Prova Nível Superior - Contador - Tipo 2", "2"), ("ALFABETIZADO TIPO 01", "1"),
                                        ("Caderno de Prova - Contador", None), ("Contador tipográfico", None)])  # fmt: skip
def test_tipo_da_prova_pelo_nome(nome, tipo):
    assert cefetminas.tipo_do_nome(nome) == tipo


@precisa_da_fonte
def test_gabarito_em_tabela_sem_grade_com_a_area_em_cada_linha(tmp_path):
    caminho = inventada.gabarito_sem_grade(tmp_path / "g.pdf", [("Agronomia/Ciências Agrárias", {1: "B", 2: None, 3: "E"}),
                                                                 ("Artes", {1: "B", 2: None, 3: "A"})])  # fmt: skip
    assert _ler(caminho) == [{"rotulo": "Agronomia/Ciências Agrárias", "respostas": {1: "B", 2: None, 3: "E"}},
                             {"rotulo": "Artes", "respostas": {1: "B", 2: None, 3: "A"}}]  # fmt: skip

    sem_area = inventada.gabarito_sem_grade(tmp_path / "s.pdf", [("", {1: "B", 2: "C"}), ("", {1: "D", 2: "E"})])
    assert _ler(sem_area) == []  # sem a coluna da área, as respostas de dois cargos se misturariam


@pytest.mark.parametrize("texto, anulada, resposta", [
    ("B", False, "B"), ("c", False, "C"), ("C*", False, "C"),  # minúscula ou asterisco: trocada depois dos recursos
    ("1", False, None), ("Anulada", False, None), ("D", True, None), ("X", False, ...), ("B**", False, ...),
])
def test_resposta_de_cada_celula(texto, anulada, resposta):
    assert cefetminas._resposta(texto, anulada) is resposta if resposta in (None, ...) else cefetminas._resposta(texto, anulada) == resposta


@precisa_da_fonte
def test_folha_de_respostas_com_a_bolinha_pintada(tmp_path):
    caminho = inventada.folha_de_respostas(tmp_path / "g.pdf", "Analista de Nuvens", inventada.respostas_certas())
    assert _ler(caminho) == [{"rotulo": "ANALISTA DE NUVENS", "respostas": inventada.respostas_certas()}]


@precisa_da_fonte
def test_duas_bolinhas_pintadas_na_mesma_questao_ficam_sem_resposta(tmp_path):
    caminho = inventada.folha_de_respostas(tmp_path / "g.pdf", "Analista de Nuvens", {1: "B", 2: "C", 3: "D"}, duas=(2,))
    assert _ler(caminho) == [{"rotulo": "ANALISTA DE NUVENS", "respostas": {1: "B", 3: "D"}}]


@precisa_da_fonte
def test_pdf_sem_gabarito_nao_inventa_respostas(tmp_path):
    assert _ler(inventada.caderno(tmp_path / "c.pdf")) == []


# O caderno ↔ o gabarito


@pytest.mark.parametrize("nome, limpo", [
    ("Caderno de Prova - Nuvens", "Nuvens"), ("Caderno de Provas Nível Superior - Analista de Nuvens", "Analista de Nuvens"),
    ("Cadernos de provas - Nível médio - Agente de Ventos", "Agente de Ventos"), ("SUPERIOR - Animação de Nuvens", "Animação de Nuvens"),
    ("ENSINO MÉDIO/TÉCNICO - Técnico em Ventos", "Técnico em Ventos"), ("Caderno de Provas Nível Superior/Saúde Pública - Médico das Nuvens", "Médico das Nuvens"),
    ("Gabarito Final da Prova Objetiva Retificado - Ventos", "Ventos"), ("Gabarito Definitivo - Contador de Nuvens", "Contador de Nuvens"),
    ("IFX - TAE - MÉDIO - Assistente de Nuvens.pdf", "IFX - TAE - Assistente de Nuvens"),
    ("Caderno de Provas Nível Fundamental - Cargos: TODOS", "TODOS"), ("Engenharia_das_Nuvens.pdf", "Engenharia das Nuvens"), ("SUPERIOR - Especialista em Nuvens – EEB – RETIFICADO APÓS RECURSOS", "Especialista em Nuvens – EEB"), ("IFX_-_TAE_-_SUPERIOR_-_Contador_de_Ventos.pdf", "IFX - TAE - Contador de Ventos"),
])  # fmt: skip
def test_nome_sem_o_que_nao_separa_os_cargos(nome, limpo):
    assert cefetminas.limpar(nome) == limpo


def test_so_contam_as_palavras_que_o_outro_lado_tem():
    gabaritos = ["Assistente de Nuvens", "Auxiliar de Ventos", "Téc. em Chuva"]
    assert cefetminas.so_o_que_o_outro_lado_tem("IFX - TAE - Assistente de Nuvens", gabaritos) == "assistente nuvens"
    assert cefetminas.so_o_que_o_outro_lado_tem("IFX - TAE - Técnico em Chuva", gabaritos) == "tecnico chuva"  # "téc." é abreviação
    assert cefetminas.so_o_que_o_outro_lado_tem("Granizo", gabaritos) == "Granizo"  # nenhuma palavra em comum: fica como está


@pytest.mark.parametrize("nome, certo", [
    ("IFX - Instituto Federal Inventado - Concurso Público para Docentes (PEBTT)", ("Instituto Federal Inventado", "IFX")),
    ("IFZ - INSTITUTO FEDERAL DE NUVENS ALTAS - CONCURSO PÚBLICO PARA DOCENTES 2027", ("Instituto Federal de Nuvens Altas", "IFZ")),
    ("CEFET-MG - Concurso Público para Técnico-Administrativos em Educação (TAE) 2027", ("Centro Federal de Educação Tecnológica de Minas Gerais", "CEFET-MG")),
    ("Concurso Público Prefeitura Municipal de Vila Inventada/MG", ("Prefeitura de Vila Inventada", "")),
    ("Concurso Público Prefeitura Municipal de Vila Inventada/MG | Secretaria Municipal de Educação", ("Prefeitura de Vila Inventada", "")),
    ("Concurso Público Prefeitura de Vila Inventada/MG - Agente Fazendário", ("Prefeitura de Vila Inventada", "")),
    ("CONCURSO PÚBLICO DA CÂMARA MUNICIPAL DE NUVEM ALTA", ("Câmara Municipal de Nuvem Alta", "")),
    ("Concurso Público da Prefeitura Municipal de Santa Nuvem do Vento", ("Prefeitura de Santa Nuvem do Vento", "")),
])  # fmt: skip
def test_orgao_pelo_nome_do_concurso(nome, certo):
    assert cefetminas.orgao(nome) == certo


def test_nome_do_cargo():
    docentes = {"nome": "IFX - Instituto Federal Inventado - Concurso Público para Docentes (PEBTT)"}
    tae = {"nome": "IFX - Concurso Público para Técnicos-Administrativos em Educação"}
    assert cefetminas.nome_do_cargo(docentes, "Caderno de Prova - Nuvens", "SUPERIOR - Nuvens") == "Professor EBTT – Nuvens"
    assert cefetminas.nome_do_cargo(docentes, "Caderno de Prova - Nuvens") == "Professor EBTT – Nuvens"
    assert cefetminas.nome_do_cargo(tae, "IFX - TAE - MÉDIO - Assistente de Nuvens.pdf", "MÉDIO - Assistente de Nuvens") == "Assistente de Nuvens"
    assert cefetminas.nome_do_cargo(tae, "IFX - TAE - MÉDIO - Assistente de Nuvens.pdf") == "Assistente de Nuvens"
    assert cefetminas.nome_do_cargo(tae, "x", "CONTADOR DE NUVENS") == "Contador de Nuvens"


# A leitura


@pytest.fixture(scope="module")
def fontes(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    fontes = tmp_path_factory.mktemp("concurso") / "fontes"
    slug = "IFX-Docentes-AAA111"
    pasta = fontes / "cefetminas" / "pdf" / slug
    (pasta / "cadernos" / "Pacote").mkdir(parents=True)
    (pasta / "gabaritos").mkdir()
    inventada.caderno(pasta / "cadernos" / "CadernoNuvens.pdf")
    inventada.caderno(pasta / "cadernos" / "Pacote" / "IFX_-_PEBTT_-_Ventos.pdf", cargo="ventos")
    inventada.caderno(pasta / "cadernos" / "Pacote" / "IFX_-_PEBTT_-_Chuva.pdf", cargo="chuva")
    certas = inventada.respostas_certas()
    vento = {n: "A" for n in certas}
    inventada.gabarito_do_sistema(pasta / "gabaritos" / "GabaritoFinal.pdf", [("SUPERIOR - Nuvens", certas, (5,)), ("SUPERIOR - Ventos", vento, ()),
                                                                             ("SUPERIOR - Chuva Ácida de Março", {n: "C" for n in certas}, ())])  # fmt: skip
    inventada.gabarito_do_sistema(pasta / "gabaritos" / "GabaritoRetificado.pdf", [("SUPERIOR - Ventos", {**vento, 2: "B"}, ())])
    base = f"pdf/{slug}/"
    linhas = [("Caderno de Prova - Nuvens", "cadernos/CadernoNuvens.pdf"), ("IFX - PEBTT - Ventos.pdf", "cadernos/Pacote/IFX_-_PEBTT_-_Ventos.pdf"),
              ("IFX - PEBTT - Chuva Ácida de Março.pdf", "cadernos/Pacote/IFX_-_PEBTT_-_Chuva.pdf")]  # fmt: skip
    concurso = {"slug": slug, "nome": "IFX - Instituto Federal Inventado - Concurso Público para Docentes (PEBTT)", "url": "", "banca": cefetminas.BANCA, "fora": [],
                "linhas": [{"grupo": "cadernos", "data": "2027-01-24", "prova": {"url": "", "nome": n, "arquivo": base + a, "baixado": True}} for n, a in linhas],
                "gabaritos": [{"url": "", "nome": "Gabarito Final da Prova Objetiva - PEBTT", "arquivo": base + "gabaritos/GabaritoFinal.pdf", "data": "2027-02-07", "baixado": True},
                              {"url": "", "nome": "Gabarito Final da Prova Objetiva Retificado - Ventos", "arquivo": base + "gabaritos/GabaritoRetificado.pdf",
                               "data": "2027-02-13", "baixado": True}]}  # fmt: skip
    (fontes / "cefetminas" / "concursos").mkdir()
    (fontes / "cefetminas" / "concursos" / f"{slug}.json").write_text(json.dumps(concurso), encoding="utf8")
    assert cefetminas.preparar(fontes, avisar=lambda m: None, processos=1) == {"provas": 3, "questoes": 18, "com_gabarito": 3, "sem_texto": 0, "erros": 0}
    return fontes


def _lida(fontes, nome):
    return json.loads((fontes / "cefetminas" / "lidas" / "IFX-Docentes-AAA111" / "cadernos" / nome).read_text(encoding="utf8"))


def test_leitura_sem_a_capa_com_secoes_e_alternativas(fontes):
    lida = _lida(fontes, "CadernoNuvens.json")
    assert (lida["banca"], lida["concurso"], lida["sigla"], lida["cargo_pagina"], lida["ano"]) == \
        ("Fundação CEFETMINAS", "Instituto Federal Inventado", "IFX", "Professor EBTT – Nuvens", 2027)  # fmt: skip
    q = lida["questoes"]
    assert [x["numero"] for x in q] == [1, 2, 3, 4, 5, 6]  # sem a "QUESTÃO 07" do rascunho
    assert q[0]["enunciado"] == "Segundo a lei inventada das nuvens, a chuva cai"
    assert q[0]["alternativas"] == ["para cima.", "para baixo.", "de lado.", "em espiral.", "nunca."]
    assert "c) uma frase do enunciado" in q[1]["enunciado"] and q[1]["alternativas"][0] == "só I."  # "c)" fora de ordem não é alternativa
    assert [x["secao"] for x in q] == ["LÍNGUA PORTUGUESA"] * 3 + ["CONHECIMENTOS ESPECÍFICOS"] * 3
    assert q[5]["alternativas"][4] == "O pluviômetro, que mede a chuva."  # alternativa de três linhas, sem recuo
    assert lida["gabarito"]["respostas"] == {str(n): r for n, r in inventada.respostas_certas().items()}
    assert lida["gabarito_de"] == "nuvens"  # o nome do gabarito, limpo
    aceitas, problemas = bancas.conferir(lida)
    assert len(aceitas) == 6 and not problemas


def test_cada_caderno_com_o_seu_gabarito_e_a_retificacao_vale(fontes):
    vento, chuva = _lida(fontes, "Pacote/IFX_-_PEBTT_-_Ventos.json"), _lida(fontes, "Pacote/IFX_-_PEBTT_-_Chuva.json")
    assert vento["cargo_pagina"] == "Professor EBTT – Ventos" and chuva["cargo_pagina"] == "Professor EBTT – Chuva Ácida de Março"  # com acento e "de"
    assert vento["gabarito"]["respostas"] == {**{str(n): "A" for n in range(1, 7)}, "2": "B"}  # o gabarito retificado, publicado depois
    assert chuva["gabarito"]["respostas"] == {str(n): "C" for n in range(1, 7)}


@precisa_da_fonte
def test_cada_tipo_de_prova_com_o_gabarito_do_seu_tipo(tmp_path):
    """Os tipos 1 e 2 do mesmo cargo têm as questões em outra ordem: o tipo 2 não pode ficar com as respostas
    do tipo 1. A retificação do tipo 2 não mexe no tipo 1. Sem gabarito do tipo 1, o caderno do tipo 1 fica
    sem gabarito (não pega o do tipo 2)."""
    fontes = tmp_path / "fontes"
    slug = "Camara-Inventada-BBB222"
    pasta = fontes / "cefetminas" / "pdf" / slug
    (pasta / "cadernos").mkdir(parents=True)
    (pasta / "gabaritos").mkdir()
    linhas = []
    for cargo in ("Nuvens", "Ventos"):
        for tipo in (1, 2):
            arquivo = f"cadernos/{cargo}{tipo}.pdf"
            inventada.caderno(pasta / arquivo, cargo=cargo.lower())
            linhas.append({"grupo": "cadernos", "data": "2027-03-01", "prova": {"url": "", "nome": f"Caderno de Prova Nível Superior - {cargo} - Tipo {tipo}",
                                                                                "arquivo": f"pdf/{slug}/{arquivo}", "baixado": True}})  # fmt: skip
    um, dois = {n: "A" for n in range(1, 7)}, {n: "D" for n in range(1, 7)}
    inventada.gabarito_com_cargo(pasta / "gabaritos" / "Final.pdf", [("NÍVEL SUPERIOR", "Nuvens", um, 1), ("NÍVEL SUPERIOR", "Nuvens", dois, 2),
                                                                     ("NÍVEL SUPERIOR", "Ventos", {n: "B" for n in range(1, 7)}, 2)])  # fmt: skip
    inventada.gabarito_com_cargo(pasta / "gabaritos" / "Retificado.pdf", [("NÍVEL SUPERIOR", "Nuvens – RETIFICADO APÓS RECURSOS", {**dois, 1: "E"}, 2)])
    gabaritos = [{"url": "", "nome": "Gabarito Final - Nível Superior", "arquivo": f"pdf/{slug}/gabaritos/Final.pdf", "data": "2027-03-10", "baixado": True},
                 {"url": "", "nome": "Gabarito Final - Nível Superior Retificado", "arquivo": f"pdf/{slug}/gabaritos/Retificado.pdf", "data": "2027-03-20",
                  "baixado": True}]  # fmt: skip
    concurso = {"slug": slug, "nome": "Concurso Público da Câmara Municipal de Inventada", "url": "", "banca": cefetminas.BANCA, "fora": [],
                "linhas": linhas, "gabaritos": gabaritos}  # fmt: skip
    (fontes / "cefetminas" / "concursos").mkdir()
    (fontes / "cefetminas" / "concursos" / f"{slug}.json").write_text(json.dumps(concurso), encoding="utf8")
    assert cefetminas.preparar(fontes, avisar=lambda m: None, processos=1)["com_gabarito"] == 3

    def respostas(arquivo):
        lida = json.loads((fontes / "cefetminas" / "lidas" / slug / "cadernos" / arquivo).read_text(encoding="utf8"))
        return lida["gabarito"] and lida["gabarito"]["respostas"]

    assert respostas("Nuvens1.json") == {str(n): "A" for n in range(1, 7)}
    assert respostas("Nuvens2.json") == {**{str(n): "D" for n in range(1, 7)}, "1": "E"}  # a retificação do tipo 2
    assert respostas("Ventos2.json") == {str(n): "B" for n in range(1, 7)}
    assert respostas("Ventos1.json") is None  # o gabarito só tem o tipo 2


def test_cargo_sem_nome_entre_varios_fica_de_fora(tmp_path, monkeypatch):
    documento = pymupdf.open()
    documento.new_page()
    documento.save(tmp_path / "g.pdf")
    concurso = {"linhas": [], "gabaritos": [{"nome": "Gabaritos", "arquivo": "g.pdf", "data": "2027-01-01", "baixado": True}]}
    monkeypatch.setattr(cefetminas, "ler_gabarito", lambda d: [{"rotulo": "", "respostas": {1: "A"}}, {"rotulo": "Nuvens", "respostas": {1: "B"}}])
    assert cefetminas.gabaritos_do_concurso(tmp_path, concurso) == [(["nuvens"], {1: "B"}, "Nuvens", None)]


def test_dois_cargos_parecidos_do_mesmo_arquivo_nao_se_misturam(tmp_path, monkeypatch):
    """"Área de Pipas¹" e "Área de Pipas²" têm as mesmas questões e quase o mesmo nome, mas um não é a retificação do outro."""
    documento = pymupdf.open()
    documento.new_page()
    for nome in ("g.pdf", "retificado.pdf"):
        documento.save(tmp_path / nome)
    concurso = {"linhas": [{"prova": {"nome": "Área de Pipas 1"}}, {"prova": {"nome": "Área de Pipas 2"}}],
                "gabaritos": [{"nome": "Gabaritos", "arquivo": "g.pdf", "data": "2027-01-01", "baixado": True}]}  # fmt: skip
    blocos = [{"rotulo": "Área de Pipas¹", "respostas": {1: "A"}}, {"rotulo": "Área de Pipas²", "respostas": {1: "B"}}]
    monkeypatch.setattr(cefetminas, "ler_gabarito", lambda d: blocos)
    assert [(r, nome) for _, r, nome, _ in cefetminas.gabaritos_do_concurso(tmp_path, concurso)] == [
        ({1: "A"}, "Área de Pipas 1"), ({1: "B"}, "Área de Pipas 2")]  # fmt: skip


def test_caderno_perde_so_as_palavras_do_concurso_todo():
    concurso = {"nome": "Instituto Federal Inventado - Concurso Público para Docentes",  # sem "IFX" no nome do concurso
                "linhas": [{"prova": {"nome": n}} for n in ("IFX - Nuvens.pdf", "IFX - Ventos.pdf", "IFX - Chuva.pdf", "MEDNUV - CLINICA-PEQUENAS GAROAS.pdf")]}  # fmt: skip
    assert cefetminas.sem_as_comuns("IFX - Nuvens", concurso) == "nuvens"  # "IFX" está em mais da metade
    assert cefetminas.sem_as_comuns("MEDNUV - CLINICA-PEQUENAS GAROAS", concurso) == "mednuv clinica pequenas garoas"
    assert cefetminas.sem_as_comuns("Instituto Federal Inventado", concurso) == "Instituto Federal Inventado"  # nada sobra: fica


@precisa_da_fonte
def test_cargo_2_tem_o_seu_gabarito(tmp_path):
    """"Garoa - GAR" e "Garoa 2 GAR2" são cargos diferentes, mesmo com "PEB 2" em quase todos os cadernos."""
    fontes = tmp_path / "fontes"
    slug = "Prefeitura-Inventada-DDD444"
    pasta = fontes / "cefetminas" / "pdf" / slug
    (pasta / "cadernos").mkdir(parents=True)
    (pasta / "gabaritos").mkdir()
    cadernos = (("Caderno de Provas - Garoa", "Garoa.pdf", "Garoa GAR 1"), ("Caderno de Provas - Garoa 2", "Garoa2.pdf", "Garoa 2 GAR 2"),
                ("Caderno de Provas - PEB 2 Ventos", "Ventos.pdf", "PEB 2 Ventos"), ("Caderno de Provas - PEB 2 Orvalho", "Orvalho.pdf", "PEB 2 Orvalho"),
                ("Caderno de Provas - PEB 2 Neblina", "Neblina.pdf", "PEB 2 Neblina"))  # fmt: skip
    linhas = []
    for nome, arquivo, cargo in cadernos:
        inventada.caderno(pasta / "cadernos" / arquivo, cargo=cargo)
        linhas.append({"grupo": "cadernos", "data": "2027-04-01", "prova": {"url": "", "nome": nome, "arquivo": f"pdf/{slug}/cadernos/{arquivo}", "baixado": True}})
    blocos = [("Garoa - GAR", {n: "A" for n in range(1, 7)}, ()), ("Garoa 2 GAR2", {n: "B" for n in range(1, 7)}, ()),
              ("PEB 2 (Ventos)", {n: "C" for n in range(1, 7)}, ()), ("PEB 2 (Orvalho)", {n: "D" for n in range(1, 7)}, ()),
              ("PEB 2 (Neblina)", {n: "E" for n in range(1, 7)}, ())]  # fmt: skip
    inventada.gabarito_do_sistema(pasta / "gabaritos" / "Final.pdf", blocos)
    concurso = {"slug": slug, "nome": "Prefeitura Inventada - Concurso Público", "url": "", "banca": cefetminas.BANCA, "fora": [], "linhas": linhas,
                "gabaritos": [{"url": "", "nome": "Gabarito Final", "arquivo": f"pdf/{slug}/gabaritos/Final.pdf", "data": "2027-04-10", "baixado": True}]}  # fmt: skip
    (fontes / "cefetminas" / "concursos").mkdir()
    (fontes / "cefetminas" / "concursos" / f"{slug}.json").write_text(json.dumps(concurso), encoding="utf8")
    cefetminas.preparar(fontes, avisar=lambda m: None, processos=1)

    def resposta(arquivo):
        lida = json.loads((fontes / "cefetminas" / "lidas" / slug / "cadernos" / arquivo).read_text(encoding="utf8"))
        return (lida["gabarito"] or {}).get("respostas", {}).get("1")

    assert [resposta(a) for a in ("Garoa.json", "Garoa2.json", "Ventos.json", "Orvalho.json", "Neblina.json")] == ["A", "B", "C", "D", "E"]


@precisa_da_fonte
def test_sem_o_gabarito_do_seu_cargo_o_caderno_nao_pega_o_de_outro(tmp_path):
    """O gabarito da "Clínica de Pequenas Nuvens" não veio (ou não deu para ler): o caderno dela fica sem
    gabarito, e não com o da "Anestesiologia das Nuvens", que só tem em comum "medicina das nuvens"."""
    fontes = tmp_path / "fontes"
    slug = "IFX-Docentes-CCC333"
    pasta = fontes / "cefetminas" / "pdf" / slug
    (pasta / "cadernos").mkdir(parents=True)
    (pasta / "gabaritos").mkdir()
    linhas = []
    cadernos = (("MEDNUV - ANESTESIOLOGIA DAS NUVENS.pdf", "Anestesia.pdf", "Medicina das Nuvens"), ("MEDNUV - CLINICA-PEQUENAS NUVENS.pdf", "Clinica.pdf", "Medicina das Nuvens"),
                ("IFX - PEBTT - Ventos.pdf", "Ventos.pdf", "Ventos"), ("IFX - PEBTT - Garoa.pdf", "Garoa.pdf", "Garoa"), ("IFX - PEBTT - Orvalho.pdf", "Orvalho.pdf", "Orvalho"))  # fmt: skip
    for nome, arquivo, cargo in cadernos:  # "nuvens" em 2 de 5: não é palavra do concurso todo
        inventada.caderno(pasta / "cadernos" / arquivo, cargo=cargo)
        linhas.append({"grupo": "cadernos", "data": "2027-04-01", "prova": {"url": "", "nome": nome, "arquivo": f"pdf/{slug}/cadernos/{arquivo}", "baixado": True}})
    inventada.gabarito_do_sistema(pasta / "gabaritos" / "Final.pdf", [("SUPERIOR - Medicina das Nuvens / Anestesiologia das Nuvens", {n: "A" for n in range(1, 7)}, ()),
                                                                      ("SUPERIOR - Ventos", {n: "B" for n in range(1, 7)}, ()), ("SUPERIOR - Garoa", {n: "C" for n in range(1, 7)}, ()),
                                                                      ("SUPERIOR - Orvalho", {n: "D" for n in range(1, 7)}, ())])  # fmt: skip
    concurso = {"slug": slug, "nome": "IFX - Instituto Federal Inventado - Concurso Público para Docentes", "url": "", "banca": cefetminas.BANCA, "fora": [],
                "linhas": linhas, "gabaritos": [{"url": "", "nome": "Gabarito Final", "arquivo": f"pdf/{slug}/gabaritos/Final.pdf", "data": "2027-04-10", "baixado": True}]}  # fmt: skip
    (fontes / "cefetminas" / "concursos").mkdir()
    (fontes / "cefetminas" / "concursos" / f"{slug}.json").write_text(json.dumps(concurso), encoding="utf8")
    cefetminas.preparar(fontes, avisar=lambda m: None, processos=1)

    def gabarito(arquivo):
        return json.loads((fontes / "cefetminas" / "lidas" / slug / "cadernos" / arquivo).read_text(encoding="utf8"))["gabarito"]

    assert gabarito("Anestesia.json")["respostas"]["1"] == "A"
    assert gabarito("Ventos.json")["respostas"]["1"] == "B"
    assert gabarito("Clinica.json") is None


def test_ler_de_novo_so_le_as_novas(fontes):
    assert cefetminas.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "cefetminas", modelo=modelo)
    assert resumo["provas"] == 3
    prova = con.execute("SELECT * FROM prova WHERE cargo = 'Professor EBTT – Nuvens'").fetchone()
    assert (prova["banca"], prova["orgao"], prova["ano"]) == ("Fundação CEFETMINAS", "Instituto Federal Inventado", 2027)
    for numero, letra in inventada.respostas_certas().items():
        codigo = con.execute("SELECT questao FROM questao_prova WHERE prova = ? AND numero = ?", (prova["id"], numero)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == letra
        assert (q["situacao"] == "anulada") is (letra is None)


def test_comandos_aceitam_a_cefetminas(tmp_path, fontes):
    saida = subprocess.run([sys.executable, "-m", "programa.trazer_provas", "cefetminas", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)],
                           cwd=PROJETO, capture_output=True, text=True, timeout=120)  # fmt: skip
    assert saida.returncode == 0, saida.stderr
    assert "3 provas" in saida.stdout
    for modulo in ("programa.coletar", "programa.ler_provas"):
        ajuda = subprocess.run([sys.executable, "-m", modulo, "--help"], cwd=PROJETO, capture_output=True, text=True, timeout=60)
        assert "cefetminas" in ajuda.stdout
