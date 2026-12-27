"""Põe o ícone do programa na área de trabalho.

    .venv/bin/python instalar_icone.py

Rode de novo depois de mudar o nome em programa/produto.json ou de mudar esta
pasta de lugar. Também prepara a pasta para-experimentar, com um ícone que abre
o programa com dados de teste, separados dos seus.
"""

import os
import shlex
import subprocess
import sys
from pathlib import Path

from programa import produto
from testes import prova_de_quarenta

PROJETO = Path(__file__).resolve().parent
PYTHON = PROJETO / ".venv" / "bin" / "python"
EXPERIMENTAR = PROJETO / "para-experimentar"


def area_de_trabalho():
    try:
        saida = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, check=True).stdout.strip()
        if saida and Path(saida) != Path.home():
            return Path(saida)
    except (OSError, subprocess.CalledProcessError):
        pass
    return Path.home() / "Desktop"


def atalho(nome, comentario, argumentos=()):
    comando = " ".join(shlex.quote(str(p)) for p in (PYTHON, "-m", "programa", *argumentos))
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        f"Name={nome}",
        f"Comment={comentario}",
        f"Exec={comando}",
        f"Path={PROJETO}",
        f"Icon={PROJETO / 'programa' / 'telas' / 'icone.svg'}",
        "Terminal=false",
        "Categories=Education;",
        "",
    ])  # fmt: skip


def gravar(caminho, conteudo):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(conteudo, encoding="utf-8")
    caminho.chmod(0o755)
    # O gerenciador de arquivos só abre atalhos marcados como confiáveis.
    subprocess.run(["gio", "set", str(caminho), "metadata::trusted", "true"], capture_output=True, check=False)
    print(f"Criado: {caminho}")


def main():
    if not PYTHON.exists():
        sys.exit(f"Falta o ambiente do programa em {PYTHON.parent.parent}.")
    gravar(area_de_trabalho() / f"{produto.IDENTIFICADOR}.desktop", atalho(produto.NOME, produto.DESCRICAO))

    EXPERIMENTAR.mkdir(exist_ok=True)
    gravar(
        EXPERIMENTAR / "abrir-com-dados-de-teste.desktop",
        atalho(f"{produto.NOME}: dados de teste", "Abre com dados separados dos seus, para experimentar",
               ("--dados", EXPERIMENTAR / "dados")),
    )  # fmt: skip
    prova_de_quarenta.main(EXPERIMENTAR)
    print(f"Arquivos de exemplo em: {EXPERIMENTAR}")


if __name__ == "__main__":
    os.chdir(PROJETO)
    main()
