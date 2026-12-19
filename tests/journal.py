#!/usr/bin/env python3
"""The journal package across processes, in both modes. Worker programs in
processes of their own (tests/journal/worker.co) reach one journal through
a Magpie door (tests/journal/door.co): a log has one writing process, and
the door is it. Three checks, each against a door and a journal of its
own:

- a race: for each of ten runs, two workers read the run's header, wait
  for one signal, and claim the run from what they read; the first claim
  written wins and the fence refuses the other. One winner for each run,
  never two and never none, and the run's header names the winner.
- a killed worker: worker A completes two of a run's five calls and is
  killed (SIGKILL) inside its third, the call's effect made and its end
  unwritten. Worker B, started while A's lease still runs, waits it out,
  claims the run, answers calls 1 and 2 from the journal (their effects
  made once, by A), runs call 3 again and calls 4 and 5, and ends the run.
- a stalled worker: A stalls inside its second call past its lease, B takes
  the run over and ends it, and A, woken, writes its call's end: refused
  ("lease lost"). The journal holds nothing of A's after B's claim.

Each check runs interpreted (`crow run -i`) and compiled (each program
built once with the dev profile, then run as often as needed), the door
in the same mode as its workers. The journal is read back from the door
over HTTP. Magpie comes from the checkout beside this one (../magpie), or
from the one `MAGPIE` names: the journal package's own link to it is not
used, so the Magpie under test is this script's choice. Standard library
only.

With `--measure` it checks nothing and measures instead (tests/journal/
bench.co, built as a program ships, with `crow build`): a run's entries
written as the journal's fenced appends, as plain Magpie batches and as
puts synced once — into a directory of the writer's own, through a door,
and through a door by two writers at once — each run's entries read back
before and after a merge, an interpreted writer beside them, and what the
disk alone takes for each commit's two flushes (a file and its directory,
`F_FULLFSYNC` on macOS, which is what Crow's `flushed` does).

Usage: python3 tests/journal.py [path to crow] [--measure]   (exits 1 on any failure)"""
import concurrent.futures
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROGRAMS = os.path.join(HERE, 'journal')
JOURNAL = os.path.join(ROOT, 'packages', 'journal')
MAGPIE = os.path.abspath(os.environ.get('MAGPIE', os.path.join(ROOT, '..', 'magpie')))
MEASURE = '--measure' in sys.argv[1:]
CROW = ([a for a in sys.argv[1:] if not a.startswith('--')] or ['crow'])[0]
CROW_PATH = os.path.abspath(shutil.which(CROW) or CROW)
failures = []
printing = threading.Lock()
TOP = tempfile.mkdtemp(prefix='raven-journal-')
RACES = 10
# `JOURNAL_MODES=interpreted` (or `compiled`) runs the checks in one mode
MODES = [m == 'interpreted' for m in os.environ.get('JOURNAL_MODES', 'interpreted,compiled').split(',')]


def mode(interpreted):
    return 'interpreted' if interpreted else 'compiled'


def check(name, ok, detail=''):
    with printing:
        if ok:
            print(f'  ok    {name}', flush=True)
        else:
            failures.append(name)
            print(f'  FAIL  {name}\n        {detail}', flush=True)


def guarded(name, f, *args):
    """A check's own failure (an exception in this script) is a failure."""
    try:
        f(*args)
    except Exception as e:
        check(name, False, f'{type(e).__name__}: {e}')


def fresh(name):
    """A directory with the programs and their packages: the journal as an
    installed package would lie, its own Magpie the one under test."""
    d = tempfile.mkdtemp(prefix=f'{name}-', dir=TOP)
    package = os.path.join(d, 'crow_modules', 'journal')
    os.makedirs(os.path.join(package, 'crow_modules'))
    for f in ('main.co', 'crowfile'):
        os.symlink(os.path.join(JOURNAL, f), os.path.join(package, f))
    magpie = os.path.join(MAGPIE, 'packages', 'magpie')
    os.symlink(magpie, os.path.join(package, 'crow_modules', 'magpie'))
    os.symlink(magpie, os.path.join(d, 'crow_modules', 'magpie'))
    for f in os.listdir(PROGRAMS):
        if f.endswith('.co'):
            shutil.copy(os.path.join(PROGRAMS, f), d)
    return d


class Programs:
    """The three programs of one mode: run by `crow run -i`, or built once
    (the dev profile) and run as binaries — each from any directory, its
    files written where it runs."""

    def __init__(self, interpreted):
        self.interpreted = interpreted
        self.home = fresh(mode(interpreted))
        self.built = {}
        if not interpreted:
            env = dict(os.environ, CROW_BUILD_PROFILE='dev')
            for name in ('door', 'setup', 'worker'):
                p = subprocess.run([CROW_PATH, 'build', f'{name}.co'], cwd=self.home, env=env, capture_output=True, text=True, timeout=1800)
                binary = os.path.join(self.home, name)
                if p.returncode != 0 or not os.path.exists(binary):
                    raise RuntimeError(f'crow build {name}.co: {(p.stdout + p.stderr).strip()[-400:]}')
                self.built[name] = binary

    def argv(self, name, *args):
        if self.interpreted:
            return [CROW_PATH, 'run', '-i', os.path.join(self.home, f'{name}.co'), *args]
        return [self.built[name], *args]

    def start(self, cwd, name, *args):
        """A program started in a process group of its own, its output kept."""
        return subprocess.Popen(self.argv(name, *args), cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, text=True)

    def run(self, cwd, name, *args):
        p = self.start(cwd, name, *args)
        return finish(p, 600)


def finish(p, seconds):
    """A started program's output and the end of its errors, once it ends
    (ended, with its group, past `seconds`)."""
    try:
        out, err = p.communicate(timeout=seconds)
    except subprocess.TimeoutExpired:
        end_group(p)
        out, err = p.communicate()
        err += '\n(ended: past the time limit)'
    return out, err


def end_group(p, sig=signal.SIGKILL):
    try:
        os.killpg(p.pid, sig)
    except (ProcessLookupError, PermissionError):
        pass


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def wait_for_port(port, seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            socket.create_connection(('127.0.0.1', port), timeout=1).close()
            return True
        except OSError:
            time.sleep(0.05)
    return False


def wait_for_file(path, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if os.path.exists(path):
            return True
        time.sleep(0.02)
    return False


class Door:
    """A door serving one check's journal, in the check's mode."""

    def __init__(self, programs, d):
        self.port = free_port()
        self.process = programs.start(d, 'door', str(self.port))
        if not wait_for_port(self.port, 120):
            end_group(self.process)
            raise RuntimeError(f'the door did not listen on {self.port}: {finish(self.process, 5)[1][-300:]}')
        self.url = f'http://127.0.0.1:{self.port}/journal'

    def rows(self, run):
        """The run's rows as the door answers them: its entries, and its
        header as it stands (sequence 0)."""
        with urllib.request.urlopen(f'{self.url}/latest?upto=-1&lo={run}&hi={run}', timeout=30) as r:
            got = json.loads(r.read().decode())
        return sorted(got, key=lambda row: row['seq'])

    def history(self, run):
        """Every row the run was ever written as, its header's versions
        among them, in the order they were written."""
        with urllib.request.urlopen(f'{self.url}/lookup?on=run&equal={run}', timeout=30) as r:
            got = json.loads(r.read().decode())
        return sorted(got, key=lambda row: row['_pos'])

    def close(self):
        end_group(self.process)
        finish(self.process, 10)


def set_up(programs, d, door, runs):
    out, err = programs.run(d, 'setup', door.url, *runs)
    want = '\n'.join(['journal opened'] + [f'created {r}' for r in runs]) + '\n'
    if out != want:
        raise RuntimeError(f'the setup printed {out!r}: {err[-300:]}')


def race(programs):
    name = f'one of two racing workers claims each run ({mode(programs.interpreted)})'
    d = fresh('race')
    door = Door(programs, d)
    try:
        runs = [f'r{i}' for i in range(1, RACES + 1)]
        set_up(programs, d, door, runs)
        workers = []
        for run in runs:
            cwd = os.path.join(d, run)
            os.makedirs(cwd)
            for me in ('A', 'B'):
                workers.append((run, me, cwd, programs.start(cwd, 'worker', 'race', door.url, run, me)))
        for run, me, cwd, p in workers:
            if not wait_for_file(os.path.join(cwd, f'ready-{me}'), 300):
                raise RuntimeError(f'{me} of {run} never read its header: {finish(p, 5)}')
        # every worker holds the header it read: the signal goes out to all at once
        for run in runs:
            open(os.path.join(d, run, 'go'), 'w').close()
        said = {}
        for run, me, cwd, p in workers:
            out, err = finish(p, 300)
            said.setdefault(run, []).append(out.strip() or err.strip()[-200:])
        wrong = []
        for run in runs:
            lines = sorted(said[run])
            won = [line for line in lines if line.endswith(f': won {run} with token 1')]
            refused = [line for line in lines if line.endswith(f': run {run} was claimed by another worker first')]
            header = door.rows(run)[0]
            winner = won[0].split(':')[0] if len(won) == 1 else None
            if len(won) != 1 or len(refused) != 1 or header['owner'] != winner or header['token'] != 1 or header['status'] != 'running':
                wrong.append(f'{run}: {lines}, header {header}')
        check(name, not wrong, '; '.join(wrong))
    finally:
        door.close()


def journal_lines(rows):
    """The run's entries as lines, its header as it stands last."""
    lines = [f"{r['seq']} {r['event']} {r['call']} {r['owner']} {r['token']} {r['payload']}" for r in rows if r['seq'] > 0]
    h = rows[0]
    return lines, f"{h['status']} {h['owner']} {h['token']}"


def killed(programs):
    name = f'a worker killed inside a call leaves its run to another ({mode(programs.interpreted)})'
    d = fresh('killed')
    door = Door(programs, d)
    try:
        set_up(programs, d, door, ['k1'])
        a = programs.start(d, 'worker', 'work', door.url, 'k1', 'A', '8000', '5', '3')
        if not wait_for_file(os.path.join(d, 'inside-A-3'), 300):
            raise RuntimeError(f'A never reached its third call: {finish(a, 5)}')
        end_group(a)
        a_out, _ = finish(a, 10)
        b_out, b_err = programs.run(d, 'worker', 'work', door.url, 'k1', 'B', '8000', '5', '0')
        lines = b_out.splitlines()
        waited = lines[:1] == ['B: k1 is held by another worker: waiting']
        want = [
            'B: claimed k1 with token 2',
            'B: call 1 answered from the journal: 1',
            'B: call 2 answered from the journal: 4',
            'B: call 3 was begun and never ended: it runs again',
            'B: call 3 ran: 9',
            'B: call 4 ran: 16',
            'B: call 5 ran: 25',
            'B: finished k1',
        ]
        rows = door.rows('k1')
        entries, header = journal_lines(rows)
        want_entries = [
            '1 call.started 1 A 1 1', '2 call.completed 1 A 1 1',
            '3 call.started 2 A 1 2', '4 call.completed 2 A 1 4',
            '5 call.started 3 A 1 3',
            '6 call.started 3 B 2 3', '7 call.completed 3 B 2 9',
            '8 call.started 4 B 2 4', '9 call.completed 4 B 2 16',
            '10 call.started 5 B 2 5', '11 call.completed 5 B 2 25',
            '12 run.completed 0 B 2 squares of 1 to 5',
        ]
        effects = sorted(f for f in os.listdir(d) if f.startswith('effect-'))
        want_effects = ['effect-A-1', 'effect-A-2', 'effect-A-3', 'effect-B-3', 'effect-B-4', 'effect-B-5']
        # B claimed only once A's lease had run out: its claim written
        # (the header's `at`) after the end A's claim gave the lease
        claims = [r for r in door.history('k1') if r['seq'] == 0 and r['event'] == 'run.claimed']
        problems = []
        if [c['owner'] for c in claims] != ['A', 'B'] or claims[1]['at'] < claims[0]['until']:
            problems.append(f'the claims were {[(c["owner"], c["at"], c["until"]) for c in claims]}')
        if lines[1 if waited else 0:] != want:
            problems.append(f'B printed {lines}: {b_err[-300:]}')
        if entries != want_entries or header != 'done B 2':
            problems.append(f'the journal holds {entries}, header {header}')
        if effects != want_effects:
            problems.append(f'the effects made are {effects}')
        if 'call 3 ran' in a_out:
            problems.append(f'A printed {a_out!r}')
        check(name, not problems, '; '.join(problems))
    finally:
        door.close()


def stalled(programs):
    name = f'a worker stalled past its lease writes nothing once its run is taken over ({mode(programs.interpreted)})'
    d = fresh('stalled')
    door = Door(programs, d)
    try:
        set_up(programs, d, door, ['s1'])
        a = programs.start(d, 'worker', 'work', door.url, 's1', 'A', '8000', '4', '2')
        if not wait_for_file(os.path.join(d, 'inside-A-2'), 300):
            raise RuntimeError(f'A never reached its second call: {finish(a, 5)}')
        b_out, b_err = programs.run(d, 'worker', 'work', door.url, 's1', 'B', '60000', '4', '0')
        open(os.path.join(d, 'release'), 'w').close()
        a_out, a_err = finish(a, 300)
        rows = door.rows('s1')
        entries, header = journal_lines(rows)
        b_lines = b_out.splitlines()
        waited = b_lines[:1] == ['B: s1 is held by another worker: waiting']
        want_b = [
            'B: claimed s1 with token 2',
            'B: call 1 answered from the journal: 1',
            'B: call 2 was begun and never ended: it runs again',
            'B: call 2 ran: 4',
            'B: call 3 ran: 9',
            'B: call 4 ran: 16',
            'B: finished s1',
        ]
        want_a = [
            'A: claimed s1 with token 1',
            'A: call 1 ran: 1',
            'A: lease lost: run s1 was taken over after position 2',
        ]
        want_entries = [
            '1 call.started 1 A 1 1', '2 call.completed 1 A 1 1',
            '3 call.started 2 A 1 2',
            '4 call.started 2 B 2 2', '5 call.completed 2 B 2 4',
            '6 call.started 3 B 2 3', '7 call.completed 3 B 2 9',
            '8 call.started 4 B 2 4', '9 call.completed 4 B 2 16',
            '10 run.completed 0 B 2 squares of 1 to 4',
        ]
        effects = sorted(f for f in os.listdir(d) if f.startswith('effect-'))
        want_effects = ['effect-A-1', 'effect-A-2', 'effect-B-2', 'effect-B-3', 'effect-B-4']
        problems = []
        if b_lines[1 if waited else 0:] != want_b:
            problems.append(f'B printed {b_lines}: {b_err[-300:]}')
        if a_out.splitlines() != want_a:
            problems.append(f'A printed {a_out.splitlines()}: {a_err[-300:]}')
        if entries != want_entries or header != 'done B 2':
            problems.append(f'the journal holds {entries}, header {header}')
        if effects != want_effects:
            problems.append(f'the effects made are {effects}')
        check(name, not problems, '; '.join(problems))
    finally:
        door.close()


def in_mode(interpreted):
    """Every check in one mode, one after another (a lease is timed: two
    checks at once would only slow each other)."""
    try:
        programs = Programs(interpreted)
    except Exception as e:
        return check(f'the programs build ({mode(interpreted)})', False, f'{type(e).__name__}: {e}')
    guarded(f'race ({mode(interpreted)})', race, programs)
    guarded(f'killed ({mode(interpreted)})', killed, programs)
    guarded(f'stalled ({mode(interpreted)})', stalled, programs)


def sweep():
    """Whatever a program left running under this run's directory ended,
    and the directory removed."""
    try:
        found = subprocess.run(['pgrep', '-f', TOP], capture_output=True, text=True).stdout.split()
    except OSError:
        found = []
    for pid in found:
        try:
            os.kill(int(pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, ValueError):
            pass
    shutil.rmtree(TOP, ignore_errors=True)


def bench_said(out):
    """A bench run's lines read back: each step's count and seconds, and
    under `blocks` each block of 100 writes' seconds in order."""
    said = {'blocks': []}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == 'block':
            said['blocks'].append(float(parts[2]))
        elif len(parts) == 3:
            said[parts[0]] = (parts[1], float(parts[2]))
    return said


def disk_floor(d, n):
    """What the disk alone takes for one commit's flushes, `n` times: a
    small file written and flushed, linked into its name, its directory
    flushed — as Magpie's flush does, with the flush Crow's `flushed` uses
    (`F_FULLFSYNC` on macOS, `fsync` elsewhere)."""
    import fcntl
    def flush(fd):
        if hasattr(fcntl, 'F_FULLFSYNC'):
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
        else:
            os.fsync(fd)
    where = os.path.join(d, 'floor')
    os.makedirs(where)
    t = time.time()
    for i in range(n):
        part = os.path.join(where, f'.part-{i}')
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        os.write(fd, b'x' * 600)
        flush(fd)
        os.close(fd)
        os.link(part, os.path.join(where, f'{i:012}.batch'))
        os.unlink(part)
        dfd = os.open(where, os.O_RDONLY)
        flush(dfd)
        os.close(dfd)
    return time.time() - t


def measure():
    """The table `--measure` prints."""
    d = fresh('measure')
    for name in ('door', 'bench'):
        p = subprocess.run([CROW_PATH, 'build', f'{name}.co'], cwd=d, capture_output=True, text=True, timeout=3600)
        if p.returncode != 0 or not os.path.exists(os.path.join(d, name)):
            raise RuntimeError(f'crow build {name}.co: {(p.stdout + p.stderr).strip()[-400:]}')
    bench = os.path.join(d, 'bench')
    table = []

    def row(what, how, n, said):
        wrote = said.get('wrote', ('?', 0.0))[1]
        read = said.get('entries', ('?', 0.0))[1]
        merged = said.get('entries_merged', ('?', 0.0))[1]
        blocks = said.get('blocks', [])
        # (the first and last blocks of the run, then the block after its merge)
        first = 100 / blocks[0] if blocks else 0.0
        last = 100 / blocks[n // 100 - 1] if len(blocks) >= n // 100 > 0 else 0.0
        after = said.get('after_merge', ('?', 0.0))[1]
        table.append((what, how, n, wrote, n / wrote if wrote else 0.0, first, last, 100 / after if after else 0.0, read, merged))

    def own_dir(how, n, argv_of):
        where = tempfile.mkdtemp(prefix=f'{how}-', dir=d)
        p = subprocess.run(argv_of(os.path.join(where, 'journal'), f'm-{how}', str(n), how), cwd=d, capture_output=True, text=True, timeout=3600)
        return bench_said(p.stdout), p.stderr

    for how, n in (('append', 1000), ('batch', 1000), ('put', 5000)):
        said, err = own_dir(how, n, lambda *a: [bench, *a])
        row('compiled, its own directory', how, n, said)
    said, err = own_dir('append', 200, lambda *a: [CROW_PATH, 'run', '-i', os.path.join(d, 'bench.co'), *a])
    row('interpreted, its own directory', 'append', 200, said)

    class Built:
        interpreted = False
        def start(self, cwd, name, *args):
            return subprocess.Popen([os.path.join(d, name), *args], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, text=True)
    door = Door(Built(), d)
    try:
        for how, n in (('append', 500), ('batch', 500), ('put', 500)):
            p = subprocess.run([bench, door.url, f'd-{how}', str(n), how], cwd=d, capture_output=True, text=True, timeout=3600)
            row('compiled, through a door', how, n, bench_said(p.stdout))
        two = [subprocess.Popen([bench, door.url, f'two-{w}', '300', 'append'], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for w in 'ab']
        t = time.time()
        outs = [p.communicate(timeout=3600)[0] for p in two]
        both = time.time() - t
        for w, out in zip('ab', outs):
            row(f'compiled, through a door, writer {w} of two at once', 'append', 300, bench_said(out))
        table.append(('the two at once together (wall clock, with their starts)', 'append', 600, both, 600 / both, 0.0, 0.0, 0.0, 0.0, 0.0))
    finally:
        door.close()
    floor = disk_floor(d, 200)
    table.append(('the disk alone: a file and its directory flushed', '-', 200, floor, 200 / floor, 0.0, 0.0, 0.0, 0.0, 0.0))
    print('writes per second over the run, over its first and last hundred, and over a hundred more once the log is merged;')
    print('seconds to read the run back before and after the merge\n')
    print(f"{'writer':58} {'how':7} {'n':>5} {'seconds':>8} {'per second':>10} {'first 100':>9} {'last 100':>9} {'merged':>7} {'read':>7} {'read m.':>7}")
    for what, how, n, secs, rate, first, last, after, read, merged in table:
        print(f'{what:58} {how:7} {n:5} {secs:8.3f} {rate:10.1f} {first:9.1f} {last:9.1f} {after:7.1f} {read:7.3f} {merged:7.3f}')


def main():
    if not os.path.isdir(os.path.join(MAGPIE, 'packages', 'magpie')):
        print(f'needs a Magpie checkout beside raven (../magpie), or MAGPIE naming one: git clone https://github.com/agncrow/magpie ../magpie')
        sys.exit(1)
    if MEASURE:
        print(f'journal: what it costs ({CROW}, Magpie at {MAGPIE})\n', flush=True)
        try:
            measure()
        finally:
            sweep()
        return
    print(f'journal: workers in separate processes through a Magpie door, both modes ({CROW}, Magpie at {MAGPIE})\n', flush=True)
    start_at = time.time()
    try:
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            for job in [pool.submit(in_mode, interpreted) for interpreted in MODES]:
                job.result()
    finally:
        sweep()
    took = time.time() - start_at
    if failures:
        print(f'\n✗ {len(failures)} failed ({took:.1f}s)')
        sys.exit(1)
    print(f'\n✓ the journal holds across processes, in both modes ({took:.1f}s)')


if __name__ == '__main__':
    main()
