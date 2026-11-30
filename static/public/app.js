import mountSelector from '/assets/canvas.js';
const $=selector=>document.querySelector(selector);
let characters=['Character 1'];
const pendingPhotos=new Map();let nextPhoto=0,photoQueue=Promise.resolve(),referencePickerVersion=0;
let csrf='', tasks=[], refs=[], setting=null, busy=false, loading=false, settingVersion=0, refsLoading=false, settingLoading=false;
const [canvasHTML,canvasCSS]=await Promise.all(['/assets/canvas.html','/assets/canvas.css'].map(url=>fetch(url).then(r=>r.text())));
function message(text,error=false){$('#message').textContent=text;$('#message').className=error?'error':'';}
async function api(url,data){const response=await fetch(url,{method:data===undefined?'GET':'POST',headers:data===undefined?{}:{'Content-Type':'application/json','X-Framecraft-CSRF':csrf},body:data===undefined?undefined:JSON.stringify(data)});const result=await response.json();if(!response.ok)throw new Error(result.error||'Request failed. Please try again.');return result;}
function characterKey(name){return name.trim().toLowerCase().replace(/ß/g,'ss').replace(/ς/g,'σ');}
function ready(){
 const names=characters.map(characterKey),duplicateNames=new Set(names).size!==names.length;
 $('#character-error').textContent=duplicateNames?'Give each character a different name.':'';
 refsLoading=pendingPhotos.size>0;
 $('#photo-count').textContent=`${refs.length+pendingPhotos.size} of 2 photos${pendingPhotos.size?' · preparing…':''}`;
 const reason=refs.some(ref=>ref.finding)?'Finding possible characters…':refs.some(ref=>ref.reviewing)?'Use or dismiss the character suggestions.':!csrf?'Connecting to the studio…':loading?'Sending your request…':busy?'Your current scene is still in progress.':refsLoading||settingLoading?'Preparing your photos…':!refs.length?'Add a photo to get started.':duplicateNames?'Give each character a different name.':names.some(name=>!name)?'Name each character.':refs.some(ref=>ref.selection.dirty)?'Apply your selection changes to continue.':refs.some(ref=>!ref.selection.regions.length)?'Select a character in each photo, or remove the unused photo.':characters.some((_,index)=>!refs.some(ref=>ref.selection.regions.some(region=>region.character===index)))?'Select a region for each character, or remove an unused character.':refs.reduce((n,ref)=>n+ref.selection.regions.length,0)+(setting?1:0)>6?'Keep up to six references including the setting photo.':!$('#description').value.trim()?'Describe the details you want to keep.':!$('#prompt').value.trim()?'Describe the action and setting.':'';
 $('#preview').disabled=Boolean(reason);$('#preview-help').textContent=reason||'You’ll review the image before making a video.';
}

async function loadImage(file){
 if(file.size>20*1024*1024)throw new Error('Choose a photo smaller than 20 MB.');
 // Safari photo-library files can have blank or generic MIME types. The server validates actual bytes.
 const prepare=async()=>{let response;try{response=await fetch('/api/photos/prepare',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-Framecraft-CSRF':csrf},body:file});}catch{throw new Error('Photo upload did not finish. Try again, or save the photo to Files and select it there.');}
 const result=await response.json();if(!response.ok)throw new Error(result.error||'This photo could not be opened.');return result.image;};
 return prepare();
}

function renderCharacters(){
 const host=$('#characters');host.replaceChildren();characters.forEach((name,index)=>{const label=document.createElement('label');label.textContent='Character '+(index+1)+' name';const input=document.createElement('input');input.value=name;input.maxLength=80;input.oninput=()=>{characters[index]=input.value;refs.forEach(ref=>ref.remount());ready();};label.append(input);if(characters.length>1){const remove=document.createElement('button');remove.type='button';remove.textContent='Remove character';remove.onclick=()=>{characters=characters.filter((_,i)=>i!==index);refs.forEach(ref=>{ref.selection={...ref.selection,regions:ref.selection.regions.filter(region=>region.character!==index).map(region=>({...region,character:region.character>index?region.character-1:region.character}))};ref.remount(true);});renderCharacters();ready();};label.append(remove);}host.append(label);});
 $('#add-character').disabled=characters.length>=3;
}
$('#add-character').onclick=()=>{if(characters.length>=3)return;let number=1;const used=new Set(characters.map(characterKey));while(used.has(characterKey('Character '+number)))number++;characters.push('Character '+number);renderCharacters();refs.forEach(ref=>ref.remount());message('Select the new character name above the photo, draw its region, then apply selections.');ready();};
renderCharacters();
function selectionSnapshot(){return JSON.stringify([characters,refs.map(ref=>[ref.id,ref.selection])]);}
function closeSuggestions(ref){if(ref.suggestionPanel)ref.suggestionPanel.remove();ref.suggestionPanel=null;ref.reviewing=false;ready();}
function reviewSuggestions(ref,result,snapshot){
 if(!refs.includes(ref)||snapshot!==selectionSnapshot()||result.source_hash!==ref.selection.source_hash){message('The photo or selections changed. Find characters again to review current suggestions.',true);return;}
 closeSuggestions(ref);
 const panel=document.createElement('div');panel.className='suggestions';ref.suggestionPanel=panel;ref.reviewing=true;
 const heading=document.createElement('h4');heading.textContent='Review possible characters';const note=document.createElement('p');note.className='hint';note.textContent='Suggestions may merge or miss characters. Keep only the ones you want, assign their names, then adjust any outline manually.';panel.append(heading,note);
 const rows=[],suggestedNames=new Set(characters.map(characterKey));
 for(const [index,candidate] of result.candidates.entries()){
  const row=document.createElement('div');row.className='suggestion-row';const image=document.createElement('img');image.src='data:image/png;base64,'+candidate.thumbnail;image.alt=candidate.label;row.append(image);
  const controls=document.createElement('div');const keepLabel=document.createElement('label');const keep=document.createElement('input');keep.type='checkbox';keepLabel.append(keep);const keepText=document.createElement('span');keepText.textContent='Keep '+(index+1)+' · '+candidate.label;keepLabel.append(keepText);controls.append(keepLabel);
  const assignLabel=document.createElement('label');assignLabel.textContent='Assign to';const assignment=document.createElement('select');characters.forEach((name,i)=>{const option=document.createElement('option');option.value=String(i);option.textContent=name;assignment.append(option);});const fresh=document.createElement('option');fresh.value='new';fresh.textContent='New character';assignment.append(fresh);assignment.value=index<characters.length?String(index):'new';assignLabel.append(assignment);controls.append(assignLabel);
  let number=1;while(suggestedNames.has(characterKey('Character '+number)))number++;const suggested='Character '+number;if(assignment.value==='new')suggestedNames.add(characterKey(suggested));
  const nameLabel=document.createElement('label');nameLabel.textContent='New character name';const name=document.createElement('input');name.value=suggested;name.maxLength=80;nameLabel.append(name);nameLabel.hidden=assignment.value!=='new';assignment.onchange=()=>{nameLabel.hidden=assignment.value!=='new';};controls.append(nameLabel);row.append(controls);panel.append(row);rows.push({keep,assignment,name,region:candidate.region});
 }
 if(!rows.length){const none=document.createElement('p');none.textContent='No clear characters found. You can draw a box or outline instead.';panel.append(none);}
 const explanation=document.createElement('p');explanation.className='hint';explanation.textContent='Using these replaces the selections on this photo only. Other photos keep their selections.';panel.append(explanation);
 const use=document.createElement('button');use.className='primary';use.textContent='Use selected characters';use.disabled=!rows.length;
 use.onclick=()=>{
  if(!refs.includes(ref)||snapshot!==selectionSnapshot()){closeSuggestions(ref);message('The photo, names or selections changed. Find characters again before applying suggestions.',true);return;}
  const selected=rows.filter(row=>row.keep.checked);if(!selected.length||selected.length>3){message('Keep one to three suggestions.',true);return;}
  const nextNames=[...characters],regions=[],assigned=new Set();
  for(const row of selected){let character;
   if(row.assignment.value==='new'){const name=row.name.value.trim();if(!name||nextNames.some(existing=>characterKey(existing)===characterKey(name))||nextNames.length>=3){message('Use distinct names and at most three characters. Assign a suggestion to an existing name when it is another view.',true);return;}character=nextNames.length;nextNames.push(name);}
   else character=Number(row.assignment.value);
   if(!Number.isInteger(character)||character<0||character>=nextNames.length||assigned.has(character)){message('Assign each kept suggestion to a different character on this photo.',true);return;}assigned.add(character);regions.push({...row.region,character});
  }
  const total=regions.length+refs.filter(other=>other!==ref).reduce((n,other)=>n+other.selection.regions.length,0)+(setting?1:0);if(total>6){message('Keep up to six references including the setting photo.',true);return;}
  characters=nextNames;ref.selection={source_hash:ref.selection.source_hash,dirty:false,regions};refs.forEach(other=>other.remount(other===ref));renderCharacters();closeSuggestions(ref);ref.editor.open=true;message('Selections applied. Open Edit selections to adjust an outline.');ready();
 };
 const dismiss=document.createElement('button');dismiss.textContent='Dismiss';dismiss.onclick=()=>closeSuggestions(ref);panel.append(use,dismiss);ref.card.append(panel);ready();
}
async function findCharacters(ref){
 if(ref.finding)return;closeSuggestions(ref);const snapshot=selectionSnapshot();ref.finding=true;ref.findButton.disabled=true;ref.findButton.textContent='Finding characters…';ready();
 try{const result=await api('/api/photos/suggest',{image:ref.image,source_hash:ref.selection.source_hash});reviewSuggestions(ref,result,snapshot);}catch(error){if(refs.includes(ref)&&snapshot===selectionSnapshot())message(error.message,true);}
 finally{ref.finding=false;ref.findButton.disabled=false;ref.findButton.textContent='Find characters';ready();}
}

function mountPhoto(ref,card){
 const encoded=ref.image,digest=ref.selection.source_hash;
 const thumbnail=document.createElement('img');thumbnail.className='photo-thumbnail';thumbnail.src='data:image/png;base64,'+encoded;thumbnail.alt=ref.filename+' reference';card.append(thumbnail);const find=document.createElement('button');find.type='button';find.className='find-characters';find.textContent='Find characters';find.onclick=()=>findCharacters(ref);ref.findButton=find;card.append(find);
 const editor=document.createElement('details');editor.className='photo-editor';const editorTitle=document.createElement('summary');editorTitle.textContent='Edit selections';editor.append(editorTitle);card.append(editor);ref.editor=editor;
 refs.forEach(other=>{if(other.editor)other.editor.open=false;});editor.open=true;
 editor.ontoggle=()=>{if(editor.open)refs.forEach(other=>{if(other!==ref&&other.editor)other.editor.open=false;});};
  const host=document.createElement('div');host.className='selection-host';const root=host.attachShadow({mode:'open'});root.innerHTML=canvasHTML;const style=document.createElement('style');style.textContent=canvasCSS+'\nselect{font-size:16px}button,select{min-height:44px}.tools{gap:8px}';root.append(style);editor.append(host);
  const data={source_hash:digest,image:'data:image/png;base64,'+encoded,characters,selection:ref.selection,disabled:false};
  let dispose;ref.dispose=()=>{if(dispose)dispose();};ref.remount=(reset=false)=>{if(dispose)dispose();if(reset)root._framecraftSelection=null;dispose=mountSelector({data:{...data,characters,selection:ref.selection},parentElement:root,setStateValue:(key,value)=>{ref.selection=value;editorTitle.textContent=value.dirty?'Edit selections · changes not applied':`Edit selections · ${value.regions.length} selected`;ready();}});};ref.remount();
  const precise=document.createElement('details');precise.className='precision';const summary=document.createElement('summary');summary.textContent='Keyboard alternative: precise box';precise.append(summary);
  const inputs=[];for(const [label,value] of [['Left',0],['Top',0],['Right',1],['Bottom',1]]){const wrapper=document.createElement('label');wrapper.textContent=label+' ';const input=document.createElement('input');input.type='number';input.min=0;input.max=1;input.step=.01;input.value=value;input.oninput=()=>{ref.selection.dirty=true;ready();};wrapper.append(input);precise.append(wrapper);inputs.push(input);}
  const apply=document.createElement('button');apply.textContent='Apply precise box';apply.onclick=()=>{const [l,t,r,b]=inputs.map(i=>Number(i.value));if(![l,t,r,b].every(n=>Number.isFinite(n)&&n>=0&&n<=1)||l>=r||t>=b){message('Use a box with left < right and top < bottom, within 0–1.',true);return;}const active=Number(root.querySelector('#character').value);ref.selection={source_hash:digest,dirty:false,regions:[...ref.selection.regions.filter(region=>region.character!==active),{character:active,kind:'box',points:[[l,t],[r,b]]}]};ref.remount(true);ready();};precise.append(apply);editor.append(precise);

}
function removePhoto(id){
 const pending=pendingPhotos.get(id);if(pending){pendingPhotos.delete(id);pending.card.remove();}
 const ref=refs.find(ref=>ref.id===id);if(ref){ref.dispose();ref.card.remove();refs=refs.filter(item=>item.id!==id);}
 ready();
}
$('#references').onchange=async event=>{
 const input=event.target,version=++referencePickerVersion,files=[...input.files];$('#upload-error').textContent='';
 if(!files.length)return;
 if(refs.length+pendingPhotos.size+files.length>2){const error='You can add up to two photos. Remove a photo before adding another.';$('#upload-error').textContent=error;message(error,true);input.value='';ready();return;}
 const jobs=files.map(file=>{
  const id=++nextPhoto,card=document.createElement('section');card.className='photo-card';
  const title=document.createElement('h3');title.textContent=file.name;const remove=document.createElement('button');remove.type='button';remove.textContent='Remove photo';remove.onclick=()=>{removePhoto(id);card.remove();};
  const status=document.createElement('p');status.textContent='Preparing photo…';card.append(title,remove,status);$('#selectors').append(card);pendingPhotos.set(id,{card});ready();
  const prepare=async()=>{
   if(!pendingPhotos.has(id))return;
   try{
    const encoded=await loadImage(file);if(!pendingPhotos.has(id))return;
    const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(encoded)))].map(b=>b.toString(16).padStart(2,'0')).join('');if(!pendingPhotos.has(id))return;
    if(refs.some(ref=>ref.selection.source_hash===digest)){message('That photo is already added. Your existing selection is unchanged.');card.remove();return;}
    const ref={id,card,filename:file.name,image:encoded,selection:{source_hash:digest,regions:[{character:0,kind:'box',points:[[0,0],[1,1]]}],dirty:false}};
    refs.push(ref);status.remove();mountPhoto(ref,card);message('Photo added. Apply any selection changes before creating the preview.');
   }catch(error){if(pendingPhotos.has(id)){status.className='error';status.textContent=error.message;$('#upload-error').textContent=file.name+': '+error.message;message(error.message,true);}}
   finally{pendingPhotos.delete(id);ready();}
  };
  const job=photoQueue.then(prepare);photoQueue=job.catch(()=>{});return job;
 });
 try{await Promise.all(jobs);}finally{if(version===referencePickerVersion)input.value='';}
};
$('#setting').onchange=async event=>{const version=++settingVersion,input=event.target,file=input.files[0];setting=null;showSetting();$('#setting-error').textContent='';settingLoading=true;ready();try{const encoded=file?await loadImage(file):null;if(version===settingVersion){setting=encoded;showSetting();}}catch(error){if(version===settingVersion){$('#setting-error').textContent=error.message;message(error.message,true);}}finally{if(version===settingVersion){input.value='';settingLoading=false;ready();}}};
function showSetting(){const root=$('#setting-preview');root.replaceChildren();if(!setting)return;const image=document.createElement('img');image.src='data:image/png;base64,'+setting;image.alt='Selected setting reference';const remove=document.createElement('button');remove.type='button';remove.textContent='Remove setting';remove.onclick=()=>{settingVersion++;setting=null;settingLoading=false;$('#setting').value='';showSetting();ready();};root.append(image,remove);}
for(const field of ['#description','#prompt'])$(field).oninput=ready;
$('#preview').onclick=async()=>{loading=true;ready();try{const result=await api('/api/preview',{references:refs.map(ref=>({image:ref.image,regions:ref.selection.regions})),characters:characters.map(name=>({name,description:$('#description').value})),settings:setting?[setting]:[],description:$('#description').value,prompt:$('#prompt').value,narration:$('#narration').value});tasks.unshift({id:result.id});message('Your scene is in the queue.');await update();}catch(error){message(error.message,true);}finally{loading=false;ready();render();}};
async function act(id,action){loading=true;ready();render();try{const result=await api('/api/tasks/'+id+'/'+action,{});if(result.id)tasks.unshift({id:result.id});await update();}catch(error){message(error.message,true);}finally{loading=false;ready();render();}}
function render(){
 const root=$('#jobs');root.replaceChildren();
 if(!tasks.length){const empty=document.createElement('div');empty.className='empty-state';const frame=document.createElement('div');frame.className='empty-frame';frame.setAttribute('aria-hidden','true');const title=document.createElement('h3');title.textContent='Your next scene goes here';const text=document.createElement('p');text.textContent='Add your photos and a scene idea. Review the image, then turn it into a short film.';empty.append(frame,title,text);root.append(empty);}
 for(const task of tasks){const card=document.createElement('article');card.className='job';const title=document.createElement('h3');title.textContent=task.kind==='film'?'Three-second video':'Scene preview';card.append(title);const state=document.createElement('p');state.className='status';state.textContent=task.status==='queued'?'Queued · position '+task.queue_position:task.status==='running'?'Creating your scene on the Mac mini…':task.status==='complete'?'Ready to review':task.status==='cancelled'?'Cancelled':task.status==='failed'?'Could not finish':task.status;card.append(state);
  if(['queued','running','preparing'].includes(task.status)){const cancel=document.createElement('button');cancel.textContent='Cancel my job';cancel.disabled=loading;cancel.onclick=()=>act(task.id,'cancel');card.append(cancel);}
  if(task.error){const p=document.createElement('p');p.className='error';p.textContent=task.error;card.append(p);}
  if(task.status==='complete'){const media=document.createElement(task.kind==='film'?'video':'img');media.src='/api/tasks/'+task.id+'/media';if(task.kind==='film'){media.controls=true;media.preload='metadata';}else media.alt='Your generated scene preview';card.append(media);
   if(task.kind==='images'){const approve=document.createElement('button');approve.className='primary';approve.textContent='Approve this preview and animate';approve.disabled=busy||loading;approve.onclick=()=>act(task.id,'animate');card.append(approve);}else{const link=document.createElement('a');link.className='download';link.href=media.src;link.download='framecraft-scene.mp4';link.textContent='Download video';card.append(link);}}
  root.append(card);
 }
}
async function update(){if(!tasks.length){ready();return;}try{tasks=await Promise.all(tasks.map(item=>api('/api/tasks/'+item.id)));busy=tasks.some(t=>['queued','running','preparing'].includes(t.status));render();ready();}catch(error){message(error.message,true);}}
try{const session=await api('/api/session');csrf=session.csrf;tasks=session.tasks;await update();render();ready();}catch(error){message(error.message,true);}
setInterval(()=>{if(busy)update();},2000);
