// WaxCompass listening page. Plain JavaScript, no build step.
const RATES=[["love","Love it"],["like","Like it"],["close","Close, not quite"],["no","Not for me"],["knew_like","Knew it, like it"],["knew_no","Knew it, not for me"]];
const SHORT={love:"Love",like:"Like",close:"Close",no:"No",knew_like:"Knew ♥",knew_no:"Knew ✕"};
const RATE_NAME=Object.fromEntries(RATES);
const DIGS=[["more","More like this"],["artist","Dig deeper into this artist"],["label","Dig through this label"],["less","Less like this"]];
const DIG_NAME={more:"More like this",artist:"Dig deeper into this artist",label:"Dig through this label",host:"Dig through this radio show",less:"Less like this",seed:"Use as a new seed"};
const VIEWS=[["record","Same record"],["artist","Artist"],["label","Label"],["sets","DJ sets"]];
const EXPLORED="explore";
let seeds=[],ratings={},state={requests:[],follows:{hosts:[],labels:[]},steering:{},discogs:false},cur=0,playing=null;
const $=(s,e=document)=>e.querySelector(s);
const el=(t,c,x)=>{const n=document.createElement(t);if(c)n.className=c;if(x!=null)n.textContent=x;return n};
const store={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
async function post(path,body){
  const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const j=await r.json().catch(()=>({error:"Bad response"}));
  if(!r.ok&&!j.error)j.error="Request failed ("+r.status+")";
  return j;
}
async function load(){
  [seeds,ratings,state]=await Promise.all(["/api/recs","/api/ratings","/api/state"].map(u=>fetch(u).then(r=>r.json())));
  const s=store.get("seed");const i=seeds.findIndex(x=>x.file===s);
  if(["__library","__following","__steer"].includes(s))cur=s;else if(i>=0)cur=i;
  render();
}
async function reloadSeeds(){seeds=await fetch("/api/recs").then(r=>r.json())}
async function save(seedFile,it,patch){
  const body={seed:seedFile,id:it.id,artist:it.artist,title:it.title,tier:it.tier,evidence:it.evidence||[],...patch};
  const j=await post("/api/rate",body);
  if(j.ratings)ratings=j.ratings;
  return j;
}

// ---------------------------------------------------------------- player (one at a time, anywhere)
function stopPlaying(){if(playing){playing.slot.replaceChildren();playing.btn.textContent="▶";playing=null}}
function playInto(slot,btn,id,title,length){
  if(playing&&playing.slot===slot){stopPlaying();return}
  stopPlaying();
  const f=el("iframe","player");f.src="https://www.youtube-nocookie.com/embed/"+id+"?autoplay=1";
  f.allow="autoplay; encrypted-media; picture-in-picture";f.allowFullscreen=true;slot.append(f);
  if(title)slot.append(el("p","vt","Playing: "+title+(length?" ("+length+")":"")+". If it won't play here, open it on YouTube."));
  btn.textContent="■";playing={slot,btn};
}

// ---------------------------------------------------------------- tabs
function render(){
  const tabs=$("#tabs");tabs.replaceChildren();
  const tab=(label,key,on,extra)=>{const b=el("button","tab"+(on?" on":""),label);if(extra)b.append(extra);
    b.onclick=()=>{cur=key;store.set("seed",typeof key==="number"?seeds[key].file:key);render()};tabs.append(b)};
  seeds.forEach((s,i)=>tab(s.seed.name,i,i===cur));
  tab("★ Library","__library",cur==="__library");
  tab("◎ Following","__following",cur==="__following");
  const open=state.requests.filter(r=>r.status!=="done").length;
  tab("⚙ Steer & queue","__steer",cur==="__steer",open?el("span","count",String(open)):null);
  stopPlaying();
  const list=$("#list");list.replaceChildren();
  $("#hidebox").style.display=typeof cur==="number"?"":"none";
  if(cur==="__library")return library(list);
  if(cur==="__following")return following(list);
  if(cur==="__steer")return steer(list);
  const seed=seeds[cur];if(!seed){list.append(el("p","empty","No recommendation lists yet. Ask Claude: /dig <artist or track>."));$("#progress").textContent="";return}
  const hide=$("#unrated").checked;
  updateProgress(seed);
  if(seed.example)list.append(el("p","seed","These are bundled examples. Ask Claude for recommendations (/dig <artist or track>) to create your own lists."));
  list.append(el("p","seed",seed.seed.description||""));
  for(const tier of seed.tiers){
    const items=seed.items.filter(it=>it.tier===tier.id&&!(hide&&(ratings[seed.file+"/"+it.id]||{}).rating));
    if(!items.length)continue;
    list.append(el("h2",null,tier.name),el("p","tierdesc",tier.description||""));
    items.forEach(it=>list.append(card(seed,it)));
  }
}
function updateProgress(seed){
  const n=seed.items.filter(i=>(ratings[seed.file+"/"+i.id]||{}).rating).length;
  $("#progress").textContent=n+" of "+seed.items.length+" rated";
}
function library(list){
  const groups=[["love","Loved"],["like","Liked"],["knew_like","Already knew and like"]];let n=0;
  for(const [v,name] of groups){
    const rows=[];seeds.forEach(s=>s.items.forEach(it=>{if((ratings[s.file+"/"+it.id]||{}).rating===v)rows.push([s,it])}));
    if(!rows.length)continue;n+=rows.length;
    list.append(el("h2",null,name+" ("+rows.length+")"));
    rows.forEach(([s,it])=>{const c=card(s,it);c.classList.remove("rated");c.querySelector(".what").append(el("div","rel","From the "+s.seed.name+" list"));list.append(c)});
  }
  $("#progress").textContent=n+" saved";
  if(!n)list.append(el("p","empty","Nothing here yet. Tracks you rate Love it, Like it or Knew it, like it are collected here."));
}

// ---------------------------------------------------------------- recommendation card
function card(seed,it){
  const key=seed.file+"/"+it.id,r=ratings[key]||{},L=it.links||{};
  const c=el("div","card"+(r.rating?" rated":""));
  const top=el("div","top");
  const play=el("button","play"+(L.youtube_id?"":" none"),L.youtube_id?"▶":"?");
  play.title=L.youtube_id?"Play here":"Look for a video";
  const what=el("div","what");
  const h=el("div");h.append(el("span","artist",it.artist),document.createTextNode(" — "),el("span","title",it.title));
  what.append(h);
  if(it.release)what.append(el("div","rel",it.release));
  top.append(play,what);c.append(top);
  if(it.why)c.append(el("div","why",it.why));
  if(it.evidence&&it.evidence.length){const ch=el("div","chips");
    if(it.evidence.length>1)ch.append(el("span","chip n",it.evidence.length+" methods agree"));
    it.evidence.forEach(e=>ch.append(el("span","chip",e)));c.append(ch)}
  const slot=el("div");c.append(slot);
  play.onclick=async()=>{
    if(L.youtube_id)return playInto(slot,play,L.youtube_id,L.youtube_title,L.youtube_length);
    play.textContent="…";const v=await post("/api/video",{q:it.play||it.artist+" "+it.title});
    if(v.error||!v.id){play.textContent="?";slot.replaceChildren(el("p","err",(v.error||"No video found.")+" Try the YouTube search link."));return}
    playInto(slot,play,v.id,v.title,v.length)};
  const links=el("div","links");
  const add=(t,u)=>{if(!u)return;const a=el("a",null,t);a.href=u;a.target="_blank";a.rel="noopener";links.append(a)};
  add("YouTube",L.youtube_id?"https://www.youtube.com/watch?v="+L.youtube_id:null);
  add("Search YouTube","https://www.youtube.com/results?search_query="+encodeURIComponent(it.play||it.artist+" "+it.title));
  add("Bandcamp",L.bandcamp);add("Discogs",L.discogs);add(L.url_label||"Link",L.url);
  c.append(links);
  const rate=el("div","rate");
  RATES.forEach(([v,t])=>{const b=el("button",r.rating===v?"on":"",t);b.dataset.r=v;
    b.onclick=async()=>{const nv=(ratings[key]||{}).rating===v?"":v;await save(seed.file,it,{rating:nv});
      [...rate.children].forEach(x=>x.classList.toggle("on",x.dataset.r===nv));
      if(typeof cur==="number")updateProgress(seed)};rate.append(b)});
  c.append(rate);
  const note=el("input","note");note.placeholder="Optional note: what you liked or didn't";note.value=r.note||"";
  note.onchange=()=>save(seed.file,it,{note:note.value});c.append(note);
  const acts=el("div","actions");
  const ex=el("button","btn primary","Explore around this →");
  ex.onclick=()=>openExplore({artist:it.artist,title:it.title,discogs:L.discogs,label:it.artist+" – "+it.title,from:seed.seed.name});
  acts.append(ex,digMenu({seed:seed.file,item_id:it.id,artist:it.artist,title:it.title}));
  c.append(acts);
  return c;
}

// ---------------------------------------------------------------- dig-from-here queue
function digMenu(base,types=DIGS){
  const wrap=el("span","menu");const b=el("button","btn","Dig from here ▾");wrap.append(b);
  let list=null;
  const close=()=>{if(list){list.remove();list=null;document.removeEventListener("click",outside,true)}};
  const outside=e=>{if(!wrap.contains(e.target))close()};
  b.onclick=()=>{if(list)return close();list=el("div","menu-list");
    types.forEach(([t,name])=>{const o=el("button",null,name);o.onclick=()=>{close();queueForm(wrap,{...base,type:t})};list.append(o)});
    wrap.append(list);document.addEventListener("click",outside,true)};
  return wrap;
}
function queueForm(anchor,req){
  const host=anchor.closest(".card,.find,.list-row,.drawer-body")||anchor.parentElement;
  const old=host.querySelector(".queue-form");if(old)old.remove();
  const f=el("div","queue-form");
  const what=req.target||[req.artist,req.title].filter(Boolean).join(" – ");
  f.append(el("div",null,DIG_NAME[req.type]+": "+what));
  const note=el("input","note");note.placeholder=req.type==="less"?"What should there be less of? (optional)":"What about it? e.g. the pads, the tempo, the mood (optional)";
  const go=el("button","btn primary","Add to queue"),cancel=el("button","btn","Cancel"),msg=el("span");
  const row=el("div","actions");row.append(go,cancel,msg);f.append(note,row);host.append(f);note.focus();
  cancel.onclick=()=>f.remove();
  go.onclick=async()=>{go.disabled=true;const q=await post("/api/requests",{action:"add",request:{...req,note:note.value}});
    if(q.error){msg.className="err";msg.textContent=q.error;go.disabled=false;return}
    state.requests=q;f.replaceChildren(el("span","ok","Queued. Claude works through the queue next time you ask for a dig."));
    setTimeout(()=>f.remove(),2500);refreshTabs()};
}
function refreshTabs(){const t=$("#tabs");const open=state.requests.filter(r=>r.status!=="done").length;
  const last=t.lastChild;if(last){const c=last.querySelector(".count");if(c)c.remove();if(open)last.append(el("span","count",String(open)))}}

// ---------------------------------------------------------------- explore drawer
let trail=[],view="record",drawer=null;
function openExplore(centre,kind){
  trail=[centre];view=kind||(centre.kind)||(centre.artist&&centre.title?"record":"label");showDrawer();
}
function showDrawer(){
  if(!drawer){
    const shade=el("div","shade");shade.onclick=closeExplore;
    const d=el("aside","drawer");d.setAttribute("role","dialog");d.setAttribute("aria-label","Explore");
    d.append(el("div","drawer-head"),el("div","drawer-body"));
    document.body.append(shade,d);document.body.classList.add("drawer-open");drawer={shade,d};
    document.addEventListener("keydown",escClose);
  }
  drawHead();loadView();
}
function escClose(e){if(e.key==="Escape")closeExplore()}
function closeExplore(){if(!drawer)return;if(playing&&drawer.d.contains(playing.slot))stopPlaying();
  drawer.shade.remove();drawer.d.remove();drawer=null;document.body.classList.remove("drawer-open");document.removeEventListener("keydown",escClose)}
function centre(){return trail[trail.length-1]}
function drawHead(){
  const h=$(".drawer-head",drawer.d);h.replaceChildren();
  const x=el("button","close","×");x.title="Close (Esc)";x.onclick=closeExplore;h.append(x);
  if(trail.length>1){const cr=el("div","crumbs");trail.forEach((c,i)=>{
    if(i)cr.append(document.createTextNode("›"));
    if(i===trail.length-1)cr.append(el("span",null,c.label));
    else{const b=el("button",null,c.label);b.onclick=()=>{trail=trail.slice(0,i+1);view=c.kind||"record";showDrawer()};cr.append(b)}});h.append(cr)}
  const c=centre();
  h.append(el("p","centre",c.fixed?c.label:"Exploring: "+c.label));
  if(!c.fixed){const vt=el("div","vtabs");
    VIEWS.forEach(([k,name])=>{const b=el("button","tab"+(view===k?" on":""),name);
      b.onclick=()=>{view=k;drawHead();loadView()};vt.append(b)});h.append(vt)}
}
const cache=new Map();
async function loadView(){
  const body=$(".drawer-body",drawer.d);body.replaceChildren();
  const c=centre();const kind=c.fixed?c.kind:view;
  const req={kind,artist:c.artist,title:c.title,discogs:c.discogs,release_id:c.release_id,name:c.name,slug:c.slug};
  if(["record","artist","label"].includes(kind)&&!state.discogs&&!c.slug){
    body.append(el("p","err","This view needs a Discogs token. See the README, section \"Discogs token\". DJ sets works without one."));return}
  const ck=JSON.stringify(req);
  let v=cache.get(ck);
  if(!v){
    body.append(el("p","loading",kind==="sets"?"Searching NTS and MixesDB set lists. The first look can take up to a minute…":"Looking this up…"));
    const token=ck;drawer.loading=token;
    v=await post("/api/explore",req);
    if(!drawer||drawer.loading!==token)return;
    if(!v.error)cache.set(ck,v);
    body.replaceChildren();
  }
  if(v.error){body.append(el("p","err",v.error));return}
  renderView(body,v,kind);
}
function renderView(body,v,kind){
  body.append(el("h3",null,v.title));
  if(v.subtitle)body.append(el("p","rel",v.subtitle));
  const links=el("div","links");(v.links||[]).forEach(l=>{if(!l.url)return;const a=el("a",null,l.label);a.href=l.url;a.target="_blank";a.rel="noopener";links.append(a)});
  if(v.follow&&v.follow.type==="label")links.append(followButton(v.follow));
  if(kind==="label"&&v.follow)links.append(digMenu({type:"label",target:v.follow.name},[["label","Dig through this label"]]));
  body.append(links);
  if(v.groups&&v.groups.length){
    const g=el("div","groups");
    v.groups.forEach(x=>{
      if(kind==="sets"){const row=el("span","chip");row.append(document.createTextNode(x.name+" "));
        if(x.nts)row.append(followButton({type:"host",name:x.name,nts:x.nts}));g.append(row)}
      else if(x.url){const a=el("a","chip",x.name);a.href=x.url;a.target="_blank";a.rel="noopener";g.append(a)}
      else g.append(el("span","chip",x.name+(x.count?" ("+x.count+")":"")))});
    body.append(g)}
  (v.notes||[]).forEach(n=>body.append(el("p","rel",n)));
  // filters
  const st=state.steering||{};const f=el("div","filters");
  const hideKnown=el("input");hideKnown.type="checkbox";hideKnown.checked=store.get("hideKnown")==="1";
  const lk=el("label");lk.append(hideKnown,document.createTextNode(" Hide what's already on your lists"));f.append(lk);
  let steerBox=null;
  if(st.max_have||st.year_from||st.year_to){steerBox=el("input");steerBox.type="checkbox";steerBox.checked=!!st.filter_explore;
    const ls=el("label");ls.append(steerBox,document.createTextNode(" Apply steering limits ("+steerSummary(st)+")"));f.append(ls)}
  body.append(f);
  const list=el("div");body.append(list);
  const draw=()=>{list.replaceChildren();store.set("hideKnown",hideKnown.checked?"1":"0");
    let finds=v.finds;
    if(hideKnown.checked)finds=finds.filter(x=>!x.known||x.known.other_version);
    if(steerBox&&steerBox.checked)finds=finds.filter(x=>passesSteering(x,st));
    if(!finds.length)list.append(el("p","empty",v.finds.length?"Everything here is filtered out.":"Nothing found."));
    finds.forEach(x=>list.append(findRow(x,kind)))};
  hideKnown.onchange=draw;if(steerBox)steerBox.onchange=draw;draw();
}
function steerSummary(s){const p=[];if(s.max_have)p.push("≤ "+s.max_have+" owners");
  if(s.year_from||s.year_to)p.push((s.year_from||"…")+"–"+(s.year_to||"…"));return p.join(", ")}
function passesSteering(x,s){
  if(s.max_have&&x.have!=null&&x.have>s.max_have)return false;
  if(x.year&&s.year_from&&x.year<s.year_from)return false;
  if(x.year&&s.year_to&&x.year>s.year_to)return false;
  return true}
function findRow(x,kind){
  const row=el("div","find");const top=el("div","top");
  const play=el("button","play small"+(x.youtube_id?"":" none"),x.youtube_id?"▶":"?");
  play.title=x.youtube_id?"Play here":"Look for a video";
  const what=el("div","what");const h=el("div");
  h.append(el("span","artist",x.artist||"Unknown"),document.createTextNode(" — "),el("span",null,x.title));what.append(h);
  const meta=[x.record?null:x.release,x.year,x.label,x.catno].filter(Boolean).join(" · ");
  if(meta)what.append(el("div","rel",meta));
  const stats=[];if(x.have!=null)stats.push(x.have+" own");if(x.want!=null)stats.push(x.want+" want");
  if(x.rating)stats.push("rated "+Number(x.rating).toFixed(2));if(x.sets>1)stats.push("in "+x.sets+" sets");
  if(stats.length||x.context)what.append(el("div","ctx",[stats.join(", "),x.context].filter(Boolean).join(" · ")));
  if(x.known){const k=el("div","chips");
    k.append(el("span","chip known",(x.known.other_version?"Another version is on your ":"On your ")+x.known.list+" list"+(x.known.rating?": "+RATE_NAME[x.known.rating]:"")));what.append(k)}
  top.append(play,what);row.append(top);
  const slot=el("div");row.append(slot);
  play.onclick=async()=>{
    if(x.youtube_id)return playInto(slot,play,x.youtube_id,x.video_title);
    play.textContent="…";const r=await post("/api/video",{q:x.play||x.artist+" "+x.title});
    if(r.error||!r.id){play.textContent="?";slot.replaceChildren(el("p","err",r.error||"No video found."));return}
    x.youtube_id=r.id;x.video_title=r.title;playInto(slot,play,r.id,r.title,r.length)};
  // rating
  const rate=el("div","rate compact");let rid=x._rid;
  const mine=()=>rid?((ratings[EXPLORED+"/"+rid]||{}).rating||""):"";
  RATES.forEach(([v])=>{const b=el("button",mine()===v?"on":"",SHORT[v]);b.dataset.r=v;b.title=RATE_NAME[v];
    b.onclick=async()=>{const nv=mine()===v?"":v;
      const j=await save(EXPLORED,{id:rid||"new",artist:x.artist,title:x.title,tier:kind,evidence:[]},
        {rating:nv,item:{...x,kind,from:centre().label}});
      if(j.error){row.append(el("p","err",j.error));return}
      rid=x._rid=j.id;[...rate.children].forEach(y=>y.classList.toggle("on",y.dataset.r===nv));reloadSeeds()};rate.append(b)});
  row.append(rate);
  const acts=el("div","acts");
  const go=el("button",null,"Explore from here →");
  go.onclick=()=>{trail.push({artist:x.artist,title:x.title,release_id:x.release_id,discogs:x.discogs,label:x.artist+" – "+x.title});
    view=x.record?"record":(x.release_id?"record":"sets");showDrawer()};
  acts.append(go);
  if(x.discogs){const a=el("a",null,"Discogs");a.href=x.discogs;a.target="_blank";a.rel="noopener";acts.append(a)}
  if(x.set_url){const a=el("a",null,"Set");a.href=x.set_url;a.target="_blank";a.rel="noopener";acts.append(a)}
  const s=el("a",null,"Search YouTube");s.href="https://www.youtube.com/results?search_query="+encodeURIComponent(x.play||x.artist+" "+x.title);s.target="_blank";s.rel="noopener";acts.append(s);
  const q=el("button",null,"Queue: more like this");q.onclick=()=>queueForm(q,{type:"more",artist:x.artist,title:x.title,seed:EXPLORED});acts.append(q);
  row.append(acts);
  return row;
}
function followButton(f){
  const isOn=()=>f.type==="host"?state.follows.hosts.some(h=>h.nts===f.nts):state.follows.labels.some(l=>l.name===f.name);
  const b=el("button","btn follow");
  const set=()=>b.textContent=isOn()?"✓ Following":"+ Follow "+(f.type==="host"?"show":"label");set();
  b.onclick=async e=>{e.stopPropagation();const j=await post("/api/follows",{action:isOn()?"remove":"add",follow:f});
    if(!j.error){state.follows=j;set()}};
  return b;
}

// ---------------------------------------------------------------- following tab
function following(list){
  $("#progress").textContent="";
  const F=state.follows||{hosts:[],labels:[]};
  list.append(el("p","seed","Radio shows and labels that keep producing music you love. Open one to hear what's new; rate anything you find and it lands in the Explored list. Follow more from the Explore panel."));
  list.append(el("h2",null,"Radio shows"));
  if(!F.hosts.length)list.append(el("p","tierdesc","None yet. In the Explore panel, the DJ sets view lists the shows that played a pick, each with a Follow button."));
  F.hosts.forEach(h=>{const r=el("div","list-row");const g=el("div","grow");
    const a=el("a","artist",h.name);a.href=h.url;a.target="_blank";a.rel="noopener";g.append(a);if(h.why)g.append(el("div","rel",h.why));
    const b=el("button","btn primary","Latest episodes");b.onclick=()=>{trail=[{fixed:true,kind:"host",slug:h.nts,label:"Latest from "+h.name}];showDrawer()};
    r.append(g,b,digMenu({type:"host",target:h.name,target_url:h.url},[["host","Dig through this radio show"]]),followButton({type:"host",name:h.name,nts:h.nts}));list.append(r)});
  list.append(el("h2",null,"Labels"));
  if(!F.labels.length)list.append(el("p","tierdesc","None yet. In the Explore panel, the Label view has a Follow button."));
  F.labels.forEach(l=>{const r=el("div","list-row");const g=el("div","grow");g.append(el("span","artist",l.name));if(l.why)g.append(el("div","rel",l.why));
    const n=el("button","btn primary","Newest");n.onclick=()=>{trail=[{fixed:true,kind:"newest",name:l.discogs_id||l.name,label:"Newest on "+l.name}];showDrawer()};
    const w=el("button","btn","Most wanted");w.onclick=()=>{trail=[{fixed:true,kind:"label",name:l.discogs_id||l.name,label:"Most wanted on "+l.name}];showDrawer()};
    if(!state.discogs){n.disabled=w.disabled=true;n.title=w.title="Needs a Discogs token"}
    r.append(g,n,w,digMenu({type:"label",target:l.name},[["label","Dig through this label"]]),followButton({type:"label",name:l.name,discogs_id:l.discogs_id}));list.append(r)});
}

// ---------------------------------------------------------------- steer & queue tab
function steer(list){
  $("#progress").textContent="";
  const s=state.steering||{};
  list.append(el("h2",null,"Steering for the next round"),el("p","tierdesc","Claude reads these before researching. Leave anything blank to let your ratings decide."));
  const form=el("div");
  const field=(label,input)=>{const f=el("div","field");const l=el("label",null,label);f.append(l,input);return f};
  const num=(k,ph)=>{const i=el("input");i.type="number";i.min="0";i.placeholder=ph||"any";i.value=s[k]??"";i.dataset.k=k;return i};
  const sel=(k,opts)=>{const i=el("select");opts.forEach(([v,t])=>{const o=el("option",null,t);o.value=v;i.append(o)});i.value=s[k]||"";i.dataset.k=k;return i};
  const txt=(k,ph)=>{const i=el("textarea");i.rows=2;i.placeholder=ph;i.value=s[k]||"";i.dataset.k=k;return i};
  const r1=el("div","row2");r1.append(field("How obscure: at most this many Discogs owners",num("max_have","e.g. 300")),field("Picks per round",num("round_size","e.g. 40")));
  const r2=el("div","row2");r2.append(field("Years from",num("year_from","e.g. 1990")),field("Years to",num("year_to","e.g. 2005")));
  const r3=el("div","row2");
  r3.append(field("Beats",sel("beats",[["","Let my ratings decide"],["beats","Mostly with a beat"],["mixed","A mix"],["beatless","Beatless and ambient welcome"]])),
    field("Music made since about 2012",sel("modern",[["","Let my ratings decide"],["less","Less"],["some","Some"],["more","More"]])));
  form.append(r1,r2,r3,
    field("More of (anything: moods, sounds, scenes, labels)",txt("more_of","e.g. dreamy alternate mixes, Italian dream house, warm pads")),
    field("Less of",txt("less_of","e.g. jazzy chords, anything harsh, vocals")));
  const fx=el("input");fx.type="checkbox";fx.checked=!!s.filter_explore;fx.dataset.k="filter_explore";
  const lfx=el("label");lfx.append(fx,document.createTextNode(" Also apply the owner and year limits in the Explore panel (you can switch it off there)"));
  const ff=el("div","field");ff.append(lfx);form.append(ff);
  const saveB=el("button","btn primary","Save steering"),msg=el("span");
  const row=el("div","actions");row.append(saveB,msg);form.append(row);
  if(s.updated)msg.append(el("span","rel","Last saved "+s.updated.replace("T"," ")));
  saveB.onclick=async()=>{const out={};form.querySelectorAll("[data-k]").forEach(i=>{out[i.dataset.k]=i.type==="checkbox"?i.checked:i.value});
    const j=await post("/api/steering",{steering:out});
    msg.replaceChildren(el("span",j.error?"err":"ok",j.error||"Saved. Claude will follow this next round."));if(!j.error)state.steering=j};
  list.append(form);
  // queue
  list.append(el("h2",null,"Dig-from-here queue"),el("p","tierdesc","Requests you've made from picks and the Explore panel. Next time, ask Claude to \"work through my queue\" (or run /dig with no seed) and it researches each one, then marks it done."));
  const open=state.requests.filter(r=>r.status!=="done"),done=state.requests.filter(r=>r.status==="done");
  if(!open.length)list.append(el("p","tierdesc","Nothing queued. Use \"Dig from here\" on any pick."));
  const reqRow=r=>{const row=el("div","list-row");const g=el("div","grow");
    g.append(el("div","artist",DIG_NAME[r.type]||r.type));
    g.append(el("div",null,r.target||[r.artist,r.title].filter(Boolean).join(" – ")));
    if(r.note)g.append(el("div","rel","“"+r.note+"”"));
    g.append(el("div","rel",(r.status==="done"?"Done"+(r.result?": "+r.result:""):"Queued")+" · "+(r.created||"").replace("T"," ").slice(0,16)));
    const rm=el("button","btn",r.status==="done"?"Clear":"Remove");
    rm.onclick=async()=>{const q=await post("/api/requests",{action:"remove",id:r.id});if(!q.error){state.requests=q;render()}};
    row.append(g,rm);return row};
  open.forEach(r=>list.append(reqRow(r)));
  if(done.length){list.append(el("h3",null,"Done"));done.slice(-10).reverse().forEach(r=>list.append(reqRow(r)))}
}

$("#unrated").onchange=render;
load();
