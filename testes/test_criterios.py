"""Cada critério das etapas feitas tem teste, e os cobertos em parte dizem o que falta."""

import ast
from pathlib import Path

ETAPA_1 = {
    "importar.md": {4, 5, 7, 8, 9, 10, 11, 12, 13},
    "classificar.md": {1, 2, 3, 4, 5, 6, 7, 8, 9},
    "copia-de-seguranca.md": {1, 2, 3, 4, 5, 6, 7, 8, 9},
    "decisoes.md": {2},
    "dominio-produto.md": {1, 2},
    "regras-gerais.md": {3},
}
# O critério 15 da resolução não vale (sem planos: decisoes.md, "Critérios que não valem").
ETAPA_2 = {
    "resolucao.md": set(range(1, 20)) - {15},
    "cadernos.md": set(range(1, 17)),
    "decisoes.md": {1, 3, 7, 8},
    "regras-gerais.md": {5, 6},
}
# Etapa 3: leitura de PDF.
ETAPA_3 = {
    "importar.md": {1, 2, 3, 6},
}
# Etapa 4: filtro e busca, provas completas, catálogo. Não valem (decisoes.md, "Critérios que não
# valem"): filtro.md 6, simulados.md 3 e 4, catalogos.md 4 a 6.
ETAPA_4 = {
    "filtro.md": set(range(1, 17)) - {6},
    "simulados.md": {1, 2, 5, 6},
    "catalogos.md": {1, 2, 3},
    "decisoes.md": {4},
}
# Etapa 5: estatísticas, painel, revisão em um só lugar, preferências de estudo. Não valem
# (decisoes.md, "Critérios que não valem"): estatisticas.md 11, revisao.md 8, conta.md menos o 6.
# Completa também classificar.md 7, copia-de-seguranca.md 8 e decisoes.md 3, que estavam em parte.
ETAPA_5 = {
    "estatisticas.md": set(range(1, 15)) - {11},
    "painel.md": set(range(1, 6)),
    "revisao.md": set(range(1, 8)),
    "revisao-unica.md": set(range(1, 9)),
    "conta.md": {6},
    "decisoes.md": {5, 6},
    "dominio-produto.md": {3},
}
ETAPA_6 = {
    "simulado-com-tempo.md": set(range(1, 12)),
}
# Etapa 7: uso pelo celular na rede de casa. Completa os critérios das regras gerais (3, 5 e 6 vieram antes).
ETAPA_7 = {
    "regras-gerais.md": {1, 2, 4, 7, 8},
}
# Etapa 8: fora da especificação. Os critérios estão em PLANO.md, "Etapa 8 (proposta)", aprovados pelo
# usuário em 22/12/2026. Parte 1 (peças de prova): 1 a 3. Parte 2 (importar várias provas): 4 a 6.
ETAPA_8 = {
    "PLANO.md#etapa-8": {1, 2, 3, 4, 5, 6},
}
# Etapa 9: fora da especificação, pedida pelo usuário em 25/12/2026. Os critérios estão em PLANO.md, "Etapa 9".
# Parte 1 (revisão espaçada): 1 a 7. Parte 2 (raio-X da banca): 8 a 10.
ETAPA_9 = {
    "PLANO.md#etapa-9": set(range(1, 11)),
}
# Critério coberto em parte -> etapa em que fica completo. Nenhum depois da etapa 7.
EM_PARTE = {}


def marcas():
    """(arquivo, número) -> lista de testes, cada um com a etapa do que falta, se houver."""
    achados = {}
    for arquivo in Path(__file__).parent.glob("test_*.py"):
        for funcao in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
            if not isinstance(funcao, ast.FunctionDef):
                continue
            criterios, etapa = [], None
            for d in funcao.decorator_list:
                if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute):
                    if d.func.attr == "criterio":
                        criterios.append(tuple(ast.literal_eval(a) for a in d.args))
                    elif d.func.attr == "parcial":
                        etapa = next(ast.literal_eval(k.value) for k in d.keywords if k.arg == "etapa")
            for c in criterios:
                achados.setdefault(c, []).append((funcao.name, etapa))
    return achados


def _esperados(*etapas):
    return {(a, n) for etapa in etapas for a, numeros in etapa.items() for n in numeros}


def test_todos_os_criterios_das_etapas_feitas_tem_teste():
    esperados = _esperados(ETAPA_1, ETAPA_2, ETAPA_3, ETAPA_4, ETAPA_5, ETAPA_6, ETAPA_7, ETAPA_8, ETAPA_9)
    achados = marcas()
    assert esperados - achados.keys() == set(), "critérios sem teste"
    assert achados.keys() - esperados == set(), "critério marcado que não é das etapas feitas"
    assert len(_esperados(ETAPA_1)) == 31 and len(_esperados(ETAPA_2)) == 40 and len(_esperados(ETAPA_3)) == 4
    assert len(_esperados(ETAPA_4)) == 23 and len(_esperados(ETAPA_5)) == 37 and len(_esperados(ETAPA_6)) == 11
    assert len(_esperados(ETAPA_7)) == 5
    # Todos os critérios das regras gerais têm teste depois da etapa 7.
    assert {n for a, n in esperados if a == "regras-gerais.md"} == set(range(1, 9))


def test_os_cobertos_em_parte_dizem_o_que_falta():
    for criterio, testes in marcas().items():
        etapas = {etapa for _, etapa in testes if etapa}
        if criterio in EM_PARTE:
            assert etapas == {EM_PARTE[criterio]}, criterio
        else:
            assert not etapas, f"{criterio} está coberto por inteiro"
