import mountSelector from '/assets/canvas.js';
const $=selector=>document.querySelector(selector);
let characters=['Character 1'];
let csrf='', tasks=[], refs=[], setting=null, busy=false, loading=false, uploadVersion=0, settingVersion=0, refsLoading=false, settingLoading=false;
const [canvasHTML,canvasCSS]=await Promise.all(['/assets/canvas.html','/assets/canvas.css'].map(url=>fetch(url).then(r=>r.text())));
function message(text,error=false){$('#message').textContent=text;$('#message').className=error?'error':'';}
async function api(url,data){const response=await fetch(url,{method:data===undefined?'GET':'POST',headers:data===undefined?{}:{'Content-Type':'application/json','X-Framecraft-CSRF':csrf},body:data===undefined?undefined:JSON.stringify(data)});const result=await response.json();if(!response.ok)throw new Error(result.error||'Request failed. Please try again.');return result;}
function ready(){ $('#preview').disabled=loading||refsLoading||settingLoading||busy||!csrf||!refs.length||refs.some(r=>!r||r.selection.dirty||!r.selection.regions.length)||characters.some((name,index)=>!name.trim()||!refs.some(r=>r.selection.regions.some(region=>region.character===index)))||refs.reduce((n,r)=>n+r.selection.regions.length,0)+(setting?1:0)>6||!$('#description').value.trim()||!$('#prompt').value.trim(); }
async function loadImage(file){
 if(!(file.type?['image/png','image/jpeg','image/webp'].includes(file.type):/\.(png|jpe?g|webp)$/i.test(file.name)))throw new Error('Choose a PNG, JPG, JPEG, or WebP image.');
 if(file.size>2*1024*1024)throw new Error('This image is larger than 2 MB. Choose a smaller image.');
 const bitmap=await createImageBitmap(file);if(bitmap.width*bitmap.height>4000000){bitmap.close();throw new Error('Use images with at most four million pixels.');}
 const canvas=document.createElement('canvas');const scale=Math.min(1,1024/Math.max(bitmap.width,bitmap.height));canvas.width=Math.round(bitmap.width*scale);canvas.height=Math.round(bitmap.height*scale);const ctx=canvas.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);bitmap.close();
 const encoded=canvas.toDataURL('image/png').split(',')[1];if(encoded.length>2796204)throw new Error('The prepared image is too large; use a smaller photo.');return encoded;
}
function renderCharacters(){
 const host=$('#characters');host.replaceChildren();characters.forEach((name,index)=>{const label=document.createElement('label');label.textContent='Character '+(index+1)+' name';const input=document.createElement('input');input.value=name;input.maxLength=80;input.oninput=()=>{characters[index]=input.value;refs.forEach(ref=>ref.remount());ready();};label.append(input);host.append(label);});
 $('#add-character').disabled=characters.length>=3;
}
$('#add-character').onclick=()=>{if(characters.length>=3)return;characters.push('Character '+(characters.length+1));renderCharacters();refs.forEach(ref=>ref.remount());message('Select the new character name above the photo, draw its region, then apply selections.');ready();};
renderCharacters();
$('#references').onchange=async event=>{
 const version=++uploadVersion;
 refs=[];$('#selectors').replaceChildren();refsLoading=true;ready();
 const files=[...event.target.files];if(!files.length||files.length>2){message('Choose one or two character photos.',true);refsLoading=false;ready();return;}
 try{for(const [index,file] of files.entries()){
  const encoded=await loadImage(file);if(version!==uploadVersion)return;
  const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(encoded)))].map(b=>b.toString(16).padStart(2,'0')).join('');if(version!==uploadVersion)return;
  const ref={image:encoded,selection:{source_hash:digest,regions:[{character:0,kind:'box',points:[[0,0],[1,1]]}],dirty:false}};refs.push(ref);
  const host=document.createElement('div');host.className='selection-host';const root=host.attachShadow({mode:'open'});root.innerHTML=canvasHTML;const style=document.createElement('style');style.textContent=canvasCSS;root.append(style);$('#selectors').append(host);
  const data={source_hash:digest,image:'data:image/png;base64,'+encoded,characters,selection:ref.selection,disabled:false};
  let dispose;ref.remount=()=>{if(dispose)dispose();dispose=mountSelector({data:{...data,characters,selection:ref.selection},parentElement:root,setStateValue:(key,value)=>{ref.selection=value;ready();}});};ref.remount();
  const precise=document.createElement('details');precise.className='precision';const summary=document.createElement('summary');summary.textContent='Keyboard alternative: precise box';precise.append(summary);
  const inputs=[];for(const [label,value] of [['Left',0],['Top',0],['Right',1],['Bottom',1]]){const wrapper=document.createElement('label');wrapper.textContent=label+' ';const input=document.createElement('input');input.type='number';input.min=0;input.max=1;input.step=.01;input.value=value;input.oninput=()=>{ref.selection.dirty=true;ready();};wrapper.append(input);precise.append(wrapper);inputs.push(input);}
  const apply=document.createElement('button');apply.textContent='Apply precise box';apply.onclick=()=>{const [l,t,r,b]=inputs.map(i=>Number(i.value));if(![l,t,r,b].every(n=>Number.isFinite(n)&&n>=0&&n<=1)||l>=r||t>=b){message('Use a box with left < right and top < bottom, within 0–1.',true);return;}const active=Number(root.querySelector('#character').value);ref.selection={source_hash:digest,dirty:false,regions:[...ref.selection.regions.filter(region=>region.character!==active),{character:active,kind:'box',points:[[l,t],[r,b]]}]};if(dispose)dispose();root._framecraftSelection=null;dispose=mountSelector({data:{...data,selection:ref.selection},parentElement:root,setStateValue:(key,value)=>{ref.selection=value;ready();}});ready();};precise.append(apply);$('#selectors').append(precise);
 }message('References ready. Apply any selection changes before creating the preview.');}catch(error){if(version===uploadVersion){refs=[];$('#selectors').replaceChildren();message(error.message,true);}}finally{if(version===uploadVersion){refsLoading=false;ready();}}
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
