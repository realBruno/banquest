"""Junta as questões repetidas: a mesma questão, com a mesma resposta, em provas diferentes. Rode com o programa fechado.

    .venv/bin/python -m programa.juntar_repetidas
    .venv/bin/python -m programa.juntar_repetidas --dados PASTA   (outra pasta de dados)

Ver programa/regras/repetidas.py.
"""

import argparse
import fcntl
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

from programa import fontes
from programa.regras import banco, repetidas
from programa.regras.texto import numero


def main():
    leitor = argparse.ArgumentParser(prog="programa.juntar_repetidas", description=__doc__.splitlines()[0])
    leitor.add_argument("--dados", help="pasta de dados; sem ela, os dados reais")
    leitor.add_argument("--fontes", help="onde fica o relatório")
    opcoes = leitor.parse_args()
    pasta = Path(opcoes.dados) if opcoes.dados else banco.pasta_padrao()
    origem = Path(opcoes.fontes) if opcoes.fontes else fontes.pasta_padrao()

    with open(pasta / "programa.trava", "a+", encoding="utf-8") as trava:
        try:
            fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("O programa está aberto. Desligue-o em Preferências, Desligar o programa, e tente de novo.")
        banco.preparar(pasta)
        inicio = time.monotonic()

        def avisar(parte, mensagem=""):
            print(f"\r{int(parte * 100):3d}%  {mensagem:<60}", end="", flush=True)

        with closing(banco.abrir(pasta)) as con:
            r, juntas = repetidas.juntar(con, pasta, avisar)
        print()
        origem.mkdir(parents=True, exist_ok=True)
        destino = origem / f"repetidas-{datetime.now():%Y-%m-%d-%H%M}.txt"
        destino.write_text("".join(f"{fica}: {', '.join(map(str, saem))}\n" for fica, saem in juntas), encoding="utf-8")
        print(f"Pronto em {(time.monotonic() - inicio) / 60:.1f} minutos, em {pasta}:")
        print(f"  {numero(r['sairam'], 'questão repetida saiu', 'questões repetidas saíram')}; ficou uma de cada,"
              f" ligada a todas as provas ({numero(r['ficaram'], 'questão', 'questões')})")
        print(f"  {numero(r['materias'], 'questão ganhou', 'questões ganharam')} a matéria certa da repetida")
        print(f"  A lista está em {destino}")


if __name__ == "__main__":
    main()
