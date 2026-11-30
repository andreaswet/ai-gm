from setuptools import find_packages, setup

# Discover the source packages and include the prompt package mapped in pyproject.toml.
setup(packages=[*find_packages(where="src"), "aigm.llm._prompt_data"])
