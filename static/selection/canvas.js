export default function ({data, parentElement, setStateValue}) {
  const q = selector => parentElement.querySelector(selector);
  const canvas = q('canvas'), ctx = canvas.getContext('2d');
  const copy = value => JSON.parse(JSON.stringify(value));
  let state = parentElement._framecraftSelection;
  if (!state || state.source !== data.source_hash) {
    state = {source:data.source_hash, regions:copy(data.selection.regions), dirty:data.selection.dirty,
      history:[], active:0, draft:null, image:new Image(), ready:false};
    parentElement._framecraftSelection = state;
  }
  const colors = ['#6254e8','#008e79','#c74c1d'];
  const names = data.characters;
  const choices = q('#character');
  choices.replaceChildren(...names.map((name,index) => {
    const option = document.createElement('option'); option.value=index; option.textContent=name || `Character ${index+1}`; return option;
  }));
  state.active = Math.min(state.active,names.length-1);
  choices.value=state.active;
  const publish = () => setStateValue('selection', {source_hash:state.source, regions:copy(state.regions), dirty:state.dirty});
  const checkpoint = () => { state.history.push(copy(state.regions)); if(state.history.length>20)state.history.shift(); };
  const status = () => {
    q('#status').textContent = state.dirty ? 'Changes not applied. Apply selections to continue.' : `${state.regions.length} selection(s) applied.`;
    q('#apply').disabled=data.disabled || !state.dirty;
    q('#undo').disabled=data.disabled || !state.history.length;
  };
  function draw() {
    if(!state.ready)return;
    const rect=canvas.getBoundingClientRect(), dpr=window.devicePixelRatio||1;
    const w=rect.width, h=w*state.image.naturalHeight/state.image.naturalWidth;
    canvas.style.height=`${h}px`; canvas.width=Math.round(w*dpr); canvas.height=Math.round(h*dpr);
    ctx.setTransform(dpr,0,0,dpr,0,0);ctx.drawImage(state.image,0,0,w,h);
    for(const region of [...state.regions,...(state.draft?[state.draft]:[])]) {
      const points=region.points; if(!points.length)continue;
      ctx.beginPath();
      if(region.kind==='box' && points.length>1)ctx.rect(points[0][0]*w,points[0][1]*h,(points[1][0]-points[0][0])*w,(points[1][1]-points[0][1])*h);
      else {ctx.moveTo(points[0][0]*w,points[0][1]*h);points.slice(1).forEach(p=>ctx.lineTo(p[0]*w,p[1]*h));ctx.closePath();}
      ctx.fillStyle=colors[region.character]+'25';ctx.strokeStyle=colors[region.character];ctx.lineWidth=2;ctx.fill();ctx.stroke();
      ctx.font='600 13px sans-serif';ctx.fillStyle=colors[region.character];
      const x=Math.max(3,Math.min(...points.map(p=>p[0]))*w), y=Math.max(18,Math.min(...points.map(p=>p[1]))*h);
      const label=names[region.character]||`Character ${region.character+1}`;
      ctx.fillRect(x,y-16,Math.min(w-x,ctx.measureText(label).width+12),21);
      ctx.fillStyle='#fff';ctx.fillText(label,x+5,y,Math.max(1,w-x-10));
    }
    status();
  }
  const point = event => {
    const r=canvas.getBoundingClientRect();
    return [Math.max(0,Math.min(1,(event.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(event.clientY-r.top)/r.height))];
  };
  choices.onchange=()=>{state.active=Number(choices.value);};
  canvas.onpointerdown=event=>{
    if(data.disabled || !state.ready || event.button>0)return;
    event.preventDefault();canvas.setPointerCapture(event.pointerId);
    const p=point(event);state.draft={character:state.active,kind:q('#tool').value,points:[p,p]};draw();
  };
  canvas.onpointermove=event=>{
    if(!state.draft)return;
    const p=point(event);
    if(state.draft.kind==='box')state.draft.points[1]=p;
    else {const last=state.draft.points.at(-1);if(Math.hypot(last[0]-p[0],last[1]-p[1])>.002 && state.draft.points.length<512)state.draft.points.push(p);}
    draw();
  };
  canvas.onpointerup=event=>{
    if(!state.draft)return;
    const region=state.draft;state.draft=null;
    if(region.kind==='box') {
      const a=region.points[0],b=point(event);region.points=[[Math.min(a[0],b[0]),Math.min(a[1],b[1])],[Math.max(a[0],b[0]),Math.max(a[1],b[1])]];
    } else {region.points=region.points.filter((p,i,a)=>i===0||p[0]!==a[i-1][0]||p[1]!==a[i-1][1]);}
    checkpoint();state.regions=state.regions.filter(r=>r.character!==region.character);state.regions.push(region);state.dirty=true;
    if(canvas.hasPointerCapture(event.pointerId))canvas.releasePointerCapture(event.pointerId);
    draw();publish();
  };
  canvas.onpointercancel=()=>{state.draft=null;draw();};
  q('#delete').onclick=()=>{checkpoint();state.regions=state.regions.filter(r=>r.character!==state.active);state.dirty=true;draw();publish();};
  q('#clear').onclick=()=>{checkpoint();state.regions=[];state.dirty=true;draw();publish();};
  q('#undo').onclick=()=>{if(state.history.length){state.regions=state.history.pop();state.dirty=true;draw();publish();}};
  q('#apply').onclick=()=>{state.dirty=false;draw();publish();};
  q('#full').hidden=names.length!==1;
  q('#full').onclick=()=>{checkpoint();state.regions=[{character:0,kind:'box',points:[[0,0],[1,1]]}];state.dirty=true;draw();publish();};
  parentElement.querySelectorAll('button,select').forEach(el=>{el.disabled=Boolean(data.disabled);});status();
  if(!state.ready){state.image.onload=()=>{state.ready=true;canvas.parentElement.style.maxWidth=`${Math.min(850,560*state.image.naturalWidth/state.image.naturalHeight)}px`;draw();};state.image.src=data.image;}
  const observer = new ResizeObserver(()=>draw());observer.observe(canvas.parentElement);
  draw();
  return ()=>{observer.disconnect();canvas.onpointerdown=null;canvas.onpointermove=null;canvas.onpointerup=null;canvas.onpointercancel=null;};
}
