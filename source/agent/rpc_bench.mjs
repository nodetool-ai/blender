// SPDX-FileCopyrightText: 2026 NodeTool Contributors
// SPDX-License-Identifier: GPL-2.0-or-later
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {performance} from 'node:perf_hooks';
const binary=process.argv[2];
if (!binary) throw new Error('pass executable path');
const solver=process.argv[3]||'exact';
const started=performance.now();
const child=spawn(binary,['--mcp',solver],{stdio:['pipe','pipe','inherit']});
const lines=createInterface({input:child.stdout})[Symbol.asyncIterator]();
let id=0;
async function request(method,params={}) {
  const requestId=++id;
  const start=performance.now();
  child.stdin.write(JSON.stringify({jsonrpc:'2.0',id:requestId,method,params})+'\n');
  const line=await lines.next();
  if (line.done) throw Error('unexpected end of MCP stream');
  const response=JSON.parse(line.value);
  if(response.id!==requestId||response.error||response.result?.isError) throw Error(JSON.stringify(response));
  return performance.now()-start;
}
function stats(samples) {
  const s=[...samples].sort((a,b)=>a-b);
  return {p50_ms:s[Math.floor(s.length/2)],p95_ms:s[Math.ceil(s.length*.95)-1]};
}
const watchdog=setTimeout(()=>child.kill(),60000);
try {
  await request('initialize',{protocolVersion:'2024-11-05',capabilities:{},clientInfo:{name:'bench',version:'1'}});
  const startup=performance.now()-started;
  const ping=[],box=[],inspect=[];
  for(let i=0;i<110;++i) {
    const p=await request('ping');
    const b=await request('tools/call',{name:'eval',arguments:{operations:[{op:'box',id:'box',size:[1,1,1]}]}});
    const v=await request('tools/call',{name:'inspect',arguments:{id:'box'}});
    if(i>=10){ping.push(p);box.push(b);inspect.push(v);}
  }
  console.log(JSON.stringify({startup_to_initialize_ms:startup,ping:stats(ping),box_eval:stats(box),inspect:stats(inspect)},null,2));
} finally {
  child.stdin.end();
  clearTimeout(watchdog);
}
