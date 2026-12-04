'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync('VORIX_AI_2_1_Pure_Mono.html','utf8');
const def=html.split('\n').find(x=>x.startsWith('function summarizeLeads('));
assert.ok(def);
const ctx=vm.createContext({});vm.runInContext(def,ctx);
const now=new Date('2026-12-05T12:00:00Z');
const rows=[
{status:'won',value:100.25,source:'VK',created_at:'2026-12-05 08:00'},
{status:'lost',value:500,source:'__proto__',created_at:'2026-12-01 08:00'},
{status:'progress',value:200,source:'constructor',created_at:'2026-11-29 08:00'},
{status:'new',value:50,source:'VK',created_at:'2026-11-28 08:00'},
{status:'won',value:'NaN',source:'VK',created_at:'2026-10-01'},
{status:'won',value:1,source:'VK',created_at:'2026-12-06'},
{status:'won',value:1,source:'VK',created_at:'2026-11-31'}
];
const r=ctx.summarizeLeads(rows,'7',now);
assert.equal(r.total,3);assert.equal(r.wonSum,100.25);assert.equal(r.openSum,200);
assert.equal(r.closed,2);assert.equal(r.winRate,50);
assert.equal(r.sources.find(x=>x[0]==='__proto__')[1],1);
assert.equal(ctx.summarizeLeads(rows,'30',now).total,4);
assert.equal(ctx.summarizeLeads([],'all',now).winRate,null);
assert.equal(ctx.summarizeLeads(rows,'all',now).total,7);
console.log('CRM analytics checks passed');
