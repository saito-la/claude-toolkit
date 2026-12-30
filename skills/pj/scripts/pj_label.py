#!/usr/bin/env python3
"""Orca の一覧に出す作業場の名前「用件 · 案件のフォルダ名」を、右端で切れない長さに整える。

長い用件は、括弧書きを省き、読点・コロン・空白・「を」の切れ目で止める。切れ目が無いときだけ末尾を「…」にする。
案件名は見分けに使うので削らない。pj-orca.sh が環境変数 PJ_ORCA_LABEL（用件）と PJ_ORCA_FOLDER（案件）で呼び、
ほかのスクリプトは shorten を import する。

    PJ_ORCA_LABEL=<用件> PJ_ORCA_FOLDER=<フォルダ名> python3 pj_label.py
"""
import os
import re
import sys
import unicodedata

# 半角で数えた、名前全体の幅。一覧の既定に近い幅で、別の機の作業場に付く機械名の印と、経過時間が並んでも収まる値
# （Orca 1.4 の画面で測った。印が無ければ52、印があれば45まで出る）
WIDTH = 44
LEAST = 16


def width(text):
    return sum(2 if unicodedata.east_asian_width(c) in 'WFA' else 1 for c in text)


def cut(text, room):
    while width(text) > room:
        text = text[:-1]
    return text


def shorten(label, folder):
    label = ' '.join(label.split())
    room = max(LEAST, WIDTH - width(f' · {folder}'))
    if width(label) > room:
        label = ' '.join(re.sub(r'（[^（）]*）|\([^()]*\)', '', label).split()) or label
    if width(label) > room:
        stops = [re.sub(r'[をはがに]$', '', label[:m.start()]).rstrip() for m in re.finditer(r'[、。，．：；:;,]|\s|(?<=を)', label)]
        fits = [s for s in stops if room / 2 <= width(s) <= room]
        label = fits[-1] if fits else cut(label, room - 2) + '…'
    return f'{label} · {folder}'


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    print(shorten(os.environ['PJ_ORCA_LABEL'], os.environ['PJ_ORCA_FOLDER']))
