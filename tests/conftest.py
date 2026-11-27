import pytest

from tallypy import TallyClient
from tallypy.mock import DEMO_COMPANY, MockTallyServer


@pytest.fixture
def server():
    with MockTallyServer() as srv:
        yield srv


@pytest.fixture
def tally(server):
    client = TallyClient(port=server.port, company=DEMO_COMPANY, retries=2, backoff=0)
    client._sleep = lambda s: None  # no real waiting in tests
    return client
