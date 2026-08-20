import pytest

def pytest_configure(config):
    config.addinivalue_line("markers", "build: mark test as requiring build artifacts")

def pytest_collection_modifyitems(config, items):
    # Check if the user explicitly requested build tests via -m
    markexpr = config.getoption("-m")
    run_build = False
    if markexpr and "build" in markexpr and "not build" not in markexpr:
        run_build = True

    if not run_build:
        skip_build = pytest.mark.skip(reason="Explicit build-only test (use -m build to run)")
        for item in items:
            if "build" in item.keywords:
                item.add_marker(skip_build)
