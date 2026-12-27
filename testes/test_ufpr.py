"""NC-UFPR: coleta, leitura das provas (com o gabarito marcado nelas) e entrada nos dados.

Nada aqui usa a rede nem prova de verdade: páginas e prova são inventadas (testes/prova_ufpr_em_pdf.py).
Critérios de importar.md cobertos, na importação em lote do NC-UFPR: 3, 4, 5, 9 e 11.
"""

import json
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

from programa.fontes import rede, ufpr
from programa.regras import bancas, questoes
from testes import prova_ufpr_em_pdf as inventada
from testes.test_bancas import modelo_inventado

PROJETO = Path(__file__).resolve().parent.parent
precisa_da_fonte = pytest.mark.skipif(not inventada.disponivel(), reason="sem a fonte DejaVu no sistema")

ANO = """<a href="Concurso?concurso=REVALIDA2019">Revalidação</a>
<a href="Concurso?concurso=PMVI2026"><img src="x.png"></a><figcaption><font size="3px">Prefeitura de Vila Inventada<br>Edital 07/2026</font></figcaption>
<a href="Concurso?concurso=COREMU2026"><img src="y.png"></a><figcaption><font size="3px">Residência Multiprofissional<br>Edital 9/2026</font></figcaption>
<a href="Concurso?concurso=PMVI2026#cat-1">de novo</a>"""

CONCURSO = """<a href="https://servicos.nc.ufpr.br/documentos/pmvi2026/provas/provisorio/pmvi2026_provas_provisorio.html">Provas e gabaritos provisórios (Clique aqui)</a>
<a href="/documentos/pmvi2026/provas/definitivo/pmvi2026_provas_definitivo.html">Provas e gabaritos definitivos (Clique aqui)</a>
<a href="https://servicos.nc.ufpr.br/documentos/pmvi2026/resultado/definitivo/index.html">Resultado</a>
<a href="https://servicos.nc.ufpr.br/PortalNC/PublicacaoDocumento?pub=1">Edital</a>
<a href="https://outro.site.br/documentos/provas.html">Outro site</a>"""

LISTA = """<h4>Prefeitura de Vila Inventada - Edital 07/2026</h4><h4>Provas e Gabaritos Definitivos</h4>
<table><thead><tr><th>Edital</th><th>Cargo</th><th>Download</th></tr></thead><tbody>
<tr><td>07/2026</td><td>Analista de Nuvens</td><td><a href="301.pdf"><i></i></a></td></tr>
<tr><td>07/2026</td><td>Agente de Chuva - Bairro Norte</td><td><a href="https://servicos.nc.ufpr.br/documentos/pmvi2026/provas/definitivo/103.pdf"></a></td></tr>
<tr><td>07/2026</td><td>Agente de Chuva - Bairro Sul</td><td><a href="https://servicos.nc.ufpr.br/documentos/pmvi2026/provas/definitivo/103.pdf"></a></td></tr>
<tr><td>07/2026</td><td>Soldado das Nuvens - Variação A</td><td><a href="/documentos/pmvi2026/provas/definitivo/601.pdf"></a></td></tr>
<tr><td>07/2026</td><td>Soldado das Nuvens - Variação B</td><td><a href="/documentos/pmvi2026/provas/definitivo/602.pdf"></a></td></tr>
</tbody></table>"""

DEFINITIVA = "https://servicos.nc.ufpr.br/documentos/pmvi2026/provas/definitivo/pmvi2026_provas_definitivo.html"


# Páginas do portal


def test_concursos_do_ano_sem_a_revalidacao_do_menu():
    assert ufpr.ler_ano(ANO) == [("PMVI2026", "Prefeitura de Vila Inventada Edital 07/2026"),
                                 ("COREMU2026", "Residência Multiprofissional Edital 9/2026")]  # fmt: skip


def test_so_a_lista_definitiva_de_provas():
    assert ufpr.ler_concurso(CONCURSO, ufpr.CONCURSO.format("PMVI2026")) == [DEFINITIVA]


def test_lista_de_provas_com_os_cargos_de_cada_pdf():
    titulo, provas = ufpr.ler_lista_de_provas(LISTA, DEFINITIVA)
    assert titulo == "Prefeitura de Vila Inventada - Edital 07/2026"
    base = "https://servicos.nc.ufpr.br/documentos/pmvi2026/provas/definitivo/"
    assert provas == [
        {"url": base + "301.pdf", "cargos": ["Analista de Nuvens"]},
        {"url": base + "103.pdf", "cargos": ["Agente de Chuva - Bairro Norte", "Agente de Chuva - Bairro Sul"]},
        {"url": base + "601.pdf", "cargos": ["Soldado das Nuvens - Variação A"]},
        {"url": base + "602.pdf", "cargos": ["Soldado das Nuvens - Variação B"]},
    ]


@pytest.mark.parametrize(
    "codigo, legenda, concurso",
    [("PMVI2026", "Prefeitura de Vila Inventada", True), ("COREMU2026", "Residência Multiprofissional", False),
     ("CADETEPMVI2026", "Cadete da Polícia Inventada", False), ("REVALIDA2019", "Revalidação de diplomas", False),
     ("PROGEPE2026", "Concurso Público - Carreira Técnico-Administrativa", True),
     ("FAS2026", "Fundação Inventada - 2026 - CONSELHEIRO (A) TUTELAR", False)],
)  # fmt: skip
def test_o_que_e_concurso(codigo, legenda, concurso):
    assert ufpr.e_concurso({"codigo": codigo, "legenda": legenda, "titulos": []}) is concurso


def test_nome_proprio_do_orgao():
    assert ufpr.nome_proprio("PREFEITURA MUNICIPAL DE VILA INVENTADA") == "Prefeitura Municipal de Vila Inventada"
    assert ufpr.nome_proprio("PRÓ-REITORIA DE GESTÃO DE PESSOAS") == "Pró-Reitoria de Gestão de Pessoas"
    assert ufpr.nome_proprio("Educador infantil") == "Educador infantil"
    assert ufpr.titulo_e_sigla("UNIVERSIDADE FEDERAL DO PARANÁ") == ("Universidade Federal do Paraná - UFPR", "UFPR")


# Coleta, com o portal inventado


@pytest.fixture
def portal(monkeypatch):
    pedidos = []

    def baixar(endereco, **_):
        pedidos.append(endereco)
        if "ConcursosAndamento?ano=2026" in endereco:
            return ANO.encode()
        if "ConcursosAndamento" in endereco:
            return b"<html></html>"
        if endereco.endswith("concurso=PMVI2026"):
            return CONCURSO.encode()
        if endereco == DEFINITIVA:
            return LISTA.encode()
        if endereco.endswith("103.pdf"):
            raise urllib.error.HTTPError(endereco, 404, "sumiu", {}, None)
        if endereco.endswith(".pdf"):
            return b"%PDF-1.4 prova inventada"
        raise AssertionError(f"pedido inesperado: {endereco}")

    monkeypatch.setattr(rede, "baixar", baixar)
    monkeypatch.setattr(ufpr, "date", type("Hoje", (), {"today": staticmethod(lambda: type("D", (), {"year": 2026})())}))
    return pedidos


def test_coleta_baixa_as_provas_definitivas_e_so_a_variacao_a(tmp_path, portal):
    totais = ufpr.coletar(tmp_path, avisar=lambda m: None)
    assert totais == {"concursos": 1, "com_provas": 1, "provas": 3, "falhas": 1, "nao_concurso": 1, "so_provisorio": 0}
    ficha = json.loads((tmp_path / "ufpr" / "concursos" / "PMVI2026.json").read_text())
    assert ficha["banca"] == "NC-UFPR" and ficha["titulos"] == ["Prefeitura de Vila Inventada - Edital 07/2026"]
    assert [(p["arquivo"], p["baixado"]) for p in ficha["provas"]] == [
        ("pdf/PMVI2026/301.pdf", True), ("pdf/PMVI2026/103.pdf", False), ("pdf/PMVI2026/601.pdf", True)]  # fmt: skip
    assert (tmp_path / "ufpr" / "pdf" / "PMVI2026" / "301.pdf").read_bytes().startswith(b"%PDF")
    assert not any("provisorio" in p or p.endswith("602.pdf") or "COREMU2026" in p and "Concurso?" not in p for p in portal)
    assert not (tmp_path / "ufpr" / "concursos" / "COREMU2026.json").exists()


def test_coleta_retoma_sem_baixar_de_novo(tmp_path, portal):
    ufpr.coletar(tmp_path, avisar=lambda m: None)
    portal.clear()
    ufpr.coletar(tmp_path, avisar=lambda m: None)
    assert [p for p in portal if p.endswith(".pdf")] == [DEFINITIVA.rsplit("/", 1)[0] + "/103.pdf"]  # só o que faltou


# Leitura da prova inventada


@pytest.fixture(scope="module")
def lida(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    pasta = tmp_path_factory.mktemp("ufpr")
    return ufpr.ler_prova(inventada.prova(pasta / "301.pdf"), recortar=lambda doc, figura: f"figura-{round(figura.x0)}")


def _questao(lida, numero):
    return next(q for q in lida["questoes"] if q["numero"] == numero)


@precisa_da_fonte
def test_le_as_10_questoes_em_ordem_com_5_alternativas(lida):
    assert [q["numero"] for q in lida["questoes"]] == list(range(1, 11))
    assert all(len(q["alternativas"]) == 5 for q in lida["questoes"])
    assert _questao(lida, 1)["alternativas"] == ["atrasa.", "adianta.", "parou.", "é novo.", "fica no coreto."]


@precisa_da_fonte
def test_capa_e_grade_de_respostas_ficam_de_fora(lida):
    tudo = json.dumps(lida["questoes"], ensure_ascii=False) + json.dumps(lida["textos"], ensure_ascii=False)
    assert "recusar-se" not in tudo and "RESPOSTAS" not in tudo and "INSTRUÇÕES" not in tudo and "3/5" not in tudo


@precisa_da_fonte
def test_gabarito_vem_das_marcas_e_das_anuladas(lida):
    """A alternativa com "►" é a certa; "*" no número ou a nota "* Questão anulada" anulam a questão."""
    assert lida["respostas"] == inventada.respostas_certas()
    assert not any("►" in a for q in lida["questoes"] for a in q["alternativas"])


@precisa_da_fonte
def test_afirmativas_numeradas_em_negrito_nao_viram_questao(lida):
    q3, q4 = _questao(lida, 3), _questao(lida, 4)
    assert "4. **Os moradores acertam o relógio." in q3["enunciado"]
    assert q4["enunciado"].startswith("**Se todas as nuvens") and q4["secao"] == "RACIOCÍNIO LÓGICO"


@precisa_da_fonte
def test_secoes_maiores_ou_centradas_e_titulo_do_texto_nao_e_secao(lida):
    assert [_questao(lida, n)["secao"] for n in (1, 3, 4, 7, 8, 10)] == [
        "LÍNGUA PORTUGUESA", "LÍNGUA PORTUGUESA", "RACIOCÍNIO LÓGICO", "RACIOCÍNIO LÓGICO",
        "CONHECIMENTOS ESPECÍFICOS", "CONHECIMENTOS ESPECÍFICOS"]  # fmt: skip
    texto = lida["textos"][_questao(lida, 1)["texto"]][0]
    assert texto.startswith("**A CIDADE INVENTADA**\nVila Inventada tem uma praça redonda")


@precisa_da_fonte
def test_texto_vale_para_as_questoes_do_aviso(lida):
    """'...referência para as questões 01 a 03' e '...para a questão 07'."""
    primeiro = _questao(lida, 1)["texto"]
    assert [_questao(lida, n)["texto"] for n in (1, 2, 3)] == [primeiro] * 3
    assert _questao(lida, 4)["texto"] is None and _questao(lida, 8)["texto"] is None
    setimo = _questao(lida, 7)["texto"]
    assert setimo not in (None, primeiro) and lida["textos"][setimo][0].startswith("O farol do porto inventado")
    assert "referência" not in json.dumps(lida["textos"], ensure_ascii=False)


@precisa_da_fonte
def test_figura_ao_lado_do_enunciado_e_alternativas_que_sao_figura(lida):
    q5 = _questao(lida, 5)
    assert q5["enunciado"] == "**Considere a seguinte sequência:**\n[figura 1]\n**A próxima figura da sequência é:**"
    assert q5["imagens"] == ["figura-300"]
    assert q5["alternativas"] == ["[figura 1]"] * 5
    assert [q5["imagens_alternativas"][letra] for letra in "ABCDE"] == [
        [f"figura-{round(inventada.ESQUERDA + 19 + k * 104 + 15)}"] for k in range(5)]  # fmt: skip


@precisa_da_fonte
def test_capa_com_letras_espacadas(lida):
    assert lida["capa"] == {"orgao": "PREFEITURA MUNICIPAL DE VILA INVENTADA", "codigo": "301", "cargo": "Analista de Nuvens",
                            "data": "2026-05-10", "ano": 2026}  # fmt: skip


# Ler e trazer para os dados


def montar(destino):
    """Pasta de fontes com um concurso do NC-UFPR já baixado. Depois, lê."""
    fontes = destino / "fontes"
    pdfs = fontes / "ufpr" / "pdf" / "PMVI2026"
    pdfs.mkdir(parents=True)
    inventada.prova(pdfs / "301.pdf")
    concurso = {"slug": "PMVI2026", "codigo": "PMVI2026", "legenda": "Prefeitura de Vila Inventada", "banca": "NC-UFPR",
                "titulos": ["Prefeitura de Vila Inventada - Edital 07/2026"],
                "provas": [{"arquivo": "pdf/PMVI2026/301.pdf", "cargos": ["Analista de Nuvens"], "baixado": True}]}  # fmt: skip
    (fontes / "ufpr" / "concursos").mkdir()
    (fontes / "ufpr" / "concursos" / "PMVI2026.json").write_text(json.dumps(concurso), encoding="utf8")
    return fontes


@pytest.fixture(scope="module")
def fontes(tmp_path_factory):
    if not inventada.disponivel():
        pytest.skip("sem a fonte DejaVu no sistema")
    fontes = montar(tmp_path_factory.mktemp("concurso"))
    assert ufpr.preparar(fontes, avisar=lambda m: None, processos=1)["com_gabarito"] == 1
    return fontes


@precisa_da_fonte
def test_ler_de_novo_so_le_as_novas(fontes):
    assert ufpr.preparar(fontes, avisar=lambda m: None, processos=1)["provas"] == 0


@precisa_da_fonte
def test_concurso_que_deixou_de_valer_perde_a_leitura(tmp_path):
    fontes = montar(tmp_path)
    ufpr.preparar(fontes, avisar=lambda m: None, processos=1)
    assert bancas.lidas(fontes, "ufpr")
    ficha = fontes / "ufpr" / "concursos" / "PMVI2026.json"
    ficha.write_text(json.dumps({**json.loads(ficha.read_text()), "legenda": "Residência em Nuvens"}))
    ufpr.preparar(fontes, avisar=lambda m: None, processos=1)
    assert bancas.lidas(fontes, "ufpr") == []


@precisa_da_fonte
def test_prova_entra_com_orgao_cargo_ano_e_respostas(con, pasta, fontes):
    modelo, _, _ = modelo_inventado(con)
    resumo, _ = bancas.trazer(con, pasta, fontes, "ufpr", modelo=modelo)
    assert resumo["provas"] == 1 and resumo["questoes"] == 10
    prova = con.execute("SELECT * FROM prova").fetchone()
    assert (prova["banca"], prova["orgao"], prova["cargo"], prova["ano"]) == (
        "NC-UFPR", "Prefeitura Municipal de Vila Inventada", "Analista de Nuvens", 2026)  # fmt: skip
    assert prova["nome"] == "Prefeitura Municipal de Vila Inventada 2026 – Analista de Nuvens"
    assert prova["externa"] == "ufpr:pdf/PMVI2026/301.pdf"
    certas = inventada.respostas_certas()
    for numero in (1, 2, 5, 9, 10):
        codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = ?", (numero,)).fetchone()[0]
        q = questoes.carregar(con, codigo)
        assert q["resposta"] == certas[numero]
        assert (q["situacao"] == "anulada") is (certas[numero] is None)


@precisa_da_fonte
def test_comandos_aceitam_o_nc_ufpr(tmp_path, fontes):
    for comando in (["programa.ler_provas", "ufpr", "--pasta", str(fontes), "--processos", "1"],
                    ["programa.trazer_provas", "ufpr", "--dados", str(tmp_path / "dados"), "--fontes", str(fontes)]):  # fmt: skip
        saida = subprocess.run([sys.executable, "-m", *comando], cwd=PROJETO, capture_output=True, text=True, timeout=120)
        assert saida.returncode == 0, saida.stderr
    assert "1 prova" in saida.stdout


def test_resposta_alterada_com_dois_asteriscos_nao_e_anulada(lida):
    """"**04 - ..." marca a questão cuja resposta mudou depois do gabarito preliminar: ela vale, com a
    letra marcada, e a nota do fim da página não entra em questão nenhuma."""
    questao = {q["numero"]: q for q in lida["questoes"]}[4]
    sem_negrito = questao["enunciado"].replace("**", "")
    assert sem_negrito.startswith("Se todas as nuvens")
    assert "*" not in sem_negrito
    assert lida["respostas"][4] == "A"
    assert not any("resposta alterada" in json.dumps(q, ensure_ascii=False) for q in lida["questoes"])
