"""Mede o programa com 200 mil questões inventadas.

    .venv/bin/python -m testes.velocidade PASTA [quantas]

A PASTA não pode ser a dos dados reais. Os dados são criados na primeira vez e
reaproveitados depois. Este arquivo não faz parte da suíte, porque demora.
"""

import json
import random
import sys
import time
import urllib.request
from contextlib import closing
from pathlib import Path

from programa.regras import arvore, banco, classificacao, copia, importacao, provas, questoes, referencias, texto
from programa.regras.banco import gravacao
from programa.regras.tempo import carimbo
from programa.servidor import copias
from testes import fabrica
from testes.conftest import NoAr

PALAVRAS = (
    "nuvem bandeira cidade inventada praça torre relógio viagem estação trem rio ponte mapa farol ilha montanha"
    " considerando assinale correta afirmativa situação hipotética servidor município regulamento prazo recurso"
).split()
LIMITE_DA_TELA = 0.5  # segundos: acima disso, a tela precisa avisar que está esperando


def frase(sorteio, palavras):
    return " ".join(sorteio.choices(PALAVRAS, k=palavras)).capitalize() + "."


def criar(pasta, quantas):
    """Provas de 100 questões, árvore com cerca de 1.500 nós e 300 mil respostas."""
    sorteio = random.Random(7)
    momento = carimbo()
    with closing(banco.abrir(pasta)) as con:
        linhas = []
        for m in range(30):
            linhas.append(f"Matéria inventada {m}")
            for a in range(12):
                linhas.append(f"    Assunto {a} da matéria {m}")
                linhas += [f"        Tópico {t} do assunto {a}" for t in range(3)]
        arvore.colar(con, "\n".join(linhas))
        nos = [r[0] for r in con.execute("SELECT id FROM no")]
        with gravacao(con):
            for n in range(quantas // 100):
                provas.criar(con, fabrica.dados(
                    nome=f"Prova inventada {n}", orgao=f"Órgão {n % 300}", cargo=f"Cargo {n % 90}", ano=2000 + n % 26), "definitivo")
            con.executemany("INSERT INTO parte (prova, nome, ordem) VALUES (?, ?, ?)",
                            [(n // 2 + 1, ("Gerais", "Específicos")[n % 2], n % 2 + 1) for n in range(quantas // 100 * 2)])
            for inicio in range(0, quantas, 10000):
                q, a, l = [], [], []
                for i in range(inicio, min(inicio + 10000, quantas)):
                    codigo, prova, numero = i + 1, i // 100 + 1, i % 100 + 1
                    enunciado = f"Questão inventada {codigo}. " + frase(sorteio, 90)
                    opcoes = [frase(sorteio, 12) for _ in range(5)]
                    q.append((codigo, "multipla", "prova", enunciado, "ABCDE"[i % 5], sorteio.choice(nos) if i % 2 else None,
                              texto.impressao("multipla", enunciado, opcoes), momento, momento))
                    a += [(codigo, letra, o) for letra, o in zip("ABCDE", opcoes)]
                    l.append((prova, codigo, (prova - 1) * 2 + (1 if numero <= 50 else 2), numero, numero))
                con.executemany("INSERT INTO questao (codigo, tipo, origem, enunciado, resposta, no, impressao, criada_em, alterada_em)"
                                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", q)
                con.executemany("INSERT INTO alternativa VALUES (?, ?, ?)", a)
                con.executemany("INSERT INTO questao_prova (prova, questao, parte, numero, ordem) VALUES (?, ?, ?, ?, ?)", l)
            con.executemany(
                "INSERT INTO resposta (questao, alternativa, resultado, data, tempo, origem) VALUES (?, ?, ?, ?, ?, 'caderno')",
                ((sorteio.randint(1, quantas), "A", "certa" if i % 3 else "errada", momento, 60) for i in range(quantas * 3 // 2)),
            )
            referencias.refazer_tudo(con)
        con.execute("PRAGMA optimize")


def medir(nome, funcao, vezes=5, limite=None):
    tempos = []
    for _ in range(vezes):
        inicio = time.perf_counter()
        saida = funcao()
        tempos.append(time.perf_counter() - inicio)
    pior = max(tempos)
    aviso = "" if limite is None or pior <= limite else "   ACIMA DO LIMITE"
    print(f"{nome:58} {sorted(tempos)[len(tempos) // 2]:8.3f} s   pior {pior:7.3f} s{aviso}", flush=True)
    return saida


def esperar(no_ar, tarefa, enquanto=None):
    """Espera o trabalho. `enquanto` é o que o usuário faria ao mesmo tempo; mostra a pior espera dele."""
    esperas = []
    while (t := no_ar.programa.tarefas.ver(tarefa))["situacao"] == "andando":
        if enquanto:
            inicio = time.perf_counter()
            enquanto()
            esperas.append(time.perf_counter() - inicio)
        time.sleep(0.05)
    if esperas:
        print(f"{'':6}(a próxima questão da fila, enquanto isso: em geral {sorted(esperas)[len(esperas) // 2]:.3f} s, no pior caso {max(esperas):.3f} s)")
    if t["situacao"] != "pronta":
        raise RuntimeError(t["erro"])
    return t["resultado"]


def main():
    pasta, quantas = Path(sys.argv[1]).resolve(), int(sys.argv[2]) if len(sys.argv) > 2 else 200_000
    if pasta == banco.pasta_padrao().resolve():
        sys.exit("Esta é a pasta dos dados reais. Escolha outra.")
    banco.preparar(pasta)
    with closing(banco.abrir(pasta)) as con:
        pronto = con.execute("SELECT count(*) FROM questao").fetchone()[0]
    if not pronto:
        medir("(preparo) criar os dados inventados", lambda: criar(pasta, quantas), 1)
    print(f"\nDados: {(pasta / banco.NOME_DO_BANCO).stat().st_size / 1e6:.0f} MB\n")

    no_ar = NoAr(pasta)
    con = banco.abrir(pasta)

    def pedir(caminho, corpo=None, metodo=None):
        pedido = urllib.request.Request(no_ar.endereco.rstrip("/") + caminho, method=metodo or ("POST" if corpo else "GET"),
                                        data=json.dumps(corpo).encode() if corpo else None, headers={"X-Programa": "1"})
        with urllib.request.urlopen(pedido) as resposta:
            return json.loads(resposta.read())

    tela = LIMITE_DA_TELA
    medir("Totais do menu e do início", lambda: pedir("/api/estado"), limite=tela)
    nos = medir("Abrir a árvore, com os totais", lambda: pedir("/api/arvore"), limite=tela)["nos"]
    medir("Página de uma matéria", lambda: pedir(f"/api/arvore/{nos[0]['id']}"), limite=tela)
    medir("Impacto de excluir uma matéria", lambda: pedir(f"/api/arvore/{nos[0]['id']}/impacto"), limite=tela)
    medir("Lista de provas", lambda: pedir("/api/provas"), limite=tela)
    medir("Buscar uma prova", lambda: pedir("/api/provas?busca=orgao%20250%20cargo"), limite=tela)
    medir("Página de uma prova", lambda: pedir("/api/provas/1000"), limite=tela)
    medir("Fila: próxima questão", lambda: pedir("/api/fila?completas=1"), limite=tela)
    meio = classificacao.fila(con, prova=quantas // 200)["questoes"][0]["lugar"]
    medir("Fila: próxima, a partir do meio", lambda: pedir(f"/api/fila?completas=1&depois={meio}"), limite=tela)
    medir("Fila: 50 na lista", lambda: pedir("/api/fila?limite=50"), limite=tela)
    medir("Fila: só com matéria, 50 na lista", lambda: pedir("/api/fila?limite=50&recorte=so_materia"), limite=tela)
    medir("Fila: só uma prova", lambda: pedir("/api/fila?limite=50&prova=1000"), limite=tela)

    vez = iter(classificacao.fila(con, limite=100)["questoes"])
    medir("Classificar uma questão", lambda: pedir("/api/classificacao", {"questoes": [next(vez)["codigo"]], "no": nos[5]["id"]}), 20, limite=tela)
    lote = [q["codigo"] for q in classificacao.fila(con, limite=100)["questoes"]]
    medir("Classificar 100 de uma vez", lambda: pedir("/api/classificacao", {"questoes": lote, "no": nos[6]["id"]}), 3, limite=tela)

    materias = [n for n in nos if n["pai"] is None]

    def ida_e_volta(acao, corpo):
        def rodar():
            pedir(f"/api/arvore/{materias[0]['id']}/{acao}", {**corpo, "sessao": "m"})
            pedir("/api/arvore/desfazer", {"sessao": "m"})
        return rodar

    medir("Mover uma matéria e desfazer", ida_e_volta("mover", {"destino": materias[1]["id"]}), 3, limite=2 * tela)
    medir("Unir duas matérias e desfazer", ida_e_volta("unir", {"destino": materias[1]["id"]}), 3)
    medir("Excluir uma matéria e desfazer", ida_e_volta("excluir", {}), 3)

    iguais = [questoes.carregar(con, c) for c in range(1, 101)]
    rascunho = importacao.criar(con, "digitacao", fabrica.dados(nome="Prova que repete cem"))
    with gravacao(con):
        for n, q in enumerate(iguais, 1):
            item = importacao.incluir(con, rascunho, n)["questoes"][-1]["id"]
            importacao.guardar_questao(con, rascunho, item, {**q, "numero": n, "parte": "", "texto": None}, None, None)
    resumo = medir("Resumo da importação, procurando 100 repetidas", lambda: importacao.resumo(con, rascunho), 3, limite=tela)
    print(f"{'':6}(achou {len(resumo['repetidas'])} repetidas)")
    importacao.descartar(con, rascunho)
    medir("Excluir uma prova e restaurar", lambda: (provas.excluir(con, 7), provas.restaurar(con, 7)), 3, limite=2 * tela)
    con.close()

    destino = pasta.parent / f"{pasta.name}-copias"
    destino.mkdir(exist_ok=True)
    pedir("/api/copia", {"pasta": str(destino), "guardar": 1}, "PUT")
    print()
    estudar = lambda: pedir("/api/fila?completas=1")  # noqa: E731
    feita = medir("Cópia de segurança, com a conferência", lambda: esperar(no_ar, copias.copiar(no_ar.programa), estudar), 1)
    print(f"{'':6}(arquivo de {feita['tamanho'] / 1e6:.0f} MB)")
    medir("Lista das cópias", lambda: pedir("/api/copia/lista"), limite=tela)
    pronta = medir("Conferir e comparar antes de restaurar", lambda: esperar(no_ar, copias.preparar(no_ar.programa, feita["arquivo"])), 1)
    codigo = no_ar.programa.restauracao["id"]
    medir("Restaurar, com a cópia do estado atual", lambda: esperar(no_ar, copias.restaurar(no_ar.programa, codigo, copia.PALAVRA_RESTAURAR, pronta["perdas"])), 1)
    medir("Exportar para planilha", lambda: esperar(no_ar, copias.exportar(no_ar.programa, True, True), estudar), 1)
    print(f"{'':6}(arquivo de {no_ar.programa.exportacao[0].stat().st_size / 1e6:.0f} MB)")
    medir("Abrir o programa (preparar e limpar sobras)", lambda: abrir_e_arrumar(pasta), 1)
    no_ar.desligar()


def abrir_e_arrumar(pasta):
    from programa.__main__ import arrumar_casa
    from programa.servidor.aplicacao import Programa

    arrumar_casa(Programa(pasta))


if __name__ == "__main__":
    main()
