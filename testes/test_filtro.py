"""Regras do filtro e da busca (etapa 4): paginas/filtro.md e as decisões D6, D10 a D13."""

import pytest

from programa.regras import arvore, busca, cadernos, favoritas, filtro, resolucao
from programa.regras.erros import ErroDeUso
from testes import fabrica


def questoes(n0, quantas, **mudancas):
    return [fabrica.questao(n, **mudancas) for n in range(n0, n0 + quantas)]


def com_palavra(n, palavra, onde="enunciado"):
    q = fabrica.questao(n)
    if onde == "enunciado":
        q["enunciado"] = f"Na cidade inventada número {n}, o {palavra} aparece no alto da torre?"
    else:
        q["alternativas"][2]["texto"] = f"O {palavra} da cidade {n}."
    return q


def acervo(con):
    """Três provas inventadas: 2023 e 2024 da Banca Fictícia, e 2024 da Banca Imaginária."""
    a, ca = fabrica.prova(con, lista=questoes(1, 10), ano=2023, nome="Prova A", cargo="Cargo A")
    b, cb = fabrica.prova(con, lista=questoes(11, 6), ano=2024, nome="Prova B", cargo="Cargo B")
    c, cc = fabrica.prova(con, lista=questoes(21, 4), ano=2024, banca="Banca Imaginária", nome="Prova C", cargo="Cargo C")
    return {"a": ca, "b": cb, "c": cc}


@pytest.mark.criterio("filtro.md", 1)
def test_outro_ano_soma(con):
    acervo(con)
    um = filtro.contar(con, {"anos": [2023]})
    dois = filtro.contar(con, {"anos": [2023, 2024]})
    assert (um, dois) == (10, 20) and dois >= um


@pytest.mark.criterio("filtro.md", 2)
def test_banca_restringe_e_todas_atendem_aos_dois(con):
    q = acervo(con)
    so_ano = filtro.contar(con, {"anos": [2024]})
    com_banca = filtro.codigos(con, {"anos": [2024], "bancas": ["Banca Imaginária"]})
    assert so_ano == 10 and len(com_banca) == 4 <= so_ano
    assert set(com_banca) == set(q["c"])


def test_dados_da_prova_valem_juntos_numa_mesma_prova(con):
    """DUVIDAS #31: a questão em duas provas entra se uma delas atende a ano e banca ao mesmo tempo."""
    q = acervo(con)
    # A questão 1 da prova A (2023, Fictícia) também está na prova C (2024, Imaginária).
    fabrica.ligar(con, con.execute("SELECT id FROM prova WHERE nome = 'Prova C'").fetchone()[0], q["a"][0], 99)
    assert q["a"][0] not in filtro.codigos(con, {"anos": [2024], "bancas": ["Banca Fictícia"]})
    assert q["a"][0] in filtro.codigos(con, {"anos": [2024], "bancas": ["Banca Imaginária"]})


@pytest.mark.criterio("filtro.md", 3)
def test_ramo_inteiro_inclui_os_assuntos_de_dentro(con):
    direito = arvore.criar(con, "Direito")[0]
    atos = arvore.criar(con, "Atos", pai=direito)[0]
    prazos = arvore.criar(con, "Prazos", pai=atos)[0]
    fabrica.prova(con, lista=questoes(1, 3), no=prazos)
    fabrica.prova(con, lista=questoes(4, 2), no=atos, nome="Outra")
    fabrica.prova(con, lista=questoes(6, 1), no=direito, nome="Mais uma")
    assert filtro.contar(con, {"nos": [prazos]}) == 3
    assert filtro.contar(con, {"nos": [atos]}) == 5
    assert filtro.contar(con, {"nos": [direito]}) == 6


@pytest.mark.criterio("filtro.md", 5)
def test_sem_resultado_da_zero_e_os_criterios_continuam(con):
    acervo(con)
    criterios = {"anos": [2023], "bancas": ["Banca Imaginária"]}
    r = filtro.previa(con, criterios)
    assert (r["total"], r["codigo"], r["ativos"]) == (0, None, 2)
    with pytest.raises(ErroDeUso) as erro:
        filtro.gerar(con, criterios, "Vazio")
    assert erro.value.codigo == "vazio"


def test_sem_criterio_nao_gera(con):
    acervo(con)
    with pytest.raises(ErroDeUso) as erro:
        filtro.gerar(con, {}, "Tudo")
    assert erro.value.codigo == "sem_filtro"


@pytest.mark.criterio("filtro.md", 9)
def test_filtro_salvo_volta_igual_e_o_total_e_refeito(con):
    acervo(con)
    criterios = {"anos": [2024], "bancas": ["Banca Fictícia"], "excluir": ["anuladas"]}
    salvo = filtro.salvar(con, "Fictícia de 2024", criterios)
    with pytest.raises(ErroDeUso):
        filtro.salvar(con, "fictícia DE 2024", criterios)  # nome repetido
    assert filtro.contar(con, filtro.carregar(con, salvo["id"])["criterios"]) == 6
    fabrica.prova(con, lista=questoes(31, 3), ano=2024, nome="Prova D")  # outra visita: o acervo cresceu
    carregado = filtro.carregar(con, salvo["id"])
    assert carregado["criterios"] == filtro.conferir(criterios)
    assert filtro.contar(con, carregado["criterios"]) == 9
    filtro.renomear(con, salvo["id"], "Outro nome")
    assert [f["nome"] for f in filtro.salvos(con)] == ["Outro nome"]
    filtro.excluir(con, salvo["id"])
    assert filtro.salvos(con) == []


@pytest.mark.criterio("filtro.md", 10)
def test_gerar_sem_serie_cria_o_caderno_na_pasta_escolhida(con):
    acervo(con)
    pasta = cadernos.criar_pasta(con, "Concursos de 2024")
    feito = filtro.gerar(con, {"anos": [2024]}, "Caderno de 2024", pasta)
    caderno = cadernos.obter(con, feito["caderno"])
    assert (caderno["pasta"], len(cadernos.codigos_do_caderno(con, feito["caderno"]))) == (pasta, 10)
    assert caderno["posicao"] == cadernos.codigos_do_caderno(con, feito["caderno"])[0], "abre na questão 1"
    assert cadernos.descrever_origem(con, [{"tipo": "filtro", "criterios": filtro.conferir({"anos": [2024]})}]) == ["Filtro: Objetivas; Ano: 2024"]


@pytest.mark.criterio("filtro.md", 11)
def test_serie_tira_as_usadas_do_saldo_e_nao_repete(con):
    fabrica.prova(con, lista=questoes(1, 70))
    criterios = {"anos": [2025]}
    usadas = []
    primeiro = filtro.gerar(con, criterios, "Série", quantidade=20, sem=usadas)
    usadas += primeiro["codigos"]
    assert filtro.contar(con, criterios, sem=usadas) == 50
    segundo = filtro.gerar(con, criterios, "Série", quantidade=20, sem=usadas)
    assert len(segundo["codigos"]) == 20 and not set(segundo["codigos"]) & set(primeiro["codigos"])


@pytest.mark.criterio("filtro.md", 7)
@pytest.mark.criterio("filtro.md", 8)
def test_quantidades_por_materia_e_geracao_com_elas(con):
    a = arvore.criar(con, "Língua Portuguesa")[0]
    b = arvore.criar(con, "Raciocínio Lógico")[0]
    sub = arvore.criar(con, "Sequências", pai=b)[0]
    fabrica.prova(con, lista=questoes(1, 30), no=a)
    fabrica.prova(con, lista=questoes(31, 10), no=sub, nome="B")
    fabrica.prova(con, lista=questoes(41, 2), nome="Sem matéria")
    tabela = filtro.quantidades(con, {"anos": [2025]})
    assert tabela["total"] == 42
    assert [(x["nome"], x["total"]) for x in tabela["linhas"]] == [("Língua Portuguesa", 30), ("Raciocínio Lógico", 10), ("Sem matéria", 2)]
    assert tabela["linhas"][1]["assuntos"] == [{"id": sub, "nome": "Sequências", "total": 10}]
    assuntos = filtro.quantidades(con, {"anos": [2025]}, "assuntos")
    assert assuntos["linhas"][1]["nome"] == "Raciocínio Lógico › Sequências"
    feito = filtro.gerar(con, {"anos": [2025]}, "Com quantidades", quantidades_={str(a): 3, str(b): 2, "0": 0}, escolha="recentes")
    escolhidas = cadernos.codigos_do_caderno(con, feito["caderno"])
    assert len(escolhidas) == 5


@pytest.mark.criterio("decisoes.md", 4)
def test_gabarito_certo_e_errado_juntos_somam(con):
    lista = [fabrica.questao(n, tipo="certo_errado", alternativas=[], resposta="C") for n in range(1, 11)]
    lista += [fabrica.questao(n, tipo="certo_errado", alternativas=[], resposta="E") for n in range(11, 23)]
    fabrica.prova(con, lista=lista)
    assert filtro.contar(con, {"respostas": ["C"]}) == 10
    assert filtro.contar(con, {"respostas": ["E"]}) == 12
    assert filtro.contar(con, {"respostas": ["C", "E"]}) == 22


@pytest.mark.criterio("filtro.md", 14)
@pytest.mark.criterio("filtro.md", 15)
def test_termos_somam_e_o_ano_restringe(con):
    lista = [com_palavra(n, "pirilampo") for n in range(1, 70)]  # 69
    lista += [com_palavra(n, "sabiá") for n in range(70, 76)]  # 6, mais 1 em comum: 7
    lista[0]["enunciado"] += " Um sabiá pousou."
    fabrica.prova(con, lista=lista, ano=2022)
    fabrica.prova(con, lista=[com_palavra(n, "pirilampo") for n in range(1, 4)], ano=2021, nome="Velha")
    assert filtro.termo(con, "objetivas", "pirilampo")["total"] == 72
    assert filtro.termo(con, "objetivas", "sabia")["total"] == 7
    assert filtro.contar(con, {"termos": ["pirilampo", "sabiá"], "anos": [2022]}) == 75
    assert filtro.contar(con, {"termos": ["pirilampo", "sabiá"]}) == 78
    assert filtro.contar(con, {"termos": ["pirilampo", "sabiá"], "anos": [2021]}) == 3


@pytest.mark.criterio("filtro.md", 16)
def test_termo_so_numa_alternativa_e_achado(con):
    _, codigos = fabrica.prova(con, lista=[com_palavra(1, "astrolábio", onde="alternativa"), fabrica.questao(2)])
    assert filtro.codigos(con, {"termos": ["astrolabio"]}) == [codigos[0]]


def test_termo_acha_o_plural_e_sem_acento(con):
    lista = [com_palavra(1, "ações"), com_palavra(2, "papel"), com_palavra(3, "Coração")]
    _, codigos = fabrica.prova(con, lista=lista)
    assert filtro.codigos(con, {"termos": ["ação"]}) == [codigos[0]]
    assert filtro.codigos(con, {"termos": ["papéis"]}) == [codigos[1]]
    assert filtro.codigos(con, {"termos": ["coracoes"]}) == [codigos[2]]
    assert filtro.termo(con, "objetivas", "inexistente")["total"] == 0  # D12: a tela avisa


def test_indice_acompanha_a_correcao_da_questao(con):
    from programa.regras import questoes as regras_questoes

    _, codigos = fabrica.prova(con, lista=[fabrica.questao(1)])
    assert filtro.codigos(con, {"termos": ["catavento"]}) == []
    q = regras_questoes.carregar(con, codigos[0])
    q["alternativas"][0]["texto"] = "Um catavento colorido."
    regras_questoes.alterar(con, codigos[0], q)
    assert filtro.codigos(con, {"termos": ["catavento"]}) == codigos


@pytest.mark.criterio("resolucao.md", 7)
def test_respondida_na_previa_sai_com_excluir_resolvidas(con):
    _, codigos = fabrica.prova(con, lista=questoes(1, 3))
    resolucao.responder(con, codigos[1], "A", 5)  # na prévia: fora de cadernos
    assert sorted(filtro.codigos(con, {"anos": [2025], "excluir": ["resolvidas"]})) == [codigos[0], codigos[2]]
    assert filtro.codigos(con, {"anos": [2025], "excluir": ["nao_resolvidas"]}) == [codigos[1]]


def test_historico_e_atividade(con):
    _, codigos = fabrica.prova(con, lista=questoes(1, 4))  # respostas: B, C, D, E
    resolucao.responder(con, codigos[0], "B", 3)  # certa
    resolucao.responder(con, codigos[1], "A", 3)  # errada
    resolucao.guardar_anotacao(con, codigos[2], "Lembrar disto.")
    favoritas.favoritar(con, codigos[3])
    base = {"anos": [2025]}
    assert sorted(filtro.codigos(con, base | {"excluir": ["acertadas"]})) == [codigos[1], codigos[2], codigos[3]]
    assert sorted(filtro.codigos(con, base | {"excluir": ["erradas"]})) == [codigos[0], codigos[2], codigos[3]]
    assert filtro.codigos(con, base | {"somente": ["anotadas"]}) == [codigos[2]]
    assert filtro.codigos(con, base | {"somente": ["favoritas"]}) == [codigos[3]]
    assert filtro.codigos(con, {"grupos": [0]}) == [codigos[3]]


def test_formatos_e_proprias(con):
    from programa.regras import questoes as regras_questoes

    _, codigos = fabrica.prova(con, lista=questoes(1, 2) + [fabrica.questao(3, tipo="discursiva", alternativas=[])])
    propria = regras_questoes.criar(con, fabrica.questao(1), "propria")
    assert filtro.previa(con, {})["total"] == 3
    assert filtro.codigos(con, {"formato": "discursivas"}) == [codigos[2]]
    assert filtro.codigos(con, {"formato": "proprias"}) == [propria]
    assert propria not in filtro.codigos(con, {"excluir": ["proprias"]})


def test_criterio_estranho_e_recusado(con):
    for ruim in ({"anos": "2020"}, {"formato": "simulado"}, {"excluir": ["tudo"]}, {"cargos": [["só órgão"]]}, {"termos": ["  "]}):
        with pytest.raises(ErroDeUso):
            filtro.contar(con, ruim)


@pytest.mark.criterio("cadernos.md", 9)
def test_caderno_cortado_do_filtro_oferece_o_resto(con):
    fabrica.prova(con, lista=questoes(1, 50))
    feito = filtro.gerar(con, {"anos": [2025]}, "Vinte de cinquenta", quantidade=20)
    oferta = cadernos.verificar(con, feito["caderno"])
    assert (len(oferta["entram"]), oferta["saem"]) == (30, [])
    assert len(cadernos.codigos_do_caderno(con, feito["caderno"])) == 20, "nada muda antes de concluir"


@pytest.mark.criterio("filtro.md", 12)
def test_busca_por_codigo_com_cerquilha(con):
    assert busca.codigo_pedido("#42") == 42 and busca.codigo_pedido(" # 7 ") == 7
    assert busca.codigo_pedido("42") is None and busca.codigo_pedido("#4a") is None


def test_valores_das_dimensoes(con):
    acervo(con)
    assert [v["valor"] for v in filtro.valores(con, "anos")] == [2024, 2023]
    assert [v["valor"] for v in filtro.valores(con, "bancas")] == ["Banca Fictícia", "Banca Imaginária"]
    assert filtro.valores(con, "orgaos") == [{"valor": "Prefeitura de Vila Inventada", "nome": "Prefeitura de Vila Inventada", "filhos": True}]
    assert [v["nome"] for v in filtro.valores(con, "orgaos", pai="Prefeitura de Vila Inventada")] == ["Cargo A", "Cargo B", "Cargo C"]
    achados = filtro.valores(con, "orgaos", trecho="cargo b")
    assert achados == [{"valor": ["Prefeitura de Vila Inventada", "Cargo B"], "nome": "Cargo B", "acima": "Prefeitura de Vila Inventada"}]
    assert filtro.contar(con, {"cargos": [["Prefeitura de Vila Inventada", "Cargo B"]]}) == 6
    assert filtro.contar(con, {"orgaos": ["Prefeitura de Vila Inventada"]}) == 20


def test_filtro_da_prova(con):
    numero, _ = fabrica.prova(con, lista=questoes(1, 40), ano=2019, cargo="Fiscal de Nuvens")
    fabrica.prova(con, lista=questoes(1, 5), ano=2019, cargo="Outro cargo", nome="Outra")
    criterios = filtro.da_prova(con, numero)
    assert criterios == {"formato": "objetivas", "anos": [2019], "cargos": [["Prefeitura de Vila Inventada", "Fiscal de Nuvens"]], "excluir": ["proprias"]}
    assert filtro.contar(con, criterios) == 40


def test_previa_anda_pela_vizinha_mesmo_quando_a_atual_sai(con):
    _, codigos = fabrica.prova(con, lista=questoes(1, 4))
    criterios = {"anos": [2025], "excluir": ["resolvidas"]}
    primeira = filtro.previa(con, criterios)
    assert (primeira["total"], primeira["posicao"], primeira["codigo"]) == (4, 0, codigos[3])
    resolucao.responder(con, codigos[3], "A", 5)  # respondida na prévia: sai do resultado
    seguinte = filtro.previa(con, criterios, vizinha_de=codigos[3], sentido=1)
    assert (seguinte["total"], seguinte["posicao"], seguinte["codigo"]) == (3, 0, codigos[2])
    assert filtro.previa(con, criterios, vizinha_de=codigos[2], sentido=1)["codigo"] == codigos[1]
    assert filtro.previa(con, criterios, vizinha_de=codigos[1], sentido=-1)["codigo"] == codigos[2]
    fim = filtro.previa(con, criterios, vizinha_de=codigos[0], sentido=1)
    assert (fim["posicao"], fim["codigo"]) == (2, codigos[0])


@pytest.mark.criterio("filtro.md", 12)
@pytest.mark.criterio("filtro.md", 13)
def test_busca_por_codigo_e_por_texto(con):
    lista = [com_palavra(1, "farol"), com_palavra(2, "Faróis"), fabrica.questao(3)]
    _, codigos = fabrica.prova(con, lista=lista)
    exata = busca.buscar(con, f"#{codigos[2]}")
    assert (exata["total"], exata["codigo"], exata["por_codigo"]) == (1, codigos[2], True)
    assert busca.buscar(con, "#999999")["total"] == 0
    achadas = busca.buscar(con, "FAROL")
    assert (achadas["total"], achadas["codigo"]) == (2, codigos[1])
    assert busca.buscar(con, "submarino")["total"] == 0
    with pytest.raises(ErroDeUso):
        busca.gerar(con, "submarino", "Nada")
    feito = busca.gerar(con, "farol", "Faróis")
    assert sorted(cadernos.codigos_do_caderno(con, feito["caderno"])) == codigos[:2]


def test_editar_os_filtros_do_caderno_mantem_as_respostas_das_que_ficam(con):
    """cadernos.md, "Editar filtros", e D16."""
    q = acervo(con)
    feito = filtro.gerar(con, {"anos": [2024]}, "Caderno de 2024")
    caderno = feito["caderno"]
    fica, sai = q["b"][0], q["c"][0]
    resolucao.responder(con, fica, "A", 5, caderno=caderno)
    resolucao.responder(con, sai, "A", 5, caderno=caderno)
    assert cadernos.dados(con, caderno)["filtros"] == [0]
    assert cadernos.filtro_do_caderno(con, caderno, 0)["criterios"] == {"formato": "objetivas", "anos": [2024]}
    novo = {"anos": [2024], "bancas": ["Banca Fictícia"]}  # sai a prova C (4 questões)
    assert cadernos.previa_do_filtro_editado(con, caderno, 0, novo) == {"entram": 0, "saem": 4, "total": 6}
    assert len(cadernos.codigos_do_caderno(con, caderno)) == 10, "a prévia não muda nada"
    assert cadernos.salvar_filtro_editado(con, caderno, 0, novo) == {"entraram": 0, "sairam": 4, "total": 6}
    agora = cadernos.codigos_do_caderno(con, caderno)
    assert fica in agora and sai not in agora
    item = con.execute("SELECT resposta FROM caderno_item WHERE caderno = ? AND questao = ?", (caderno, fica)).fetchone()
    assert item[0] is not None, "a que continua mantém a resposta"
    assert con.execute("SELECT count(*) FROM resposta WHERE questao = ?", (sai,)).fetchone()[0] == 1, "o histórico fica"
    assert cadernos.descrever_origem(con, [{"tipo": "filtro", "criterios": filtro.conferir(novo)}])[0] in cadernos.dados(con, caderno)["origem"]
    with pytest.raises(Exception):
        cadernos.filtro_do_caderno(con, caderno, 3)


def test_caderno_antigo_com_filtro_de_dificuldade_continua_abrindo(con):
    """O filtro de dificuldade saiu da tela (DUVIDAS #58), mas o critério guardado num caderno segue valendo."""
    lista = questoes(1, 3)
    lista[0]["dificuldade"] = 4
    fabrica.prova(con, lista=lista)
    assert filtro.previa(con, {"anos": [2025], "dificuldades": [4]}, 0)["total"] == 1


def test_voltar_a_questao_em_que_parou(con):
    """Sentido 0: a própria questão; se ela saiu do resultado, a seguinte; se era a última, a que ficou por último."""
    _, codigos = fabrica.prova(con, 4)
    ordem = [filtro.previa(con, {"anos": [2025]}, n)["codigo"] for n in range(4)]
    assert sorted(ordem) == sorted(codigos)
    r = filtro.previa(con, {"anos": [2025]}, 0, None, ordem[1], 0)
    assert (r["posicao"], r["codigo"], r["total"]) == (1, ordem[1], 4)
    con.execute("UPDATE questao SET oculta = 1 WHERE codigo = ?", (ordem[1],))
    r = filtro.previa(con, {"anos": [2025]}, 0, None, ordem[1], 0)
    assert (r["posicao"], r["codigo"], r["total"]) == (1, ordem[2], 3)
    con.execute("UPDATE questao SET oculta = 1 WHERE codigo = ?", (ordem[3],))
    r = filtro.previa(con, {"anos": [2025]}, 0, None, ordem[3], 0)
    assert (r["posicao"], r["codigo"], r["total"]) == (1, ordem[2], 2)
