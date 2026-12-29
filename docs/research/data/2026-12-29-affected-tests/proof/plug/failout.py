import os
def w(config_or_none, s):
    with open(os.environ["FAILOUT"],"a") as f: f.write(s+"\n")
class P:
    def pytest_runtest_logreport(self, report):
        if report.failed: w(None, report.nodeid)
    def pytest_collectreport(self, report):
        if report.failed: w(None, report.nodeid)
def pytest_configure(config):
    if not hasattr(config,"workerinput"): config.pluginmanager.register(P(),"failout-p")
