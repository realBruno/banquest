"""Cadernos, pastas, resolução e favoritas, pelas regras (sem tela). Questões inventadas."""

import json

import pytest

from programa.regras import arvore, cadernos, favoritas, preferencias, questoes, resolucao
from programa.regras.banco import gravacao
from programa.regras.erros import ErroDeUso
from programa.regras.tempo import carimbo, ha_dias
from testes import fabrica


def certa(con, codigo):
    return con.execute("SELECT resposta FROM questao WHERE codigo = ?", (codigo,)).fetchone()[0]


def errada(con, codigo):
    return next(letra for letra in "ABCDE" if letra != certa(con, codigo))


def caderno_da_prova(con, quantas=20, nome="Caderno de teste", **mudancas):
    prova, codigos = fabrica.prova(con, quantas, **mudancas)
    (caderno,) = cadernos.criar(con, nome, [{"tipo": "prova", "prova": prova}])
    return caderno, codigos


def responder(con, caderno, codigo, acerto=True, tempo=None):
    letra = certa(con, codigo) if acerto else errada(con, codigo)
    return resolucao.responder(con, codigo, letra, tempo, caderno=caderno)


# Dados


def test_formato_3_tem_a_pasta_inicial(con):
    assert [tuple(r) for r in con.execute("SELECT nome, inicial FROM pasta")] == [("Meus cadernos", 1)]
    with pytest.raises(ErroDeUso, match="inicial"):
        cadernos.excluir_pasta(con, cadernos.pasta_inicial(con), "EXCLUIR")


def test_caderno_novo_abre_na_questao_1_sem_respostas_e_sem_tempo(con):
    caderno, codigos = caderno_da_prova(con, 5)
    aberto = resolucao.abrir(con, caderno)
    assert [i[0] for i in aberto["itens"]] == codigos
    assert aberto["posicao"] == 0 and aberto["tempo"] == 0
    assert aberto["placar"]["resolvidas"] == 0 and aberto["placar"]["total"] == 5
    assert aberto["caminho"] == ["Meus cadernos"]


def test_caderno_sem_questao_nao_e_criado(con):
    prova, codigos = fabrica.prova(con, 2)
    for c in codigos:
        resolucao.responder(con, c, certa(con, c))
    with pytest.raises(ErroDeUso, match="Nenhuma questão"):
        cadernos.criar(con, "Vazio", [{"tipo": "prova", "prova": prova, "sem_resolvidas": True}])


def test_caderno_do_assunto_inclui_os_de_dentro_e_corta_a_quantidade(con):
    materia, _ = arvore.criar(con, "Meteorologia")
    assunto, _ = arvore.criar(con, "Nuvens", materia)
    fabrica.prova(con, 3, no=materia)
    fabrica.prova(con, 4, no=assunto, orgao="Outro órgão")
    (inteiro,) = cadernos.criar(con, "Tudo", [{"tipo": "no", "no": materia}])
    assert resolucao.placar(con, inteiro)["total"] == 7
    (cortado,) = cadernos.criar(con, "Cinco", [{"tipo": "no", "no": materia}], quantidade=5)
    assert resolucao.placar(con, cortado)["total"] == 5
    serie = cadernos.criar(con, "Série", [{"tipo": "no", "no": materia}], quantidade=3, serie=True)
    assert [resolucao.placar(con, c)["total"] for c in serie] == [3, 3, 1]
    assert [cadernos.obter(con, c)["nome"] for c in serie] == ["Série 1", "Série 2", "Série 3"]


# Resolver


@pytest.mark.criterio("resolucao.md", 2)
def test_acerto_soma_uma_resolvida_e_um_acerto(con):
    caderno, codigos = caderno_da_prova(con, 3)
    r = responder(con, caderno, codigos[0])
    assert r["resultado"] == "certa"
    assert (r["placar"]["resolvidas"], r["placar"]["certas"], r["placar"]["erradas"]) == (1, 1, 0)


@pytest.mark.criterio("resolucao.md", 3)
def test_erro_informa_a_correta(con):
    caderno, codigos = caderno_da_prova(con, 3)
    r = responder(con, caderno, codigos[0], acerto=False)
    assert r["resultado"] == "errada" and r["correta"] == certa(con, codigos[0]) != r["alternativa"]


def test_gabarito_so_vem_depois_de_responder(con):
    caderno, codigos = caderno_da_prova(con, 2)
    assert "resposta" not in resolucao.questao(con, codigos[0], caderno)
    responder(con, caderno, codigos[0])
    assert resolucao.questao(con, codigos[0], caderno)["resposta"] == certa(con, codigos[0])
    assert resolucao.gabarito_e_teoria(con, codigos[1])["resposta"] == certa(con, codigos[1])  # a pedido (D8)


@pytest.mark.criterio("resolucao.md", 5)
def test_cada_caderno_guarda_a_propria_resposta(con):
    caderno_a, codigos = caderno_da_prova(con, 3)
    (caderno_b,) = cadernos.criar(con, "B", [{"tipo": "codigos", "codigos": codigos}])
    responder(con, caderno_a, codigos[0])
    assert resolucao.questao(con, codigos[0], caderno_a)["item"]["resposta"]["resultado"] == "certa"
    assert resolucao.questao(con, codigos[0], caderno_b)["item"]["resposta"] is None
    assert resolucao.placar(con, caderno_b)["resolvidas"] == 0


@pytest.mark.criterio("resolucao.md", 6)
def test_desempenho_mostra_as_respostas_dos_dois_cadernos(con):
    caderno_a, codigos = caderno_da_prova(con, 3)
    (caderno_b,) = cadernos.criar(con, "B", [{"tipo": "codigos", "codigos": codigos}])
    responder(con, caderno_a, codigos[0], acerto=False, tempo=40)
    responder(con, caderno_b, codigos[0], tempo=25)
    d = resolucao.desempenho(con, codigos[0])
    assert len(d["respostas"]) == 2
    assert {(r["alternativa"], r["tempo"], r["resultado"]) for r in d["respostas"]} == {
        (errada(con, codigos[0]), 40, "errada"), (certa(con, codigos[0]), 25, "certa")}
    assert all(r["data"] for r in d["respostas"]) and (d["certas"], d["erradas"]) == (1, 1)


@pytest.mark.criterio("resolucao.md", 7)
def test_respondida_fora_de_cadernos_sai_de_quem_exclui_as_resolvidas(con):
    prova, codigos = fabrica.prova(con, 4)
    r = resolucao.responder(con, codigos[1], certa(con, codigos[1]))  # questão sozinha (D40)
    assert con.execute("SELECT origem FROM resposta").fetchone()[0] == "previa" and r["resultado"] == "certa"
    (caderno,) = cadernos.criar(con, "Sem as resolvidas", [{"tipo": "prova", "prova": prova, "sem_resolvidas": True}])
    assert cadernos.codigos_do_caderno(con, caderno) == [codigos[0], codigos[2], codigos[3]]


@pytest.mark.criterio("resolucao.md", 11)
def test_anotacao_aparece_em_outro_caderno(con):
    caderno_a, codigos = caderno_da_prova(con, 3)
    (caderno_b,) = cadernos.criar(con, "B", [{"tipo": "codigos", "codigos": codigos}])
    resolucao.guardar_anotacao(con, codigos[1], "Lembrar da regra das nuvens.")
    assert resolucao.questao(con, codigos[1], caderno_b)["anotacao"]["texto"] == "Lembrar da regra das nuvens."
    assert [i[4] for i in resolucao.abrir(con, caderno_b)["itens"]] == [0, 1, 0]
    with pytest.raises(ErroDeUso, match="vazia"):
        resolucao.guardar_anotacao(con, codigos[1], "   ")


@pytest.mark.criterio("resolucao.md", 12)
def test_reabre_na_ultima_questao_vista_com_o_tempo(con):
    caderno, codigos = caderno_da_prova(con, 5)
    resolucao.guardar_lugar(con, caderno, codigos[1], 75)
    aberto = resolucao.abrir(con, caderno)
    assert aberto["posicao"] == 1 and aberto["tempo"] == 75


@pytest.mark.criterio("resolucao.md", 14)
def test_discursiva_feita_e_desmarcada(con):
    prova, codigos = fabrica.prova(con, lista=[fabrica.questao(1), fabrica.questao(2, tipo="discursiva")])
    (caderno,) = cadernos.criar(con, "Com discursiva", [{"tipo": "prova", "prova": prova}])
    r = resolucao.responder(con, codigos[1], None, caderno=caderno, nota=8)
    assert r["resultado"] == "feita" and r["nota"] == 8
    p = r["placar"]
    assert (p["feitas"], p["resolvidas"], p["base_todas"]) == (1, 0, 1)  # não conta como acerto (D4)
    desfeita = resolucao.desfazer_feita(con, caderno, codigos[1])
    assert desfeita["placar"]["feitas"] == 0
    assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 1  # o registro fica (DUVIDAS #20)


@pytest.mark.criterio("resolucao.md", 16)
def test_marcada_sem_enviar_fica_guardada_e_nao_muda_o_placar(con):
    caderno, codigos = caderno_da_prova(con, 3)
    resolucao.marcar(con, caderno, codigos[0], "B")
    aberto = resolucao.abrir(con, caderno)  # como reabrir o caderno
    assert aberto["itens"][0][2] == "B"
    assert aberto["placar"]["resolvidas"] == 0 and aberto["placar"]["pendentes"] == 1
    assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 0
    with pytest.raises(ErroDeUso, match="não existe"):
        resolucao.marcar(con, caderno, codigos[0], "Z")


@pytest.mark.criterio("resolucao.md", 17)
def test_responder_tres_vezes_grava_uma_so(con):
    caderno, codigos = caderno_da_prova(con, 2)
    primeira = responder(con, caderno, codigos[0], acerto=False)
    for _ in range(2):
        de_novo = resolucao.responder(con, codigos[0], certa(con, codigos[0]), caderno=caderno)
        assert de_novo["repetida"] and de_novo["resultado"] == primeira["resultado"] == "errada"
    assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 1


@pytest.mark.criterio("resolucao.md", 19)
def test_tres_pendentes_e_enviar_todas(con):
    caderno, codigos = caderno_da_prova(con, 6)
    for c in codigos[1:4]:
        resolucao.marcar(con, caderno, c, certa(con, c))
    assert resolucao.placar(con, caderno)["pendentes"] == 3
    enviadas = resolucao.enviar_pendentes(con, caderno)
    assert set(enviadas["respostas"]) == set(codigos[1:4])
    assert enviadas["placar"]["pendentes"] == 0 and enviadas["placar"]["certas"] == 3
    assert {r[0] for r in con.execute("SELECT tempo FROM resposta")} == {None}  # em lote, sem tempo


def test_anulada_e_sem_gabarito_nao_aceitam_resposta_no_caderno(con):
    prova, codigos = fabrica.prova(con, lista=[fabrica.questao(1, situacao="anulada"), fabrica.questao(2, resposta=None), fabrica.questao(3)])
    (caderno,) = cadernos.criar(con, "Casos", [{"tipo": "prova", "prova": prova}])
    for c in codigos[:2]:
        with pytest.raises(ErroDeUso):
            resolucao.responder(con, c, "A", caderno=caderno)
    p = resolucao.placar(con, caderno)
    assert (p["anuladas"], p["sem_gabarito"], p["base_todas"]) == (1, 1, 1)


# Estatísticas


@pytest.mark.criterio("cadernos.md", 10)
def test_base_todas_ou_resolvidas(con):
    caderno, codigos = caderno_da_prova(con, 20)
    for c in codigos[:3]:
        responder(con, caderno, c)
    responder(con, caderno, codigos[3], acerto=False)
    assert resolucao.estatisticas(con, caderno, "todas")["percentual"] == 15
    assert resolucao.estatisticas(con, caderno, "resolvidas")["percentual"] == 75


@pytest.mark.criterio("decisoes.md", 1)
def test_anuladas_ficam_fora_do_percentual(con):
    lista = [fabrica.questao(n, situacao="anulada" if n in (4, 9) else "valida") for n in range(1, 21)]
    prova, codigos = fabrica.prova(con, lista=lista)
    (caderno,) = cadernos.criar(con, "Com anuladas", [{"tipo": "prova", "prova": prova}])
    for c in codigos:
        if c not in (codigos[3], codigos[8]):
            responder(con, caderno, c)
    e = resolucao.estatisticas(con, caderno)
    assert e["percentual"] == 100 and e["placar"]["anuladas"] == 2


@pytest.mark.criterio("importar.md", 5)
def test_anulada_depois_de_respondida_sai_dos_totais_e_fica_no_historico(con):
    caderno, codigos = caderno_da_prova(con, 4)
    responder(con, caderno, codigos[0], acerto=False)
    responder(con, caderno, codigos[1])
    with gravacao(con):
        con.execute("UPDATE questao SET situacao = 'anulada' WHERE codigo = ?", (codigos[0],))
    from programa.regras import respostas
    respostas.recalcular(con, [codigos[0]])
    e = resolucao.estatisticas(con, caderno, "resolvidas")
    assert (e["placar"]["resolvidas"], e["placar"]["anuladas"], e["percentual"]) == (1, 1, 100)
    assert resolucao.desempenho(con, codigos[0])["respostas"][0]["resultado"] == "anulada"


@pytest.mark.criterio("decisoes.md", 3)
def test_discursiva_feita_nao_entra_no_percentual(con):
    lista = [fabrica.questao(n) for n in range(1, 8)] + [fabrica.questao(8, tipo="discursiva")]
    prova, codigos = fabrica.prova(con, lista=lista)
    (caderno,) = cadernos.criar(con, "Oito", [{"tipo": "prova", "prova": prova}])
    for c in codigos[:5]:
        responder(con, caderno, c)
    for c in codigos[5:7]:
        responder(con, caderno, c, acerto=False)
    resolucao.responder(con, codigos[7], None, caderno=caderno)
    assert resolucao.estatisticas(con, caderno, "todas")["percentual"] == 71.43
    assert resolucao.estatisticas(con, caderno, "resolvidas")["percentual"] == 71.43


def test_liquida_pode_ser_negativa(con):
    caderno, codigos = caderno_da_prova(con, 7)
    for c in codigos[:2]:
        responder(con, caderno, c)
    for c in codigos[2:]:
        responder(con, caderno, c, acerto=False)
    assert resolucao.estatisticas(con, caderno, "todas", "liquida")["percentual"] == -42.86


def test_tabela_por_materia_e_temas(con):
    materia, _ = arvore.criar(con, "Meteorologia")
    nuvens, _ = arvore.criar(con, "Nuvens", materia)
    ventos, _ = arvore.criar(con, "Ventos", materia)
    _, de_nuvens = fabrica.prova(con, 3, no=nuvens)
    _, de_ventos = fabrica.prova(con, 2, no=ventos, orgao="Outro")
    (caderno,) = cadernos.criar(con, "Meteorologia", [{"tipo": "no", "no": materia}])
    responder(con, caderno, de_nuvens[0], acerto=False)
    responder(con, caderno, de_nuvens[1])
    e = resolucao.estatisticas(con, caderno, "resolvidas")
    (linha,) = e["materias"]
    assert (linha["rotulo"], linha["questoes"], linha["percentual"]) == ("Meteorologia", 5, 50)
    assert [(a["rotulo"], a["pode_marcar"]) for a in linha["assuntos"]] == [("Nuvens", True), ("Ventos", False)]
    novo = resolucao.de_temas(con, caderno, [nuvens], "erradas", "Erradas de nuvens")
    assert cadernos.codigos_do_caderno(con, novo) == [de_nuvens[0]]
    novo = resolucao.de_temas(con, caderno, [nuvens, ventos], "nao_resolvidas", "Faltam")
    assert set(cadernos.codigos_do_caderno(con, novo)) == {de_nuvens[2], *de_ventos}


# Subconjunto, importar, união, pasta


@pytest.mark.criterio("cadernos.md", 1)
@pytest.mark.criterio("cadernos.md", 2)
@pytest.mark.criterio("cadernos.md", 3)
def test_caderno_dos_erros_e_importar_respostas(con):
    caderno, codigos = caderno_da_prova(con, 6)
    responder(con, caderno, codigos[0])
    responder(con, caderno, codigos[1], acerto=False)
    responder(con, caderno, codigos[2], acerto=False)
    resolucao.guardar_lugar(con, caderno, codigos[2], 300)
    novo = resolucao.de_recorte(con, caderno, "erradas", "Erros do caderno")
    aberto = resolucao.abrir(con, novo)
    assert [i[0] for i in aberto["itens"]] == codigos[1:3]
    assert aberto["placar"]["resolvidas"] == 0 and aberto["tempo"] == 0 and aberto["posicao"] == 0
    # 2: acertar no novo não muda a origem
    responder(con, novo, codigos[1])
    assert resolucao.questao(con, codigos[1], caderno)["item"]["estado"] == "errada"
    # 3: importar traz a resposta mais recente
    assert cadernos.importar_respostas(con, caderno) == {"importadas": 1}
    assert resolucao.questao(con, codigos[1], caderno)["item"]["estado"] == "certa"
    assert cadernos.importar_respostas(con, caderno) == {"importadas": 0}


def test_recorte_vazio_nao_gera_caderno(con):
    caderno, _ = caderno_da_prova(con, 3)
    with pytest.raises(ErroDeUso, match="vazio"):
        resolucao.de_recorte(con, caderno, "erradas", "Nada")
    assert next(linha for linha in resolucao.estatisticas(con, caderno)["linhas"] if linha["recorte"] == "erradas")["quantidade"] == 0


@pytest.mark.criterio("cadernos.md", 4)
def test_uniao_elimina_repetidas_e_mantem_os_originais(con):
    grande, codigos = caderno_da_prova(con, 20)
    (pequeno,) = cadernos.criar(con, "Dois", [{"tipo": "codigos", "codigos": codigos[5:7]}])
    responder(con, pequeno, codigos[5])
    unido = cadernos.unir(con, [grande, pequeno], "Unido")
    assert resolucao.placar(con, unido)["total"] == 20 and resolucao.placar(con, unido)["resolvidas"] == 0
    assert cadernos.obter(con, grande) and cadernos.obter(con, pequeno)
    com_respostas = cadernos.unir(con, [grande, pequeno], "Com respostas", importar_respostas=True, excluir_originais=True)
    assert resolucao.placar(con, com_respostas)["certas"] == 1
    with pytest.raises(ErroDeUso):
        cadernos.obter(con, grande)  # foi para a lixeira
    assert {c["id"] for c in cadernos.na_lixeira(con)} == {grande, pequeno}


@pytest.mark.criterio("cadernos.md", 5)
def test_caderno_da_pasta_inclui_e_remove(con):
    grande, codigos = caderno_da_prova(con, 20)
    (pequeno,) = cadernos.criar(con, "Dois", [{"tipo": "codigos", "codigos": codigos[:2]}])
    incluir, remover = {"cadernos": [grande]}, {"cadernos": [pequeno]}
    assert cadernos.previa_da_pasta(con, incluir, remover) == 18
    (novo,) = cadernos.da_pasta(con, "Da pasta", incluir, remover)
    assert resolucao.placar(con, novo)["total"] == 18
    assert set(cadernos.codigos_do_caderno(con, novo)) == set(codigos[2:])
    inicial = cadernos.pasta_inicial(con)
    assert cadernos.previa_da_pasta(con, {"pastas": [inicial]}, {}) == 20  # a pasta inteira, sem repetir


# Organizar


@pytest.mark.criterio("cadernos.md", 6)
def test_organizar_por_ano_renumera_e_respostas_acompanham(con):
    materia, _ = arvore.criar(con, "Meteorologia")
    primeiro, _ = arvore.criar(con, "Nuvens", materia)
    segundo, _ = arvore.criar(con, "Ventos", materia)
    _, recentes = fabrica.prova(con, 3, no=primeiro, ano=2025)
    _, antigas = fabrica.prova(con, 3, no=segundo, ano=2019, orgao="Outro")
    (caderno,) = cadernos.criar(con, "Por matéria", [{"tipo": "no", "no": materia}])
    antes = cadernos.codigos_do_caderno(con, caderno)
    responder(con, caderno, recentes[0])
    responder(con, caderno, antigas[1], acerto=False)
    cadernos.reorganizar(con, caderno, "ano")
    depois = cadernos.codigos_do_caderno(con, caderno)
    assert depois != antes and depois[:3] == antigas
    assert resolucao.questao(con, recentes[0], caderno)["item"]["estado"] == "certa"
    assert resolucao.questao(con, antigas[1], caderno)["item"]["estado"] == "errada"
    topicos = resolucao.abrir(con, caderno)["topicos"]
    assert [(t["rotulo"], t["primeira"], t["quantidade"]) for t in topicos] == [("2019", 1, 3), ("2025", 4, 3)]


def test_organizar_por_prova_segue_o_numero_original(con):
    prova, codigos = fabrica.prova(con, 4)
    with gravacao(con):  # números fora de ordem na prova
        for codigo, numero in zip(codigos, (4, 2, 3, 1)):
            con.execute("UPDATE questao_prova SET ordem = ? WHERE questao = ?", (numero, codigo))
    (caderno,) = cadernos.criar(con, "Prova", [{"tipo": "prova", "prova": prova}])
    assert cadernos.codigos_do_caderno(con, caderno) == [codigos[3], codigos[1], codigos[2], codigos[0]]


def test_relevancia_poe_o_assunto_maior_primeiro(con):
    materia, _ = arvore.criar(con, "M")
    pequeno, _ = arvore.criar(con, "Pequeno", materia)
    grande, _ = arvore.criar(con, "Grande", materia)
    _, do_pequeno = fabrica.prova(con, 1, no=pequeno)
    _, do_grande = fabrica.prova(con, 3, no=grande, orgao="Outro")
    (caderno,) = cadernos.criar(con, "R", [{"tipo": "no", "no": materia}], organizacao="relevancia")
    assert cadernos.codigos_do_caderno(con, caderno) == do_grande + do_pequeno


def test_adicionar_por_codigo_e_remover(con):
    caderno, codigos = caderno_da_prova(con, 3)
    _, outras = fabrica.prova(con, 2, orgao="Outro")
    r = cadernos.adicionar(con, caderno, [outras[0], codigos[0], 999999])
    assert (r["entraram"], r["ja_estavam"], r["nao_existem"]) == ([outras[0]], [codigos[0]], [999999])
    assert cadernos.remover(con, caderno, [codigos[1]]) == 3
    assert [o for (o,) in con.execute("SELECT ordem FROM caderno_item WHERE caderno = ? ORDER BY ordem", (caderno,))] == [1, 2, 3]


# Verificar questões novas


@pytest.mark.criterio("cadernos.md", 9)
def test_verificar_oferece_o_que_o_corte_deixou_e_cancelar_nao_muda(con):
    materia, _ = arvore.criar(con, "Nuvens")
    fabrica.prova(con, 500, no=materia)
    (caderno,) = cadernos.criar(con, "Vinte", [{"tipo": "no", "no": materia}], quantidade=20)
    oferta = cadernos.verificar(con, caderno)
    assert len(oferta["entram"]) == 480 and oferta["saem"] == []
    assert oferta["por_materia"] == [{"materia": "Nuvens", "entram": 480, "saem": 0}]
    assert resolucao.placar(con, caderno)["total"] == 20  # cancelar é não concluir
    feito = cadernos.concluir_verificacao(con, caderno, oferta["entram"][:10], [])
    assert feito == {"entraram": 10, "sairam": 0, "total": 30}


def test_verificar_mostra_o_que_saiu_da_origem(con):
    materia, _ = arvore.criar(con, "Nuvens")
    outra, _ = arvore.criar(con, "Ventos")
    _, codigos = fabrica.prova(con, 4, no=materia)
    (caderno,) = cadernos.criar(con, "Nuvens", [{"tipo": "no", "no": materia, "sem_resolvidas": True}])
    responder(con, caderno, codigos[0])
    from programa.regras import classificacao
    classificacao.classificar(con, [codigos[3]], outra)
    oferta = cadernos.verificar(con, caderno)
    assert oferta["saem"] == [codigos[3]]  # a respondida aqui continua: é da origem
    cadernos.concluir_verificacao(con, caderno, [], oferta["saem"])
    assert cadernos.codigos_do_caderno(con, caderno) == codigos[:3]


# Zerar


@pytest.mark.criterio("cadernos.md", 15)
def test_zerar_os_erros_mantem_o_historico(con):
    caderno, codigos = caderno_da_prova(con, 6)
    for c in codigos[:3]:
        responder(con, caderno, c)
    responder(con, caderno, codigos[3], acerto=False)
    r = resolucao.zerar(con, caderno, "erradas")
    assert (r["zeradas"], r["placar"]["resolvidas"], r["placar"]["erradas"]) == (1, 3, 0)
    assert resolucao.questao(con, codigos[3], caderno)["item"]["resposta"] is None
    assert resolucao.desempenho(con, codigos[3])["respostas"][0]["resultado"] == "errada"


def test_zerar_tudo_tira_as_marcas(con):
    caderno, codigos = caderno_da_prova(con, 3)
    responder(con, caderno, codigos[0])
    resolucao.marcar(con, caderno, codigos[1], "A")
    resolucao.zerar(con, caderno, "todas")
    p = resolucao.placar(con, caderno)
    assert (p["resolvidas"], p["pendentes"]) == (0, 0)


# Gabarito do caderno


@pytest.mark.criterio("cadernos.md", 8)
def test_gabarito_envia_as_marcadas(con):
    caderno, codigos = caderno_da_prova(con, 5)
    resolucao.marcar(con, caderno, codigos[0], certa(con, codigos[0]))
    resolucao.marcar(con, caderno, codigos[2], errada(con, codigos[2]))
    resolucao.enviar_pendentes(con, caderno)
    linhas = resolucao.gabarito(con, caderno)["linhas"]
    assert [linha["estado"] for linha in linhas] == ["certa", "nao", "errada", "nao", "nao"]
    assert linhas[0]["data"] and linhas[2]["data"] and not linhas[1]["data"]
    assert linhas[0]["letras"] == list("ABCDE")


def test_buscar_no_caderno_por_palavra_ou_codigo(con):
    caderno, codigos = caderno_da_prova(con, 12)
    assert resolucao.buscar_no_caderno(con, caderno, "número 11") == [11]
    assert resolucao.buscar_no_caderno(con, caderno, str(codigos[2])) == [3]


# Pastas, atalho e lixeira


@pytest.mark.criterio("cadernos.md", 11)
def test_mover_para_subpasta(con):
    inicial = cadernos.pasta_inicial(con)
    sub = cadernos.criar_pasta(con, "Revisão", inicial)
    caderno, _ = caderno_da_prova(con, 3)
    antes = cadernos.conteudo_da_pasta(con, inicial)
    assert [c["id"] for c in antes["cadernos"]] == [caderno] and antes["subpastas"][0]["cadernos"] == []
    cadernos.mover(con, [caderno], sub)
    depois = cadernos.conteudo_da_pasta(con, inicial)
    assert depois["cadernos"] == [] and len(depois["subpastas"][0]["cadernos"]) == 1
    with pytest.raises(ErroDeUso, match="subpasta"):
        cadernos.criar_pasta(con, "Funda", sub)


@pytest.mark.criterio("decisoes.md", 7)
def test_atalho_continua_ao_mover(con):
    caderno, _ = caderno_da_prova(con, 3)
    cadernos.ligar_atalho(con, caderno)
    outra = cadernos.criar_pasta(con, "Outra")
    cadernos.mover(con, [caderno], outra)
    assert [c["id"] for c in cadernos.atalhos(con)] == [caderno]


@pytest.mark.criterio("cadernos.md", 16)
def test_lixeira_e_restaurar_movendo(con):
    caderno, codigos = caderno_da_prova(con, 3)
    responder(con, caderno, codigos[0])
    cadernos.excluir(con, [caderno])
    (na,) = cadernos.na_lixeira(con)
    assert na["id"] == caderno and na["excluido_em"] and na["perdas"] == {"questoes": 3, "respostas": 1}
    assert cadernos.conteudo_da_pasta(con, cadernos.pasta_inicial(con))["cadernos"] == []
    outra = cadernos.criar_pasta(con, "Outra")
    cadernos.restaurar(con, caderno, outra)
    assert cadernos.na_lixeira(con) == [] and cadernos.obter(con, caderno)["pasta"] == outra


def test_excluir_pasta_manda_os_cadernos_para_a_lixeira(con):
    pasta = cadernos.criar_pasta(con, "Velha")
    sub = cadernos.criar_pasta(con, "Sub", pasta)
    prova, codigos = fabrica.prova(con, 3)
    cadernos.criar(con, "Um", [{"tipo": "prova", "prova": prova}], pasta=pasta)
    cadernos.criar(con, "Dois", [{"tipo": "prova", "prova": prova}], pasta=sub)
    assert cadernos.impacto_da_pasta(con, pasta) == {"subpastas": 1, "cadernos": 2}
    with pytest.raises(ErroDeUso, match="confirmação"):
        cadernos.excluir_pasta(con, pasta, "")
    assert cadernos.excluir_pasta(con, pasta, "excluir") == {"cadernos": 2}
    assert len(cadernos.na_lixeira(con)) == 2 and con.execute("SELECT count(*) FROM questao").fetchone()[0] == 3


def test_apagar_de_vez_e_vencidos_nao_apagam_historico(con):
    caderno, codigos = caderno_da_prova(con, 3)
    responder(con, caderno, codigos[0])
    cadernos.excluir(con, [caderno])
    perdas = cadernos.perdas(con, caderno)
    with pytest.raises(ErroDeUso, match="mudou"):
        cadernos.apagar_de_vez(con, caderno, "APAGAR", {"questoes": 1, "respostas": 0})
    cadernos.apagar_de_vez(con, caderno, "APAGAR", perdas)
    assert con.execute("SELECT count(*) FROM resposta").fetchone()[0] == 1
    outro, _ = caderno_da_prova(con, 2)
    cadernos.excluir(con, [outro])
    with gravacao(con):
        con.execute("UPDATE caderno SET excluido_em = ? WHERE id = ?", (carimbo(ha_dias(31)), outro))
    assert cadernos.esvaziar_vencidos(con) == 1


def test_desempenho_da_pasta_soma_os_cadernos(con):
    caderno, codigos = caderno_da_prova(con, 4)
    (outro,) = cadernos.criar(con, "Outro", [{"tipo": "codigos", "codigos": codigos[:2]}])
    responder(con, caderno, codigos[0])
    responder(con, outro, codigos[0], acerto=False)
    d = cadernos.desempenho_da_pasta(con, cadernos.pasta_inicial(con))
    assert d == {"questoes": 6, "resolvidas": 2, "acertos": 1, "erros": 1}


def test_buscar_caderno_sem_acento(con):
    caderno_da_prova(con, 2, nome="Revisão de Meteorologia")
    assert [c["nome"] for c in cadernos.buscar(con, "revisao")] == ["Revisão de Meteorologia"]


# Favoritas


def test_favoritar_troca_de_grupo_e_atalho_usa_o_ultimo(con):
    _, codigos = fabrica.prova(con, 3)
    nuvens = favoritas.criar_grupo(con, "Nuvens", guardar=codigos[0])
    assert favoritas.situacao(con, codigos[0]) == {"grupo": nuvens, "nome": "Nuvens"}
    ventos = favoritas.criar_grupo(con, "Ventos")
    favoritas.favoritar(con, codigos[1], ventos)
    direto = favoritas.favoritar_direto(con, codigos[2])
    assert direto["antes"] is None and direto["depois"]["nome"] == "Ventos"  # D31
    favoritas.favoritar(con, codigos[0], ventos)
    assert favoritas.grupos(con)["grupos"] == [{"id": nuvens, "nome": "Nuvens", "questoes": 0}, {"id": ventos, "nome": "Ventos", "questoes": 3}]
    favoritas.desfavoritar(con, codigos[0])
    assert favoritas.situacao(con, codigos[0]) is None


@pytest.mark.criterio("decisoes.md", 8)
def test_excluir_grupo_leva_para_sem_grupo_e_restaurar_traz_de_volta(con):
    _, codigos = fabrica.prova(con, 4)
    grupo = favoritas.criar_grupo(con, "Nuvens")
    for c in codigos[:3]:
        favoritas.favoritar(con, c, grupo)
    favoritas.excluir_grupo(con, grupo)
    assert favoritas.grupos(con)["sem_grupo"] == 3 and favoritas.grupos(con)["ultimo"] is None
    outro = favoritas.criar_grupo(con, "Ventos")
    favoritas.favoritar(con, codigos[0], outro)  # foi para outro grupo nesse meio-tempo
    assert favoritas.restaurar_grupo(con, grupo) == {"voltaram": 2}
    assert favoritas.situacao(con, codigos[0])["nome"] == "Ventos"


def test_favorita_aparece_no_caderno(con):
    caderno, codigos = caderno_da_prova(con, 3)
    favoritas.favoritar(con, codigos[2])
    assert [i[3] for i in resolucao.abrir(con, caderno)["itens"]] == [0, 0, 1]
    assert resolucao.questao(con, codigos[2], caderno)["favorita"] == {"grupo": None, "nome": "Sem grupo"}


def test_marcadores_que_ocultam_ficam_guardados(con):
    caderno, _ = caderno_da_prova(con, 2)
    preferencias.guardar(con, {"ocultar.assunto": True})
    assert resolucao.abrir(con, caderno)["ocultar"] == {"placar": False, "assunto": True, "origem": False}


def test_teoria_e_a_nota_do_assunto(con):
    materia, _ = arvore.criar(con, "Meteorologia")
    arvore.guardar_nota(con, materia, "Nuvens altas: cirros.")
    _, codigos = fabrica.prova(con, 1, no=materia)
    assert resolucao.teoria(con, codigos[0])["nota"] == "Nuvens altas: cirros."
    assert resolucao.questao(con, codigos[0])["tem_teoria"]


def test_comentario_da_solucao(con):
    _, codigos = fabrica.prova(con, 1)
    assert not resolucao.questao(con, codigos[0])["tem_comentario"]
    resolucao.guardar_comentario(con, codigos[0], "A bandeira é azul porque **sim**.")
    assert resolucao.gabarito_e_teoria(con, codigos[0])["comentario"]["texto"].startswith("A bandeira")
    assert resolucao.guardar_comentario(con, codigos[0], "") is None


def test_origem_guardada_e_descrita(con):
    materia, _ = arvore.criar(con, "Meteorologia")
    prova, _ = fabrica.prova(con, 2, no=materia)
    (caderno,) = cadernos.criar(con, "Dois", [{"tipo": "prova", "prova": prova}, {"tipo": "no", "no": materia, "sem_resolvidas": True}])
    assert json.loads(cadernos.obter(con, caderno)["origem"])[1] == {"tipo": "no", "no": materia, "sem_resolvidas": True}
    assert cadernos.dados(con, caderno)["origem"] == [
        "Prova: Prova objetiva de Analista (Prefeitura de Vila Inventada, 2025)",
        "Matéria e assunto: Meteorologia, sem as já resolvidas"]
    with pytest.raises(ErroDeUso, match="origem"):
        cadernos.criar(con, "Ruim", [{"tipo": "outro"}])
