"""Segunda passada no projeto anterior, com o leitor de PDF novo. Roda com o programa fechado.

    .venv/bin/python -m programa.recuperar_anterior --de /caminho/do/projeto-anterior
    .venv/bin/python -m programa.recuperar_anterior --de ... --dados PASTA   (outra pasta de dados)

Traz as questões que a leitura antiga estragou, com o recorte da prova original, e põe as figuras
que faltaram nas questões e textos já trazidos. O projeto anterior só é lido. Ver PLANO-MAIS-QUESTOES.md.
"""

import argparse
import fcntl
import sys
import time
from contextlib import closing
from pathlib import Path

from programa.regras import arquivos, banco, recuperar
from programa.regras.erros import ErroDeUso
from programa.regras.texto import numero


def main():
    leitor = argparse.ArgumentParser(prog="programa.recuperar_anterior", description=__doc__.splitlines()[0])
    leitor.add_argument("--de", required=True, help="pasta do projeto anterior")
    leitor.add_argument("--dados", help="pasta de dados; sem ela, os dados reais")
    leitor.add_argument("--processos", type=int, default=4, help="provas lidas ao mesmo tempo, ao procurar figuras")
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
                r = recuperar.trazer_as_que_ficaram(con, pasta, opcoes.de, avisar)
                print()
                f = recuperar.trazer_figuras_que_faltaram(con, pasta, opcoes.de, avisar, opcoes.processos)
                arquivos.limpar_sobras(pasta, con)  # recortes que não entraram
        except ErroDeUso as erro:
            print()
            sys.exit(f"{erro.houve} {erro.preservado} {erro.fazer}".strip())
        print()
        minutos = (time.monotonic() - inicio) / 60
        print(f"Pronto em {minutos:.1f} minutos, em {pasta}:")
        print(f"  {numero(r['questoes'], 'questão que tinha ficado de fora entrou', 'questões que tinham ficado de fora entraram')},"
              f" com o recorte da prova original ({numero(r['classificadas'], 'classificada', 'classificadas')},"
              f" {numero(r['na_fila'], 'na fila', 'na fila')}; {numero(r['provas_criadas'], 'prova nova', 'provas novas')})")
        print(f"  Continuam de fora: {numero(r['sem_recorte'], 'questão', 'questões')} sem recorte e"
              f" {numero(r['de_provas_que_voce_tirou'], 'questão', 'questões')} de provas que você tirou.")
        print(f"  Figuras que faltavam: {numero(f['imagens'], 'imagem', 'imagens')} em"
              f" {numero(f['questoes'], 'questão', 'questões')} e {numero(f['textos'], 'texto', 'textos')}.")
        print(f"  Figuras de texto que estavam presas a uma questão só e passaram para o texto: {numero(f['passaram_para_o_texto'], 'figura', 'figuras')}.")


if __name__ == "__main__":
    main()
