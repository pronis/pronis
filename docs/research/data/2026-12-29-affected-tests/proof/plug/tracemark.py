import os, pytest
def mark(s):
    try: os.close(os.open("/TESTMARK/"+s.replace('"',"'"),os.O_RDONLY))
    except OSError: pass
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item):
    mark(item.nodeid.encode("ascii","replace").decode()); yield
