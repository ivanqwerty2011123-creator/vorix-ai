'use strict';
const fs=require('node:fs');
let html=fs.readFileSync('VORIX_AI_2_1_Pure_Mono.html','utf8');
function swap(from,to){if(!html.includes(from))throw Error('Missing preview anchor: '+from.slice(0,80));html=html.replace(from,()=>to)}
function section(start,end,transform){const a=html.indexOf(start),b=html.indexOf(end,a+start.length);if(a<0||b<a)throw Error('Missing preview section: '+start);html=html.slice(0,a)+transform(html.slice(a,b))+html.slice(b)}
section('async function api(', '\nasync function refresh()',()=> "async function api(){throw Error('Design preview: no server connection')}");
section('async function init(){','\ninit();',()=> "async function init(){gxVkLogin=true;gxYandex=true;gxVkRegistration=true;gxRegistration=false;gxRecovery=false;gxIdentityMail=false;gxShow('landing')}");
section('function gxLogin(){','\nfunction gxError()',s=>s.replace(/<form id="auth-form">/,'<form id="auth-form"><fieldset disabled style="border:0;padding:0;min-width:0;margin:0">').replace('</form>','</fieldset></form>').replace('data-gx="yandex"','disabled').replace('data-gx="vk-login"','disabled').replace('Используйте свой email и пароль.','Предпросмотр: ввод данных отключён.').replace('Use your email and password.','Design preview: credential entry disabled.').replace('Новый аккаунт можно создать через VK ID.','Настоящий вход доступен только на рабочем сайте.').replace('New accounts can register with VK ID.','Real sign-in is available only on the production site.'));
swap("const DKEY='vorix_ai_offline_v13'","const DKEY='veltrix_design_preview_v1'");
html=html.replace(/<link[^>]*(?:manifest|apple-touch-icon)[^>]*>/g,'');
html=html.replace(/<script>\s*if \(window\.isSecureContext && 'serviceWorker' in navigator[\s\S]*?<\/script>/,'');
swap('<body>','<body><aside style="background:#20251d;color:#fff;padding:10px 16px;font:13px/1.5 system-ui,sans-serif;text-align:center">ПРЕДПРОСМОТР / DESIGN PREVIEW · Только вымышленные данные / Synthetic data only · <a style="color:#d6ec9f;text-decoration:underline" href="https://vorix-ai.onrender.com" rel="noopener noreferrer">Рабочий сайт / Live site</a></aside>');
swap('<head>','<head><meta name="robots" content="noindex,nofollow"><meta http-equiv="Content-Security-Policy" content="connect-src &apos;none&apos;; form-action &apos;none&apos;; object-src &apos;none&apos;; base-uri &apos;none&apos;">');
fs.mkdirSync('preview-dist/support',{recursive:true});fs.mkdirSync('preview-dist/legal/preview',{recursive:true});
fs.writeFileSync('preview-dist/index.html',html);
fs.copyFileSync('support.html','preview-dist/support/index.html');
fs.copyFileSync('legal_preview.html','preview-dist/legal/preview/index.html');
console.log('Design preview built: isolated static files, API disabled, login disabled');
