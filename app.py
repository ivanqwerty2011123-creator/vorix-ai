#!/usr/bin/env python3
"""Apply VELTRIX email verification to a local checkout. No deployment or network calls.
Run from the repository root: python veltrix_identity_update.py --check
Then: python veltrix_identity_update.py
"""
import argparse
import ast
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


def replace_once(text, old, new):
    count = text.count(old)
    if count != 1:
        raise ValueError(f'Expected exactly one matching source anchor, found {count}: {old[:100]!r}. No changes written.')
    return text.replace(old, new, 1)


IDENTITY = '''# Email verification: codes are never stored in plaintext or returned to the browser.
def identity_configured():
    return bool(os.getenv('RESEND_API_KEY','').strip() and os.getenv('IDENTITY_FROM','').strip())

def identity_digest(email, code):
    return hmac.new(os.environ['SESSION_SECRET'].encode(), ('veltrix-register:'+email+':'+code).encode(), hashlib.sha256).hexdigest()

def send_identity_code(email, code):
    try:
        response=requests.post('https://api.resend.com/emails', headers={'Authorization':'Bearer '+os.environ['RESEND_API_KEY'].strip()}, json={'from':os.environ['IDENTITY_FROM'].strip(),'to':[email],'subject':'VELTRIX — confirmation code','text':f'Your VELTRIX registration code: {code}\\nExpires in 10 minutes. If you did not request it, ignore this email.'}, timeout=(4, 10), allow_redirects=False)
        return 200 <= response.status_code < 300
    except requests.RequestException:
        return False

@app.post('/api/register/code')
def request_registration_code():
    if not registration_open():return err('Регистрация пока закрыта',503)
    b=body();email=str(b.get('email','')).strip().lower()
    if len(email)>254 or not re.fullmatch(r'[^\\s@]+@[^\\s@]+\\.[^\\s@]+',email):return err('Введите корректный email')
    key=hashlib.sha256(email.encode()).hexdigest()
    if not budget('identity_send','global',3600,30) or not budget('identity_send','global',86400,80) or not budget('identity_send',key,60,1) or not budget('identity_send',key,3600,3):return err('Лимит отправки кодов. Попробуйте позже.',429)
    with lock:
        with tx() as c:
            exists=sql(c,'SELECT id FROM veltrix_users WHERE email=?',(email,)).fetchone()
        if email==owner() or exists:return jsonify(ok=True)
        code=f'{secrets.randbelow(1000000):06d}'
        digest=identity_digest(email,code);expires=int(time.time())+600
        # Keep the existing code valid if the mail provider rejects this request.
        if not send_identity_code(email,code):return err('Не удалось отправить письмо. Проверьте адрес и настройки почты.',503)
        with tx() as c:
            sql(c,'DELETE FROM veltrix_email_codes WHERE expires<=?',(int(time.time()),))
            sql(c,'INSERT INTO veltrix_email_codes(email,digest,expires,attempts) VALUES (?,?,?,0) ON CONFLICT(email) DO UPDATE SET digest=excluded.digest,expires=excluded.expires,attempts=0',(email,digest,expires))
    return jsonify(ok=True)

'''


def patch_server(src):
    src=replace_once(src,"and os.getenv('PUBLIC_REGISTRATION')=='1')","and os.getenv('PUBLIC_REGISTRATION')=='1' and identity_configured())")
    anchor="            sql(c,'CREATE TABLE IF NOT EXISTS veltrix_users (id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)')"
    src=replace_once(src,anchor,anchor+"\n            sql(c,'CREATE TABLE IF NOT EXISTS veltrix_email_codes (email TEXT PRIMARY KEY, digest TEXT NOT NULL, expires BIGINT NOT NULL, attempts INTEGER NOT NULL)')")
    src=replace_once(src,"'/api/register','/api/health'","'/api/register','/api/register/code','/api/health'")
    src=replace_once(src,"@app.post('/api/register')\ndef register():",IDENTITY+"@app.post('/api/register')\ndef register():")
    anchor="    uid=uuid.uuid4().hex;password_hash=generate_password_hash(password,method='scrypt');data=initial();data['workspace']['name']=company\n    with tx() as c:\n        row=sql(c,'INSERT INTO veltrix_users"
    replacement="""    code=str(b.get('code','')).strip()
    if not re.fullmatch(r'[0-9]{6}',code):return err('Введите шестизначный код из письма')
    key=hashlib.sha256(email.encode()).hexdigest()
    if not budget('identity_verify',key,3600,12):return err('Слишком много попыток. Попробуйте позже.',429)
    uid=uuid.uuid4().hex;password_hash=generate_password_hash(password,method='scrypt');data=initial();data['workspace']['name']=company
    with tx() as c:
        # Atomic attempt counter works with SQLite and PostgreSQL. Only a valid,
        # unexpired code can be consumed; competing requests cannot reuse it.
        attempt=sql(c,'UPDATE veltrix_email_codes SET attempts=attempts+1 WHERE email=? AND expires>? AND attempts<5 RETURNING digest',(email,int(time.time()))).fetchone()
        if not attempt or not hmac.compare_digest(attempt[0],identity_digest(email,code)):return err('Неверный или просроченный код. Запросите новый.')
        consumed=sql(c,'DELETE FROM veltrix_email_codes WHERE email=? AND digest=? AND expires>? RETURNING email',(email,attempt[0],int(time.time()))).fetchone()
        if not consumed:return err('Код уже использован или истёк')
        row=sql(c,'INSERT INTO veltrix_users"""
    src=replace_once(src,anchor,replacement)
    ast.parse(src)
    return src


CODE_FIELD='''<div class="field"><label for="gx-code">${tr('Код из письма','Email confirmation code')}</label><input id="gx-code" class="control" name="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required><button id="gx-send-code" class="gx-btn gx-btn-outline" type="button">${tr('Отправить код','Send code')}</button><p class="gx-note" id="gx-code-status" role="status" aria-live="polite">${tr('Код действует 10 минут.','The code expires in 10 minutes.')}</p></div>'''
CODE_JS='''document.addEventListener('click',async evt=>{const btn=evt.target.closest('#gx-send-code');if(!btn)return;const email=document.getElementById('gx-email'), status=document.getElementById('gx-code-status');if(!email||!status||!email.reportValidity())return;btn.disabled=true;status.textContent=tr('Отправляем код…','Sending code…');try{await api('/register/code','POST',{email:email.value.trim()});status.textContent=tr('Если адрес доступен для регистрации, код отправлен. Проверьте входящие и спам.','If the address is eligible, a code has been sent. Check your inbox and spam.')}catch(err){status.textContent=gxLang==='ru'?err.message:'Could not send code. Please try again later.'}finally{if(btn.isConnected)btn.disabled=false}});
'''


def patch_html(src):
    old="Понимаю, что это тестовая версия без подтверждения email и восстановления пароля. Не буду вводить реальные данные клиентов."
    src=replace_once(src,old,"Понимаю, что это тестовая версия без восстановления пароля. Не буду вводить реальные данные клиентов.")
    src=replace_once(src,"I understand this is a beta without email verification or password recovery. I will not enter real customer data.","I understand this is a beta without password recovery. I will not enter real customer data.")
    # Scope the insertion to gxRegister so login remains unchanged.
    start=src.index('function gxRegister()');end=src.index('\n',start)
    section=src[start:end]
    anchor='<label class="gx-note" style="display:flex;gap:8px;align-items:flex-start">'
    section=replace_once(section,anchor,CODE_FIELD+anchor)
    src=src[:start]+section+src[end:]
    anchor="document.addEventListener('submit',evt=>{const f=evt.target;"
    src=replace_once(src,anchor,CODE_JS+anchor)
    return src


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--check',action='store_true');p.add_argument('--root',type=Path,default=Path.cwd());args=p.parse_args()
    server=args.root/'app.py';html=args.root/'VORIX_AI_2_1_Pure_Mono.html'
    originals=[server.read_text(encoding='utf-8'),html.read_text(encoding='utf-8')]
    patched=[patch_server(originals[0]),patch_html(originals[1])]
    if shutil.which('node'):
        with tempfile.TemporaryDirectory() as d:
            for i, match in enumerate(re.finditer(r'<script\b([^>]*)>(.*?)</script\s*>',patched[1],re.I|re.S)):
                attrs,script=match.groups()
                if 'src=' in attrs or ('type=' in attrs and 'javascript' not in attrs and 'module' not in attrs):continue
                f=Path(d)/f'script-{i}.js';f.write_text(script,encoding='utf-8');subprocess.run(['node','--check',str(f)],check=True)
    else:print('Node.js unavailable: JS syntax check skipped.')
    if args.check:
        print('Source anchors and available syntax checks passed. No files written.');return
    for path in (server,html):
        backup=path.with_name(path.name+'.identity-backup')
        if backup.exists():raise FileExistsError(f'Backup already exists: {backup}')
    for path in (server,html):shutil.copy2(path,path.with_name(path.name+'.identity-backup'))
    for path,content in zip((server,html),patched):path.write_text(content,encoding='utf-8')
    print('Updated app.py and VORIX_AI_2_1_Pure_Mono.html. Backups saved; do not commit backup files. Test before deploying.')

if __name__=='__main__':main()
