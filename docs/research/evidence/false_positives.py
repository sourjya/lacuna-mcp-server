import json,sys
r,root=sys.argv[1:]
c={k:v['summary'] for k,v in json.load(open(f'/tmp/{r}.json'))['files'].items()}
fs=json.load(open(f'/tmp/repos/{r}/.lacuna/findings.json'))['findings']
u=[f['location'].rsplit(':',1)[0] for f in fs if f['rule_id']=='lacuna-unmapped-source']
s=[x for x in u if x.startswith(root)]
print(r,'unmapped',len(u),'| not product code',len(u)-len(s),'| product',len(s),'of which >=80% covered:',sum(c.get(x,{'percent_covered':0})['percent_covered']>=80 for x in s),' <50%:',[x for x in s if c.get(x,{'percent_covered':0})['percent_covered']<50])
low=[k for k,v in c.items() if v['percent_covered']<60]; print('  real low-cov files:',low,'; flagged:',[k for k in low if k in s])
