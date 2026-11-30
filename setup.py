"""Include root-level prompts alongside packages discovered under src."""

from setuptools import find_namespace_packages, setup

setup(packages=[*find_namespace_packages("src"), "aigm.llm._prompt_data"])
