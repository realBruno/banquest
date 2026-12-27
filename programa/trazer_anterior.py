"""Traz as questões do projeto anterior. Roda uma vez, com o programa fechado.

    .venv/bin/python -m programa.trazer_anterior --de /caminho/do/projeto-anterior
    .venv/bin/python -m programa.trazer_anterior --de ... --dados PASTA   (outra pasta de dados)

O projeto anterior só é lido. Ver PLANO-PROJETO-ANTERIOR.md.
"""

import argparse
import fcntl
import sys
import time
from contextlib import closing
from pathlib import Path

from programa.regras import anterior, arquivos, banco
from programa.regras.erros import ErroDeUso
from programa.regras.texto import numero


def main():
    leitor = argparse.ArgumentParser(prog="programa.trazer_anterior", description=__doc__.splitlines()[0])
    leitor.add_argument("--de", required=True, help="pasta do projeto anterior")
    leitor.add_argument("--dados", help="pasta de dados; sem ela, os dados reais")
    opcoes = leitor.parse_args()
    pasta = Path(opcoes.dados) if opcoes.dados else banco.pasta_padrao()
    pasta.mkdir(parents=True, exist_ok=True)

    with open(pasta / "programa.trava", "a+", encoding="utf-8") as trava:
        try:
            fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("O programa está aberto. Desligue-o em Preferências, Desligar o programa, e tente de novo.")
        banco.preparar(pasta)
        inicio = time.monotonic()

        def avisar(parte, mensagem=""):
            print(f"\r{int(parte * 100):3d}%  {mensagem:<60}", end="", flush=True)

        try:
            with closing(banco.abrir(pasta)) as con:
                r = anterior.trazer(con, pasta, opcoes.de, avisar)
                arquivos.limpar_sobras(pasta, con)  # recortes que não entraram
        except ErroDeUso as erro:
            print()
            sys.exit(f"{erro.houve} {erro.preservado} {erro.fazer}".strip())
        print()
        minutos = (time.monotonic() - inicio) / 60
        print(f"Pronto em {minutos:.1f} minutos, em {pasta}:")
        print(f"  {numero(r['provas'], 'prova', 'provas')}, {numero(r['questoes'], 'questão nova', 'questões novas')}"
              f" e {numero(r['reaproveitadas'], 'repetida ligada à que já existia', 'repetidas ligadas às que já existiam')}")
        print(f"  {numero(r['classificadas'], 'já classificada', 'já classificadas')} e {numero(r['na_fila'], 'na fila', 'na fila')}")
        print(f"  {numero(r['imagens'], 'imagem recortada', 'imagens recortadas')}, {numero(r['comentarios'], 'justificativa da banca', 'justificativas da banca')}")
        print(f"  Ficaram de fora: {numero(r['ficam_para_a_etapa_3'], 'questão', 'questões')} para a etapa 3,"
              f" {numero(r['sem_imagem'], 'questão', 'questões')} cuja imagem não deu para recortar"
              f" e {numero(r['provas_vazias'], 'prova', 'provas')} sem nenhuma questão.")


if __name__ == "__main__":
    main()
