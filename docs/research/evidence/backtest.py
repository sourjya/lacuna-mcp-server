import subprocess,ast,re,os,statistics as st,collections,sys
R={'click':'src/click','flask':'src/flask','requests':'src/requests','httpx':'httpx','black':'src','rich':'rich','pydantic':'pydantic','aiohttp':'aiohttp','celery':'celery','scrapy':'scrapy'}
FIX=re.compile(r'\b(fix(es|ed)?|bug|regression|crash)\b',re.I)
def g(r,*a): return subprocess.run(['git','-C','/tmp/hist/'+r,*a],capture_output=True,text=True,errors='ignore').stdout
def log(r,a,b,root):
    out=g(r,'log','origin/HEAD','--no-merges','--no-renames','--format=%x01%s','--name-only',f'--since={a}',f'--until={b}','--',root)
    res=[]
    for c in out.split('\x01')[1:]:
        l=c.strip().split('\n'); res.append((l[0],[x for x in l[1:] if x.endswith('.py')]))
    return res
def auc(s,y):
    p=[a for a,b in zip(s,y) if b]; n=[a for a,b in zip(s,y) if not b]
    return sum((a>b)+.5*(a==b) for a in p for b in n)/(len(p)*len(n)) if p and n else None
def pct(v):
    o=sorted(v); return [ (sum(x<a for x in o)+.5*sum(x==a for x in o))/len(o) for a in v]
def top(s,fx,k=.2):
    n=max(1,round(len(s)*k)); idx=sorted(range(len(s)),key=lambda i:-s[i])[:n]; return sum(fx[i] for i in idx)/max(1,sum(fx))
def run(T0,A,B,show=True):
    agg=collections.defaultdict(list)
    for r,root in R.items():
        sha=g(r,'rev-list','-1',f'--before={T0}','origin/HEAD').strip()
        rt=root if g(r,'ls-tree',sha,root).strip() else root.replace('src/','')
        g(r,'checkout','-q','-f',sha); base='/tmp/hist/'+r
        allf=g(r,'ls-files').split('\n')
        stems={re.sub(r'^test_|_test$','',os.path.basename(f)[:-3]) for f in allf if re.search(r'(^|/)(test_[^/]*|[^/]*_test)\.py$',f)}
        fs=[f for f in allf if f.startswith(rt+'/') and f.endswith('.py') and not f.endswith('__init__.py') and '/tests/' not in f and '_vendor' not in f]
        pre=log(r,A,T0,rt); post=[c for c in log(r,T0,B,rt) if FIX.search(c[0])]
        g(r,'checkout','-q','-f','origin/HEAD'); 
        ch=collections.Counter(x for _,f in pre for x in f); pf=collections.Counter(x for m,f in pre if FIX.search(m) for x in f); fx=collections.Counter(x for _,f in post for x in f)
        g(r,'checkout','-q','-f',sha)
        br=[];loc=[]
        for f in fs:
            t=open(base+'/'+f,errors='ignore').read(); loc.append(t.count('\n'))
            try: br.append(sum(isinstance(n,(ast.If,ast.For,ast.While,ast.Try,ast.BoolOp,ast.IfExp)) for n in ast.walk(ast.parse(t))))
            except SyntaxError: br.append(0)
        g(r,'checkout','-q','-f','origin/HEAD')
        y=[fx[f]>0 for f in fs]; F=[fx[f] for f in fs]
        S={'lacuna_now(no name-matched test)':[os.path.basename(f)[:-3] not in stems for f in fs],'loc':loc,'churn12m':[ch[f] for f in fs],'prior_fixes':[pf[f] for f in fs],'branches':br}
        a,b=pct(S['churn12m']),pct(br); S['likelihood=churn+branches']=[i+j for i,j in zip(a,b)]
        if sum(y)<3 or sum(y)>len(y)-3: print(r,'skipped',len(y),sum(y)); continue
        if show: print(f'{r:9} files={len(fs):4} fixed_later={sum(y):4}',*(f'{k.split("(")[0].split("=")[0]}={auc(v,y):.2f}' for k,v in S.items()))
        for k,v in S.items(): agg[k].append((auc(v,y),top(v,F)))
    print('WINDOW',T0,'->',B); 
    for k,v in agg.items(): print(f'  {k:34} median AUC {st.median(a for a,_ in v):.2f} (min {min(a for a,_ in v):.2f}) | top 20% of files hold {st.median(t for _,t in v):.0%} of later fixes | n={len(v)}')
run('2024-06-30','2023-06-30','2025-12-31'); run('2022-06-30','2021-06-30','2023-12-31',False)
