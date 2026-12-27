"""Levar para as provas que já estão nos dados o que o leitor novo acertou. Provas inventadas."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from programa.regras import atualizar_textos, bancas, classificador
from programa.regras.banco import gravacao

ESTOQUE = "A fábrica de Vila Inventada tem 30 pipas e 12 bandeiras."


def _lida(**mudar):
    questoes = [{"numero": n, "marcada": None, "secao": "CONHECIMENTOS ESPECÍFICOS", "texto": None, "imagens": [], "imagens_alternativas": {},
                 "enunciado": f"Sobre a pipa número {n}, é correto dizer que voa",
                 "alternativas": [f"{letra} {n} vezes por dia de vento" for letra in ("uma mais", "duas mais", "três mais", "quatro mais", "cinco mais")]}
                for n in range(1, 11)]  # fmt: skip
    for n, campos in mudar.pop("questoes", {}).items():
        questoes[n - 1].update(campos)
    respostas = {str(n): "ABCDE"[n % 5] for n in range(1, 11)} | mudar.pop("respostas", {})
    return {
        "versao": 1, "banca": "FCC", "externa": "fcc:pipas1", "arquivo": "Pipeiro/prova.pdf", "slug": "vila-2015", "concurso": "Prefeitura de Vila Inventada",
        "sigla": "Pref. Vila Inventada", "cargo_pagina": "Pipeiro", "orgao_pdf": "", "cargo_pdf": "", "com_texto": True, "ano": 2015, "codigo": None,
        "tipo_da_prova": "1", "fora": None, "versao_do_gabarito": "Pipeiro", "mudou": {}, "textos": {},
        "gabarito": {"tipo": "definitivo", "respostas": respostas}, "questoes": questoes, **mudar,
    }  # fmt: skip


@pytest.fixture
def antiga(con, pasta, tmp_path):
    """A prova trazida com a leitura antiga: o título e os dados das questões 4 e 5 dentro da questão 4."""
    destino = tmp_path / "fontes" / "fcc" / "lidas"
    (destino / "imagens").mkdir(parents=True)

    def gravar(lida):
        (destino / "pipas1.json").write_text(json.dumps(lida), encoding="utf8")
        return tmp_path / "fontes"

    dentro = f"**Contas da Fábrica**\n__Instruções__: Para responder às questões de números 4 e 5, considere:\n{ESTOQUE}\nSobre a pipa número 4, é correto dizer que voa"
    bancas.trazer(con, pasta, gravar(_lida()), "fcc", modelo=classificador.Classificador())
    codigo = con.execute("SELECT questao FROM questao_prova WHERE numero = 4").fetchone()[0]
    alternativas = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,))]
    with gravacao(con):  # como a leitura antiga deixou nos dados (hoje a chamada já se separa ao abrir a prova)
        con.execute("UPDATE questao SET enunciado = ?, impressao = ? WHERE codigo = ?", (dentro, bancas.impressao("multipla", dentro, alternativas), codigo))
    return gravar


def _nova(**mudar):
    campos = {4: {"texto": "1", "secao": "Contas da Fábrica"}, 5: {"texto": "1", "secao": "Contas da Fábrica"}}
    return _lida(questoes=campos, textos={"1": {"conteudo": ESTOQUE, "imagens": []}}, **mudar)


def _questao(con, numero):
    return con.execute(
        """SELECT q.*, t.conteudo, p.nome AS nome_da_parte FROM questao q JOIN questao_prova qp ON qp.questao = q.codigo
           LEFT JOIN parte p ON p.id = qp.parte LEFT JOIN texto_associado t ON t.id = q.texto WHERE qp.numero = ?""", (numero,)).fetchone()  # fmt: skip


def test_dados_do_grupo_saem_do_enunciado_e_valem_para_as_duas(con, pasta, antiga):
    with gravacao(con):
        con.execute("INSERT INTO comentario (questao, texto, alterada_em) VALUES (?, 'Meu comentário.', '2026-12-01T10:00:00')", (_questao(con, 4)["codigo"],))
    codigo = _questao(con, 4)["codigo"]
    resumo, relatorio = atualizar_textos.atualizar(con, pasta, antiga(_nova()), "fcc")
    q4, q5, q6 = (_questao(con, n) for n in (4, 5, 6))
    assert q4["codigo"] == codigo and q4["enunciado"] == "Sobre a pipa número 4, é correto dizer que voa"
    assert (q4["conteudo"], q5["conteudo"], q6["conteudo"]) == (ESTOQUE, ESTOQUE, None) and q4["texto"] == q5["texto"]
    assert (q4["nome_da_parte"], q6["nome_da_parte"]) == ("Contas da Fábrica", "CONHECIMENTOS ESPECÍFICOS")
    assert q4["alterada_em"] == q4["criada_em"]
    assert con.execute("SELECT count(*) FROM comentario WHERE questao = ?", (codigo,)).fetchone()[0] == 1
    alternativas = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,))]
    assert q4["impressao"] == bancas.impressao("multipla", q4["enunciado"], alternativas)
    assert (resumo["provas"], resumo["questoes"], resumo["ganharam_texto"], resumo["enunciado_limpo"]) == (1, 2, 2, 1)
    assert "4 (enunciado, texto), 5 (texto)" in relatorio[0][1][0]


def test_resto_da_pagina_sai_da_ultima_alternativa(con, pasta, antiga):
    codigo = _questao(con, 9)["codigo"]
    with gravacao(con):
        con.execute("UPDATE alternativa SET texto = texto || ' VILA5-Conhecimentos Gerais 10/08/06 - 16:24' WHERE questao = ? AND letra = 'E'", (codigo,))
    resumo, _ = atualizar_textos.atualizar(con, pasta, antiga(_nova()), "fcc")
    textos = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (codigo,))]
    assert textos[-1] == "cinco mais 9 vezes por dia de vento" and resumo["alternativa_limpa"] == 1
    assert _questao(con, 9)["impressao"] == bancas.impressao("multipla", _questao(con, 9)["enunciado"], textos)


def test_atualizar_de_novo_nao_muda_nada(con, pasta, antiga):
    fontes = antiga(_nova())
    atualizar_textos.atualizar(con, pasta, fontes, "fcc")
    assert atualizar_textos.atualizar(con, pasta, fontes, "fcc")[0]["questoes"] == 0


def test_resposta_so_muda_pelo_documento_dos_recursos(con, pasta, antiga):
    velha = _questao(con, 7)["resposta"]
    resumo, _ = atualizar_textos.atualizar(con, pasta, antiga(_nova(respostas={"7": None})), "fcc")
    assert _questao(con, 7)["resposta"] == velha and resumo["diferentes"] == 1
    resumo, _ = atualizar_textos.atualizar(con, pasta, antiga(_nova(respostas={"7": None}, mudou={"7": None})), "fcc")
    assert (_questao(con, 7)["resposta"], _questao(con, 7)["situacao"], resumo["resposta_mudou"]) == (None, "anulada", 1)


def test_nao_mexe_na_que_voce_mudou_nem_na_que_parece_outra(con, pasta, antiga):
    with gravacao(con):
        con.execute("UPDATE questao SET alterada_em = '2027-01-01T10:00:00' WHERE codigo = ?", (_questao(con, 4)["codigo"],))
        con.execute("UPDATE questao SET enunciado = 'Outra pergunta inventada' WHERE codigo = ?", (_questao(con, 5)["codigo"],))
    resumo, _ = atualizar_textos.atualizar(con, pasta, antiga(_nova()), "fcc")
    assert (resumo["questoes"], resumo["mudadas_por_voce"], resumo["diferentes"]) == (0, 1, 1)
    assert _questao(con, 4)["enunciado"].startswith("**Contas") and _questao(con, 5)["texto"] is None


def test_aviso_que_faltava_no_comeco_do_texto(con, pasta, antiga):
    atualizar_textos.atualizar(con, pasta, antiga(_nova()), "fcc")
    completo = f"Considere que chove às terças.\n{ESTOQUE}"
    lida = _nova() | {"textos": {"1": {"conteudo": completo, "imagens": []}}}
    resumo, _ = atualizar_textos.atualizar(con, pasta, antiga(lida), "fcc")
    assert resumo["texto_completado"] == 2 and _questao(con, 5)["conteudo"] == completo
    assert con.execute("SELECT count(*) FROM texto_associado").fetchone()[0] == 1  # o antigo, sem uso, saiu


EMBARALHADA = "I, que sopra de manhã, enche a pipa do Vento Norte. O menino solta a linha com a mão K II e a pipa sobe."
EM_ORDEM = "O menino solta a linha com a mão ___II___ e a pipa do Vento ___I___, que sopra de manhã, enche e a pipa sobe. Norte."


@pytest.fixture
def em_dia(con, pasta, antiga):
    """A prova já com a leitura nova; devolve a função que grava outra leitura em que só a questão 3 é diferente."""
    atualizar_textos.atualizar(con, pasta, antiga(_nova()), "fcc")

    def gravar(enunciado, apoio=ESTOQUE):
        lida = _nova() | {"textos": {"1": {"conteudo": apoio, "imagens": []}}}
        lida["questoes"][2]["enunciado"] = enunciado
        return antiga(lida)

    return gravar


def _mudar(con, numero, enunciado):
    with gravacao(con):
        con.execute("UPDATE questao SET enunciado = ? WHERE codigo = ?", (enunciado, _questao(con, numero)["codigo"]))


def test_frase_com_lacunas_sai_da_ordem_errada(con, pasta, em_dia):
    _mudar(con, 3, EMBARALHADA)
    fontes = em_dia(EM_ORDEM)
    resumo, relatorio = atualizar_textos.atualizar(con, pasta, fontes, "fcc")
    q = _questao(con, 3)
    assert q["enunciado"] == EM_ORDEM and resumo["leitura_melhor"] == resumo["questoes"] == 1 and "3 (leitura)" in relatorio[0][1][0]
    assert q["alterada_em"] == q["criada_em"]
    alternativas = [r[0] for r in con.execute("SELECT texto FROM alternativa WHERE questao = ? ORDER BY letra", (q["codigo"],))]
    assert q["impressao"] == bancas.impressao("multipla", EM_ORDEM, alternativas)
    assert atualizar_textos.atualizar(con, pasta, fontes, "fcc")[0]["questoes"] == 0


def test_lacuna_em_outra_frase_nao_entra(con, pasta, em_dia):
    _mudar(con, 3, EMBARALHADA)
    outra = "A costureira da vila remenda bandeiras com a agulha ___I___ e o dedal ___II___."
    resumo, _ = atualizar_textos.atualizar(con, pasta, em_dia(outra), "fcc")
    assert (resumo["questoes"], resumo["diferentes"]) == (0, 1) and _questao(con, 3)["enunciado"] == EMBARALHADA


def test_questao_que_so_tinha_a_imagem_ganha_o_texto(con, pasta, em_dia):
    da_figura = [f"Alternativa {letra} da figura" for letra in "ABCDE"]
    codigo = _questao(con, 3)["codigo"]
    with gravacao(con):
        con.execute("UPDATE questao SET enunciado = 'O menino solta\nA questão, como está na prova impressa:\n[figura 1]' WHERE codigo = ?", (codigo,))
        con.executemany("UPDATE alternativa SET texto = ? WHERE questao = ? AND letra = ?", [(t, codigo, t[12]) for t in da_figura])
        con.execute("INSERT INTO imagem (arquivo, lugar, questao, ordem) VALUES ('x.png', 'enunciado', ?, 0)", (codigo,))
    com_figura = "O menino solta a linha, como mostra a figura, e a pipa sobe."  # sem a figura, faria falta
    resumo, _ = atualizar_textos.atualizar(con, pasta, em_dia(com_figura), "fcc")
    assert resumo["questoes"] == 0
    resumo, _ = atualizar_textos.atualizar(con, pasta, em_dia(EM_ORDEM), "fcc")
    assert resumo["leitura_melhor"] == 1 and _questao(con, 3)["enunciado"] == EM_ORDEM
    assert con.execute("SELECT count(*) FROM imagem WHERE questao = ?", (codigo,)).fetchone()[0] == 0
    assert con.execute("SELECT texto FROM alternativa WHERE questao = ? AND letra = 'B'", (codigo,)).fetchone()[0] == "duas mais 3 vezes por dia de vento"


def test_sinais_de_equacao_e_lacuna_do_texto_de_apoio(con, pasta, em_dia):
    _mudar(con, 3, "A caixa da pipa leva 2 Q de cola, na faixa 8 12, segundo o mestre da fábrica de pipas")
    novo = "A caixa da pipa leva 2 ℓ de cola, na faixa 8 |— 12, segundo o mestre da fábrica de pipas"
    apoio = ESTOQUE.replace("30 pipas", "___56___ pipas")
    atualizar_textos.atualizar(con, pasta, em_dia(novo, apoio), "fcc")
    assert _questao(con, 3)["enunciado"] == novo
    assert _questao(con, 4)["conteudo"] == _questao(con, 5)["conteudo"] == apoio


def test_sublinhado_que_faltava_na_questao_que_pergunta_por_ele(con, pasta, em_dia):
    pede = "O elemento sublinhado na frase é: o menino __solta__ a linha e puxa a pipa do sineiro"
    _mudar(con, 3, pede)
    resumo, _ = atualizar_textos.atualizar(con, pasta, em_dia(pede.replace("puxa", "__puxa__")), "fcc")
    assert resumo["leitura_melhor"] == 1 and "__puxa__" in _questao(con, 3)["enunciado"]
    # Sem pergunta sobre o sublinhado, um risco novo pode ser outra coisa (o traço de uma fração): fica como está.
    simples = "O menino solta a linha e puxa a pipa do sineiro"
    _mudar(con, 3, simples)
    assert atualizar_textos.atualizar(con, pasta, em_dia(simples.replace("puxa", "__puxa__")), "fcc")[0]["questoes"] == 0


def test_imagem_da_pagina_no_lugar_da_fracao_embaralhada():
    da_pagina = "A pipa usa\nA questão, como está na prova impressa:\n[figura 1]"
    assert atualizar_textos._leitura_melhor("A pipa usa 16 , então", ["1", "2"], da_pagina, ["1", "2"])
    assert not atualizar_textos._leitura_melhor("A pipa usa [figura 1] 16 , então", ["1", "2"], da_pagina, ["1", "2"])  # a figura se perderia
    assert not atualizar_textos._leitura_melhor("A pipa usa 16 , então", ["1", "2"], da_pagina, ["Alternativa A da figura", "Alternativa B da figura"])


def test_nas_outras_bancas_o_texto_solto_nao_volta(con, pasta, antiga, tmp_path):
    """Nelas, os textos de apoio foram revistos nos dados: só entra o que estava grudado no enunciado."""
    fontes = antiga(_nova())
    (tmp_path / "fontes" / "fcc").rename(tmp_path / "fontes" / "fgv")
    lida = json.loads((fontes / "fgv" / "lidas" / "pipas1.json").read_text())
    lida["externa"] = lida["externa"].replace("fcc:", "fgv:")
    with gravacao(con):
        con.execute("UPDATE prova SET externa = replace(externa, 'fcc:', 'fgv:')")
        con.execute("UPDATE questao SET externa = replace(externa, 'fcc:', 'fgv:')")
    lida["textos"]["2"] = {"conteudo": "Um aviso sobre as bandeiras de Vila Inventada, que é de outras questões da prova.", "imagens": []}
    lida["questoes"][5]["texto"] = "2"  # a questão 6 está sem ele nos dados
    (fontes / "fgv" / "lidas" / "pipas1.json").write_text(json.dumps(lida), encoding="utf8")
    resumo, _ = atualizar_textos.atualizar(con, pasta, fontes, "fgv")
    assert resumo["ganharam_texto"] == 2 and _questao(con, 6)["conteudo"] is None
    assert _questao(con, 4)["conteudo"] == _questao(con, 5)["conteudo"] == ESTOQUE
    lida["textos"]["1"]["conteudo"] = f"A prova básica inteira da vila. {ESTOQUE}"  # o que foi cortado do começo não volta
    (fontes / "fgv" / "lidas" / "pipas1.json").write_text(json.dumps(lida), encoding="utf8")
    assert atualizar_textos.atualizar(con, pasta, fontes, "fgv")[0]["questoes"] == 0


def test_comeco_longo_so_sai_se_estiver_em_outro_lugar():
    pergunta = "Quantas pipas o mestre levou para a feira?"
    historia = "O mestre da vila guardou doze pipas azuis no barracão e levou as que sobraram para a feira de domingo, onde trocou todas por linha."
    lida = {"questoes": [{"numero": 1, "enunciado": "A linha", "alternativas": ["a", "b"]}], "textos": {"1": {"conteudo": historia, "imagens": []}}}
    q = {"numero": 2, "enunciado": pergunta, "alternativas": ["1", "2"]}
    assert not atualizar_textos._pode_sair(f"{historia} {pergunta}", pergunta, lida, q, None)
    assert atualizar_textos._pode_sair(f"{historia} {pergunta}", pergunta, lida, q | {"texto": "1"}, None)
    assert atualizar_textos._pode_sair(f"{historia} (A) uma (B) duas (C) três {pergunta}", pergunta, lida, q, None)  # a questão anterior inteira
    lida["questoes"][0]["enunciado"] = historia
    assert atualizar_textos._pode_sair(f"{historia} {pergunta}", pergunta, lida, q, None)
    assert atualizar_textos._pode_sair(f"**CONHECIMENTOS GERAIS** {pergunta}", pergunta, lida, q, None)


PARTIDA = "Tipo 1 – Cor r Branca – Págin na 7 Com\nm relação ao formato d da pipa, assina ale a frase e correta para a quem a so olta."
INTEIRA = "Com relação ao formato da pipa, assinale a frase correta para quem a solta."


def test_letra_repetida_na_emenda_das_palavras(con, pasta, em_dia):
    _mudar(con, 3, PARTIDA)
    resumo, _ = atualizar_textos.atualizar(con, pasta, em_dia(INTEIRA), "fcc")
    assert resumo["leitura_melhor"] == 1 and _questao(con, 3)["enunciado"] == INTEIRA


@pytest.mark.parametrize("resto", ["Concurso Público para a Companhia de Pipas da Vila – ", "– Pipas – 2013\n", "Tipo 1 – Cor Bra\nanca ", "Tipo 1 – Cor Bra Níve\nel Médio – Mestre de Pipas anca Página a 11 "])
def test_resto_de_rodape_nao_entra(con, pasta, em_dia, resto):
    _mudar(con, 3, PARTIDA)
    atualizar_textos.atualizar(con, pasta, em_dia(resto + INTEIRA), "fcc")
    assert _questao(con, 3)["enunciado"] == INTEIRA


def test_leitura_nova_mais_certa():
    alternativas = ["a azul", "a verde"]
    certa = lambda antiga, nova, outras="", velhas=alternativas: atualizar_textos._mais_certa(antiga, velhas, nova, alternativas, outras)  # noqa: E731
    assert certa(PARTIDA, INTEIRA) == "emenda"
    assert certa(PARTIDA, INTEIRA + " A linha é encerada com vidro moído.") is None  # trouxe o que não estava lá
    assert certa(PARTIDA + " Os sinos da matriz tocaram três vezes.", INTEIRA) is None  # perderia um trecho
    assert certa(PARTIDA + " Os sinos tocaram.", INTEIRA, "ossinostocaram|outra") == "emenda"  # que é de outra questão
    # As mesmas letras em outra ordem.
    assert certa("A pipa gasta 3– NO de linha", "A pipa gasta NO3– de linha") == "ordem"
    # O trecho da pergunta que faltava, mas não um título nem o fim da questão anterior.
    pergunta = "Observe a pipa a seguir. [figura 1]"
    assert certa(pergunta, pergunta + " O comprimento da linha é:") == "falta"
    assert certa(pergunta, pergunta + " O comprimento da linha é:", "ocomprimentodalinhaé") is None
    assert certa(pergunta, "**CONHECIMENTOS DA VILA** " + pergunta) is None
    assert certa(pergunta, "CONCURSO DA VILA 2013 – Mestre de pipas\n" + pergunta) is None
    assert certa(pergunta, "e foi embora pela rua da matriz. " + pergunta) is None
    assert certa(pergunta, "Observe a pipa a seguir. O comprimento da linha é:") is None  # a figura se perderia
    assert certa(pergunta, pergunta + " O comprimento da linha é:", velhas=["a azul", "a vermelha"]) is None


def test_ultima_alternativa_que_a_leitura_nova_cortou_fica(con, pasta, em_dia):
    fontes = em_dia(_questao(con, 3)["enunciado"])
    with gravacao(con):
        con.execute("UPDATE alternativa SET texto = texto || ' e voou pela vila.' WHERE questao = ? AND letra = 'E'", (_questao(con, 3)["codigo"],))
        con.execute("UPDATE alternativa SET texto = texto || '.' WHERE questao = ? AND letra != 'E'", (_questao(con, 3)["codigo"],))
    resumo, _ = atualizar_textos.atualizar(con, pasta, fontes, "fcc")
    assert (resumo["alternativa_limpa"], resumo["diferentes"]) == (0, 1)


def test_comando(con, pasta, antiga):
    fontes = antiga(_nova())
    con.close()
    saida = subprocess.run([sys.executable, "-m", "programa.atualizar_provas", "fcc", "--textos", "--dados", str(pasta), "--fontes", str(fontes)],
                           cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True, timeout=120)  # fmt: skip
    assert saida.returncode == 0, saida.stderr
    assert "2 questões corrigidas, em 1 prova: 2 ganharam o texto de apoio" in saida.stdout
