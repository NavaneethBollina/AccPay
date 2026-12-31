import kit, pytest
@pytest.fixture(autouse=True)
def start(): kit.fresh()
