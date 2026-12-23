# 照章裡「貼上執行」的指令逐塊執行；互動的用 expect
import json,subprocess,os,tempfile
blocks=[json.loads(l) for l in open('cmds.jsonl')]
bmc=[b['cmd'] for b in blocks if b['where']=='bmc']
env=dict(os.environ); state={'cwd':os.path.expanduser('~')}
def sh(c):
    f='/tmp/cwd'; r=subprocess.run(['bash','-c',c+f'\nrc=$?; pwd > {f}; exit $rc'],cwd=state['cwd'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,env=env,input='y\n'*9)
    state['cwd']=open(f).read().strip(); return r.returncode,r.stdout
def exp(body):
    open('/tmp/x.exp','w').write('set timeout 400\n'+body); return sh('expect /tmp/x.exp')
i=0
while i<len(blocks):
    b=blocks[i]; c=b['cmd']; i+=1
    if b['where']=='bmc' or 'accept-step01' in c: continue
    print('\n#### '+c,flush=True)
    if c.startswith('qemu-system-arm -m'):
        open('/tmp/manual.sh','w').write(c+'\n')
        rc,o=exp('spawn bash /tmp/manual.sh\nexpect " login: "\nsend "root\\r"\nexpect "assword: "\nsend "0penBmc\\r"\nexpect "# "\nsleep 20\nsend "obmcutil state\\r"\nexpect "OSStatus"\nexpect "# "\nsend "\\001x"\nexpect eof\n')
        o='\n'.join(o.split('\n')[-12:])
    elif c.endswith('-- bash'):
        ssh=blocks[i]['cmd']; i+=1
        inner=''.join('send {%s}\nsend "\\r"\nsleep 3\nexpect "# "\n'%x for x in bmc)
        open('/tmp/b.sh','w').write(c+'\n')
        rc,o=exp('spawn bash /tmp/b.sh\nexpect "VERSION_ID"\nexpect "$ "\nsend {%s}\nsend "\\r"\nexpect "assword: "\nsend "0penBmc\\r"\nexpect "# "\n%ssend "exit\\r"\nexpect "$ "\nsend "exit\\r"\nexpect eof\nputs "exit [lindex [wait] 3]"\n'%(ssh,inner))
    else: rc,o=sh(c)
    print(o); print(f'[exit {rc}]',flush=True)
    if 'git clone' in c: print(sh('git checkout -q '+os.environ['SHA'])[1])
