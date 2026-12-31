// WaxCompass listening page. Plain JavaScript, no build step.
const RATES=[["love","Love it"],["like","Like it"],["close","Close, not quite"],["no","Not for me"],["knew_like","Knew it, like it"],["knew_no","Knew it, not for me"]];
const SHORT={love:"Love",like:"Like",close:"Close",no:"No",knew_like:"Knew ♥",knew_no:"Knew ✕"};
const RATE_NAME=Object.fromEntries(RATES);
const DIGS=[["more","More like this"],["artist","Dig deeper into this artist"],["label","Dig through this label"],["less","Less like this"]];
const DIG_NAME={more:"More like this",artist:"Dig deeper into this artist",label:"Dig through this label",host:"Dig through this radio show",less:"Less like this",seed:"Use as a new seed"};
const VIEWS=[["record","Same record"],["artist","Artist"],["label","Label"],["sets","DJ sets"]];
const EXPLORED="explore";
// One-tap reasons, offered once a pick is rated. Claude reads these, so keep the wording steady.
const PRAISE=["great atmosphere","beautiful melody","warm sound","great groove","lovely voice"];
const GRIPES=["a bit plain","solid, not amazing","too funky","too jazzy","too hard","too cold","too busy","not enough beat","wrong mood"];
const REASONS={love:PRAISE,like:[...PRAISE,...GRIPES],close:[...PRAISE,...GRIPES],no:GRIPES,knew_like:PRAISE,knew_no:GRIPES};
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
  if(location.hash==="#mixmaster")return;
  const s=store.get("seed");const i=seeds.findIndex(x=>x.file===s);
  if(["__drop","__library","__following","__steer"].includes(s))cur=s;else if(i>=0)cur=i;
  render();
}
async function reloadSeeds(){seeds=await fetch("/api/recs").then(r=>r.json())}
async function save(seedFile,it,patch){
  const body={seed:seedFile,id:it.id,artist:it.artist,title:it.title,tier:it.tier,evidence:it.evidence||[],...patch};
  const j=await post("/api/rate",body);
  if(j.ratings){
    ratings=j.ratings;
    if(mixSession?.port && "rating" in patch && !seeds.find(s=>s.file===seedFile)?.example){
      const source=patch.item||it,links=source.links||{};
      mixSession.port.postMessage({type:"favorite",key:seedFile+"/"+j.id,
        name:[it.artist,it.title].filter(Boolean).join(" — "),
        detail:({love:"Loved",like:"Liked",knew_like:"Already knew"})[patch.rating]||"",
        video:links.youtube_id||source.youtube_id,start:links.youtube_start||source.video_start});
    }
  }
  return j;
}

// ---------------------------------------------------------------- player (one at a time, anywhere)
let ytReady=null;
function youtubeApi(){
  return ytReady=ytReady||new Promise(ok=>{
    if(window.YT&&YT.Player)return ok(true);
    window.onYouTubeIframeAPIReady=()=>ok(true);
    const t=document.createElement("script");t.src="https://www.youtube.com/iframe_api";t.onerror=()=>ok(false);document.head.append(t);
    setTimeout(()=>ok(!!(window.YT&&YT.Player)),6000)});
}
// A player that says when YouTube refuses a video (deleted, or not allowed on other sites).
function makePlayer(host,id,{start=0,onPlaying,onRefused,onEnded}={}){
  let p=null,ready=false,dead=false,want={id,start};
  const mount=el("div");host.replaceChildren(mount);
  youtubeApi().then(ok=>{
    if(dead)return;
    if(!ok){const f=el("iframe");f.src="https://www.youtube-nocookie.com/embed/"+want.id+"?autoplay=1&start="+want.start;
      f.allow="autoplay; encrypted-media; picture-in-picture";f.allowFullscreen=true;host.replaceChildren(f);return}
    const first=want;
    p=new YT.Player(mount,{host:"https://www.youtube-nocookie.com",width:"100%",height:"100%",videoId:first.id,
      playerVars:{autoplay:1,playsinline:1,rel:0,start:first.start,origin:location.origin},
      events:{
        onReady:()=>{ready=true;if(want!==first)p.loadVideoById({videoId:want.id,startSeconds:want.start});else p.playVideo()},
        onStateChange:e=>{if(dead)return;if(e.data===1){if(p.isMuted())p.unMute();if(!p.getVolume())p.setVolume(100);if(onPlaying)onPlaying()}if(e.data===0&&onEnded)onEnded()},
        onError:e=>{if(!dead&&onRefused&&[100,101,150].includes(e.data))onRefused(want.id)}}})});
  const has=f=>ready&&p&&typeof p[f]==="function";
  return{
    play(id,start=0){want={id,start};if(has("loadVideoById"))p.loadVideoById({videoId:id,startSeconds:start})},
    seek(t){if(has("seekTo"))p.seekTo(t,true)},
    volume(v){if(has("setVolume")){p.setVolume(v);if(v&&p.isMuted())p.unMute()}},
    duration(){return has("getDuration")?p.getDuration():0},
    loading(){return !ready||p.getPlayerState()===3},
    playing(){return has("getPlayerState")&&p.getPlayerState()===1},
    destroy(){dead=true;try{if(p&&p.destroy)p.destroy()}catch(e){}host.replaceChildren()}};
}
function stopPlaying(){if(playing){playing.player.destroy();playing.slot.replaceChildren();playing.btn.textContent=playing.idle;playing=null}}
function playInto(slot,btn,v,onRefused){
  if(playing&&playing.slot===slot){stopPlaying();return}
  stopPlaying();
  const box=el("div","player"),idle=btn.textContent==="…"?"▶":btn.textContent;slot.replaceChildren(box);
  slot.append(el("p","vt","Playing: "+[v.title||"video",v.length&&"("+v.length+")",v.start&&"from "+clock(v.start)].filter(Boolean).join(" ")));
  const player=makePlayer(box,v.id,{start:v.start||0,onRefused:id=>{stopPlaying();if(onRefused)onRefused(id)}});
  btn.textContent="■";playing={slot,btn,player,idle};
}
const clock=n=>(n>=3600?Math.floor(n/3600)+":"+String(Math.floor(n%3600/60)).padStart(2,"0"):Math.floor(n/60))+":"+String(Math.floor(n%60)).padStart(2,"0");

// ---------------------------------------------------------------- finding a video
const videoOf=L=>({id:L.youtube_id,title:L.youtube_title,length:L.youtube_length,start:L.youtube_start});
const trackQuery=it=>({artist:it.artist,title:it.title,play:it.play,release:it.release,discogs:(it.links||{}).discogs||it.discogs,exclude:(it.links||{}).youtube_blocked||[]});
async function setVideo(seedFile,it,body){
  const j=await post("/api/video/set",{seed:seedFile,id:it.id,...body});
  if(j.links)it.links=j.links;
  return j;
}
// The saved video won't play here: record that, then save another copy if one clearly matches.
async function replaceVideo(seedFile,it,badId){
  await setVideo(seedFile,it,{blocked:badId});
  const r=await post("/api/video",trackQuery(it)),best=(r.options||[])[0];
  if(best&&best.sure)await setVideo(seedFile,it,{video:best});
  return r;
}
// Choose a video by ear: suggestions, a search, or a pasted link. onPick(video) saves it.
function videoFinder(slot,q,{intro,options,onPick}){
  const box=el("div","finder");slot.replaceChildren(box);
  if(intro)box.append(el("p",null,intro));
  const rows=el("div");box.append(rows);
  const paste=el("input","note");paste.placeholder="Or paste a YouTube link you found";
  const s=el("a",null,"Search YouTube yourself ↗");s.target="_blank";s.rel="noopener";
  s.href="https://www.youtube.com/results?search_query="+encodeURIComponent(q.play||q.artist+" "+q.title);
  const foot=el("div","links");foot.append(s);box.append(paste,foot);
  const show=vs=>{vs.forEach(v=>{
    const row=el("div","option"),line=el("div","top"),b=el("button","play small","▶"),what=el("div","what"),use=el("button","btn","Use this one"),mine=el("div");
    b.title="Play here";what.append(el("div",null,v.title));
    what.append(el("div","rel",[v.channel,v.length,v.start&&"the whole record; your track is about "+clock(v.start)+" in"].filter(Boolean).join(" · ")));
    b.onclick=()=>playInto(mine,b,v,()=>mine.replaceChildren(el("p","err","YouTube won't let this one play here.")));
    use.onclick=()=>{stopPlaying();onPick(v)};
    line.append(b,what,use);row.append(line,mine);rows.append(row)})};
  const look=async()=>{const w=el("p","loading","Looking for this track…");rows.replaceChildren(w);
    const r=await post("/api/video",q).catch(()=>({error:"Video search unavailable. Try a link."}));w.remove();
    if(r.error)rows.append(el("p","err",r.error));
    else if(!r.options.length)rows.append(el("p","rel","I tried several searches and found no copy of this track on YouTube."));
    else show(r.options)};
  paste.onchange=async()=>{if(!paste.value.trim())return;const r=await post("/api/video",{url:paste.value.trim()});
    if(r.error){foot.append(el("p","err",r.error));return}onPick(r.options[0])};
  if(options)show(options);else look();
  if(options){const again=el("button","btn","Search again");again.onclick=()=>{stopPlaying();look()};foot.append(again)}
}

// ---------------------------------------------------------------- one-tap reasons
function reasons(seedFile,it){
  const key=seedFile+"/"+it.id,w=el("div","reasons");
  const draw=()=>{const r=ratings[key]||{},on=r.tags||[];w.replaceChildren();if(!r.rating)return;
    [...new Set([...(REASONS[r.rating]||[]),...on])].forEach(t=>{const b=el("button","reason"+(on.includes(t)?" on":""),t);b.setAttribute("aria-pressed",on.includes(t));
      b.onclick=async()=>{const now=(ratings[key]||{}).tags||[];await save(seedFile,it,{tags:now.includes(t)?now.filter(x=>x!==t):[...now,t]});draw()};w.append(b)})};
  draw();w.redraw=draw;return w;
}

// ---------------------------------------------------------------- tabs
function render(){
  if(drop)dropCleanup();
  const tabs=$("#tabs");tabs.replaceChildren();
  const tab=(label,key,on,extra)=>{const b=el("button","tab"+(on?" on":""),label);if(extra)b.append(extra);
    b.onclick=()=>{cur=key;if(key!=="__mix")store.set("seed",typeof key==="number"?seeds[key].file:key);render()};tabs.append(b)};
  if(mixSession){
    tab("MixMaster","__mix",cur==="__mix");
    $("#progress").textContent="";
  }
  tab("▶ Needle drop","__drop",cur==="__drop");
  seeds.forEach((s,i)=>tab(s.seed.name,i,i===cur));
  tab("★ Library","__library",cur==="__library");
  tab("◎ Following","__following",cur==="__following");
  const open=state.requests.filter(r=>r.status!=="done").length;
  tab("⚙ Steer & queue","__steer",cur==="__steer",open?el("span","count",String(open)):null);
  stopPlaying();
  const list=$("#list");list.replaceChildren();
  $("#hidebox").style.display=typeof cur==="number"?"":"none";
  if(cur==="__mix")return mixTab(list);
  if(cur==="__drop")return dropTab(list);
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
  const aside=[];seeds.forEach(s=>s.items.forEach(it=>{const k=s.file+"/"+it.id;if(crateOf(k).aside&&!(ratings[k]||{}).rating)aside.push([s,it])}));
  if(aside.length){list.append(el("h2",null,"Set aside to hear in full ("+aside.length+")"),el("p","tierdesc","From needle drop. Rate one and it leaves this pile."));
    aside.forEach(([s,it])=>list.append(card(s,it)))}
  for(const [v,name] of groups){
    const rows=[];seeds.forEach(s=>s.items.forEach(it=>{if((ratings[s.file+"/"+it.id]||{}).rating===v)rows.push([s,it])}));
    if(!rows.length)continue;n+=rows.length;
    list.append(el("h2",null,name+" ("+rows.length+")"));
    rows.forEach(([s,it])=>{const c=card(s,it);c.classList.remove("rated");c.querySelector(".what").append(el("div","rel","From the "+s.seed.name+" list"));list.append(c)});
  }
  $("#progress").textContent=n+" saved";
  if(!n&&!aside.length)list.append(el("p","empty","Nothing here yet. Tracks you rate Love it, Like it or Knew it, like it are collected here."));
}

// ---------------------------------------------------------------- recommendation card
function card(seed,it){
  const key=seed.file+"/"+it.id,r=ratings[key]||{},L=it.links||{};
  const c=el("div","card"+(r.rating?" rated":""));
  const top=el("div","top");
  const play=el("button","play");
  const face=()=>{const y=(it.links||{}).youtube_id;play.classList.toggle("none",!y);play.textContent=y?"▶":"?";play.title=y?"Play here":"Find a video";if(swap)swap.textContent=y?"Wrong video?":"Find a video"};let swap=null;face();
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
  const start=()=>playInto(slot,play,videoOf(it.links),refused);
  const find=(intro,options)=>videoFinder(slot,trackQuery(it),{intro,options,onPick:async v=>{
    const j=await setVideo(seed.file,it,{video:v});
    if(j.error){slot.append(el("p","err",j.error));return}
    slot.replaceChildren();face();start()}});
  const refused=async id=>{
    slot.replaceChildren(el("p","loading","YouTube won't play that video here. Looking for another copy…"));face();play.disabled=true;
    const r=await replaceVideo(seed.file,it,id);play.disabled=false;face();
    if(it.links.youtube_id)start();
    else find("The saved video won't play here, and I'm not sure about these. Is it one of them?",r.options&&r.options.length?r.options:null)};
  play.onclick=()=>{
    if((it.links||{}).youtube_id)return start();
    if(slot.firstChild){stopPlaying();slot.replaceChildren();return}
    const m=(it.links||{}).youtube_maybe;
    find(m?"I couldn't be sure which video is right. Is it one of these?":"No video saved yet.",m)};
  const links=el("div","links");
  const add=(t,u)=>{if(!u)return;const a=el("a",null,t);a.href=u;a.target="_blank";a.rel="noopener";links.append(a)};
  add("YouTube",L.youtube_id?"https://www.youtube.com/watch?v="+L.youtube_id+(L.youtube_start?"&t="+L.youtube_start:""):null);
  if(!seed.example){swap=el("button","linkish");face();
    swap.onclick=()=>{stopPlaying();find(it.links.youtube_id?"Pick a different video:":null,null)};links.append(swap)}
  add("Bandcamp",L.bandcamp);add("Discogs",L.discogs);add(L.url_label||"Link",L.url);
  c.append(links);
  const rate=el("div","rate");
  RATES.forEach(([v,t])=>{const b=el("button",r.rating===v?"on":"",t);b.dataset.r=v;
    b.onclick=async()=>{const nv=(ratings[key]||{}).rating===v?"":v;await save(seed.file,it,{rating:nv});
      [...rate.children].forEach(x=>x.classList.toggle("on",x.dataset.r===nv));why.redraw();
      if(typeof cur==="number")updateProgress(seed)};rate.append(b)});
  const why=reasons(seed.file,it);
  c.append(rate,why);
  const note=el("input","note");note.placeholder="Optional note: what you liked or didn't";note.value=r.note||"";
  note.onchange=()=>save(seed.file,it,{note:note.value});c.append(note);
  const acts=el("div","actions");
  const ex=el("button","btn primary","Explore around this →");
  ex.onclick=()=>openExplore({artist:it.artist,title:it.title,discogs:L.discogs,label:it.artist+" – "+it.title,from:seed.seed.name});
  acts.append(ex,digMenu({seed:seed.file,item_id:it.id,artist:it.artist,title:it.title}));
  mixButton(acts,it);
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
// DJ-set tracklists usually contain just names. Resolve nearby visible rows in
// order, sharing lookups across redraws. Only a click starts the inline player.
const videoLookups=new Map();
let videoQueue=Promise.resolve();
function findCandidates(x){
  const query={artist:x.artist,title:x.title,release:x.release,discogs:x.discogs,exclude:x.blocked||[]};
  const key=JSON.stringify(query);
  if(!videoLookups.has(key)){
    const result=videoQueue.then(async()=>{
      const reply=await post("/api/video",query);
      if(reply.error)throw Error(reply.error);
      return reply.options||[];
    });
    videoQueue=result.catch(()=>videoLookups.delete(key));
    videoLookups.set(key,result);
  }
  return videoLookups.get(key);
}

function findPlayer(row,play,slot,acts,x,automatic){
  const query=()=>({artist:x.artist,title:x.title,release:x.release,discogs:x.discogs,exclude:x.blocked||[]});
  const link=el("a"),choose=el("button");
  const status=el("div","rel");
  link.target="_blank";link.rel="noopener";
  acts.append(link,choose);
  row.querySelector(".what").append(status);
  let options=x._options,waiting=false;
  function face(){
    const ready=!!x.youtube_id;
    play.classList.toggle("none",!ready);
    play.textContent=ready?"▶":waiting?"…":"?";
    play.title=ready?"Play here":waiting?"Looking for a video":"Choose a video";
    play.setAttribute("aria-label",play.title+" · "+x.title);
    link.textContent=ready?"YouTube ↗":"Search YouTube";
    link.href=ready?"https://www.youtube.com/watch?v="+encodeURIComponent(x.youtube_id)+
      (x.video_start?"&t="+encodeURIComponent(x.video_start):""):
      "https://www.youtube.com/results?search_query="+encodeURIComponent(x.play||x.artist+" "+x.title);
    choose.textContent=ready?"Wrong video?":"Choose video";
    status.textContent=ready?"":waiting?"Looking for a YouTube match…":
      options?.length?"Check the version before playing.":options?"No confident match. Try another link.":"";
  }
  function assign(v){
    x.youtube_id=v.id;x.video_title=v.title;x.video_length=v.length;x.video_start=v.start;
    delete x._options;
    face();rememberMix();
  }
  function start(){
    playInto(slot,play,{id:x.youtube_id,title:x.video_title,length:x.video_length,start:x.video_start},id=>{
      x.youtube_id=null;(x.blocked=x.blocked||[]).push(id);
      options=undefined;delete x._options;
      face();rememberMix();
      picker("YouTube won't play that video here. Try another version.");
    });
  }
  function picker(intro){
    stopPlaying();
    videoFinder(slot,query(),{intro,options:options?.length?options:null,onPick:v=>{
      assign(v);start();
    }});
  }
  async function resolve(){
    if(x.youtube_id||options)return;
    waiting=true;face();
    try{
      const matches=await findCandidates(x);
      if(x.youtube_id)return;
      options=matches;
      if(matches[0]?.sure)assign(matches[0]);
      else{x._options=options;rememberMix()}
    }catch{options=[]}
    finally{waiting=false;if(playing?.slot!==slot)face()}
  }
  choose.onclick=()=>picker();
  play.onclick=async()=>{
    if(x.youtube_id)return start();
    if(slot.firstChild){stopPlaying();slot.replaceChildren();return}
    if(automatic){
      play.disabled=true;
      try{await resolve()}finally{play.disabled=false}
      if(!row.isConnected||slot.firstChild)return;
      if(x.youtube_id)return start();
    }
    picker();
  };
  face();
  if(automatic&&!x.youtube_id&&!options&&window.IntersectionObserver){
    const observer=new IntersectionObserver(entries=>{
      if(!row.isConnected){observer.disconnect();return}
      if(entries.some(e=>e.isIntersecting)){
        observer.disconnect();resolve();
      }
    },{rootMargin:"180px"});
    observer.observe(row);
  }
}

function findRow(x,kind,source){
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
  // rating
  // A result can already have a rating in another tab or an older saved search.
  if(mixSession&&!x._rid){
    const prior=seeds.find(s=>s.file===EXPLORED)?.items.find(it=>mixKey(it)===mixKey(x));
    if(prior)x._rid=prior.id;
  }
  const rate=el("div","rate compact");let rid=x._rid;
  const mine=()=>rid?((ratings[EXPLORED+"/"+rid]||{}).rating||""):"";
  RATES.forEach(([v])=>{const b=el("button",mine()===v?"on":"",SHORT[v]);b.dataset.r=v;b.title=RATE_NAME[v];
    b.onclick=async()=>{const nv=mine()===v?"":v;
      const j=await save(EXPLORED,{id:rid||"new",artist:x.artist,title:x.title,tier:kind,evidence:[]},
        {rating:nv,item:{...x,_options:undefined,kind,from:source||centre().label}});
      if(j.error){row.append(el("p","err",j.error));return}
      rid=x._rid=j.id;rememberMix();[...rate.children].forEach(y=>y.classList.toggle("on",y.dataset.r===nv));reloadSeeds()};rate.append(b)});
  row.append(rate);
  const acts=el("div","acts");
  const go=el("button",null,"Explore from here →");
  go.onclick=()=>{if(source)trail=[];trail.push({artist:x.artist,title:x.title,release_id:x.release_id,discogs:x.discogs,label:x.artist+" – "+x.title});
    view=x.record?"record":(x.release_id?"record":"sets");showDrawer()};
  acts.append(go);
  if(x.discogs){const a=el("a",null,"Discogs");a.href=x.discogs;a.target="_blank";a.rel="noopener";acts.append(a)}
  if(x.set_url){const a=el("a",null,"Set");a.href=x.set_url;a.target="_blank";a.rel="noopener";acts.append(a)}
  findPlayer(row,play,slot,acts,x,!!mixSession);
  const q=el("button",null,"Queue: more like this");q.onclick=()=>queueForm(q,{type:"more",artist:x.artist,title:x.title,seed:EXPLORED});acts.append(q);
  mixButton(acts,x);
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

// Keep search results in this tab only. A reload reconnects to the original list.
let mixSession=null;
const mixCacheKey="wax.mixmaster.session.v1";
function rememberMix(){
  const m=mixSession;
  if(!m)return;
  const found=Array.from(m.found,([key,{track,near}])=>[key,track,[...near]]);
  try{
    sessionStorage.setItem(mixCacheKey,JSON.stringify({
      session:m.session,name:m.name,tracks:m.tracks,found,searched:m.searched,focus:m.focus,coverage:m.coverage,
      status:m.searching?"Search interrupted. Showing the results so far.":m.status,
      added:[...m.added]
    }));
  }catch{
    const status=$("#progress");
    if(status)status.textContent="Tab storage unavailable. Refreshing may lose these results.";
  }
}
function restoredMix(){
  // New windows may inherit a copy of the opener's storage.
  if(performance.getEntriesByType?.("navigation")[0]?.type!=="reload")return null;
  try{return JSON.parse(sessionStorage.getItem(mixCacheKey))}catch{return null}
}
function connectMix(loaded){
  const list=$("#list"),bar=$("header .bar"),cached=restoredMix();
  bar.style.display="none";
  const wait=el("p","seed","Waiting for your set…");
  wait.setAttribute("role","status");
  list.replaceChildren(el("h2",null,"Explore a MixMaster set"),wait);
  const retry="Return to your set in MixMaster and choose Explore in WaxCompass to reconnect.";
  let received=false;
  function show(data,port,restore){
    bar.style.display="";
    const tracks=restore?cached.tracks:data.tracks.map(t=>{
      const [first,...rest]=t.name.split(/\s+[-–—]\s+/);
      return {artist:rest.length?first:"",title:rest.length?rest.join(" — "):first,mode:t.mode};
    });
    mixSession={name:data.name,session:data.session,tracks,port,pending:new Map(),serial:0,
      found:new Map(),searching:false,added:new Set(restore?cached.added:[])};
    mixSession.focus=restore&&cached.focus?cached.focus:["warm","hazy"];
    if(restore){
      mixSession.coverage=cached.coverage||[];
      mixSession.initialized=true;
      mixSession.searched=cached.searched;
      mixSession.status=cached.status;
      for(const [key,track,near] of cached.found)mixSession.found.set(key,{track,near:new Set(near)});
    }
    cur="__mix";
    render();
    rememberMix();
  }
  async function disconnected(){
    if(!cached){wait.textContent=retry;return}
    if(!await loaded){wait.textContent="WaxCompass could not load its library.";return}
    if(!received)show(cached,null,true);
  }
  if(!window.opener||window.opener.closed){disconnected();return}
  const timeout=setTimeout(disconnected,cached?1600:12000);
  function accept(e){
    if(e.source!==window.opener||!["http://127.0.0.1:8874","null","file://"].includes(e.origin)||
        e.data!=="mixmaster"||!e.ports[0])return;
    window.removeEventListener("message",accept);
    const port=e.ports[0];
    port.onmessage=async ({data})=>{
      if(data.request){mixSession?.pending.get(data.request)?.(data.result);return}
      clearTimeout(timeout);
      if(data.error){wait.textContent=data.error;return}
      if(!Array.isArray(data.tracks)||!data.tracks.length){wait.textContent="Add a track to your set first.";return}
      received=true;
      wait.textContent="Opening "+data.name+"…";
      if(!await loaded){wait.textContent="WaxCompass could not load its library. "+retry;return}
      show(data,port,!!cached&&!!data.session&&data.session===cached.session);
    };
  }
  window.addEventListener("message",accept);
  window.opener.postMessage("mixmaster-ready","*");
}

function mixButton(parent,track){
  if(!mixSession)return;
  const m=mixSession;
  const key=mixKey(track);
  const added=m.added.has(key)&&m.found.get(key)?.track===track;
  const button=el("button","btn mix-add",added?"Added":"+ Add to list");
  button.disabled=added||!m.port;
  button.title="Add to "+m.name;
  const status=el("span","rel");status.setAttribute("role","status");
  button.onclick=()=>{
    const request=++m.serial;
    button.disabled=true;button.textContent="Saving…";status.textContent="";
    const timer=setTimeout(()=>done("Reopen WaxCompass from your list in MixMaster."),10000);
    function done(result){
      clearTimeout(timer);m.pending.delete(request);
      const saved=["Added","Already in list"].includes(result);
      if(saved){m.added.add(key);rememberMix()}
      button.disabled=saved;
      button.textContent=saved?result:"+ Add to list";
      status.textContent=saved?"In "+m.name:result;
    }
    m.pending.set(request,done);
    const links=track.links||{};
    m.port.postMessage({type:"add",request,find:{artist:track.artist,title:track.title,
      video:links.youtube_id||track.youtube_id,start:links.youtube_start||track.video_start}});
  };
  parent.append(button,status);
}

function mixKey(t){
  return [t.artist,t.title].join(" ").toLowerCase().replace(/[^\p{L}\p{N}]+/gu," ").trim();
}

// Rank against the whole selection. A single DJ transition is a browsing clue.
async function searchMix(tracks){
  const m=mixSession;
  if(m.searching)return;
  if(playing&&$("#mixResults")?.contains(playing.slot))stopPlaying();
  m.searching=true;m.found.clear();m.coverage=[];
  m.searched=tracks.map(t=>t.artist+" — "+t.title);
  m.status="Checking tracklists, releases and past research. A first search can take a minute per track.";
  rememberMix();drawMixResults();
  try{
    const data=await post("/api/mix",{picks:tracks.map(({artist,title})=>({artist,title})),focus:m.focus});
    if(data.error||!data.coverage){
      m.status=data.error==="not found"?"Restart the WaxCompass server to use the new set search.":data.error||"Search unavailable.";
      return;
    }
    m.coverage=data.coverage;
    const existing=new Set(m.tracks.map(mixKey));
    let count=0;
    for(const group of ["shared","related","neighbours"]){
      for(const {track,why,via} of data[group]){
        const id=mixKey(track);
        if(!id||existing.has(id)||m.found.has(id))continue;
        track.group=group;
        track.reasons=why;
        m.found.set(id,{track,near:new Set(via.map(i=>m.searched[i]))});
        if(group!=="neighbours")count++;
      }
    }
    m.status=count?count+" picks with supporting evidence":"No corroborated picks this time. Try a different combination.";
  }catch{
    m.status="Could not finish the search. Check that WaxCompass is running and try again.";
  }finally{
    m.searching=false;rememberMix();
    if(cur==="__mix")drawMixResults();
  }
}

function drawMixResults(){
  const m=mixSession,box=$("#mixResults");
  if(!box)return;
  $("#mixSearch").disabled=m.searching;
  box.replaceChildren();
  if(!m.searched)return;
  const status=el("p","mix-status",m.status);status.setAttribute("role","status");
  box.append(status);
  if(m.searching)return;
  const coverage=el("details","mix-coverage");
  coverage.append(el("summary",null,"What turned up for each track"));
  m.searched.forEach((title,i)=>{
    const info=m.coverage?.[i];
    if(!info)return;
    const lines=[info.matches+" matching DJ "+(info.matches===1?"set":"sets"),
      info.release?"Release · "+info.release:"No verified release",info.incomplete?"Partial search":""];
    const p=el("p","rel");p.append(el("strong",null,title),el("br"),document.createTextNode(lines.filter(Boolean).join(" · ")));
    coverage.append(p);
  });
  if(m.coverage?.length)box.append(coverage);
  for(const [group,heading] of [["shared","Connected to multiple picks"],["related","More from one pick"],["neighbours","DJ neighbours only"]]){
    const rows=[...m.found.values()].filter(x=>(x.track.group||"neighbours")===group);
    if(!rows.length)continue;
    const section=el(group==="neighbours"?"details":"section","mix-group "+group);
    section.append(el(group==="neighbours"?"summary":"h2",null,heading+" · "+rows.length));
    function fill(){
      for(const {track,near} of rows){
        section.append(el("p","mix-near",track.reasons?.join(" · ")||"Played near "+[...near].join(" · ")));
        if(track.research_note)section.append(el("p","mix-research",track.research_note));
        section.append(findRow(track,"sets",m.name));
      }
    }
    if(group==="neighbours"){
      section.append(el("p","seed","These tracks appeared nearby in a DJ set. Their sound may be very different."));
      section.addEventListener("toggle",()=>{if(section.open&&!section.querySelector(".find"))fill()});
    }else fill();
    box.append(section);
  }
}

function mixTab(list){
  const m=mixSession;
  $("#progress").textContent=m.port?"Connected to MixMaster":"Restored search · Reopen from MixMaster to add tracks.";
  const intro=el("div","mix-intro");
  intro.append(el("span","mix-source","MixMaster · "+m.tracks.length+(m.tracks.length===1?" track":" tracks")),
    el("h2",null,m.name),el("p","seed","Choose up to four tracks. WaxCompass checks DJ sets, record labels, release styles and your earlier research. Tracks you’ve rated stay out of the results."));
  list.append(intro);
  const form=el("div","card mix-form");
  const note=el("p","seed");
  const search=el("button","btn primary","Find tracks for this set");search.id="mixSearch";
  const selected=()=>m.tracks.filter(t=>t.selected);
  note.setAttribute("role","status");
  function update(){
    note.textContent=selected().length+" of 4 selected";
    if(!selected().length)note.textContent="Check a track to search. Fill in any missing artist or title.";
  }
  if(!m.initialized){
    const options=m.tracks.filter(t=>t.artist&&t.title);
    [...options.filter(t=>t.mode==="Essential"),...options.filter(t=>t.mode!=="Essential")]
      .slice(0,4).forEach(t=>t.selected=true);
    m.initialized=true;
  }
  const rows=el("div","mix-rows");
  for(const t of m.tracks){
    const row=el("div","mix-row"),pick=el("input");pick.type="checkbox";pick.checked=!!t.selected;
    pick.setAttribute("aria-label","Include "+t.title);
    pick.onchange=()=>{
      if(pick.checked&&selected().length>=4){pick.checked=false;note.textContent="Uncheck one of the four tracks first.";return}
      t.selected=pick.checked;update();rememberMix();
    };
    row.append(pick);
    for(const field of ["artist","title"]){
      const input=el("input","note");input.value=t[field];input.placeholder=field==="artist"?"Artist":"Track title";
      input.setAttribute("aria-label",input.placeholder);
      input.oninput=()=>{t[field]=input.value.trim();rememberMix()};row.append(input);
    }
    const around=el("button","btn","Explore →");
    around.onclick=()=>{
      if(!t.artist||!t.title){note.textContent="Fill in both artist and track title to explore.";return}
      openExplore({artist:t.artist,title:t.title,label:t.artist+" — "+t.title},"sets");
    };
    row.append(around);rows.append(row);
  }
  update();
  search.onclick=()=>{
    const picks=selected();
    if(!picks.length||picks.some(t=>!t.artist||!t.title)){note.textContent="Select tracks with both artist and title filled in.";return}
    searchMix(picks.map(t=>({...t})));
  };
  const preferences=el("div","mix-focus");
  preferences.append(el("strong",null,"Give more weight to"));
  for(const [key,label] of [["warm","Warmth & gentle groove"],["hazy","Hazy, melodic & experimental"]]){
    const text=el("label"),check=el("input");check.type="checkbox";check.checked=m.focus.includes(key);
    check.onchange=()=>{m.focus=check.checked?[...m.focus,key]:m.focus.filter(x=>x!==key);rememberMix()};
    text.append(check,document.createTextNode(" "+label));preferences.append(text);
  }
  const actions=el("div","actions");actions.append(search,note);
  form.append(el("p","seed","Check artist and title before searching. Edits here only affect the search."),rows,preferences,el("p","seed","Uses research notes and release tags. No audio is analyzed."),actions);
  form.append(el("p","seed",m.port?"Keep MixMaster open. Ratings update your favorites. Use + Add to list to save finds to “"+m.name+"”.":"Search restored. To save finds, reopen WaxCompass from your set."));
  const box=el("div");box.id="mixResults";
  list.append(form,box);drawMixResults();
}

$("#unrated").onchange=render;
if(location.hash==="#mixmaster")connectMix(load().then(()=>true,()=>false));
else load();
