#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 tests/hypr-lua/test_helpers.py
