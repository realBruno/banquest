"""O documento com o que mudou no gabarito depois dos recursos. Tudo aqui é inventado."""

import pytest

from programa.regras import mudancas

SOLTO = """ALTERAÇÃO DE GABARITOS
Analista Judiciário – Área de Nuvens (C03)
Questão 60 tipo 1 A
Questão 60 tipo 2 B
Analista Judiciário – Especialidade Garoa (D04)
Questão 12 tipo 1
Questão 14 tipo 2"""


def test_cada_cargo_com_as_suas_mudancas():
    blocos = mudancas.ler(SOLTO)
    assert [b["codigos"] for b in blocos] == [["c03"], ["d04"]]
    assert blocos[0]["mudancas"] == [("1", 60, "A"), ("2", 60, "B")]
    assert blocos[1]["mudancas"] == [("1", 12, None), ("2", 14, None)]  # sem letra: dada a todos


@pytest.mark.parametrize(
    "linha, espera",
    [
        ("Questão 2 - Tipo 1 - A para C", [("1", 2, "C")]),
        ("Questão 43 - Tipo 1 - Alterar gabarito de A para B", [("1", 43, "B")]),
        ("TIPO 1 – QUESTÃO Nº 16 – CORRETA ALTERNATIVA: D", [("1", 16, "D")]),
        ("TIPO 1, 2 e 3 – QUESTÃO Nº 25", [("1", 25, None), ("2", 25, None), ("3", 25, None)]),
        ("45 Tipo 1 C para A", [("1", 45, "A")]),
        ("Tipo 1 47, 51 e 57", [("1", 47, None), ("1", 51, None), ("1", 57, None)]),
        ("Tipo 2 39 D", [("2", 39, "D")]),
    ],
)
def test_os_jeitos_de_escrever_a_mudanca(linha, espera):
    blocos = mudancas.ler(f"Alteração de gabarito Analista Judiciário – Área de Nuvens (C03) {linha}")
    assert [m for b in blocos for m in b["mudancas"]] == espera


def test_outro_documento_nao_tem_mudancas():
    assert mudancas.ler("Gabarito definitivo. Analista de Nuvens. 1 A 2 B 3 C") == []
    assert mudancas.ler("A questão 12 fala da atribuição do fiscal de garoa.") == []


def test_mudancas_da_prova_pelo_codigo_ou_pelo_cargo():
    blocos = mudancas.ler(SOLTO)
    assert mudancas.da_prova(blocos, ["c03"], [], "2") == {60: "B"}
    assert mudancas.da_prova(blocos, ["d04"], ["Analista Judiciário – Área de Nuvens"], "1") == {12: None}  # o código vale mais
    assert mudancas.da_prova(blocos, ["z99"], [], "1") == {}
    sem_codigo = mudancas.ler("Alteração de gabarito Analista Judiciário – Especialidade Garoa Questão 5 tipo 1 E")
    assert mudancas.da_prova(sem_codigo, [], ["Analista Judiciário – Área Apoio Especializado – Especialidade Garoa"], "1") == {5: "E"}
    assert mudancas.da_prova(sem_codigo, [], ["Analista Judiciário – Especialidade Trovão"], "1") == {}


def test_mesmo_cargo_aceita_abreviatura():
    assert mudancas.mesmo_cargo("AN JUD - APOIO ESP - ESP METEOROLOGIA", "Analista Judiciário – Meteorologia")
    assert not mudancas.mesmo_cargo("Analista Judiciário – Meteorologia", "Analista Judiciário – Hidrologia")


def test_lembra_o_cargo_precisa_da_area():
    assert mudancas.lembra_o_cargo("AN DE CONT EXT - CONT EXT - ESP JURÍDICA", "Analista de Controle Externo - Jurídica")
    assert mudancas.lembra_o_cargo("ANALISTA JUDICIÁRIO - ÁREA ADMINISTRATIVA", "Analista Judiciário - Administrativo")
    assert not mudancas.lembra_o_cargo("ANALISTA JUDICIÁRIO - ÁREA ADMINISTRATIVA", "Analista Judiciário - Contabilidade")
    assert not mudancas.lembra_o_cargo("ANALISTA JUDICIÁRIO", "Analista Judiciário - Contabilidade")
