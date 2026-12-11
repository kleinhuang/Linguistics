#!/bin/bash
cd "$(dirname "$0")" || exit 1
if python3 shift_corpus_dual_gui.py; then
    exit 0
fi
read -r -p "Press Enter to close / 按回车关闭..." _
exit 1
