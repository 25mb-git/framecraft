// Exercise the actual browser handlers with deliberately reordered image decodes.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../static/public/app.js'), 'utf8').replace(/^import .*;\n/, '');
function deferred() { let resolve, reject; const promise = new Promise((a,b) => {resolve=a;reject=b;}); return {promise,resolve,reject}; }
function element() { return {value:'scene', children:[], append(...items){this.children.push(...items);}, replaceChildren(){this.children=[];}, attachShadow(){return element();}, getContext(){return {fillRect(){},drawImage(bitmap){this.bitmap=bitmap;}};}, toDataURL(){return 'data:image/png;base64,'+this.width;}}; }
async function main() {
 const elements = new Map();
 const document = {querySelector(key){if(!elements.has(key))elements.set(key,element());return elements.get(key);},createElement:element};
 const pending = new Map();
 const createImageBitmap = file => {const item=deferred();pending.set(file.name,item);return item.promise;};
 let submitted;const mounts=[];
 const fetch = async (url,options) => {if(url==='/api/photos/prepare'){const item=deferred();pending.set(options.body.name,item);return item.promise;}if(url==='/api/preview'){submitted=JSON.parse(options.body);return {ok:true,json:async()=>({id:'test'})};}return  ({ok:true,text:async()=>'',json:async()=>({csrf:'test',tasks:[]})});};
 const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
 const state = await new AsyncFunction('document','createImageBitmap','fetch','crypto','mountSelector','setInterval', source + '\nreturn {get refs(){return refs;}, get setting(){return setting;}, get refsLoading(){return refsLoading;}, get settingLoading(){return settingLoading;}};')(document,createImageBitmap,fetch,{subtle:{digest:async()=>new Uint8Array([1]).buffer}},props=>{mounts.push(props);return ()=>{};},()=>{});
 const trigger = (id,names) => {const target=document.querySelector(id);target.files=names.map(name=>({name,type:'image/png',size:100}));return target.onchange({target});};
 const finish = name => pending.get(name).resolve({ok:true,json:async()=>({image:name})});
 const settingA=trigger('#setting',['A']);
 const settingB=trigger('#setting',['B']);
 finish('B');await settingB;const chosen=state.setting;
 pending.get('A').reject(new Error('stale error'));await settingA;
 assert.equal(state.setting,chosen);assert.notEqual(document.querySelector('#message').textContent,'stale error');
 const early=trigger('#setting',['H']);const pendingSetting=trigger('#setting',['I']);
 finish('H');await early;assert.equal(state.settingLoading,true,'stale finally cannot clear the current loading state');finish('I');await pendingSetting;
 const oldSetting=trigger('#setting',['F']);const newSetting=trigger('#setting',['G']);
 finish('G');await newSetting;const newer=state.setting;finish('F');await oldSetting;assert.equal(state.setting,newer,'old setting must not replace newer setting');
 const settingC=trigger('#setting',['C']);
 const settingD=trigger('#setting',[]);await settingD;
 finish('C');await settingC;assert.equal(state.setting,null,'old decode must not restore removed setting');
 const reference=trigger('#references',['R1','R2']);finish('R1');
 // Let first image digest complete and start decoding the second reference.
 while(!pending.has('R2'))await new Promise(resolve=>setImmediate(resolve));
 assert.equal(state.refs.length,1);assert.equal(state.refsLoading,true);
 const settingE=trigger('#setting',['E']);finish('E');await settingE;
 assert.equal(document.querySelector('#preview').disabled,true,'setting completion cannot enable partially loaded references');
 finish('R2');await reference;assert.equal(state.refs.length,2);assert.equal(document.querySelector('#preview').disabled,false);
 const oldRefs=trigger('#references',['old']);const newRefs=trigger('#references',['new']);
 finish('new');await newRefs;pending.get('old').reject(new Error('old reference error'));await oldRefs;
 assert.equal(state.refs.length,1);assert.notEqual(document.querySelector('#message').textContent,'old reference error');
 document.querySelector('#add-character').onclick();document.querySelector('#add-character').onclick();
 assert.equal(mounts.at(-1).data.characters.length,3);
 assert.equal(state.refs[0].selection.regions.length,1,'adding characters preserves prior selections');
 assert.equal(document.querySelector('#preview').disabled,true,'new characters need selections');
 const regions=[0,1,2].map(character=>({character,kind:'box',points:[[character/3,0],[(character+1)/3,1]]}));
 mounts.at(-1).setStateValue('selection',{regions,dirty:true});assert.equal(document.querySelector('#preview').disabled,true);
 mounts.at(-1).setStateValue('selection',{regions,dirty:false});assert.equal(document.querySelector('#preview').disabled,false);
 await document.querySelector('#preview').onclick();assert.equal(submitted.references[0].regions.length,3);assert.equal(submitted.characters.length,3);
 const field=document.querySelector('#setting');field.files=[{name:'PHOTO.JPEG',type:'',size:100}];const jpeg=field.onchange({target:field});finish('PHOTO.JPEG');await jpeg;assert.ok(state.setting);
 field.files=[{name:'bad.png',type:'',size:100}];const invalid=field.onchange({target:field});pending.get('bad.png').reject(new Error('Cannot decode image'));await invalid;assert.equal(state.setting,null);
 field.files=[{name:'iphone.HEIC',type:'image/heic',size:6*1024*1024}];const heic=field.onchange({target:field});finish('iphone.HEIC');await heic;assert.equal(state.setting,'iphone.HEIC');
 console.log('Upload race, multi-character and format regressions passed');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
