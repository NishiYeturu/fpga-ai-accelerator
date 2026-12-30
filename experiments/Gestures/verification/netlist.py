"""Turn a Vivado primitive export for this specific build into a Node.js
clock-edge model. Run with Python assertions enabled in a new scratch folder.
All generated indices are numeric. No names from the design enter JS code.
"""
from pathlib import Path
import re
prop={}
for s in re.split(r"^Property\s+Type\s+Read-only\s+Value",Path('dsp.rpt').read_text(),flags=re.M):
    q={t[0]:t[3] for l in s.splitlines() if len(t:=l.split())>=4}
    if 'NAME' in q:prop[q['NAME']]=q
mapping={}
def V(x):
    return f'v[{mapping.setdefault(x,len(mapping))}]'
def N(x):return 'n'+V(x)
def pack(ss):
    return '('+'|'.join(f'({V(s)}<<{j})' for j,s in enumerate(ss))+')'
def bus(p,name,w,lo=0):
    return pack([p[name+'['+str(j)+']'] for j in range(lo,lo+w)])
def bits(x,d):
    return [f'{N(n)}=({x}>>{j})&1;' for j,n in d]
init=[];clock=[];comb=[];driven=set();ram=[];todo=[];dsp=0;storage=0
def drive(x):
    assert x not in driven,x
    driven.add(x)
def lut(d,ins):
    return f'(0x{d:x} >>> {pack(ins)} & 1)' if len(ins)<6 else (
        f'(({V(ins[5])}?0x{d>>32:x}:0x{d&0xffffffff:x}) >>> {pack(ins[:5])} & 1)')
hdr=["'use strict';", 'const v=new Uint8Array(4096),nv=new Uint8Array(4096);let prev=0;']
def readmem(p,read,wr,di,do):
    global storage
    if do not in p:return
    out=p[do];name='memory'+str(storage);storage+=1
    hdr.append(f'const {name}=new Uint8Array(64);')
    ram.append((read,out,f'{V(out)}={name}[{pack(read)}];'))
    clock.append(f'if ({V(p["WE"])}) {name}[{pack(wr)}]={V(p[di])};')
for x in ('clk','rx','btnU','btnD'):drive(x)
for line in Path('cells.txt').read_text().splitlines():
    typ,val,name,*pins=line.split()
    p=dict(t.split('=',1) for t in pins)
    if typ in ('RAMD32','RAMD64E','RAMS32'):continue # inside distributed RAM
    if typ in ('GND','VCC'):
        o=p.get('G',p.get('P')); drive(o)
        init.append(f'{V(o)}={int(typ=="VCC")};')
    elif typ in ('FDRE','FDSE'):
        drive(p['Q'])
        init.append(f'{V(p["Q"])}={int(val[-1])};')
        r=V(p.get('R',p.get('S')))
        clock.append(f'{N(p["Q"])}={r}?{int(typ=="FDSE")}:{V(p["CE"])}?{V(p["D"])}:{V(p["Q"])};')
    elif typ=='RAM64X1D':
        a=[p['A'+str(i)] for i in range(6)]
        readmem(p,a,a,'D','SPO')
        readmem(p,[p['DPRA'+str(i)] for i in range(6)],a,'D','DPO')
    elif typ in ('RAM64M','RAM32M'):
        address=lambda s:[p['ADDR'+s+'['+str(i)+']'] for i in range(6 if typ=='RAM64M' else 5)]
        for port in 'ABCD':
            for suffix in ([''] if typ=='RAM64M' else ['[0]','[1]']):
                if 'DO'+port+suffix in p:
                    readmem(p,address(port),address('D'),'DI'+port+suffix,'DO'+port+suffix)
    elif typ=='DSP48E1':
        q=prop[name];dsp+=1
        ar,br=int(q['AREG']),int(q['BREG'])
        assert q['PREG']=='1' and all(q[k]=='0' for k in ('OPMODEREG','INMODEREG','ALUMODEREG','MREG'))
        def mode(k,n):
            b=[p[f'{k}[{j}]'] for j in range(n)]
            assert all(s.endswith(('<const1>','<const0>')) for s in b)
            return sum(int(s[-2])<<j for j,s in enumerate(b))
        op=mode('OPMODE',7)
        assert op in (37,5) and mode('INMODE',5)==mode('ALUMODE',4)==0
        ids=[(j,p[f'P[{j}]']) for j in range(32) if f'P[{j}]' in p]
        for j,o in ids:drive(o)
        # This design uses the registered MAC only.
        assert op==37 and ar in (0,1,2) and br in (0,1,2)
        hdr.append(f'let acc{dsp}=0, a1_{dsp}=0,a2_{dsp}=0,b1_{dsp}=0,b2_{dsp}=0;')
        block=[f'{chr(123)}let a=({bus(p,"A",25)}<<7)>>7,b=({bus(p,"B",18)}<<14)>>14;']
        left=f'a2_{dsp}' if ar else 'a'
        right=f'b2_{dsp}' if br else 'b'
        block.append(f'if({V(p["RSTP"])}) acc{dsp}=0;else if({V(p["CEP"])}) acc{dsp}=(acc{dsp}+{left}*{right})|0;')
        for port,depth in (('A',ar),('B',br)):
            if depth:
                val=port.lower()
                first,second=f'{val}1_{dsp}',f'{val}2_{dsp}'
                block.append(f'if({V(p["RST"+port])}){second}={first}=0;else {{if({V(p["CE"+port+"2"])}){second}={first if depth==2 else val};if({V(p["CE"+port+"1"])}){first}={val};}}')
        clock.append(''.join(block+bits('acc'+str(dsp),ids))+'}')
    else: todo.append((typ,val,p,name))
while todo or ram:
    later=[];rl=[]
    for addr,o,expression in ram:
        if set(addr)<=driven:
            drive(o);comb.append(expression)
        else: rl.append((addr,o,expression))
    for typ,val,p,name in todo:
        if any(x not in driven for k,x in p.items() if not k.startswith(('O','CO'))):
            later.append((typ,val,p,name));continue
        r={k:V(x) for k,x in p.items()}
        if typ in ('IBUF','OBUF','BUFG','BUF','BUFFER'):out=r['I']
        elif typ.startswith('LUT'):out=lut(int(val.split("'h")[1],16),[p[f'I{i}'] for i in range(int(typ[-1]))])
        elif typ in ('MUXF7','MUXF8'):out=r['S']+'?'+r['I1']+':'+r['I0']
        elif typ=='CARRY4':
            com=['prev='+r['CI']+'|'+r['CYINIT']+';']
            for j in range(4):
                a=f'[{j}]'
                if 'O'+a in p:com.append(r['O'+a]+'=prev^'+r['S'+a]+';')
                com.append('prev='+r['S'+a]+'?prev:'+r['DI'+a]+';')
                if 'CO'+a in p:com.append(r['CO'+a]+'=prev;')
            comb.append(''.join(com))
        else:raise RuntimeError(typ)
        if typ!='CARRY4':comb.append(r['O']+'='+out+';')
        for k,x in p.items():
            if k.startswith(('O','CO')):drive(x)
    if len(later)+len(rl)==len(todo)+len(ram):
        print('UND',set(mapping)-driven);raise Exception(str(later[:1]))
    todo,ram=later,rl
assert set(mapping)<=driven, set(mapping)-driven
assert len(mapping)<4096 and 7<=dsp<=16
print('nets',len(mapping),'combinational',len(comb),'state',len(clock),'RAM bit planes',storage)
def group(lines):
    calls=[]
    for i in range(0,len(lines),40):
        nm='stage'+str(len(hdr))
        hdr.append('function '+nm+'(){\n'+'\n'.join(lines[i:i+40])+'\n}')
        calls.append(nm+'();')
    return '\n'.join(calls)
setup,c1,c2=map(group,(init,comb,clock))
def require(s):
    assert s in driven,s
    return V(s)
def read(n,w,off=0):return pack([f'{n}[{j}]' for j in range(off,w+off)])
hdr.append(f"""
function tick(rx,rst=0,down=0){{
 {require('rx')}=rx;{require('clk')}=1;{require('btnU')}=rst;{require('btnD')}=down;
 {c1}
 const bit={require("tx")};
 nv.set(v);
 {c2}
 v.set(nv);
 return bit;
}}
function leds(){{return {read("led",16)};}}
function setup(){{ {setup}
 for(let j=0;j<14;j++)tick(1,1);
 for(let j=0;j<20;j++)tick(1);
}}
module.exports={{tick,leds,setup}};
""")
assert set(mapping)<=driven, set(mapping)-driven
Path('net.js').write_text('\n'.join(hdr))
