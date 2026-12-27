"""Pastas do computador: para escolher onde guardar as cópias e de onde restaurar."""

import os
import re
import tempfile
from pathlib import Path

from programa.regras.erros import ErroDeUso
from programa.regras.texto import chave, uma_linha

_SERVICOS = {
    "dropbox": "Dropbox", "onedrive": "OneDrive", "google drive": "Google Drive", "googledrive": "Google Drive",
    "meu drive": "Google Drive", "my drive": "Google Drive", "nextcloud": "Nextcloud", "owncloud": "ownCloud",
    "mega": "MEGA", "megasync": "MEGA", "insync": "Insync", "pclouddrive": "pCloud", "icloud": "iCloud",
    "syncthing": "Syncthing", "sync": "Sync",
}
_SISTEMAS_REMOTOS = ("fuse.rclone", "fuse.gvfsd-fuse", "fuse.sshfs", "davfs", "nfs", "nfs4", "cifs", "smb3", "fuse.google-drive-ocamlfuse")


def montagem(caminho):
    """Disco em que a pasta está: o ponto onde ele foi ligado ao sistema."""
    atual = os.path.realpath(caminho)
    while not os.path.ismount(atual):
        atual = os.path.dirname(atual)
    return atual


def disponivel(pasta, montada_em):
    """Se a pasta existe e continua no mesmo disco.

    Com o disco externo desligado, uma pasta vazia de mesmo nome pode existir no disco do
    computador. Gravar nela daria a impressão de que há uma cópia fora. Nesse caso, o disco
    encontrado está acima do anotado. No Docker acontece o contrário: a pasta chega ligada sozinha, abaixo dele.
    """
    try:
        if not (os.path.isdir(pasta) and os.access(pasta, os.W_OK | os.X_OK)):
            return False
        atual = montagem(pasta)
        return bool(montada_em) and os.path.commonpath((atual, montada_em)) == montada_em
    except (OSError, ValueError):
        return False


def mesmo_disco(a, b):
    try:
        return os.stat(a).st_dev == os.stat(b).st_dev
    except OSError:
        return False


def _montagens():
    """Trios (ponto, tipo, aparelho) dos discos ligados."""
    lista = []
    try:
        with open("/proc/self/mounts", encoding="utf-8", errors="surrogateescape") as entrada:
            for linha in entrada:
                aparelho, ponto, tipo, *_ = linha.split(" ")
                ponto = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), ponto)
                lista.append((ponto, tipo, aparelho))
    except (OSError, ValueError):
        pass
    return lista


def servico_de_sincronizacao(pasta):
    """Nome do serviço que parece sincronizar esta pasta, ou None."""
    caminho = Path(pasta)
    for nome in (caminho, *caminho.parents):
        conhecido = _SERVICOS.get(chave(nome.name))
        if conhecido:
            return conhecido
        if (nome / ".stfolder").exists():
            return "Syncthing"
        if (nome / ".dropbox").exists() and nome != Path.home():
            return "Dropbox"
    ponto = montagem(caminho) if caminho.exists() else None
    if any(p == ponto and tipo in _SISTEMAS_REMOTOS for p, tipo, _ in _montagens()):
        return "outro computador"
    return None


def conferir_destino(pasta, dados):
    """Confere se dá para gravar na pasta. Devolve o caminho completo."""
    caminho = _existente(pasta)
    if caminho == Path(dados).resolve() or Path(dados).resolve() in caminho.parents:
        raise ErroDeUso(
            "Esta é a pasta dos dados do programa. Uma cópia aqui se perderia junto com eles.",
            preservado="A pasta das cópias não mudou.",
            fazer="Escolha outra pasta, de preferência em um disco externo.",
            codigo="pasta",
        )
    try:
        with tempfile.TemporaryFile(dir=caminho) as prova:
            prova.write(b"1")
            prova.flush()
    except OSError:
        raise ErroDeUso(
            "O programa não consegue gravar nesta pasta.",
            preservado="A pasta das cópias não mudou.",
            fazer="Escolha outra pasta.",
            codigo="pasta",
        ) from None
    return str(caminho)


def _existente(pasta):
    caminho = Path(str(pasta or "")).expanduser()
    if not caminho.is_absolute() or not caminho.is_dir():
        raise ErroDeUso("Esta pasta não existe mais.", fazer="Escolha outra pasta.", codigo="pasta")
    return caminho.resolve()


def _pasta_do_usuario(nome, reserva):
    """Documentos e Área de trabalho têm nomes diferentes em cada idioma."""
    try:
        texto = (Path.home() / ".config" / "user-dirs.dirs").read_text(encoding="utf-8")
        achado = re.search(rf'^XDG_{nome}_DIR="(.+)"$', texto, re.M)
        if achado:
            return Path(achado[1].replace("$HOME", str(Path.home())))
    except OSError:
        pass
    return Path.home() / reserva


def _nome_do_disco(aparelho):
    """O nome que o usuário deu ao disco, se houver."""
    try:
        for nome in Path("/dev/disk/by-label").iterdir():
            if nome.resolve() == Path(aparelho).resolve():
                return re.sub(r"\\x([0-9a-f]{2})", lambda m: chr(int(m[1], 16)), nome.name)
    except OSError:
        pass
    return None


def atalhos():
    """Lugares por onde começar, com os discos externos que estão ligados."""
    lista = [("Pasta pessoal", Path.home()), ("Documentos", _pasta_do_usuario("DOCUMENTS", "Documentos"))]
    for ponto, _, aparelho in _montagens():
        if ponto.startswith(("/media/", "/run/media/", "/mnt/")) and os.access(ponto, os.R_OK | os.X_OK):
            lista.append((f"Disco {_nome_do_disco(aparelho) or Path(ponto).name}", Path(ponto)))
    return [{"nome": nome, "caminho": str(c)} for nome, c in lista if c.is_dir()]


def olhar(caminho="", com_arquivos=False):
    """O que há em uma pasta, para o usuário andar por elas."""
    pasta = _existente(caminho or Path.home())
    dentro, arquivos = [], []
    try:
        with os.scandir(pasta) as itens:
            for item in itens:
                if item.name.startswith("."):
                    continue
                try:
                    if item.is_dir():
                        dentro.append(item.name)
                    elif com_arquivos and item.name.lower().endswith(".zip"):
                        arquivos.append({"nome": item.name, "tamanho": item.stat().st_size})
                except OSError:
                    continue
    except OSError:
        raise ErroDeUso("O programa não consegue abrir esta pasta.", fazer="Escolha outra pasta.", codigo="pasta") from None
    return {
        "caminho": str(pasta),
        "nome": pasta.name or str(pasta),
        "acima": str(pasta.parent) if pasta.parent != pasta else None,
        "pastas": [{"nome": n, "caminho": str(pasta / n)} for n in sorted(dentro, key=chave)],
        "arquivos": [{**a, "caminho": str(pasta / a["nome"])} for a in sorted(arquivos, key=lambda a: a["nome"], reverse=True)],
        "gravavel": os.access(pasta, os.W_OK),
        "atalhos": atalhos(),
    }


def criar(dentro, nome):
    nome = uma_linha(nome)
    if not nome or nome.startswith(".") or "/" in nome or len(nome.encode()) > 200:
        raise ErroDeUso("Este nome de pasta não vale.", fazer="Use um nome sem barra e sem ponto no começo.", codigo="pasta")
    nova = _existente(dentro) / nome
    try:
        nova.mkdir()
    except FileExistsError:
        raise ErroDeUso("Já existe uma pasta com este nome.", fazer="Escolha outro nome.", codigo="pasta") from None
    except OSError:
        raise ErroDeUso("O programa não consegue criar uma pasta aqui.", fazer="Escolha outro lugar.", codigo="pasta") from None
    return str(nova)
