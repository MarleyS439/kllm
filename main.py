#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""Runs KLLM straight from a source checkout: python3 main.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kllm.app import main  # noqa: E402

if __name__ == "__main__":
    main()
