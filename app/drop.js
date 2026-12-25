// Needle drop: hear a stretch from the middle of each unheard pick, one after another.
const DROP={seconds:40,where:0.35,longest:900};
const DROP_KEYS={"1":"love","2":"like","3":"close","4":"no","5":"knew_like","6":"knew_no"};
let drop=null;

const toSeconds=s=>/^\d+(:\d\d){1,2}$/.test(s||"")?s.split(":").reduce((n,p)=>n*60+ +p,0):0;
const crateOf=k=>(state.crate||{})[k]||{};
async function crate(key,action){const j=await post("/api/crate",{key,action});if(!j.error)state.crate=j}
function shuffle(a){for(let i=a.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[a[i],a[j]]=[a[j],a[i]]}return a}

// Picks that can be dropped into: playable, unrated, and not a whole-record upload where we
// don't know where the track is (the middle would be some other track).
function dropPool(file,again){
  const out=[];
  seeds.forEach(s=>{if(s.file===EXPLORED||(file&&s.file!==file))return;
    s.items.forEach(it=>{const L=it.links||{},key=s.file+"/"+it.id;
      if(!L.youtube_id||(ratings[key]||{}).rating)return;
      if(!again&&crateOf(key).heard)return;
      if(L.youtube_start==null&&toSeconds(L.youtube_length)>DROP.longest)return;
      out.push({seed:s,it,key})})});
  return out;
}

function dropTab(list){
  $("#progress").textContent="";
  list.append(el("h2",null,"Needle drop"),
    el("p","tierdesc","Flip through your unheard picks like a crate in a shop: a stretch from the middle of each record, then on to the next."));
  const form=el("div","drop-setup");
  const which=el("select"),secs=el("select"),blind=el("input"),count=el("p","tierdesc"),go=el("button","btn primary big","Drop the needle");
  const o=(sel,v,t)=>{const x=el("option",null,t);x.value=v;sel.append(x)};
  o(which,"","All lists");seeds.forEach(s=>{if(s.file!==EXPLORED&&!s.example)o(which,s.file,s.seed.name)});
  [["20","20 seconds"],["40","40 seconds"],["60","60 seconds"],["90","90 seconds"]].forEach(([v,t])=>o(secs,v,t));
  which.value=store.get("dropList")||"";if(which.selectedIndex<0)which.value="";
  secs.value=store.get("dropSecs")||String(DROP.seconds);
  blind.type="checkbox";blind.checked=store.get("dropBlind")==="1";
  const field=(label,input)=>{const f=el("div","field"),l=el("label",null,label);l.append(input);f.append(l);return f};
  const bl=el("label");bl.append(blind,document.createTextNode(" Hide the names until I rate"));
  const row=el("div","row2");row.append(field("Which records",which),field("How long to play each",secs));
  const bf=el("div","field");bf.append(bl);
  form.append(row,bf,count,go);list.append(form);
  let again=false;
  const refresh=()=>{again=false;let n=dropPool(which.value).length;
    if(!n){n=dropPool(which.value,true).length;again=n>0}
    count.textContent=!n?"Nothing left to play here: every pick is rated or has no video.":
      again?"You've been through all of these. Go again with the "+n+" you haven't rated?":
      n+(n===1?" record":" records")+" you haven't heard yet, in a shuffled order.";
    go.disabled=!n};
  which.onchange=()=>{store.set("dropList",which.value);refresh()};
  secs.onchange=()=>store.set("dropSecs",secs.value);
  blind.onchange=()=>store.set("dropBlind",blind.checked?"1":"0");
  go.onclick=()=>startDrop(list,shuffle(dropPool(which.value,again)),+secs.value,blind.checked);
  refresh();
  list.append(el("p","tierdesc keys","Keys: 1 love · 2 like · 3 close · 4 not for me · 5 and 6 knew it · → next · ← back · space keep playing · S set aside for later · N write a comment (the record keeps playing while you type; Enter when done)"));
}

function startDrop(list,queue,secs,blind){
  stopPlaying();list.replaceChildren();
  const box=el("div","drop");box.tabIndex=-1;
  const head=el("div","drop-head"),stage=el("div","drop-stage"),host=el("div","drop-video"),cover=el("div","drop-cover");
  const bar=el("div","drop-bar"),fill=el("div");bar.append(fill);
  const name=el("div","drop-name"),rate=el("div","rate"),tags=el("div"),note=el("div"),ctl=el("div","actions"),msg=el("p","tierdesc drop-msg");
  stage.append(host,cover);box.append(head,stage,bar,name,rate,tags,note,ctl,msg);list.append(box);
  drop={list,queue,secs,blind,i:-1,box,head,cover,fill,name,rate,tags,note,msg,left:0,hold:false,started:false,tally:{},refused:0,shown:false,player:null};
  const btn=(t,fn,cls)=>{const b=el("button","btn"+(cls?" "+cls:""),t);b.onclick=()=>{fn();box.focus()};ctl.append(b);return b};
  btn("← Back",dropBack);drop.holdBtn=btn("Keep playing",dropHold);drop.asideBtn=btn("Set aside",dropAside);btn("Next →",()=>dropNext(),"primary");btn("Finish",dropFinish);
  RATES.forEach(([v,t],n)=>{const b=el("button",null,(n+1)+" "+t);b.dataset.r=v;b.onclick=()=>{dropRate(v);box.focus()};rate.append(b)});
  document.addEventListener("keydown",dropKey);
  window.addEventListener("blur",dropRefocus);
  drop.timer=setInterval(dropTick,200);
  box.focus();dropNext();
}
// Clicking inside the video moves the keyboard there; take it back so the keys keep working.
function dropRefocus(){setTimeout(()=>{if(drop&&document.activeElement&&document.activeElement.tagName==="IFRAME"){window.focus();drop.box.focus()}},50)}
function dropCleanup(){
  if(!drop)return;
  if(drop.saveNote)drop.saveNote();
  clearInterval(drop.timer);document.removeEventListener("keydown",dropKey);window.removeEventListener("blur",dropRefocus);
  if(drop.player)drop.player.destroy();drop=null;
}
function dropKey(e){
  if(!drop||e.metaKey||e.ctrlKey||e.altKey||/^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName))return;
  const act=DROP_KEYS[e.key]?()=>dropRate(DROP_KEYS[e.key]):
    e.key==="ArrowRight"?()=>dropNext():e.key==="ArrowLeft"?dropBack:e.key===" "?dropHold:e.key.toLowerCase()==="s"?dropAside:
    e.key.toLowerCase()==="n"?()=>$("input",drop.note).focus():null;
  if(act){e.preventDefault();act()}
}
const dropNow=()=>drop.queue[drop.i];

function dropShow(){
  const d=drop,{seed,it,key}=dropNow(),r=ratings[key]||{};
  d.shown=!d.blind||!!r.rating;d.hold=false;d.started=false;d.left=d.secs;d.waited=d.stuck=0;d.msg.textContent="";d.msg.className="tierdesc drop-msg";
  d.head.textContent="Record "+(d.i+1)+" of "+d.queue.length+" · "+(d.shown?seed.seed.name:"names hidden");
  d.typing=d.ended=false;dropName();dropButtons();dropNote();d.fill.style.width="100%";
  const L=it.links,known=toSeconds(L.youtube_length);
  // Starting in the middle is quicker than starting at the top and jumping.
  d.from=L.youtube_start!=null||known?dropPoint(L,known,d.secs):null;
  if(d.player)d.player.play(L.youtube_id,d.from||0);
  else d.player=makePlayer($(".drop-video",d.box),L.youtube_id,{start:d.from||0,
    onPlaying:()=>dropPlaying(),onRefused:id=>dropRefused(id),onEnded:()=>{if(drop)drop.ended=true}});
}
// Where to put the needle, in seconds. Inside a whole-record upload, assume a track of ordinary length.
function dropPoint(L,whole,secs){
  const start=L.youtube_start||0,len=L.youtube_start!=null?Math.min(whole?whole-start:240,240):whole;
  return Math.round(start+Math.max(0,Math.min(len*DROP.where,len-secs-5)));
}
function dropName(){
  const d=drop,{it}=dropNow();d.name.replaceChildren();d.cover.style.display=d.shown||!d.everPlayed?"none":"";
  d.cover.textContent="Listen first";
  if(!d.shown)return;
  const h=el("div");h.append(el("span","artist",it.artist),document.createTextNode(" — "+it.title));
  d.name.append(h);if(it.release)d.name.append(el("div","rel",it.release));if(it.why)d.name.append(el("div","why",it.why));
}
// The comment belongs to the record it was started on, even if that record is left before Enter.
function dropNote(){
  const d=drop,n=dropNow(),i=el("input","note"),saved=el("span","ok");
  i.placeholder="Your own comment, if you like (N)";i.value=(ratings[n.key]||{}).note||"";i.maxLength=1000;
  i.setAttribute("aria-label","Your own comment");
  let last=i.value;
  d.saveNote=async()=>{const v=i.value.trim();if(v===last.trim())return;last=v;saved.className="ok";saved.textContent="";
    const j=await save(n.seed.file,n.it,{note:v});
    saved.className=j.error?"err":"ok";saved.textContent=j.error?"That comment didn't save: "+j.error:v?"Comment saved":"Comment removed";if(j.error)last=""};
  i.onfocus=()=>{d.typing=true;d.player&&d.player.volume(100)};
  i.onblur=()=>{d.typing=false;d.left=Math.max(d.left,5);d.saveNote()};
  i.onkeydown=e=>{if(e.isComposing)return;if(e.key==="Enter"||e.key==="Escape"){e.preventDefault();d.box.focus()}};
  d.note.replaceChildren(i,saved);
}
function dropButtons(){
  const d=drop,{seed,it,key}=dropNow(),r=ratings[key]||{};
  [...d.rate.children].forEach(b=>b.classList.toggle("on",b.dataset.r===r.rating));
  d.tags.replaceChildren();if(r.rating)d.tags.append(reasons(seed.file,it));
  d.asideBtn.textContent=crateOf(key).aside?"✓ Set aside":"Set aside";
  d.holdBtn.textContent=d.hold?"✓ Playing on":"Keep playing";
}
function dropPlaying(){
  const d=drop;if(!d||d.started)return;
  const L=dropNow().it.links,whole=d.player.duration(),key=dropNow().key;
  if(!whole)return;
  if(L.youtube_start==null&&whole>DROP.longest){d.msg.textContent="That video is a whole record, so I skipped it.";return dropNext()}
  d.started=true;d.everPlayed=true;
  if(d.from==null)d.player.seek(dropPoint(L,whole,d.secs));
  d.player.volume(100);
  if(!d.shown)d.cover.style.display="";
  crate(key,"heard");
}
function dropTick(){
  const d=drop;if(!d||!d.player)return;
  // Browsers slow timers down in background tabs, so measure the time that really passed.
  const now=Date.now(),dt=Math.min(3,(now-(d.tickAt||now))/1000);d.tickAt=now;
  if(!d.box.isConnected)return dropCleanup();
  if(d.typing)return;
  if(d.ended)return dropNext();
  if(!d.started){d.waited+=dt;
    if(d.waited>6&&!d.player.loading()){d.cover.style.display="none";d.msg.textContent="Not playing? Press play in the video once and the rest will follow."}
    return}
  // Stuck loading (not paused by the user): give up on this one after a while.
  d.stuck=d.player.loading()?(d.stuck||0)+dt:0;
  if(d.stuck>15)return dropNext();
  if(d.hold||!d.player.playing())return;
  d.left-=dt;d.fill.style.width=Math.max(0,100*d.left/d.secs)+"%";
  if(d.left<1.6)d.player.volume(Math.max(0,Math.round(60*d.left)));
  if(d.left<=0)dropNext();
}
function dropNext(){
  const d=drop;if(!d)return;
  if(d.saveNote)d.saveNote();
  if(d.i+1>=d.queue.length)return dropFinish();
  d.i++;dropShow();
}
function dropBack(){if(drop&&drop.i>0){drop.saveNote();drop.i--;dropShow()}}
function dropHold(){const d=drop;if(!d)return;d.hold=!d.hold;d.player&&d.player.volume(100);if(!d.hold)d.left=Math.max(d.left,8);dropButtons()}
async function dropAside(){
  const d=drop,n=dropNow(),on=!crateOf(n.key).aside;
  await crate(n.key,on?"aside":"unaside");if(drop===d&&dropNow()===n)dropButtons();
}
async function dropRate(v){
  const d=drop,n=dropNow(),old=(ratings[n.key]||{}).rating,nv=old===v?"":v;
  const patch={rating:nv};if(!old)patch.blind=d.blind&&!d.shown;
  const j=await save(n.seed.file,n.it,patch);
  if(drop!==d)return;
  if(j.error){d.msg.className="err";d.msg.textContent="That rating didn't save: "+j.error;return}
  if(dropNow()!==n)return;
  // Leave a moment to see the name and tap a reason before moving on.
  if(nv){d.shown=true;d.left=Math.max(d.left,8);d.player.volume(100);dropName()}
  dropButtons();
}
async function dropRefused(id){
  const d=drop;if(!d)return;const n=dropNow();d.refused++;
  replaceVideo(n.seed.file,n.it,id);   // looks for another copy in the background
  dropNext();
}
function dropFinish(){
  const d=drop;if(!d)return;const list=d.list;
  const heard=d.queue.slice(0,d.i+1),t={};heard.forEach(n=>{const r=(ratings[n.key]||{}).rating;if(r)t[r]=(t[r]||0)+1});
  const refused=d.refused,aside=heard.filter(n=>crateOf(n.key).aside&&!(ratings[n.key]||{}).rating);
  dropCleanup();list.replaceChildren();
  list.append(el("h2",null,"Back in the crate"));
  const parts=RATES.filter(([v])=>t[v]).map(([v,name])=>t[v]+" × "+name);
  list.append(el("p","seed","You went through "+(heard.length-refused)+(heard.length-refused===1?" record":" records")+(parts.length?": "+parts.join(", ")+".":" and rated none.")));
  if(refused)list.append(el("p","tierdesc",refused+(refused===1?" video":" videos")+" wouldn't play here. I've looked for other copies; any I wasn't sure of are waiting on the pick for you to choose."));
  const b=el("button","btn primary","Another round");b.onclick=render;const a=el("div","actions");a.append(b);list.append(a);
  if(aside.length){list.append(el("h2",null,"Set aside to hear in full"));aside.forEach(n=>list.append(card(n.seed,n.it)))}
}
