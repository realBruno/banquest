"""Dá matéria a todas as questões que estão sem ela. Rode com o programa fechado.

    .venv/bin/python -m programa.classificar_todas
    .venv/bin/python -m programa.classificar_todas --dados PASTA   (outra pasta de dados)

Dentro do programa, é o botão "Classificar todas" da tela Classificar, que usa a mesma conta (--calcular).
"""

import argparse
import fcntl
import json
import sys
import time
from contextlib import closing
from pathlib import Path

from programa.regras import banco, classificar_todas
from programa.regras.texto import numero


def main():
    leitor = argparse.ArgumentParser(prog="programa.classificar_todas", description=__doc__.splitlines()[0])
    leitor.add_argument("--dados", help="pasta de dados; sem ela, os dados reais")
    leitor.add_argument("--calcular", metavar="ARQUIVO", help="só calcula e grava o resultado neste arquivo; o banco não muda")
    opcoes = leitor.parse_args()
    pasta = Path(opcoes.dados) if opcoes.dados else banco.pasta_padrao()
    caminho = pasta / "dados.sqlite"
    if opcoes.calcular:
        palpites = classificar_todas.calcular(caminho, lambda parte, m="": print(json.dumps([parte, m]), flush=True))
        Path(opcoes.calcular).write_text(json.dumps(palpites), encoding="utf8")
        return
    with open(pasta / "programa.trava", "a+", encoding="utf-8") as trava:
        try:
            fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("O programa está aberto. Desligue-o em Preferências, Desligar o programa, e tente de novo.")
        banco.preparar(pasta)
        inicio = time.monotonic()
        palpites = classificar_todas.calcular(caminho, lambda parte, m="": print(f"\r{int(parte * 100):3d}%  {m:<60}", end="", flush=True))
        with closing(banco.abrir(pasta)) as con:
            r = classificar_todas.aplicar(con, palpites)
        print(f"\nPronto em {(time.monotonic() - inicio) / 60:.1f} minutos, em {pasta}:")
        print(f"  {numero(r['materia'], 'questão ganhou matéria', 'questões ganharam matéria')}"
              f" ({numero(r['conferir'], 'para conferir', 'para conferir')})")
        print(f"  {numero(r['assunto'], 'questão que só tinha a matéria ganhou o assunto', 'questões que só tinham a matéria ganharam o assunto')}")


if __name__ == "__main__":
    main()
