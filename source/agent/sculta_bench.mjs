// SPDX-License-Identifier: GPL-2.0-or-later
import {spawn} from 'node:child_process';
import {readFileSync} from 'node:fs';
import {createInterface} from 'node:readline';
import assert from 'node:assert/strict';
const [lite,sculta,root]=process.argv.slice(2);
async function run(engine,args,n,expected){
  const child=engine==='lite'?spawn(lite,['--mcp','exact']):spawn(sculta);
  const lines=createInterface({input:child.stdout})[Symbol.asyncIterator]();
  const timer=setTimeout(()=>child.kill(),30000);
  try{
    function send(data){child.stdin.write(JSON.stringify({jsonrpc:'2.0',...data})+'\n')}
    send({id:1,method:'initialize',params:{protocolVersion:'2024-11-05',capabilities:{},clientInfo:{name:'compare',version:'1'}}});
    assert(JSON.parse((await lines.next()).value).result);
    send({method:'notifications/initialized'});
    const frame=JSON.stringify({jsonrpc:'2.0',id:2,method:'tools/call',params:{name:'eval',arguments:args}})+'\n';
    const start=performance.now();
    child.stdin.write(frame);
    const line=(await lines.next()).value;
    const ms=performance.now()-start;
    const r=JSON.parse(line).result;
    assert(!r.isError,line);
    const text=r.content[0].text;
    let volume,genus;
    if(engine==='lite'){
      const m=JSON.parse(text).changed.p;
      assert(m.closed_edges && !m.boundary_edges && !m.non_manifold_edges);
      volume=m.signed_volume;
      genus=1-(m.vertices-m.edges+m.faces)/2;
    }else{
      const match=text.match(/WT=ok NM=0 B=0 g=(\d+) vol=([\d.]+)/);
      assert(match,text);
      genus=+match[1]; volume=+match[2];
    }
    assert.equal(genus,n);
    assert(Math.abs(volume-expected)<(engine==='lite'?0.00001:0.00051),String(volume));
    return {ms,volume,genus,request_bytes:Buffer.byteLength(frame)};
  }finally{clearTimeout(timer);child.stdin.end();child.kill();}
}
for(const n of [20,100]){
  const code=readFileSync(root+'/bench/csg/plate'+n+'_batch.sculta','utf8');
  const width=n===20?6:10;
  const expected=5*width-n*0.5*16*0.15**2*Math.sin(Math.PI/16);
  const cutters=Array.from({length:n},(_,i)=>'c'+i);
  const operations=[{op:'box',id:'p',size:[10,width,0.5]},
    {op:'cylinder',id:'bit',radius:0.15,height:1,segments:32},
    ...cutters.map((id,i)=>({op:'instance',id,source:'bit',at:[-4.5+i%10,(n===20?3:1)*Math.floor(i/10)-(n===20?1.5:4.5),0]})),
    {op:'difference',id:'p',base:'p',cutters},
    ...[...cutters,'bit'].map(id=>({op:'remove',id}))];
  const args={lite:{operations},sculta:{code,strict:true}};
  const samples={lite:[],sculta:[]};
  for(let i=0;i<8;i++){
    for(const engine of i%2?['lite','sculta']:['sculta','lite']){
      const value=await run(engine,args[engine],n,expected).catch(e=>({error:e.message}));
      if(i) samples[engine].push(value);
    }
  }
  const median=key=>samples[key].some(x=>x.error)?null:samples[key].map(x=>x.ms).sort((a,b)=>a-b)[3];
  console.log(JSON.stringify({n,expected,lite_ms:median('lite'),sculta_ms:median('sculta'),ratio:median("lite")&&median("sculta")?median("lite")/median("sculta"):null,samples}));
}
