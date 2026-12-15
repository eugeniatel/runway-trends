"""Local research modules. The runtime uses benchmark and metrics from this checkout."""


def load_tests(loader, tests, pattern):
    """Let tests.test_research run the prototypes once with isolated imports and fixtures."""
    return tests
