#!/usr/bin/env python3
"""站点数据手术式补丁：把清诗/笠翁对韵.json（上/下卷）加入静态站数据。

背景：整库重建跑不起来——shici-data（旧格式数据源）与 build/corpus.json、
bios.json 已不在本机；但 app/site/data/（556M）完整在本地。本脚本按
tools/emit.py 与 tools/index.py 的规则，只改与这两章有关的记录，
其余一律不动。幂等：已打过补丁时直接退出。

新站内 id：351301（上卷）、351302（下卷），接在蒙学末尾（文字蒙求 351297-351300
之后）、现当代新诗 351500 之前。改动清单：
  p/702.json   末尾追加 2 条 7 元记录（与声律启蒙同格式，韵文故无 f 标志）
  s/175.json   1301/1302 位填 stub（[标题，作者，首句，体裁]）
  a/163.json   李渔 L 表前置 2 条（L 按 _pop 降序，新诗 _pop=0 且 id 最小）
  authors.json 李渔 4→6 篇，移到 count=6 段末（全表仍按篇数降序）
  meta.json    蒙学 count 122→124、mc 301→303、genres 加笠翁对韵、
               desc 加书名、cats 清诗 64425→64427、built 改今日
  pop.json     db（朝代字节）351301/351302 置为“清”的编号；b（热度）不动（新诗为 0）
  i/*.json     按 index.py 分词（标题单字 ^ 前缀 + 双字组；正文双字组），
               把新 id 插入各 token 的倒排（解码→有序插入→重编码）
改前所有文件先备份到 build/consist/site-patch-20261130/。
用法：python3 tools/patch_site_liyuweng.py [--verify-only]
"""
import base64
import collections
import hashlib
import json
import os
import re
import shutil
import sys
import zlib

import opencc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'app', 'site', 'data')
REPO = '/home/hatch/workspace/work/classics/清诗/笠翁对韵.json'
BACKUP = os.path.join(ROOT, 'build', 'consist', 'site-patch-20261130')
IDS = {'上卷': 351301, '下卷': 351302}
AUTHOR_KEY = 163          # 李渔在 a/163.json（authors.json 第 4 列）
AB = ('《笠翁对韵》是清代李渔所著的韵文启蒙读物，按韵分编，包罗天文、地理、'
      '花木、鸟兽、人物、器物等的虚实应对，声韵协调，琅琅上口，从中得到'
      '语音、词汇、修辞的训练。')
TODAY = '2026-11-30'

CJK = re.compile(r'[\u3400-\u9fff]+')
B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'


def J(p):
    return json.load(open(os.path.join(DATA, p), encoding='utf-8'))


def dump(p, obj):
    with open(os.path.join(DATA, p), 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))


def backup(p):
    dst = os.path.join(BACKUP, p)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if not os.path.exists(dst):
        shutil.copy2(os.path.join(DATA, p), dst)


def enc(a):
    """tools/index.py 的倒排编码：差分 + 5bit 变长（A-Za-z0-9-_，高位 32 为续位）。"""
    d = [a[0]] + [a[i] - a[i - 1] for i in range(1, len(a))]
    out = []
    for v in d:
        while v >= 32:
            out.append(B64[32 | (v & 31)])
            v >>= 5
        out.append(B64[v])
    return ''.join(out)


def dec(s):
    """app.js decode() 的 Python 版。"""
    b64i = {c: i for i, c in enumerate(B64)}
    out = []
    v = sh = acc = 0
    for ch in s:
        d = b64i[ch]
        v |= (d & 31) << sh
        if d & 32:
            sh += 5
        else:
            acc += v
            out.append(acc)
            v = sh = 0
    return out


def tokens(title, paras):
    """tools/index.py 的分词：标题单字 ^ 前缀 + 双字组；正文双字组。"""
    seen = set()
    for seg in CJK.findall(title):
        for ch in seg:
            seen.add('^' + ch)
        for k in range(len(seg) - 1):
            seen.add(seg[k:k + 2])
    for p in paras:
        for seg in CJK.findall(p):
            for k in range(len(seg) - 1):
                seen.add(seg[k:k + 2])
    return seen


def main():
    verify_only = '--verify-only' in sys.argv
    repo = json.load(open(REPO, encoding='utf-8'))
    assert repo['author'] == '李渔' and repo['dynasty'] == '清'
    chs = {c['chapter']: c['paragraphs'] for c in repo['chapters']}
    assert set(chs) == {'上卷', '下卷'} and all(len(v) == 315 for v in chs.values())
    # 正文须与 load.py 的 t2s 结果一致（仓库号称全简体，实测有无繁体都以转换为准）
    cc = opencc.OpenCC('t2s')  # 本机装的是 opencc-python-reimplemented，配置名不带 .json
    paras = {}
    for ch, ps in chs.items():
        conv = [cc.convert(p) for p in ps]
        if conv != ps:
            print(f'  note: {ch} 有 {sum(1 for a, b in zip(ps, conv) if a != b)} 段繁转简')
        paras[ch] = conv

    # ---- 预检：编码与 crc32 分片必须与线上一致，否则一律不写
    i0 = J('i/%d.json' % (zlib.crc32('天对'.encode()) % 512))
    assert '天对' in i0, 'crc32 分片与线上不一致，停'
    sample_tok, sample_code = next(iter(i0.items()))
    assert enc(dec(sample_code)) == sample_code, '倒排编解码不互逆，停'
    p702 = J('p/702.json')
    assert len(p702) == 301 and p702[300][0].startswith('文字蒙求'), 'p/702 结构与预期不符，停'
    s175 = J('s/175.json')
    assert len(s175) == 2000 and s175[1301] is None and s175[1302] is None, 's/175 空位已被占，停'
    a163 = J('a/163.json')
    li = a163['清|李渔']
    assert len(li['L']) == 4, '李渔已有 %d 篇，停' % len(li['L'])
    if li['L'][0][0] == IDS['上卷']:
        print('already patched, nothing to do')
        return
    assert li['L'][0][0] > IDS['下卷'], '李渔 L 表首条 id 小于新 id，停'

    if verify_only:
        print('preflight ok')
        return

    os.makedirs(BACKUP, exist_ok=True)
    new_recs = {}
    for ch in ('上卷', '下卷'):
        nid = IDS[ch]
        title = '笠翁对韵·' + ch
        new_recs[nid] = {
            'row': [title, '李渔', '笠翁对韵', paras[ch], {'ab': AB}, AUTHOR_KEY, '清'],
            'stub': [title, '李渔', paras[ch][0][:26], '笠翁对韵'],
            'L': [nid, title, paras[ch][0][:16]],
            'tokens': tokens(title, paras[ch]),
        }

    # 1. p/702.json：位置 301、302（id 351301、351302）
    backup('p/702.json')
    p702.append(new_recs[351301]['row'])
    p702.append(new_recs[351302]['row'])
    assert len(p702) == 303
    dump('p/702.json', p702)

    # 2. s/175.json：位置 1301、1302
    backup('s/175.json')
    s175[1301] = new_recs[351301]['stub']
    s175[1302] = new_recs[351302]['stub']
    dump('s/175.json', s175)

    # 3. a/163.json：李渔 L 表前置
    backup('a/163.json')
    li['L'] = [new_recs[351301]['L'], new_recs[351302]['L']] + li['L']
    dump('a/163.json', a163)

    # 4. authors.json：李渔 4→6，移到 count=6 段末
    backup('authors.json')
    authors = J('authors.json')
    li_idx = next(i for i, e in enumerate(authors) if e[0] == '李渔' and e[1] == '清')
    ent = authors.pop(li_idx)
    assert ent[2] == 4 and ent[3] == AUTHOR_KEY
    ent[2] = 6
    six_end = max(i for i, e in enumerate(authors) if e[2] == 6)
    authors.insert(six_end + 1, ent)
    assert all(authors[i][2] >= authors[i + 1][2] for i in range(len(authors) - 1))
    dump('authors.json', authors)

    # 5. meta.json
    backup('meta.json')
    meta = J('meta.json')
    meng = next(c for c in meta['colls'] if c['code'] == 'mengxue')
    assert meng['count'] == 122 and meng['mc'] == 301
    meng['count'] = 124
    meng['mc'] = 303
    meng['genres'].append(['笠翁对韵', 351301, 2])
    assert '笠翁对韵' not in meng['desc']
    meng['desc'] = meng['desc'].replace('文字蒙求等传统启蒙读物', '文字蒙求、笠翁对韵等传统启蒙读物')
    cats = dict(meta['cats']['cats'])
    assert cats['清诗'] == 64425
    meta['cats']['cats'] = [[k, v + 2 if k == '清诗' else v] for k, v in meta['cats']['cats']]
    # /about 取 cats.total（不是 cats 各项的和），不更新会与首页（colls 的和）自相矛盾
    meta['cats']['total'] = sum(v for _, v in meta['cats']['cats'])
    meta['built'] = TODAY
    assert sum(c['count'] for c in meta['colls']) == 785949
    assert sum(v for _, v in meta['cats']['cats']) == 785949
    assert meta['cats']['total'] == 785949
    dump('meta.json', meta)

    # 6. pop.json：db 朝代字节（b 热度不动，新诗为 0）
    backup('pop.json')
    pop = J('pop.json')
    dl = pop['dl']
    di = {d: i for i, d in enumerate(dl)}
    db = bytearray(base64.b64decode(pop['db']))
    b = base64.b64decode(pop['b'])
    assert len(db) == len(b) == meta['total_ids'] == 948750
    assert db[351301] == 0 and db[351302] == 0
    db[351301] = di['清']
    db[351302] = di['清']
    pop['db'] = base64.b64encode(bytes(db)).decode()
    dump('pop.json', pop)

    # 7. i/*.json：倒排
    all_toks = collections.defaultdict(set)  # token -> {site ids}
    for nid, r in new_recs.items():
        for t in r['tokens']:
            all_toks[t].add(nid)
    by_shard = collections.defaultdict(dict)
    for t, ids in all_toks.items():
        by_shard[zlib.crc32(t.encode()) % 512][t] = ids
    print(f'tokens: {len(all_toks)}, shards touched: {len(by_shard)}')
    for sh, mp in sorted(by_shard.items()):
        p = f'i/{sh}.json'
        backup(p)
        obj = J(p)
        for t, ids in mp.items():
            cur = dec(obj[t]) if t in obj else []
            assert not (set(ids) & set(cur)), f'{t} 已含新 id'
            obj[t] = enc(sorted(set(cur) | ids))
        dump(p, obj)

    print('patched: p/702 +2, s/175 +2, 李渔 4→6, meta 785949, index tokens %d' % len(all_toks))
    print('backup in', BACKUP)


if __name__ == '__main__':
    main()
