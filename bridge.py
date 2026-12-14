"""Local transport for the EPLAN 2025 host. Never accept arbitrary script paths."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / 'local'
BIN = LOCAL / 'bin'
PROJECT = LOCAL / 'projects' / 'MCP_Test.elk'


def remote(*args, timeout=15):
    if not (BIN / 'Remote.exe').is_file():
        raise RuntimeError('Run build.ps1 first')
    r = subprocess.run([str(BIN / 'Remote.exe'), *map(str, args)], cwd=BIN,
                       capture_output=True, encoding='utf-8', errors='replace', timeout=timeout)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or 'Remote.exe failed')
    return r.stdout.strip()


def instances():
    servers = json.loads(remote())
    return [s for s in servers if str(s['version']).startswith('2025.')]


def target(port=None):
    servers = instances()
    port = port or os.getenv('EPLAN_PORT')
    if port:
        servers = [s for s in servers if str(s['port']) == str(port)]
    if len(servers) != 1:
        raise ValueError('Select a single running EPLAN 2025 instance with port. Found: ' + str(servers))
    server = servers[0]
    # EPLAN 2025 binds local adapter addresses, often excluding loopback.
    cmd = ['netstat', '-ano', '-p', 'tcp']
    for line in subprocess.check_output(cmd).decode(errors='replace').splitlines():
        cells = line.split()
        if len(cells) != 5 or cells[0] != 'TCP' or cells[-1] != str(server['pid']):
            continue
        ip, _, bound = cells[1].rpartition(':')
        if bound == str(server['port']) and cells[2] == '0.0.0.0:0' and not ip.startswith('169.254.'):
            return ('127.0.0.1' if ip == '0.0.0.0' else ip), bound
    raise RuntimeError('No matching local IPv4 listener for selected EPLAN process')


def invoke(operation, port=None, **params):
    endpoint = target(port)
    if operation == 'ping':
        return remote(*endpoint)
    jobs = LOCAL / 'jobs'
    jobs.mkdir(parents=True, exist_ok=True)
    job = Path(tempfile.mkdtemp(dir=jobs))
    script = (ROOT / 'src' / 'Entry.cs.in').read_text('utf-8')
    script = script.replace('@JOB@', str(job)).replace('@DLL@', str(BIN / 'Drawing.dll'))
    (job / 'Entry.cs').write_text(script, encoding='utf-8-sig')
    req = dict(params, op=operation, scratch=str(PROJECT))
    (job / 'request.json').write_text(json.dumps(req), encoding='utf-8')
    try:
        remote(*endpoint, job / 'Entry.cs', timeout=90)
    except subprocess.TimeoutExpired:
        raise RuntimeError('Request timed out. Check the project before retrying. Job ' + job.name) from None
    except RuntimeError:
        if not (job / 'error.txt').exists():
            raise
    for _ in range(40):
        if (job / 'error.txt').exists():
            raise RuntimeError((job / 'error.txt').read_text('utf-8-sig'))
        if (job / 'reply.json').exists():
            return json.loads((job / 'reply.json').read_text('utf-8-sig'))
        time.sleep(.1)
    raise RuntimeError('No response from EPLAN script. Inspect EPLAN messages and job ' + job.name)
