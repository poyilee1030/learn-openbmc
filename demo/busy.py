import subprocess,sys,tempfile,os
from concurrent.futures import ThreadPoolExecutor,ProcessPoolExecutor
def one(_):
    with tempfile.TemporaryDirectory() as d:
        bad=0
        for i in range(60):
            p=f"{d}/s{i}"; open(p,"w").write("#!/bin/sh\nexit 0\n"+"# x\n"*2000); os.chmod(p,0o755)
            try: subprocess.run([p])
            except OSError as e: bad+=e.errno==26
        return bad
if __name__=="__main__":
    for P in (ThreadPoolExecutor,ProcessPoolExecutor):
        with P(8) as pool: r=sum(pool.map(one,range(1500)))
        print(P.__name__,r,"/",90000)
