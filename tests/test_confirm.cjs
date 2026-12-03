const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('VORIX_AI_2_1_Pure_Mono.html','utf8');
for(const m of html.matchAll(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/gi)) new vm.Script(m[1]);
const start = html.indexOf('function vxConfirm(');
const end = html.indexOf('function gxShow(',start);
assert(start>=0 && end>start);
class Dialog extends EventTarget {
  open=false; returnValue=''; innerHTML='';
  showModal(){this.open=true}
  close(value){this.open=false;this.returnValue=value;this.dispatchEvent(new Event('close'))}
}
const dialog = new Dialog();
let focused=0;
const ctx = { $$:()=>dialog, document:{activeElement:{isConnected:true,focus(){focused++}}}, e:s=>String(s).replace(/</g,'&lt;'),tr:(ru,en)=>en };
vm.createContext(ctx);
const brandStart=html.indexOf('function brand()');
const brandEnd=html.indexOf('function render()',brandStart);
assert(brandStart>=0 && brandEnd>brandStart);
vm.runInContext(html.slice(brandStart,brandEnd),ctx);
vm.runInContext(html.slice(start,end),ctx);
(async()=>{
  let p=ctx.vxConfirm('Test','Warning','Accept');
  assert(dialog.open);
  assert(dialog.innerHTML.includes('Warning'));
  assert(dialog.innerHTML.includes('class="vx-mark"'));
  assert(dialog.innerHTML.includes('class="vx-word"'));
  assert(html.includes('.vx-confirm h2{margin:12px 0;font-family:var(--font-display)'));
  assert(dialog.innerHTML.includes('value="cancel" autofocus'));
  assert.equal(await ctx.vxConfirm('Other','Warning','Accept'),false);
  dialog.close('cancel');assert.equal(await p,false);
  p=ctx.vxConfirm('Test','Warning','Accept');
  dialog.close('accept');assert.equal(await p,true);
  p=ctx.vxConfirm('Test','Warning','Accept');
  dialog.returnValue='accept';
  dialog.dispatchEvent(new Event('cancel'));dialog.close(dialog.returnValue);assert.equal(await p,false);
  dialog.showModal=()=>{throw Error('unsupported')};
  assert.equal(await ctx.vxConfirm('Test','Warning','Accept'),false);
  assert.equal(dialog.innerHTML,'');
  assert.equal(focused,4);
  assert(html.includes("if(!accepted||!el.isConnected||el.disabled)return;"));
  assert(html.includes("if(!await vxConfirm(tr('Новые резервные коды'"));
  console.log('Dialog consent, cancellation, Escape, fail-closed and JS syntax checks passed');
})().catch(err=>{console.error(err);process.exitCode=1});
