"""Общие фикстуры тестов."""

from pathlib import Path

import pytest

from orderproc.audit import MemoryLog
from orderproc.loader import build_engine, load_configuration
from orderproc.service import ProcessService

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
TOR_CONFIG_DIR = Path(__file__).resolve().parents[1] / "config_tor"


@pytest.fixture
def config():
    return load_configuration(CONFIG_DIR)


@pytest.fixture
def engine(config):
    return build_engine(config)


@pytest.fixture
def log():
    return MemoryLog()


@pytest.fixture
def service(engine, log):
    return ProcessService(engine, log)


@pytest.fixture
def tor_config():
    return load_configuration(TOR_CONFIG_DIR)


@pytest.fixture
def tor_engine(tor_config):
    return build_engine(tor_config)


@pytest.fixture
def tor_service(tor_engine):
    return ProcessService(tor_engine, MemoryLog())


def run(service, *commands):
    """Выполнить список сообщений, вернуть список записей журнала."""
    return [service.send(cmd) for cmd in commands]
