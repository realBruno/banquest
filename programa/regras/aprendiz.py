"""O classificador que dá matéria e assunto a todas as questões, inclusive às difíceis.

O outro (classificador.py) é rápido e serve para sugerir na hora; ele olha só as palavras da questão e
deixa a dúvida para a fila. Este demora alguns minutos para aprender e usa tudo o que a prova conta: o
enunciado e as alternativas, o comando ou texto de apoio ("Acerca do poder de polícia, julgue…"), o
título da seção, o cargo, e as questões vizinhas na mesma prova.

É uma regressão logística por descida de gradiente, só com Python. Os pesos ficam em memória dividida
entre os processos, que aprendem ao mesmo tempo sem se esperar.
"""

import math
import multiprocessing
import random
import re
import zlib
from array import array
from collections import Counter, defaultdict
from operator import itemgetter

from programa.regras.classificador import VAZIAS
from programa.regras.texto import chave, sem_marcas

VOCABULARIO = 1 << 18  # quantas pistas diferentes entram; as raras não ensinam nada
MINIMO_DE_VEZES = 3  # em quantas questões a pista precisa aparecer
VOLTAS = 3  # quantas vezes passa por todas as questões
PASSO = 1.5
TEXTO_CURTO = 450  # até este tamanho, o texto associado é um comando, e vale como o enunciado
_FIGURA = re.compile(r"\[figura \d+\]")
_PALAVRA = re.compile(r"[a-z0-9][a-z0-9]+")


def _palavras(texto):
    limpo = _FIGURA.sub(" ", sem_marcas(texto or ""))
    limpo = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", chave(limpo))  # "Lei 8.112" -> "lei 8112"
    return [p for p in _PALAVRA.findall(limpo) if p not in VAZIAS]


def pistas(enunciado, alternativas=(), texto="", secao="", cargo="", tipo=""):
    """As pistas da questão, cada uma virada num número."""
    do_enunciado = _palavras(enunciado)
    texto = texto or ""
    comando = _palavras(texto) if len(texto) <= TEXTO_CURTO else []
    saida = {"p " + p for p in do_enunciado}
    saida |= {"p " + p for a in alternativas for p in _palavras(a)}
    saida |= {"p " + p for p in comando} | {"c " + p for p in comando}
    for lista in (do_enunciado, comando):
        saida |= {f"d {a} {b}" for a, b in zip(lista, lista[1:])}
    if texto and not comando:
        saida |= {"t " + p for p in _palavras(texto[:500] + " " + texto[-250:])}
        saida.add("texto longo")
    da_secao = _palavras(secao)
    if da_secao:
        saida |= {"s " + p for p in da_secao}
        saida.add("s " + " ".join(da_secao))
    saida |= {"k " + p for p in _palavras(cargo)}
    junto = f"{enunciado} {' '.join(alternativas)}"
    saida |= {"sinal " + s for s in ("R$", "%", "=", "°", "...", "{") if s in junto}
    saida.add("tipo " + (tipo or ""))
    return array("I", {zlib.crc32(p.encode()) for p in saida})


def vocabulario(conjuntos):
    """{pista: posição}, das mais comuns para as mais raras. Com as comuns juntas no começo da tabela, a
    conta fica quase toda na memória rápida do processador."""
    vezes = Counter()
    for c in conjuntos:
        vezes.update(c)
    comuns = [p for p, n in vezes.most_common(VOCABULARIO) if n >= MINIMO_DE_VEZES]
    return {p: k for k, p in enumerate(comuns)}


def _probabilidades(notas):
    maior = max(notas)
    pesos = [math.exp(n - maior) for n in notas]
    soma = sum(pesos)
    return [p / soma for p in pesos]


class Aprendiz:
    def __init__(self, pais, posicoes):
        """`pais`: {nó: pai ou None}. As classes são as matérias e, dentro de cada uma, os assuntos.
        `posicoes`: o vocabulario()."""
        self.pais, self.posicoes, self.campos = dict(pais), posicoes, max(1, len(posicoes))
        self.materias = sorted(n for n, p in pais.items() if p is None)
        self.assuntos = defaultdict(list)
        for n, p in sorted(pais.items()):
            if p is not None:
                self.assuntos[p].append(n)
        self.lugar = {n: k for k, n in enumerate(self.materias + [n for lista in self.assuntos.values() for n in lista])}
        self._bruto = multiprocessing.RawArray("f", self.campos * max(1, len(self.lugar)))
        self._abrir()

    def _abrir(self):
        tudo = memoryview(self._bruto).cast("B").cast("f")
        self.pesos = {n: tudo[k * self.campos : (k + 1) * self.campos] for n, k in self.lugar.items()}

    def ids(self, conjunto):
        """As posições das pistas que o vocabulário conhece."""
        posicoes = self.posicoes
        return array("I", sorted([posicoes[p] for p in conjunto if p in posicoes]))

    def _notas(self, colhe, valor, classes):
        pesos = self.pesos
        return [valor * sum(colhe(pesos[c])) for c in classes]

    def _acertar(self, ids, colhe, valor, classes, certa, passo):
        chances = _probabilidades(self._notas(colhe, valor, classes))
        for c, p in zip(classes, chances):
            erro = (1.0 if c == certa else 0.0) - p
            if -0.002 < erro < 0.002:
                continue
            ajuste, peso = passo * erro * valor, self.pesos[c]
            for i in ids:
                peso[i] += ajuste

    def _parte(self, exemplos, semente):
        self._abrir()
        ordem, sorteio = list(range(len(exemplos))), random.Random(semente)
        feitos, total = 0, len(exemplos) * VOLTAS
        for _ in range(VOLTAS):
            sorteio.shuffle(ordem)
            for k in ordem:
                ids, no = exemplos[k]
                passo = PASSO * (1 - feitos / total) + 0.02
                feitos += 1
                if len(ids) < 2:
                    continue
                colhe, valor = itemgetter(*ids), 1 / math.sqrt(len(ids))
                pai = self.pais[no]
                self._acertar(ids, colhe, valor, self.materias, no if pai is None else pai, passo)
                if pai is not None and len(self.assuntos[pai]) > 1:
                    self._acertar(ids, colhe, valor, self.assuntos[pai], no, passo)

    def aprender(self, exemplos, processos=None):
        """`exemplos`: [(ids, nó)]."""
        processos = processos or max(1, multiprocessing.cpu_count() - 1)
        contexto = multiprocessing.get_context("fork")
        partes = [contexto.Process(target=self._parte, args=(exemplos[k::processos], k)) for k in range(processos)]
        for p in partes:
            p.start()
        for p in partes:
            p.join()
        if any(p.exitcode for p in partes):
            raise RuntimeError("Um dos processos que aprendiam parou no meio.")

    def chances(self, ids, materia=None):
        """{matéria: chance}; ou, dada a matéria, {assunto: chance} dentro dela."""
        classes = self.materias if materia is None else self.assuntos.get(materia, [])
        if not classes:
            return {}
        if len(ids) < 2:
            return {c: 1 / len(classes) for c in classes}
        return dict(zip(classes, _probabilidades(self._notas(itemgetter(*ids), 1 / math.sqrt(len(ids)), classes))))
