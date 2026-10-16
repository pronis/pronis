import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "gpu_wake_watch", Path(__file__).with_name("gpu_wake_watch.py"))
assert spec and spec.loader
gpu_wake_watch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpu_wake_watch)


def test_an_open_is_seen_and_named_by_its_path(tmp_path):
    node = tmp_path / "nvidia0"
    node.write_text("")
    fd, wd = gpu_wake_watch.watch([str(node)])
    assert gpu_wake_watch.opened(fd, wd, 0.05) == set()
    node.open().close()
    assert gpu_wake_watch.opened(fd, wd, 1.0) == {str(node)}
