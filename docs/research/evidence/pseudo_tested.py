import ast,json,subprocess,collections,time,os
os.chdir('/tmp/pt'); ctx=json.load(open('/tmp/ctx.json'))['files']
T=time.time(); res=[];n=0
env=dict(os.environ,PYTHONPATH='/tmp/pt',PYTHONDONTWRITEBYTECODE='1')
for m in ['scan','tools/scoring_engine','tools/local_gate_auditor','tools/gap_detector','tools/coverage_analyzer','tools/ci_auditor','tools/remediation_planner','utils/fingerprint','core_tools','tools/diff_between_runs']:
    p=f'lacuna_mcp_server/{m}.py'; src=open(p).read(); C=ctx[p]['contexts']; L=src.split('\n')
    for f in ast.parse(src).body:
        if not isinstance(f,ast.FunctionDef) or f.name=='register_tools': continue
        b=f.body[1:] if isinstance(f.body[0],ast.Expr) and isinstance(getattr(f.body[0],'value',None),ast.Constant) else f.body
        if not b: continue
        t={c.split('|')[0] for l in range(b[0].lineno,f.end_lineno+1) for c in C.get(str(l),[]) if c}
        if not t: res.append((p,f.name,'UNCOVERED',0)); continue
        n+=1; ret=ast.unparse(f.returns) if f.returns else 'None'
        vals={'str':["''","'x'"],'bool':['True','False'],'int':['0','1'],'float':['0.0','1.0'],'None':['None']}.get(ret,['[]'] if ret.startswith('list') else ['{}'] if ret.startswith('dict') else ['set()'] if ret.startswith('set') else ['None'])
        ok=True
        for v in vals:
            open(p,'w').write('\n'.join(L[:b[0].lineno-1]+[f'    return {v}']+L[f.end_lineno:]))
            r=subprocess.run(['/tmp/v/bin/python','-m','pytest','-q','-x','-p','no:cacheprovider','-p','no:cov',*{x.split('[')[0] for x in t}],capture_output=True,text=True,env=env)
            if r.returncode!=0: ok=False; break
        open(p,'w').write(src)
        if ok: res.append((p,f.name,'PSEUDO-TESTED',len(t)))
print('functions checked',n,'in %.0fs'%(time.time()-T)); [print(*r) for r in res]
