"""Build a local, versioned comic production packet. No network or model calls."""
import argparse
import hashlib
import json
from pathlib import Path
import re

def check(ok, message):
    if not ok:
        raise ValueError(message)

def field(d, key):
    val = d.get(key)
    check(isinstance(val, str) and val.strip(), f"缺少非空文本 {key}")
    return val.strip()

def fmt(t):
    return f"{t//3600:02d}:{t//60%60:02d}:{t%60:02d},000"

def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

def build(d):
    title, style, ratio = [field(d, k) for k in ('title', 'style', 'ratio')]
    total, cap = d['seconds'], d.get('cap', 15)
    check(type(total) is int and total>0, "目标秒数必须为正整数")
    check(type(cap) is int and 3<=cap<=15, "分组上限应为 3–15 秒")
    cast, shots = d['cast'], d['shots']
    check(isinstance(cast, dict) and isinstance(shots, list) and shots, '人物表应为对象，分镜应为非空列表')
    art = ['# 角色设定图提示词', '角色定稿图可复用。以下为文字，参考图需另行核实与绑定。']
    for name,desc in cast.items():
        check(name.strip() and name.strip()==name, '角色名为空或首尾有空格')
        art.append(f"## {name}\n\n{style}。白底横向 16:9 角色设定图。{name}，{field(cast,name)}。同一角色依次呈现全身正面、全身侧面、全身背面、脸部特写。保持脸型、发型、配色与配饰一致。无人名标注，无水印文字。")
    board, video, subs, audit = ['# 分镜与切点'], ['# 分组视频提示词', '图号按本组首次出场排序。提交前按实际顺序绑定定稿图。'], [], []
    groups, timeline, seen, used = [], [], set(), set()
    t = 0
    for s in shots:
        sid, sec, names = field(s,'id'), s['sec'], s['cast']
        check(sid not in seen, f"重复镜号 {sid}")
        seen.add(sid)
        check(type(sec) is int and 3<=sec<=min(cap,7), f"{sid} 单镜时长不符")
        check(isinstance(names,list) and all(isinstance(n,str) and n in cast for n in names)
              and len(names)==len(set(names)), f"{sid} 人物未登记或重复")
        used.update(names)
        frame, start, action, end, sound = [field(s,k) for k in ('frame','start','action','end','sound')]
        check(not re.search('同上|同前|同上一镜',frame+start+action+end), f'{sid} 场景或动作需写全')
        line = s.get('line', '')
        check(isinstance(line,str), f'{sid} 台词必须是纯文本')
        line = line.strip()
        speech = '无对白、无旁白'
        if line:
            speaker, tone = field(s,'speaker'), field(s,'tone')
            check(speaker in cast or speaker=='旁白',f'{sid} 未登记说话人')
            count = len(re.findall(r'\w',line))
            if count>sec*4:
                audit.append(f'{sid} 约 {count} 字，{sec} 秒偏紧，需拆句或试读复核。')
            speech = f'{speaker}（{tone}）说「{line}」'
            subs.append(f'{len(subs)+1}\n{fmt(t)} --> {fmt(t+sec)}\n{line}')
        check(isinstance(s.get('break_before',False),bool), f'{sid} break_before 必须为布尔值')
        if not groups or s.get('break_before') or groups[-1]['seconds']+sec>cap:
            groups.append(dict(group=len(groups)+1,start=t,seconds=0,refs={},ids=[],parts=[]))
        g = groups[-1]
        for n in names:
            g['refs'].setdefault(n, '图'+str(len(g['refs'])+1))
        who = '、'.join('@'+g['refs'][n]+n for n in names) or '无人物入画'
        text = f'{frame}。起幅｜{start}。动作｜{action}。落幅｜{end}。声音｜{sound}。{speech}。\n画风｜{style}'
        offset = g['seconds']
        g['parts'].append(f"镜 {sid}（组内 {offset}–{offset+sec} 秒） {who}\n{text}")
        g['seconds']+=sec
        g['ids'].append(sid)
        if timeline:
            board.append(f"切点 {t} 秒 · {timeline[-1]['end']} → {start}")
        board.append(f"## {sid} · {t}–{t+sec} 秒 · {'、'.join(names) or '空镜'}\n\n{text}")
        timeline.append(dict(id=sid,start_second=t,end_second=t+sec,start=start,end=end,group=g['group']))
        t+=sec
    check(t==total,f'合计 {t} 秒，与目标 {total} 秒不符')
    for n in sorted(set(cast)-used):
        audit.append(n+' 未入画，跳过其角色图生成。')
    for g in groups:
        refs = '\n'.join(f"@{ref} {n}，{cast[n]}" for n,ref in g['refs'].items())
        prompt = '\n\n'.join([f"{ratio}，时长 {g['seconds']} 秒。{style}。按下列顺序切镜，严格保持各镜人物、环境与道具状态。画面不加字幕。",
                            refs or '本组无出镜人物。',*g.pop('parts')])
        g['prompt_sha256']=digest(prompt)
        video.append(f"## 第 {g['group']:02} 组 · 全片 {g['start']}–{g['start']+g['seconds']} 秒\n\n{prompt}")
    summary = f"{title} · {t} 秒 · {len(shots)} 镜 · {len(groups)} 组"
    notes = ['# '+summary,'仅完成文本编排。逐切点核对动作与光源，核实参考图、授权和实际音轨。',*audit]
    files = {name+'.md':'\n\n'.join(lines) for name,lines in
             [('01-分镜与切点',board), ('02-角色提示词',art), ('03-分组视频提示词',video), ('04-核对单',notes)]}
    files['时间线.json']=json.dumps(dict(title=title,seconds=t,groups=groups,shots=timeline,warnings=audit),ensure_ascii=False,indent=2)
    if subs:
        files['对白粗排.srt']='\n\n'.join(subs)+'\n'
    return files,summary,audit

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    try:
        files,summary,audit=build(json.loads(a.source.read_text(encoding='utf-8-sig')))
        a.output.mkdir(parents=True,exist_ok=False)
        for k,v in files.items():
            (a.output/k).write_text(v+'\n',encoding='utf-8')
        print('\n'.join([summary,*audit]))
    except (ValueError,TypeError,AttributeError,KeyError,OSError) as e:
        p.error(str(e))

