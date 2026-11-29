import mountSelector from '/assets/canvas.js';
const $=selector=>document.querySelector(selector);
let characters=['Character 1'];
const pendingPhotos=new Map();let nextPhoto=0,photoQueue=Promise.resolve();
let csrf='', tasks=[], refs=[], setting=null, busy=false, loading=false, settingVersion=0, refsLoading=false, settingLoading=false;
const [canvasHTML,canvasCSS]=await Promise.all(['/assets/canvas.html','/assets/canvas.css'].map(url=>fetch(url).then(r=>r.text())));
function message(text,error=false){$('#message').textContent=text;$('#message').className=error?'error':'';}
async function api(url,data){const response=await fetch(url,{method:data===undefined?'GET':'POST',headers:data===undefined?{}:{'Content-Type':'application/json','X-Framecraft-CSRF':csrf},body:data===undefined?undefined:JSON.stringify(data)});const result=await response.json();if(!response.ok)throw new Error(result.error||'Request failed. Please try again.');return result;}
function characterKey(name){return name.trim().toLowerCase().replace(/ß/g,'ss').replace(/ς/g,'σ');}
function ready(){ const names=characters.map(characterKey);const duplicateNames=new Set(names).size!==names.length;$('#character-error').textContent=duplicateNames?'Give each character a different name.':'';refsLoading=pendingPhotos.size>0;$('#photo-count').textContent=`${refs.length+pendingPhotos.size} of 2 photos${pendingPhotos.size?' · preparing…':''}`;$('#preview').disabled=duplicateNames||loading||refsLoading||settingLoading||busy||!csrf||!refs.length||refs.some(r=>!r||r.selection.dirty||!r.selection.regions.length)||characters.some((name,index)=>!name.trim()||!refs.some(r=>r.selection.regions.some(region=>region.character===index)))||refs.reduce((n,r)=>n+r.selection.regions.length,0)+(setting?1:0)>6||!$('#description').value.trim()||!$('#prompt').value.trim(); }
async function loadImage(file){
 if(file.size>20*1024*1024)throw new Error('Choose a photo smaller than 20 MB.');
 const allowed=['image/png','image/jpeg','image/webp','image/heic','image/heif','image/heic-sequence','image/heif-sequence'];
 if(!(file.type?allowed.includes(file.type):/\.(png|jpe?g|webp|heic|heif)$/i.test(file.name)))throw new Error('Choose an iPhone photo, PNG, JPG, or WebP. RAW files and videos are not supported.');
 const prepare=async()=>{const response=await fetch('/api/photos/prepare',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-Framecraft-CSRF':csrf},body:file});
 const result=await response.json();if(!response.ok)throw new Error(result.error||'This photo could not be opened.');return result.image;};
 return prepare();
}

function renderCharacters(){
 const host=$('#characters');host.replaceChildren();characters.forEach((name,index)=>{const label=document.createElement('label');label.textContent='Character '+(index+1)+' name';const input=document.createElement('input');input.value=name;input.maxLength=80;input.oninput=()=>{characters[index]=input.value;refs.forEach(ref=>ref.remount());ready();};label.append(input);if(characters.length>1){const remove=document.createElement('button');remove.type='button';remove.textContent='Remove character';remove.onclick=()=>{characters=characters.filter((_,i)=>i!==index);refs.forEach(ref=>{ref.selection={...ref.selection,regions:ref.selection.regions.filter(region=>region.character!==index).map(region=>({...region,character:region.character>index?region.character-1:region.character}))};ref.remount(true);});renderCharacters();ready();};label.append(remove);}host.append(label);});
 $('#add-character').disabled=characters.length>=3;
}
$('#add-character').onclick=()=>{if(characters.length>=3)return;let number=1;const used=new Set(characters.map(characterKey));while(used.has(characterKey('Character '+number)))number++;characters.push('Character '+number);renderCharacters();refs.forEach(ref=>ref.remount());message('Select the new character name above the photo, draw its region, then apply selections.');ready();};
renderCharacters();
function mountPhoto(ref,card){
 const encoded=ref.image,digest=ref.selection.source_hash;
  const host=document.createElement('div');host.className='selection-host';const root=host.attachShadow({mode:'open'});root.innerHTML=canvasHTML;const style=document.createElement('style');style.textContent=canvasCSS;root.append(style);card.append(host);
  const data={source_hash:digest,image:'data:image/png;base64,'+encoded,characters,selection:ref.selection,disabled:false};
  let dispose;ref.dispose=()=>{if(dispose)dispose();};ref.remount=(reset=false)=>{if(dispose)dispose();if(reset)root._framecraftSelection=null;dispose=mountSelector({data:{...data,characters,selection:ref.selection},parentElement:root,setStateValue:(key,value)=>{ref.selection=value;ready();}});};ref.remount();
  const precise=document.createElement('details');precise.className='precision';const summary=document.createElement('summary');summary.textContent='Keyboard alternative: precise box';precise.append(summary);
  const inputs=[];for(const [label,value] of [['Left',0],['Top',0],['Right',1],['Bottom',1]]){const wrapper=document.createElement('label');wrapper.textContent=label+' ';const input=document.createElement('input');input.type='number';input.min=0;input.max=1;input.step=.01;input.value=value;input.oninput=()=>{ref.selection.dirty=true;ready();};wrapper.append(input);precise.append(wrapper);inputs.push(input);}
  const apply=document.createElement('button');apply.textContent='Apply precise box';apply.onclick=()=>{const [l,t,r,b]=inputs.map(i=>Number(i.value));if(![l,t,r,b].every(n=>Number.isFinite(n)&&n>=0&&n<=1)||l>=r||t>=b){message('Use a box with left < right and top < bottom, within 0–1.',true);return;}const active=Number(root.querySelector('#character').value);ref.selection={source_hash:digest,dirty:false,regions:[...ref.selection.regions.filter(region=>region.character!==active),{character:active,kind:'box',points:[[l,t],[r,b]]}]};ref.remount(true);ready();};precise.append(apply);card.append(precise);

}
function removePhoto(id){
 const pending=pendingPhotos.get(id);if(pending){pendingPhotos.delete(id);pending.card.remove();}
 const ref=refs.find(ref=>ref.id===id);if(ref){ref.dispose();ref.card.remove();refs=refs.filter(item=>item.id!==id);}
 ready();
}
$('#references').onchange=async event=>{
 const files=[...event.target.files];event.target.value='';
 if(!files.length)return;
 if(refs.length+pendingPhotos.size+files.length>2){message('You can add up to two photos. Remove a photo before adding another.',true);ready();return;}
 const jobs=files.map(file=>{
  const id=++nextPhoto,card=document.createElement('section');card.className='photo-card';
  const title=document.createElement('h3');title.textContent=file.name;const remove=document.createElement('button');remove.type='button';remove.textContent='Remove photo';remove.onclick=()=>removePhoto(id);
  const status=document.createElement('p');status.textContent='Preparing photo…';card.append(title,remove,status);$('#selectors').append(card);pendingPhotos.set(id,{card});ready();
  const prepare=async()=>{
   if(!pendingPhotos.has(id))return;
   try{
    const encoded=await loadImage(file);if(!pendingPhotos.has(id))return;
    const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(encoded)))].map(b=>b.toString(16).padStart(2,'0')).join('');if(!pendingPhotos.has(id))return;
    if(refs.some(ref=>ref.selection.source_hash===digest)){message('That photo is already added. Your existing selection is unchanged.');card.remove();return;}
    const ref={id,card,filename:file.name,image:encoded,selection:{source_hash:digest,regions:[{character:0,kind:'box',points:[[0,0],[1,1]]}],dirty:false}};
    refs.push(ref);status.remove();mountPhoto(ref,card);message('Photo added. Apply any selection changes before creating the preview.');
   }catch(error){if(pendingPhotos.has(id)){card.remove();message(error.message,true);}}
   finally{pendingPhotos.delete(id);ready();}
  };
  const job=photoQueue.then(prepare);photoQueue=job.catch(()=>{});return job;
 });
 await Promise.all(jobs);
};
$('#setting').onchange=async event=>{const version=++settingVersion;setting=null;settingLoading=true;ready();try{const encoded=event.target.files[0]?await loadImage(event.target.files[0]):null;if(version===settingVersion)setting=encoded;}catch(error){if(version===settingVersion){event.target.value='';message(error.message,true);}}finally{if(version===settingVersion){settingLoading=false;ready();}}};
for(const field of ['#description','#prompt'])$(field).oninput=ready;
$('#preview').onclick=async()=>{loading=true;ready();try{const result=await api('/api/preview',{references:refs.map(ref=>({image:ref.image,regions:ref.selection.regions})),characters:characters.map(name=>({name,description:$('#description').value})),settings:setting?[setting]:[],description:$('#description').value,prompt:$('#prompt').value,narration:$('#narration').value});tasks.unshift({id:result.id});message('Your scene is in the queue.');await update();}catch(error){message(error.message,true);}finally{loading=false;ready();render();}};
async function act(id,action){loading=true;ready();render();try{const result=await api('/api/tasks/'+id+'/'+action,{});if(result.id)tasks.unshift({id:result.id});await update();}catch(error){message(error.message,true);}finally{loading=false;ready();render();}}
function render(){
 const root=$('#jobs');root.replaceChildren();const heading=document.createElement('h2');heading.textContent='Your session';root.append(heading);
 if(!tasks.length){const p=document.createElement('p');p.textContent='Your previews and videos will appear here.';root.append(p);}
 for(const task of tasks){const card=document.createElement('article');card.className='job';const title=document.createElement('h3');title.textContent=task.kind==='film'?'Three-second video':'Scene preview';card.append(title);const state=document.createElement('p');state.className='status';state.textContent=task.status==='queued'?'Queued · position '+task.queue_position:task.status==='running'?'Rendering on the Mac mini…':task.status;card.append(state);
  if(['queued','running','preparing'].includes(task.status)){const cancel=document.createElement('button');cancel.textContent='Cancel my job';cancel.disabled=loading;cancel.onclick=()=>act(task.id,'cancel');card.append(cancel);}
  if(task.error){const p=document.createElement('p');p.className='error';p.textContent=task.error;card.append(p);}
  if(task.status==='complete'){const media=document.createElement(task.kind==='film'?'video':'img');media.src='/api/tasks/'+task.id+'/media';if(task.kind==='film'){media.controls=true;media.preload='metadata';}else media.alt='Your generated scene preview';card.append(media);
   if(task.kind==='images'){const approve=document.createElement('button');approve.className='primary';approve.textContent='Approve this preview and animate';approve.disabled=busy||loading;approve.onclick=()=>act(task.id,'animate');card.append(approve);}else{const link=document.createElement('a');link.className='download';link.href=media.src;link.download='framecraft-scene.mp4';link.textContent='Download video';card.append(link);}}
  root.append(card);
 }
}
async function update(){if(!tasks.length){ready();return;}try{tasks=await Promise.all(tasks.map(item=>api('/api/tasks/'+item.id)));busy=tasks.some(t=>['queued','running','preparing'].includes(t.status));render();ready();}catch(error){message(error.message,true);}}
try{const session=await api('/api/session');csrf=session.csrf;tasks=session.tasks;await update();ready();}catch(error){message(error.message,true);}
setInterval(()=>{if(busy)update();},2000);
