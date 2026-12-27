"""COPEVE-UFAL: coleta, gabaritos por cargo e tipo, leitura das provas e entrada nos dados.

Nada aqui usa a rede nem prova de verdade: páginas, prova e gabarito são inventados
(testes/prova_copeve_em_pdf.py). Critérios de importar.md cobertos, na importação em lote da
COPEVE-UFAL: 3, 4, 5, 9 e 11.
"""

import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

from programa.fontes import copeve, rede
from programa.regras import bancas, questoes
from testes import prova_copeve_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")

TODOS = """<a href="https://copeve.ufal.br/index.php?opcao=concurso&idConcurso=901">Prefeitura Municipal de Vila Inventada - 2026</a>
<a href="https://copeve.ufal.br/index.php?opcao=concurso&idConcurso=902">Instituto Inventado - Exame de Seleção 2026.1 - Técnico Integrado</a>
<a href="https://copeve.ufal.br/index.php?opcao=concurso&idConcurso=903">Docente UFI Substituto - Edital n.01-2026</a>
<a href="https://copeve.ufal.br/index.php?opcao=concurso&idConcurso=904">Técnico-Administrativo UFI Efetivo - Edital n.02-2026</a>
<a href="https://copeve.ufal.br/index.php?opcao=concurso&idConcurso=901">de novo</a>"""

ANEXOS = "https://copeve.ufal.br/sistema/anexos/Prefeitura Municipal de Vila Inventada - 2026/"


def _linha(data, arquivo, titulo):
    return (f'<tr height="30"><td class="verdanaVermelhoNormal10"><b>{data}&nbsp</b><img src="images/seta.jpg"></td>'
            f'<td class="verdanaAzulNormal10"><a href="{ANEXOS}{arquivo}" target="_blank">{titulo}</a></td></tr>')  # fmt: skip


PAGINA = "<table>" + "".join([
    _linha("20/06/2026", "Gabaritos Definitivos - Provas Objetivas - Demais Cargos.pdf", "Gabaritos Definitivos - Provas Objetivas - Demais Cargos"),
    _linha("20/06/2026", "Passo a passo - Recurso contra Gabarito Definitivo.pdf", "Passo A Passo - Interposição De Recurso Contra Gabarito Definitivo"),
    _linha("11/05/2026", "GABARITOS PRELIMINARES - PROVAS OBJETIVAS.pdf", "Gabaritos Preliminares - Provas Objetivas"),
    _linha("11/05/2026", "PROVA - 7. ANALISTA DE NUVENS - TIPO 1.pdf", "Prova - 7. Analista De Nuvens - Tipo 1"),
    _linha("11/05/2026", "PROVA - 7. ANALISTA DE NUVENS - TIPO 2.pdf", "Prova - 7. Analista De Nuvens - Tipo 2"),
    _linha("11/05/2026", "PROVA - 8 A 9 - AUXILIARES - TIPO 1.pdf", "Prova - 8 A 9 - Auxiliares - Tipo 1"),
    _linha("11/05/2026", "PROVA - 10. GUARDA DE NUVENS - TIPO 1.pdf", "Prova - 10. Guarda De Nuvens - Tipo 1"),
    _linha("30/06/2026", "Prova Pratica - Analista.pdf", "Prova Prática - Analista De Nuvens"),
    _linha("30/06/2026", "Prova De Titulos - Resultado.pdf", "Prova De Títulos - Resultado Final"),
]) + "</table>"  # fmt: skip


# Páginas do site


def test_lista_de_selecoes_sem_repetir():
    assert copeve.ler_lista(TODOS) == [
        ("901", "Prefeitura Municipal de Vila Inventada - 2026"),
        ("902", "Instituto Inventado - Exame de Seleção 2026.1 - Técnico Integrado"),
        ("903", "Docente UFI Substituto - Edital n.01-2026"),
        ("904", "Técnico-Administrativo UFI Efetivo - Edital n.02-2026"),
    ]


@pytest.mark.parametrize("nome, concurso", [
    ("Prefeitura Municipal de Vila Inventada - 2026", True),
    ("Técnico-Administrativo UFI Efetivo - Edital n.02-2026 - Médio e Superior", True),
    ("Concurso Guarda Civil Municipal de Vila Inventada - 2026", True),
    ("Instituto Inventado - Exame de Seleção 2026.1 - Técnico Integrado", False),
    ("Processo Seletivo UFI 2027.1 - Licenciatura em Letras", False),
    ("Docente UFI Substituto - Edital n.01-2026", False),
    ("Docente UFI Temporário - Edital n.03-2026", False),
])  # fmt: skip
def test_o_que_e_concurso(nome, concurso):
    assert copeve.e_concurso(nome) is concurso


def test_pagina_so_com_a_prova_objetiva_do_tipo_1_e_os_gabaritos_definitivos():
    achados = copeve.ler_pagina(PAGINA, "https://copeve.ufal.br/index.php?opcao=concurso&idConcurso=901")
    assert [(p["titulo"], p["data"]) for p in achados["provas"]] == [
        ("Prova - 7. Analista De Nuvens - Tipo 1", "2026-05-11"),
        ("Prova - 8 A 9 - Auxiliares - Tipo 1", "2026-05-11"),
        ("Prova - 10. Guarda De Nuvens - Tipo 1", "2026-05-11"),
    ]
    assert [g["titulo"] for g in achados["gabaritos"]] == ["Gabaritos Definitivos - Provas Objetivas - Demais Cargos"]
    assert achados["provas"][0]["url"] == ANEXOS + "PROVA - 7. ANALISTA DE NUVENS - TIPO 1.pdf"


@pytest.mark.parametrize("titulo, objetiva", [
    ("Prova - 7. Analista De Nuvens - Tipo 1", True),
    ("Prova - 06. Educação Física - Tipo 1", True),
    ("Prova - 09. Física - Tipo 1", True),
    ("Prova - 09. Técnico De Laboratório/ área: Recursos Pesqueiros - Tipo 1", True),
    ("Prova Tipo 1", True),
    ("Prova - 7. Analista De Nuvens - Tipo 3", False),
    ("Prova Prática - 19. Técnico De Laboratório Física", False),
    ("Prova De Títulos - Cargos De Professor - Resultado Final", False),
    ("Prova De Títulos - Cargos De Professor - Passo A Passo Envio De Recursos", False),
    ("Prova Discursiva - Procurador Municipal", False),
    ("Prova De Aptidão Física - Guarda", False),
    ("Prova Escrita - Docente De Nuvens", False),
    ("Gabaritos Definitivos - Provas Objetivas", False),
])  # fmt: skip
def test_o_que_e_prova_objetiva(titulo, objetiva):
    assert copeve.e_prova_objetiva(titulo) is objetiva


@pytest.mark.parametrize("titulo, definitivo", [
    ("Gabaritos Definitivos - Provas Objetivas - Demais Cargos", True),
    ("Gabaritos Definitivos - Provas Objetivas - Cargos Com Prova Prática", True),
    ("Gabaritos Definitivos", True),
    ("Gabaritos Preliminares - Provas Objetivas", False),
    ("Passo A Passo - Interposição De Recurso Contra Gabarito Definitivo", False),
    ("Gabarito Definitivo - Prova Discursiva", False),
])  # fmt: skip
def test_o_que_e_gabarito_definitivo(titulo, definitivo):
    assert copeve.e_gabarito_definitivo(titulo) is definitivo


@pytest.mark.parametrize("titulo, numeros, cargo", [
    ("Prova - 7. Analista De Nuvens - Tipo 1", [7], "Analista de Nuvens"),
    ("Prova - 01. Direito - Tipo 1", [1], "Direito"),
    ("Prova - 8 A 9 - Auxiliares - Tipo 1", [8, 9], "Auxiliares"),
    ("Prova - Cargos 19 A 21 - Professores - Tipo 1", [19, 20, 21], "Professores"),
    ("Prova - 25 Ao 27 - Nível Fundamental - Tipo 1", [25, 26, 27], "Nível Fundamental"),
    ("Prova - 09. Médico/ área: Ortopedia - Tipo 1", [9], "Médico - Ortopedia"),
    ("Prova - 04. Engenheiro/ Ambiental - Tipo 1", [4], "Engenheiro - Ambiental"),
    ("Prova - 23. Técnico Em Raio-X - Tipo 1", [23], "Técnico em Raio-X"),
    ("Prova Tipo 1", [], ""),
])  # fmt: skip
def test_numero_e_nome_do_cargo_no_titulo_da_prova(titulo, numeros, cargo):
    assert copeve.numeros_do_cargo(copeve.cargo_do_titulo_cru(titulo)) == numeros
    assert copeve.cargo_do_titulo(titulo) == cargo


def test_cargos_de_uma_pagina_do_gabarito():
    assert copeve.numeros_do_cargo("CARGOS: PROFESSOR DE: 19. ARTES / 20. CIÊNCIAS / 21. EDUCAÇÃO FÍSICA") == [19, 20, 21]
    assert copeve.numeros_do_cargo("CARGO: 04. ENGENHEIRO/ AMBIENTAL Nível: SUPERIOR") == [4]


# Coleta, com o site inventado


@pytest.fixture
def site(monkeypatch):
    pedidos = []

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco == copeve.TODOS:
            return TODOS.encode()
        if endereco.endswith("idConcurso=901"):
            return PAGINA.encode()
        if endereco.endswith("idConcurso=904"):
            return b"<html>Edital publicado; provas ainda nao aplicadas</html>"
        if "GUARDA" in endereco:
            raise urllib.error.HTTPError(endereco, 404, "sumiu", {}, None)
        if endereco.endswith(".pdf"):
            return b"%PDF-1.4 inventado"
        raise AssertionError(f"pedido inesperado: {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


def test_coleta_baixa_tipo_1_e_gabaritos_e_nem_abre_o_que_nao_e_concurso(tmp_path, site):
    totais = copeve.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 1, "com_provas": 1, "provas": 2, "gabaritos": 1, "falhas": 1, "nao_concurso": 2}
    ficha = json.loads((tmp_path / "copeve" / "concursos" / "901.json").read_text())
    assert ficha["banca"] == "COPEVE-UFAL" and ficha["nome"] == "Prefeitura Municipal de Vila Inventada - 2026"
    assert [(p["arquivo"], p["baixado"], p["data"]) for p in ficha["provas"]] == [
        ("pdf/901/PROVA_-_7._ANALISTA_DE_NUVENS_-_TIPO_1.pdf", True, "2026-05-11"),
        ("pdf/901/PROVA_-_8_A_9_-_AUXILIARES_-_TIPO_1.pdf", True, "2026-05-11"),
        ("pdf/901/PROVA_-_10._GUARDA_DE_NUVENS_-_TIPO_1.pdf", False, "2026-05-11"),
    ]  # fmt: skip
    assert ficha["gabaritos"][0]["arquivo"].startswith("pdf/901/gabaritos/")
    assert not any("902" in p or "903" in p for p in site)  # nem abre a página
    assert not (tmp_path / "copeve" / "concursos" / "904.json").exists()  # sem prova publicada
    assert not any("TIPO 2" in p or "Pratica" in p or "PRELIMINARES" in p for p in site)


def test_coleta_retoma_sem_baixar_de_novo(tmp_path, site):
    copeve.coletar(tmp_path, avisar=lambda m: None)
    site.clear()
    copeve.coletar(tmp_path, avisar=lambda m: None)
    assert [p for p in site if p.endswith(".pdf")] == [ANEXOS + "PROVA - 10. GUARDA DE NUVENS - TIPO 1.pdf"]  # só o que faltou


# Gabarito


@pytest.fixture(scope="module")
def gabarito(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    return copeve.ler_gabarito(inventada.gabarito(tmp_path_factory.mktemp("copeve") / "gabarito.pdf"))


def test_gabarito_tem_uma_pagina_por_cargo_e_uma_coluna_por_tipo(gabarito):
    assert [g["numeros"] for g in gabarito] == [[7], [8, 9]]
    assert gabarito[0]["tipos"] == {1: inventada.respostas_certas(), 2: inventada.respostas_do_tipo_2()}  # "NULA" é None
    assert gabarito[1]["tipos"] == {1: inventada.respostas_dos_auxiliares()}


def test_gabarito_da_prova_pelo_numero_do_cargo(gabarito):
    assert copeve.gabarito_da_prova([7], gabarito) == inventada.respostas_certas()
    assert copeve.gabarito_da_prova([9], gabarito) == inventada.respostas_dos_auxiliares()
    assert copeve.gabarito_da_prova([8, 9], gabarito) == inventada.respostas_dos_auxiliares()
    assert copeve.gabarito_da_prova([12], gabarito) is None
    assert copeve.gabarito_da_prova([7, 8], gabarito) is None  # dois cargos com respostas diferentes: não se arrisca
    assert copeve.gabarito_da_prova([], gabarito) is None  # sem número e com dois cargos no gabarito
    assert copeve.gabarito_da_prova([], gabarito[:1]) == inventada.respostas_certas()  # um cargo só: é ele


# Leitura da prova inventada


@pytest.fixture(scope="module")
def lida(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("copeve")
    return copeve.ler_prova(inventada.prova(pasta / "prova.pdf"), recortar=lambda doc, figura: f"figura-{round(figura.x0)}")


def _questao(lida, numero):
    return next(q for q in lida["questoes"] if q["numero"] == numero)


def test_le_as_6_questoes_em_ordem_com_5_alternativas(lida):
    assert [q["numero"] for q in lida["questoes"]] == [1, 2, 3, 4, 5, 6]
    assert all(len(q["alternativas"]) == 5 for q in lida["questoes"])
    assert _questao(lida, 5)["alternativas"] == ["cinza.", "branca.", "azul.", "verde.", "preta."]


def test_capa_instrucoes_e_parte_dissertativa_ficam_de_fora(lida):
    tudo = json.dumps(lida["questoes"], ensure_ascii=False)
    for pedaco in ("Caderno de Questões", "Folha de Respostas", "PROVA DISSERTATIVA", "formação das nuvens", "RASCUNHO",
                   "Prova Tipo 1", "NM –"):  # fmt: skip
        assert pedaco not in tudo
    assert lida["capa"] == {"orgao": "PREFEITURA MUNICIPAL DE VILA INVENTADA", "cargo": "ANALISTA DE NUVENS", "numero": 7}


def test_comando_no_fundo_cinza_e_texto(lida):
    primeira = _questao(lida, 1)
    assert primeira["enunciado"].endswith("Considerando o texto, assinale a alternativa que descreve corretamente o relógio da praça.")
    assert primeira["imagens"] == []


def test_traco_partido_do_marcador_nao_vira_secao(lida):
    assert [q["secao"] for q in lida["questoes"]] == ["PORTUGUÊS"] * 4 + ["RACIOCÍNIO LÓGICO"] * 2
    assert _questao(lida, 2)["enunciado"] == "No texto, a palavra “coreto” designa uma construção"


def test_alternativa_de_duas_linhas(lida):
    assert _questao(lida, 3)["alternativas"][3] == "Paralização, conforme o uso inventado da gramática de Vila Inventada, que é muito antiga."


# Ler e trazer para os dados


def montar(destino):
    """Pasta de fontes com um concurso da COPEVE-UFAL já baixado: a prova do cargo 7 e o gabarito."""
    fontes = destino / "fontes"
    pdfs = fontes / "copeve" / "pdf" / "901"
    (pdfs / "gabaritos").mkdir(parents=True)
    inventada.prova(pdfs / "prova-7.pdf")
    inventada.gabarito(pdfs / "gabaritos" / "definitivo.pdf")
    concurso = {"slug": "901", "codigo": "901", "nome": "Prefeitura Municipal de Vila Inventada - 2026", "banca": "COPEVE-UFAL",
                "provas": [{"arquivo": "pdf/901/prova-7.pdf", "titulo": "Prova - 7. Analista De Nuvens - Tipo 1",
                            "data": "2026-05-11", "baixado": True}],
                "gabaritos": [{"arquivo": "pdf/901/gabaritos/definitivo.pdf", "titulo": "Gabaritos Definitivos", "baixado": True}]}  # fmt: skip
    (fontes / "copeve" / "concursos").mkdir()
    (fontes / "copeve" / "concursos" / "901.json").write_text(json.dumps(concurso), encoding="utf8")
    return fontes


@pytest.fixture(scope="module")
def fontes(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    fontes = montar(tmp_path_factory.mktemp("concurso"))
    assert copeve.preparar(fontes, avisar=lambda m: None, processos=1)["com_gabarito"] == 1
    return fontes


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert copeve.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_selecao_que_deixou_de_valer_perde_a_leitura(tmp_path):
    fontes = montar(tmp_path)
    copeve.preparar(fontes, avisar=lambda m: None, processos=1)
    assert bancas.lidas(fontes, "copeve")
    ficha = fontes / "copeve" / "concursos" / "901.json"
    ficha.write_text(json.dumps({**json.loads(ficha.read_text()), "nome": "Processo Seletivo de Nuvens - 2026"}))
    copeve.preparar(fontes, avisar=lambda m: None, processos=1)
    assert bancas.lidas(fontes, "copeve") == []


@precisa_da_fonte
def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "copeve", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 6
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"]) == (
        "COPEVE-UFAL", "Prefeitura Municipal de Vila Inventada/AL", "Analista de Nuvens", 2026)  # fmt: skip
    assert prova["externa"] == "copeve:pdf/901/prova-7.pdf"
    certas = inventada.respostas_certas()
    for numero in (1, 3, 4, 6):
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == certas[numero]
        assert (q["situacao"] == "anulada") is (certas[numero] is None)


@precisa_da_fonte
def test_comandos_aceitam_a_copeve(tmp_path, fontes):
    for comando in (["programa.ler_provas", "copeve", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "copeve", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
    assert "1 prova" in saida.stdout
