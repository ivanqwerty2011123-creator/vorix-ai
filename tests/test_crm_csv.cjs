'use strict';
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const html=fs.readFileSync('VORIX_AI_2_1_Pure_Mono.html','utf8');
const lines=html.split('\n');
const defs=['function csvCell(','function buildLeadsCsv('].map(prefix=>{const line=lines.find(x=>x.startsWith(prefix));assert.ok(line,prefix);return line});
const ctx=vm.createContext({});
vm.runInContext(defs.join('\n'),ctx);
assert.equal(ctx.csvCell('обычный текст'),'"обычный текст"');
assert.equal(ctx.csvCell('a;"b"'),'"a;""b"""');
assert.equal(ctx.csvCell(null),'""');
for(const value of ['=1+1','+79990000000','-2','@SUM(A1)','  =1','\t=1','\rhello','\nhello','\u200b=1','＝1',' \u00a0+1']){
    assert.ok(ctx.csvCell(value).startsWith('"'+String.fromCharCode(39)),JSON.stringify(value));
}
const csv=ctx.buildLeadsCsv([{id:'a',name:'Клиент',phone:'+7000',note:'a;"b"'}]);
assert.equal(csv.split('\r\n').length,2);
assert.ok(csv.includes('"Клиент"'));
assert.ok(csv.includes('"'+String.fromCharCode(39)+'+7000"'));
assert.ok(csv.includes('"a;""b"""'));
assert.ok(html.includes("actionBtn('Экспорт всех (CSV)','exportCsv'"));
assert.ok(html.includes("['lost','Неуспешно']"));
console.log('CRM CSV checks passed');
