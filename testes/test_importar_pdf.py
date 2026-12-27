"""Importação de PDF (etapa 3): critérios 1, 2, 3 e 6 de importar.md, só com PDFs inventados."""

import json
import threading
import time

import pymupdf
import pytest

from programa.regras import arquivos, importacao
from programa.regras.erros import Cancelada, ErroDeUso
from programa.servidor.tarefas import Tarefas
from testes import fabrica
from testes import pdf_inventado as inventado


def com_pdf(con, pasta, conteudo, versao="", nome="prova.pdf"):
    imp = importacao.criar(con, "pdf", fabrica.dados())
    importacao.escolher_arquivo(con, pasta, imp, "prova", conteudo, nome, versao)
    return imp


def lido(con, pasta, conteudo):
    imp = com_pdf(con, pasta, conteudo)
    resumo = importacao.ler_pdf(con, pasta, imp)
    return imp, resumo, importacao.abrir(con, imp)


def conteudo_das(questoes, textos):
    por_id = {t["id"]: t["conteudo"] for t in textos}
    return [(q["numero"], q["parte"], q["enunciado"], [a["texto"] for a in q["alternativas"]], por_id.get(q["texto"]))
            for q in questoes]  # fmt: skip


@pytest.mark.criterio("importar.md", 1)
def test_uma_coluna_lista_as_40_em_ordem(con, pasta):
    imp, resumo, aberta = lido(con, pasta, inventado.prova(colunas=1))
    assert [q["numero"] for q in aberta["questoes"]] == list(range(1, 41))
    assert (resumo["total"], resumo["faltando"], resumo["paginas"]) == (40, [], 8)
    assert resumo["prontas"] + resumo["com_duvida"] + resumo["incompletas"] == 40
    assert aberta["caminho"] == "pdf" and aberta["lida"]
    q7 = aberta["questoes"][6]
    assert q7["enunciado"] == inventado.enunciado(7) and [a["texto"] for a in q7["alternativas"]] == inventado.alternativas(7)
    assert q7["origem"] and {"pagina", "x0", "y0", "x1", "y1"} <= q7["origem"][0].keys()


@pytest.mark.criterio("importar.md", 2)
def test_duas_colunas_dao_a_mesma_ordem_e_os_mesmos_textos(con, pasta):
    _, _, uma = lido(con, pasta, inventado.prova(colunas=1))
    _, _, duas = lido(con, pasta, inventado.prova(colunas=2))
    assert len(duas["questoes"]) == 40
    assert conteudo_das(duas["questoes"], duas["textos"]) == conteudo_das(uma["questoes"], uma["textos"])
    # Na prova de duas colunas, a questão da coluna da direita sabe que veio da direita.
    assert any(q["origem"][0]["x0"] > 290 for q in duas["questoes"])


@pytest.mark.criterio("importar.md", 3)
def test_texto_de_1_a_5_e_um_so_e_corrigir_muda_nas_cinco(con, pasta):
    imp, _, aberta = lido(con, pasta, inventado.prova(colunas=2))
    ids = {q["numero"]: q["texto"] for q in aberta["questoes"]}
    assert ids[1] is not None and {ids[n] for n in range(1, 6)} == {ids[1]} and ids[6] is None
    texto = next(t for t in aberta["textos"] if t["id"] == ids[1])
    assert "armário de madeira" in texto["conteudo"] and texto["origem"]
    importacao.guardar_texto(con, imp, ids[1], texto["conteudo"] + "\nCorrigido na conferência.", [])
    depois = importacao.abrir(con, imp)
    por_id = {t["id"]: t["conteudo"] for t in depois["textos"]}
    assert all(por_id[q["texto"]].endswith("Corrigido na conferência.") for q in depois["questoes"][:5])


@pytest.mark.criterio("importar.md", 6)
def test_pdf_so_de_imagem_avisa_antes_de_ler_e_segue_como_digitacao(con, pasta):
    conteudo = inventado.so_imagem(inventado.prova(quantas=8))
    imp = importacao.criar(con, "pdf", fabrica.dados())
    escolhido = importacao.escolher_arquivo(con, pasta, imp, "prova", conteudo, "escaneada.pdf")
    assert (escolhido["legivel"], escolhido["paginas"]) == (False, 3)  # o aviso vem antes de ler
    with pytest.raises(ErroDeUso) as erro:
        importacao.ler_pdf(con, pasta, imp)
    assert erro.value.codigo == "sem_texto" and "continuam" in erro.value.preservado
    importacao.para_digitacao(con, imp)
    aberta = importacao.abrir(con, imp)
    assert (aberta["caminho"], aberta["lida"]) == ("digitacao", True)
    assert aberta["arquivos"][0]["nome"] == "escaneada.pdf"  # a página continua ao lado
    assert importacao.pagina(con, pasta, imp, "prova", 1).startswith(b"\x89PNG")


def test_arquivo_danificado_ou_protegido_mostra_o_motivo_e_os_dados_continuam(con, pasta):
    imp = importacao.criar(con, "pdf", fabrica.dados(nome="Prova que continua"))
    with pytest.raises(ErroDeUso) as erro:
        importacao.escolher_arquivo(con, pasta, imp, "prova", b"%PDF-1.7 pedaco quebrado", "quebrado.pdf")
    assert erro.value.codigo == "pdf_danificado"
    documento = pymupdf.open(stream=inventado.prova(quantas=2), filetype="pdf")
    trancado = documento.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="segredo", owner_pw="dono")
    with pytest.raises(ErroDeUso) as erro:
        importacao.escolher_arquivo(con, pasta, imp, "prova", trancado, "trancado.pdf")
    assert erro.value.codigo == "pdf_protegido"
    aberta = importacao.abrir(con, imp)
    assert aberta["dados"]["nome"] == "Prova que continua" and aberta["arquivos"] == [] and not aberta["lida"]


def test_cancelar_no_meio_nao_grava_nada(con, pasta):
    imp = com_pdf(con, pasta, inventado.prova())
    vistas = []

    def andamento(parte, mensagem):
        vistas.append(mensagem)
        if len(vistas) == 3:
            raise Cancelada()

    with pytest.raises(Cancelada):
        importacao.ler_pdf(con, pasta, imp, andamento)
    assert vistas == ["Lendo a página 1 de 8", "Lendo a página 2 de 8", "Lendo a página 3 de 8"]
    aberta = importacao.abrir(con, imp)
    assert not aberta["lida"] and aberta["questoes"] == [] and aberta["textos"] == []
    importacao.ler_pdf(con, pasta, imp)  # e dá para ler de novo
    assert len(importacao.abrir(con, imp)["questoes"]) == 40


def test_trabalho_cancelado_termina_como_cancelado():
    tarefas = Tarefas(lambda texto: None)
    comecou = threading.Event()

    def trabalho(avisar):
        for pagina in range(1000):
            avisar(pagina / 1000, f"Página {pagina}")
            comecou.set()
            time.sleep(0.01)
        return "terminou"

    numero = tarefas.iniciar("leitura", trabalho)
    comecou.wait(2)
    assert tarefas.cancelar(numero)["situacao"] in ("andando", "cancelada")
    for _ in range(200):
        if tarefas.ver(numero)["situacao"] != "andando":
            break
        time.sleep(0.01)
    assert tarefas.ver(numero)["situacao"] == "cancelada" and tarefas.ver(numero)["resultado"] is None
    json.dumps(tarefas.ver(numero))  # a tela recebe o trabalho como está


def test_trecho_sem_dono_fica_com_duvida(con, pasta):
    _, resumo, aberta = lido(con, pasta, inventado.prova(quantas=10, trecho_solto=8))
    q8 = aberta["questoes"][7]
    assert aberta["situacoes"][q8["id"]]["situacao"] == "duvida"
    assert any("trecho sem dono" in m for m in aberta["situacoes"][q8["id"]]["motivos"])
    assert resumo["com_duvida"] >= 1
    importacao.guardar_questao(con, aberta["id"], q8["id"], None, confirmada=True)
    assert importacao.situacao(con, aberta["id"])["situacoes"][q8["id"]]["situacao"] == "pronta"


def test_juntar_e_dividir_levam_o_trecho_de_origem(con, pasta):
    imp, _, aberta = lido(con, pasta, inventado.prova(quantas=6))
    q2 = aberta["questoes"][1]
    dividida = importacao.dividir(con, imp, q2["id"], 3)  # a segunda começa na alternativa C
    segunda = next(q for q in dividida["questoes"] if q["id"] == dividida["nova"])
    assert segunda["origem"] == q2["origem"]
    junta = importacao.juntar(con, imp, segunda["id"])
    de_volta = next(q for q in junta["questoes"] if q["id"] == q2["id"])
    assert de_volta["origem"] == q2["origem"] + q2["origem"]


def test_gravar_guarda_os_pdfs_com_a_prova(con, pasta):
    imp = com_pdf(con, pasta, inventado.prova(quantas=5), versao="Tipo 1")
    respostas = {n: inventado.gabarito(n) for n in range(1, 6)}
    importacao.escolher_arquivo(con, pasta, imp, "gabarito", inventado.gabarito_pdf([("Tipo 1", respostas)]), "gabarito.pdf")
    # Enquanto é rascunho, os arquivos não são apagados ao abrir o programa.
    assert arquivos.limpar_sobras(pasta, con) == 0
    importacao.ler_pdf(con, pasta, imp)
    feita = importacao.gravar(con, imp)
    guardados = con.execute("SELECT papel, nome FROM prova_arquivo WHERE prova = ? ORDER BY papel", (feita["prova"],)).fetchall()
    assert [tuple(r) for r in guardados] == [("gabarito", "gabarito.pdf"), ("prova", "prova.pdf (Tipo 1)")]
    assert arquivos.limpar_sobras(pasta, con) == 0


@pytest.mark.criterio("importar.md", 4)
def test_gabarito_em_pdf_usa_so_a_versao_da_prova(con, pasta):
    imp, _, aberta = lido(con, pasta, inventado.prova())
    importacao.mudar_versao(con, imp, "prova", "Tipo 2")
    tipo1 = {n: "ABCDE"[n % 5] for n in range(1, 41)}
    tipo2 = {n: "EDCBA"[n % 5] for n in range(1, 41)}
    del tipo2[17]
    pdf = inventado.gabarito_pdf([("Tipo 1 - Branca", tipo1), ("Tipo 2 - Amarela", tipo2)])
    importacao.escolher_arquivo(con, pasta, imp, "gabarito", pdf, "gabarito.pdf")
    versoes = importacao.versoes_do_gabarito(con, pasta, imp)
    assert [v["nome"] for v in versoes["versoes"]] == ["Tipo 1 - Branca", "Tipo 2 - Amarela"]
    assert versoes["sugerida"] == 1 and versoes["arquivo"]["nome"] == "gabarito.pdf"
    comparacao = importacao.comparar_gabarito(con, imp, versoes["versoes"][1]["texto"])
    assert comparacao["faltam"] == [17] and comparacao["lidas"] == 39
    importacao.aplicar_gabarito(con, imp, versoes["versoes"][1]["texto"], "definitivo")
    por_numero = {q["numero"]: q["resposta"] for q in importacao.abrir(con, imp)["questoes"]}
    assert por_numero[1] == "D" and por_numero[17] is None


def test_gabarito_sem_respostas_legiveis_explica(con, pasta):
    imp = com_pdf(con, pasta, inventado.prova(quantas=4))
    importacao.escolher_arquivo(con, pasta, imp, "gabarito", inventado.prova(quantas=4), "nao-e-gabarito.pdf")
    with pytest.raises(ErroDeUso) as erro:
        importacao.versoes_do_gabarito(con, pasta, imp)
    assert erro.value.codigo == "gabarito_ilegivel"


def test_recorte_vira_imagem_guardada(con, pasta):
    imp = com_pdf(con, pasta, inventado.prova(quantas=4))
    imagem = importacao.recortar(con, pasta, imp, "prova", 2, [50, 80, 300, 200])
    assert arquivos.caminho(pasta, imagem["arquivo"]).read_bytes().startswith(b"\x89PNG")
    with pytest.raises(ErroDeUso):
        importacao.recortar(con, pasta, imp, "prova", 2, "não é retângulo")
    with pytest.raises(ErroDeUso):
        importacao.recortar(con, pasta, imp, "gabarito", 1, [0, 0, 100, 100])  # o gabarito não foi escolhido


def test_prova_ja_lida_nao_troca_de_arquivo(con, pasta):
    imp, _, _ = lido(con, pasta, inventado.prova(quantas=4))
    with pytest.raises(ErroDeUso):
        importacao.escolher_arquivo(con, pasta, imp, "prova", inventado.prova(quantas=5), "outra.pdf")
    with pytest.raises(ErroDeUso):
        importacao.ler_pdf(con, pasta, imp)
    with pytest.raises(ErroDeUso):
        importacao.para_digitacao(con, imp)


def test_figuras_da_prova_entram_no_campo(con, pasta):
    """A figura entre o enunciado e as alternativas vira [figura 1], com a imagem guardada."""
    _, _, aberta = lido(con, pasta, inventado.prova(quantas=4, figura_na=2))
    q2 = aberta["questoes"][1]
    assert len(aberta["questoes"]) == 4 and q2["enunciado"].endswith("[figura 1]") and len(q2["imagens"]) == 1
    assert arquivos.caminho(pasta, q2["imagens"][0]["arquivo"]).read_bytes().startswith(b"\x89PNG")
    assert [a["texto"] for a in q2["alternativas"]] == inventado.alternativas(2)


def test_versao_com_respostas_chega_com_gabarito_preliminar(con, pasta):
    imp, resumo, aberta = lido(con, pasta, inventado.prova(quantas=10, com_seta=True))
    assert [q["resposta"] for q in aberta["questoes"]] == [inventado.gabarito(n) for n in range(1, 11)]
    assert aberta["gabarito"] == "preliminar" and resumo["prontas"] == 10
    sem = lido(con, pasta, inventado.prova(quantas=10))[2]
    assert sem["gabarito"] == "sem" and all(q["resposta"] is None for q in sem["questoes"])
