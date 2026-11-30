#!/bin/bash
PROJECT_DIR="$(cd "$(dirname "$(readlink "$0" || echo "$0")")" && pwd)"
cd "$PROJECT_DIR" && .venv/bin/python3 server.py --print-url
