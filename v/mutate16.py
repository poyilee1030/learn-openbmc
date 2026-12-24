#!/usr/bin/env python3
"""突變檢查：在 repo 的複本上一次改錯一個地方，測試一定要紅。用法: mutate16.py <repo> [trace|accept]"""
import shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
M = {
 "trace": ("tools/crash-trace", "tests/test_crash_trace.py", [
  ("core.build_id is None or core.build_id != wanted", "False"), ('head[4] == 2', 'True'), ('body = at + 12 + (name + 3 & ~3)', 'body = at + 12 + name'),
  ('notes.setdefault(number, data)', 'notes[number] = data'), ('"set debuginfod enabled off", ', '"set width 0", '),
  ('where.stat().st_mtime >= path.stat().st_mtime', 'True'), ('part.touch()', 'pass'), ('name in ("SIGSEGV", "SIGBUS") and ', ''),
  ('if done.returncode == 255 or done.returncode < 0:', 'if False:'), ('name and (not wanted or Path(name).name == wanted)', 'name'),
  ('if name is not None:\n                seen.add(path)', 'seen.add(path)'), ('until = time.monotonic() + (wait if wanted else 0)', 'until = time.monotonic()'),
  ('(keep / wanted).write_bytes(data)', 'pass'), ('"/include/" not in sal.symtab.fullname()', 'True'), ('gdb.solib_name(frame.pc()) is None and ', ''),
  ('while not ours(sal) and', 'while False and'), ('f"set sysroot {root}"', '"set width 0"'), ('range(len(parts), 0, -1)', 'range(1, len(parts) + 1)'),
  ('if number + 1 < len(frames) and frames[number + 1][:2] == [place, line]:\n            continue', ''), ('        return 1\n    print("\\n自己', '        return 0\n    print("\\n自己'),
  ('except (tarfile.TarError, EOFError, OSError, lzma.LZMAError)', 'except KeyError'), ('if not program.is_file():', 'if False:'), ('sys.exit(2)', 'sys.exit(1)'),
 ]),
 "accept": ("scripts/accept-step16.sh", "tests/test_accept_step16.py", [
  ('[ $code -eq 0 ] && [ "$a" = "code=dumped, status=11/SEGV" ]', '[ $code -eq 0 ]'), ('[ "$up,$a,$b" = "active,0," ]', '[ "$up,$b" = "active," ]'), ('[ "$up,$a,$b" = "active,0," ]', '[ "$a,$b" = "0," ]'),
  ('[[ $(ours | head -n 1) = src/counter.cpp:* ]] && ', ''), ('ours | grep -q "^src/counter.cpp:$use " && ', ''), (' && ours | grep -q "^src/counter.cpp:$callback "', ''),
  ('[ -z "$a" ] && [[ $b = */obmcdump_* ]]', '[[ $b = */obmcdump_* ]]'), ('[ -z "$a" ] && [[ $b = */obmcdump_* ]]', '[ -z "$a" ]'), ('[ "$a" = "2 failed start-limit-hit 1 0 active" ]', 'true'),
  ("grep -q '^原因：SIGABRT' \"$DIR/trace\" &&", 'true &&'), ("$a = *host_state_manager.cpp:* && ", ''), (' && $a = *executeTransition* ]]', ' ]]'),
  ('[ "$(show $SERVICE MainPID)" = "$pid" ] && ', ''), ('[ "$(show $SERVICE NRestarts)" = 0 ] &&', 'true &&'), ('[ "$a" = 0 ] && [[ $b = "0 "* ]]', '[ "$a" = 0 ]'), ('[ "$a" = 0 ] && [[ $b = "0 "* ]]', '[[ $b = "0 "* ]]'),
  ('[ $code -eq 0 ] && [[ $b = "1 "* ]]', '[ $code -eq 0 ]'), ('[ "$a" = "0 0" ]', 'true'), ('[ $code -ne 2 ] || exit 2', ''), ("! grep -q '❌' \"$DIR/table\"", 'true'), ('row "$bug bug 的 image" "$said" $code', 'row "$bug bug 的 image" "$said" 0'), ('[ $# -eq 2 ] || usage', ''), ('|| b=問不到', ''),
 ]),
}
repo = Path(sys.argv[1]); only = sys.argv[2:] or list(M)
def one(job):
    kind, (old, new) = job; path, test, _ = M[kind]
    with tempfile.TemporaryDirectory() as d:
        r = Path(d) / "r"; shutil.copytree(repo, r, ignore=shutil.ignore_patterns(".git", "docs", "__pycache__"))
        s = (r / path).read_text()
        if old not in s: return f"?? {kind}: 找不到 {old!r}"
        (r / path).write_text(s.replace(old, new, 1))
        try: c = subprocess.run([sys.executable, r / test, "-f"], capture_output=True, timeout=240).returncode
        except subprocess.TimeoutExpired: c = 99
        return f"{'抓到' if c else '漏掉 !!'} {kind}: {old!r} → {new!r}"
jobs = [(k, m) for k in only for m in M[k][2] if not os.environ.get("ANY") or any(x in m[0] for x in os.environ["ANY"].split("@"))]
i, n = map(int, os.environ.get("PART", "1/1").split("/")); jobs = jobs[i - 1::n]
with ThreadPoolExecutor(int(os.environ.get("JOBS", 4))) as p: res = list(p.map(one, jobs))
print("\n".join(x for x in res if not x.startswith("抓到"))); print(sum(x.startswith("抓到") for x in res), "/", len(res))
