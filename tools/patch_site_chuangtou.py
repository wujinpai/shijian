#!/usr/bin/env python3
"""站点数据手术式补丁：修正「床床屋漏」→「床头屋漏」（5 首），并给增广贤文·上集
加「偏逢」异文检索。

背景：整库重建跑不起来（shici-data 与 build/corpus.json、bios.json 已不在本机），
改按 tools/emit.py 与 tools/index.py 的规则手术式补丁（仿 patch_site_liyuweng.py）。
幂等：已打过补丁时直接退出。

事实（2026-11-30 20:2x 实测）：
  床床是上游错字：杜甫《茅屋为秋风所破歌》原句为「床头屋漏无干处」，
  王安石、吴藻、叶颙、黄浚四首引用/化用此句时也跟着错了。仓库与数据库已改完
  （classics 2732e8f4；DB api_sync upd 5，床床 0、床头 5）。
  注意：仓库里「床床」另有 12 处其他语境（如屋漏床床、床床避漏），不是这句，
  本次不动；站点 token 床床共 22 条 id，只摘掉下面 5 首，其余保留。
  偏逢异文：增广贤文·上集正文仍为「屋漏更遭连夜雨」（仓库已加 annotations 注，
  DB 的 works_fts 已追加异文 grams），本站只给 351294 的倒排加
  漏偏/偏逢/逢连 三个双字组，正文不动。

改动清单：
  p/100.json  pos 360（50360 茅屋为秋风所破歌）：床床→床头
  p/249.json  pos 144（124644 王安石）：床床→床头
  p/1525.json pos 8（762508 吴藻水调歌头）：床床→床头
  p/742.json  pos 73（371073 黄浚六月三日大雨有怀）：床床→床头
  p/896.json  pos 26（448026 叶颙苦雨叹）：床床→床头
  i/319.json  床床：摘掉 5 首 id（其余 17 条保留）
  i/98.json   床屋：摘掉 5 首 id（其余 4 条保留）
  i/331.json  床头：加入 5 首 id（有序插入）
  i/19.json   头屋：加入 5 首 id（有序插入）
  i/436.json  漏偏：加入 351294
  i/381.json  偏逢：加入 351294
  i/473.json  逢连：加入 351294
  s/ stub 不含床床，无需改；authors/meta/pop 不变（篇数、朝代均未变）。
改前所有文件先备份到 build/consist/site-patch-20261130b/。
用法：python3 tools/patch_site_chuangtou.py [--verify-only]
"""
import bisect
import json
import os
import shutil
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'app', 'site', 'data')
BACKUP = os.path.join(ROOT, 'build', 'consist', 'site-patch-20261130b')

B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'

# 站内 id → (p 文件， 位置）
FIX = {
    50360: ('p/100.json', 360),
    124644: ('p/249.json', 144),
    762508: ('p/1525.json', 8),
    371073: ('p/742.json', 73),
    448026: ('p/896.json', 26),
}
IDS5 = sorted(FIX)
VARIANT_ID = 351294  # 增广贤文·上集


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
    """tools/index.py 的倒排编码：差分 + 5bit 变长。"""
    d = [a[0]] + [a[i] - a[i - 1] for i in range(1, len(a))]
    out = []
    for v in d:
        while v >= 32:
            out.append(B64[32 | (v & 31)])
            v >>= 5
        out.append(B64[v])
    return ''.join(out)


def dec(s):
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


def shard(tok):
    return 'i/%d.json' % (zlib.crc32(tok.encode()) % 512)


def token_ids(tok):
    d = J(shard(tok))
    assert tok in d, 'token %s 不在索引里' % tok
    return d, dec(d[tok])


def set_token(d, tok, ids):
    assert ids == sorted(ids) and len(ids) == len(set(ids)), '倒排须严格递增去重：%s' % tok
    assert enc(dec(enc(ids))) == enc(ids), '编解码不互逆：%s' % tok
    d[tok] = enc(ids)


def is_patched():
    """幂等检查：5 条正文已无床床，且 token 已反映新旧。"""
    for sid, (f, pos) in FIX.items():
        r = J(f)[pos]
        if any('床床' in p for p in r[3]):
            return False
    _, cc = token_ids('床床')
    if any(i in cc for i in IDS5):
        return False
    _, ct = token_ids('床头')
    if not all(i in ct for i in IDS5):
        return False
    for tok in ('漏偏', '偏逢', '逢连'):
        _, ids = token_ids(tok)
        if VARIANT_ID not in ids:
            return False
    return True


def verify():
    """打完补丁后的校验：正文、倒排、搜索模拟、旧数据零改动（除清单内文件）。"""
    errs = []
    # 1. 正文
    for sid, (f, pos) in FIX.items():
        r = J(f)[pos]
        if any('床床' in p for p in r[3]):
            errs.append('%d 正文仍有床床' % sid)
        if not any('床头屋漏' in p for p in r[3]):
            errs.append('%d 正文无床头屋漏' % sid)
    # 2. 倒排
    _, cc = token_ids('床床')
    if any(i in cc for i in IDS5):
        errs.append('床床 token 仍含已修 id')
    _, cw = token_ids('床屋')
    if any(i in cw for i in IDS5):
        errs.append('床屋 token 仍含已修 id')
    _, ct = token_ids('床头')
    if not all(i in ct for i in IDS5):
        errs.append('床头 token 缺 id')
    _, hr = token_ids('头屋')
    if not all(i in hr for i in IDS5):
        errs.append('头屋 token 缺 id')
    for tok in ('漏偏', '偏逢', '逢连'):
        _, ids = token_ids(tok)
        if VARIANT_ID not in ids:
            errs.append('%s 缺 351294' % tok)
    # 3. 搜索模拟：查整句的双字组交集
    def search(phrase):
        toks = [phrase[i:i + 2] for i in range(len(phrase) - 1)]
        sets = []
        for t in toks:
            _, ids = token_ids(t)
            sets.append(set(ids))
        return set.intersection(*sets) if sets else set()
    if VARIANT_ID not in search('屋漏偏逢连夜雨'):
        errs.append('搜 屋漏偏逢连夜雨 未命中 351294')
    if VARIANT_ID not in search('屋漏更遭连夜雨'):
        errs.append('搜 屋漏更遭连夜雨 未命中 351294')
    hit = search('床头屋漏无干处')
    if not {50360, 124644} <= hit:
        errs.append('搜 床头屋漏无干处 未命中杜甫/王安石：%s' % sorted(hit))
    if 448026 in hit or 762508 in hit or 371073 in hit:
        errs.append('搜 床头屋漏无干处 误命中非整句诗：%s' % sorted(hit))
    # 4. 床床 token 其余 17 条还在（没误删）
    if len(cc) != 17:
        errs.append('床床 token 剩余 %d 条，预期 17' % len(cc))
    if len(cw) != 4:
        errs.append('床屋 token 剩余 %d 条，预期 4' % len(cw))
    if errs:
        print('VERIFY FAIL:')
        for e in errs:
            print('  -', e)
        return False
    print('verify PASS：5 条正文已是床头；床床/床屋已摘 5 首（余 17/4）；'
          '床头/头屋已加 5 首；偏逢三 token 已含 351294；'
          '搜 屋漏偏逢连夜雨 / 床头屋漏无干处 均命中')
    return True


def main():
    verify_only = '--verify-only' in sys.argv
    # ---- 预检：编码与 crc32 分片必须与线上一致，否则一律不写
    i0 = J(shard('屋漏'))
    assert '屋漏' in i0 and 351294 in dec(i0['屋漏']), 'crc32 分片与线上不一致，停'
    sample_tok, sample_code = next(iter(i0.items()))
    assert enc(dec(sample_code)) == sample_code, '倒排编解码不互逆，停'
    for sid, (f, pos) in FIX.items():
        r = J(f)[pos]
        n = sum(p.count('床床') for p in r[3])
        assert n == 1, '%s（%s pos %d）含床床 %d 处，预期 1，停' % (r[0], f, pos, n)
    if is_patched():
        print('already patched, nothing to do')
        sys.exit(0 if verify() else 1)
    if verify_only:
        print('preflight ok（未打补丁）')
        return
    os.makedirs(BACKUP, exist_ok=True)
    # 1. p/ 正文：床床→床头
    touched_p = set()
    for sid, (f, pos) in FIX.items():
        backup(f)
        p = J(f)
        r = p[pos]
        r[3] = [para.replace('床床', '床头') for para in r[3]]
        dump(f, p)
        touched_p.add(f)
        print('  %s pos %d（%d %s）：床床→床头' % (f, pos, sid, r[0]))
    # 2. i/ 倒排
    def upd_token(tok, remove=(), add=()):
        f = shard(tok)
        backup(f)
        d, ids = token_ids(tok)
        for i in remove:
            assert i in ids, '%s 不含 %d，停' % (tok, i)
            ids.remove(i)
        for i in add:
            assert i not in ids, '%s 已含 %d，停' % (tok, i)
            bisect.insort(ids, i)
        set_token(d, tok, ids)
        dump(f, d)
        print('  %s %s：%s' % (f, tok, ('去 ' + ','.join(map(str, remove)) if remove else '') +
              ('加 ' + ','.join(map(str, add)) if add else '')))
    upd_token('床床', remove=IDS5)
    upd_token('床屋', remove=IDS5)
    upd_token('床头', add=IDS5)
    upd_token('头屋', add=IDS5)
    for tok in ('漏偏', '偏逢', '逢连'):
        upd_token(tok, add=[VARIANT_ID])
    print('patched files: p: %s; i shards: 319/98/331/19/436/381/473' % sorted(touched_p))
    if not verify():
        sys.exit(1)


if __name__ == '__main__':
    main()
