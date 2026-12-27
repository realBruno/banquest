"""O algoritmo da revisão espaçada (FSRS-6, o do Anki). Os números esperados foram conferidos, em 25/12/2026,
com a biblioteca oficial (py-fsrs 6.3.4) e com o Anki 26.11."""

from datetime import datetime, timedelta, timezone

import pytest

from programa.regras import memoria as m

FUSO = timezone(timedelta(hours=-3))
TARDE = datetime(2027, 3, 1, 15, 0, tzinfo=FUSO)


def perto(a, b, folga=1e-4):
    return abs(a - b) <= folga * max(1, abs(b))


def em_revisao(estabilidade, dificuldade, passados, prazo, lapsos=0):
    return m.Memoria(m.REVISAO, 0, estabilidade, dificuldade, TARDE - timedelta(days=passados), TARDE, prazo, 5, lapsos)


@pytest.mark.criterio("PLANO.md#etapa-9", 1)
def test_primeira_resposta_da_os_valores_do_anki():
    p = m.proximas(None, TARDE)
    assert [(x.situacao, x.passo) for x in p.values()] == [(m.APRENDENDO, 0), (m.APRENDENDO, 0), (m.APRENDENDO, 1), (m.REVISAO, 0)]
    assert [(x.vence - TARDE).total_seconds() for x in list(p.values())[:3]] == [60, 330, 600]
    assert [round(x.estabilidade, 4) for x in p.values()] == [0.212, 1.2931, 2.3065, 8.2956]
    assert [round(x.dificuldade, 4) for x in p.values()] == [6.4133, 5.1122, 2.1181, 1.0]
    assert 6 <= p[m.FACIL].dias <= 10


@pytest.mark.criterio("PLANO.md#etapa-9", 1)
def test_no_ultimo_passo_a_nota_boa_leva_aos_dias():
    x = m.Memoria(m.APRENDENDO, 1, 1.5, 6.0, TARDE - timedelta(minutes=10), TARDE, 0, 3, 0)
    p = m.proximas(x, TARDE)
    assert perto(p[1].estabilidade, 0.51854) and perto(p[3].estabilidade, 1.534587) and perto(p[4].estabilidade, 2.639954)
    assert (p[1].passo, p[2].passo, (p[2].vence - TARDE).seconds) == (0, 1, 600)
    assert (p[3].situacao, p[3].dias) == (m.REVISAO, 2)
    assert (p[4].situacao, p[4].dias) == (m.REVISAO, 3)


@pytest.mark.criterio("PLANO.md#etapa-9", 1)
def test_acertar_na_hora_certa_afasta_e_errar_aproxima():
    p = m.proximas(em_revisao(10, 5, 10, 10), TARDE)
    assert p[1].estabilidade < 10 < p[2].estabilidade < p[3].estabilidade < p[4].estabilidade
    assert p[1].situacao == m.REAPRENDENDO and p[1].lapsos == 1 and (p[1].vence - TARDE) == timedelta(minutes=10)
    assert 10 < p[2].dias < p[3].dias < p[4].dias
    assert p[1].dificuldade > p[2].dificuldade > p[3].dificuldade > p[4].dificuldade


def test_a_estabilidade_e_o_prazo_em_que_a_chance_chega_a_90():
    assert perto(m.lembranca(37.5, 37.5), 0.9)
    assert perto(m.prazo_exato(37.5, 0.9), 37.5)
    assert m.prazo_exato(37.5, 0.8) > 37.5 > m.prazo_exato(37.5, 0.95)


@pytest.mark.criterio("PLANO.md#etapa-9", 1)
@pytest.mark.parametrize("estabilidade, dificuldade, passados, prazo", [(3.7, 8.9, 1, 1), (37, 9.9, 21, 45), (365, 1.9, 672, 217), (0.4, 10, 3, 1)])
def test_os_botoes_nunca_empatam_e_quem_acerta_nao_volta_antes(estabilidade, dificuldade, passados, prazo):
    for semente in range(200):
        p = m.proximas(em_revisao(estabilidade, dificuldade, passados, prazo), TARDE, semente=semente)
        assert p[2].dias < p[3].dias < p[4].dias
        if m.prazo_exato(p[3].estabilidade, 0.9) >= prazo + 1:
            assert p[3].dias > prazo


def test_a_variacao_espalha_questoes_estudadas_juntas_e_e_fixa_para_cada_uma():
    dias = [m.responder(em_revisao(30, 5, 30, 30), m.BOM, TARDE, semente=s).dias for s in range(300)]
    exato = m.prazo_exato(m.responder(em_revisao(30, 5, 30, 30), m.BOM, TARDE).estabilidade, 0.9)
    assert len(set(dias)) > 5 and all(abs(d - exato) < 0.12 * exato for d in dias)
    assert dias == [m.responder(em_revisao(30, 5, 30, 30), m.BOM, TARDE, semente=s).dias for s in range(300)]


def test_retencao_maior_traz_mais_cedo_e_o_maximo_e_respeitado():
    x = em_revisao(60, 5, 60, 60)
    dias = [m.responder(x, m.BOM, TARDE, m.Opcoes(retencao=r)).dias for r in (0.8, 0.9, 0.95)]
    assert dias[0] > dias[1] > dias[2]
    assert [y.dias for y in list(m.proximas(x, TARDE, m.Opcoes(maximo=30)).values())[1:]] == [30, 30, 30]


@pytest.mark.criterio("PLANO.md#etapa-9", 1)
def test_o_dia_vira_as_quatro_da_manha():
    noite = datetime(2027, 3, 2, 1, 30, tzinfo=FUSO)
    assert m.dia_de(noite) == TARDE.date()
    x = m.responder(None, m.FACIL, noite)
    assert x.vence == datetime(2027, 3, 1, 4, tzinfo=FUSO) + timedelta(days=x.dias)
    # Respondida às 23h e de novo à 1h30: é o mesmo dia de estudo.
    antes = m.responder(None, m.BOM, TARDE.replace(hour=23))
    cedo = m.responder(antes, m.BOM, TARDE.replace(hour=23, minute=20))
    assert m.responder(antes, m.BOM, noite).estabilidade == cedo.estabilidade
    # Depois das 4h, já é outro dia: a estabilidade cresce mais.
    assert m.responder(antes, m.BOM, noite.replace(hour=5)).estabilidade > cedo.estabilidade


def test_passo_que_atravessa_o_dia_vira_prazo_em_dias():
    p = m.proximas(None, TARDE, m.Opcoes(passos=(1, 1440)))
    assert (p[m.BOM].situacao, p[m.BOM].dias) == (m.APRENDENDO, 1)
    assert p[m.BOM].vence == datetime(2027, 3, 2, 4, tzinfo=FUSO)


def test_sem_passos_vai_direto_para_os_dias():
    opcoes = m.Opcoes(passos=(), passos_de_novo=())
    assert [x.situacao for x in m.proximas(None, TARDE, opcoes).values()] == [m.REVISAO] * 4
    errou = m.proximas(em_revisao(10, 5, 10, 10), TARDE, opcoes)[m.DE_NOVO]
    assert errou.situacao == m.REVISAO and errou.dias >= 1 and errou.lapsos == 1


def test_a_questao_que_nao_fixa_avisa_no_oitavo_erro_e_depois_a_cada_quatro():
    assert [n for n in range(1, 25) if m.parou(n)] == [8, 12, 16, 20, 24]


def test_prazos_por_extenso():
    p = m.proximas(None, TARDE)
    assert [m.por_extenso(p[n], TARDE) for n in (1, 2, 3)] == ["1 min", "6 min", "10 min"]
    from dataclasses import replace

    dito = lambda d: m.por_extenso(replace(p[4], dias=d), TARDE)  # noqa: E731
    assert [dito(d) for d in (1, 9, 45, 61, 365, 900)] == ["1 dia", "9 dias", "1,5 meses", "2 meses", "1 ano", "2,5 anos"]


def test_guardar_e_ler_devolve_o_mesmo():
    x = m.responder(em_revisao(12.3, 4.5, 9, 12, 2), m.DIFICIL, TARDE)
    assert m.ler(m.guardar(x)) == x
    assert m.guardar(None) is None and m.ler(None) is None


# (nota, dias desde a anterior, estabilidade, dificuldade), calculado com a biblioteca oficial (py-fsrs 6.3.4).
HISTORICO = [
    (3, 0, 2.3065, 2.1181), (3, 0, 2.3065, 2.1112), (3, 2, 10.971, 2.1043), (3, 11, 46.3169, 2.0975),
    (2, 45, 115.3918, 4.7392), (1, 60, 3.7195, 8.256), (3, 0, 3.7195, 8.243), (3, 3, 7.5119, 8.23),
    (4, 10, 25.7955, 7.6238), (3, 60, 72.7602, 7.6114), (1, 0, 19.4831, 9.2001), (3, 1, 20.3203, 9.1861),
]


@pytest.mark.criterio("PLANO.md#etapa-9", 1)
def test_um_historico_inteiro_da_os_numeros_da_biblioteca_oficial():
    x, momento = None, TARDE
    for nota, dias, estabilidade, dificuldade in HISTORICO:
        momento += timedelta(days=dias)
        x = m.responder(x, nota, momento)
        assert perto(x.estabilidade, estabilidade) and perto(x.dificuldade, dificuldade)
