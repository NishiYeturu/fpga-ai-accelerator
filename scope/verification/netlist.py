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
roms={}
for filename in ('weights.mem', 'fault_weights.mem'):
    words = (Path(__file__).resolve().parents[1] / filename).read_text().split()
    assert len(words)==608, filename
    roms[filename]=[int(s,16) for s in words]
def drive(x):
    assert x not in driven,x
    driven.add(x)
def lut(d,ins):
    return f'(0x{d:x} >>> {pack(ins)} & 1)' if len(ins)<6 else (
        f'(({V(ins[5])}?0x{d>>32:x}:0x{d&0xffffffff:x}) >>> {pack(ins[:5])} & 1)')
hdr=["'use strict';", 'const v=new Uint8Array(16000),nv=new Uint8Array(16000);let prev=0;']
def readmem(p,read,wr,di,do):
    global storage
    if do not in p:return
    out=p[do];name='memory'+str(storage);storage+=1
    hdr.append(f'const {name}=new Uint8Array(64);')
    ram.append((read,out,f'{V(out)}={name}[{pack(read)}];'))
    clock.append(f'if ({V(p["WE"])}) {name}[{pack(wr)}]={V(p[di])};')
for x in ('clk','rx','btnU','btnD','vauxp6','vauxn6'):drive(x)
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
    elif typ=='RAMB36E1':
        q=prop[name]
        assert q['DOA_REG']=='0' and q['READ_WIDTH_A']=='36'
        words=[int(q[f'INIT_{i:02X}'].split("'h")[1],16)>>(j*32)&0xffffffff for i in range(128) for j in range(8)]
        matches=[filename for filename, orig in roms.items() if words[:len(orig)]==orig]
        assert len(matches)==1, ('Unrecognized or duplicated weight ROM',name)
        rom='rom'+str(len(roms))
        print(name, 'matches', matches[0], '608/608 words')
        del roms[matches[0]]
        hdr.append('const '+rom+'=['+','.join(map(str,words))+'];')
        ids=[(j,p[f'DOADO[{j}]']) for j in range(32) if f'DOADO[{j}]' in p]
        for j,o in ids:drive(o)
        clock.append(f'if({V(p["ENARDEN"])}){{let w={rom}[{bus(p,"ADDRARDADDR",10,5)}];'+''.join(bits('w',ids))+'}')
    elif typ=='RAMB18E1':
        q=prop[name]
        assert q['DOB_REG']=='0' and q['READ_WIDTH_B']=='18' and q['WRITE_WIDTH_A']=='18'
        assert p['WEA[0]']==p['WEA[1]']
        ids=[(j,p[f'DOBDO[{j}]']) for j in range(16) if f'DOBDO[{j}]' in p]
        assert len(ids)==12
        for j,o in ids:drive(o)
        hdr.append('const samples=new Uint16Array(1024);')
        clock.append(f'if({V(p["ENARDEN"])}&&{V(p["WEA[0]"])})samples[{bus(p,"ADDRARDADDR",10,4)}]={bus(p,"DIADI",16)};'
                     +f'if({V(p["ENBWREN"])}){{let w=samples[{bus(p,"ADDRBWRADDR",10,4)}];'
                     +''.join(bits('w',ids))+'}')
    elif typ=='XADC':
        # Model only the data interface. Emit a sequential synthetic code on each
        # conversion. The actual XADC is excluded from digital verification.
        ids=[(j,p[f'DO[{j}]']) for j in range(16) if f'DO[{j}]' in p]
        for j,o in ids:drive(o)
        for o in ('EOC','DRDY'):drive(p[o])
        hdr.append('let adcPhase=0,adcCode=0,adcPend=0;')
        clock.append(f'if({V(p["RESET"])})adcPhase=adcCode=adcPend=0;'
                     +f'{N(p["EOC"])}=(++adcPhase===130)?1:0;if(adcPhase===130)adcPhase=0;'
                     +f'{N(p["DRDY"])}=adcPend;if(adcPend){{adcCode=(adcCode+1)&4095;let w=adcCode<<4;'
                     +''.join(bits('w',ids))+'}'
                     +f'adcPend={V(p["DEN"])};if(adcPend && ({bus(p,"DADDR",7)}!==22||{V(p["DWE"])}))throw Error("Incorrect XADC address");')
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
        # 16 signed MACs plus the registered requantization multiplier.
        assert ar in (0,1,2) and br in (0,1,2)
        hdr.append(f'let acc{dsp}=0, a1_{dsp}=0,a2_{dsp}=0,b1_{dsp}=0,b2_{dsp}=0;')
        block=[f'{chr(123)}let a=({bus(p,"A",25)}<<7)>>7,b=({bus(p,"B",18)}<<14)>>14;']
        left=f'a2_{dsp}' if ar else 'a'
        right=f'b2_{dsp}' if br else 'b'
        prevP=f'acc{dsp}+' if op==37 else ''
        block.append(f'if({V(p["RSTP"])}) acc{dsp}=0;else if({V(p["CEP"])}) acc{dsp}=({prevP}{left}*{right})|0;')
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
assert len(mapping)<16000 and 16<=dsp<=17
assert not roms, ('Missing weight ROM(s)', list(roms))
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
