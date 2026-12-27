"""Simulado com tempo (paginas/simulado-com-tempo.md): as regras, sem as telas.

O relógio é passado à mão (`agora`), em segundos. A tela manda um sinal a cada poucos segundos; um
intervalo maior que simulados.LIMITE_SEM_SINAL conta como programa fechado.
"""

import pytest

from programa.regras import cadernos, estatisticas, simulados
from programa.regras.erros import ErroDeUso, NaoEncontrado
from testes import fabrica

UMA_HORA = 3600
INICIO = 1000.0


def gabarito(con, codigo):
    return con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]


def errada(con, codigo):
    certa = gabarito(con, codigo)
    return "ABCDE"[("ABCDE".index(certa) + 1) % 5]


def da_prova(con, prova, tempo=UMA_HORA, nome="Simulado inventado", **regras):
    return simulados.criar(con, {"tipo": "prova", "prova": prova}, nome, tempo, **regras)


def novo(con, quantas=40, lista=None, tempo=UMA_HORA, **regras):
    """Prova inventada, simulado dela e a primeira tentativa, começada em INICIO."""
    prova, codigos = fabrica.prova(con, quantas, lista=lista)
    s = da_prova(con, prova, tempo, **regras)
    return s, simulados.comecar(con, s, agora=INICIO), codigos


def marcar(con, t, codigos, certas=0, erradas=0, desde=0, agora=INICIO + 5):
    """Marca `certas` certas e depois `erradas` erradas, a partir da posição `desde`."""
    for i in range(desde, desde + certas):
        simulados.marcar(con, t, i, gabarito(con, codigos[i]), agora=agora)
    for i in range(desde + certas, desde + certas + erradas):
        simulados.marcar(con, t, i, errada(con, codigos[i]), agora=agora)


def total_de_respostas(con):
    return con.execute("SELECT count(*) FROM resposta").fetchone()[0]


# Critérios de aceitação


@pytest.mark.criterio("simulado-com-tempo.md", 1)
def test_nota_normal_e_liquida(con):
    prova, codigos = fabrica.prova(con, 40)
    notas = {}
    for pontuacao in ("normal", "liquida"):
        s = da_prova(con, prova, pontuacao=pontuacao)
        t = simulados.comecar(con, s, agora=INICIO)
        marcar(con, t, codigos, certas=30, erradas=6)
        r = simulados.entregar(con, t, agora=INICIO + 10)
        assert (r["certas"], r["erradas"], r["em_branco"], r["total"]) == (30, 6, 4, 40)
        notas[pontuacao] = r["nota"]
    assert notas == {"normal": 75.0, "liquida": 60.0}


def test_nota_liquida_pode_ficar_negativa(con):
    s, t, codigos = novo(con, 10, pontuacao="liquida")
    marcar(con, t, codigos, certas=1, erradas=5)
    assert simulados.entregar(con, t, agora=INICIO + 10)["nota"] == -40.0


@pytest.mark.criterio("simulado-com-tempo.md", 2)
def test_marcar_nao_corrige_nem_entra_no_historico(con):
    s, t, codigos = novo(con, 5)
    certa = gabarito(con, codigos[0])
    assert simulados.marcar(con, t, 0, certa, agora=INICIO + 5) == {"alternativa": certa}
    q = simulados.questao(con, t, 0)
    for escondido in ("resposta", "situacao", "respostas", "dificuldade"):
        assert escondido not in q
    assert q["marca"] == {"alternativa": certa, "rever": False}
    e = simulados.estado(con, t, agora=INICIO + 6)
    assert set(e["mapa"][0]) == {"posicao", "codigo", "parte", "marcada", "rever"}
    assert total_de_respostas(con) == 0
    assert estatisticas.desempenho(con, {"periodo": "tudo"})["totais"]["resolvidas"] == 0
    # Trocar e limpar também não corrigem.
    simulados.marcar(con, t, 0, errada(con, codigos[0]), agora=INICIO + 7)
    simulados.marcar(con, t, 0, None, agora=INICIO + 8)
    assert simulados.estado(con, t, agora=INICIO + 9)["mapa"][0]["marcada"] is False
    assert total_de_respostas(con) == 0


@pytest.mark.criterio("simulado-com-tempo.md", 3)
def test_tempo_esgotado_entrega_sozinho(con):
    s, t, codigos = novo(con, 5, tempo=60)
    marcar(con, t, codigos, certas=2, erradas=1)
    for segundos in (20, 40, 59):
        assert simulados.sinal(con, t, agora=INICIO + segundos)["entregue"] is False
    e = simulados.sinal(con, t, agora=INICIO + 75)
    assert e["entregue"] is True and e["restante"] == 0
    r = simulados.resultado(con, t)
    assert r["automatica"] is True
    assert (r["certas"], r["erradas"], r["em_branco"]) == (2, 1, 2)
    assert r["tempo_usado"] == 60
    assert total_de_respostas(con) == 3
    with pytest.raises(ErroDeUso) as erro:
        simulados.marcar(con, t, 4, "A", agora=INICIO + 80)
    assert erro.value.codigo == "entregue"


@pytest.mark.criterio("simulado-com-tempo.md", 4)
def test_programa_fechado_e_reaberto_guarda_o_tempo(con):
    s, t, codigos = novo(con, 20)
    for minuto in range(1, 11):  # dez minutos com a tela aberta, um sinal a cada 6 segundos
        for passo in range(10):
            simulados.sinal(con, t, agora=INICIO + (minuto - 1) * 60 + (passo + 1) * 6)
    assert simulados.estado(con, t, agora=INICIO + 600)["restante"] == 3000  # 50 minutos
    simulados.interromper_todas(con)  # o programa fecha e, ao abrir, faz isto
    e = simulados.estado(con, t, agora=INICIO + 600 + UMA_HORA)
    assert e["restante"] == 3000 and e["correndo"] is False and e["interrompida"] is True
    simulados.retomar(con, t, agora=INICIO + 600 + UMA_HORA)
    marcar(con, t, codigos, certas=1, agora=INICIO + 600 + UMA_HORA + 5)
    r = simulados.entregar(con, t, agora=INICIO + 600 + UMA_HORA + 10)
    assert r["interrompida"] is True
    assert r["tempo_usado"] == 610


def test_sem_sinal_por_muito_tempo_tambem_interrompe(con):
    """A janela fechada sem o programa fechar (ou o computador dormindo) para o tempo no último sinal."""
    s, t, codigos = novo(con, 5)
    simulados.sinal(con, t, agora=INICIO + 10)
    e = simulados.sinal(con, t, agora=INICIO + 10 + UMA_HORA)
    assert e["interrompida"] is True and e["correndo"] is False and e["restante"] == UMA_HORA - 10
    assert simulados.listar(con)["simulados"][0]["tentativas"][0]["situacao"] == "interrompida"


def test_sair_da_tela_interrompe_na_hora(con):
    s, t, _ = novo(con, 3)
    e = simulados.interromper(con, t, agora=INICIO + 12)
    assert (e["restante"], e["correndo"], e["interrompida"]) == (UMA_HORA - 12, False, True)
    simulados.retomar(con, t, agora=INICIO + 500)
    assert simulados.interromper(con, t, agora=INICIO + 510)["restante"] == UMA_HORA - 22


def test_programa_aberto_interrompe_o_simulado_que_corria(pasta):
    from contextlib import closing

    from programa.regras import banco
    from programa.servidor.aplicacao import Programa

    Programa(pasta)
    with closing(banco.abrir(pasta)) as con:
        s, t, _ = novo(con, 3)
        assert simulados.estado(con, t, agora=INICIO + 5)["correndo"] is True
    Programa(pasta)
    with closing(banco.abrir(pasta)) as con:
        e = simulados.estado(con, t, agora=INICIO + 6)
        assert e["correndo"] is False and e["interrompida"] is True


@pytest.mark.criterio("simulado-com-tempo.md", 5)
def test_entrega_entra_no_desempenho_geral(con):
    _, outras = fabrica.prova(con, 2, nome="Prova de antes")
    from programa.regras import resolucao
    resolucao.responder(con, outras[0], gabarito(con, outras[0]))
    resolucao.responder(con, outras[1], errada(con, outras[1]))
    antes = estatisticas.desempenho(con, {"periodo": "tudo"})["totais"]
    s, t, codigos = novo(con, 40)
    marcar(con, t, codigos, certas=30, erradas=6)
    simulados.entregar(con, t, agora=INICIO + 10)
    depois = estatisticas.desempenho(con, {"periodo": "tudo"})["totais"]
    assert depois["resolvidas"] - antes["resolvidas"] == 36
    assert depois["acertos"] - antes["acertos"] == 30
    assert depois["erros"] - antes["erros"] == 6
    # Respostas comuns, fora de cadernos, com o tempo de cada questão.
    linhas = con.execute("SELECT origem, caderno FROM resposta WHERE origem = 'simulado'").fetchall()
    assert len(linhas) == 36 and all(l["caderno"] is None for l in linhas)


@pytest.mark.criterio("simulado-com-tempo.md", 6)
def test_abandonar_nao_deixa_resposta(con):
    s, t, codigos = novo(con, 10)
    marcar(con, t, codigos, certas=5, erradas=2)
    simulados.abandonar(con, t)
    assert total_de_respostas(con) == 0
    assert simulados.listar(con) == {"simulados": [], "em_andamento": None}
    with pytest.raises(NaoEncontrado):
        simulados.estado(con, t)


def test_abandonar_a_segunda_tentativa_guarda_a_primeira(con):
    s, t, codigos = novo(con, 4)
    marcar(con, t, codigos, certas=4)
    simulados.entregar(con, t, agora=INICIO + 10)
    t2 = simulados.comecar(con, s, agora=INICIO + 100)
    marcar(con, t2, codigos, erradas=4, agora=INICIO + 105)
    simulados.abandonar(con, t2)
    assert total_de_respostas(con) == 4
    [linha] = simulados.listar(con)["simulados"]
    assert [x["nota"] for x in linha["tentativas"]] == [100.0]


@pytest.mark.criterio("simulado-com-tempo.md", 7)
def test_anuladas_dao_ponto_ou_saem_da_conta(con):
    prova, codigos = fabrica.prova(con, 40)
    con.execute("UPDATE questao SET situacao = 'anulada' WHERE codigo IN (?, ?)", (codigos[10], codigos[20]))
    resultados = {}
    for pontuam in (True, False):
        s = da_prova(con, prova, anuladas_pontuam=pontuam)
        t = simulados.comecar(con, s, agora=INICIO)
        for i, c in enumerate(codigos):  # as anuladas também podem ser marcadas: o usuário não sabe
            simulados.marcar(con, t, i, gabarito(con, c) or "A", agora=INICIO + 5)
        resultados[pontuam] = simulados.entregar(con, t, agora=INICIO + 10)
    assert (resultados[True]["nota"], resultados[True]["possiveis"]) == (100.0, 40)
    assert (resultados[False]["nota"], resultados[False]["possiveis"]) == (100.0, 38)
    assert resultados[True]["anuladas"] == 2
    # A anulada não vira resposta: 38 por simulado.
    assert total_de_respostas(con) == 76


@pytest.mark.criterio("simulado-com-tempo.md", 8)
def test_parte_abaixo_do_minimo_aparece_mesmo_com_nota_geral_maior(con):
    lista = [fabrica.questao(n, parte="Conhecimentos gerais") for n in range(1, 11)]
    lista += [fabrica.questao(n, parte="Conhecimentos específicos") for n in range(11, 21)]
    prova, codigos = fabrica.prova(con, lista=lista)
    preparo = simulados.preparacao(con, {"tipo": "prova", "prova": prova})
    assert [(p["nome"], p["questoes"]) for p in preparo["partes"]] == [("Conhecimentos gerais", 10), ("Conhecimentos específicos", 10)]
    s = da_prova(con, prova, partes=[{"valor": 1, "minimo": 50}, {"valor": 2}])
    t = simulados.comecar(con, s, agora=INICIO)
    marcar(con, t, codigos, certas=4, erradas=6)  # gerais: 40%
    marcar(con, t, codigos, certas=10, desde=10)  # específicos: 100%
    r = simulados.entregar(con, t, agora=INICIO + 10)
    gerais, especificos = r["partes"]
    assert (gerais["nota"], gerais["abaixo"]) == (40.0, True)
    assert (especificos["nota"], especificos["abaixo"]) == (100.0, False)
    assert r["nota"] == 80.0  # (4 + 20) / (10 + 20)


@pytest.mark.criterio("simulado-com-tempo.md", 9)
def test_entregar_informa_em_branco_e_para_rever(con):
    s, t, codigos = novo(con, 10)
    marcar(con, t, codigos, certas=6)
    simulados.rever(con, t, 1, True, agora=INICIO + 6)
    simulados.rever(con, t, 8, True, agora=INICIO + 6)
    e = simulados.estado(con, t, agora=INICIO + 7)
    assert (e["em_branco"], e["para_rever"]) == (4, 2)
    assert [m["posicao"] for m in e["mapa"] if m["rever"]] == [1, 8]


@pytest.mark.criterio("simulado-com-tempo.md", 10)
def test_refazer_comeca_em_branco_e_mostra_as_duas_notas(con):
    s, t, codigos = novo(con, 10)
    marcar(con, t, codigos, certas=5, erradas=5)
    simulados.entregar(con, t, agora=INICIO + 10)
    t2 = simulados.comecar(con, s, agora=INICIO + 100)
    e = simulados.estado(con, t2, agora=INICIO + 101)
    assert e["numero"] == 2 and e["em_branco"] == 10 and e["restante"] == UMA_HORA - 1
    assert simulados.questao(con, t2, 0)["marca"] == {"alternativa": None, "rever": False}
    marcar(con, t2, codigos, certas=9, agora=INICIO + 105)
    r = simulados.entregar(con, t2, agora=INICIO + 110)
    assert [(x["numero"], x["nota"], x["esta"]) for x in r["tentativas"]] == [(1, 50.0, False), (2, 90.0, True)]


@pytest.mark.criterio("simulado-com-tempo.md", 11)
def test_simulado_de_um_caderno_nao_muda_o_placar_dele(con):
    _, codigos = fabrica.prova(con, 20)
    caderno = cadernos.de_codigos(con, "Caderno de 20", codigos)
    from programa.regras import resolucao
    resolucao.responder(con, codigos[0], gabarito(con, codigos[0]), caderno=caderno)
    antes = cadernos.desempenho(con, [caderno])
    s = simulados.criar(con, {"tipo": "caderno", "caderno": caderno}, "Do caderno", UMA_HORA)
    t = simulados.comecar(con, s, agora=INICIO)
    ordem = [m["codigo"] for m in simulados.estado(con, t, agora=INICIO + 1)["mapa"]]
    marcar(con, t, ordem, certas=10, erradas=10)
    simulados.entregar(con, t, agora=INICIO + 10)
    assert cadernos.desempenho(con, [caderno]) == antes == {"questoes": 20, "resolvidas": 1, "acertos": 1, "erros": 0}


# Outras regras da página


def test_lista_fica_fixa_mesmo_que_o_caderno_mude(con):
    _, codigos = fabrica.prova(con, 6)
    caderno = cadernos.de_codigos(con, "Muda depois", codigos[:4])
    s = simulados.criar(con, {"tipo": "caderno", "caderno": caderno}, "Fixo", UMA_HORA)
    con.execute("DELETE FROM caderno_item WHERE caderno = ? AND questao = ?", (caderno, codigos[0]))
    t = simulados.comecar(con, s, agora=INICIO)
    assert sorted(m["codigo"] for m in simulados.estado(con, t, agora=INICIO + 1)["mapa"]) == codigos[:4]


def test_sem_gabarito_e_discursivas_ficam_de_fora_e_a_preparacao_conta(con):
    lista = [fabrica.questao(n) for n in range(1, 6)]
    lista[0]["resposta"] = None
    lista += [fabrica.questao(6, tipo="discursiva"), fabrica.questao(7, tipo="certo_errado")]
    prova, codigos = fabrica.prova(con, lista=lista)
    con.execute("UPDATE questao SET situacao = 'anulada', resposta = NULL WHERE codigo = ?", (codigos[1],))
    p = simulados.preparacao(con, {"tipo": "prova", "prova": prova})
    assert p["fora"] == {"sem_gabarito": 1, "discursivas": 1}
    assert p["questoes"] == 5  # a anulada fica, mesmo sem gabarito
    assert p["tempo_sugerido"] == 5 * 3 * 60
    assert p["nome"] == "Prova objetiva de Analista · Banca Fictícia · 2025"


def test_origem_sem_questao_valida_nao_cria(con):
    prova, _ = fabrica.prova(con, lista=[fabrica.questao(1, tipo="discursiva")])
    with pytest.raises(ErroDeUso) as erro:
        da_prova(con, prova)
    assert erro.value.codigo == "vazio"


@pytest.mark.parametrize("tempo", [59, 36001, 90.5, None])
def test_tempo_de_um_minuto_a_dez_horas(con, tempo):
    prova, _ = fabrica.prova(con, 2)
    with pytest.raises(ErroDeUso) as erro:
        da_prova(con, prova, tempo=tempo)
    assert erro.value.extra["campos"] == ["tempo"]


def test_tempo_sugerido_fica_entre_os_limites(con):
    prova, _ = fabrica.prova(con, 1)
    assert simulados.preparacao(con, {"tipo": "prova", "prova": prova})["tempo_sugerido"] == 180
    _, muitas = fabrica.prova(con, 250, nome="Prova enorme")
    caderno = cadernos.de_codigos(con, "Enorme", muitas)
    assert simulados.preparacao(con, {"tipo": "caderno", "caderno": caderno})["tempo_sugerido"] == simulados.TEMPO_MAXIMO


def test_so_um_simulado_corre_por_vez(con):
    s, t, _ = novo(con, 3)
    prova, _ = fabrica.prova(con, 3, nome="Outra")
    outro = da_prova(con, prova, nome="Outro")
    with pytest.raises(ErroDeUso) as erro:
        simulados.comecar(con, outro, agora=INICIO + 5)
    assert erro.value.codigo == "simulado_em_andamento"
    assert simulados.em_andamento(con) == t
    simulados.sinal(con, t, agora=simulados.relogio())  # a preparação usa o relógio de verdade
    assert simulados.preparacao(con, {"tipo": "prova", "prova": prova})["em_andamento"] == {"tentativa": t, "nome": "Simulado inventado"}
    simulados.abandonar(con, t)
    assert simulados.comecar(con, outro, agora=INICIO + 6)


def test_simulado_do_filtro_sorteia_a_quantidade_pedida(con):
    fabrica.prova(con, 80)
    origem = {"tipo": "filtro", "criterios": {"formato": "objetivas"}}
    p = simulados.preparacao(con, origem)
    assert (p["questoes"], p["disponiveis"], p["maximo_do_filtro"]) == (simulados.PADRAO_DO_FILTRO, 80, simulados.MAXIMO_DO_FILTRO)
    assert [x["nome"] for x in p["partes"]] == ["Questões"]
    s = simulados.criar(con, {**origem, "quantidade": 12}, "Do filtro", UMA_HORA)
    t = simulados.comecar(con, s, agora=INICIO)
    assert simulados.estado(con, t, agora=INICIO + 1)["total"] == 12
    for pedida in (0, 301, "10"):
        with pytest.raises(ErroDeUso):
            simulados.preparacao(con, {**origem, "quantidade": pedida})


def test_pausa_so_quando_permitida_e_para_o_tempo(con):
    s, t, _ = novo(con, 3)
    with pytest.raises(ErroDeUso) as erro:
        simulados.pausar(con, t, agora=INICIO + 5)
    assert erro.value.codigo == "sem_pausa"
    simulados.abandonar(con, t)
    s, t, _ = novo(con, 3, pausa=True)
    assert simulados.pausar(con, t, agora=INICIO + 20)["pausada"] is True
    assert simulados.estado(con, t, agora=INICIO + 500)["restante"] == UMA_HORA - 20
    assert simulados.listar(con)["simulados"][0]["tentativas"][0]["situacao"] == "pausada"
    simulados.retomar(con, t, agora=INICIO + 500)
    assert simulados.sinal(con, t, agora=INICIO + 510)["restante"] == UMA_HORA - 30
    r_estado = simulados.estado(con, t, agora=INICIO + 511)
    assert r_estado["interrompida"] is False  # pausa não é interrupção


def test_avisos_dos_ultimos_10_minutos_e_do_ultimo_minuto_uma_vez_cada(con):
    s, t, _ = novo(con, 3, tempo=11 * 60)
    vistos = []
    agora = INICIO
    while agora < INICIO + 11 * 60 - 5:
        agora += 10
        vistos += simulados.sinal(con, t, agora=agora)["avisos"]
    assert vistos == [600, 60]


def test_tempo_por_questao_e_posicao(con):
    s, t, codigos = novo(con, 3)
    simulados.sinal(con, t, posicao=0, agora=INICIO + 20)
    simulados.sinal(con, t, posicao=1, agora=INICIO + 30)  # 30 s na primeira
    simulados.sinal(con, t, posicao=1, agora=INICIO + 45)  # 15 s na segunda
    marcar(con, t, codigos, certas=2, agora=INICIO + 46)
    assert simulados.estado(con, t, agora=INICIO + 46)["posicao"] == 1
    r = simulados.entregar(con, t, agora=INICIO + 50)
    assert [q["tempo"] for q in r["questoes"]] == [30, 20, 0]
    tempos = [x[0] for x in con.execute("SELECT tempo FROM resposta ORDER BY questao")]
    assert tempos == [30, 20]
    with pytest.raises(ErroDeUso):
        simulados.sinal(con, simulados.comecar(con, s, agora=INICIO + 60), posicao=3, agora=INICIO + 61)


def test_gabarito_mudado_depois_recalcula_e_guarda_a_nota_anterior(con):
    s, t, codigos = novo(con, 4)
    marcar(con, t, codigos, certas=2, erradas=2)
    assert simulados.entregar(con, t, agora=INICIO + 10)["nota"] == 50.0
    con.execute("UPDATE questao SET resposta = ? WHERE codigo = ?", (errada(con, codigos[2]), codigos[2]))
    r = simulados.resultado(con, t)
    assert (r["nota"], r["nota_anterior"]) == (75.0, 50.0)


def test_resultado_por_materia_e_lista_com_marcada_e_correta(con):
    from programa.regras import arvore
    a, _ = arvore.criar(con, "Matéria inventada")
    prova, codigos = fabrica.prova(con, 3, no=a)
    s = da_prova(con, prova)
    t = simulados.comecar(con, s, agora=INICIO)
    marcar(con, t, codigos, certas=1, erradas=1)
    r = simulados.entregar(con, t, agora=INICIO + 10)
    assert [(m["materia"], m["certas"], m["erradas"], m["em_branco"]) for m in r["materias"]] == [("Matéria inventada", 1, 1, 1)]
    primeira, segunda, terceira = r["questoes"]
    assert primeira["marcada"] == primeira["correta"] == gabarito(con, codigos[0])
    assert segunda["situacao"] == "errada" and segunda["marcada"] != segunda["correta"]
    assert terceira["situacao"] == "branco" and terceira["marcada"] is None


def test_caderno_com_as_erradas(con):
    s, t, codigos = novo(con, 5)
    marcar(con, t, codigos, certas=3, erradas=2)
    simulados.entregar(con, t, agora=INICIO + 10)
    caderno = simulados.caderno_das_erradas(con, t, "Erradas do simulado")
    assert sorted(cadernos.codigos_do_caderno(con, caderno)) == sorted(codigos[3:5])
    s2, t2, codigos2 = novo(con, 2)
    marcar(con, t2, codigos2, certas=2, agora=INICIO + 5)
    simulados.entregar(con, t2, agora=INICIO + 10)
    with pytest.raises(ErroDeUso) as erro:
        simulados.caderno_das_erradas(con, t2, "Nenhuma")
    assert erro.value.codigo == "sem_erradas"


def test_resultado_antes_da_entrega_nao_existe(con):
    s, t, _ = novo(con, 2)
    with pytest.raises(ErroDeUso) as erro:
        simulados.resultado(con, t)
    assert erro.value.codigo == "nao_entregue"


def test_listar_mostra_feitos_e_em_andamento(con):
    s, t, codigos = novo(con, 4)
    marcar(con, t, codigos, certas=3)
    simulados.entregar(con, t, agora=INICIO + 10)
    t2 = simulados.comecar(con, s, agora=simulados.relogio())
    lista = simulados.listar(con)
    assert lista["em_andamento"] == t2
    [linha] = lista["simulados"]
    assert linha["questoes"] == 4
    assert [(x["numero"], x["situacao"], x["nota"]) for x in linha["tentativas"]] == [(1, "entregue", 75.0), (2, "em_andamento", None)]
