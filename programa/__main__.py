"""Abre o programa: liga o servidor neste computador e abre o navegador.

O programa continua no ar depois de fechada a aba. Ele desliga em Preferências, Desligar o programa, ou junto
com o computador. Aberto de novo pelo ícone, só mostra outra aba no mesmo endereço.
"""

import argparse
import fcntl
import errno
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

from programa import produto
from programa.regras import arquivos, arvore, banco, cadernos, estatisticas, favoritas, filtro, provas, raio_x
from programa.regras.tempo import carimbo
from programa.servidor.aplicacao import Programa, Servidor
from programa.servidor.copias import Agendador

PORTA = 8641  # sempre a mesma, para o endereço caber nos favoritos do navegador (a do celular é a 8642)


def abrir_no_navegador(endereco):
    """Uma aba no navegador que a pessoa já usa."""
    webbrowser.open(endereco)


def ja_aberto(trava):
    """Endereço do programa que já está rodando, se estiver."""
    for _ in range(20):
        trava.seek(0)
        endereco = trava.read().strip()
        if endereco:
            try:
                urllib.request.urlopen(endereco, timeout=2).close()
                return endereco
            except OSError:
                pass
        time.sleep(0.25)
    return None


def arrumar_casa(programa):
    """Ao abrir: esvazia o que venceu na lixeira e apaga sobras."""
    with programa.conexao() as con:
        for nome in provas.esvaziar_vencidas(con):
            programa.avisos.append(f"A prova “{nome}” passou de 30 dias na lixeira e foi apagada. Não tinha respostas.")
        cadernos.esvaziar_vencidos(con)
        favoritas.esvaziar_vencidos(con)
        with programa.trava_arquivos:
            arquivos.limpar_sobras(programa.pasta, con)


def por_na_memoria(arquivo):
    """Lê o banco inteiro de uma vez, para o sistema guardá-lo na memória.

    Num HD, buscar cada pedaço na hora faz a primeira tela demorar mais de um minuto; lido em ordem, o arquivo
    todo leva uns dez segundos. Com pouca memória não adianta: o sistema jogaria fora o começo para pôr o fim.
    """
    try:
        memoria = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        if os.path.getsize(arquivo) > memoria / 4:
            return False
        with open(arquivo, "rb", buffering=0) as entrada:
            while entrada.read(4 << 20):
                pass
        return True
    except (OSError, ValueError):
        return False  # é só para ganhar tempo


def adiantar(arquivo):
    """Lê o banco para a memória e deixa pronta a primeira conta do Raio-X, que passa por centenas de milhares
    de questões. Só com banco grande; se falhar, a tela faz a conta quando for aberta."""
    por_na_memoria(arquivo)
    try:
        con = banco.conectar(arquivo)
        try:
            raio_x.adiantar(con)
        finally:
            con.close()
    except Exception:  # noqa: BLE001 (só adianta: nada depende disto)
        pass


A_CADA = 300  # segundos


def tocar(con):
    """As contas com que as telas abrem. Só lê."""
    raio_x.adiantar(con)
    for onde in ("oculta = 0", "oculta = 0 AND no IS NULL", "oculta = 0 AND no IN (SELECT id FROM no WHERE pai IS NULL)"):
        con.execute(f"SELECT count(*) FROM questao WHERE {onde}").fetchone()
    arvore.ler(con)
    provas.listar(con, "", 0)
    filtro.previa(con, {"formato": "objetivas"}, 0)
    estatisticas.valores(con)
    raio_x.valores(con)


def manter_a_mao(programa):
    """O sistema tira da memória o que ninguém lê há tempo, por exemplo depois de uma cópia de segurança grande.
    Num HD, a tela seguinte esperaria mais de 30 segundos só para contar as questões. Refazer essas contas de vez
    em quando mantém na memória as partes que elas usam; com elas lá, a volta inteira leva menos de um segundo."""
    while not programa.desligamento.wait(A_CADA):
        try:
            with programa.conexao() as con:
                tocar(con)
        except Exception:  # noqa: BLE001 (é só para ganhar tempo: uma restauração em andamento, por exemplo)
            pass


def mostrar_erro(texto):
    """Aberto pelo ícone, não há terminal: a mensagem aparece numa janela do sistema."""
    print(texto, file=sys.stderr)
    if sys.stderr.isatty():
        return
    for comando in (["zenity", "--error", "--no-wrap", f"--title={produto.NOME}", f"--text={texto}"],
                    ["notify-send", produto.NOME, texto]):  # fmt: skip
        if shutil.which(comando[0]):
            subprocess.run(comando, check=False)
            return


def main():
    leitor = argparse.ArgumentParser(prog="programa", description=produto.NOME)
    leitor.add_argument("--dados", help="outra pasta de dados, para testes e demonstração")
    leitor.add_argument("--porta", type=int, help=f"a porta do endereço (normalmente {PORTA}; com --dados, uma livre)")
    leitor.add_argument("--sem-navegador", "--sem-janela", action="store_true", help="só o servidor, sem abrir o navegador")
    leitor.add_argument("--no-conteiner", action="store_true", help="para rodar dentro do Docker (ver compose.yaml)")
    leitor.add_argument("--rede-do-docker", action="store_true", help="idem, com a rede separada (ver compose.portas.yaml)")
    opcoes = leitor.parse_args()
    try:
        abrir(opcoes)
    except SystemExit as saida:
        if isinstance(saida.code, str):
            mostrar_erro(saida.code)
            sys.exit(1)
        raise
    except Exception:
        detalhe = traceback.format_exc()
        registro = (Path(opcoes.dados) if opcoes.dados else banco.pasta_padrao()) / "registro.log"
        try:
            with open(registro, "a", encoding="utf-8") as saida:
                saida.write(f"{carimbo()}\n{detalhe}\n")
            onde = f" O detalhe ficou em {registro}."
        except OSError:
            onde = ""
        mostrar_erro(f"O programa não conseguiu abrir.{onde}\n\n{detalhe.strip().splitlines()[-1]}")
        sys.exit(1)


def abrir(opcoes):
    pasta = Path(opcoes.dados) if opcoes.dados else banco.pasta_padrao()
    if pasta.is_symlink() and not pasta.exists():
        sys.exit(f"Os seus dados ficam em {os.path.realpath(pasta)}, e essa pasta não apareceu. Se ela fica num HD, ligue-o e tente de novo.")
    pasta.mkdir(parents=True, exist_ok=True)
    trava = open(pasta / "programa.trava", "a+", encoding="utf-8")
    try:
        fcntl.flock(trava, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        endereco = ja_aberto(trava)
        if not endereco:
            sys.exit("O programa já está aberto, mas não respondeu. Espere um minuto e tente de novo. Se continuar, reinicie o computador.")
        if not opcoes.sem_navegador:
            abrir_no_navegador(endereco)
        return

    trava.truncate(0)
    threading.Thread(target=adiantar, args=(pasta / banco.NOME_DO_BANCO,), daemon=True).start()
    programa = Programa(pasta, de_teste=bool(opcoes.dados), no_conteiner=opcoes.no_conteiner, rede_do_docker=opcoes.rede_do_docker)
    arrumar_casa(programa)
    # Os dados de teste usam uma porta livre: podem ficar abertos junto com os de verdade.
    porta = opcoes.porta if opcoes.porta is not None else 0 if opcoes.dados else PORTA
    try:
        servidor = Servidor(programa, porta)
    except OSError as erro:
        if erro.errno != errno.EADDRINUSE:
            raise
        sys.exit(f"Outro programa está usando a porta {porta}, que é a do {produto.NOME}. Feche esse programa e tente de novo.")
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    programa.abrir_rede_se_ligada()
    Agendador(programa).start()
    threading.Thread(target=manter_a_mao, args=(programa,), daemon=True).start()
    trava.write(servidor.endereco)
    trava.flush()

    signal.signal(signal.SIGTERM, signal.default_int_handler)  # o computador ou o Docker desligando: fecha com calma

    try:
        print(servidor.endereco, flush=True)
        if not opcoes.sem_navegador:
            abrir_no_navegador(servidor.endereco)
        programa.desligamento.wait()
    except KeyboardInterrupt:
        pass
    finally:
        programa.desligar_rede()
        servidor.shutdown()
        trava.truncate(0)


if __name__ == "__main__":
    main()
