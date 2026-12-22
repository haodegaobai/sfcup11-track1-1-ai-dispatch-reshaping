"""Independent audit probes. Does not change repository implementation."""
from pathlib import Path
import sys, json, math, random, hashlib, copy

ROOT = Path(__file__).resolve().parent
REPO = ROOT / 'upstream'
sys.path[:0] = [str(REPO/'sim'), str(REPO/'prototype')]
import tasks, params, baseline, agent_flow, logspec, metrics

ts = tasks.generate()
cur = baseline.simulate(ts)
new = agent_flow.simulate(ts)
def wilson(k, n):
    z=1.959963984540054; p=k/n; d=1+z*z/n
    center=(p+z*z/(2*n))/d
    h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return [center-h, center+h]

out = {'environment': {'python':sys.version}, 'param_validation':params.validate()}
out['main'] = {'current':metrics.compute(cur,len(ts)), 'reshaped':metrics.compute(new,len(ts))}
out['cycles_with_recovery'] = {
    'match_including_fallback_sec': (sum(r['dur_sec'] for r in new if r['stage']=='match')+sum(r['fallback_handling_sec'] for r in new))/len(ts),
    'current_all_decision_stage_sec':sum(r['dur_sec'] for r in cur)/len(ts),
    'reshaped_all_decision_stage_and_recovery_sec':sum(r['dur_sec']+r['fallback_handling_sec'] for r in new)/len(ts),
    'note':'Serial recovery assumed immediate; detection delay and resource queues still excluded.'}
out['manual_work_seconds'] = {
    'current':sum(r['dur_sec'] for r in cur if r['owner']=='human'),
    'reshaped':sum((params.get('ai_confirm_sec')+(0 if r['confirm_accepted'] else params.get('ai_takeover_sec'))) for r in new if r['confirm_accepted'] is not None)+sum(r['fallback_handling_sec'] for r in new)}
out['wilson_95'] = {'base':wilson(69,918),'accuracy_90_fixed_seed':wilson(88,918)}

# Keep task cohort constant and vary only independent decision seed, preserving paired comparisons.
seeds = list(range(params.SEED,params.SEED+1000))
out['multiseed_fixed_tasks']={}
for acc in [.90,.91,.93,.97]:
    rates=[]; first=None
    for seed in seeds:
        rows=agent_flow.simulate(ts,seed=seed,overrides={'ai_accuracy':acc})
        den=sum(r['stage']=='match' and r['type']=='normal' and r['owner'] in {'agent','fallback_takeover'} for r in rows)
        k=sum(r['is_fallback'] for r in rows)
        rate=k/den; rates.append(rate)
        if rate>.1 and first is None: first={'seed':seed,'count':k,'denominator':den,'rate':rate}
    rates.sort()
    out['multiseed_fixed_tasks'][str(acc)]={'runs':len(seeds),'over_cap':sum(x>.1 for x in rates),'mean':sum(rates)/len(rates),'min':rates[0],'max':rates[-1],'p025':rates[24],'p975':rates[974],'first_over_cap':first}

def accepts(rows):
    try: logspec.validate(rows); return True
    except Exception as e: return str(e)
bad=[]
bad.append(('empty_log',[]))
bad.append(('missing_all_anomaly_rows',[r for r in new if r['stage']!='anomaly']))
bad.append(('missing_task_3',[r for r in new if r['task_id']!=3]))
x=copy.deepcopy(new); x[0]['t_done']=float('nan'); x[0]['dur_sec']=float('nan'); bad.append(('nan_timestamps',x))
x=copy.deepcopy(new); i=next(i for i,r in enumerate(x) if r['is_fallback']); x[i]['is_fallback']=False; x[i]['fallback_reason']=''; bad.append(('fallback_owner_without_fallback_flag',x))
x=copy.deepcopy(new); i=next(i for i,r in enumerate(x) if r['stage']=='anomaly'); x.insert(i,copy.deepcopy(x[i])); bad.append(('duplicate_anomaly_row',x))
out['corrupt_log_accepted']={name:accepts(rows) for name,rows in bad}
out['metric_on_missing_anomalies']=metrics.compute(bad[1][1],len(ts))

# A/B/F each vary subsets. An all-in-range joint corner reverses the anomaly result.
cc=baseline.simulate(ts,overrides={'cur_anomaly_manual_sec':30})
nn=agent_flow.simulate(ts,overrides={'ai_anomaly_sec':10,'ai_confirm_sec':15,'ai_takeover_sec':120,'ai_accept_rate':.75})
out['joint_corner']={'current':metrics.compute(cc,len(ts)),'reshaped':metrics.compute(nn,len(ts))}

# IDs 1/21/41/61 share a region. With a two-task window and an intervening
# anomaly, task 1's failure should expire before task 41 can trip threshold 2.
special=[tasks.Task(1,'normal',False,False),tasks.Task(21,'addr_change',False,False),tasks.Task(41,'normal',False,False),tasks.Task(61,'normal',False,False)]
out['circuit_counterexample']=agent_flow.simulate(special,overrides={'ai_accuracy':0},circuit=2,circuit_window=2,circuit_cooldown=1)
out['circuit_baseline_counts']={str(c):metrics.compute(agent_flow.simulate(ts,circuit=c),len(ts)) for c in [None,3,2]}
out['source_hashes']={str(p.relative_to(REPO)):hashlib.sha256(p.read_bytes()).hexdigest() for p in REPO.rglob('*') if p.is_file() and p.suffix in {'.py','.tex','.cls'}}
(ROOT/'evidence'/'probes.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
print(json.dumps({k:v for k,v in out.items() if k not in {'source_hashes','main','metric_on_missing_anomalies','circuit_counterexample'}},ensure_ascii=False,indent=2))

