"""Dá matéria a todas as questões que estão sem ela, e assunto às que só têm a matéria.

Pedido do usuário em 23/12/2026: "dê um jeito de classificar todas as questões". O programa aprende com as
já classificadas (aprendiz.py) e escolhe, para cada uma das outras, a matéria mais provável, olhando
também as questões vizinhas na prova. Junto fica a chance de a matéria estar certa (tabela `palpite`):
as de chance baixa aparecem em Classificar > Para conferir. Rodar de novo refaz só as que continuam
incertas e as novas; o que o usuário classificou ou conferiu não muda.
"""

import json
import math
import multiprocessing
import os
import queue
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
from collections import Counter, defaultdict
from pathlib import Path

from programa.regras.aprendiz import Aprendiz, pistas, vocabulario
from programa.regras.banco import em_lotes, gravacao

CONFERIR = 0.7  # abaixo desta chance, a questão vai para a lista das que faltam conferir
ENSINA = 0.9  # palpite com chance menor que esta não serve de exemplo
ASSUNTO = 0.5  # abaixo desta chance, a questão fica só com a matéria
MINIMO_DE_EXEMPLOS = 200  # menos classificadas que isto não ensinam nada

# O peso das vizinhas, medido escondendo a matéria de questões já classificadas: a chance pelo texto vezes
# a parte das vizinhas que são daquela matéria. A vizinha pesa menos quanto mais longe está.
JANELA = 12
DISTANCIA = 3
MESMO_TEXTO = 10
OUTRA_PARTE = 0.05
FOLGA = 0.05
FORCA_NO_ASSUNTO = 0.4
VOLTAS = 3  # as vizinhas sem matéria também contam, com a chance da volta anterior
POR_VEZ = 4000


def _calado(parte, mensagem=""):
    pass


def _materias(con):
    """{nó: a matéria dele, ou None se ele é a matéria}. Os níveis do meio da árvore contam como assuntos."""
    pai = dict(con.execute("SELECT id, pai FROM no").fetchall())

    def raiz(no):
        while pai[no] is not None:
            no = pai[no]
        return no

    return {no: raiz(no) if acima is not None else None for no, acima in pai.items()}


def _abrir(caminho):
    con = sqlite3.connect(f"file:{caminho}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _pistas_da_faixa(argumentos):
    caminho, de, ate = argumentos
    con = _abrir(caminho)
    try:
        alternativas = defaultdict(list)
        for r in con.execute("SELECT questao, texto FROM alternativa WHERE questao BETWEEN ? AND ? ORDER BY questao, letra", (de, ate)):
            alternativas[r["questao"]].append(r["texto"] or "")
        consulta = """SELECT q.codigo, q.enunciado, q.tipo, COALESCE(t.conteudo, '') AS texto, COALESCE(p.cargo, '') AS cargo,
                             COALESCE(pa.nome, '') AS secao
                      FROM questao q LEFT JOIN texto_associado t ON t.id = q.texto LEFT JOIN prova p ON p.id = q.prova_ref
                           LEFT JOIN questao_prova qp ON qp.prova = q.prova_ref AND qp.questao = q.codigo
                           LEFT JOIN parte pa ON pa.id = qp.parte
                      WHERE q.codigo BETWEEN ? AND ?"""
        return [(r["codigo"], pistas(r["enunciado"], alternativas.get(r["codigo"], ()), r["texto"], r["secao"], r["cargo"], r["tipo"]))
                for r in con.execute(consulta, (de, ate))]  # fmt: skip
    finally:
        con.close()


_modelo = None  # o Aprendiz, para os processos que calculam as chances


def _chances(argumentos):
    codigo, ids, materia = argumentos
    da_materia = {} if materia else {c: p for c, p in _modelo.chances(ids).items() if p > 1e-5}
    if materia:
        return codigo, da_materia, {materia: _modelo.chances(ids, materia)}
    # Os assuntos das matérias com alguma chance: a escolha só sai depois de olhar as vizinhas.
    melhores = sorted(da_materia, key=da_materia.get, reverse=True)[:6]
    return codigo, da_materia, {m: _modelo.chances(ids, m) for m in melhores}


def _soma_das_vizinhas(k, lista, valor):
    """{classe: peso} das questões em volta da de posição `k`. `valor(linha)`: {classe: chance} ou None."""
    aqui, soma, total = lista[k], Counter(), 0.0
    for j in range(max(0, k - JANELA), min(len(lista), k + JANELA + 1)):
        dela = valor(lista[j]) if j != k else None
        if not dela:
            continue
        peso = math.exp(-abs(j - k) / DISTANCIA)
        if aqui["texto"] is not None and lista[j]["texto"] == aqui["texto"]:
            peso *= MESMO_TEXTO
        if lista[j]["parte"] != aqui["parte"]:
            peso *= OUTRA_PARTE
        total += peso
        for c, p in dela.items():
            soma[c] += peso * p
    return soma, total


def _com_as_vizinhas(chances, soma, total, forca=1.0):
    if not total or not chances:
        return chances
    novas = {c: p * (soma[c] / total + FOLGA) ** forca for c, p in chances.items()}
    junto = sum(novas.values())
    return {c: p / junto for c, p in novas.items()}


def calcular(caminho, avisar=_calado, processos=None):
    """[(questão, nó, chance da matéria, chance do assunto ou None)] para as que estão sem matéria, só com a
    matéria, ou com um palpite incerto que ninguém conferiu. Só lê o banco."""
    global _modelo
    processos = processos or max(1, multiprocessing.cpu_count() - 1)
    con = _abrir(caminho)
    try:
        pais = _materias(con)
        incertas = {r[0] for r in con.execute(
            "SELECT p.questao FROM palpite p JOIN questao q ON q.codigo = p.questao WHERE q.no = p.no AND p.conferido = 0 AND p.chance < ?", (ENSINA,))}  # fmt: skip
        linhas = [dict(r) for r in con.execute(
            """SELECT q.codigo, q.no, q.prova_ref AS prova, q.texto, q.oculta, qp.parte
               FROM questao q LEFT JOIN questao_prova qp ON qp.prova = q.prova_ref AND qp.questao = q.codigo
               ORDER BY q.prova_ref, q.ordem_ref, q.codigo""")]  # fmt: skip
    finally:
        con.close()
    for l in linhas:
        if l["codigo"] in incertas:
            l["no"] = None
    materia_de = {n: p or n for n, p in pais.items()}
    com_filhos = {p for p in pais.values() if p}
    sem_materia = [l for l in linhas if l["no"] is None]
    so_materia = [l for l in linhas if l["no"] in com_filhos]
    conhecidas = [l for l in linhas if l["no"] is not None and not l["oculta"]]
    if not (sem_materia or so_materia) or len(conhecidas) < MINIMO_DE_EXEMPLOS:
        return []

    contexto = multiprocessing.get_context("fork")
    ultimo = max(l["codigo"] for l in linhas)
    faixas = [(str(caminho), a, a + POR_VEZ - 1) for a in range(1, ultimo + 1, POR_VEZ)]
    conjuntos = {}
    with contexto.Pool(processos) as grupo:
        for n, parte in enumerate(grupo.imap_unordered(_pistas_da_faixa, faixas), 1):
            conjuntos.update(parte)
            avisar(0.2 * n / len(faixas), "Lendo as questões")
    avisar(0.2, "Separando as palavras que ensinam")
    modelo = Aprendiz(pais, vocabulario(conjuntos.values()))
    for codigo in conjuntos:
        conjuntos[codigo] = modelo.ids(conjuntos[codigo])
    avisar(0.25, f"Aprendendo com {len(conhecidas)} questões já classificadas")
    modelo.aprender([(conjuntos[l["codigo"]], l["no"]) for l in conhecidas], processos)

    avisar(0.8, "Escolhendo a matéria das outras")
    _modelo = modelo
    trabalhos = [(l["codigo"], conjuntos[l["codigo"]], None) for l in sem_materia]
    trabalhos += [(l["codigo"], conjuntos[l["codigo"]], l["no"]) for l in so_materia]
    del conjuntos
    da_materia, do_assunto = {}, {}
    with contexto.Pool(processos) as grupo:
        for codigo, materias, assuntos in grupo.imap_unordered(_chances, trabalhos, chunksize=100):
            da_materia[codigo], do_assunto[codigo] = materias, assuntos
    _modelo = None
    avisar(0.95, "Olhando as vizinhas na prova")
    return _escolher(linhas, materia_de, da_materia, do_assunto)


def _escolher(linhas, materia_de, da_materia, do_assunto):
    por_prova = defaultdict(list)
    for l in linhas:
        por_prova[l["prova"]].append(l)
    saida = []
    for prova, lista in por_prova.items():
        if not any(l["codigo"] in do_assunto for l in lista):
            continue
        if not prova:  # questões próprias não têm vizinhas
            for l in lista:
                if l["codigo"] in do_assunto:
                    saida += _escolher([{**l, "prova": -1}], materia_de, da_materia, do_assunto)
            continue
        atuais = {l["codigo"]: da_materia[l["codigo"]] for l in lista if l["no"] is None}
        for _ in range(VOLTAS):
            def valor(l):
                return atuais[l["codigo"]] if l["no"] is None else {materia_de[l["no"]]: 1.0}

            atuais = {l["codigo"]: _com_as_vizinhas(da_materia[l["codigo"]], *_soma_das_vizinhas(k, lista, valor))
                      for k, l in enumerate(lista) if l["no"] is None}  # fmt: skip
        for k, l in enumerate(lista):
            codigo = l["codigo"]
            if codigo not in do_assunto:
                continue
            if l["no"] is None:
                materia = max(atuais[codigo], key=atuais[codigo].get)
                chance = atuais[codigo][materia]
            else:
                materia, chance = l["no"], None

            def mesmo(v):
                return {v["no"]: 1.0} if v["no"] is not None and v["no"] != materia and materia_de[v["no"]] == materia else None

            assuntos = _com_as_vizinhas(do_assunto[codigo].get(materia, {}), *_soma_das_vizinhas(k, lista, mesmo), FORCA_NO_ASSUNTO)
            assunto = max(assuntos, key=assuntos.get) if assuntos else None
            if assunto is not None and assuntos[assunto] >= ASSUNTO:
                saida.append((codigo, assunto, chance, assuntos[assunto]))
            elif chance is not None:
                saida.append((codigo, materia, chance, None))
    return saida


def em_outro_processo(pasta, avisar=_calado):
    """O mesmo que calcular(), num processo à parte: a conta usa todos os núcleos e não pode prender o
    programa. Cancelar encerra o processo, e nada muda."""
    with tempfile.TemporaryDirectory() as provisorio:
        arquivo = Path(provisorio) / "palpites.json"
        comando = [sys.executable, "-m", "programa.classificar_todas", "--dados", str(pasta), "--calcular", str(arquivo)]
        processo = subprocess.Popen(comando, stdout=subprocess.PIPE, text=True, cwd=Path(__file__).parents[2], start_new_session=True)
        ultimo = (0.0, "Começando")
        linhas = queue.Queue()
        threading.Thread(target=lambda: [linhas.put(l) for l in processo.stdout], daemon=True).start()
        try:
            while processo.poll() is None:
                try:
                    ultimo = tuple(json.loads(linhas.get(timeout=0.5)))
                except queue.Empty:
                    pass
                avisar(*ultimo)
        except BaseException:
            os.killpg(processo.pid, signal.SIGKILL)
            processo.wait()
            raise
        if processo.returncode:
            raise RuntimeError(f"A conta parou com o código {processo.returncode}.")
        return json.loads(arquivo.read_text(encoding="utf8"))


def aplicar(con, palpites):
    """Grava os palpites, todos ou nenhum. A questão classificada pelo usuário enquanto o programa calculava
    fica como ele deixou. Devolve quantas mudaram."""
    resumo = {"materia": 0, "assunto": 0, "conferir": 0}
    with gravacao(con):
        pais = _materias(con)
        for lote in em_lotes(palpites):
            de = {r["codigo"]: r["no"] for r in con.execute(
                f"SELECT codigo, no FROM questao WHERE codigo IN ({','.join('?' * len(lote))})", [p[0] for p in lote])}  # fmt: skip
            incertas = {r["questao"]: r["no"] for r in con.execute(
                f"SELECT questao, no FROM palpite WHERE conferido = 0 AND chance < {ENSINA} AND questao IN ({','.join('?' * len(lote))})", [p[0] for p in lote])}  # fmt: skip
            for codigo, no, chance, do_assunto in lote:
                if codigo not in de or no not in pais:
                    continue
                antes = de[codigo]
                if chance is None:
                    if antes != pais[no]:  # já não está só com aquela matéria
                        continue
                    resumo["assunto"] += 1
                    con.execute("UPDATE palpite SET no = ?, assunto = ? WHERE questao = ? AND no = ?", (no, do_assunto, codigo, antes))
                else:
                    if antes is not None and incertas.get(codigo) != antes:
                        continue
                    resumo["materia"] += 1
                    resumo["conferir"] += chance < CONFERIR
                    con.execute("INSERT OR REPLACE INTO palpite (questao, no, chance, assunto) VALUES (?, ?, ?, ?)", (codigo, no, chance, do_assunto))
                con.execute("UPDATE questao SET no = ? WHERE codigo = ?", (no, codigo))
    return resumo
