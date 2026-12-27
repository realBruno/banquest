"""Baixa provas e gabaritos do site oficial de uma banca. Pode parar e retomar.

    .venv/bin/python -m programa.coletar fgv|iades|ufpr|copeve|nucepe|uece|ufsc|coseac|verbena|ceps|msconcursos|funcern|cetrede|ifsp|cefetminas|cebraspe [--pasta PASTA] [--so N] [--sem-pdf]

Os PDFs ficam em ~/.local/share/plataforma-estudo-fontes (ou PASTA), fora dos dados do programa.
"""

import argparse
import sys
import time
from pathlib import Path

from programa import fontes
from programa.fontes import cebraspe, cefetminas, ceps, cetrede, copeve, coseac, fgv, funcern, iades, ifsp, msconcursos, nucepe, rede, uece, ufpr, ufsc, verbena

BANCAS = {"cebraspe": cebraspe, "fgv": fgv, "iades": iades, "ufpr": ufpr, "copeve": copeve, "nucepe": nucepe, "uece": uece, "ufsc": ufsc, "coseac": coseac, "verbena": verbena, "ceps": ceps, "msconcursos": msconcursos, "funcern": funcern, "cetrede": cetrede, "ifsp": ifsp, "cefetminas": cefetminas}


def main():
    leitor = argparse.ArgumentParser(prog="programa.coletar", description=__doc__.splitlines()[0])
    leitor.add_argument("banca", choices=sorted(BANCAS))
    leitor.add_argument("--pasta", help="onde guardar os PDFs")
    leitor.add_argument("--so", type=int, help="só os N primeiros concursos (para experimentar)")
    leitor.add_argument("--sem-pdf", action="store_true", help="só as páginas, sem baixar os PDFs")
    opcoes = leitor.parse_args()
    pasta = Path(opcoes.pasta) if opcoes.pasta else fontes.pasta_padrao()
    inicio = time.monotonic()
    try:
        totais = BANCAS[opcoes.banca].coletar(pasta, lambda m: print(m, flush=True), opcoes.so, not opcoes.sem_pdf)
    except rede.Recusado as recusa:
        sys.exit(f"O site recusou o acesso ({recusa}). A coleta parou aqui; o que já foi baixado fica.")
    print(f"Pronto em {(time.monotonic() - inicio) / 60:.0f} minutos, em {pasta}: {totais}")


if __name__ == "__main__":
    main()
