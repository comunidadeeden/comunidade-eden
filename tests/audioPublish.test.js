import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import vm from 'node:vm';
import crypto from 'node:crypto';
const SECRET = 'x'.repeat(40);
async function setup(existing = null) {
 const writes = [];
 const context = vm.createContext({ console, Date, URL, Buffer });
 const firebase = new vm.SyntheticModule(['getDocument','setDocument'],function(){
  this.setExport('getDocument',async()=>existing);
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
