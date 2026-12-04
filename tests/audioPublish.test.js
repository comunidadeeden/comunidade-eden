import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import vm from 'node:vm';
import crypto from 'node:crypto';
const SECRET = 'x'.repeat(40);
async function setup(existing = null, {scripts = {}, admin = false} = {}) {
 const writes = [];
 const context = vm.createContext({ console, Date, URL, Buffer });
 const firebase = new vm.SyntheticModule(['getAuthUserByIdToken','getDocument','setDocument'],function(){
  this.setExport('getAuthUserByIdToken',async t=>t==='admin-token'?{uid:'u1',email:'a@b.com'}:(()=>{throw new Error('invalid')})());
  this.setExport('getDocument',async(c,id)=>c==='dailyAudioScripts'?scripts[id]||null:c==='users'?{role:admin?'admin':'student'}:existing);
  this.setExport('setDocument',async(...args)=>{writes.push(args);});
 },{context});
 const cryptoModule = new vm.SyntheticModule(['default'],function(){this.setExport('default',crypto);},{context});
 const hash = crypto.createHash('sha256').update(SECRET).digest('hex');
 const source = (await fs.readFile(new URL('../api/audio/publish.js',import.meta.url),'utf8')).replace(/(SECRET_SHA256 = ')[0-9a-f]{64}/,`$1${hash}`);
 const mod = new vm.SourceTextModule(source,{context});
 await mod.link(name=>name==='node:crypto'?cryptoModule:firebase);await mod.evaluate();
 const call = async (method, data, token = SECRET) => {const res={code:0,body:null,status(c){this.code=c;return this;},json(b){this.body=b;return this;},setHeader(){}};await mod.namespace.default({method,headers:{authorization:`Bearer ${token}`},query:data,body:data},res);return res;};
 return {call,writes};
}
const audio = {date:'04-12-2026',title:'Tema',subtitle:'Tag',description:'Texto',audioUrl:'https://exemplo.com/a.mp3'};
test('rejects wrong or empty secrets',async()=>{
 assert.equal((await (await setup()).call('POST',audio,'errado')).code,401);
 assert.equal((await (await setup()).call('POST',audio,'')).code,401);
});
test('publishes with the fields the panel uses',async()=>{
 const {call,writes}=await setup();assert.equal((await call('POST',audio)).code,201);
 assert.equal(writes[0][0],'dailyAudios');assert.equal(writes[0][1],'04-12-2026');
 assert.equal(writes[0][2].audioUrl,audio.audioUrl);assert.ok(writes[0][2].createdAt);
});
test('never overwrites an existing audio',async()=>{
 const {call,writes}=await setup({audioUrl:'https://x.com/a.mp3'});
 assert.equal((await call('GET',audio)).body.exists,true);
 assert.equal((await call('POST',audio)).code,409);assert.equal(writes.length,0);
});
test('validates date and URL',async()=>{
 const {call,writes}=await setup();
 assert.equal((await call('POST',{...audio,date:'31-02-2026'})).code,400);
 assert.equal((await call('POST',{...audio,audioUrl:'http://x.com/a.mp3'})).code,400);assert.equal(writes.length,0);
});

test('saves the script apart from the public audio document',async()=>{
 const {call,writes}=await setup();assert.equal((await call('POST',{...audio,script:'Bom dia'})).code,201);
 assert.equal(writes[0][0],'dailyAudioScripts');assert.equal(writes[0][2].script,'Bom dia');
 assert.equal(writes[1][0],'dailyAudios');assert.equal('script' in writes[1][2],false);
});
test('only admins read the script',async()=>{
 const scripts={'04-12-2026':{script:'Texto'}};
 assert.equal((await (await setup(null,{scripts,admin:true})).call('GET',{date:'04-12-2026',script:'1'},'admin-token')).body.script,'Texto');
 assert.equal((await (await setup(null,{scripts,admin:false})).call('GET',{date:'04-12-2026',script:'1'},'admin-token')).code,401);
 assert.equal((await (await setup(null,{scripts,admin:true})).call('POST',audio,'admin-token')).code,401);
 assert.equal((await (await setup(null,{scripts,admin:true})).call('GET',{date:'04-12-2026'},'admin-token')).code,401);
});
test('backfills a script once without touching the audio',async()=>{
 const {call,writes}=await setup({audioUrl:'https://x.com/a.mp3'});
 assert.equal((await call('POST',{date:'04-12-2026',script:'Texto',onlyScript:true})).code,201);
 assert.equal(writes.length,1);assert.equal(writes[0][0],'dailyAudioScripts');
 const again=await setup({audioUrl:'https://x.com/a.mp3'},{scripts:{'04-12-2026':{script:'x'}}});
 assert.equal((await again.call('POST',{date:'04-12-2026',script:'Novo',onlyScript:true})).code,409);
});
