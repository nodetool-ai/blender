// SPDX-FileCopyrightText: 2026 NodeTool Contributors
// SPDX-License-Identifier: GPL-2.0-or-later
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const binary = process.argv[2];
if (!binary) throw new Error('pass path to blender-agent');
const solver = process.argv[3] || 'manifold';
const msgs = [];
const send = (method, params) => {
  const id = msgs.length + 1;
  msgs.push({jsonrpc:'2.0', id, method, params});
  return id;
};
const call = (name, args) => send('tools/call', {name, arguments:args});
send('initialize', {protocolVersion:'2024-11-05', capabilities:{}, clientInfo:{name:'smoke',version:'1'}});
send('tools/list', {});
const first = call('eval', {base_revision:0, operations:[
  {op:'box', id:'plate', size:[80,40,6]},
  {op:'cylinder', id:'bit', radius:3, height:10, segments:64},
  {op:'instance', id:'left', source:'bit', at:[-20,0,0]},
  {op:'instance', id:'right', source:'bit', at:[20,0,0]},
  {op:'difference', id:'plate', base:'plate', cutters:['left','right']},
  ...['left','right','bit'].map(id=>({op:'remove',id}))
]});
const broken = call('eval', {base_revision:1, operations:[
  {op:'box',id:'temp',size:[1,1,1]},
  {op:'difference',id:'broken',base:'missing',cutters:['temp']}
]});
const inspect = call('inspect', {});
const stale = call('eval', {base_revision:0, operations:[{op:'remove',id:'plate'}]});
const exported = call('export', {id:'plate', filename:'batch.glb'});
const overwrite = call('export', {id:'plate', filename:'batch.glb'});
const traversal = call('export', {id:'plate', filename:'../outside.glb'});
const undo = call('tx', {action:'undo'});
const dir = mkdtempSync(join(tmpdir(),'blender-agent-'));
try {
const run = spawnSync(binary, ['--mcp',solver,'--output-dir',dir], {
  input:msgs.map(x=>JSON.stringify(x)).join('\n')+'\n',
  encoding:'utf8', timeout:120000
});
assert.equal(run.error, undefined);
assert.equal(run.status, 0, run.stderr);
const responses = new Map(run.stdout.trim().split('\n').map(line=>{
  const res = JSON.parse(line);
  return [res.id,res.result];
}));
const output = id => JSON.parse(responses.get(id).content[0].text);
assert.equal(responses.get(first).isError,false);
assert.equal(output(first).revision,1);
assert.equal(responses.get(broken).isError,true);
assert.equal(output(inspect).revision,1);
assert.deepEqual(Object.keys(output(inspect).parts),['plate']);
const plate = output(inspect).parts.plate;
assert.equal(plate.closed_edges,true);
const expected = 80*40*6 - 2*6*32*9*Math.sin(2*Math.PI/64);
assert.ok(Math.abs(Math.abs(plate.signed_volume)-expected)<0.1);
assert.equal(responses.get(stale).isError,true);
assert.deepEqual(output(undo).parts,{});
assert.equal(responses.get(exported).isError,false);
assert.equal(responses.get(overwrite).isError,true);
assert.equal(responses.get(traversal).isError,true);
const batch=readFileSync(join(dir,'batch.glb'));
assert.equal(batch.readUInt32LE(0),0x46546c67);
assert.equal(batch.length,output(exported).bytes);

  const glb = join(dir,'plate.glb');
  const demo = spawnSync(binary,['--demo',glb,solver],{encoding:'utf8',timeout:120000});
  assert.equal(demo.status,0,demo.stderr);
  const bytes = readFileSync(glb);
  assert.equal(bytes.readUInt32LE(0),0x46546c67);
  assert.equal(bytes.readUInt32LE(4),2);
  assert.equal(bytes.readUInt32LE(8),bytes.length);
  const len=bytes.readUInt32LE(12);
  assert.equal(bytes.readUInt32LE(16),0x4e4f534a);
  const json=JSON.parse(bytes.subarray(20,20+len).toString());
  assert.equal(json.asset.version,'2.0');
  assert.equal(bytes.readUInt32LE(24+len),0x004e4942);
  assert.equal(json.buffers[0].byteLength,bytes.readUInt32LE(20+len));
  assert.equal(28+len+json.buffers[0].byteLength,bytes.length);
} finally { rmSync(dir,{recursive:true,force:true}); }
console.log('Native MCP transaction, Boolean and GLB smoke checks passed.');
