"""Read-only preflight for project tasks. Never authorizes or submits jobs."""
import json
import argparse
from pathlib import Path

def inspect(root, timeline):
    states={}
    for line in (root/'任务记录.jsonl').read_text(encoding='utf-8-sig').splitlines():
        if not line.strip():
            continue
        event=json.loads(line)
        if not event.get('attempt') or not event.get('key') or not event.get('status'):
            raise ValueError('任务记录缺少 attempt、key 或 status')
        old=states.get(event['attempt'])
        if old and old['key']!=event['key']:
            raise ValueError('同一 attempt 对应不同任务，请核实')
        states[event['attempt']]=event
    active=[v for v in states.values() if v['status'] not in ('done','failed','cancelled')]
    for v in active:
        print('先查状态，暂停相关提交',v['key'],v['status'],v['attempt'])
    for g in timeline['groups']:
        key='video:'+g['prompt_sha256']
        match=[v for v in states.values() if v['key']==key]
        files=[v['path'] for v in match if v['status']=='done' and v.get('path') and (root/v['path']).is_file()]
        if any(v in active for v in match):
            msg='待查，禁止重发'
        elif files:
            msg='核实参数、参考图及成片后复用 '+str(files)
        elif match:
            msg='有历史记录，核对结果、费用与文件去向'
        else:
            msg='未匹配记录，仍需检查原任务与授权'
        print('第',g['group'],'组',key,msg)
    return bool(active)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('timeline',type=Path)
    a=p.parse_args()
    try:
        raise SystemExit(2 if inspect(a.root,json.loads(a.timeline.read_text(encoding='utf-8-sig'))) else 0)
    except (ValueError,TypeError,AttributeError,KeyError,OSError) as e:
        p.error('记录缺失或不可读，请核实再继续。'+str(e))

