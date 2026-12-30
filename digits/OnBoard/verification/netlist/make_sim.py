from pathlib import Path
import re, collections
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
    return f'((0x{d:x}ULL>>{pack(ins)})&1)'
hdr=['#include <cstdio>','#include <cstdlib>','#include <cstdint>','#include <cstring>',
     'static uint8_t v[16000],nv[16000];static int prev;']
def readmem(p,read,wr,di,do):
    global storage
    if do not in p:return
    out=p[do];name='memory'+str(storage);storage+=1
    hdr.append(f'static unsigned char {name}[64];')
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
    elif typ in ('RAM32X1S','RAM32X1D'):
        a=[p['A'+str(i)] for i in range(5)]
        readmem(p,a,a,'D','O' if typ=='RAM32X1S' else 'SPO')
        if typ=='RAM32X1D':readmem(p,[p['DPRA'+str(i)] for i in range(5)],a,'D','DPO')
    elif typ in ('RAM64M','RAM32M'):
        address=lambda s:[p['ADDR'+s+'['+str(i)+']'] for i in range(6 if typ=='RAM64M' else 5)]
        for port in 'ABCD':
            for suffix in ([''] if typ=='RAM64M' else ['[0]','[1]']):
                if 'DO'+port+suffix in p:
                    readmem(p,address(port),address('D'),'DI'+port+suffix,'DO'+port+suffix)
    elif typ=='RAMB36E1':
        q=prop[name]
        assert q['DOA_REG']=='0' and q['READ_WIDTH_A']=='36'
        words=[int(q[f'INIT_{i:02X}'].split("'h")[1],16)>>(j*32)&0xffffffff for i in range(128) for j in range(8)]
        orig=[int(s,16) for s in (Path(__file__).resolve().parents[2] / 'weights.mem').read_text().splitlines()]
        assert words[:len(orig)]==orig
        hdr.append('static uint32_t rom[]={'+','.join(map(str,words))+'};')
        ids=[(j,p[f'DOADO[{j}]']) for j in range(32)]
        for j,o in ids:drive(o)
        clock.append(f'if({V(p["ENARDEN"])}){{uint32_t w=rom[{bus(p,"ADDRARDADDR",10,5)}];'+''.join(bits('w',ids))+'}')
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
        block=['{static int a1,a2,b1,b2;static uint32_t accum;']
        block.append(f'int a=(int32_t(uint32_t({bus(p,"A",25)})<<7)>>7),b=(int32_t(uint32_t({bus(p,"B",18)})<<14)>>14);')
        block.append(f'if({V(p["RSTP"])}) accum=0;else if({V(p["CEP"])}) accum {"+=" if op==37 else "="} {"a2" if ar else "a"}*{"b2" if br else "b"};')
        for k,depth in (('A',ar),('B',br)):
            z=k.lower()
            block.append(f'if({V(p["RST"+k])}){z}2={z}1=0;else {{if({V(p["CE"+k+"2"])}){z}2={z}{"1" if depth==2 else ""};if({V(p["CE"+k+"1"])}){z}1={z};}}')
        clock.append(''.join(block+bits('accum',ids))+'}')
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
assert len(mapping)<16000 and dsp==17
print('nets',len(mapping),'combinational',len(comb),'state',len(clock),'RAM bit planes',storage)
def group(lines):
    calls=[]
    for i in range(0,len(lines),100):
        nm='stage'+str(len(hdr))
        hdr.append('static __attribute__((noinline)) void '+nm+'(){\n'+'\n'.join(lines[i:i+100])+'\n}')
        calls.append(nm+'();')
    return '\n'.join(calls)
setup,c1,c2=map(group,(init,comb,clock))
def require(s):
    assert s in driven,s
    return V(s)
def read(n,w,off=0):return pack([f'{n}[{j}]' for j in range(off,w+off)])
def poke(n,w,expr):return ''.join(f'{require(n+"["+str(j)+"]")}=({expr}>>{j})&1;' for j in range(w))
txframe=pack([f'sender/frame_reg_n_0_[{i}]' for i in range(1,9)])
hdr.append(f'''
int tick(int rx, int rst=0, int data=-2, int down=0){{
 {V('rx')}=rx;{V('clk')}=1;{V('btnU')}=rst;{V('btnD')}=down;
 if(data!=-2){{{require("receiver/rx_valid")}=(data>=0);
 {poke("receiver/rx_data",8,"data")}
 {poke("sender/remaining",4,"0")} }}
 {c1}
 int bit={require("tx")};
 int valid={require("tx_valid")};
 memcpy(nv,v,sizeof(v));
 {c2}
 memcpy(v,nv,sizeof(v));
 return data==-2 ? bit : (valid ? {txframe} : -1);
}}
int leds(){{return {read("led",16)};}}
void setup(){{ {setup}
 for(int j=0;j<14;j++)tick(1,1);
 for(int j=0;j<20;j++)tick(1);
}}
''')
assert set(mapping)<=driven, set(mapping)-driven
Path('net.cpp').write_text('\n'.join(hdr))
