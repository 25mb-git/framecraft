// Run the actual browser handlers with controlled, deferred preparation responses.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../static/public/app.js'),'utf8').replace(/^import .*;\n/,'');
function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};}
function element(){return {value:'scene',children:[],append(...items){this.children.push(...items);},replaceChildren(){this.children=[];},attachShadow(){return element();},remove(){this.removed=true;},setAttribute(){}};}
async function main(){
 const elements=new Map(),pending=new Map(),mounts=[];let submitted,lastRaw;
 const document={querySelector(key){if(!elements.has(key))elements.set(key,element());return elements.get(key);},createElement:element};
 const $=key=>document.querySelector(key);
 const fetch=async(url,options)=>{if(url==='/api/photos/prepare'){if(options.body.arrayBuffer)lastRaw=Buffer.from(await options.body.arrayBuffer());const item=deferred();pending.set(options.body.name,item);return item.promise;}if(url==='/api/preview'){submitted=JSON.parse(options.body);return {ok:true,json:async()=>({id:'test'})};}return {ok:true,text:async()=>'',json:async()=>({csrf:'test',tasks:[]})};};
 const AsyncFunction=Object.getPrototypeOf(async function(){}).constructor;
 const state=await new AsyncFunction('document','fetch','crypto','mountSelector','setInterval',source+'\nreturn {reviewSuggestions,selectionSnapshot,get refs(){return refs;},get setting(){return setting;},get refsLoading(){return refsLoading;},get settingLoading(){return settingLoading;}};')(document,fetch,require('node:crypto').webcrypto,props=>{mounts.push(props);return ()=>{};},()=>{});
 const trigger=(id,names,type='image/png')=>{const target=$(id);target.value='picker:'+names.join(',');target.files=names.map(name=>({name,type,size:100}));return target.onchange({target});};
 const waitFor=async name=>{for(let i=0;i<100&&!pending.has(name);i++)await new Promise(r=>setImmediate(r));assert.ok(pending.has(name),name);};
 const finish=async(name,image=name)=>{await waitFor(name);pending.get(name).resolve({ok:true,json:async()=>({image})});};
 const select=(ref,regions,dirty=false)=>{const props=[...mounts].reverse().find(p=>p.data.image.endsWith(ref.image));props.setStateValue('selection',{source_hash:ref.selection.source_hash,regions,dirty});};
 const region=character=>({character,kind:'box',points:[[character/3,0],[(character+1)/3,1]]});
 let job=trigger('#references',['A']);assert.equal($('#references').value,'picker:A','retain picker until its File is consumed');await finish('A');await job;
 const original=state.refs[0];assert.ok(original.editor.open);select(original,[region(0)]);const originalSelection=JSON.stringify(original.selection);
 job=trigger('#references',['B']);assert.equal($('#preview').disabled,true);await finish('B');await job;
 assert.equal(state.refs.length,2);assert.equal(original.editor.open,false);original.editor.open=true;original.editor.ontoggle();assert.equal(state.refs[1].editor.open,false);assert.equal(JSON.stringify(state.refs[0].selection),originalSelection);assert.equal($('#references').value,'');
 await trigger('#references',['overflow']);assert.equal(state.refs.length,2);assert.match($('#message').textContent,/two photos/);assert.ok(!pending.has('overflow'));
 original.card.children[1].onclick();assert.equal(state.refs[0].filename,'B');
 job=trigger('#references',['C']);await finish('C');await job;assert.deepEqual(state.refs.map(r=>r.filename),['B','C']);
 state.refs[1].card.children[1].onclick();job=trigger('#references',['B-again']);await finish('B-again','B');await job;assert.equal(state.refs.length,1);assert.match($('#message').textContent,/already added/);
 job=trigger('#references',['late']);await waitFor('late');const lateCard=$('#selectors').children.at(-1);lateCard.children[1].onclick();pending.get('late').reject(new Error('stale failure'));await job;assert.equal(state.refs.length,1);assert.notEqual($('#message').textContent,'stale failure');
 job=trigger('#references',['cancelled']);await waitFor('cancelled');$('#selectors').children.at(-1).children[1].onclick();await finish('cancelled');await job;assert.equal(state.refs.length,1);
 $('#add-character').onclick();$('#add-character').onclick();assert.equal(mounts.at(-1).data.characters.length,3);assert.equal(state.refs[0].selection.regions.length,1);assert.equal($('#preview').disabled,true);
 select(state.refs[0],[region(0),region(1),region(2)],true);assert.equal($('#preview').disabled,true);assert.match($('#preview-help').textContent,/Apply/);state.refs[0].editor.open=false;state.refs[0].editor.open=true;assert.equal(state.refs[0].selection.dirty,true);
 select(state.refs[0],[region(0),region(1),region(2)]);assert.equal($('#preview').disabled,false);
 await $('#preview').onclick();assert.equal(submitted.references[0].regions.length,3);assert.equal(submitted.characters.length,3);
 $('#characters').children[1].children[1].onclick();assert.deepEqual(state.refs[0].selection.regions.map(r=>r.character),[0,1]);assert.equal(mounts.at(-1).data.characters.length,2);assert.equal(state.refs[0].selection.regions[1].points[0][0],2/3,'remaining crop survives character reindex');
 $('#add-character').onclick();assert.deepEqual(mounts.at(-1).data.characters,['Character 1','Character 3','Character 2'],'reuse an available default name after removing the middle slot');
 select(state.refs[0],[region(0),region(1),region(2)]);
 const duplicate=$('#characters').children[2].children[0];duplicate.value='  CHARACTER 1  ';duplicate.oninput();assert.equal($('#preview').disabled,true);assert.match($('#character-error').textContent,/different name/);
 duplicate.value='New character';duplicate.oninput();assert.equal($('#preview').disabled,false);assert.equal($('#character-error').textContent,'');
 const a=trigger('#setting',['settingA']);const b=trigger('#setting',['settingB']);await finish('settingB');await b;pending.get('settingA').reject(new Error('old setting error'));await a;assert.equal(state.setting,'settingB');assert.notEqual($('#message').textContent,'old setting error');
 const c=trigger('#setting',['settingC']);await trigger('#setting',[]);await finish('settingC');await c;assert.equal(state.setting,null);
 const jpeg=trigger('#setting',['PHOTO.JPEG'],'');await finish('PHOTO.JPEG');await jpeg;assert.equal(state.setting,'PHOTO.JPEG');
 const heic=trigger('#setting',['phone.HEIC'],'image/heic');await finish('phone.HEIC');await heic;assert.equal(state.setting,'phone.HEIC');
 const invalid=trigger('#setting',['bad.png'],'');pending.get('bad.png').resolve({ok:false,json:async()=>({error:'This photo could not be opened.'})});await invalid;assert.equal(state.setting,null);assert.match($('#setting-error').textContent,/could not be opened/);
 const generic=trigger('#setting',['library-photo'],'application/octet-stream');await finish('library-photo');await generic;assert.equal(state.setting,'library-photo','generic MIME goes to actual-byte validation');
 const unknown=trigger('#setting',['photo.jpeg'],'application/x-unknown');await finish('photo.jpeg');await unknown;assert.equal(state.setting,'photo.jpeg');
 const newerA=trigger('#setting',['old-picker']);const newerB=trigger('#setting',['new-picker']);await finish('old-picker');await newerA;assert.equal($('#setting').value,'picker:new-picker','old completion cannot clear the newer picker');await finish('new-picker');await newerB;assert.equal($('#setting').value,'');
 // A setting completion must not enable generation while an appended photo is pending.
 const last=trigger('#references',['last']);await waitFor('last');const setting=trigger('#setting',['s']);await finish('s');await setting;assert.equal($('#preview').disabled,true);await finish('last');await last;
 state.refs.slice().forEach(ref=>ref.card.children[1].onclick());const batch=trigger('#references',['batchX','batchY']);await finish('batchX');await finish('batchY');await batch;assert.deepEqual(state.refs.map(ref=>ref.filename),['batchX','batchY']);
 // Suggestions are review-only until explicit acceptance, and stale edits cannot be overwritten.
 while($('#characters').children.length>1)$('#characters').children.at(-1).children[1].onclick();
 const target=state.refs[0],other=state.refs[1],before=JSON.stringify(target.selection),otherBefore=JSON.stringify(other.selection);
 const result={source_hash:target.selection.source_hash,candidates:[0,1,2].map(i=>({region:region(i),thumbnail:'AAAA',label:'Box suggestion'}))};
 state.reviewSuggestions(target,result,state.selectionSnapshot());assert.equal(JSON.stringify(target.selection),before);assert.equal($('#preview').disabled,true);target.suggestionPanel.children.at(-1).onclick();assert.equal(JSON.stringify(target.selection),before);
 state.reviewSuggestions(target,result,state.selectionSnapshot());const stalePanel=target.suggestionPanel;select(target,[region(0)],true);stalePanel.children.at(-2).onclick();assert.equal(target.selection.dirty,true);assert.match($('#message').textContent,/changed/);
 select(target,[region(0)]);state.reviewSuggestions(target,result,state.selectionSnapshot());const panel=target.suggestionPanel;for(const row of panel.children.slice(2,5))row.children[1].children[0].children[0].checked=true;panel.children.at(-2).onclick();
 assert.equal(target.selection.regions.length,3);assert.deepEqual(target.selection.regions.map(r=>r.character),[0,1,2]);assert.equal(JSON.stringify(other.selection),otherBefore);assert.equal($('#characters').children.length,3);assert.equal(target.reviewing,false);
 assert.deepEqual($('#characters').children.map(label=>label.children[0].value),['Character 1','Character 2','Character 3'],'initial suggestions allocate the lowest unused names');
 state.reviewSuggestions(target,result,state.selectionSnapshot());const followup=target.suggestionPanel;assert.deepEqual(followup.children.slice(2,5).map(row=>row.children[1].children[1].children[0].value),['0','1','2'],'follow-up suggestions default to existing characters');followup.children.at(-1).onclick();
 select(target,[region(0),region(1),{...region(2),points:[[.7,0],[1,.9]]}],true);assert.equal($('#preview').disabled,true);select(target,target.selection.regions);assert.equal(target.selection.dirty,false);
 // A failed library upload stays visible next to its photo without discarding the other photo.
 const retained=state.refs[1];state.refs[0].card.children[1].onclick();const badLibrary=trigger('#references',['library.HEIC'],'application/octet-stream');await waitFor('library.HEIC');pending.get('library.HEIC').resolve({ok:false,json:async()=>({error:'This photo could not be opened.'})});await badLibrary;assert.ok(state.refs.includes(retained));assert.match($('#upload-error').textContent,/library.HEIC/);const failed=$('#selectors').children.at(-1);assert.match(failed.children[2].textContent,/could not be opened/);failed.children[1].onclick();assert.equal(failed.removed,true);
 const library=trigger('#references',['valid-library'],'application/octet-stream');await finish('valid-library');await library;assert.ok(state.refs.includes(retained));assert.equal(state.refs.length,2);
 const pngBytes=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=','base64');
 const file=new (require('node:buffer').File)([pngBytes],'Library export',{type:'application/octet-stream'});const picker=$('#setting');picker.value='library-selection';picker.files=[file];const actualFile=picker.onchange({target:picker});assert.equal(picker.value,'library-selection');await finish('Library export');await actualFile;assert.deepEqual(lastRaw,pngBytes);assert.equal(picker.value,'');
 const html=fs.readFileSync(path.join(__dirname,'../static/public/index.html'),'utf8');assert.equal((html.match(/accept="image\/\*"/g)||[]).length,2);
 console.log('Append, remove, suggestions and photo-library upload regressions passed');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
