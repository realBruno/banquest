"""Estatísticas, sequência da meta e revisão, pelas regras (sem tela). Questões inventadas."""

import random
from collections import defaultdict
from datetime import date, timedelta

import pytest

from programa.regras import arvore, cadernos, estatisticas, favoritas, preferencias, resolucao, respostas, revisao
from programa.regras.erros import ErroDeUso, NaoEncontrado
from testes import fabrica

HOJE = date(2026, 12, 22)


def certa(con, codigo):
    return con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]


def errada(con, codigo):
    return next(letra for letra in "ABCDE" if letra != certa(con, codigo))


def responder(con, codigo, acerto=True, caderno=None, dia=HOJE, hora="10:00:00"):
    """Responde pelo caminho de sempre e põe a resposta no dia pedido."""
    letra = certa(con, codigo) if acerto else errada(con, codigo)
    resolucao.responder(con, codigo, letra, caderno=caderno)
    novo = con.execute("SELECT max(id) FROM resposta").fetchone()[0]
    con.execute("UPDATE resposta SET data = ? WHERE id = ?", (f"{dia.isoformat()}T{hora}-03:00", novo))
    return novo


def desempenho(con, **recorte):
    return estatisticas.desempenho(con, recorte, hoje_=HOJE)


def caderno_de(con, codigos, nome="Caderno", pasta=None):
    return cadernos.de_codigos(con, nome, codigos, pasta)


# Desempenho


@pytest.mark.criterio("estatisticas.md", 2)
def test_cinco_acertos_e_dois_erros_dao_71_43(con):
    _, codigos = fabrica.prova(con, 7)
    for c in codigos[:5]:
        responder(con, c)
    for c in codigos[5:]:
        responder(con, c, acerto=False)
    t = desempenho(con)["totais"]
    assert (t["resolvidas"], t["acertos"], t["erros"], t["geral"]) == (7, 5, 2, 71.43)


@pytest.mark.criterio("decisoes.md", 3)
def test_discursiva_feita_fica_fora_do_geral(con):
    lista = [fabrica.questao(n) for n in range(1, 8)] + [fabrica.questao(8, tipo="discursiva")]
    _, codigos = fabrica.prova(con, lista=lista)
    caderno = caderno_de(con, codigos)
    for c in codigos[:5]:
        responder(con, c, caderno=caderno)
    for c in codigos[5:7]:
        responder(con, c, acerto=False, caderno=caderno)
    resolucao.responder(con, codigos[7], None, caderno=caderno)
    t = estatisticas.desempenho(con)["totais"]
    assert (t["geral"], t["resolvidas"], t["feitas"]) == (71.43, 7, 1)


@pytest.mark.criterio("estatisticas.md", 1)
def test_o_periodo_padrao_e_de_7_dias_e_conta_hoje(con):
    _, codigos = fabrica.prova(con, 4)
    responder(con, codigos[0], dia=HOJE)
    responder(con, codigos[1], dia=HOJE - timedelta(days=6))
    responder(con, codigos[2], dia=HOJE - timedelta(days=7))  # fora dos 7 dias
    d = desempenho(con)
    assert d["recorte"]["periodo"] == "7" and d["totais"]["resolvidas"] == 2
    assert desempenho(con, periodo="hoje")["totais"]["resolvidas"] == 1
    assert desempenho(con, periodo="tudo")["totais"]["resolvidas"] == 3


@pytest.mark.criterio("estatisticas.md", 3)
def test_errada_num_caderno_e_certa_em_outro_conta_as_duas(con):
    _, codigos = fabrica.prova(con, 1)
    um, outro = caderno_de(con, codigos, "Um"), caderno_de(con, codigos, "Outro")
    responder(con, codigos[0], acerto=False, caderno=um, hora="09:00:00")
    responder(con, codigos[0], caderno=outro, hora="10:00:00")
    t = desempenho(con)["totais"]
    assert (t["acertos"], t["erros"]) == (1, 1)
    preferencias.guardar(con, {"estatisticas.contagem": "ultima"})
    t = desempenho(con)["totais"]
    assert (t["acertos"], t["erros"]) == (1, 0)


@pytest.mark.criterio("estatisticas.md", 4)
def test_erro_zerado_no_caderno_continua_contando(con):
    _, codigos = fabrica.prova(con, 2)
    caderno = caderno_de(con, codigos)
    responder(con, codigos[0], acerto=False, caderno=caderno)
    responder(con, codigos[1], caderno=caderno)
    resolucao.zerar(con, caderno, "todas")
    assert resolucao.placar(con, caderno)["resolvidas"] == 0
    t = desempenho(con)["totais"]
    assert (t["resolvidas"], t["erros"]) == (2, 1)
    cadernos.excluir(con, [caderno])  # D26: excluir o caderno também não muda
    assert desempenho(con)["totais"]["resolvidas"] == 2


@pytest.mark.criterio("estatisticas.md", 5)
def test_unir_com_importacao_de_respostas_nao_muda_os_totais(con):
    _, codigos = fabrica.prova(con, 6)
    grande, pequeno = caderno_de(con, codigos, "Grande"), caderno_de(con, codigos[:2], "Pequeno")
    responder(con, codigos[0], caderno=pequeno)
    responder(con, codigos[1], acerto=False, caderno=grande)
    antes = desempenho(con)["totais"]
    unido = cadernos.unir(con, [grande, pequeno], "Unido", importar_respostas=True)
    assert resolucao.placar(con, unido)["resolvidas"] == 2
    cadernos.importar_respostas(con, grande)
    assert desempenho(con)["totais"] == antes


@pytest.mark.criterio("estatisticas.md", 6)
def test_liquida_de_80_certas_e_20_erradas_da_60(con):
    _, codigos = fabrica.prova(con, 100)
    for n, c in enumerate(codigos):
        responder(con, c, acerto=n < 80)
    assert desempenho(con)["totais"]["geral"] == 80
    preferencias.guardar(con, {"estatisticas.pontuacao": "liquida"})
    assert desempenho(con)["totais"]["geral"] == 60


def test_liquida_negativa_aparece_com_o_sinal(con):
    """D22: 2 acertos e 5 erros em 7 dão −42,86%."""
    _, codigos = fabrica.prova(con, 7)
    for n, c in enumerate(codigos):
        responder(con, c, acerto=n < 2)
    preferencias.guardar(con, {"estatisticas.pontuacao": "liquida"})
    assert desempenho(con)["totais"]["geral"] == -42.86


@pytest.mark.criterio("decisoes.md", 5)
def test_peso_2_e_peso_1_dao_70(con):
    a, _ = arvore.criar(con, "Matéria A")
    b, _ = arvore.criar(con, "Matéria B")
    _, de_a = fabrica.prova(con, 10, no=a)
    _, de_b = fabrica.prova(con, 10, no=b, orgao="Outro órgão")
    for n, c in enumerate(de_a):
        responder(con, c, acerto=n < 8)
    for n, c in enumerate(de_b):
        responder(con, c, acerto=n < 5)
    assert desempenho(con)["totais"]["geral"] == 65  # pesos iguais: 13 em 20
    estatisticas.guardar_configuracao(con, materias=[{"no": a, "peso": 2}, {"no": b, "peso": 1}])
    assert desempenho(con)["totais"]["geral"] == 70
    estatisticas.guardar_configuracao(con, materias=[{"no": b, "peso": 0}])  # peso 0 tira do geral
    assert desempenho(con)["totais"]["geral"] == 80
    with pytest.raises(ErroDeUso, match="0 a 10"):
        estatisticas.guardar_configuracao(con, materias=[{"no": a, "peso": 11}])


def test_materia_oculta_some_das_contas(con):
    a, _ = arvore.criar(con, "Visível")
    b, _ = arvore.criar(con, "Escondida")
    _, de_a = fabrica.prova(con, 2, no=a)
    _, de_b = fabrica.prova(con, 3, no=b, orgao="Outro órgão")
    for c in de_a + de_b:
        responder(con, c)
    estatisticas.guardar_configuracao(con, materias=[{"no": b, "oculta": True}])
    d = desempenho(con)
    assert d["totais"]["resolvidas"] == 2 and [l["nome"] for l in d["linhas"]] == ["Visível"]
    assert [m["rotulo"] for m in estatisticas.valores(con)["materias"]] == ["Visível", "Sem matéria"]
    assert {m["nome"]: m["oculta"] for m in estatisticas.configuracao(con)["materias"]} == {"Visível": False, "Escondida": True}


def test_tabela_por_materia_com_os_assuntos(con):
    arvore.colar(con, "Meteorologia\n  Nuvens\n    Cúmulos\n  Ventos")
    nos = {n: i for i, n in con.execute("SELECT id, nome FROM no")}
    _, cumulos = fabrica.prova(con, 3, no=nos["Cúmulos"])
    _, ventos = fabrica.prova(con, 2, no=nos["Ventos"], orgao="Outro")
    _, soltas = fabrica.prova(con, 1, orgao="Mais um")
    for c in cumulos[:2] + ventos:
        responder(con, c)
    responder(con, cumulos[2], acerto=False)
    responder(con, soltas[0])
    linhas = desempenho(con)["linhas"]
    assert [(l["nome"], l["resolvidas"], l["acertos"]) for l in linhas] == [("Meteorologia", 5, 4), ("Sem matéria", 1, 1)]
    assuntos = [(a["nome"], a["resolvidas"], a["percentual"]) for a in linhas[0]["assuntos"]]
    assert assuntos == [("Nuvens › Cúmulos", 3, 66.67), ("Ventos", 2, 100)]
    assert desempenho(con)["totais"]["materias"] == 1


def test_linha_sem_assunto_nao_se_confunde_com_a_materia(con):
    arvore.colar(con, "Meteorologia\n  Ventos")
    nos = {n: i for i, n in con.execute("SELECT id, nome FROM no")}
    _, presas = fabrica.prova(con, 2, no=nos["Meteorologia"])
    _, ventos = fabrica.prova(con, 3, no=nos["Ventos"], orgao="Outro")
    for c in presas + ventos:
        responder(con, c)
    (linha,) = desempenho(con)["linhas"]
    assert linha["no"] == nos["Meteorologia"]
    sem_assunto = next(a for a in linha["assuntos"] if a["nome"] == "Sem assunto")
    assert sem_assunto["no"] == -nos["Meteorologia"] and sem_assunto["resolvidas"] == 2
    recorte = {"periodo": "tudo"}
    assert sorted(estatisticas.codigos_da_selecao(con, recorte, [sem_assunto["no"]], hoje_=HOJE)) == sorted(presas)
    assert len(estatisticas.codigos_da_selecao(con, recorte, [linha["no"]], hoje_=HOJE)) == 5
    assert desempenho(con, periodo="tudo", nos=[sem_assunto["no"]])["totais"]["resolvidas"] == 2
    assert estatisticas.previa_de_apagar(con, [sem_assunto["no"]]) == {"respostas": 2}


@pytest.mark.criterio("classificar.md", 7)
def test_assunto_movido_leva_as_respostas_para_a_materia_nova(con):
    arvore.colar(con, "Direito\n  Atos\nContabilidade")
    nos = {n: i for i, n in con.execute("SELECT id, nome FROM no")}
    _, codigos = fabrica.prova(con, 5, no=nos["Atos"])
    for c in codigos:
        responder(con, c)
    assert [l["nome"] for l in desempenho(con)["linhas"]] == ["Direito"]
    arvore.mover(con, nos["Atos"], nos["Contabilidade"])
    linhas = desempenho(con)["linhas"]
    assert [(l["nome"], l["resolvidas"]) for l in linhas] == [("Contabilidade", 5)]
    assert linhas[0]["assuntos"][0]["nome"] == "Atos"


def test_filtros_de_materia_banca_e_dificuldade(con):
    a, _ = arvore.criar(con, "Matéria A")
    _, de_a = fabrica.prova(con, 3, no=a, banca="Banca Um")
    _, outras = fabrica.prova(con, 2, banca="Banca Dois", orgao="Outro")
    con.execute("UPDATE questao SET dificuldade = 4 WHERE codigo = ?", (outras[0],))
    for c in de_a + outras:
        responder(con, c)
    assert desempenho(con, nos=[a])["totais"]["resolvidas"] == 3
    assert desempenho(con, nos=[0])["totais"]["resolvidas"] == 2  # sem matéria
    assert desempenho(con, bancas=["Banca Dois"])["totais"]["resolvidas"] == 2
    assert desempenho(con, dificuldades=[4])["totais"]["resolvidas"] == 1
    assert desempenho(con, dificuldades=[0])["totais"]["resolvidas"] == 4
    assert [b["valor"] for b in estatisticas.valores(con)["bancas"]] == ["Banca Dois", "Banca Um"]
    faixas = {d["valor"]: d["respostas"] for d in estatisticas.valores(con)["dificuldades"]}
    assert faixas == {1: 0, 2: 0, 3: 0, 4: 1, 5: 0, 0: 4}


@pytest.mark.criterio("estatisticas.md", 12)
def test_pasta_conta_so_as_respostas_dos_cadernos_dela(con):
    _, codigos = fabrica.prova(con, 8)
    concurso = cadernos.criar_pasta(con, "Concurso")
    caderno = caderno_de(con, codigos[:6], pasta=concurso)
    for c in codigos[:6]:
        responder(con, c, caderno=caderno)
    for c in codigos[6:]:
        responder(con, c)  # prévia: fora de cadernos
    assert desempenho(con)["totais"]["resolvidas"] == 8  # D24: começa com tudo marcado
    assert desempenho(con, pastas=[concurso])["totais"]["resolvidas"] == 6
    assert desempenho(con, pastas=[0])["totais"]["resolvidas"] == 2
    assert desempenho(con, pastas=[])["totais"]["resolvidas"] == 0  # nenhuma pasta, nenhum resultado
    sub = cadernos.criar_pasta(con, "Simulados", concurso)
    cadernos.mover(con, [caderno], sub)
    assert desempenho(con, pastas=[concurso])["totais"]["resolvidas"] == 6  # a pasta leva as subpastas


@pytest.mark.criterio("estatisticas.md", 13)
def test_pasta_sem_respostas_nao_tem_resultado(con):
    _, codigos = fabrica.prova(con, 2)
    vazia = cadernos.criar_pasta(con, "Vazia")
    for c in codigos:
        responder(con, c)
    d = desempenho(con, pastas=[vazia])
    assert d["totais"]["resolvidas"] == 0 and d["linhas"] == [] and d["totais"]["geral"] is None


def test_anulada_tem_contador_proprio(con):
    _, codigos = fabrica.prova(con, 3)
    for c in codigos:
        responder(con, c)
    con.execute("UPDATE questao SET situacao = 'anulada' WHERE codigo = ?", (codigos[0],))
    respostas.recalcular(con, [codigos[0]])
    t = desempenho(con)["totais"]
    assert (t["resolvidas"], t["anuladas"], t["geral"]) == (2, 1, 100)


def test_intervalo_e_periodos(con):
    r = estatisticas.conferir({"periodo": "intervalo", "de": "2026-12-01", "ate": "2026-12-10"})
    assert estatisticas.intervalo(r, HOJE) == (date(2026, 12, 1), date(2026, 12, 10))
    assert estatisticas.intervalo({"periodo": "mes_passado"}, HOJE) == (date(2026, 11, 1), date(2026, 11, 30))
    assert estatisticas.intervalo({"periodo": "mes"}, HOJE) == (date(2026, 12, 1), HOJE)
    assert estatisticas.intervalo({"periodo": "6m"}, date(2026, 8, 31)) == (date(2026, 3, 1), date(2026, 8, 31))
    assert estatisticas.intervalo({"periodo": "ontem"}, HOJE) == (HOJE - timedelta(days=1),) * 2
    with pytest.raises(ErroDeUso, match="depois da final"):
        estatisticas.conferir({"periodo": "intervalo", "de": "2026-12-10", "ate": "2026-12-01"})
    with pytest.raises(ErroDeUso, match="não existe"):
        estatisticas.conferir({"periodo": "século"})


# Evolução e atividades


@pytest.mark.criterio("estatisticas.md", 10)
def test_dias_sem_estudo_aparecem_com_zero(con):
    _, codigos = fabrica.prova(con, 3)
    responder(con, codigos[0], dia=HOJE - timedelta(days=5))
    responder(con, codigos[1], acerto=False, dia=HOJE - timedelta(days=5))
    responder(con, codigos[2], dia=HOJE)
    dias = estatisticas.evolucao(con, {}, hoje_=HOJE)["dias"]
    assert [d["dia"] for d in dias] == [(HOJE - timedelta(days=n)).isoformat() for n in range(6, -1, -1)]
    assert [(d["acertos"], d["erros"]) for d in dias] == [(0, 0), (1, 1), (0, 0), (0, 0), (0, 0), (0, 0), (1, 0)]
    assert dias[1]["percentual"] == 50 and dias[0]["percentual"] is None
    tudo = estatisticas.evolucao(con, {"periodo": "tudo"}, hoje_=HOJE)["dias"]
    assert len(tudo) == 6 and tudo[0]["dia"] == (HOJE - timedelta(days=5)).isoformat()


def test_atividades_divide_o_esforco_sem_falar_de_acerto(con):
    a, _ = arvore.criar(con, "Matéria A")
    lista = [fabrica.questao(n) for n in range(1, 4)] + [fabrica.questao(4, tipo="discursiva")]
    _, de_a = fabrica.prova(con, lista=lista, no=a)
    _, soltas = fabrica.prova(con, 4, orgao="Outro")
    for c in de_a[:3]:
        responder(con, c, acerto=False)
    resolucao.responder(con, de_a[3], None)
    novo = con.execute("SELECT max(id) FROM resposta").fetchone()[0]  # no mesmo dia fixo dos outros testes
    con.execute("UPDATE resposta SET data = ? WHERE id = ?", (f"{HOJE.isoformat()}T10:00:00-03:00", novo))
    for c in soltas:
        responder(con, c)
    a = estatisticas.atividades(con, {}, hoje_=HOJE)
    assert a["total"] == 8 and [(l["nome"], l["total"], l["parte"]) for l in a["linhas"]] == [("Matéria A", 4, 50), ("Sem matéria", 4, 50)]


# Caderno a partir das estatísticas


@pytest.mark.criterio("estatisticas.md", 9)
def test_tres_respostas_de_duas_questoes_dao_caderno_de_2(con):
    a, _ = arvore.criar(con, "Matéria A")
    _, codigos = fabrica.prova(con, 2, no=a)
    responder(con, codigos[0], acerto=False, hora="09:00:00")
    responder(con, codigos[0], hora="10:00:00")
    responder(con, codigos[1])
    assert desempenho(con)["totais"]["resolvidas"] == 3
    assert estatisticas.previa_do_caderno(con, {}, [a], "todas", hoje_=HOJE) == {"questoes": 2}
    assert estatisticas.previa_do_caderno(con, {}, [a], "erradas", hoje_=HOJE) == {"questoes": 1}
    feito = estatisticas.gerar_caderno(con, {}, [a], "todas", "Revisão de A", cadernos.pasta_inicial(con), hoje_=HOJE)
    assert sorted(cadernos.codigos_do_caderno(con, feito["caderno"])) == codigos
    assert resolucao.placar(con, feito["caderno"])["resolvidas"] == 0
    with pytest.raises(ErroDeUso, match="pasta"):
        estatisticas.gerar_caderno(con, {}, [a], "todas", "Sem pasta", None, hoje_=HOJE)
    with pytest.raises(ErroDeUso, match="Marque"):
        estatisticas.previa_do_caderno(con, {}, [], "todas", hoje_=HOJE)


def test_planilha_da_selecao():
    from io import BytesIO

    from openpyxl import load_workbook

    dados = estatisticas.planilha([{"materia": "Matéria A", "assunto": "", "resolvidas": 3, "acertos": 2, "erros": 1, "percentual": 66.67}])
    folha = load_workbook(BytesIO(dados)).active
    assert [c.value for c in folha[2]] == ["Matéria A", None, 3, 2, 1, 66.67]


# Meta diária e sequência


@pytest.mark.criterio("painel.md", 3)
def test_dia_com_5_acertos_nao_cumpre_a_meta_de_10(con):
    _, codigos = fabrica.prova(con, 15)
    ontem = HOJE - timedelta(days=1)
    for c in codigos[:5]:
        responder(con, c, dia=ontem)
    for c in codigos[5:15]:
        responder(con, c, dia=HOJE)
    s = estatisticas.sequencia(con, ontem, HOJE, hoje_=HOJE)
    assert [(d["acertos"], d["cumprida"]) for d in s["dias"]] == [(5, False), (10, True)]
    assert s["seguidos"] == 1 and s["meta"] == 10
    d = estatisticas.dia(con, ontem.isoformat(), hoje_=HOJE)
    assert d["totais"]["acertos"] == 5 and not d["cumprida"] and d["seguinte"] == HOJE.isoformat()


def test_mudar_a_meta_nao_muda_os_dias_passados(con):
    _, codigos = fabrica.prova(con, 6)
    ontem = HOJE - timedelta(days=1)
    for c in codigos[:3]:
        responder(con, c, dia=ontem)
    for c in codigos[3:]:
        responder(con, c, dia=HOJE)
    estatisticas.mudar_meta(con, 3, hoje_=HOJE)
    s = estatisticas.sequencia(con, ontem, HOJE, hoje_=HOJE)
    assert [(d["meta"], d["cumprida"]) for d in s["dias"]] == [(10, False), (3, True)]
    assert estatisticas.meta(con, ontem) == 10 and estatisticas.meta(con, HOJE) == 3
    with pytest.raises(ErroDeUso, match="1 a 200"):
        estatisticas.mudar_meta(con, 0)


def test_sequencia_conta_ate_ontem_enquanto_hoje_nao_cumpre(con):
    _, codigos = fabrica.prova(con, 2)
    estatisticas.mudar_meta(con, 1, hoje_=HOJE - timedelta(days=10))
    responder(con, codigos[0], dia=HOJE - timedelta(days=2))
    responder(con, codigos[1], dia=HOJE - timedelta(days=1))
    assert estatisticas.sequencia(con, HOJE - timedelta(days=6), HOJE, hoje_=HOJE)["seguidos"] == 2


# Total refeito do zero (regra 7)


@pytest.mark.criterio("dominio-produto.md", 3)
def test_mil_respostas_refeitas_do_zero_dao_os_mesmos_numeros(con):
    """Nada é guardado: a conta das regras é comparada com outra, feita à mão, linha a linha, das respostas."""
    sorteio = random.Random(7)
    arvore.colar(con, "Matéria A\n  Assunto A1\nMatéria B")
    nos = [i for (i,) in con.execute("SELECT id FROM no")] + [None]
    lista = [fabrica.questao(n, tipo="discursiva" if n % 17 == 0 else "multipla") for n in range(1, 61)]
    _, codigos = fabrica.prova(con, lista=lista)
    for c in codigos:
        con.execute("UPDATE questao SET no = ? WHERE codigo = ?", (sorteio.choice(nos), c))
    for n in range(1000):
        c = sorteio.choice(codigos)
        dia = HOJE - timedelta(days=sorteio.randrange(20))
        if con.execute("SELECT tipo FROM questao WHERE codigo = ?", (c,)).fetchone()[0] == "discursiva":
            resolucao.responder(con, c, None)
            novo = con.execute("SELECT max(id) FROM resposta").fetchone()[0]
            con.execute("UPDATE resposta SET data = ? WHERE id = ?", (f"{dia}T10:00:{n % 60:02d}-03:00", novo))
        else:
            responder(con, c, acerto=sorteio.random() < 0.6, dia=dia, hora=f"10:{n // 60 % 60:02d}:{n % 60:02d}")
    assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 1000

    def a_mao(contagem):
        linhas = con.execute(
            "SELECT r.id, r.questao, r.resultado, r.data, q.no FROM resposta r JOIN questao q ON q.codigo = r.questao").fetchall()
        if contagem == "ultima":
            ultima = {}
            for r in linhas:
                if r["questao"] not in ultima or (r["data"], r["id"]) > (ultima[r["questao"]]["data"], ultima[r["questao"]]["id"]):
                    ultima[r["questao"]] = r
            linhas = list(ultima.values())
        materia = {}
        for (i, pai) in con.execute("SELECT id, pai FROM no"):
            materia[i] = pai or i
        por = defaultdict(lambda: [0, 0, 0])
        for r in linhas:
            m = materia.get(r["no"])
            conta = por[m]
            conta[0] += r["resultado"] == "certa"
            conta[1] += r["resultado"] == "errada"
            conta[2] += r["resultado"] == "feita"
        return {m: tuple(v) for m, v in por.items()}

    for contagem in ("todas", "ultima"):
        preferencias.guardar(con, {"estatisticas.contagem": contagem})
        d = estatisticas.desempenho(con, {"periodo": "tudo"}, hoje_=HOJE)
        das_regras = {(None if l["no"] == 0 else l["no"]): (l["acertos"], l["erros"], l["feitas"]) for l in d["linhas"]}
        assert das_regras == a_mao(contagem)
        evolucao = estatisticas.evolucao(con, {"periodo": "tudo"}, hoje_=HOJE)["dias"]
        assert sum(x["acertos"] + x["erros"] for x in evolucao) == d["totais"]["resolvidas"]


# Apagar histórico (D27)


def test_apagar_historico_pede_a_palavra_e_apaga_so_o_marcado(con):
    a, _ = arvore.criar(con, "Matéria A")
    _, de_a = fabrica.prova(con, 3, no=a)
    _, soltas = fabrica.prova(con, 2, orgao="Outro")
    caderno = caderno_de(con, de_a)
    for c in de_a:
        responder(con, c, caderno=caderno)
    for c in soltas:
        responder(con, c)
    assert estatisticas.previa_de_apagar(con, [a]) == {"respostas": 3}
    with pytest.raises(ErroDeUso, match="APAGAR") as erro:
        estatisticas.apagar_historico(con, [a], "")
    assert erro.value.preservado == "Nada foi apagado."
    assert estatisticas.apagar_historico(con, [a], "apagar") == {"apagadas": 3}
    assert desempenho(con)["totais"]["resolvidas"] == 2
    assert resolucao.placar(con, caderno)["resolvidas"] == 0  # o caderno fica, sem as respostas
    assert estatisticas.apagar_historico(con, [0], "APAGAR") == {"apagadas": 2}


# Revisão


@pytest.mark.criterio("revisao-unica.md", 1)
def test_errada_e_depois_acertada_sai_das_pendentes(con):
    _, codigos = fabrica.prova(con, 1)
    um, outro = caderno_de(con, codigos, "Um"), caderno_de(con, codigos, "Outro")
    responder(con, codigos[0], acerto=False, caderno=um, hora="09:00:00")
    assert revisao.pendentes(con) == {codigos[0]}
    responder(con, codigos[0], caderno=outro, hora="10:00:00")
    assert revisao.pendentes(con) == set()


@pytest.mark.criterio("decisoes.md", 6)
def test_errada_ontem_e_acertada_hoje_nao_esta_nas_pendentes(con):
    _, codigos = fabrica.prova(con, 2)
    responder(con, codigos[0], acerto=False, dia=HOJE - timedelta(days=1))
    responder(con, codigos[0], dia=HOJE)
    responder(con, codigos[1], acerto=False, dia=HOJE - timedelta(days=1))
    assert [q["codigo"] for q in revisao.listar(con)["questoes"]] == [codigos[1]]


@pytest.mark.criterio("revisao-unica.md", 2)
def test_acertada_e_depois_errada_fica_pendente_com_um_erro(con):
    _, codigos = fabrica.prova(con, 1)
    responder(con, codigos[0], hora="09:00:00")
    responder(con, codigos[0], acerto=False, hora="10:00:00")
    (linha,) = revisao.listar(con)["questoes"]
    assert (linha["codigo"], linha["erros"], linha["motivos"]) == (codigos[0], 1, ["Errada pendente"])
    responder(con, codigos[0], acerto=False, hora="11:00:00")  # errar de novo soma um erro
    assert revisao.listar(con)["questoes"][0]["erros"] == 2


def test_anulada_e_discursiva_nao_ficam_pendentes(con):
    lista = [fabrica.questao(1), fabrica.questao(2), fabrica.questao(3, tipo="discursiva")]
    _, codigos = fabrica.prova(con, lista=lista)
    responder(con, codigos[0], acerto=False)
    responder(con, codigos[1], acerto=False)
    resolucao.responder(con, codigos[2], None)
    con.execute("UPDATE questao SET situacao = 'anulada' WHERE codigo = ?", (codigos[0],))
    respostas.recalcular(con, [codigos[0]])
    assert revisao.pendentes(con) == {codigos[1]}
    favoritas.favoritar(con, codigos[2])  # a discursiva entra pela favorita
    assert [q["codigo"] for q in revisao.listar(con, ["favoritas"])["questoes"]] == [codigos[2]]


def test_gabarito_corrigido_recalcula_as_pendentes(con):
    _, codigos = fabrica.prova(con, 1)
    responder(con, codigos[0], acerto=False)
    marcada = con.execute("SELECT alternativa FROM resposta").fetchone()[0]
    con.execute("UPDATE questao SET resposta = ? WHERE codigo = ?", (marcada, codigos[0]))
    respostas.recalcular(con, codigos)
    assert revisao.pendentes(con) == set()


@pytest.mark.criterio("revisao-unica.md", 3)
def test_cinco_erradas_e_tres_favoritas_com_duas_em_comum(con):
    _, codigos = fabrica.prova(con, 6)
    for c in codigos[:5]:
        responder(con, c, acerto=False)
    for c in codigos[3:6]:
        favoritas.favoritar(con, c)
    contas = revisao.contar(con)
    assert (contas["pendentes"], contas["favoritas"]) == (5, 3)
    assert revisao.listar(con, ["pendentes", "favoritas"])["total"] == 6
    juntas = revisao.listar(con, ["pendentes", "favoritas"], todos=True)
    assert sorted(q["codigo"] for q in juntas["questoes"]) == codigos[3:5]
    assert juntas["questoes"][0]["motivos"] == ["Errada pendente", "Favorita: Sem grupo"]


@pytest.mark.criterio("revisao-unica.md", 5)
def test_erros_zerados_no_caderno_continuam_pendentes(con):
    _, codigos = fabrica.prova(con, 3)
    caderno = caderno_de(con, codigos)
    responder(con, codigos[0], acerto=False, caderno=caderno)
    responder(con, codigos[1], acerto=False, caderno=caderno)
    resolucao.zerar(con, caderno, "erradas")
    assert revisao.pendentes(con) == set(codigos[:2])
    estatisticas.apagar_historico(con, [0], "APAGAR")  # apagar o histórico muda
    assert revisao.pendentes(con) == set()


@pytest.mark.criterio("revisao-unica.md", 4)
def test_sessao_de_cinco_com_tres_acertos_deixa_duas(con):
    _, codigos = fabrica.prova(con, 5)
    for c in codigos:
        responder(con, c, acerto=False, dia=HOJE - timedelta(days=1))
    lista = [q["codigo"] for q in revisao.listar(con)["questoes"]]
    antes = con.execute("SELECT max(id) FROM resposta").fetchone()[0]
    s = revisao.iniciar(con, lista)
    assert (s["total"], s["pendentes_no_inicio"], s["respondidas"]) == (5, 5, 0)
    for c in lista[:3]:
        revisao.responder(con, c, certa(con, c))
    for c in lista[3:]:
        r = revisao.responder(con, c, errada(con, c))
    assert r["resultado"] == "errada"
    s = revisao.terminar(con)
    assert (s["acertos"], s["sairam"], s["restam"]) == (3, 3, 2) and s["terminada"]
    assert s["erradas_de_novo"] == lista[3:]
    assert revisao.pendentes(con) == set(lista[3:])
    # Na sessão, cada resposta entra no histórico como fora de cadernos.
    assert {tuple(r) for r in con.execute("SELECT origem, caderno FROM resposta WHERE id > ?", (antes,))} == {("revisao", None)}
    de_novo = revisao.repetir_erradas(con)
    assert de_novo["questoes"] == lista[3:] and de_novo["respondidas"] == 0


@pytest.mark.criterio("revisao-unica.md", 6)
def test_sessao_guarda_a_posicao_entre_aberturas(pasta):
    from programa.regras import banco

    con = banco.abrir(pasta)
    _, codigos = fabrica.prova(con, 10)
    revisao.iniciar(con, codigos)
    revisao.ir(con, 3)
    con.close()
    con = banco.abrir(pasta)
    assert revisao.sessao(con)["posicao"] == 3
    con.close()


def test_so_uma_sessao_por_vez(con):
    _, codigos = fabrica.prova(con, 4)
    revisao.iniciar(con, codigos[:2])
    revisao.responder(con, codigos[0], certa(con, codigos[0]))
    with pytest.raises(ErroDeUso, match="em andamento"):
        revisao.iniciar(con, codigos[2:])
    nova = revisao.iniciar(con, codigos[2:], descartar=True)
    assert nova["questoes"] == codigos[2:]
    assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 1  # descartar não apaga respostas
    with pytest.raises(ErroDeUso, match="não está na sessão"):
        revisao.responder(con, codigos[0], "A")
    revisao.descartar(con)
    assert revisao.sessao(con) is None
    with pytest.raises(NaoEncontrado):
        revisao.ir(con, 1)


@pytest.mark.criterio("revisao-unica.md", 8)
def test_caderno_da_lista_filtrada_por_materia(con):
    a, _ = arvore.criar(con, "Matéria A")
    _, de_a = fabrica.prova(con, 2, no=a)
    _, outras = fabrica.prova(con, 2, orgao="Outro")
    for c in de_a + outras:
        responder(con, c, acerto=False)
    filtrada = revisao.listar(con, nos=[a])
    assert sorted(q["codigo"] for q in filtrada["questoes"]) == de_a and filtrada["sem_filtro"] == 4
    feito = revisao.gerar_caderno(con, [q["codigo"] for q in filtrada["questoes"]], "Erros de A", cadernos.pasta_inicial(con))
    assert sorted(cadernos.codigos_do_caderno(con, feito["caderno"])) == de_a
    assert resolucao.placar(con, feito["caderno"])["resolvidas"] == 0


def test_filtros_e_ordens_da_lista(con):
    p1, codigos = fabrica.prova(con, 3)
    p2, outra = fabrica.prova(con, 1, orgao="Outro")
    responder(con, codigos[0], acerto=False, dia=HOJE - timedelta(days=3))
    responder(con, codigos[1], acerto=False, dia=HOJE - timedelta(days=1))
    responder(con, codigos[1], acerto=False, dia=HOJE)
    responder(con, codigos[2], acerto=False, dia=HOJE - timedelta(days=2))
    responder(con, outra[0], acerto=False, dia=HOJE - timedelta(days=5))
    ordem = lambda **f: [q["codigo"] for q in revisao.listar(con, **f)["questoes"]]
    assert ordem() == [outra[0], codigos[0], codigos[2], codigos[1]]
    assert ordem(ordem="recente") == [codigos[1], codigos[2], codigos[0], outra[0]]
    assert ordem(ordem="erros")[0] == codigos[1]
    assert ordem(provas=[p2]) == [outra[0]]
    assert ordem(erros_min=2) == [codigos[1]]
    assert ordem(de=(HOJE - timedelta(days=2)).isoformat(), ate=(HOJE - timedelta(days=1)).isoformat()) == [codigos[2]]
    assert {p["valor"] for p in revisao.provas_dos_recortes(con)} == {p1, p2}


# Favoritas (revisao.md)


@pytest.mark.criterio("revisao.md", 1)
@pytest.mark.criterio("revisao.md", 2)
def test_grupo_mostra_a_questao_e_a_anotacao(con):
    _, codigos = fabrica.prova(con, 2)
    grupo_id = favoritas.criar_grupo(con, "Para rever", guardar=codigos[0])
    (g,) = [g for g in revisao.contar(con)["grupos"] if g["id"] == grupo_id]
    assert (g["questoes"], g["anotacoes"]) == (1, 0)
    resolucao.guardar_anotacao(con, codigos[0], "Lembrar que a bandeira muda no inverno e no verão também.")
    (g,) = [g for g in revisao.contar(con)["grupos"] if g["id"] == grupo_id]
    assert (g["questoes"], g["anotacoes"]) == (1, 1)
    (linha,) = revisao.listar(con, ["favoritas"], grupos=[grupo_id])["questoes"]
    assert linha["anotacao"].startswith("Lembrar que a bandeira") and linha["motivos"] == ["Favorita: Para rever", "Anotada"]


@pytest.mark.criterio("revisao.md", 6)
def test_caderno_de_erros_tem_as_duas_erradas_sem_resposta(con):
    _, codigos = fabrica.prova(con, 5)
    caderno = caderno_de(con, codigos)
    responder(con, codigos[1], acerto=False, caderno=caderno)
    responder(con, codigos[3], acerto=False, caderno=caderno)
    responder(con, codigos[0], caderno=caderno)
    novo = resolucao.de_recorte(con, caderno, "erradas", "Erros")
    assert sorted(cadernos.codigos_do_caderno(con, novo)) == [codigos[1], codigos[3]]
    assert resolucao.placar(con, novo)["resolvidas"] == 0


@pytest.mark.criterio("revisao.md", 7)
def test_zerar_mantem_favorita_e_anotacao(con):
    _, codigos = fabrica.prova(con, 2)
    caderno = caderno_de(con, codigos)
    favoritas.favoritar(con, codigos[0])
    resolucao.guardar_anotacao(con, codigos[0], "Anotação que precisa ficar.")
    responder(con, codigos[0], acerto=False, caderno=caderno)
    resolucao.zerar(con, caderno, "todas")
    assert revisao.listar(con, ["favoritas"], todos=False)["total"] == 1
    assert revisao.listar(con, ["anotadas"])["questoes"][0]["anotacao"] == "Anotação que precisa ficar."
