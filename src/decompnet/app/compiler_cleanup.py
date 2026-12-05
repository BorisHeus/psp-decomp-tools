"""Consolidate rare ROM compiler profiles only after exact byte verification."""
from __future__ import annotations

import copy
import logging
import re  # J23: the J19 hoist loaded re at module scope without ever importing it — the module was a

# NameError away at import (the compiler-cleanup and test-default routes 500'd on a real install)
from collections import Counter

from .. import toolchains
from ..network import NetworkError
from ..project import compiler_for

flog = logging.getLogger("decompdecomp")  # the file log (the `log` parameter stays the caller's console)
# -- the parse loops' patterns, compiled once where the module loads (one J19 site each) --
_RE19_FINDALL_1 = re.compile('\\b[A-Za-z_]\\w*\\b')  # J19: compiled at import (one shot), not once per row in the parse loops below



def profile(config):  # J31: the lane line lands
    """A compiler profile as the config holds it: its toolchain, its flags, paired."""
    return config['toolchain'], tuple(config.get('flags') or [])


def replace_range(config, start, end, target):
    """Override just this function, retaining the settings on either side."""
    kept = []
    for item in config.get('compiler_ranges', []):
        kept.extend(dict(item, start=low, end=high)
                    for low, high in ((item['start'], min(item['end'], start)), (max(item['start'], end), item['end']))
                    if low < high)  # J32: one extend carries the rows
    if target != profile(config['compiler']):
        kept.append({'start': start, 'end': end, 'toolchain': target[0], 'flags': list(target[1])})
    config['compiler_ranges'] = sorted(kept, key=lambda item: item['start'])


def cleanup(net, slug, log=print, source_profile=None):  # J31: the lane line lands
    """A project's compiler settings weighed against a chosen profile, its matches saved first."""
    net._rom_only(slug, 'compiler profile cleanup')
    if source_profile is None:
        raise NetworkError('Choose a compiler profile to compare with the project default.')
    check_cancel = getattr(log, 'check_cancel', lambda: None)
    # Check saved matches before changing their compiler settings.
    with net.progress.judging(slug):
        proj = net._project(slug)
        config = net.cfg(proj)
        proposed = copy.deepcopy(config)
        rows = net.store.all('SELECT * FROM functions WHERE project_id=? AND vram IS NOT NULL ORDER BY vram', proj['id'])
        addresses = Counter(fn['vram'] for fn in rows)
        starts = sorted(addresses)
        counts = Counter(profile(compiler_for(config, fn['vram'])) for fn in rows)
        default = profile(config['compiler'])
        if not isinstance(source_profile, dict) or not isinstance(source_profile.get('toolchain'), str) or not isinstance(source_profile.get('flags'), list) or not all(isinstance(flag, str) for flag in source_profile['flags']):
            raise NetworkError('Choose a compiler profile from the current list.')
        selected = profile(source_profile)
        if selected == default or selected not in counts:
            raise NetworkError('That non-default compiler profile is no longer in use. Refresh the list.')
        if toolchains.installed(default[0]) is None:
            raise NetworkError('Install the project default compiler before comparing this profile.')
        common = [default]
        candidates = [fn for fn in rows if fn['status'] == 'matched' and fn['matched_source']
                      and profile(compiler_for(config, fn['vram'])) != profile(config['compiler'])
                      and profile(compiler_for(config, fn['vram'])) == selected]
        changed, tested, skipped = [], 0, 0
        # # J49: the hot holes close (92nd patch): the busy lane answers from one claims join read
        # for the whole matched set, not a probe per candidate
        claimed_ids = {r['function_id'] for r in net.store.all(
            'SELECT c.function_id AS function_id FROM claims c JOIN functions f ON f.id=c.function_id '
            'WHERE f.project_id=?', proj['id'])}
        log(f'Checking all {len(candidates)} matched functions from the selected profile against the project default only.')
        # J52: the whole machine works (95th patch): the re-gate's judges ride the judge lanes
        # together (the compile slot gate still paces the compiles themselves) instead of one
        # function at a time, so the default's verification fills the machine
        work = []
        for index, fn in enumerate(candidates, 1):
            check_cancel()
            if addresses[fn['vram']] > 1 or fn['id'] in claimed_ids:
                skipped += 1
                log(f'{index}/{len(candidates)}: {fn["name"]} is busy or shares an overlay address; skipped.')
                continue
            own = profile(compiler_for(config, fn['vram']))
            for target in common:
                if target != own:
                    work.append((index, fn, target))
        moved = set()
        for (index, fn, target), ok in zip(
                work, net._judge_wide(work, lambda job: net._judge_with(
                    proj, job[1], job[2][0], list(job[2][1]), job[1]['matched_source'])[0])):
            check_cancel()
            log(f'{index}/{len(candidates)}: {fn["name"]} — {target[0]} {" ".join(target[1])}')
            tested += 1
            if ok and fn['id'] not in moved:
                moved.add(fn['id'])
                end = min([fn['vram'] + max(1, fn['size'])] + [v for v in starts if v > fn['vram']])
                replace_range(proposed, fn['vram'], end, target)
                changed.append({'function': fn['name'],
                                'from': list(profile(compiler_for(config, fn['vram']))), 'to': list(target)})
        check_cancel()
        # Redundant default overrides and adjoining identical ranges need no code change.
        compact = []
        for item in sorted(proposed.get('compiler_ranges', []), key=lambda r: r['start']):
            if profile(item) == profile(proposed['compiler']):
                continue
            if compact and compact[-1]['end'] == item['start'] and profile(compact[-1]) == profile(item):
                compact[-1]['end'] = item['end']
            else:
                compact.append(dict(item))
        proposed['compiler_ranges'] = compact
        if changed or proposed.get('compiler_ranges', []) != config.get('compiler_ranges', []):
            # Recheck every affected match and reject concurrent changes before the atomic commit.
            commit_config(net, proj, proposed, log)
            with net.store.tx() as db:
                net._event(db, proj['id'], None, 'compiler', f'Compiler cleanup moved {len(changed)} functions to more common settings; all affected matches verified.')
        after = {profile(compiler_for(proposed, fn['vram'])) for fn in rows}
        log(f'Cleanup complete: {len(changed)} functions moved; {len(counts)} → {len(after)} used profiles. Other functions keep their settings.')
        # J51: the quiet majors speak up (94th patch): the cleanup's outcome says itself in the
        # app's log, not only in the window that watched it
        flog.info('cleanup: %s: %d function(s) moved, %d profile(s) in use (was %d)',
                 proj['slug'], len(changed), len(after), len(counts))
        return {'changed': changed, 'tested': tested, 'skipped': skipped, 'profiles_before': len(counts), 'profiles_after': len(after), 'ranges_before': len(config.get('compiler_ranges', [])),
                'ranges_after': len(proposed.get('compiler_ranges', [])), 'unchanged': len(candidates) - len(changed) - skipped}


def commit_config(net, proj, proposed, log=print):
    """Verify affected functions against private settings before an atomic guarded commit."""
    import json

    before = net.cfg(proj)
    rows = net.store.all('SELECT * FROM functions WHERE project_id=? ORDER BY id', proj['id'])
    affected = [f for f in rows if compiler_for(before, f['vram']) != compiler_for(proposed, f['vram'])]
    trial = dict(proj) | {'config': json.dumps(proposed)}
    # A function compiles with its own unit's header or, without one, the project-wide header (unit '', network's
    # _context): a ROM import's functions carry units like 'main' but use the '' header, so that one is always watched.
    units = {fn['unit'] or '' for fn in affected} | {''}
    contexts = [tuple(r) for r in net.store.all('SELECT unit,version FROM context_versions WHERE project_id=? ORDER BY version', proj['id'])
                if r['unit'] in units]
    sources = [f['matched_source'] if f['status'] == 'matched' else net._source_of(f) for f in affected]
    referenced = set().union(*(set(_RE19_FINDALL_1.findall( source or '')) for source in sources))
    ranges = [(f['vram'], f['vram'] + (f['size'] or 0)) for f in affected if f['vram'] is not None]
    relevant = lambda row: row['name'] in referenced or any(start <= row['address'] < end for start, end in ranges)
    symbols = [tuple(r) for r in net.store.all('SELECT * FROM symbols WHERE project_id=? ORDER BY name', proj['id']) if relevant(r)]
    check_cancel = getattr(log, 'check_cancel', lambda: None)
    report = getattr(log, 'progress', lambda value: None)
    scores = {}
    # J52: the whole machine works (95th patch): the guarded commit's verification rides the judge
    # lanes together, every affected function judged at once; the refusal still answers the first
    # failure, in order, and the guard after it still reads the world before it commits
    def _verdict(fn):
        own = compiler_for(proposed, fn['vram'])
        source = fn['matched_source'] if fn['status'] == 'matched' else net._source_of(fn)
        return (own, net._judge_with(trial, fn, own['toolchain'], list(own['flags']), source)
                if source else (False, None, ''))

    for index, (fn, (own, (ok, diff, _))) in enumerate(zip(affected, net._judge_wide(affected, _verdict)), 1):
        check_cancel()
        if fn['status'] == 'matched' and not ok:
            raise NetworkError(f"{fn['name']} would no longer match. Keep its compiler settings and retry.")
        if fn['status'] == 'open':
            scores[fn['id']] = diff.score if diff is not None else None
        report({'done': index, 'total': len(affected), 'phase': 'Verifying compiler settings', 'function': fn['name']})
    check_cancel()
    with net.progress._project_lock(proj['slug']), net.store.tx() as db:
        current = json.loads(db.execute('SELECT config FROM projects WHERE id=?', (proj['id'],)).fetchone()['config'])
        latest = [db.execute('SELECT * FROM functions WHERE id=?', (fn['id'],)).fetchone() for fn in affected]
        headers = [tuple(r) for r in db.execute('SELECT unit,version FROM context_versions WHERE project_id=? ORDER BY version', (proj['id'],))
                   if r['unit'] in units]
        current_symbols = [tuple(r) for r in db.execute('SELECT * FROM symbols WHERE project_id=? ORDER BY name', (proj['id'],)) if relevant(r)]
        if (any(current.get(k) != before.get(k) for k in ('compiler', 'compiler_ranges', 'gp', 'big_endian', 'rom', 'platform'))
                or any(now is None or tuple(now) != tuple(fn) for fn, now in zip(affected, latest)) or headers != contexts
                or current_symbols != symbols):
            raise NetworkError('Code or settings changed during verification. Retry after the other work finishes.')
        # # J49: the hot holes close (92nd patch): the busy scan reads the claims join once for the
        # whole affected set, not one probe per function
        busy_ids = {r['fid'] for r in db.execute(
            'SELECT c.function_id AS fid FROM claims c JOIN functions f ON f.id=c.function_id WHERE f.project_id=?',
            (proj['id'],)).fetchall()}
        for fn in affected:
            if fn['status'] == 'open' and fn['id'] in busy_ids:
                raise NetworkError(f"An agent is working on {fn['name']}. Retry after it finishes.")
        current['compiler'] = proposed['compiler']
        current['compiler_ranges'] = proposed.get('compiler_ranges', [])
        db.execute('UPDATE projects SET config=? WHERE id=?', (json.dumps(current), proj['id']))
        # # J49: the hot holes close (92nd patch): the saved scores land in one executemany
        db.executemany('UPDATE functions SET best_score=?,seed=NULL WHERE id=?',
                       [(score, fid) for fid, score in scores.items()])
        net._event(db, proj['id'], None, 'compiler', 'Verified compiler profile changes saved')
    net.bump_generation(proj['id'])
    net.progress.sync(proj['slug'], force=True)
    # J51: the quiet majors speak up (94th patch): the guarded commit says itself in the app's
    # log (how many functions its new settings touch), not only in the events
    flog.info('cleanup: %s: compiler config committed, %d function(s) affected', proj['slug'], len(affected))


def saved_attempts(net, function_ids):
    """What commit_config overwrites for an open function (its score under the old compiler, its seed), kept so a
    failed apply can put it back with the old range."""
    rows = (net.store.one('SELECT id,best_score,seed FROM functions WHERE id=?', fid) for fid in function_ids)
    return {row['id']: (row['best_score'], row['seed']) for row in rows if row}


_SETTINGS_KEYS = ('compiler', 'compiler_ranges')  # J31: the shape sharpens


def restore_config(net, proj, previous, applied, attempts=None):
    """Undo our compiler range after a failed match without rejecting a new claim. `attempts` (saved_attempts) puts
    back the scores and seeds commit_config replaced: a score from a compiler the function no longer uses misleads
    agents, and the seed is their draft."""
    import json

    keys = _SETTINGS_KEYS
    with net.progress._project_lock(proj['slug']), net.store.tx() as db:
        row = db.execute('SELECT config FROM projects WHERE id=?', (proj['id'],)).fetchone()
        current = json.loads(row['config']) if row else None
        if current is None or any(current.get(key) != applied.get(key) for key in keys):
            raise NetworkError('Compiler settings changed during application. Review this function before retrying.')
        current.update({key: previous.get(key, [] if key == 'compiler_ranges' else None) for key in keys})
        db.execute('UPDATE projects SET config=? WHERE id=?', (json.dumps(current), proj['id']))
        # # J49: the hot holes close (92nd patch): the put-backs land in one executemany
        # (a function the apply matched after all keeps its new state)
        db.executemany("UPDATE functions SET best_score=?,seed=? WHERE id=? AND status='open'",
                       [(score, seed, fid) for fid, (score, seed) in (attempts or {}).items()])
    net.bump_generation(proj['id'])
    net.progress.sync(proj['slug'], force=True)
