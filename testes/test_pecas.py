"""Peças de prova (etapa 8, parte 1): sugerir, juntar e separar. Concurso inventado.

Os critérios são os propostos em PLANO.md, "Etapa 8 (proposta)", aprovados pelo usuário em 22/12/2026.
"""

import pytest

from programa.regras import banco, pecas, provas, questoes, resolucao, simulados
from programa.regras.erros import ErroDeUso
from testes import fabrica

CONCURSO = {"orgao": "Guarda Inventada de Vila Nova", "banca": "Banca Fictícia", "ano": 2025}


def bloco(con, cargo, de, ate, parte, **mudancas):
    lista = [fabrica.questao(n, tipo="certo_errado", parte=parte, enunciado=f"{cargo}: item inventado {n}.")
             for n in range(de, ate + 1)]
    numero, codigos = fabrica.prova(con, lista=lista, cargo=cargo, nome=f"Vila Nova 2025 – {cargo}", **{**CONCURSO, **mudancas})
    return numero


def montar(con):
    """Como a PF 2025, mas inventado: policiais com dois blocos, peritos e administrativos com um."""
    c = {
        "bloco1": bloco(con, "Conhecimentos Básicos – Bloco I – para os Cargos 15, 16 e 17", 1, 6, "Conhecimentos básicos"),
        "bloco2": bloco(con, "Conhecimentos Básicos – Bloco II – para os Cargos 15, 16 e 17", 7, 9, "Conhecimentos básicos"),
        "agente": bloco(con, "Agente de Nuvens", 10, 12, "Conhecimentos específicos"),
        "escrivao": bloco(con, "Escrivão de Nuvens", 10, 12, "Conhecimentos específicos"),
        "dos_peritos": bloco(con, "Conhecimentos Básicos para Todos os Cargos de Perito de Nuvens", 1, 5, "Conhecimentos básicos"),
        "de_1_a_14": bloco(con, "Conhecimentos Básicos para os Cargos de 1 a 14", 1, 5, "Conhecimentos básicos"),
        "perito": bloco(con, "Perito de Nuvens – Área 1: Chuva", 6, 9, "Conhecimentos específicos"),
        "administrador": bloco(con, "Administrador de Nuvens", 6, 9, "Conhecimentos específicos"),
        "delegado": bloco(con, "Delegado de Nuvens", 1, 12, "Prova objetiva"),
    }
    return c


@pytest.fixture
def concurso(con):
    return montar(con)


def sugestao(s, prova):
    return next((a for a in s["sem_duvida"] + s["com_duvida"] if a["prova"]["id"] == prova), None)


def ids(opcao):
    return [b["id"] for b in opcao]


def lugar(con, prova):
    return [tuple(r) for r in con.execute(
        """SELECT qp.questao, qp.numero, qp.ordem, pa.nome, pa.ordem FROM questao_prova qp
           LEFT JOIN parte pa ON pa.id = qp.parte WHERE qp.prova = ? ORDER BY qp.ordem""", (prova,))]


def test_sugere_os_blocos_que_completam_a_numeracao(con, concurso):
    s = pecas.sugestoes(con)
    agente = sugestao(s, concurso["agente"])
    assert agente["sem_duvida"] and ids(agente["opcoes"][0]) == [concurso["bloco1"], concurso["bloco2"]]
    assert agente["total"] == 12
    assert ids(sugestao(s, concurso["escrivao"])["opcoes"][0]) == [concurso["bloco1"], concurso["bloco2"]]
    # O bloco que cita o cargo ganha do que não diz para quem é.
    perito = sugestao(s, concurso["perito"])
    assert perito["sem_duvida"] and ids(perito["opcoes"][0]) == [concurso["dos_peritos"]]
    # O bloco que cita outro cargo não serve.
    administrador = sugestao(s, concurso["administrador"])
    assert administrador["sem_duvida"] and ids(administrador["opcoes"][0]) == [concurso["de_1_a_14"]]
    # Blocos, a prova completa e o bloco que completa outra não são provas a completar.
    for nome in ("bloco1", "bloco2", "dos_peritos", "de_1_a_14", "delegado"):
        assert sugestao(s, concurso[nome]) is None


def test_bloco_com_o_mesmo_cargo_serve(con):
    basicos = bloco(con, "Analista de Chuva", 1, 4, "Conhecimentos básicos")
    outro = bloco(con, "Conhecimentos Básicos para Todos os Cargos", 1, 4, "Conhecimentos básicos")
    especificos = bloco(con, "Analista de Chuva", 5, 8, "Conhecimentos específicos")
    a = sugestao(pecas.sugestoes(con), especificos)
    assert a["sem_duvida"] and ids(a["opcoes"][0]) == [basicos]
    assert outro != basicos


def test_bloco_de_nivel_medio_nao_serve_para_analista(con):
    medio = bloco(con, "Conhecimentos Gerais para os Cargos de Nível Médio", 1, 4, "Conhecimentos gerais")
    superior = bloco(con, "Conhecimentos Gerais para os Cargos de Nível Superior", 1, 4, "Conhecimentos gerais")
    analista = bloco(con, "Analista de Sistemas", 5, 8, "Conhecimentos específicos")
    a = sugestao(pecas.sugestoes(con), analista)
    assert a["sem_duvida"] and ids(a["opcoes"][0]) == [superior]
    assert medio not in ids(a["opcoes"][0])


@pytest.mark.criterio("PLANO.md#etapa-8", 3)
def test_dois_blocos_que_servem_igualmente_ficam_com_duvida(con):
    """Critério 3: um concurso com dois blocos que servem igualmente fica "com dúvida"."""
    a1 = bloco(con, "Conhecimentos Básicos para os Cargos 45 a 53", 1, 4, "Conhecimentos básicos")
    a2 = bloco(con, "Conhecimentos Básicos para os Cargos 1 a 44", 1, 4, "Conhecimentos básicos")
    medico = bloco(con, "Médico – Especialidade: Chuva Ácida", 5, 8, "Conhecimentos específicos")
    s = pecas.sugestoes(con)
    a = sugestao(s, medico)
    assert not a["sem_duvida"] and a in s["com_duvida"] and a not in s["sem_duvida"]
    assert sorted(ids(o)[0] for o in a["opcoes"]) == sorted([a1, a2])


@pytest.mark.criterio("PLANO.md#etapa-8", 1)
def test_juntar_deixa_a_prova_completa_e_o_simulado_com_todos_os_itens(con, concurso):
    """Critério 1: juntadas as peças, a prova tem os itens 1 a 12 em ordem, e o simulado dela também."""
    antes = simulados.criar(con, {"tipo": "prova", "prova": concurso["agente"]}, "Antes", 3600)
    assert con.execute("SELECT count(*) FROM simulado_questao WHERE simulado = ?", (antes,)).fetchone()[0] == 3
    r = pecas.juntar(con, [{"prova": concurso["agente"], "pecas": [concurso["bloco1"], concurso["bloco2"]]}])
    assert r["provas"][0]["questoes"] == 12
    linhas = lugar(con, concurso["agente"])
    assert [l[1] for l in linhas] == list(range(1, 13))
    assert [l[2] for l in linhas] == list(range(1, 13))
    assert [p["nome"] for p in provas.partes(con, concurso["agente"])] == [
        "Conhecimentos básicos", "Conhecimentos básicos · itens 7 a 9", "Conhecimentos específicos"]
    depois = simulados.criar(con, {"tipo": "prova", "prova": concurso["agente"]}, "Depois", 3600)
    assert con.execute("SELECT count(*) FROM simulado_questao WHERE simulado = ?", (depois,)).fetchone()[0] == 12
    # A prova completa sai das sugestões; os blocos continuam como provas.
    assert sugestao(pecas.sugestoes(con), concurso["agente"]) is None
    assert len(lugar(con, concurso["bloco1"])) == 6


@pytest.mark.criterio("PLANO.md#etapa-8", 2)
def test_juntar_nao_muda_questoes_nem_historico_e_separar_desfaz(con, concurso):
    """Critério 2: juntar não muda questão nem resposta; separar devolve as provas como eram."""
    codigo = con.execute("SELECT questao FROM questao_prova WHERE prova = ? AND numero = 1", (concurso["bloco1"],)).fetchone()[0]
    resolucao.responder(con, codigo, "C")
    questoes_antes = con.execute("SELECT * FROM questao ORDER BY codigo").fetchall()
    respostas_antes = con.execute("SELECT * FROM resposta ORDER BY id").fetchall()
    agente_antes, bloco_antes = lugar(con, concurso["agente"]), lugar(con, concurso["bloco1"])
    partes_antes = provas.partes(con, concurso["agente"])
    pares = [{"prova": concurso["agente"], "pecas": [concurso["bloco1"], concurso["bloco2"]]}]
    pecas.juntar(con, pares)
    colunas = [d[0] for d in con.execute("SELECT * FROM questao LIMIT 0").description]
    sem_lugar = lambda linhas: [tuple(v for c, v in zip(colunas, l) if c not in ("prova_ref", "ordem_ref")) for l in linhas]
    assert sem_lugar(con.execute("SELECT * FROM questao ORDER BY codigo").fetchall()) == sem_lugar(questoes_antes)
    assert con.execute("SELECT * FROM resposta ORDER BY id").fetchall() == respostas_antes
    # A resposta é da questão: aparece também pela prova do cargo.
    assert con.execute("SELECT count(*) FROM resposta r JOIN questao_prova qp ON qp.questao = r.questao WHERE qp.prova = ?",
                       (concurso["agente"],)).fetchone()[0] == 1
    pecas.separar(con, pares)
    assert lugar(con, concurso["agente"]) == agente_antes
    assert lugar(con, concurso["bloco1"]) == bloco_antes
    assert provas.partes(con, concurso["agente"]) == partes_antes
    assert con.execute("SELECT * FROM questao ORDER BY codigo").fetchall() == questoes_antes
    assert sugestao(pecas.sugestoes(con), concurso["agente"])["sem_duvida"]


def test_o_mesmo_bloco_entra_em_varias_provas(con, concurso):
    pecas.juntar(con, [{"prova": concurso["agente"], "pecas": [concurso["bloco1"], concurso["bloco2"]]},
                       {"prova": concurso["escrivao"], "pecas": [concurso["bloco1"], concurso["bloco2"]]}])
    codigo = con.execute("SELECT questao FROM questao_prova WHERE prova = ? AND numero = 1", (concurso["bloco1"],)).fetchone()[0]
    assert con.execute("SELECT count(*) FROM questao_prova WHERE questao = ?", (codigo,)).fetchone()[0] == 3
    juntas = pecas.da_prova(con, concurso["agente"])["juntas"]
    assert [(j["id"], j["de"], j["ate"], j["questoes"]) for j in juntas] == [(concurso["bloco1"], 1, 6, 6), (concurso["bloco2"], 7, 9, 3)]
    assert {x["id"] for x in pecas.da_prova(con, concurso["bloco1"])["peca_de"]} == {concurso["agente"], concurso["escrivao"]}


def test_juntar_e_tudo_ou_nada(con, concurso):
    agente_antes = lugar(con, concurso["agente"])
    with pytest.raises(ErroDeUso) as erro:
        pecas.juntar(con, [{"prova": concurso["agente"], "pecas": [concurso["bloco1"], concurso["bloco2"]]},
                           {"prova": concurso["perito"], "pecas": [concurso["bloco2"]]}])  # 7 a 9 já existem no perito
    assert erro.value.codigo == "numeros_repetidos"
    assert "7 a 9" in str(erro.value)
    assert lugar(con, concurso["agente"]) == agente_antes


@pytest.mark.parametrize("caso, codigo", [
    ("mesma", "mesma_prova"), ("de_novo", "ja_junta"), ("lixeira", "lixeira"), ("vazio", "pares"), ("torto", "pares"),
])
def test_juntar_recusa_o_que_nao_faz_sentido(con, concurso, caso, codigo):
    if caso == "de_novo":
        pecas.juntar(con, [{"prova": concurso["agente"], "pecas": [concurso["bloco1"]]}])
    if caso == "lixeira":
        provas.excluir(con, concurso["bloco1"])
    pares = {
        "mesma": [{"prova": concurso["agente"], "pecas": [concurso["agente"]]}],
        "de_novo": [{"prova": concurso["agente"], "pecas": [concurso["bloco1"]]}],
        "lixeira": [{"prova": concurso["agente"], "pecas": [concurso["bloco1"]]}],
        "vazio": [],
        "torto": [{"prova": concurso["agente"], "pecas": "um"}],
    }[caso]
    with pytest.raises(ErroDeUso) as erro:
        pecas.juntar(con, pares)
    assert erro.value.codigo == codigo


def test_peca_apagada_de_vez_deixa_as_questoes_na_prova(con, concurso):
    pecas.juntar(con, [{"prova": concurso["agente"], "pecas": [concurso["bloco1"], concurso["bloco2"]]}])
    provas.excluir(con, concurso["bloco2"])
    conta = provas.perdas(con, concurso["bloco2"])
    assert conta["questoes"] == 0 and conta["mantidas"] == 3  # as 3 questões ficam: estão na prova do agente
    provas.apagar_de_vez(con, concurso["bloco2"], provas.PALAVRA_APAGAR, conta)
    assert len(lugar(con, concurso["agente"])) == 12
    assert [j["id"] for j in pecas.da_prova(con, concurso["agente"])["juntas"]] == [concurso["bloco1"]]
    with pytest.raises(ErroDeUso) as erro:
        pecas.separar(con, [{"prova": concurso["agente"], "pecas": [concurso["bloco2"]]}])
    assert erro.value.codigo == "nao_junta"


def test_separar_tira_so_o_que_veio_da_peca(con, concurso):
    pecas.juntar(con, [{"prova": concurso["agente"], "pecas": [concurso["bloco1"], concurso["bloco2"]]}])
    pecas.separar(con, [{"prova": concurso["agente"], "pecas": [concurso["bloco2"]]}])
    assert [l[1] for l in lugar(con, concurso["agente"])] == [1, 2, 3, 4, 5, 6, 10, 11, 12]
    assert [j["id"] for j in pecas.da_prova(con, concurso["agente"])["juntas"]] == [concurso["bloco1"]]


def test_candidatas_mostram_o_concurso_e_o_que_nao_cabe(con, concurso):
    pecas.juntar(con, [{"prova": concurso["agente"], "pecas": [concurso["bloco1"]]}])
    lista = {b["id"]: b for b in pecas.candidatas(con, concurso["agente"])["provas"]}
    assert concurso["agente"] not in lista and concurso["delegado"] in lista
    assert lista[concurso["bloco1"]]["junta"]
    assert lista[concurso["bloco2"]]["repetidos"] is None and not lista[concurso["bloco2"]]["junta"]
    assert lista[concurso["escrivao"]]["repetidos"] == "10 a 12"
    assert lista[concurso["delegado"]]["repetidos"] == "1 a 12"
    outra = bloco(con, "Conhecimentos Básicos – Bloco I – para os Cargos 15, 16 e 17", 1, 6, "Conhecimentos básicos", ano=2024)
    assert outra not in lista


def test_formato_9_guarda_de_onde_veio_a_parte(con):
    assert banco.formato_atual() >= 9
    assert "peca" in {r[1] for r in con.execute("PRAGMA table_info(parte)")}


def test_sugestoes_com_muitas_provas_sao_rapidas(con):
    """O banco real tem 11 mil provas; aqui, 400 concursos inventados de 3 provas cada."""
    import time
    with banco.gravacao(con):
        for i in range(400):
            base = {**CONCURSO, "orgao": f"Órgão Inventado {i}"}
            for cargo, de, ate in (("Conhecimentos Básicos para Todos os Cargos", 1, 5), ("Analista A", 6, 8), ("Analista B", 6, 8)):
                prova = provas.criar(con, fabrica.dados(cargo=cargo, nome=f"{i} {cargo}", **base), "definitivo")
                for n in range(de, ate + 1):
                    fabrica.ligar(con, prova, questoes.criar(con, fabrica.questao(n, tipo="certo_errado"), "prova"), n)
    inicio = time.perf_counter()
    s = pecas.sugestoes(con)
    assert time.perf_counter() - inicio < 2
    assert len(s["sem_duvida"]) == 800


def test_pedaco_do_meio_nao_vira_prova_a_completar(con):
    """Prova em três pedaços com o nome do cargo: o do meio é peça, antes e depois de juntar."""
    primeiro = bloco(con, "Auditor de Chuva", 1, 3, "Conhecimentos básicos")
    meio = bloco(con, "Auditor de Chuva", 4, 6, "Conhecimentos complementares")
    ultimo = bloco(con, "Auditor de Chuva", 7, 9, "Conhecimentos específicos")
    s = pecas.sugestoes(con)
    assert ids(sugestao(s, ultimo)["opcoes"][0]) == [primeiro, meio]
    assert sugestao(s, meio) is None
    pecas.juntar(con, [{"prova": ultimo, "pecas": [primeiro, meio]}])
    s = pecas.sugestoes(con)
    assert s == {"sem_duvida": [], "com_duvida": []}


def test_juntar_tira_do_nome_o_fim_que_repete_a_parte_e_separar_devolve(con, concurso):
    provas.editar(con, concurso["agente"], fabrica.dados(**CONCURSO, cargo="Agente de Nuvens", nome="Vila Nova 2025 – Agente de Nuvens – Conhecimentos específicos"))
    pares = [{"prova": concurso["agente"], "pecas": [concurso["bloco1"], concurso["bloco2"]]}]
    pecas.juntar(con, pares)
    assert provas.obter(con, concurso["agente"])["nome"] == "Vila Nova 2025 – Agente de Nuvens"
    assert provas.listar(con, "agente de nuvens")["provas"][0]["nome"] == "Vila Nova 2025 – Agente de Nuvens"
    pecas.separar(con, [{"prova": concurso["agente"], "pecas": [concurso["bloco2"]]}])
    assert provas.obter(con, concurso["agente"])["nome"] == "Vila Nova 2025 – Agente de Nuvens"  # ainda há peça junta
    pecas.separar(con, [{"prova": concurso["agente"], "pecas": [concurso["bloco1"]]}])
    p = provas.obter(con, concurso["agente"])
    assert p["nome"] == "Vila Nova 2025 – Agente de Nuvens – Conhecimentos específicos" and p["nome_antes_de_juntar"] is None
    # O nome que o usuário deu depois de juntar fica.
    pecas.juntar(con, pares)
    provas.editar(con, concurso["agente"], fabrica.dados(**CONCURSO, cargo="Agente de Nuvens", nome="Agente, prova completa"))
    pecas.separar(con, pares)
    assert provas.obter(con, concurso["agente"])["nome"] == "Agente, prova completa"


def test_a_mesma_prova_gravada_duas_vezes_conta_como_uma_opcao(con):
    basicos = bloco(con, "Perfil de Chuva", 1, 3, "Conhecimentos básicos")
    copia = provas.criar(con, fabrica.dados(**CONCURSO, cargo="Perfil de Chuva", nome="Vila Nova 2025 – Perfil de Chuva – cópia"), "definitivo")
    for numero, codigo in con.execute("SELECT numero, questao FROM questao_prova WHERE prova = ?", (basicos,)).fetchall():
        fabrica.ligar(con, copia, codigo, numero)
    bloco(con, "Conhecimentos Gerais para Todos os Perfis", 1, 3, "Conhecimentos gerais")
    especificos = bloco(con, "Perfil de Chuva", 4, 8, "Conhecimentos específicos")
    a = sugestao(pecas.sugestoes(con), especificos)
    assert a["sem_duvida"] and ids(a["opcoes"][0]) == [basicos]


def test_blocos_com_o_mesmo_texto_contam_como_uma_opcao(con):
    """A mesma prova gravada duas vezes, com questões repetidas: mesmo número e enunciado, códigos diferentes."""
    um = bloco(con, "Perfil de Garoa", 1, 3, "Conhecimentos básicos")
    bloco(con, "Perfil de Garoa", 1, 3, "Conhecimentos básicos")
    bloco(con, "Conhecimentos Gerais para Todos os Perfis", 1, 3, "Conhecimentos gerais")
    especificos = bloco(con, "Perfil de Garoa", 4, 8, "Conhecimentos específicos")
    a = sugestao(pecas.sugestoes(con), especificos)
    assert a["sem_duvida"] and ids(a["opcoes"][0]) == [um]
