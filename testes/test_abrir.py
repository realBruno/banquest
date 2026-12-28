"""Abrir e desligar o programa: porta fixa, no navegador. Um erro na abertura aparece numa janela e fica registrado."""

import socket
import subprocess
import sys
import urllib.request
from pathlib import Path

from programa.__main__ import por_na_memoria, tocar
from testes import fabrica

PROJETO = Path(__file__).resolve().parent.parent


def test_erro_ao_abrir_mostra_janela_e_registra_na_pasta_certa(tmp_path):
    falsos = tmp_path / "bin"
    falsos.mkdir()
    chamado = tmp_path / "chamado.txt"
    zenity = falsos / "zenity"
    zenity.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {chamado}\n')
    zenity.chmod(0o755)
    trancada = tmp_path / "trancada"
    trancada.mkdir()
    trancada.chmod(0o500)
    real = tmp_path / "real"
    try:
        saida = subprocess.run(
            [sys.executable, "-m", "programa", "--dados", str(trancada / "dados"), "--sem-janela"],
            cwd=PROJETO, capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
            env={"PATH": f"{falsos}:/usr/bin:/bin", "HOME": str(tmp_path), "PLATAFORMA_ESTUDO_DADOS": str(real)},
        )  # fmt: skip
    finally:
        trancada.chmod(0o700)
    assert saida.returncode == 1
    assert "O programa não conseguiu abrir." in chamado.read_text()
    assert "PermissionError" in chamado.read_text()
    assert not real.exists(), "o erro de uma pasta de teste não vai para a pasta dos dados reais"


def test_hd_desligado_e_explicado_e_nao_vira_banco_vazio(tmp_path):
    """Com os dados num HD, a pasta de sempre é um atalho para lá. Sem o HD, o atalho não leva a nada."""
    no_hd = tmp_path / "hd" / "dados"
    atalho = tmp_path / "dados"
    atalho.symlink_to(no_hd)
    pedido = [sys.executable, "-m", "programa", "--dados", str(atalho), "--sem-janela"]
    saida = subprocess.run(pedido, cwd=PROJETO, capture_output=True, text=True, timeout=30, env={"PATH": "", "HOME": str(tmp_path)})
    assert saida.returncode == 1
    assert str(no_hd) in saida.stderr and "ligue-o" in saida.stderr
    assert not no_hd.exists()


def test_o_banco_vai_inteiro_para_a_memoria_ao_abrir(tmp_path, monkeypatch):
    arquivo = tmp_path / "dados.sqlite"
    arquivo.write_bytes(b"x" * (9 << 20))
    assert por_na_memoria(arquivo)
    assert not por_na_memoria(tmp_path / "nao-existe.sqlite")
    monkeypatch.setattr("os.sysconf", lambda nome: 1024)  # 1 MB de memória: não caberia
    assert not por_na_memoria(arquivo)


def test_as_contas_das_telas_sao_refeitas_sem_mudar_nada(con):
    """O programa as refaz de tempos em tempos, para o sistema não as tirar da memória."""
    tocar(con)  # sem nenhuma prova também funciona
    fabrica.prova(con, 3)
    antes = con.total_changes
    tocar(con)
    assert con.total_changes == antes and not con.in_transaction


def test_o_programa_ja_aberto_responde_na_mesma_pasta(tmp_path):
    pedido = [sys.executable, "-m", "programa", "--dados", str(tmp_path), "--sem-janela"]
    primeiro = subprocess.Popen(pedido, cwd=PROJETO, stdout=subprocess.PIPE, text=True)
    try:
        endereco = primeiro.stdout.readline().strip()
        assert endereco.startswith("http://localhost:")
        segundo = subprocess.run(pedido, cwd=PROJETO, capture_output=True, text=True, timeout=30)
        assert segundo.returncode == 0
    finally:
        primeiro.terminate()
        primeiro.wait(10)


def _com_navegador_falso(tmp_path):
    """(ambiente, arquivo com os endereços abertos). O navegador de mentira só anota o endereço."""
    aberto = tmp_path / "aberto.txt"
    falso = tmp_path / "navegador"
    falso.write_text(f'#!/bin/sh\necho "$1" >> {aberto}\n')
    falso.chmod(0o755)
    return {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "BROWSER": str(falso)}, aberto


def _porta_livre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_a_porta_e_sempre_a_mesma():
    leitor = (PROJETO / "programa" / "__main__.py").read_text(encoding="utf-8")
    assert "PORTA = 8641" in leitor
    assert "else 0 if opcoes.dados else PORTA" in leitor, "só os dados de teste usam uma porta livre"


def test_abre_no_navegador_e_o_botao_desliga(tmp_path):
    ambiente, aberto = _com_navegador_falso(tmp_path)
    porta = _porta_livre()
    pedido = [sys.executable, "-m", "programa", "--dados", str(tmp_path / "d"), "--porta", str(porta)]
    programa = subprocess.Popen(pedido, cwd=PROJETO, stdout=subprocess.PIPE, text=True, env=ambiente)
    try:
        endereco = programa.stdout.readline().strip()
        assert endereco == f"http://localhost:{porta}/"
        # Clicar no ícone de novo só abre outra aba, no mesmo endereço.
        assert subprocess.run(pedido, cwd=PROJETO, env=ambiente, timeout=30).returncode == 0
        assert aberto.read_text().split() == [endereco, endereco]
        desligar = urllib.request.Request(endereco + "api/desligar", data=b"{}", method="POST", headers={"X-Programa": "1"})
        urllib.request.urlopen(desligar).close()
        assert programa.wait(15) == 0
    finally:
        programa.kill()
        programa.wait(10)


def test_porta_ocupada_por_outro_programa_e_explicada(tmp_path):
    ambiente, aberto = _com_navegador_falso(tmp_path)
    with socket.socket() as outro:
        outro.bind(("127.0.0.1", 0))
        outro.listen()
        porta = outro.getsockname()[1]
        saida = subprocess.run([sys.executable, "-m", "programa", "--dados", str(tmp_path / "d"), "--porta", str(porta)],
                               cwd=PROJETO, env=ambiente, capture_output=True, text=True, timeout=30)  # fmt: skip
    assert saida.returncode == 1
    assert f"Outro programa está usando a porta {porta}" in saida.stderr
    assert not aberto.exists()
