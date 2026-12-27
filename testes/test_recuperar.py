"""Segunda passada no projeto anterior (PLANO-MAIS-QUESTOES.md, item 3), com um projeto de mentira."""

import fcntl
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

from programa.regras import anterior, arquivos, provas, questoes, recuperar
from programa.regras.erros import ErroDeUso
from programa.regras.texto import impressao
from testes import projeto_anterior

PROJETO = Path(__file__).resolve().parent.parent


@pytest.fixture
def antigo(tmp_path):
    return projeto_anterior.criar_para_recuperar(tmp_path / "plataforma-questoes")


@pytest.fixture
def trazido(con, pasta, antigo):
    """O projeto anterior já trazido, e a prova 22 tirada por você."""
    anterior.trazer(con, pasta, antigo)
    prova = con.execute("SELECT id FROM prova WHERE externa = 'anterior:22'").fetchone()[0]
    provas.excluir(con, prova)
    provas.apagar_de_vez(con, prova, provas.PALAVRA_APAGAR, provas.perdas(con, prova))
    return antigo


def questao_de(con, antiga):
    codigo = con.execute("SELECT codigo FROM questao WHERE externa = ?", (f"anterior:{antiga}",)).fetchone()
    return questoes.carregar(con, codigo[0]) if codigo else None


def _impressao(con, q):
    return con.execute("SELECT impressao FROM questao WHERE codigo = ?", (q["codigo"],)).fetchone()[0]


def _tamanho_do_png(pasta, nome):
    png = arquivos.caminho(pasta, nome).read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    return int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")


def test_texto_antigo_limpo():
    assert recuperar.limpo("[figura 1]\nO valor de \ufffd\ufffd e \uf06d\uf020 é 2.") == "O valor de […] e […] é 2."
    assert recuperar.limpo("Conta: \ufffd \ufffd \ufffd fim.") == "Conta: […] fim."


@pytest.mark.parametrize("frase, cita", [
    ("Conforme a figura acima, a lâmpada acende.", True),
    ("No circuito, a corrente é contínua.", True),
    ("Considere o esquema a seguir.", True),
    ("A figura de linguagem do verso é a metáfora.", False),
    ("O esquema de pirâmide é crime.", False),
])  # fmt: skip
def test_o_que_cita_uma_figura(frase, cita):
    assert bool(recuperar.CITA_FIGURA.search(frase)) is cita


# As que ficaram de fora


def test_as_que_ficaram_entram_com_o_recorte(con, pasta, trazido):
    r = recuperar.trazer_as_que_ficaram(con, pasta, trazido)
    assert r == {"questoes": 4, "provas_criadas": 1, "classificadas": 3, "na_fila": 1, "comentarios": 1,
                 "imagens": 5, "sem_recorte": 0, "de_provas_que_voce_tirou": 1}  # fmt: skip
    q = questao_de(con, 5001)
    assert q["enunciado"] == "[figura 1]\nO valor de […] é igual a 2."
    assert [i["descricao"] for i in q["imagens"]] == ["Recorte da prova original"]
    assert _tamanho_do_png(pasta, q["imagens"][0]["arquivo"]) == (504, 38)  # 242 x 18 pontos a 150 por polegada
    assert (q["tipo"], q["resposta"], q["situacao"]) == ("certo_errado", "E", "valida")
    assert _impressao(con, q) == impressao("certo_errado", q["enunciado"], [])


def test_alternativas_em_figura_e_questao_em_duas_partes(con, pasta, trazido):
    recuperar.trazer_as_que_ficaram(con, pasta, trazido)
    q = questao_de(con, 5002)
    assert q["enunciado"] == "[figura 1]\n[figura 2]\nQuantas lâmpadas há no desenho?"
    assert len(q["imagens"]) == 2
    assert [a["texto"] for a in q["alternativas"]] == ["[veja no recorte]", "[veja no recorte]", "três", "quatro", "cinco"]
    assert (q["resposta"], q["no"]) == ("B", None)  # matéria incerta: vai para a fila
    comentario = con.execute("SELECT texto FROM comentario WHERE questao = ?", (q["codigo"],)).fetchone()[0]
    assert comentario == "**Justificativa oficial da banca**\nGabarito mantido."


def test_anulada_sem_alternativas_lidas_ganha_as_cinco_do_recorte(con, pasta, trazido):
    recuperar.trazer_as_que_ficaram(con, pasta, trazido)
    q = questao_de(con, 5005)
    assert (q["resposta"], q["situacao"]) == (None, "anulada")
    assert [a["texto"] for a in q["alternativas"]] == ["[veja no recorte]"] * 5
    assert q["enunciado"] == "[figura 1]\nA soma […] vale"


def test_prova_que_so_tinha_questoes_estragadas_e_criada(con, pasta, trazido):
    assert con.execute("SELECT 1 FROM prova WHERE externa = 'anterior:21'").fetchone() is None
    recuperar.trazer_as_que_ficaram(con, pasta, trazido)
    prova = con.execute("SELECT * FROM prova WHERE externa = 'anterior:21'").fetchone()
    assert (prova["conferida"], prova["banca"]) == (0, "Cebraspe")
    ligacao = con.execute("SELECT qp.numero, pa.nome FROM questao_prova qp JOIN parte pa ON pa.id = qp.parte WHERE qp.prova = ?",
                          (prova["id"],)).fetchone()  # fmt: skip
    assert tuple(ligacao) == (1, "Conhecimentos específicos")


def test_questao_do_texto_usa_o_texto_que_ja_entrou(con, pasta, trazido):
    recuperar.trazer_as_que_ficaram(con, pasta, trazido)
    assert questao_de(con, 5003)["texto"]["id"] == questao_de(con, 4001)["texto"]["id"]
    assert questao_de(con, 5003)["enunciado"] == "[figura 1]\nA tensão vale […] V."


def test_prova_que_voce_tirou_continua_de_fora(con, pasta, trazido):
    recuperar.trazer_as_que_ficaram(con, pasta, trazido)
    assert questao_de(con, 5004) is None
    assert con.execute("SELECT 1 FROM prova WHERE externa = 'anterior:22'").fetchone() is None


def test_as_que_ficaram_nao_entram_duas_vezes(con, pasta, trazido):
    recuperar.trazer_as_que_ficaram(con, pasta, trazido)
    with pytest.raises(ErroDeUso, match="já foram trazidas"):
        recuperar.trazer_as_que_ficaram(con, pasta, trazido)


def test_sem_o_projeto_trazido_antes_recusa(con, pasta, antigo):
    with pytest.raises(ErroDeUso, match="ainda não foram trazidas"):
        recuperar.trazer_as_que_ficaram(con, pasta, antigo)
    with pytest.raises(ErroDeUso, match="ainda não foram trazidas"):
        recuperar.trazer_figuras_que_faltaram(con, pasta, antigo, processos=1)


# As figuras que faltaram


def test_figura_acima_da_questao_entra_antes_do_texto(con, pasta, trazido):
    r = recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    assert r == {"questoes": 2, "textos": 4, "imagens": 6, "passaram_para_o_texto": 1}
    q = questao_de(con, 4000)
    assert q["enunciado"] == "[figura 1]\nConforme a figura acima, a lâmpada acende."
    assert _impressao(con, q) == impressao("certo_errado", q["enunciado"], [])
    assert [i["descricao"] for i in q["imagens"]] == ["Figura recortada da prova original"]
    assert _tamanho_do_png(pasta, q["imagens"][0]["arquivo"]) == (408, 262)  # cerca de 196 x 126 pontos, com a folga


def test_figura_logo_abaixo_do_texto_vai_para_o_texto(con, pasta, trazido):
    """O projeto anterior marcou só a frase do texto; a figura ficou entre ele e a questão 4001."""
    recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    texto = questoes.carregar_texto(con, questao_de(con, 4001)["texto"]["id"])
    assert texto["conteudo"] == "Considere o esquema a seguir."  # a figura vem depois da frase
    assert len(texto["imagens"]) == 1
    assert _tamanho_do_png(pasta, texto["imagens"][0]["arquivo"]) == (408, 388)  # cerca de 196 x 186 pontos
    assert questao_de(con, 4001)["imagens"] == []


def test_figura_que_o_projeto_anterior_ja_recortou_nao_repete(con, pasta, trazido):
    recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    recortada = questao_de(con, 4005)
    assert [i["descricao"] for i in recortada["imagens"]] == ["Figura recortada da prova original"]
    texto = questoes.carregar_texto(con, recortada["texto"]["id"])
    assert recortada["imagens"][0]["arquivo"] not in [i["arquivo"] for i in texto["imagens"]]
    assert len(texto["imagens"]) == 1


def test_figura_dentro_da_questao_do_texto_e_da_questao(con, pasta, trazido):
    recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    q = questao_de(con, 4002)
    assert q["enunciado"] == "No circuito abaixo, a corrente é contínua."  # a figura vem depois: sem marca no alto
    assert len(q["imagens"]) == 1
    assert len(questoes.carregar_texto(con, q["texto"]["id"])["imagens"]) == 1


def test_figura_de_linguagem_nao_ganha_figura(con, pasta, trazido):
    recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    assert questao_de(con, 4004)["imagens"] == []


def test_figuras_uma_vez_so(con, pasta, trazido):
    recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    assert recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1) == {
        "questoes": 0, "textos": 0, "imagens": 0, "passaram_para_o_texto": 0}
    assert len(questao_de(con, 4000)["imagens"]) == 1


def test_figura_do_texto_presa_a_uma_questao_passa_para_o_texto(con, pasta, trazido):
    """O texto cita "a figura precedente"; o projeto anterior a deu só à questão 4007."""
    assert questao_de(con, 4007)["enunciado"] == "A lâmpada está acesa.\n[figura 1]"
    recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    presa = questao_de(con, 4007)
    assert (presa["enunciado"], presa["imagens"]) == ("A lâmpada está acesa.", [])
    assert _impressao(con, presa) == impressao("certo_errado", "A lâmpada está acesa.", [])
    texto = questoes.carregar_texto(con, presa["texto"]["id"])
    assert texto["conteudo"] == "[figura 1]\nConsiderando a figura precedente, julgue os itens."
    assert len(texto["imagens"]) == 1 and texto["questoes"] == 2


def test_figura_que_abre_a_regiao_do_texto_vem_antes_dele(con, pasta, trazido):
    recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    texto = questoes.carregar_texto(con, questao_de(con, 4010)["texto"]["id"])
    assert texto["conteudo"] == "[figura 1]\nCom base na figura precedente, julgue o item."
    assert len(texto["imagens"]) == 1


def test_figura_presa_a_questao_do_grupo_anterior_entra_no_texto(con, pasta, trazido):
    """A questão 4011 (de outro texto) continua com a figura dela; o texto 1100 ganha a figura no alto."""
    recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    outra = questao_de(con, 4011)
    assert outra["enunciado"] == "A obra terminou.\n[figura 1]" and len(outra["imagens"]) == 1
    texto = questoes.carregar_texto(con, questao_de(con, 4012)["texto"]["id"])
    assert texto["conteudo"] == "[figura 1]\nConsiderando a figura precedente, julgue o item."
    assert len(texto["imagens"]) == 1


def test_figura_na_continuacao_da_questao_e_dela(con, pasta, trazido):
    recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    dona = questao_de(con, 4008)
    assert len(dona["imagens"]) == 1 and dona["enunciado"] == "Os cartões somam 21.\n[figura 1]"
    assert questoes.carregar_texto(con, dona["texto"]["id"])["imagens"] == []


def test_questao_que_voce_mudou_fica_como_esta(con, pasta, trazido):
    codigo = questao_de(con, 4007)["codigo"]
    con.execute("UPDATE questao SET alterada_em = '2026-12-22T10:00:00' WHERE codigo = ?", (codigo,))
    recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    assert len(questao_de(con, 4007)["imagens"]) == 1
    assert questoes.carregar_texto(con, questao_de(con, 4007)["texto"]["id"])["imagens"] == []


# Segurança e comando


def test_o_projeto_anterior_nao_muda(con, pasta, trazido):
    antes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in trazido.rglob("*") if p.is_file()}
    recuperar.trazer_as_que_ficaram(con, pasta, trazido)
    recuperar.trazer_figuras_que_faltaram(con, pasta, trazido, processos=1)
    assert {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in trazido.rglob("*") if p.is_file()} == antes


def test_falha_no_meio_nao_deixa_nada(con, pasta, trazido, monkeypatch):
    antes = con.execute("SELECT count(*) FROM questao").fetchone()[0]
    original = recuperar.limpo
    vezes = []

    def quebra(texto):
        vezes.append(1)
        if len(vezes) == 3:
            raise RuntimeError("falha inventada no meio da gravação")
        return original(texto)

    monkeypatch.setattr(recuperar, "limpo", quebra)
    with pytest.raises(RuntimeError):
        recuperar.trazer_as_que_ficaram(con, pasta, trazido)
    assert con.execute("SELECT count(*) FROM questao").fetchone()[0] == antes
    assert con.execute("SELECT 1 FROM prova WHERE externa = 'anterior:21'").fetchone() is None


def _comando(antigo, pasta):
    return subprocess.run([sys.executable, "-m", "programa.recuperar_anterior", "--de", str(antigo), "--dados", str(pasta),
                           "--processos", "1"], cwd=PROJETO, capture_output=True, text=True, timeout=180)  # fmt: skip


def test_comando_recusa_com_o_programa_aberto(tmp_path, antigo):
    pasta = tmp_path / "dados"
    pasta.mkdir()
    with open(pasta / "programa.trava", "a+") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        saida = _comando(antigo, pasta)
    assert saida.returncode == 1 and "O programa está aberto" in saida.stderr


def test_comando_traz_e_conta(tmp_path, antigo):
    pasta = tmp_path / "dados"
    trazer = subprocess.run([sys.executable, "-m", "programa.trazer_anterior", "--de", str(antigo), "--dados", str(pasta)],
                            cwd=PROJETO, capture_output=True, text=True, timeout=120)  # fmt: skip
    assert trazer.returncode == 0, trazer.stderr
    saida = _comando(antigo, pasta)
    assert saida.returncode == 0, saida.stderr
    assert "5 questões que tinham ficado de fora entraram" in saida.stdout
    assert "Figuras que faltavam: 6 imagens em 2 questões e 4 textos." in saida.stdout
    assert "passaram para o texto: 1 figura." in saida.stdout
