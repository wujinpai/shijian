#!/usr/bin/env python3
"""修复 2026-11-30 apply 事故（只跑一次）：
- apply 用写死的 base=884767 插新行，撞上已有 id，INSERT OR REPLACE 覆掉了
  11 首旧诗（徐铉/王周/宋无/万楚/丘丹×2/义净/乔知之/元稹×3），又因
  近代诗/陈毅.json 与清诗/清词陈毅重复，插了 11 个陈毅副本。
修复：
  1. 删掉 884768-884780 的 13 行（笠翁对韵 2 章 + 陈毅副本 11 首）及索引
  2. 从 /tmp/api.db（apply 前快照）+ 仓库取回 11 首旧诗，原 id 恢复
  3. 笠翁对韵 2 章用全新 id（当前 max+1 起）重插
  4. 跑 rebuild_authors + 更新 meta
  5. 打印核对数
用法：REPO_READ=/home/hatch/workspace/work/classics python3 tools/repair_apply.py
"""
import json, os, sqlite3, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('REPO_READ', '/home/hatch/workspace/work/classics')
import tq
import api_sync
from api_sync import repo_rows, grams

LOST_IDS = [884768, 884769, 884770, 884771, 884774, 884775, 884776, 884777, 884778, 884779, 884780]
COLS = 'title, author_id, author, dynasty, era, kind, book, chapter, section, rhythmic, source, content, notes, famous'


def fts_del(i):
    return ("INSERT INTO works_fts(works_fts, rowid, title, body) SELECT 'delete', id, title, body FROM works_grams WHERE id=?", [i])


def tg(r):
    return grams(r['title'] if r['kind'] != '典籍' or r['title'] == r['book'] else r['book'] + '·' + r['title'])


def main():
    snap = sqlite3.connect('/tmp/api.db')
    lost = {r[0]: r for r in snap.execute(
        'select id,title,author,author_id,dynasty,famous,content from w where id in (%s)'
        % ','.join(str(i) for i in LOST_IDS))}
    assert len(lost) == 11, f'snapshot lost rows: {len(lost)}'
    Rr = repo_rows()
    # 1. 删掉 13 行问题行
    for nid in range(884768, 884781):
        tq.run([fts_del(nid), ('DELETE FROM works_grams WHERE id=?', [nid]),
                ('DELETE FROM works WHERE id=?', [nid])])
    print('deleted 13 bad rows')
    # 2. 恢复 11 首旧诗（字段以仓库为准，author_id/famous 以快照为准）
    by_key = {}
    for r in Rr:
        by_key.setdefault((r['author'], r['title']), []).append(r)
    restored = []
    for i in LOST_IDS:
        _id, title, author, aid, dyn, fa, content = lost[i]
        cands = [r for r in by_key.get((author, title), []) if r['content'] == content]
        if not cands:
            # 内容差标点时退到同作者同题同朝代
            cands = [r for r in by_key.get((author, title), []) if r['dynasty'] == dyn]
        if not cands:
            cands = by_key.get((author, title), [])
        assert cands, f'{author} {title}: no repo candidate'
        if len(cands) > 1:
            print(f'  warn: {author} {title} has {len(cands)} repo candidates, using first')
        r = dict(cands[0])
        r['author_id'] = aid  # 原行 author_id（快照为准）
        vals = [r['title'], r['author_id'], r['author'], r['dynasty'], r['era'], r['kind'],
                r['book'], r['chapter'], r['section'], r['rhythmic'], r['source'],
                r['content'], r['notes'], r['famous']]
        tq.run([('INSERT INTO works(id, ' + COLS + ') VALUES (?' + ',?' * 14 + ')', [i] + vals),
                ('INSERT INTO works_grams VALUES (?,?,?)', [i, tg(r), grams(r['content'])]),
                ("INSERT INTO works_fts(rowid, title, body) SELECT id, title, body FROM works_grams WHERE id=?", [i])])
        restored.append((i, title, author))
    print('restored 11:')
    for x in restored:
        print('  ', x)
    # 3. 笠翁对韵 2 章，全新 id
    mx = int(tq.q('select max(id) m from works')[0]['m'])
    li = [r for r in Rr if r.get('book') == '笠翁对韵']
    assert len(li) == 2, f'liyong rows: {len(li)}'
    aid = {(r['name'], r['era']): int(r['id']) for r in tq.q('select id, name, era from authors')}
    for n, r in enumerate(sorted(li, key=lambda x: x['chapter'])):
        nid = mx + 1 + n
        vals = [r['title'], aid[(r['author'], r['era'])], r['author'], r['dynasty'], r['era'],
                r['kind'], r['book'], r['chapter'], r['section'], r['rhythmic'], r['source'],
                r['content'], r['notes'], r['famous']]
        tq.run([('INSERT INTO works(id, ' + COLS + ') VALUES (?' + ',?' * 14 + ')', [nid] + vals),
                ('INSERT INTO works_grams VALUES (?,?,?)', [nid, tg(r), grams(r['content'])]),
                ("INSERT INTO works_fts(rowid, title, body) SELECT id, title, body FROM works_grams WHERE id=?", [nid])])
        print('  re-inserted 笠翁对韵', r['chapter'], 'as id', nid)
    # 4. 作者重建 + meta
    from author_rebuild import rebuild_authors
    rebuild_authors(tq.q, tq.run)
    tq.run([("UPDATE meta SET v=(SELECT count(*) FROM works) WHERE k='works'", []),
            ("UPDATE meta SET v=(SELECT json_group_array(json_object('era', era, 'kind', kind, 'n', n)) FROM (SELECT era, kind, count(*) n FROM works GROUP BY era, kind)) WHERE k='by_era'", [])])
    # 5. 核对
    print('works:', tq.q('select count(*) c from works')[0])
    print('famous:', tq.q('select count(*) c from works where famous=1')[0])
    print('陈毅 31492:', tq.q('select count(*) c from works where author_id=31492')[0])
    print('笠翁对韵:', tq.q("select count(*) c from works where book='笠翁对韵'")[0])
    print('meta works:', tq.q("select v from meta where k='works'")[0])
    print('REPAIR DONE')


if __name__ == '__main__':
    main()
