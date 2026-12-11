"""Comando set-password: validaciones antes de tocar la base."""

import pytest

from miru import cli


@pytest.fixture
def answers(monkeypatch):
    def set_answers(*values):
        it = iter(values)
        monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": next(it))

    return set_answers


def run(*argv):
    args = cli.build_parser().parse_args(["set-password", *argv])
    return args.func(args)


def test_invalid_email(answers):
    answers("una-clave-segura", "una-clave-segura")
    assert run("sin-arroba") == 2


def test_short_password(answers):
    answers("corta")
    assert run("ana@correo.cl") == 2


def test_passwords_must_match(answers):
    answers("una-clave-segura", "otra-clave-segura")
    assert run("ana@correo.cl") == 2
