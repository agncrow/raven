#!/usr/bin/env python3
"""A flow run survives the worker that ran it, across processes, in both
modes. Workers (tests/flow/worker.co) reach the runs through a Magpie door
(tests/flow/door.co: a log has one writing process, and the door is it).
A run of three journaled steps is started; worker A claims it, makes step
1, makes step 2's effect and is killed by SIGKILL inside step 2, before the
journal holds it completed. Worker B waits out A's lease, claims the run,
answers step 1 from the journal (no effect of B's for it), makes steps 2
and 3 again, and completes the run with the squares. Each program runs
under `crow run -i`, and built (the dev profile) as a binary. Needs a
Magpie checkout beside this one (../magpie) or the one MAGPIE names.
Standard library only.

Usage: python3 tests/flow.py [path to crow]   (exits 1 on any failure)"""
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PACKAGES = os.path.join(ROOT, 'packages')
MAGPIE = os.path.abspath(os.environ.get('MAGPIE', os.path.join(ROOT, '..', 'magpie')))
CROW = os.path.abspath(shutil.which(sys.argv[1] if len(sys.argv) > 1 else 'crow') or sys.argv[1])
TOP = tempfile.mkdtemp(prefix='raven-flow-')
LEASE_MS = 1500
failures = []


def check(name, ok, detail=''):
    if ok:
        print(f'  ok    {name}', flush=True)
    else:
        failures.append(name)
        print(f'  FAIL  {name}\n        {detail}', flush=True)


def fresh(name):
    d = tempfile.mkdtemp(prefix=f'{name}-', dir=TOP)
    os.makedirs(os.path.join(d, 'crow_modules'))
    for p in ('flow', 'journal', 'llm', 'routing', 'mcp'):
        os.symlink(os.path.join(PACKAGES, p), os.path.join(d, 'crow_modules', p))
    os.symlink(os.path.join(MAGPIE, 'packages', 'magpie'), os.path.join(d, 'crow_modules', 'magpie'))
    for f in ('door.co', 'worker.co'):
        shutil.copy(os.path.join(HERE, 'flow', f), d)
    return d


def free_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    port = s.getsockname()[1]
    s.close()
    return port


def wait_for(cond, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def port_open(port):
    try:
        socket.create_connection(('127.0.0.1', port), timeout=1).close()
        return True
    except OSError:
        return False


def run_mode(interpreted):
    m = 'interpreted' if interpreted else 'compiled'
    home = fresh(m)
    built = {}
    if not interpreted:
        env = dict(os.environ, CROW_BUILD_PROFILE='dev')
        for name in ('door', 'worker'):
            p = subprocess.run([CROW, 'build', f'{name}.co'], cwd=home, env=env, capture_output=True, text=True, timeout=1800)
            if p.returncode != 0:
                check(f'{m}: build {name}', False, (p.stdout + p.stderr)[-600:])
                return
            built[name] = os.path.join(home, name)

    def argv(name, *a):
        if interpreted:
            return [CROW, 'run', '-i', os.path.join(home, f'{name}.co'), *a]
        return [built[name], *a]

    def start(cwd, name, *a):
        return subprocess.Popen(argv(name, *a), cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, text=True)

    def run(cwd, name, *a):
        p = start(cwd, name, *a)
        out, err = p.communicate(timeout=600)
        return out.strip(), err.strip()[-600:]

    port = free_port()
    door = start(home, 'door', str(port))
    try:
        if not wait_for(lambda: port_open(port), 120):
            check(f'{m}: the door opens', False, door.stderr.read() if door.poll() is not None else '')
            return
        url = f'http://127.0.0.1:{port}/runs'
        a_dir = os.path.join(home, 'a')
        b_dir = os.path.join(home, 'b')
        os.makedirs(a_dir)
        os.makedirs(b_dir)
        out, err = run(home, 'worker', 'start', url, 'r1')
        check(f'{m}: the run is queued', out == 'started r1', out + err)
        a = start(a_dir, 'worker', 'work', url, 'a', '2', str(LEASE_MS))
        inside = wait_for(lambda: os.path.exists(os.path.join(a_dir, 'inside-a-2')), 300)
        check(f'{m}: worker A reaches step 2', inside, a.stderr.read() if a.poll() is not None else '')
        if not inside:
            os.killpg(a.pid, signal.SIGKILL)
            return
        os.killpg(a.pid, signal.SIGKILL)
        a.wait()
        out, err = run(b_dir, 'worker', 'work', url, 'b', '0', str(LEASE_MS))
        check(f'{m}: worker B drives the run once A\'s lease is out', out.endswith('b: drove 1 run'), out + err)
        made_a = sorted(f for f in os.listdir(a_dir) if f.startswith('effect-'))
        made_b = sorted(f for f in os.listdir(b_dir) if f.startswith('effect-'))
        check(f'{m}: A made steps 1 and 2 before it died', made_a == ['effect-a-1', 'effect-a-2'], str(made_a))
        check(f'{m}: B answers step 1 from the journal and makes 2 and 3', made_b == ['effect-b-2', 'effect-b-3'], str(made_b))
        out, err = run(home, 'worker', 'status', url, 'r1')
        check(f'{m}: the run completed with the squares', out == 'completed {"squares":[1,4,9]}', out + err)
    finally:
        try:
            os.killpg(door.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def main():
    if not os.path.isdir(os.path.join(MAGPIE, 'packages', 'magpie')):
        print('needs a Magpie checkout beside raven (../magpie), or MAGPIE naming one')
        sys.exit(1)
    modes = os.environ.get('FLOW_MODES', 'interpreted,compiled').split(',')
    for m in modes:
        run_mode(m == 'interpreted')
    shutil.rmtree(TOP, ignore_errors=True)
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
