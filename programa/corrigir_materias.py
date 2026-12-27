"""Corrige a matéria das questões que já estão no programa, pelo título impresso na prova. Rode com o programa fechado.

    .venv/bin/python -m programa.corrigir_materias
    .venv/bin/python -m programa.corrigir_materias --dados PASTA   (outra pasta de dados)

Depois, rode programa.classificar_todas, que dá o assunto. Ver programa/regras/corrigir_materias.py.
"""

import argparse
import fcntl
import sys
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path

from programa import fontes
from programa.regras import banco, corrigir_materias
from programa.regras.texto import numero


def main():
    leitor = argparse.ArgumentParser(prog="programa.corrigir_materias", description=__doc__.splitlines()[0])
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

        def avisar(parte, mensagem=""):
            print(f"\r{int(parte * 100):3d}%  {mensagem:<60}", end="", flush=True)

        with closing(banco.abrir(pasta)) as con:
            r, relatorio = corrigir_materias.corrigir(con, avisar)
    print()
    destino = origem / f"correcao-de-materias-{datetime.now():%Y-%m-%d-%H%M}.txt"
    trocas = Counter((a, b) for _, a, b, _ in relatorio)
    destino.write_text(
        "\n".join([f"{n}: {a} > {b}" for (a, b), n in trocas.most_common()] + [""]
                  + [f"questão {codigo}: {a} > {b} ({motivo})" for codigo, a, b, motivo in relatorio]) + "\n", encoding="utf-8")  # fmt: skip
    print(f"Pronto, em {pasta}:")
    print(f"  {numero(r['titulo'], 'questão passou', 'questões passaram')} para a matéria do título da prova")
    print(f"  {numero(r['palavras'], 'questão passou', 'questões passaram')} de Processo Civil para Processo do Trabalho")
    print(f"  {numero(r['lingua'], 'questão passou', 'questões passaram')} para Língua Portuguesa (ou a língua do texto)")
    print(f"  O relatório está em {destino}")


if __name__ == "__main__":
    main()
