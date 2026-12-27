"""Matéria sugerida para a questão sem matéria (pedido do usuário em 22/12/2026). Só questões inventadas."""

from programa.regras import arvore, classificacao, sugestao
from testes import fabrica
from testes.conftest import abrir_tela
from testes.test_arvore import COLAGEM, achar

from playwright.sync_api import expect

DIREITO = ["anulação", "revogação", "vício", "competência", "autotutela", "convalidação", "nulidade", "discricionário",
           "finalidade", "motivação", "legalidade", "sanatória"]
NUVENS = ["cirros", "cúmulos", "estratos", "altitude", "condensação", "nimbos", "granizo", "orvalho", "neblina",
          "umidade", "atmosfera", "trovoada"]


def tema(palavras, n, parte=""):
    escolhidas = [palavras[(n + k) % len(palavras)] for k in range(6)]
    return fabrica.questao(
        n, enunciado=f"Sobre {', '.join(escolhidas)}, assinale a alternativa correta.", parte=parte,
        alternativas=[{"texto": f"{palavras[(n + k) % len(palavras)]} inventada"} for k in range(6, 11)],
    )


def montar(con):
    arvore.colar(con, COLAGEM)
    anulacao, altas = achar(con, "Anulação"), achar(con, "Nuvens altas")
    fabrica.prova(con, lista=[tema(DIREITO, n) for n in range(1, 11)], no=anulacao, cargo="Cargo A")
    fabrica.prova(con, lista=[tema(NUVENS, n) for n in range(1, 11)], no=altas, cargo="Cargo B")
    # Sem matéria: uma de direito, uma de nuvens, e uma sem palavra conhecida, numa parte que nomeia a matéria.
    _, sem = fabrica.prova(con, lista=[
        tema(DIREITO, 3), tema(NUVENS, 7),
        fabrica.questao(3, enunciado="Qual destas opções completa a frase?", parte="Matemática das Nuvens",
                        alternativas=[{"texto": t} for t in ("um", "dois", "três", "quatro", "cinco")]),
    ], cargo="Cargo C")
    return anulacao, altas, sem


def test_sugere_pela_materia_das_parecidas(con):
    anulacao, altas, (direito, nuvens, pela_parte) = montar(con)
    achadas = sugestao.sugerir(con, [direito, nuvens, pela_parte])
    assert achadas[direito]["no"] == anulacao and achadas[direito]["segura"]
    assert achadas[nuvens]["no"] == altas and achadas[nuvens]["segura"]
    assert achadas[pela_parte]["materia"] == achar(con, "Matemática das Nuvens")


def test_a_fila_traz_a_sugestao_sem_gravar(con):
    montar(con)
    fila = classificacao.fila(con, "sem_materia", limite=10, sugestoes=True)
    assert all("sugestao" in q for q in fila["questoes"])
    assert con.execute("SELECT count(*) FROM questao WHERE no IS NULL").fetchone()[0] == 3  # só sugerir não grava


def test_aceitar_a_sugestao_na_tela(chrome, no_ar):
    with no_ar.banco() as con:
        anulacao, altas, (direito, nuvens, pela_parte) = montar(con)
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("classificar")
        bloco = tela.locator("[data-sugestao]")
        expect(bloco).to_contain_text("Anulação")
        expect(bloco).to_contain_text("confiança alta")
        bloco.get_by_role("button", name="Aceitar a sugestão").click()
        expect(tela.locator("#avisos")).to_contain_text("1 questão classificada")
        # Em lista: as de confiança alta saem de uma vez, cada uma para a sua matéria.
        tela.get_by_role("button", name="Em lista").click()
        seguras = tela.locator("[data-seguras]")
        expect(seguras).to_contain_text("2 questões mostradas têm sugestão de confiança alta.")
        seguras.get_by_role("button", name="Aceitar as 2 sugestões").click()
        expect(tela.locator("#avisos")).to_contain_text("2 questões classificadas pelas sugestões de confiança alta.")
    with no_ar.banco() as con:
        no = dict(con.execute("SELECT codigo, no FROM questao WHERE codigo IN (?, ?, ?)", (direito, nuvens, pela_parte)).fetchall())
        materia = achar(con, "Matemática das Nuvens")
    assert no == {direito: anulacao, nuvens: altas, pela_parte: materia}


def test_fila_toda_classifica_so_as_seguras_e_desfaz(con):
    anulacao, altas, (direito, nuvens, pela_parte) = montar(con)
    # Uma sem nada em que se apoiar continua na fila.
    _, (solta,) = fabrica.prova(con, lista=[fabrica.questao(1, enunciado="Xyzzy plugh frobozz quux?", alternativas=[])], cargo="Cargo D")
    feito = classificacao.aceitar_as_seguras(con)
    assert feito["olhadas"] == 4 and feito["classificadas"] == 3
    no = dict(con.execute("SELECT codigo, no FROM questao WHERE codigo IN (?, ?, ?, ?)", (direito, nuvens, pela_parte, solta)).fetchall())
    assert no[direito] == anulacao and no[nuvens] == altas and no[solta] is None
    for grupo in feito["desfazer"]:
        classificacao.desfazer(con, grupo["anteriores"], grupo["no"])
    assert con.execute("SELECT count(*) FROM questao WHERE no IS NULL").fetchone()[0] == 4


def test_fila_toda_na_tela(chrome, no_ar):
    with no_ar.banco() as con:
        montar(con)
    with abrir_tela(chrome, no_ar) as tela:
        tela.ir("classificar?modo=lista")
        tela.locator("[data-fila-toda]").get_by_role("button", name="Aceitar todas as de confiança alta").click()
        tela.get_by_role("dialog").get_by_role("button", name="Começar").click()
        aviso = tela.locator("#avisos")
        expect(aviso).to_contain_text("3 questões classificadas de 3 olhadas.", timeout=20000)
        expect(tela.get_by_role("heading", name="Tudo classificado")).to_be_visible()
        aviso.get_by_role("button", name="Desfazer").click()
        expect(aviso).to_contain_text("3 questões voltaram para a fila.")
    with no_ar.banco() as con:
        assert con.execute("SELECT count(*) FROM questao WHERE no IS NULL").fetchone()[0] == 3
