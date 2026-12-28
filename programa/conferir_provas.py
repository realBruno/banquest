"""Confere, questão por questão, as provas já lidas de uma banca com o PDF de onde saíram. Nada muda nos dados do programa.

    .venv/bin/python -m programa.conferir_provas vunesp                    (as provas que o programa ainda não tem)
    .venv/bin/python -m programa.conferir_provas vunesp --pasta PASTA --dados PASTA
    .venv/bin/python -m programa.conferir_provas vunesp --amostra 40       (sorteia questões para ler ao lado do PDF)
    .venv/bin/python -m programa.conferir_provas vunesp --de-fora "MOTIVO" --so vunesp:abc1234 ...

Cada questão sai verde (entra), amarela (entra com a imagem da prova impressa) ou vermelha (fica na sala de espera). A que tem
fórmula, figura ou tabela que o PDF não deixa ler ganha aqui a imagem da prova impressa. O resultado fica em `<pasta>/<banca>/conferencia.json`, e a lista para ler em `<pasta>/<banca>/sala-de-espera.txt`; programa.trazer_provas só
traz o que passou. O que é conferido está em regras/conferencia.py.
"""

import argparse
import random
import time
from collections import Counter
from pathlib import Path

from programa import fontes
from programa.regras import banco, conferencia
from programa.trazer_provas import BANCAS

LIMITE = 0.02  # com mais vermelhas que isto, o lote para até o motivo ser consertado


def main():
    leitor = argparse.ArgumentParser(prog="programa.conferir_provas", description=__doc__.splitlines()[0])
    leitor.add_argument("banca", choices=BANCAS)
    leitor.add_argument("--pasta", help="onde estão as provas lidas")
    leitor.add_argument("--dados", help="pasta de dados; sem ela, os dados reais (só para ler)")
    leitor.add_argument("--processos", type=int, default=4, help="quantas provas conferir ao mesmo tempo")
    leitor.add_argument("--so", nargs="*", help="só estas provas (vunesp:abc1234)")
    leitor.add_argument("--so-olhar", action="store_true", help="não põe a imagem da prova impressa nas questões que ela conserta")
    leitor.add_argument("--amostra", type=int, default=0, help="quantas questões que passaram sortear para ler ao lado do PDF")
    leitor.add_argument("--de-fora", metavar="MOTIVO", help="não confere: deixa de fora do programa, com este motivo, as provas de --so")
    opcoes = leitor.parse_args()
    pasta = Path(opcoes.pasta) if opcoes.pasta else fontes.pasta_padrao()
    dados = (Path(opcoes.dados) if opcoes.dados else banco.pasta_padrao()) / "dados.sqlite"
    if opcoes.de_fora:
        if not opcoes.so:
            leitor.error("--de-fora pede as provas em --so")
        conferencia.deixar_de_fora(pasta, opcoes.banca, opcoes.so, opcoes.de_fora)
        print(f"{len(opcoes.so)} provas ficam de fora: {opcoes.de_fora}")
        return
    inicio = time.monotonic()
    achados = conferencia.conferir_banca(
        pasta, opcoes.banca, dados if dados.is_file() else None, opcoes.processos,
        lambda parte, m="": print(f"{int(parte * 100):3d}%  {m}", flush=True), opcoes.so and set(opcoes.so),
        arrumar=not opcoes.so_olhar,
    )
    espera = pasta / opcoes.banca / "sala-de-espera.txt"
    espera.write_text(em_texto(conferencia.guardada(pasta, opcoes.banca)), encoding="utf8")
    print(f"Pronto em {(time.monotonic() - inicio) / 60:.1f} minutos.")
    print(resumo(achados))
    print(f"  A lista, prova por prova, está em {espera}")
    if opcoes.amostra:
        print("Para ler ao lado do PDF:")
        for externa, numero in sortear(achados, opcoes.amostra):
            print(f"  {externa}#{numero}")


def resumo(achados):
    """As linhas do resumo de um lote."""
    entram = [a for a in achados.values() if not a["prova"]]
    vezes = sum((conferencia.cores(a) for a in entram), Counter())
    total, vermelhas = sum(vezes.values()), vezes[conferencia.VERMELHA]
    motivos = Counter(m[0] for a in entram for q in a["questoes"].values() for m in q["motivos"])
    linhas = [f"  {len(entram)} provas passam e {len(achados) - len(entram)} ficam na sala de espera inteiras",
              f"  Questões: {vezes[conferencia.VERDE]} verdes, {vezes[conferencia.AMARELA]} amarelas e {vermelhas} vermelhas"
              + (f" ({100 * vermelhas / total:.1f}%)" if total else "")]  # fmt: skip
    linhas += [f"    {vezes:5d}  {conferencia.TIPOS[tipo]}" for tipo, vezes in motivos.most_common()]
    if total and vermelhas > LIMITE * total:
        linhas.append(f"  PARE: mais de {LIMITE:.0%} das questões ficaram vermelhas. Conserte o motivo e leia o lote de novo.")
    return "\n".join(linhas)


def em_texto(achados):
    """A sala de espera: cada prova ou questão que não entra, com o motivo."""
    linhas = []
    for externa, achado in sorted((achados or {}).items()):
        if achado["prova"]:
            linhas += [f"{externa}: a prova inteira"] + [f"    {m}" for m in achado["prova"]]
            continue
        vermelhas = [(n, q["motivos"]) for n, q in achado["questoes"].items() if q["cor"] == conferencia.VERMELHA]
        if vermelhas:
            linhas += [externa] + [f"    questão {n}: " + "; ".join(conferencia.por_extenso(m) for m in motivos) for n, motivos in vermelhas]
    return "\n".join(linhas) + "\n"


def sortear(achados, quantas, semente=None):
    """[(externa, número)] de questões que passaram, de provas diferentes enquanto der."""
    sorteio = random.Random(semente)
    provas = [(e, [n for n, q in a["questoes"].items() if q["cor"] != conferencia.VERMELHA]) for e, a in achados.items() if not a["prova"]]
    saida = []
    while len(saida) < quantas and any(ns for _, ns in provas):
        sorteio.shuffle(provas)
        for externa, numeros in provas:
            if numeros and len(saida) < quantas:
                saida.append((externa, numeros.pop(sorteio.randrange(len(numeros)))))
    return saida


if __name__ == "__main__":
    main()
