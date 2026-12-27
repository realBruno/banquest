"""Data e hora, sempre no mesmo formato."""

from datetime import datetime, timedelta


def agora():
    return datetime.now().astimezone()


def carimbo(momento=None):
    return (momento or agora()).isoformat(timespec="seconds")


def ler(texto):
    return datetime.fromisoformat(texto)


def ha_dias(dias):
    return agora() - timedelta(days=dias)
