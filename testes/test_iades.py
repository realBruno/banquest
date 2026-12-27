"""IADES: coleta, leitura das provas e dos gabaritos e entrada nos dados, com provas e páginas inventadas.

Nada aqui usa a rede nem prova de verdade. A prova inventada está em testes/prova_iades_em_pdf.py.
Critérios de importar.md cobertos, na importação em lote da IADES: 3, 4, 5, 9 e 11.
"""

import io
import json
import subprocess
import sys
import urllib.error
import zipfile
from pathlib import Path

import pytest

from programa.fontes import iades, rede
from programa.regras import bancas, questoes
from testes import prova_iades_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent

PAGINA = """<html>
<span id="CPHMain_ps_lblnmEntidade">PREFEITURA MUNICIPAL DE VILA INVENTADA DO RIO</span>
<span id="CPHMain_ps_lbldeTipoProcessoSeletivo">Concurso Público</span>
<span id="CPHMain_ps_lbldeChamadaProcessoSeletivo">Concurso público para cargos da Prefeitura de Vila Inventada (PMVI)</span>
<a href="https://www.iades.com.br/inscricao/upload/77/edital.pdf">01/03/2026 - Edital normativo</a>
<a href="https://www.iades.com.br/inscricao/upload/77/provas.zip">11/05/2026 - Provas objetivas aplicadas em 10/05/2026.</a>
<a href="https://www.iades.com.br/inscricao/upload/77/cargo-301.rar">11/05/2026 - Provas aplicadas - cargo 301.</a>
<a href="https://www.iades.com.br/inscricao/upload/77/discursiva.pdf">11/05/2026 - Caderno da prova discursiva aplicada.</a>
<a href="https://www.iades.com.br/inscricao/upload/77/preliminar.pdf">11/05/2026 - Gabarito preliminar das provas objetivas.</a>
<a href="https://www.iades.com.br/inscricao/upload/77/justificativas.pdf">01/06/2026 - Justificativas para alteração do gabarito.</a>
<a href="https://www.iades.com.br/inscricao/upload/77/definitivo.pdf">01/06/2026 - Gabarito definitivo das provas objetivas.</a>
<a href="https://www.iades.com.br/inscricao/upload/77/padrao.zip">02/06/2026 - Padrão de respostas das provas discursivas.</a>
</html>"""

VESTIBULAR = PAGINA.replace("Concurso Público</span>", "Vestibular</span>").replace("upload/77", "upload/78")
SEM_PROVA = PAGINA.replace("upload/77", "upload/79").split('<a href="https://www.iades.com.br/inscricao/upload/79/provas.zip"')[0] + (
    '<a href="https://www.iades.com.br/inscricao/upload/79/definitivo.pdf">01/06/2026 - Gabarito definitivo das provas objetivas.</a>')
LISTA = ('<a href="ProcessoSeletivo.aspx?id=aa11">x</a> <a href="ProcessoSeletivo.aspx?id=bb22">y</a>'
         ' <a href="ProcessoSeletivo.aspx?id=aa11">de novo</a> <a href="ProcessoSeletivo.aspx?id=cc33">z</a>')  # fmt: skip


def _zip(arquivos):
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w") as pacote:
        for nome, conteudo in arquivos.items():
            pacote.writestr(nome, conteudo)
    return memoria.getvalue()


# Página do processo


def test_le_provas_e_gabaritos_da_pagina():
    dados = iades.ler_pagina(PAGINA)
    assert dados["titulo"] == "Prefeitura Municipal de Vila Inventada do Rio - PMVI" and dados["sigla"] == "PMVI"
    assert dados["numero"] == "77"
    assert [(p["url"].rsplit("/", 1)[-1], p["data"]) for p in dados["provas"]] == [
        ("provas.zip", "2026-05-11"), ("cargo-301.rar", "2026-05-11")]  # fmt: skip
    assert dados["provas"][1]["codigos"] == ["301"]
    assert [(g["tipo"], g["data"]) for g in dados["gabaritos"]] == [("preliminar", "2026-05-11"), ("definitivo", "2026-06-01")]


def test_lista_sem_repetir():
    assert iades.ler_lista(LISTA) == ["aa11", "bb22", "cc33"]


@pytest.mark.parametrize(
    "tipo, chamada, concurso",
    [
        ("Concurso Público", "Concurso público para cargos da Prefeitura", True),
        ("Concurso Público", "Concurso público de admissão ao Curso de Formação de Praças da Polícia Militar", True),
        ("Processo Seletivo Simplificado", "Processo seletivo para contratação temporária de professores", True),
        ("Curso de Formação", "Curso de Formação para candidatos aprovados no concurso", False),
        ("Processo Seletivo Público", "Processo Seletivo para Ingresso nos Programas de Residência Médica", False),
        ("Vestibular", "Processo Seletivo - Vestibular 1/2026 - Medicina", False),
        ("Processo Seletivo", "Processo Seletivo para ingresso no Colégio Militar de Vila Inventada, para o ano de 2027", False),
        ("Seleção Pública", "Vagas Remanescentes da Res. MULTIPROFISSIONAL da Secretaria de Saúde", False),
        ("Seleção Pública", "Exame de Conhecimento para concessão do Título de Especialista em Nuvens", False),
        ("Processo Seletivo", "Processo seletivo público para ingresso nos cursos de Educação Profissional Técnica", False),
        ("Processo Seletivo", "Processo Seletivo para Ingresso no Curso de Habilitação de Oficiais da Polícia Militar", True),
    ],
)
def test_o_que_e_concurso(tipo, chamada, concurso):
    assert iades.e_concurso({"tipo_processo": tipo, "orgao": "Órgão Inventado", "chamada": chamada, "titulo": "Órgão Inventado"}) is concurso


@pytest.mark.parametrize(
    "orgao, chamada, titulo",
    [
        ("CONSELHO REGIONAL DE NUVENS (CRN-VI)", "Concurso público para o CRN/VI.", "Conselho Regional de Nuvens - CRN-VI"),
        ("Empresa de Nuvens Inventadas. - EMNUVI", "Concurso público", "Empresa de Nuvens Inventadas - EMNUVI"),
        ("PREFEITURA DE VILA INVENTADA", "Concurso público para a Prefeitura (PVI)", "Prefeitura de Vila Inventada - PVI"),
        ("PREFEITURA DE VILA INVENTADA", "Concurso público para a Prefeitura", "Prefeitura de Vila Inventada"),
    ],
)
def test_titulo_com_a_sigla_do_orgao(orgao, chamada, titulo):
    assert iades.titulo_e_sigla(orgao, chamada)[0] == titulo


def test_nome_em_maiusculas_vira_nome_proprio_e_sigla_fica():
    assert iades.nome_proprio("CONSELHO DE ARQUITETURA DO RIO DE JANEIRO") == "Conselho de Arquitetura do Rio de Janeiro"
    assert iades.nome_proprio("SECRETARIA DE SAÚDE DO DF") == "Secretaria de Saúde do DF"
    assert iades.nome_proprio("CONSELHO REGIONAL CAU-SE") == "Conselho Regional CAU-SE"
    assert iades.nome_proprio("OFICIAIS MÚSICOS (QOPMM)") == "Oficiais Músicos (QOPMM)"


def test_codigo_e_tipo_pelo_nome_do_arquivo():
    assert iades.codigo_e_tipo_do_nome("202 Analista de Nuvens - Tipo A.pdf") == ("202", "A")
    assert iades.codigo_e_tipo_do_nome("Emprego 102.pdf") == ("102", None)
    assert iades.codigo_e_tipo_do_nome("PMVI - 301 - Fiscal - Tipo U.pdf") == ("301", "U")


def test_um_pdf_por_cargo_de_preferencia_o_tipo_a():
    nomes = ["202 Analista - Tipo B.pdf", "202 Analista - Tipo A.pdf", "203 Técnico - Tipo B.pdf", "203 Técnico - Tipo A.pdf",
             "301 Fiscal - Tipo U.pdf", "Emprego 102.pdf"]  # fmt: skip
    assert iades.escolher_tipos(nomes) == ["202 Analista - Tipo A.pdf", "203 Técnico - Tipo A.pdf", "301 Fiscal - Tipo U.pdf",
                                           "Emprego 102.pdf"]  # fmt: skip


def test_pdfs_do_zip_inclusive_de_um_zip_dentro_e_de_pastas():
    dentro = _zip({"Cargos300/301 Fiscal - Tipo U.pdf": b"%PDF-3"})
    pacote = _zip({"Provas/202 Analista - Tipo A.pdf": b"%PDF-1", "leia-me.txt": b"oi", "mais.zip": dentro, "pasta/": b""})
    assert sorted(iades.pdfs_do_zip(pacote)) == [("202 Analista - Tipo A.pdf", b"%PDF-1"), ("301 Fiscal - Tipo U.pdf", b"%PDF-3")]


# Coleta, com o site inventado


@pytest.fixture
def site(monkeypatch, tmp_path):
    pedidos = []
    provas = _zip({f"{c} {nome} - Tipo {t}.pdf": f"%PDF-{c}{t}".encode()
                   for c, nome in (("202", "Analista de Nuvens"), ("203", "Técnico de Marés")) for t in "AB"})  # fmt: skip
    paginas = {"aa11": PAGINA, "bb22": VESTIBULAR, "cc33": SEM_PROVA}

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if endereco == iades.LISTA:
            return LISTA.encode()
        if "ProcessoSeletivo.aspx" in endereco:
            return paginas[endereco.rsplit("=", 1)[-1]].encode()
        if endereco.endswith("provas.zip"):
            return provas
        if endereco.endswith("preliminar.pdf"):
            raise urllib.error.HTTPError(endereco, 404, "sumiu", {}, None)
        return b"%PDF-1.4 gabarito inventado"

    monkeypatch.setattr(rede, "baixar", baixar)
    return pedidos


def test_coleta_guarda_o_tipo_a_de_cada_cargo_e_os_gabaritos(tmp_path, site):
    totais = iades.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 2, "com_provas": 1, "provas": 2, "gabaritos": 1, "falhas": 1, "nao_concurso": 1, "rar": 1}
    ficha = json.loads((tmp_path / "iades" / "concursos" / "77.json").read_text())
    assert ficha["banca"] == "IADES" and ficha["slug"] == "77" and ficha["sigla"] == "PMVI"
    assert [(p["codigo"], p["tipo"], p["data"]) for p in ficha["provas"]] == [("202", "A", "2026-05-11"), ("203", "A", "2026-05-11")]
    assert all((tmp_path / "iades" / p["arquivo"]).read_bytes().startswith(b"%PDF") for p in ficha["provas"])
    assert ficha["fora"] == [{"url": "https://www.iades.com.br/inscricao/upload/77/cargo-301.rar", "motivo": "rar"}]
    assert [g["baixado"] for g in ficha["gabaritos"]] == [False, True]  # o preliminar deu 404
    assert not any(p.endswith((".rar", "discursiva.pdf", "justificativas.pdf", "padrao.zip", "edital.pdf")) for p in site)


def test_concurso_sem_prova_nao_baixa_o_gabarito(tmp_path, site):
    iades.coletar(tmp_path, avisar=lambda m: None)
    ficha = json.loads((tmp_path / "iades" / "concursos" / "79.json").read_text())
    assert ficha["provas"] == [] and not any("/79/" in p for p in site)


def test_vestibular_fica_de_fora_da_coleta(tmp_path, site):
    iades.coletar(tmp_path, avisar=lambda m: None)
    assert not (tmp_path / "iades" / "concursos" / "78.json").exists() and not any("/78/" in p for p in site)


def test_coleta_retoma_sem_baixar_de_novo(tmp_path, site):
    iades.coletar(tmp_path, avisar=lambda m: None)
    site.clear()
    iades.coletar(tmp_path, avisar=lambda m: None)
    assert [p for p in site if "/upload/" in p] == ["https://www.iades.com.br/inscricao/upload/77/preliminar.pdf"]  # só o que faltou


# Leitura da prova inventada


@pytest.fixture(scope="module")
def lida(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("iades")
    return iades.ler_prova(inventada.prova(pasta / "202 Analista de Nuvens - Tipo A.pdf"))


def test_le_as_12_questoes_em_ordem_com_5_alternativas(lida):
    assert [q["numero"] for q in lida["questoes"]] == list(range(1, 13))
    assert all(len(q["alternativas"]) == 5 for q in lida["questoes"])


@pytest.mark.parametrize("linha", ["QUESTÃO 1", "QUESTÃO 12 ____", "QUESTÃO 1 \ufffd\ufffd\ufffd", "QUESTÃO 26\x08\ufffd\ufffd",
                                   "Questão 3:", "QUESTÃO 50_ ____"])
def test_marcador_com_enfeite_depois_do_numero(linha):
    """O traço depois do número às vezes sai como caracteres sem nome ("\ufffd") ou de controle."""
    assert iades._MARCADOR.match(linha)


def test_marcador_nao_pega_frase():
    assert not iades._MARCADOR.match("Questão 3 da prova anterior")


def test_questao_no_alto_da_pagina_nao_some(lida):
    por_numero = {q["numero"]: q for q in lida["questoes"]}
    assert por_numero[4]["enunciado"].startswith("Uma nuvem despeja 40 litros")
    assert por_numero[10]["enunciado"].startswith("Uma nuvem despeja 100 litros")


def test_capa_marca_dagua_rodape_e_etiqueta_invisivel_ficam_de_fora(lida):
    tudo = json.dumps(lida["questoes"], ensure_ascii=False) + json.dumps(lida["textos"], ensure_ascii=False)
    for sobra in ("PROVA APLICADA", "Fulano", "TIPO", "Página", "instruções", "QUESTÃO", "____"):
        assert sobra not in tudo
    assert lida["questoes"][0]["enunciado"] == "De acordo com o texto, a informação número 1 sobre a biblioteca é"


def test_texto_vale_para_as_questoes_1_a_3_sem_os_numeros_da_margem(lida):
    assert [q["texto"] for q in lida["questoes"][:4]] == [1, 1, 1, 2]
    conteudo = lida["textos"][1][0]
    assert conteudo.startswith("A biblioteca de Vila Inventada abre às nove horas")
    assert "a estante principal, ao lado" in conteudo and " 5 " not in conteudo and " 10 " not in conteudo


def test_aviso_de_texto_no_alto_da_pagina_nao_e_cabecalho(lida):
    assert [q["texto"] for q in lida["questoes"][3:]] == [2, 2, 2, None, None, None, 3, 3, 3]
    assert lida["textos"][2][0] == inventada.TEXTOS_CURTOS[2]
    assert lida["textos"][3][0] == inventada.TEXTOS_CURTOS[3]


def test_secao_vem_do_titulo_com_questoes_de_n_a_m(lida):
    secoes = {q["numero"]: q["secao"] for q in lida["questoes"]}
    assert secoes[1] == secoes[6] == "CONHECIMENTOS BÁSICOS"
    assert secoes[7] == secoes[12] == "CONHECIMENTOS ESPECÍFICOS"
    assert "CONHECIMENTOS" not in lida["questoes"][6]["enunciado"]


def test_alternativas_curtas_numa_linha_e_letra_separada_do_texto(lida):
    assert lida["questoes"][6]["alternativas"] == ["0.", "1.", "2.", "3.", "4."]
    assert lida["questoes"][7]["alternativas"] == ["Azul.", "Verde.", "Amarela.", "Vermelha.", "Branca."]


def test_codigo_tipo_e_cargo_pelo_rodape(lida):
    assert (lida["codigo"], lida["tipo"], lida["cargo"]) == ("202", "A", "ANALISTA DE NUVENS")


# Gabarito


@pytest.fixture(scope="module")
def grupos(tmp_path_factory):
    return iades.ler_gabarito(inventada.gabarito(tmp_path_factory.mktemp("gabarito") / "gabarito.pdf"))


def _certo(deslocar=0, anuladas=(5,)):
    return {n: None if n in anuladas else "ABCDE"[("ABCDE".index(r) + deslocar) % 5] for n, r in inventada.gabarito_certo().items()}


def test_gabarito_por_codigo_e_tipo(grupos):
    assert [(g["codigo"], g["tipo"]) for g in grupos] == [("202", "A"), ("202", "B"), ("203", "A"), ("203", "B")]
    assert iades.respostas_do_cargo({"codigo": "202", "tipo": "A"}, grupos) == _certo()
    assert iades.respostas_do_cargo({"codigo": "202", "tipo": "B"}, grupos) == _certo(2)


def test_anulada_no_gabarito_fica_sem_resposta(grupos):
    assert iades.respostas_do_cargo({"codigo": "203", "tipo": "A"}, grupos)[5] is None


def test_sem_certeza_fica_sem_gabarito(grupos):
    """Código que não está no gabarito, ou prova sem tipo quando os tipos têm respostas diferentes."""
    assert iades.respostas_do_cargo({"codigo": "999", "tipo": "A"}, grupos) is None
    assert iades.respostas_do_cargo({"codigo": "202", "tipo": None}, grupos) is None
    so_a = [g for g in grupos if g["tipo"] == "A"]
    assert iades.respostas_do_cargo({"codigo": "202", "tipo": None}, so_a) == _certo()


@pytest.mark.parametrize(
    "linha, codigos, nome",
    [
        ("202 – ANALISTA DE NUVENS", [202], "ANALISTA DE NUVENS"),
        ("104 ANALISTA DE SISTEMAS – ÊNFASE EM NUVENS", [104], "ANALISTA DE SISTEMAS – ÊNFASE EM NUVENS"),
        ("101, 102, 103 e 104 – Nutricionista de Nuvens", [101, 102, 103, 104], "Nutricionista de Nuvens"),
        ("CÓDIGOS DE 101 A 103 – PERITO DE VENTOS", [101, 102, 103], "PERITO DE VENTOS"),
        ("Advogado das Marés (código 102)", [102], "Advogado das Marés"),
        ("Página 2", None, None),
        ("(Gabarito divulgado em 7/3/2026)", None, None),
        ("2 questões anuladas", None, None),
    ],
)
def test_cabecalho_do_cargo_no_gabarito(linha, codigos, nome):
    esperado = (codigos, nome) if codigos else None
    assert iades.cabecalho_do_cargo(linha) == esperado


@pytest.fixture(scope="module")
def variado(tmp_path_factory):
    return iades.ler_gabarito(inventada.gabarito_variado(tmp_path_factory.mktemp("variado") / "gabarito.pdf"))


def _letras(texto):
    return {n: letra for n, letra in enumerate(texto, 1)}


def test_gabarito_com_outros_jeitos_de_dizer_o_cargo(variado):
    assert iades.respostas_do_cargo({"codigo": "101", "tipo": "A"}, variado) == _letras("ABCDEABCDEAB")
    assert iades.respostas_do_cargo({"codigo": "101", "tipo": "B"}, variado) == _letras("BCDEABCDEABC")  # depois da quebra de página
    assert iades.respostas_do_cargo({"codigo": "225", "tipo": "A"}, variado) == _letras("CDEABCDEABCD")
    assert iades.respostas_do_cargo({"codigo": "302", "tipo": "U"}, variado) == _letras("DEABCDEABCDE")
    so_nome = {"codigo": None, "tipo": "U", "cargo": "EDUCAÇÃO FÍSICA DAS NUVENS"}
    assert iades.respostas_do_cargo(so_nome, variado) == _letras("EABCDEABCDEA")
    assert iades.respostas_do_cargo({"codigo": "401", "tipo": "B"}, variado) == _letras("BBCCDDEEAABB")
    assert iades.respostas_do_cargo({"codigo": "501", "tipo": "U"}, variado) == _letras("CCDDEEAABBCC")


def test_cada_codigo_fica_com_o_nome_do_seu_cargo(variado):
    gabaritos = [{"tipo": "definitivo", "data": "2026-06-01", "lido": variado}]
    assert iades.escolher_gabarito({"codigo": "302", "tipo": "U", "data": "2026-05-10"}, gabaritos)[2] == "Fiscal de Ventos"
    assert iades.escolher_gabarito({"codigo": "301", "tipo": "U", "data": "2026-05-10"}, gabaritos)[2] == "Analista de Ventos"


def test_parte_comum_a_todos_os_cargos_se_junta_a_do_cargo(tmp_path):
    grupos = iades.ler_gabarito(inventada.gabarito_em_duas_partes(tmp_path / "gabarito.pdf"))
    ventos = iades.respostas_do_cargo({"codigo": "101", "tipo": "B"}, grupos)
    assert sorted(ventos) == list(range(1, 13))
    assert [ventos[n] for n in (1, 7)] == ["ABCDE"[(1 + 1) % 5], "ABCDE"[(7 + 1 + 1) % 5]]
    mares = iades.respostas_do_cargo({"codigo": "102", "tipo": "A"}, grupos)
    assert [mares[n] for n in (1, 7)] == ["ABCDE"[1 % 5], "ABCDE"[(7 + 2) % 5]]


def test_parte_comum_sem_nome_junta_com_o_cargo_quando_a_numeracao_continua(tmp_path):
    grupos = iades.ler_gabarito(inventada.gabarito_com_basicos_sem_nome(tmp_path / "gabarito.pdf"))
    ventos = iades.respostas_do_cargo({"codigo": "101", "tipo": None}, grupos)
    assert sorted(ventos) == list(range(1, 13))
    assert [ventos[n] for n in (1, 6, 7, 12)] == ["ABCDE"[1 % 5], "ABCDE"[6 % 5], "ABCDE"[(7 + 1) % 5], "ABCDE"[(12 + 1) % 5]]
    mares = iades.respostas_do_cargo({"codigo": "102", "tipo": None}, grupos)
    assert [mares[n] for n in (1, 7)] == ["ABCDE"[1 % 5], "ABCDE"[(7 + 2) % 5]]


def test_gabarito_em_tabela_com_os_cabecalhos_no_fim_do_arquivo(tmp_path):
    """O arquivo guarda todos os números e letras antes dos cabeçalhos: a leitura usa a posição na
    página para saber de que tipo é cada tabela."""
    grupos = iades.ler_gabarito(inventada.gabarito_em_tabela(tmp_path / "gabarito.pdf"))
    por_tipo = {g["tipo"]: g for g in grupos}
    assert sorted(por_tipo) == ["A", "B"]
    assert all(g["codigo"] == "201" for g in grupos)
    # A tabela do tipo B foi escrita primeiro (k = 0); a do A, depois (k = 1).
    assert por_tipo["B"]["respostas"] == {1: "B", 2: "C", 3: "D", 4: None, 5: "A", 6: "B"}
    assert por_tipo["A"]["respostas"] == {1: "C", 2: "D", 3: "E", 4: None, 5: "B", 6: "C"}


def test_escolhe_o_definitivo_publicado_depois_da_prova(grupos):
    outro = [{**g, "respostas": {n: "A" for n in g["respostas"]}} for g in grupos]
    gabaritos = [
        {"tipo": "preliminar", "data": "2026-05-11", "lido": outro},
        {"tipo": "definitivo", "data": "2026-06-01", "lido": grupos},
        {"tipo": "definitivo", "data": "2025-01-10", "lido": outro},  # de outra aplicação, muito antes
    ]
    prova = {"codigo": "202", "tipo": "A", "data": "2026-05-10"}
    assert iades.escolher_gabarito(prova, gabaritos) == ("definitivo", _certo(), "ANALISTA DE NUVENS")
    assert iades.escolher_gabarito(prova, gabaritos[:1])[0] == "preliminar"
    assert iades.escolher_gabarito(prova, gabaritos[2:]) == (None, None, "")


# Ler e trazer para os dados


def montar(destino):
    """Pasta de fontes com um concurso da IADES já baixado: a prova do cargo 202 e o gabarito. Depois, lê."""
    fontes = destino / "fontes"
    pdfs = fontes / "iades" / "pdf" / "77" / "provas"
    pdfs.mkdir(parents=True)
    inventada.prova(pdfs / "202 Analista de Nuvens - Tipo A.pdf")
    inventada.gabarito(fontes / "iades" / "pdf" / "77" / "gabarito-definitivo.pdf")
    concurso = {
        "slug": "77", "titulo": "Prefeitura Municipal de Vila Inventada - PMVI", "sigla": "PMVI", "banca": "IADES",
        "tipo_processo": "Concurso Público", "orgao": "PREFEITURA MUNICIPAL DE VILA INVENTADA", "chamada": "Concurso público para a Prefeitura de Vila Inventada (PMVI)",
        "provas": [{"arquivo": "pdf/77/provas/202 Analista de Nuvens - Tipo A.pdf", "codigo": "202", "tipo": "A",
                    "data": "2026-05-11", "baixado": True}],
        "gabaritos": [{"tipo": "definitivo", "data": "2026-06-01", "arquivo": "pdf/77/gabarito-definitivo.pdf", "baixado": True}],
    }  # fmt: skip
    (fontes / "iades" / "concursos").mkdir()
    (fontes / "iades" / "concursos" / "77.json").write_text(json.dumps(concurso), encoding="utf8")
    return fontes


@pytest.fixture(scope="module")
def fontes(tmp_path_factory):
    fontes = montar(tmp_path_factory.mktemp("concurso"))
    assert iades.preparar(fontes, avisar=lambda m: None, processos=1)["com_gabarito"] == 1
    return fontes


def test_ler_de_novo_so_le_as_novas(fontes):
    assert iades.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


def test_processo_que_deixou_de_ser_concurso_perde_a_leitura(tmp_path):
    """Se a regra do que é concurso muda, a leitura antiga não pode chegar aos dados."""
    fontes = montar(tmp_path)
    iades.preparar(fontes, avisar=lambda m: None, processos=1)
    assert bancas.lidas(fontes, "iades")
    ficha = fontes / "iades" / "concursos" / "77.json"
    concurso = json.loads(ficha.read_text())
    ficha.write_text(json.dumps({**concurso, "chamada": "Processo seletivo para ingresso no Colégio Militar"}))
    iades.preparar(fontes, avisar=lambda m: None, processos=1)
    assert bancas.lidas(fontes, "iades") == []


def test_prova_entra_com_orgao_sigla_cargo_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "iades", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 12
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"]) == (
        "IADES", "Prefeitura Municipal de Vila Inventada", "Analista de Nuvens", 2026)  # fmt: skip
    assert prova["nome"] == "PMVI 2026 – Analista de Nuvens" and prova["gabarito"] == "definitivo"
    assert prova["externa"] == "iades:pdf/77/provas/202 Analista de Nuvens - Tipo A.pdf"
    certo = _certo()
    for numero in (1, 4, 5, 8, 12):
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == certo[numero]
        if numero == 5:
            assert q["situacao"] == "anulada"


def test_texto_associado_e_um_so_para_as_tres(con, pasta, fontes):
    bancas.trazer(con, pasta, fontes, "iades", modelo=modelo_inventado(con)[0])
    textos = set()
    for numero in (1, 2, 3):
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        textos.add(questoes.carregar(con, codigo)["texto"]["id"])
    assert len(textos) == 1


def test_comandos_aceitam_a_iades(tmp_path, fontes):
    for comando in (["programa.ler_provas", "iades", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "iades", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
    assert "1 prova" in saida.stdout
