#!/usr/bin/env python3
"""Start Ovue. All logic lives in the `ovue` package."""

from ovue.config import Config
from ovue.http import serve

if __name__ == "__main__":
    serve(Config.from_env())
