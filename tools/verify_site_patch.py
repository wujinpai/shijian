#!/usr/bin/env python3
"""验证 tools/patch_site_liyuweng.py 的结果（只读，不改文件）。
检查：旧数据零改动（除预期文件）、新记录正确、索引可解码且含新 id、
前端 poem()/stub()/author() 的查找路径能取到新旧记录。
用法：python3 tools/verify_site_patch.py
"""
import base64
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from patch_site_liyuweng import DATA, BACKUP, IDS, dec, enc  # noqa: E402

fails = []


def check(name, cond, detail=''):
    print(('PASS' if cond else 'FAIL'), name, detail)
    if not cond:
        fails.append(name)


def J(p):
    return json.load(open(os.path.join(DATA, p), encoding='utf-8'))


def B(p):
    return json.load(open(os.path.join(BACKUP, p), encoding='utf-8'))


# ---- 1. 改动文件清单与旧数据零改动
changed = []
for root, _, files in os.walk(BACKUP):
    for f in files:
        changed.append(os.path.relpath(os.path.join(root, f), BACKUP))
expected = {'p/702.json', 's/175.json', 'a/163.json', 'authors.json', 'meta.json', 'pop.json'}
i_changed = {c for c in changed if c.startswith('i/')}
check('changed files = expected + i/ shards',
      set(changed) - i_changed == expected and len(i_changed) > 0,
      f'total {len(changed)} files, i/ shards {len(i_changed)}')
# i/ 分片：只解码本次改动的 token（全量解码太慢）；未动 token 须逐字相同
import zlib  # noqa: E402
import opencc  # noqa: E402
from patch_site_liyuweng import tokens as _tokens  # noqa: E402
_repo = json.load(open('/home/hatch/workspace/work/classics/清诗/笠翁对韵.json', encoding='utf-8'))
_cc = opencc.OpenCC('t2s')
_changed = {}  # token -> {site ids}
for _ch, _nid in (('上卷', 351301), ('下卷', 351302)):
    _paras = [_cc.convert(p) for p in next(c['paragraphs'] for c in _repo['chapters'] if c['chapter'] == _ch)]
    for _t in _tokens('笠翁对韵·' + _ch, _paras):
        _changed.setdefault(_t, set()).add(_nid)
_by_shard = {}
for _t in _changed:
    _by_shard.setdefault(zlib.crc32(_t.encode()) % 512, set()).add(_t)
for c in sorted(i_changed):
    old, new = B(c), J(c)
    sh = int(c.split('/')[1].split('.')[0])
    ch_here = _by_shard.get(sh, set())
    ok = True
    for t, code in old.items():
        if t not in ch_here:
            if new.get(t) != code:
                ok = False
                break
        else:
            d_old, d_new = dec(code), dec(new[t])
            if d_new != sorted(set(d_old) | _changed[t]) or enc(d_new) != new[t]:
                ok = False
                break
    if ok:
        for t, code in new.items():
            if t not in old:
                if t not in ch_here or dec(code) != sorted(_changed[t]) or enc(dec(code)) != code:
                    ok = False
                    break
    check(f'i/ shard intact: {c}', ok)
    if not ok:
        break

# ---- 2. p/702 新记录
p702 = J('p/702.json')
check('p/702 len 303', len(p702) == 303)
for ch, nid in (('上卷', 351301), ('下卷', 351302)):
    r = p702[nid - 351000]
    check(f'p/702 id {nid} title', r[0] == '笠翁对韵·' + ch, r[0])
    check(f'p/702 id {nid} author/genre/key/dyn',
          r[1] == '李渔' and r[2] == '笠翁对韵' and r[5] == 163 and r[6] == '清')
    check(f'p/702 id {nid} paras 315', len(r[3]) == 315)
    check(f'p/702 id {nid} ab', 'ab' in r[4] and '李渔' in r[4]['ab'] and 'f' not in r[4])
check('p/702 旧记录未动', p702[:301] == B('p/702.json'))
# 前端 poem() 模拟
for nid, title in ((351301, '笠翁对韵·上卷'), (351302, '笠翁对韵·下卷'),
                   (351231, '声律启蒙·一 东'), (351294, '增广贤文·上集'), (0, '关雎')):
    k, rel = nid // 500, nid % 500
    shard = J(f'p/{k}.json')
    check(f'poem({nid})', shard[rel][0] == title, shard[rel][0])

# ---- 3. s/175 stub
s175 = J('s/175.json')
for nid, title, first in ((351301, '笠翁对韵·上卷', '天对地，雨对风。'),
                          (351302, '笠翁对韵·下卷', '寒对暑，日对年。')):
    st = s175[nid - 350000]
    check(f'stub({nid})', st == [title, '李渔', first, '笠翁对韵'], str(st))
check('s/175 其余未动',
      [x for i, x in enumerate(s175) if i not in (1301, 1302)] ==
      [x for i, x in enumerate(B('s/175.json')) if i not in (1301, 1302)])

# ---- 4. 作者
a163 = J('a/163.json')
li = a163['清|李渔']
check('李渔 L 6 篇', len(li['L']) == 6, str(len(li['L'])))
check('李渔 L 前两条是新章',
      li['L'][:2] == [[351301, '笠翁对韵·上卷', '天对地，雨对风。'],
                    [351302, '笠翁对韵·下卷', '寒对暑，日对年。']])
authors = J('authors.json')
ent = next(e for e in authors if e[0] == '李渔' and e[1] == '清')
check('authors.json 李渔 6 篇', ent[2] == 6 and ent[3] == 163)
check('authors.json 仍按篇数降序', all(authors[i][2] >= authors[i + 1][2] for i in range(len(authors) - 1)))
check('authors.json 总数 30432', len(authors) == 30432)

# ---- 5. meta.json
meta = J('meta.json')
meng = next(c for c in meta['colls'] if c['code'] == 'mengxue')
check('meta 蒙学 count/mc', meng['count'] == 124 and meng['mc'] == 303)
check('meta 蒙学 genres 含笠翁对韵', ['笠翁对韵', 351301, 2] in meng['genres'])
check('meta desc 含笠翁对韵', '笠翁对韵' in meng['desc'])
check('meta coll 总数 785949', sum(c['count'] for c in meta['colls']) == 785949)
check('meta cats 总数 785949', sum(v for _, v in meta['cats']['cats']) == 785949)
check('meta cats 清诗 64427', dict(meta['cats']['cats'])['清诗'] == 64427)
check('meta built 今日', meta['built'] == '2026-11-30', meta['built'])
check('meta psplit 未变', meta['psplit'] == B('meta.json')['psplit'])

# ---- 6. pop.json
pop = J('pop.json')
old_pop = B('pop.json')
check('pop b 热度未变', pop['b'] == old_pop['b'])
db = base64.b64decode(pop['db'])
di = {d: i for i, d in enumerate(pop['dl'])}
check('pop db 朝代字节', db[351301] == di['清'] and db[351302] == di['清'])
check('pop db 其余未变',
      db[:351301] == base64.b64decode(old_pop['db'])[:351301] and
      db[351303:] == base64.b64decode(old_pop['db'])[351303:])

# ---- 7. 索引：前端搜索模拟
import zlib  # noqa: E402
for tok, expect in (('天对', 351301), ('对地', 351301), ('雨对', 351301),
                    ('寒对', 351302), ('笠翁', 351301), ('笠翁', 351302),
                    ('^笠', 351301), ('^笠', 351302), ('上卷', 351301), ('下卷', 351302)):
    sh = zlib.crc32(tok.encode()) % 512
    ids = dec(J(f'i/{sh}.json').get(tok, ''))
    check(f'index {tok} 含 {expect}', expect in ids)
# 查询“天对地”= 天对 ∩ 对地
def post(tok):
    sh = zlib.crc32(tok.encode()) % 512
    return dec(J(f'i/{sh}.json').get(tok, ''))
inter = sorted(set(post('天对')) & set(post('对地')))
check('搜索“天对地”命中上卷', 351301 in inter, str(inter[:5]))
# 与新章无关的 token 不含新 id
check('无关 token 不含新 id', 351301 not in post('关关') and 351302 not in post('关关'))

print()
print('FAILURES:', fails if fails else 'none — all checks passed')
sys.exit(1 if fails else 0)
