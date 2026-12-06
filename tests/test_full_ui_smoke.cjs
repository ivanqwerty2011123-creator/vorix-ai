'use strict';
// Execute all actual inline scripts with a small DOM/network fixture.
// This is a startup regression test, not a visual or full-browser E2E test.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync('VORIX_AI_2_1_Pure_Mono.html','utf8');
const scripts=[...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)].map(x=>x[1]);
assert.ok(scripts.length>0);
for(const script of scripts)new vm.Script(script);
assert.ok(html.includes('Enable JavaScript to use VELTRIX.'));
function fixture(lang,scenario){
 const elements=new Map(),events=new Map(),requests=[],errors=[];
 const element=id=>{
  if(!elements.has(id))elements.set(id,{innerHTML:'',style:{},dataset:{},querySelector:()=>null});
  return elements.get(id);
 };
 const document={getElementById:element,documentElement:{},body:{style:{}},addEventListener:(name,fn)=>{if(!events.has(name))events.set(name,[]);events.get(name).push(fn)},querySelector:()=>null};
 const window={addEventListener:()=>{},scrollTo:()=>{},isSecureContext:false,history:{replaceState(){}}};
 const location={protocol:scenario==='offline'?'file:':'https:',href:'https://test.example.invalid/',search:scenario==='vk-callback-error'?'?vk_login_status=error':'',pathname:'/'};
 const state={workspace:{name:'Smoke company',agent:'Smoke assistant',tone:'friendly',greeting:'Hello'},leads:[],knowledge:[],messages:[],flows:[{key:'answer',enabled:true},{key:'lead',enabled:false}],email:'smoke@example.invalid',active_sessions:1,email_verified:true,subscription:{plan:'free',free_launch:true,branded_replies:false,payments_enabled:false,catalog:[]},ai_connected:false,usage:{ai_daily:{limit:20,used:3,remaining:17,resets_at:1700006400},chat_minute:{limit:8,used:2,remaining:6,resets_at:1700000040}}};
 const fetch=async path=>{
  requests.push(path);
  if(scenario==='failure')throw new Error('test network failure');
  const data=path==='/api/me'?{authenticated:scenario==='online',vk_login:scenario==='vk-callback-error'}:path==='/api/state'?state:path==='/api/vk/status'?{identity_linked:true,vk_user_id:123,communities:[],setup:{enrollment_allowed:false,storage_ready:false,queue_enabled:false,drafts_enabled:false,worker_recent:false}}:null;
  assert.ok(data,'unexpected network request '+path);
  return {ok:true,json:async()=>structuredClone(data)};
 };
 const ctx=vm.createContext({document,window,location,navigator:{language:lang},localStorage:{getItem:()=>null},fetch,URL,URLSearchParams,console:{warn:()=>{},error:e=>errors.push(String(e))},setTimeout:()=>0,clearTimeout:()=>{},history:window.history});
 return {ctx,element,events,requests,errors};
}
async function run(lang,scenario){
 const {ctx,element,events,requests,errors}=fixture(lang,scenario);
 for(const script of scripts)vm.runInContext(script,ctx,{timeout:3000});
 // Wait for the mocked asynchronous boot to finish.
 await new Promise(resolve=>setImmediate(resolve));
 const app=()=>element('app').innerHTML;
 assert.ok(app().length>500,lang+' '+scenario+' failed to render');
 if(scenario==='online'){
  assert.ok(app().includes('app-shell'),lang+' workspace boot failed');
  assert.ok(app().includes('Smoke company'));
  for(const page of ['leads','agent','knowledge','flows','analytics','vk','settings','overview']){
   const target={id:'',dataset:{page},closest:()=>({dataset:{page}})};
   // Only the actual workspace navigation handler matches its selector.
   for(const listener of events.get('click')||[]){
    const evt={target:{...target,closest:selector=>selector.includes('[data-page]')?target:null},preventDefault(){}};
    await listener(evt);
   }
   await new Promise(resolve=>setImmediate(resolve));
   assert.ok(app().includes('app-shell'),page+' failed');
   assert.ok(app().includes('page-content'));
   if(page==='vk'){
    assert.ok(app().includes(lang==='ru'?'Готовность интеграции':'Integration readiness'));
    assert.ok(app().includes(lang==='ru'?'Не готово':'Not ready'));
    assert.ok(app().includes('type="submit" disabled'));
   }
   if(page==='settings'){
    assert.ok(app().includes(lang==='ru'?'Использование ресурсов':'Resource usage'));
    assert.ok(app().includes('17 / 20'));
    assert.ok(app().includes('6 / 8'));
    assert.ok(app().includes('<progress'));
    assert.ok(app().includes(lang==='ru'?'Бесплатный доступ':'Free access'));
    assert.ok(!app().includes('Target AI allowance'));
    assert.ok(!app().includes('Целевой AI-лимит'));
    assert.ok(!app().includes('99 ₽'));
   }
  }
  assert.ok(requests.includes('/api/vk/status'));
 }else{
  assert.ok(app().includes('global-site'));
  if(scenario==='failure')assert.ok(app().includes(lang==='ru'?'Сервер временно недоступен':'Server temporarily unavailable'));
  if(scenario==='offline')assert.equal(requests.length,0);
  if(scenario==='vk-callback-error'){
   assert.ok(app().includes('data-gx="vk-login"'));
   assert.equal(element('gx-form-error').hidden,false);
   assert.ok(element('gx-form-error').textContent.includes(lang==='ru'?'Не удалось войти через VK ID':'VK ID sign-in failed'));
   assert.ok(!app().includes('gx-error'));
  }
 }
 assert.deepEqual(errors,[]);
}
(async()=>{for(const lang of ['ru','en'])for(const scenario of ['online','guest','failure','offline','vk-callback-error'])await run(lang,scenario);console.log('Full UI startup smoke checks passed')})().catch(err=>{console.error(err);process.exitCode=1});
