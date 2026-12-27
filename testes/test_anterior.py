"""Trazer as questões do projeto anterior (dúvida 9, PLANO-PROJETO-ANTERIOR.md)."""

import fcntl
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

from programa.regras import anterior, arquivos, classificacao, provas, questoes
from programa.regras.erros import ErroDeUso
from testes import fabrica, projeto_anterior

PROJETO = Path(__file__).resolve().parent.parent


@pytest.fixture
def antigo(tmp_path):
    return projeto_anterior.criar(tmp_path / "plataforma-questoes")


@pytest.fixture
def trazido(con, pasta, antigo):
    return anterior.trazer(con, pasta, antigo)


def questao_de(con, antiga):
    codigo = con.execute("SELECT codigo FROM questao WHERE externa = ?", (f"anterior:{antiga}",)).fetchone()
    return questoes.carregar(con, codigo[0]) if codigo else None


def prova_de(con, antiga):
    return con.execute("SELECT * FROM prova WHERE externa = ?", (f"anterior:{antiga}",)).fetchone()


# Texto


@pytest.mark.parametrize("html,texto", [
    ("<p>Primeira linha.</p><p>Segunda   linha.</p>", "Primeira linha.\nSegunda linha."),
    ("<p>x<sup>2</sup> + 10<sup>−3</sup> e o 1<sup>o</sup> lugar, n<sup>o</sup> 5</p>", "x² + 10⁻³ e o 1º lugar, nº 5"),
    ("<p>e<sup>x/2</sup></p>", "e^(x/2)"),
    ('<p class="aviso"><b> Atenção: mudou. </b></p><p>Texto.</p>', "**Atenção: mudou.**\nTexto."),
    ("<p>Antes</p>[[fig0]]<p>Depois &amp; mais &lt;nada&gt;</p>", "Antes\n[figura 1]\nDepois & mais <nada>"),
    ("<p>Lacuna: ______ e 2*3*4.</p>", "Lacuna: ______ e 2*3*4."),
    ("", ""),
])  # fmt: skip
def test_texto_de_html(html, texto):
    assert anterior.texto_de_html(html) == texto


def test_dados_da_prova_juntam_sigla_ano_cargo_e_parte():
    p = {"sigla": "PVI", "orgao": "Prefeitura de Vila Inventada", "ano": 2025, "cargo": "Analista de Nuvens",
         "parte": "basicos", "banca": "Cebraspe", "nivel": "Superior"}  # fmt: skip
    dados = anterior.dados_da_prova(p)
    assert dados["nome"] == "PVI 2025 – Analista de Nuvens – Conhecimentos básicos"
    assert (dados["orgao"], dados["escolaridade"]) == ("Prefeitura de Vila Inventada", "Superior")
    assert anterior.dados_da_prova({**p, "sigla": "", "parte": "outra"})["nome"] == "Prefeitura de Vila Inventada 2025 – Analista de Nuvens"


# O que entra


def test_resumo_do_que_entrou(trazido):
    assert trazido == {
        "provas": 2, "provas_vazias": 1, "questoes": 6, "reaproveitadas": 0, "classificadas": 4, "na_fila": 2,
        "comentarios": 1, "imagens": 1, "sem_imagem": 1, "ficam_para_a_etapa_3": 1,
    }  # fmt: skip


def test_provas_marcadas_sem_conferencia(con, trazido):
    basicos, especificos = prova_de(con, 10), prova_de(con, 11)
    assert (basicos["conferida"], basicos["gabarito"], basicos["banca"], basicos["ano"]) == (0, "definitivo", "Cebraspe", 2025)
    assert basicos["nome"] == "PVI 2025 – Analista de Nuvens – Conhecimentos básicos"
    assert especificos["gabarito"] == "preliminar"
    assert [p["nome"] for p in provas.partes(con, basicos["id"])] == ["Conhecimentos básicos"]
    # A prova cuja única questão ficou sem imagem não entra.
    assert prova_de(con, 12) is None


def test_questoes_com_texto_associado_imagem_e_anulada(con, pasta, trazido):
    um, dois = questao_de(con, 1001), questao_de(con, 1002)
    assert (um["tipo"], um["resposta"], um["situacao"]) == ("certo_errado", "C", "valida")
    assert (dois["resposta"], dois["situacao"]) == (None, "anulada")
    # Um só texto associado para as quatro, com a figura recortada do PDF.
    textos = {questao_de(con, n)["texto"]["id"] for n in (1001, 1002, 1003, 1004)}
    assert len(textos) == 1
    texto = questoes.carregar_texto(con, textos.pop())
    assert texto["questoes"] == 4
    assert texto["conteudo"] == "A torre do relógio de Vila Inventada tem 3² degraus & uma bandeira.\n[figura 1]\nFonte: inventada."
    imagem = arquivos.caminho(pasta, texto["imagens"][0]["arquivo"])
    assert imagem.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    # Mesma figura no enunciado da questão 2001: o recorte é guardado uma vez só.
    figura = questao_de(con, 2001)
    assert figura["enunciado"] == "[figura 1]\nConforme a figura, a cor do quadrado é"
    assert figura["imagens"][0]["arquivo"] == texto["imagens"][0]["arquivo"]
    assert [a["texto"] for a in figura["alternativas"]] == ["azul.", "verde.", "amarela.", "vermelha.", "branca."]


def test_recorte_pega_o_quadrado_do_pdf(con, pasta, trazido):
    """O quadrado ocupa o meio do recorte, e a borda é página em branco."""
    nome = questao_de(con, 2001)["imagens"][0]["arquivo"]
    png = arquivos.caminho(pasta, nome).read_bytes()
    largura, altura = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
    assert (largura, altura) == (250, 250)  # 120 pontos a 150 por polegada


def test_questao_em_duas_provas_e_uma_so(con, trazido):
    codigo = questao_de(con, 1004)["codigo"]
    ligacoes = con.execute(
        "SELECT p.externa, qp.numero, pa.nome FROM questao_prova qp JOIN prova p ON p.id = qp.prova"
        " LEFT JOIN parte pa ON pa.id = qp.parte WHERE qp.questao = ? ORDER BY p.externa", (codigo,)
    ).fetchall()  # fmt: skip
    assert [tuple(r) for r in ligacoes] == [
        ("anterior:10", 4, "Conhecimentos básicos"), ("anterior:11", 9, "Conhecimentos específicos")]


def test_classificacao_segura_entra_e_a_incerta_vai_para_a_fila(con, trazido):
    caminho = lambda n: con.execute(  # noqa: E731
        "SELECT m.nome, a.nome FROM questao q JOIN no a ON a.id = q.no LEFT JOIN no m ON m.id = a.pai WHERE q.externa = ?",
        (f"anterior:{n}",)).fetchone()  # fmt: skip
    assert tuple(caminho(1001)) == ("Língua Portuguesa", "Interpretação de textos")
    assert tuple(caminho(1004)) == ("Administração de Vila", "Prazos")
    assert questao_de(con, 1003)["no"] is None  # confiança 0,3
    assert questao_de(con, 2002)["no"] is None  # "Não classificada"
    assert not con.execute("SELECT 1 FROM no WHERE nome = 'Não classificada'").fetchone()
    na_fila = {q["codigo"] for q in classificacao.fila(con, limite=50)["questoes"]}
    assert {questao_de(con, n)["codigo"] for n in (1003, 2002)} == na_fila


def test_justificativa_da_banca_vira_comentario(con, trazido):
    texto = con.execute("SELECT texto FROM comentario WHERE questao = ?", (questao_de(con, 2001)["codigo"],)).fetchone()[0]
    assert texto == "**Justificativa oficial da banca**\n**A banca mudou o gabarito de B para A depois dos recursos.**\nO quadrado é azul."


def test_ficam_de_fora_a_estragada_e_a_sem_imagem(con, trazido):
    assert questao_de(con, 1005) is None  # fórmula perdida: etapa 3
    assert questao_de(con, 3001) is None  # o PDF não existe


# Segurança


def test_o_projeto_anterior_nao_muda(con, pasta, antigo):
    antes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in antigo.rglob("*") if p.is_file()}
    anterior.trazer(con, pasta, antigo)
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in antigo.rglob("*") if p.is_file()} == antes


def test_nao_traz_duas_vezes(con, pasta, antigo, trazido):
    with pytest.raises(ErroDeUso, match="já foram trazidas"):
        anterior.trazer(con, pasta, antigo)


def test_falha_no_meio_nao_deixa_nada(con, pasta, antigo, monkeypatch):
    original = anterior.texto_de_html
    vezes = []

    def quebra(valor):
        vezes.append(1)
        if len(vezes) == 6:
            raise RuntimeError("falha inventada no meio da gravação")
        return original(valor)

    monkeypatch.setattr(anterior, "texto_de_html", quebra)
    with pytest.raises(RuntimeError):
        anterior.trazer(con, pasta, antigo)
    for tabela in ("prova", "questao", "no", "texto_associado", "parte", "comentario"):
        assert con.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0] == 0, tabela
    monkeypatch.undo()
    assert anterior.trazer(con, pasta, antigo)["questoes"] == 6


def test_questao_que_ja_existe_e_ligada_a_prova_trazida(con, pasta, antigo):
    alternativas = [{"texto": t} for t in ("1 dia.", "2 dias.", "3 dias.", "4 dias.")]
    igual = fabrica.questao(1, enunciado="Qual é o prazo inventado?", alternativas=alternativas, resposta="D")
    _, codigos = fabrica.prova(con, lista=[igual])
    r = anterior.trazer(con, pasta, antigo)
    assert r["reaproveitadas"] == 1 and questao_de(con, 2002) is None
    provas_da_questao = con.execute("SELECT count(*) FROM questao_prova WHERE questao = ?", (codigos[0],)).fetchone()[0]
    assert provas_da_questao == 2


def test_mesmo_item_com_outro_texto_e_outra_questao(con, pasta, antigo):
    """"O relógio não tem ponteiros." sobre o texto da torre não é o mesmo item solto, sem texto."""
    solto = fabrica.questao(1, "certo_errado", enunciado="O relógio não tem ponteiros.", resposta="E")
    fabrica.prova(con, lista=[solto])
    r = anterior.trazer(con, pasta, antigo)
    assert r["reaproveitadas"] == 0 and questao_de(con, 1004)["texto"]


def test_comando_recusa_com_o_programa_aberto(tmp_path, antigo):
    pasta = tmp_path / "dados"
    pasta.mkdir()
    with open(pasta / "programa.trava", "a+") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        saida = subprocess.run([sys.executable, "-m", "programa.trazer_anterior", "--de", str(antigo), "--dados", str(pasta)],
                               cwd=PROJETO, capture_output=True, text=True, timeout=60)  # fmt: skip
    assert saida.returncode == 1 and "O programa está aberto" in saida.stderr


def test_comando_traz_e_conta(tmp_path, antigo):
    pasta = tmp_path / "dados"
    saida = subprocess.run([sys.executable, "-m", "programa.trazer_anterior", "--de", str(antigo), "--dados", str(pasta)],
                           cwd=PROJETO, capture_output=True, text=True, timeout=120)  # fmt: skip
    assert saida.returncode == 0, saida.stderr
    assert "2 provas, 6 questões novas" in saida.stdout
    assert "1 questão para a etapa 3" in saida.stdout


# Telas


def test_telas_mostram_que_veio_sem_conferencia(tela, no_ar, antigo):
    with no_ar.banco() as con:
        anterior.trazer(con, no_ar.pasta, antigo)
        prova = prova_de(con, 10)["id"]
        codigo = questao_de(con, 1001)["codigo"]
        conferida, _ = fabrica.prova(con, 1, nome="Prova digitada e conferida")
    tela.ir("provas")
    linha = tela.get_by_role("row").filter(has_text="Conhecimentos básicos")
    linha.get_by_text("Sem conferência").wait_for()
    assert tela.get_by_role("row").filter(has_text="Prova digitada e conferida").get_by_text("Sem conferência").count() == 0
    tela.ir(f"provas/{prova}")
    tela.locator("[data-sem-conferencia]").get_by_text("Trazida do projeto anterior").wait_for()
    tela.ir(f"provas/{conferida}")
    tela.get_by_role("heading", name="Prova digitada e conferida").wait_for()
    assert tela.locator("[data-sem-conferencia]").count() == 0
    tela.ir(f"questao/{codigo}?prova={prova}")
    tela.get_by_role("heading", name="Questão 1", exact=True).wait_for()
    tela.get_by_text("Trazida do projeto anterior, sem conferência.").wait_for()
    tela.get_by_role("img", name="Figura recortada da prova original").wait_for()


def test_materias_e_assuntos_em_ordem_alfabetica(con, trazido):
    raizes = [r[0] for r in con.execute("SELECT nome FROM no WHERE pai IS NULL ORDER BY ordem")]
    assert raizes == ["Administração de Vila", "Língua Portuguesa"]
