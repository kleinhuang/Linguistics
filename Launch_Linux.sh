#!/bin/sh
cd "$(dirname "$0")" || exit 1
exec python3 shift_corpus_dual_gui.py
