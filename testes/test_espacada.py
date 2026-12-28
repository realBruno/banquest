"""A revisão espaçada, pelas regras: como as questões entram, a fila do dia, as notas e as opções."""

from datetime import datetime, timedelta, timezone

import pytest

from programa.regras import arvore, cartoes, espacada, estatisticas, memoria, preferencias, resolucao, respostas, revisao
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso
from testes import fabrica

FUSO = timezone(timedelta(hours=-3))
SEGUNDA = datetime(2027, 3, 1, 10, 0, tzinfo=FUSO)
CHAVE = "chave-inventada-0001"


def certa(con, codigo):
    return con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]


def responder(con, codigo, acerto=True, quando=SEGUNDA, origem="previa"):
    letra = certa(con, codigo)
    if not acerto:
        letra = next(x for x in "ABCDE" if x != letra)
    return respostas.registrar(con, codigo, letra, None, origem, data=quando.isoformat(timespec="seconds"))


def cartao(con, codigo):
    return cartoes.ver(con, codigo)


def mem(con, codigo):
    return cartoes._ler_memoria(cartao(con, codigo)["memoria"])


@pytest.mark.criterio("PLANO.md#etapa-9", 2)
def test_errar_em_qualquer_lugar_poe_a_questao_e_acertar_nao(con):
    _, (a, b, *_) = fabrica.prova(con, 3)
    resolucao.responder(con, a, next(x for x in "ABCDE" if x != certa(con, a)))
    resolucao.responder(con, b, certa(con, b))
    assert cartao(con, a)["origem"] == "erro" and cartao(con, b) is None
    assert espacada.fila(con)["novas"] == [a]


@pytest.mark.criterio("PLANO.md#etapa-9", 2)
def test_a_opcao_de_entrada(con):
    _, (a, b, c, d) = fabrica.prova(con, 4)
    preferencias.guardar(con, {"espacada.entrada": "nenhuma"})
    responder(con, a, False)
    assert cartao(con, a) is None
    preferencias.guardar(con, {"espacada.entrada": "todas"})
    responder(con, b, True)
    assert cartao(con, b)["origem"] == "resposta"


def test_a_vida_de_uma_questao(con):
    _, (q, *_) = fabrica.prova(con, 1)
    responder(con, q, False)
    p = espacada.proxima(con, SEGUNDA)
    assert (p["questao"], p["tipo"], p["contagem"]) == (q, "novas", {"novas": 1, "aprendendo": 0, "revisar": 0})
    # Acerta: passa para o segundo passo, de 10 minutos.
    r1 = responder(con, q, True, SEGUNDA + timedelta(minutes=2))
    assert mem(con, q).situacao == memoria.APRENDENDO and mem(con, q).passo == 1
    p = espacada.proxima(con, SEGUNDA + timedelta(minutes=3))
    assert p["questao"] == q and p["tipo"] == "aprendendo"  # faltam 9 minutos, mas não há mais nada para estudar
    assert p["feitas_hoje"] == 1
    # Acerta de novo: vai para os dias.
    responder(con, q, True, SEGUNDA + timedelta(minutes=13))
    x = mem(con, q)
    assert x.situacao == memoria.REVISAO and x.dias >= 1
    p = espacada.proxima(con, SEGUNDA + timedelta(minutes=14))
    assert p["questao"] is None and p["proximo_dia"] == cartao(con, q)["dia"] and p["no_proximo_dia"] == 1
    # No dia marcado, volta como revisão; lembrada, o prazo cresce.
    volta = SEGUNDA + timedelta(days=x.dias)
    assert espacada.proxima(con, volta)["tipo"] == "revisar"
    responder(con, q, True, volta)
    assert mem(con, q).dias > x.dias
    # Esquecida: um lapso, e volta em 10 minutos.
    depois = volta + timedelta(days=mem(con, q).dias)
    responder(con, q, False, depois)
    assert (mem(con, q).situacao, mem(con, q).lapsos) == (memoria.REAPRENDENDO, 1)
    assert mem(con, q).vence - depois == timedelta(minutes=10)
    assert r1


@pytest.mark.criterio("PLANO.md#etapa-9", 3)
def test_a_nota_escolhida_da_o_prazo_que_o_botao_mostrou(con):
    _, (q, *_) = fabrica.prova(con, 1)
    responder(con, q, False)
    r = responder(con, q, True, SEGUNDA + timedelta(minutes=2))
    botoes = {b["nota"]: b for b in cartoes.botoes(con, r)}
    assert [b["nome"] for b in botoes.values()] == ["De novo", "Difícil", "Bom", "Fácil"]
    assert [n for n, b in botoes.items() if b["escolhida"]] == [3]
    for nota in (4, 1, 2, 3, 4):
        saida = espacada.avaliar(con, r, nota)
        assert saida["volta"] == botoes[nota]["volta"]
        assert memoria.por_extenso(mem(con, q), SEGUNDA + timedelta(minutes=2)) == botoes[nota]["volta"]
    assert mem(con, q).situacao == memoria.REVISAO  # "Fácil" pula os passos
    assert con.execute("SELECT count(*), max(escolhida) FROM cartao_resposta WHERE resposta = ?", (r,)).fetchone()[:] == (1, 1)
    assert espacada.fila(con, SEGUNDA + timedelta(minutes=3))["novas_feitas"] == 1


@pytest.mark.criterio("PLANO.md#etapa-9", 3)
def test_a_errada_so_aceita_de_novo_e_a_nota_vale_so_para_a_ultima(con):
    _, (q, *_) = fabrica.prova(con, 1)
    primeira = responder(con, q, False)
    assert [b["nota"] for b in cartoes.botoes(con, primeira)] == [1]
    with pytest.raises(ErroDeUso):
        espacada.avaliar(con, primeira, 3)
    responder(con, q, True, SEGUNDA + timedelta(minutes=2))
    with pytest.raises(ErroDeUso) as erro:
        espacada.avaliar(con, primeira, 1)
    assert erro.value.codigo == "nota_antiga"
    with pytest.raises(ErroDeUso):
        espacada.avaliar(con, primeira, 7)


@pytest.mark.criterio("PLANO.md#etapa-9", 4)
def test_limites_por_dia_e_novas_espalhadas(con):
    _, codigos = fabrica.prova(con, 30)
    for q in codigos[:25]:
        responder(con, q, False)
    f = espacada.fila(con, SEGUNDA)
    assert len(f["novas"]) == 20 and f["novas"] == codigos[:20]  # na ordem em que entraram
    preferencias.guardar(con, {"espacada.novas": 5, "espacada.revisoes": 10})
    # 5 novas de um lado e 15 revisões do outro: o limite deixa 10, e as novas ficam espalhadas.
    for q in codigos[:15]:
        espacada.avaliar(con, responder(con, q, True, SEGUNDA), 4)
    dia = SEGUNDA + timedelta(days=30)
    f = espacada.fila(con, dia)
    assert (len(f["novas"]), len(f["revisar"]), f["seguradas"]) == (5, 10, 5)
    ordem = []
    for i in range(15):
        p = espacada.proxima(con, dia)
        ordem.append(p["tipo"])
        espacada.avaliar(con, responder(con, p["questao"], True, dia), 4)
    assert ordem.count("novas") == 5 and ordem.count("revisar") == 10
    assert "novas" in ordem[:4] and "novas" in ordem[-5:] and "revisar" in ordem[:3]
    fim = espacada.proxima(con, dia)
    assert fim["questao"] is None and fim["seguradas"] == 5 and fim["novas_esperando"] == 5


@pytest.mark.criterio("PLANO.md#etapa-9", 4)
def test_as_atrasadas_vem_primeiro_e_as_aprendendo_vencidas_antes_de_tudo(con):
    _, (a, b, c) = fabrica.prova(con, 3)
    for q, dias in ((a, 0), (b, -20)):
        momento = SEGUNDA + timedelta(days=dias)
        responder(con, q, False, momento)
        espacada.avaliar(con, responder(con, q, True, momento), 4)
    dia = SEGUNDA + timedelta(days=40)
    assert espacada.fila(con, dia)["revisar"] == [b, a]
    responder(con, c, False, dia)
    responder(con, c, False, dia + timedelta(minutes=1))
    assert espacada.proxima(con, dia + timedelta(minutes=1, seconds=30))["questao"] != c
    assert espacada.proxima(con, dia + timedelta(minutes=2))["questao"] == c


def test_ficam_de_fora_anulada_oculta_suspensa_adiada(con):
    _, codigos = fabrica.prova(con, 5)
    for q in codigos:
        responder(con, q, False)
    con.execute("UPDATE questao SET situacao = 'anulada' WHERE codigo = ?", (codigos[0],))
    con.execute("UPDATE questao SET oculta = 1 WHERE codigo = ?", (codigos[1],))
    cartoes.suspender(con, [codigos[2]])
    cartoes.adiar(con, [codigos[3]])
    assert espacada.fila(con)["novas"] == [codigos[4]]
    amanha = datetime.now().astimezone() + timedelta(days=1, hours=1)
    assert espacada.fila(con, amanha)["novas"] == [codigos[3], codigos[4]]
    cartoes.suspender(con, [codigos[2]], False)
    assert codigos[2] in espacada.fila(con)["novas"]


def test_discursiva_e_sem_gabarito_nao_entram(con):
    _, codigos = fabrica.prova(con, lista=[fabrica.questao(1, "discursiva"), fabrica.questao(2, resposta=None), fabrica.questao(3)])
    assert cartoes.por(con, codigos) == {"entraram": 1, "de_fora": 2}
    assert espacada.fila(con)["novas"] == [codigos[2]]


def test_por_usa_a_ultima_resposta_e_tirar_guarda_o_historico(con):
    _, (a, b) = fabrica.prova(con, 2)
    preferencias.guardar(con, {"espacada.entrada": "nenhuma"})
    responder(con, a, True, SEGUNDA - timedelta(days=12))
    assert cartoes.por(con, [a, b, a]) == {"entraram": 2, "de_fora": 0}
    assert mem(con, a).ultima == SEGUNDA - timedelta(days=12) and mem(con, b) is None
    assert cartoes.por(con, [a]) == {"entraram": 0, "de_fora": 1}
    responder(con, b, True)
    assert cartao(con, b)["estreia"] == "2027-03-01"
    assert cartoes.tirar(con, [a, b]) == {"sairam": 2}
    assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 2
    assert con.execute("SELECT count(*) FROM cartao_resposta").fetchone()[0] == 0


def test_recomecar_deixa_a_questao_nova(con):
    _, (q,) = fabrica.prova(con, 1)
    responder(con, q, False)
    responder(con, q, True, SEGUNDA + timedelta(minutes=2))
    cartoes.recomecar(con, [q])
    assert mem(con, q) is None and espacada.fila(con)["novas"] == [q]


def test_trazer_as_erradas_que_ficaram_de_fora(con):
    _, codigos = fabrica.prova(con, 4)
    preferencias.guardar(con, {"espacada.entrada": "nenhuma"})
    for q, acerto in zip(codigos, (False, False, True)):
        responder(con, q, acerto)
    preferencias.guardar(con, {"espacada.entrada": "erradas"})
    assert espacada.resumo(con)["erradas_de_fora"] == 2
    assert espacada.trazer_erradas(con)["entraram"] == 2
    assert espacada.resumo(con)["erradas_de_fora"] == 0
    with pytest.raises(ErroDeUso):
        espacada.trazer_erradas(con)


@pytest.mark.criterio("PLANO.md#etapa-9", 5)
def test_mudar_o_gabarito_refaz_as_contas(con):
    _, (a, b, c) = fabrica.prova(con, 3)
    responder(con, a, False)
    letra = con.execute("SELECT alternativa FROM resposta WHERE questao = ?", (a,)).fetchone()[0]
    responder(con, b, True)
    responder(con, c, False)
    espacada.avaliar(con, responder(con, c, True, SEGUNDA + timedelta(minutes=3)), 2)
    antes = mem(con, c)
    with gravacao(con):
        con.execute("UPDATE questao SET resposta = ? WHERE codigo = ?", (letra, a))
        con.execute("UPDATE questao SET resposta = ? WHERE codigo = ?", (next(x for x in "ABCDE" if x != certa(con, b)), b))
        respostas.recalcular(con, [a, b, c])
    assert cartao(con, a) is None  # não era erro: saiu
    assert cartao(con, b)["origem"] == "erro"  # virou erro: entrou
    assert mem(con, c) == antes  # nada mudou nela


def test_gabarito_que_chega_depois_conta(con):
    """A questão perde o gabarito (a resposta deixa de contar) e depois ganha outro."""
    _, (q,) = fabrica.prova(con, 1)
    responder(con, q, True)
    dada = certa(con, q)
    for novo, dentro in ((None, False), (next(x for x in "ABCDE" if x != dada), True), (None, False), (dada, False)):
        with gravacao(con):
            con.execute("UPDATE questao SET resposta = ? WHERE codigo = ?", (novo, q))
            respostas.recalcular(con, [q])
        assert (cartao(con, q) is not None) is dentro


def test_refazer_da_o_mesmo_que_responder_aos_poucos(con):
    import random

    sorte = random.Random(5)
    _, codigos = fabrica.prova(con, 6)
    momento = SEGUNDA
    for _ in range(80):
        q = sorte.choice(codigos)
        momento += timedelta(hours=sorte.choice([0.1, 1, 20, 60, 200]))
        r = responder(con, q, sorte.random() < 0.7, momento)
        if cartao(con, q) and con.execute("SELECT resultado FROM resposta WHERE id = ?", (r,)).fetchone()[0] == "certa" and sorte.random() < 0.5:
            espacada.avaliar(con, r, sorte.choice([1, 2, 3, 4]))
    antes = [tuple(r) for r in con.execute("SELECT * FROM cartao ORDER BY questao")]
    linhas = [tuple(r) for r in con.execute("SELECT * FROM cartao_resposta ORDER BY resposta")]
    cartoes.refazer(con, codigos)
    assert [tuple(r) for r in con.execute("SELECT * FROM cartao ORDER BY questao")] == antes
    assert [tuple(r) for r in con.execute("SELECT * FROM cartao_resposta ORDER BY resposta")] == linhas


@pytest.mark.criterio("PLANO.md#etapa-9", 5)
def test_apagar_o_historico_tira_a_que_entrou_por_erro(con):
    materia = arvore.criar(con, "Meteorologia Inventada")[0]
    _, (a, b) = fabrica.prova(con, 2, no=materia)
    responder(con, a, False)
    cartoes.por(con, [b])
    responder(con, b, True)
    estatisticas.apagar_historico(con, [materia], "apagar")
    assert cartao(con, a) is None and cartao(con, b)["estreia"] is None and mem(con, b) is None


def _errar_ate(con, q, lapsos):
    momento = SEGUNDA
    responder(con, q, False, momento)
    espacada.avaliar(con, responder(con, q, True, momento), 4)
    for _ in range(lapsos):
        momento += timedelta(days=30)
        responder(con, q, False, momento)
        ultima = responder(con, q, True, momento + timedelta(minutes=11))
    return ultima


@pytest.mark.criterio("PLANO.md#etapa-9", 6)
@pytest.mark.parametrize("acao, suspensa", [("marcar", 0), ("suspender", 1)])
def test_a_questao_que_nao_fixa(con, acao, suspensa):
    _, (q,) = fabrica.prova(con, 1)
    preferencias.guardar(con, {"espacada.ao_passar_do_limite": acao})
    _errar_ate(con, q, 7)
    assert not cartao(con, q)["nao_fixa"]
    # O oitavo esquecimento, dito pelo usuário numa questão que ele acertou no chute.
    r = responder(con, q, True, SEGUNDA + timedelta(days=400))
    espacada.avaliar(con, r, 1)
    assert (cartao(con, q)["nao_fixa"], cartao(con, q)["suspensa"]) == (1, suspensa)
    espacada.avaliar(con, r, 3)  # mudou de ideia
    assert (cartao(con, q)["nao_fixa"], cartao(con, q)["suspensa"]) == (0, 0)


def test_responder_pela_revisao_e_o_mesmo_envio_duas_vezes(con):
    _, (a, b) = fabrica.prova(con, 2)
    cartoes.por(con, [a])
    r = espacada.responder(con, a, certa(con, a), 12, CHAVE)
    assert r["resultado"] == "certa" and [n["nota"] for n in r["notas"]] == [1, 2, 3, 4] and r["tempo"] == 12
    de_novo = espacada.responder(con, a, certa(con, a), 12, CHAVE)
    assert de_novo["repetida"] and de_novo["resposta"] == r["resposta"]
    assert con.execute("SELECT origem FROM resposta").fetchall()[0][0] == "revisao"
    with pytest.raises(ErroDeUso) as erro:
        espacada.responder(con, b, "A")
    assert erro.value.codigo == "fora_da_revisao"


def test_resumo_retencao_e_previsao(con):
    _, codigos = fabrica.prova(con, 4)
    for q in codigos:
        responder(con, q, False)
        espacada.avaliar(con, responder(con, q, True), 4)
    dia = SEGUNDA + timedelta(days=12)
    r = espacada.resumo(con, dia)
    assert r["hoje"] == {"novas": 0, "aprendendo": 0, "revisar": 4} and r["previsao"][0] == {"dia": "2027-03-13", "quantas": 4}
    assert r["retencao"]["obtida"] is None and len(r["previsao"]) == 30
    for q, acerto in zip(codigos, (True, True, True, False)):
        responder(con, q, acerto, dia)
    r = espacada.resumo(con, dia)
    assert r["retencao"] == {"desejada": 90, "respostas": 4, "obtida": 75.0}
    assert sum(d["quantas"] for d in r["previsao"]) >= 1


def test_recorte_na_lista_da_revisao(con):
    _, codigos = fabrica.prova(con, 3)
    responder(con, codigos[0], False, datetime.now().astimezone())
    cartoes.por(con, [codigos[1]])
    lista = revisao.listar(con, ["espacada"], ordem="volta")
    assert {q["codigo"]: q["prazo"]["texto"] for q in lista["questoes"]} == {codigos[0]: "Nova na revisão", codigos[1]: "Nova na revisão"}
    assert revisao.contar(con)["espacada"] == 2


def test_opcoes_em_texto_como_no_anki(con):
    o = espacada.configuracao(con)
    assert (o["passos"], o["passos_de_novo"], o["retencao"], o["novas"], o["revisoes"], o["maximo"]) == ("1m 10m", "10m", 90, 20, 200, 36500)
    o = espacada.configurar(con, {"passos": "5m, 1h 1d", "passos_de_novo": "", "retencao": 85})
    assert (o["passos"], o["passos_de_novo"], o["retencao"]) == ("5m 1h 1d", "", 85)
    assert preferencias.ler(con, "espacada.passos") == [5, 60, 1440]
    for ruim in ({"passos": "logo"}, {"passos": "0m"}, {"retencao": 99}, {"retencao": 90.5}, {"novas": -1}, {"cor": 1}, {}):
        with pytest.raises(ErroDeUso):
            espacada.configurar(con, ruim)
    assert espacada.configuracao(con)["passos"] == "5m 1h 1d"


def test_a_tabela_nova_chega_a_um_banco_do_formato_10(pasta):
    from programa.regras import banco

    con = banco.abrir(pasta)
    assert con.execute("PRAGMA user_version").fetchone()[0] == banco.formato_atual() >= 11
    assert {"cartao", "cartao_resposta"} <= {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
    con.close()


# Exportar para o Anki


@pytest.mark.criterio("PLANO.md#etapa-9", 7)
def test_pacote_do_anki_tem_as_questoes_as_imagens_e_o_comentario(con, pasta):
    import io
    import json
    import sqlite3
    import zipfile

    from programa.regras import anki, arquivos

    materia = arvore.criar(con, "Direito <Inventado>")[0]
    lista = [fabrica.questao(1, enunciado="Qual é a **cor**?\n[figura 1]\n- um\n- dois < três"), fabrica.questao(2, "certo_errado"), fabrica.questao(3, "discursiva")]
    _, codigos = fabrica.prova(con, lista=lista, no=materia)
    nome = arquivos.guardar(pasta, fabrica.imagem_png(), "figura.png") if hasattr(arquivos, "guardar") else None
    nome = nome if isinstance(nome, str) else "ab" + "0" * 30 + ".png"
    destino = arquivos.caminho(pasta, nome)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(fabrica.imagem_png())
    con.execute("INSERT INTO imagem (arquivo, descricao, lugar, questao, ordem) VALUES (?, 'bandeira', 'enunciado', ?, 1)", (nome, codigos[0]))
    con.execute("INSERT INTO comentario VALUES (?, 'Porque *sim*.', '2027-01-01')", (codigos[0],))
    dados, foram, de_fora = anki.exportar(con, pasta, codigos, "Meu baralho")
    assert (foram, de_fora) == (2, 1)
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        assert json.loads(z.read("media")) == {"0": f"banquest-{nome}"}
        assert z.read("0") == fabrica.imagem_png()
        banco = pasta / "conferir.anki2"
        banco.write_bytes(z.read("collection.anki2"))
    outro = sqlite3.connect(banco)
    notas = [r[0].split("\x1f") for r in outro.execute("SELECT flds FROM notes ORDER BY id")]
    assert "<b>cor</b>" in notas[0][0] and f'<img src="banquest-{nome}"' in notas[0][0]
    assert "<ul><li>um</li><li>dois &lt; três</li></ul>" in notas[0][0] and "<i>sim</i>" in notas[0][2]
    assert notas[1][1] in ('<div class="resposta">Certo</div>', '<div class="resposta">Errado</div>')
    nomes = {d["name"] for d in json.loads(outro.execute("SELECT decks FROM col").fetchone()[0]).values()}
    assert "Meu baralho::Direito <Inventado>" in nomes
    outro.close()


def test_pacote_do_anki_recusa_o_que_nao_serve(con, pasta):
    from programa.regras import anki

    _, codigos = fabrica.prova(con, lista=[fabrica.questao(1, "discursiva")])
    for lista in ([], codigos, "x", list(range(1, anki.MAXIMO + 2))):
        with pytest.raises(ErroDeUso):
            anki.exportar(con, pasta, lista)
