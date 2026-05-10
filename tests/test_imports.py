import importlib.metadata

import autotrading


def test_package_version_matches_metadata():
    assert autotrading.__version__ == importlib.metadata.version("autotrading")
