"""IFSP: lista de editais, página do edital, coleta, gabaritos, escolha do cargo, leitura e entrada das
provas. Tudo inventado: instituto, cargos, textos e questões."""

import json
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

from programa.fontes import fgv, ifsp, rede
from programa.regras import bancas, questoes
from testes import prova_ifsp_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")
S = ifsp.SITE


def _ler(caminho):
    with pymupdf.open(caminho) as documento:
        return ifsp.ler_gabarito(documento)


# A lista e a página do edital


@pytest.mark.parametrize("titulo", ["Edital 52/2022 - Técnico-Administrativos", "Edital 51/2022 - Docentes", "Edital 160/2019 - Técnico-Administrativos"])
def test_edital_de_concurso_publico(titulo):
    assert ifsp.e_concurso(titulo)


@pytest.mark.parametrize("titulo", [
    "Edital 123/2026 Professor Substituto", "Edital 24/2026 - PSS Professor Substituto ( Cadastro de Reserva )",
    "Edital 222/2026 - Processo Seletivo de Mediadores Pedagógicos a Distância", "Edital n. 165/2024 - Processo Simplificado Contratação de Professor Visitante",
    "Edital 74/2024 - Profissional Técnico Especializado em Linguagem de Sinais", "Edital 145/2024 - Processo Seletivo para Professores Formadores da UAB",
    "Edital 53/2022 - Edital de Colaboradores para o Banco de Questões", "Edital 202/2022 - SELEÇÃO INTERNA DE MEMBROS DE BANCA EXAMINADORA PARA PROVAS DE",
    "Processo Seletivo Simplificado - Docentes Substitutos", "Edital 10/2026 - Seleção de Docentes para a UAB",
    "Edital 11/2026 - Contratação Temporária de Técnico-Administrativos",
])  # fmt: skip
def test_o_que_nao_e_concurso_publico_fica_de_fora(titulo):
    assert not ifsp.e_concurso(titulo)


def test_lista_de_editais_e_pagina_seguinte():
    pagina = inventada.lista([("/editais/edital-992026-docentes", "Edital 99/2026 - Docentes")], seguinte="/editais?page=1")
    editais, seguinte = ifsp.ler_lista(pagina.decode(), ifsp.LISTA)
    assert editais == [(S + "/editais/edital-992026-docentes", "Edital 99/2026 - Docentes")]
    assert seguinte == S + "/editais?page=1"
    assert ifsp.ler_lista(inventada.lista([]).decode(), ifsp.LISTA) == ([], None)


def test_pagina_do_edital_so_cadernos_e_gabaritos_definitivos():
    pagina = inventada.edital([
        ("20/01/2027", "Resultado Preliminar da Prova Objetiva", "/arquivos/resultado-preliminar"),
        ("19/01/2027", "Gabaritos Definitivos Prova Docente", "/arquivos/gabaritos-definitivos"),
        ("18/01/2027", "Nota de Esclarecimento - Gabarito Definitivo de Analista de Nuvens", "/arquivos/nota"),
        ("12/01/2027", "Gabaritos Preliminares", "/arquivos/gabaritos-preliminares"),
        ("12/01/2027", "Gabarito Oficial Preliminar", "/arquivos/gabarito-oficial-preliminar"),
        ("11/01/2027", "Cadernos de Provas", "/arquivos/cadernos-de-provas"),
        ("10/01/2027", "Cadernos de Questões da Prova de Desempenho Didático", "/arquivos/didatica"),
        ("09/01/2027", "Classificação Preliminar da Prova Objetiva", "/arquivos/classificacao"),
        ("08/01/2027", "Comunicado 3/2027 - Divulgação dos Cadernos de Provas e Gabaritos Preliminares", "/arquivos/comunicado-3"),
    ])  # fmt: skip
    edital = ifsp.ler_edital(pagina.decode(), S + "/editais/edital-992026-docentes")
    assert [(c["data"], c["titulo"]) for c in edital["cadernos"]] == [("2027-01-11", "Cadernos de Provas")]
    assert [g["url"] for g in edital["gabaritos"]] == [S + "/arquivos/gabaritos-definitivos", S + "/arquivos/nota"]


def test_publicacao_so_os_arquivos():
    pagina = inventada.publicacao(["/sites/default/files/arquivos/analista_de_nuvens.pdf", "/sites/default/files/arquivos/provas.zip"])
    assert ifsp.ler_publicacao(pagina.decode(), S + "/arquivos/cadernos") == [
        (S + "/sites/default/files/arquivos/analista_de_nuvens.pdf", "analista_de_nuvens.pdf"),
        (S + "/sites/default/files/arquivos/provas.zip", "provas.zip")]  # fmt: skip


# A coleta


@pytest.fixture(scope="module")
def pdfs(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("ifsp")
    certas = inventada.respostas_certas()
    return {
        "caderno": inventada.caderno(pasta / "caderno.pdf"),
        "vento": inventada.caderno(pasta / "vento.pdf", cargo="Agente de Ventos", espacada=True),
        "gabarito": inventada.gabarito_por_cargo(pasta / "gabarito.pdf", "Prova Analista de Nuvens", certas),
        "gabarito_vento": inventada.gabarito_por_cargo(pasta / "gabarito_vento.pdf", "GABARITO – AGENTE DE VENTOS", {n: "A" for n in certas}, titulo=""),
    }  # fmt: skip


@pytest.fixture
def site(monkeypatch, pdfs):
    arquivos = S + "/sites/default/files/arquivos/"
    paginas = {
        ifsp.LISTA: inventada.lista([("/editais/edital-992026-docentes", "Edital 99/2026 - Docentes"),
                                     ("/editais/edital-982026-professor-substituto", "Edital 98/2026 - Professor Substituto")], seguinte="/editais?page=1"),
        ifsp.LISTA + "?page=1": inventada.lista([("/editais/edital-972026-tecnico-administrativos", "Edital 97/2026 - Técnico-Administrativos")]),
        S + "/editais/edital-992026-docentes": inventada.edital([
            ("19/01/2027", "Gabaritos Definitivos", "/arquivos/gabaritos-definitivos"),
            ("15/01/2027", "Resultado Preliminar da Prova Objetiva", "/arquivos/resultado"),
            ("12/01/2027", "Gabaritos Preliminares", "/arquivos/gabaritos-preliminares"),
            ("11/01/2027", "Cadernos de Provas", "/arquivos/cadernos-de-provas")]),
        S + "/editais/edital-972026-tecnico-administrativos": inventada.edital([("11/01/2027", "Cadernos de Questões", "/arquivos/cadernos-tae")]),
        S + "/arquivos/cadernos-de-provas": inventada.publicacao([arquivos + "analista_de_nuvens.pdf", arquivos + "agente_de_ventos.pdf"]),
        S + "/arquivos/gabaritos-definitivos": inventada.publicacao([arquivos + "gabarito_analista_definitivo.pdf", arquivos + "gabarito_vento_definitivo.pdf"]),
        arquivos + "analista_de_nuvens.pdf": pdfs["caderno"].read_bytes(),
        arquivos + "agente_de_ventos.pdf": pdfs["vento"].read_bytes(),
        arquivos + "gabarito_analista_definitivo.pdf": pdfs["gabarito"].read_bytes(),
        arquivos + "gabarito_vento_definitivo.pdf": pdfs["gabarito_vento"].read_bytes(),
    }  # fmt: skip
    pedidos = []

    def baixar(endereco, pausa=rede.PAUSA, **_):
        assert pausa == 10, "o robots.txt do instituto pede 10 segundos entre pedidos"
        pedidos.append(endereco)
        if endereco in paginas:
            return paginas[endereco]
        raise AssertionError(f"pedido inesperado: {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


@precisa_da_fonte
def test_coleta_baixa_so_cadernos_e_gabaritos_definitivos(tmp_path, site):
    totais = ifsp.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 2, "com_provas": 1, "provas": 2, "gabaritos": 2, "falhas": 0}
    ficha = json.loads((tmp_path / "ifsp" / "concursos" / "edital-992026-docentes.json").read_text(encoding="utf8"))
    assert (ficha["nome"], ficha["banca"]) == ("Edital 99/2026 - Docentes", "IFSP")
    assert [(l["data"], l["prova"]["arquivo"]) for l in ficha["linhas"]] == [
        ("2027-01-11", "pdf/edital-992026-docentes/cadernos/analista_de_nuvens.pdf"),
        ("2027-01-11", "pdf/edital-992026-docentes/cadernos/agente_de_ventos.pdf")]  # fmt: skip
    assert [g["arquivo"] for g in ficha["gabaritos"]] == ["pdf/edital-992026-docentes/gabaritos/gabarito_analista_definitivo.pdf",
                                                          "pdf/edital-992026-docentes/gabaritos/gabarito_vento_definitivo.pdf"]  # fmt: skip
    assert not any(x in p for p in site for x in ("substituto", "resultado", "preliminar"))  # nada com nomes de candidatos
    assert not (tmp_path / "ifsp" / "concursos" / "edital-972026-tecnico-administrativos.json").exists()  # sem gabarito definitivo
    antes = len(site)
    assert ifsp.coletar(tmp_path, avisar=lambda m: None)["provas"] == 2
    assert not [p for p in site[antes:] if "/files/" in p or "/arquivos/" in p]  # o que já foi baixado não se baixa de novo


def test_coleta_para_quando_o_site_recusa(tmp_path, monkeypatch):
    def baixar(endereco, **_):
        raise rede.Recusado("403")

    monkeypatch.setattr(rede, "baixar", baixar)
    with pytest.raises(rede.Recusado):
        ifsp.coletar(tmp_path, avisar=lambda m: None)


# Os gabaritos


@precisa_da_fonte
def test_gabarito_de_um_cargo_em_tabela(pdfs):
    assert _ler(pdfs["gabarito"]) == [{"rotulo": "Analista de Nuvens", "respostas": inventada.respostas_certas()}]
    assert _ler(pdfs["gabarito_vento"]) == [{"rotulo": "AGENTE DE VENTOS", "respostas": {n: "A" for n in range(1, 7)}}]


@precisa_da_fonte
def test_comunicado_com_varios_cargos_e_gabarito_alterado(tmp_path):
    caminho = inventada.comunicado(tmp_path / "c.pdf", [("ANALISTA DE NUVENS", inventada.respostas_certas(), (2, 6)),
                                                         ("TÉCNICO DE LABORATÓRIO/ÁREA: VENTOS", {1: "C", 2: None}, ())])  # fmt: skip
    assert _ler(caminho) == [{"rotulo": "ANALISTA DE NUVENS", "respostas": inventada.respostas_certas()},
                             {"rotulo": "TÉCNICO DE LABORATÓRIO/ÁREA: VENTOS", "respostas": {1: "C", 2: None}}]  # fmt: skip


@precisa_da_fonte
def test_grade_com_o_nome_da_area_na_linha_de_cima_e_asterisco_anulado(tmp_path):
    caminho = inventada.grade_por_area(tmp_path / "g.pdf", [("Nuvens", {1: "B", 2: None, 3: "A", 4: "D"}),
                                                             ("Práticas em Manutenção/de Ventos", {1: "C", 2: "A", 3: None, 4: "E"})])  # fmt: skip
    assert _ler(caminho) == [{"rotulo": "Nuvens", "respostas": {1: "B", 2: None, 3: "A", 4: "D"}},
                             {"rotulo": "Práticas em Manutenção de Ventos", "respostas": {1: "C", 2: "A", 3: None, 4: "E"}}]  # fmt: skip


@precisa_da_fonte
def test_area_de_atuacao_numerada_uma_por_pagina(tmp_path):
    caminho = inventada.area_de_atuacao(tmp_path / "g.pdf", [("EDUCAÇÃO DAS NUVENS", {1: "C", 2: None}), ("VENTOS", {1: "A", 2: "B"})])
    assert _ler(caminho) == [{"rotulo": "EDUCAÇÃO DAS NUVENS", "respostas": {1: "C", 2: None}}, {"rotulo": "VENTOS", "respostas": {1: "A", 2: "B"}}]


@precisa_da_fonte
def test_numero_repetido_sem_rotulo_abre_outro_bloco(tmp_path):
    doc = pymupdf.open()
    p = inventada.Pagina(doc)
    for linha in ("1", "A", "2", "B", "1", "C", "2", "D"):
        p.texto(40, linha)
    doc.save(tmp_path / "g.pdf")
    assert [b["respostas"] for b in _ler(tmp_path / "g.pdf")] == [{1: "A", 2: "B"}, {1: "C", 2: "D"}]


def test_figura_nao_e_titulo_de_secao():
    class Figura:
        figura = True  # sem texto, como as figuras do leitor

    assert ifsp._titulo_de_secao(Figura()) is False


def test_cargo_sem_nome_entre_varios_fica_de_fora(tmp_path):
    (tmp_path / "g.pdf").write_bytes(_pdf_vazio())
    concurso = {"gabaritos": [{"nome": "Gabaritos definitivos", "arquivo": "g.pdf", "data": "2027-01-01", "baixado": True}]}
    blocos = [{"rotulo": "", "respostas": {1: "A"}}, {"rotulo": "Nuvens", "respostas": {1: "B"}}]
    assert ifsp.gabaritos_do_concurso(tmp_path, concurso, ler=lambda documento: blocos) == [(["Nuvens"], {1: "B"})]


def _pdf_vazio():
    documento = pymupdf.open()
    documento.new_page()
    return documento.tobytes()


@precisa_da_fonte
def test_gabarito_publicado_depois_troca_o_do_mesmo_cargo(tmp_path):
    (tmp_path / "pdf").mkdir()
    inventada.gabarito_por_cargo(tmp_path / "pdf" / "a.pdf", "Prova Analista de Nuvens", {1: "A", 2: "B"})
    inventada.gabarito_por_cargo(tmp_path / "pdf" / "b.pdf", "GABARITO – ANALISTA DE NUVENS", {1: "A", 2: None}, titulo="")
    inventada.gabarito_por_cargo(tmp_path / "pdf" / "c.pdf", "Prova Agente de Ventos", {1: "C", 2: "C"})
    concurso = {"gabaritos": [{"arquivo": "pdf/b.pdf", "nome": "nota.pdf", "data": "2027-01-20", "baixado": True},
                              {"arquivo": "pdf/a.pdf", "nome": "analista.pdf", "data": "2027-01-15", "baixado": True},
                              {"arquivo": "pdf/c.pdf", "nome": "vento.pdf", "data": "2027-01-15", "baixado": True}]}  # fmt: skip
    assert [r for _, r in ifsp.gabaritos_do_concurso(tmp_path, concurso)] == [{1: "A", 2: None}, {1: "C", 2: "C"}]


# A escolha do gabarito


def test_parecido_entende_abreviacoes():
    assert ifsp.parecido("tec_lab_mecanica.pdf", "gabarito-tec._lab._mecanica-edital52-2022_definitivo_0.pdf") == 1.0
    assert ifsp.parecido("tec_lab_automacao_ind.pdf", "gabarito-tec._lab._automacao-edital52-2022_definitivo_0.pdf") >= 0.8
    assert ifsp.parecido("assistente_em_administracao_3.pdf", "ASSISTENTE EM ADMINISTRAÇÃO") == 1.0
    assert ifsp.parecido("prova_direito_edital512022.pdf", "gabarito_prova_direito_definitivo.pdf") == 1.0
    assert ifsp.parecido("tecnico_laboratorio_mecanica.pdf", "TÉCNICO DE LABORATÓRIO/ÁREA: MECATRÔNICA") < 0.8
    assert ifsp.parecido("assistente_de_administracao.pdf", "gabarito-assitente_de_administracao-edital52-2022_definitivo_0.pdf") == 1.0
    assert ifsp.parecido("eletrica_prova.pdf", "ÁREA: ELETRÔNICA") < 0.8
    assert ifsp.parecido("eletrica_prova.pdf", "Área: ELÉTRICA") == 1.0


def test_ano_do_edital_antigo_republicado_no_site_novo():
    assert ifsp.ano_da_prova("edital-992026-docentes", "2027-01-11", "D:20261201") == 2027
    assert ifsp.ano_da_prova("edital-992022-docentes", "2027-01-11", "D:20230301") == 2023  # o PDF foi feito logo depois do edital
    assert ifsp.ano_da_prova("edital-992022-docentes", "2027-01-11", "") == 2022
    assert ifsp.ano_da_prova("docentes", "2027-01-11") == 2027


def test_numero_da_area_vira_romano():
    assert ifsp.parecido("informatica_2_prova.pdf", "Área: INFORMÁTICA II") == 1.0
    assert ifsp.parecido("informatica_2_prova.pdf", "informatica-i-gabarito-final.pdf") < 0.8
    assert ifsp.parecido("controle_automacao_ii_prova.pdf", "controle-automacao-i-gabarito-final.pdf") < 0.8
    assert ifsp._palavras("assistente_em_administracao_3.pdf") == ["assistente", "administracao"]  # "_3": cópia no site
    assert ifsp._palavras("gabarito_cargo_01.pdf") == []  # "01" não é número de área
    assert ifsp._palavras("cargo_3_bibliotecario.pdf") == ["bibliotecario"]  # número do cargo, não da área
    assert ifsp._palavras("Pedagogo 2 PED2") == ["pedagogo", "ii", "ped", "ii"]
    assert ifsp.parecido("Pedagogo - PED", "Pedagogo 2 PED2") < 0.95  # não são o mesmo cargo
    assert ifsp.parecido("Garoa Tipo 1", "Garoa Tipo 2") == 1.0  # o tipo de prova é outra conversa


def test_escolher_o_mais_parecido_com_folga():
    gabaritos = [(["TÉCNICO DE LABORATÓRIO/ÁREA: MECÂNICA"], {1: "A", 2: "B"}), (["TÉCNICO DE LABORATÓRIO/ÁREA: MECATRÔNICA"], {1: "C", 2: "D"}),
                 (["ASSISTENTE EM ADMINISTRAÇÃO"], {1: "D", 2: "D"})]  # fmt: skip
    assert ifsp.escolher(["tecnico_laboratorio_mecatronica.pdf"], gabaritos)[0] == {1: "C", 2: "D"}
    assert ifsp.escolher(["tecnico_laboratorio_mecanica.pdf"], gabaritos)[0] == {1: "A", 2: "B"}
    assert ifsp.escolher(["nutricionista.pdf"], gabaritos)[0] is None
    assert ifsp.escolher(["tecnico_laboratorio.pdf"], gabaritos)[0] is None  # dois iguais de parecidos, com respostas diferentes


def test_gabarito_precisa_ter_as_questoes_do_caderno():
    gabaritos = [(["ANALISTA DE NUVENS"], {n: "A" for n in range(1, 41)})]
    assert ifsp.escolher(["analista_de_nuvens.pdf"], gabaritos, numeros=set(range(1, 51)))[0] is None
    assert ifsp.escolher(["analista_de_nuvens.pdf"], gabaritos, numeros=set(range(1, 41)))[0] is not None


def test_nome_do_cargo():
    assert ifsp.nome_do_cargo("Cargo: Professor EBBT/ Área: DIREITO – Edital nº 51/2022", "x.pdf") == "Professor EBTT – Direito"
    assert ifsp.nome_do_cargo("Cargo: Administrador – Edital nº 52/2022", "x.pdf") == "Administrador"
    assert ifsp.nome_do_cargo("", "tecnico_em_contabilidade_2.pdf", "TÉCNICO EM CONTABILIDADE") == "Técnico em Contabilidade"
    assert ifsp.nome_do_cargo("", "x.pdf", "Professor EBTT - Gestão") == "Professor EBTT – Gestão"
    assert ifsp.nome_do_cargo("", "tecnico_em_contabilidade_2.pdf") == "Tecnico em Contabilidade"  # sem acento: o nome do arquivo não tem


# A leitura


def _item(pagina, texto, negrito=False):
    from types import SimpleNamespace

    return SimpleNamespace(pagina=pagina, figura=False, simples=texto, texto=texto, negrito=negrito)


def test_a_capa_sai_quando_nao_tem_alternativas():
    capa = [_item(0, "ORIENTAÇÕES", negrito=True), _item(0, "• A prova inventada tem 6 questões.")]
    questao = [_item(1, "1 Segundo a lei inventada, a chuva cai"), _item(1, "(A) para cima.")]
    assert [i.texto for i in ifsp._ajustar(capa + questao, 10, None)] == [i.texto for i in questao]
    sem_capa = [_item(0, "1 Segundo a lei inventada, a chuva cai"), _item(0, "(A) para cima.")]
    assert [i.texto for i in ifsp._ajustar(sem_capa, 10, None)] == [i.texto for i in sem_capa]  # questões já na primeira página


@precisa_da_fonte
def test_caderno_antigo_com_numero_e_ponto_e_letras_minusculas(tmp_path):
    caminho = inventada.caderno_antigo(tmp_path / "antigo.pdf")
    lida = fgv.ler_prova(caminho, recortar=lambda documento, figura: None, ajustar=ifsp._ajustar)
    q = lida["questoes"]
    assert [x["numero"] for x in q] == [1, 2, 3]
    assert q[0]["alternativas"] == ["de cima. Às vezes, de lado.", "de baixo, quando o vento sopra do norte.", "de lado.", "em roda.", "nunca, e a frase acaba aqui."]
    assert "c) uma linha do enunciado" in q[1]["enunciado"] and q[1]["alternativas"][0] == "só I."
    assert q[1]["alternativas"][4] == "todas"


def test_caderno_com_letras_entre_parenteses_nao_muda():
    """Num caderno que já tem "(A)", uma linha "1. ..." em negrito e "a) ..." no enunciado ficam como estão."""
    from types import SimpleNamespace

    def linha(texto, negrito=False):
        return SimpleNamespace(figura=False, pagina=1, x0=50, y0=0, x1=300, y1=10, tamanho=10, negrito=negrito, coluna=0, recuo=0, texto=texto, simples=texto)  # fmt: skip

    itens = [linha("1. Considere as garoas:", negrito=True), linha("a) a primeira;"), linha("b) a segunda."), linha("(A) só a."), linha("(B) só b.")]
    assert [i.texto for i in ifsp._letras_a_e(itens)] == [i.texto for i in itens]
    sem_parenteses = itens[:3]
    assert [i.texto for i in ifsp._letras_a_e(sem_parenteses)] == ["**1.** Considere as garoas:", "(A) a primeira;", "(B) a segunda."]


@pytest.fixture(scope="module")
def fontes(tmp_path_factory, pdfs):
    fontes = tmp_path_factory.mktemp("concurso") / "fontes"
    pasta = fontes / "ifsp" / "pdf" / "edital-992026-docentes"
    (pasta / "cadernos").mkdir(parents=True)
    (pasta / "gabaritos").mkdir()
    (pasta / "cadernos" / "analista_de_nuvens.pdf").write_bytes(pdfs["caderno"].read_bytes())
    (pasta / "cadernos" / "agente_de_ventos.pdf").write_bytes(pdfs["vento"].read_bytes())
    (pasta / "gabaritos" / "gabarito_analista_definitivo.pdf").write_bytes(pdfs["gabarito"].read_bytes())
    (pasta / "gabaritos" / "gabarito_vento_definitivo.pdf").write_bytes(pdfs["gabarito_vento"].read_bytes())
    base = "pdf/edital-992026-docentes/"
    concurso = {"slug": "edital-992026-docentes", "nome": "Edital 99/2026 - Docentes", "url": "", "banca": "IFSP", "fora": [],
                "linhas": [{"grupo": "cadernos", "data": "2027-01-11", "prova": {"url": "", "nome": n, "arquivo": base + "cadernos/" + n, "baixado": True}}
                           for n in ("analista_de_nuvens.pdf", "agente_de_ventos.pdf")],
                "gabaritos": [{"url": "", "nome": n, "arquivo": base + "gabaritos/" + n, "data": "2027-01-19", "baixado": True}
                              for n in ("gabarito_analista_definitivo.pdf", "gabarito_vento_definitivo.pdf")]}  # fmt: skip
    (fontes / "ifsp" / "concursos").mkdir()
    (fontes / "ifsp" / "concursos" / "edital-992026-docentes.json").write_text(json.dumps(concurso), encoding="utf8")
    assert ifsp.preparar(fontes, avisar=lambda m: None, processos=1) == {"provas": 2, "questoes": 12, "com_gabarito": 2, "sem_texto": 0, "erros": 0}
    return fontes


def _lida(fontes, nome):
    return json.loads((fontes / "ifsp" / "lidas" / "edital-992026-docentes" / "cadernos" / nome).read_text(encoding="utf8"))


@precisa_da_fonte
def test_leitura_sem_a_capa_com_secoes_e_palavras_inteiras(fontes):
    lida = _lida(fontes, "analista_de_nuvens.json")
    assert (lida["banca"], lida["concurso"], lida["sigla"], lida["cargo_pagina"], lida["ano"]) == \
        ("IFSP", "Instituto Federal de São Paulo", "IFSP", "Analista de Nuvens", 2027)  # fmt: skip
    q = lida["questoes"]
    assert [x["numero"] for x in q] == [1, 2, 3, 4, 5, 6]
    assert q[0]["enunciado"] == "Segundo a lei inventada das nuvens, a chuva cai"  # sem a capa nem o título
    assert q[0]["alternativas"] == ["para cima.", "de lado.", "em espiral.", "para baixo."]  # sem "****"
    assert q[1]["alternativas"][3] == "quando a nuvem é inventada pelo céu."  # o hífen invisível sai
    assert [x["secao"] for x in q] == ["LEGISLAÇÃO DAS NUVENS E CONHECIMENTOS GERAIS"] * 3 + ["CONHECIMENTOS ESPECÍFICOS"] * 3
    assert lida["gabarito"]["respostas"] == {str(n): r for n, r in inventada.respostas_certas().items()}
    aceitas, problemas = bancas.conferir(lida)
    assert len(aceitas) == 6 and not problemas


@precisa_da_fonte
def test_cada_caderno_com_o_seu_gabarito(fontes):
    lida = _lida(fontes, "agente_de_ventos.json")
    assert lida["cargo_pagina"] == "Agente de Ventos"
    assert lida["gabarito"]["respostas"] == {str(n): "A" for n in range(1, 7)}
    assert lida["questoes"][0]["alternativas"] == ["para cima.", "de lado.", "em espiral.", "para baixo."]  # "( A )", com espaços
    assert len(bancas.conferir(lida)[0]) == 6


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert ifsp.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "ifsp", modelo=modelo)
    assert resumo["provas"] == 2 and resumo["questoes"] == 11  # a questão 4, igual e com a mesma resposta nos dois cadernos, é uma só
    prova = con.execute("SELECT * FROM prova WHERE cargo = 'Analista de Nuvens'").fetchone()
    assert (prova["banca"], prova["orgao"], prova["ano"]) == ("IFSP", "Instituto Federal de São Paulo", 2027)
    for numero, letra in inventada.respostas_certas().items():
        codigo = con.execute("SELECT questao FROM questao_prova WHERE prova = ? AND numero = ?", (prova["id"], numero)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == letra
        assert (q["situacao"] == "anulada") is (letra is None)


@precisa_da_fonte
def test_comandos_aceitam_o_ifsp(tmp_path, fontes):
    saida = subprocess.run([sys.executable, "-m", "programa.trazer_provas", "ifsp", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)],
                           cwd=PROJETO, capture_output=True, text=True, timeout=120)  # fmt: skip
    assert saida.returncode == 0, saida.stderr
    assert "2 provas" in saida.stdout
    for modulo in ("programa.coletar", "programa.ler_provas"):
        ajuda = subprocess.run([sys.executable, "-m", modulo, "--help"], cwd=PROJETO, capture_output=True, text=True, timeout=60)
        assert "ifsp" in ajuda.stdout
