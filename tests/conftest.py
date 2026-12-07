import pytest

from agent.adapters import files
from agent.adapters.memory import InMemoryCarriers, InMemoryLoads


@pytest.fixture(scope="session")
def loads():
    return InMemoryLoads(files.read_loads())


@pytest.fixture(scope="session")
def carriers():
    return InMemoryCarriers(files.read_carriers())


@pytest.fixture(scope="session")
def emails():
    return {e.id: e for e in files.read_emails()}


@pytest.fixture(scope="session")
def answer_key():
    return files.read_answer_key()
