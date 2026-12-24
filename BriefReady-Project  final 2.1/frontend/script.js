"use strict";
/* The thinking happens in Python (analyser.py). This page only shows the results. */
async function api(path,body){
  const form=body instanceof FormData;
  const res=await fetch(path,{method:"POST",headers:form?{}:{"Content-Type":"application/json"},body:form?body:JSON.stringify(body)});
  const data=await res.json().catch(()=>({}));
  if(!res.ok) throw new Error(data.error||"Server error "+res.status);
  return data;
}

/* ===== UI helpers ===== */
const $=id=>document.getElementById(id);
const esc=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const icon=n=>`<svg class="i" aria-hidden="true"><use href="#${n}"/></svg>`;
const STATUS={confirmed:["Confirmed","check"],unclear:["Unclear","help"],missing:["Missing","x"]};
const tag=(s,text)=>`<span class="tag ${s}">${icon(STATUS[s][1])}${text||STATUS[s][0]}</span>`;
const copyBtn=(key,label)=>`<button class="btn btn-sm" data-copy="${key}" aria-label="Copy ${label}">${icon("copy")}Copy</button>`;
let toastTimer, run=0;
function toast(msg){ const t=$("toast"); t.textContent=msg; t.classList.add("show"); clearTimeout(toastTimer); toastTimer=setTimeout(()=>t.classList.remove("show"),1800); }
async function copyText(text){
  try{ await navigator.clipboard.writeText(text); toast("✓ Copied"); }
  catch(e){ /* fallback for files opened locally or older browsers */
    const a=document.createElement("textarea"); a.value=text; a.style.position="fixed"; a.style.opacity="0"; document.body.appendChild(a); a.select();
    let ok=false; try{ok=document.execCommand("copy");}catch(_){ }
    a.remove(); toast(ok?"✓ Copied":"Copy blocked. Select the text and copy it.");
  }
}
const fit=el=>{ el.style.height="auto"; el.style.height=el.scrollHeight+2+"px"; };

/* ===== Build results ===== */
function render(text,{items,vague,questions,gaps,checks,marks,fields,mail,score,warning}){
  const by=s=>items.filter(i=>i.status===s);
  const column=s=>`<div class="card">${tag(s,STATUS[s][0]+" · "+by(s).length)}${by(s).map(i=>`<div class="item"><h3>${esc(i.label)}</h3><p class="muted">${esc(i.note)}</p>${i.quote?`<div class="quote">“${esc(i.quote)}”</div>`:""}</div>`).join("")||'<p class="muted small item">Nothing in this group.</p>'}</div>`;

  /* highlight evidence inside the original text */
  let html="", pos=0;
  marks.forEach(([s,cls])=>{
    const at=text.indexOf(s,pos); if(at<0) return;
    html+=esc(text.slice(pos,at))+(cls?`<mark class="${cls}" title="${STATUS[cls][0]} evidence">${esc(s)}</mark>`:esc(s)); pos=at+s.length;
  });
  html+=esc(text.slice(pos));

  $("results").innerHTML=`
  ${warning?`<div class="card" role="alert" style="border:2px solid #d97706;margin-bottom:16px"><strong>⚠ ${esc(warning)}</strong><br><span class="small">Results below may be wrong. Example: “We need a website for our bakery with a contact form.”</span></div>`:""}
  <div class="head"><div><span class="eyebrow">Results</span><h2 id="resTitle" tabindex="-1">Analysis dashboard</h2></div><div class="actions"><button class="btn" id="speak">🔊 Read message</button><button class="btn btn-primary" id="saveBrief">Save brief</button><button class="btn" id="reset">Reset analysis</button></div></div>
  <div class="rise">
    <div class="grid3" style="margin-top:0">${["confirmed","unclear","missing"].map(s=>`<div class="card stat">${tag(s)}<b>${by(s).length}</b><span class="muted small">${s==="confirmed"?"stated by the client":s==="unclear"?"need more detail":"not provided"}</span></div>`).join("")}</div>
    <div class="card" style="margin-top:16px">
      <h3>Your message to the client</h3>
      <p class="muted small">Read it, change anything, then send. Add the client’s name and yours.</p>
      <textarea id="mail" aria-label="Message to client"></textarea>
      <div class="actions"><button class="btn btn-primary" data-copy="mail">${icon("copy")}Copy message</button><button class="btn" id="share" aria-haspopup="dialog">Share</button><button class="btn btn-ghost" id="rebuild" hidden>Update with new answers</button></div>
      <dialog id="shareBox" aria-label="Share message" style="margin:auto;padding:20px;width:min(320px,90vw);border:1px solid #8886;border-radius:14px;background:Canvas;color:CanvasText;color-scheme:inherit">
        <h3 style="margin:0 0 12px">Share with client</h3>
        <div id="topApps" style="display:grid;grid-template-columns:repeat(5,1fr);gap:4px"><button data-share="whatsapp" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;font-size:12px;display:grid;justify-items:center;gap:4px;padding:4px 0"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:46px;height:46px;border-radius:14px;background:#128C4A;color:#fff;font-weight:700;font-size:17px">W</span>WhatsApp</button><button data-share="gmail" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;font-size:12px;display:grid;justify-items:center;gap:4px;padding:4px 0"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:46px;height:46px;border-radius:14px;background:#C5221F;color:#fff;font-weight:700;font-size:17px">M</span>Gmail</button><button data-share="telegram" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;font-size:12px;display:grid;justify-items:center;gap:4px;padding:4px 0"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:46px;height:46px;border-radius:14px;background:#1C7DB8;color:#fff;font-weight:700;font-size:17px">T</span>Telegram</button><button data-share="outlook" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;font-size:12px;display:grid;justify-items:center;gap:4px;padding:4px 0"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:46px;height:46px;border-radius:14px;background:#0A64B0;color:#fff;font-weight:700;font-size:17px">O</span>Outlook</button><button id="allApps" aria-label="More apps" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;font-size:12px;display:grid;justify-items:center;gap:4px;padding:4px 0"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:46px;height:46px;border-radius:14px;background:#666;color:#fff;font-weight:700;font-size:17px">&#8943;</span>More</button></div>
        <div id="appList" hidden><button class="btn btn-ghost" type="button" id="backApps">&#8592; All apps</button><div style="display:grid;max-height:50vh;overflow:auto"><button data-share="whatsapp" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#128C4A;color:#fff;font-weight:700;font-size:17px">W</span>WhatsApp</button><button data-share="gmail" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#C5221F;color:#fff;font-weight:700;font-size:17px">M</span>Gmail</button><button data-share="telegram" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#1C7DB8;color:#fff;font-weight:700;font-size:17px">T</span>Telegram</button><button data-share="outlook" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#0A64B0;color:#fff;font-weight:700;font-size:17px">O</span>Outlook</button><button data-share="mail" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#555;color:#fff;font-weight:700;font-size:17px">@</span>Email app</button><button data-share="sms" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#2E7D32;color:#fff;font-weight:700;font-size:17px">&#9993;</span>SMS</button><button data-share="yahoo" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#5F01D1;color:#fff;font-weight:700;font-size:17px">Y!</span>Yahoo</button><button data-share="x" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#000;color:#fff;font-weight:700;font-size:17px">X</span>X</button><button data-share="reddit" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#C43C00;color:#fff;font-weight:700;font-size:17px">R</span>Reddit</button><button data-share="line" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#048A3A;color:#fff;font-weight:700;font-size:17px">L</span>LINE</button><button data-share="copy" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#666;color:#fff;font-weight:700;font-size:17px">&#10697;</span>Copy</button><button data-share="more" type="button" style="background:none;border:0;color:inherit;font:inherit;cursor:pointer;display:flex;align-items:center;gap:14px;text-align:left;padding:8px 0;border-bottom:1px solid #8883"><span aria-hidden="true" style="display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:14px;background:#666;color:#fff;font-weight:700;font-size:17px">&#8943;</span>Phone apps (Bluetooth, etc.)</button></div></div>
        <button class="btn btn-ghost" id="closeShare" style="margin-top:12px">Cancel</button>
      </dialog>
    </div>
    <details><summary>Already know some answers? Add them here</summary>
    <div class="card ready">
      <div style="text-align:center"><div class="ring"><svg width="128" height="128" viewBox="0 0 128 128" aria-hidden="true"><circle cx="64" cy="64" r="52"/><circle id="arc" cx="64" cy="64" r="52"/></svg><b id="score">0%</b></div><h3>Brief readiness</h3><span class="muted small">Weighted by priority</span></div>
      <div id="gapBox"></div>
    </div>
    </details>
    <details id="more" open><summary>Full details: results, brief, checklist</summary>
    <div class="cols">${column("confirmed")}${column("unclear")}${column("missing")}</div>
    <div class="two">
      <div class="card"><h3>Vague language</h3>${vague.map(v=>`<div class="item">${tag("unclear","“"+esc(v.word)+"”")}<p>${esc(v.ask)}</p><div class="quote">“${esc(v.quote)}”</div></div>`).join("")||'<p class="muted small item">No common vague words found.</p>'}</div>
      <div class="card"><h3>Original request</h3><p class="muted small">Solid underline: confirmed. Dashed: has unclear points.</p><div class="original">${html}</div></div>
    </div>

    <div>
      <div class="head"><div><h2>Project brief</h2><span class="muted small">Draft. Click any text to edit.</span></div><button class="btn btn-primary btn-sm" data-copy="brief">${icon("copy")}Copy complete brief</button></div>
      <div class="card brief">${fields.map(([name,value],n)=>`<div class="field"><label for="f${n}">${name}</label><textarea id="f${n}" rows="1" data-name="${name}">${esc(value)}</textarea>${copyBtn("f"+n,name)}</div>`).join("")}</div>
    </div>

    <div>
      <div class="head"><h2>Client questions</h2>${copyBtn("questions","all questions")}</div>
      <div class="card">${[[1,"Critical"],[2,"Important"],[3,"Optional"]].map(([p,name])=>`<div class="group"><h3>${name}</h3>${questions.filter(q=>q.p===p).map(q=>`<div class="q"><span>${esc(q.q)}</span><button class="btn btn-sm" data-copy="q" aria-label="Copy question">${icon("copy")}</button></div>`).join("")||'<p class="muted small">No questions here.</p>'}</div>`).join("")}</div>
    </div>

    <div>
      <div class="head"><div><h2>Deliverables checklist</h2><span class="muted small" id="done"></span></div>${copyBtn("checks","checklist")}</div>
      <div class="card"><p class="muted small">“To be confirmed” items are unclear or are common suggestions. They are not client requirements.</p><div id="checks"></div><button class="btn btn-sm" id="addItem" style="margin-top:10px">+ Add item</button></div>
    </div>
    </details>
  </div>`;
  $("results").hidden=false;
  checks.forEach(([label,ok])=>addCheck(label,ok));
  startGaps(gaps,questions,score);
  mailData={items,vague,answers:[]}; showMail(mail); setStep(3);
  $("more").addEventListener("toggle",()=>$("results").querySelectorAll(".field textarea").forEach(fit));
  $("results").querySelectorAll(".field textarea").forEach(fit);
  progressDone();
}

/* ===== Ready-to-send client message ===== */
let mailData, mailEdited=false;
function setStep(n){ [...$("steps").children].forEach((li,i)=>li.classList.toggle("on",i<n)); }
function showMail(mail){ $("mail").value=mail; $("rebuild").hidden=true; mailEdited=false; }
/* Python rewrites the message and the score after new answers. */
async function writeMail(replace=true){
  const id=run;
  try{
    const {mail,score}=await api("/api/mail",mailData);
    if(id!==run) return;
    showScore(score);
    if(replace) showMail(mail); else $("rebuild").hidden=false;
  }catch(e){ console.error(e); toast("Could not update the message"); }
}
const shareText=()=>$("mail").value.replace(/^Subject:.*\n+/,"").trim();
function openWhatsApp(){
  window.open("https://wa.me/?text="+encodeURIComponent(shareText()),"_blank","noopener");
}
function openTelegram(){
  window.open("https://t.me/share/url?url="+encodeURIComponent(" ")+"&text="+encodeURIComponent(shareText()),"_blank","noopener");
}
/* Phone/computer share menu. If the browser has none, copy instead. */
async function shareMessage(){
  const text=shareText();
  if(!navigator.share){ await copyText(text); toast("Copied. Paste it in any app."); return; }
  try{ await navigator.share({title:"Project details",text}); }
  catch(e){ if(e.name!=="AbortError") copyText(text); }
}
function shareTo(app){
  const own={whatsapp:openWhatsApp,gmail:openGmail,telegram:openTelegram,more:shareMessage,copy:()=>copyText(shareText())};
  if(own[app]) return own[app]();
  const t=encodeURIComponent(shareText()), sub=encodeURIComponent("Please confirm your project details");
  if(app==="x"&&shareText().length>280){ copyText(shareText()); toast("Too long for X. Copied instead."); return; }
  const url={outlook:`https://outlook.live.com/mail/0/deeplink/compose?subject=${sub}&body=${t}`,
    mail:`mailto:?subject=${sub}&body=${t}`, sms:`sms:?&body=${t}`,
    yahoo:`https://compose.mail.yahoo.com/?subject=${sub}&body=${t}`,
    x:`https://twitter.com/intent/tweet?text=${t}`,
    reddit:`https://www.reddit.com/submit?title=${sub}&text=${t}`,
    line:`https://line.me/R/share?text=${t}`}[app];
  window.open(url,"_blank","noopener");
}
function openGmail(){
  const [first,...rest]=$("mail").value.split("\n");
  const has=first.startsWith("Subject:");
  const subject=has?first.slice(8).trim():"Project details", body=has?rest.join("\n").trim():$("mail").value;
  const base="https://mail.google.com/mail/?view=cm&fs=1&su="+encodeURIComponent(subject);
  const full=base+"&body="+encodeURIComponent(body), long=full.length>7000;
  if(long) copyText(body);
  window.open(long?base:full,"_blank","noopener");
  if(long) toast("Message is long. Paste it into Gmail.");
}

/* ===== Resolve gaps one by one, with a readiness score =====
   Answers go into the brief only. They never change the evidence from the original request. */
const FIELD={type:"Project overview",objective:"Project objectives",audience:"Target audience",features:"Required features",pages:"Required pages",timeline:"Timeline",budget:"Budget",tech:"Technical requirements",design:"Design, content and support",content:"Design, content and support",hosting:"Design, content and support"};
let gap;
function startGaps(queue,questions,score){
  gap={queue,total:queue.length,at:0,saved:0,questions};
  showGap(); setTimeout(()=>showScore(score),100);
}
function showScore(pct){
  $("score").textContent=pct+"%"; $("arc").style.strokeDashoffset=327*(1-pct/100);
}
function showGap(){
  const t=gap.queue[gap.at], box=$("gapBox");
  if(!t){
    box.innerHTML=`<h3>${gap.total?"Review finished":"No gaps found"}</h3><p class="muted small">${gap.saved} of ${gap.total} answers added to the brief. Skipped items stay open.</p>`;
    return;
  }
  const [key,label,p,q]=t;
  box.innerHTML=`<span class="eyebrow">Resolve gaps · ${gap.at+1} of ${gap.total} · ${["Critical","Important","Optional"][p-1]}</span>
  <div class="rise"><div><h3 style="margin-top:6px"><label for="answer">${q}</label></h3>
  <textarea id="answer" placeholder="Type the client’s answer"></textarea>
  <div class="actions"><button class="btn btn-primary btn-sm" id="save">Add to brief</button><button class="btn btn-ghost btn-sm" id="skip">Skip</button></div></div></div>`;
}
function saveGap(){
  const answer=$("answer").value.trim();
  if(!answer){ toast("Type an answer first"); $("answer").focus(); return; }
  const [key,label,,q]=gap.queue[gap.at];
  const name=FIELD[key], find=n=>document.querySelector(`.field textarea[data-name="${n}"]`);
  let el=find(name);
  if(!el){
    const row=document.createElement("div"); row.className="field";
    row.innerHTML=`<label for="fx">${name}</label><textarea id="fx" rows="1" data-name="${name}"></textarea>${copyBtn("fx",name)}`;
    find("Unresolved questions").parentNode.before(row); el=$("fx");
  }
  const keep=el.value.split("\n").filter(l=>l && l!=="To be confirmed" && !l.includes("(unclear, to be confirmed)"));
  el.value=keep.concat("• "+label+": "+answer+" (client answer)").join("\n"); fit(el);
  /* drop the answered question from the unresolved list */
  const done=gap.questions.filter(x=>x.q===q || x.q.startsWith("About "+label.toLowerCase()+":")).map(x=>"• "+x.q);
  const open=find("Unresolved questions");
  open.value=open.value.split("\n").filter(l=>!done.includes(l)).join("\n")||"None"; fit(open);
  mailData.answers.push({key,label,answer});
  writeMail(!mailEdited);
  gap.saved++; gap.at++;
  showGap(); toast("✓ Added to brief");
  if($("answer")) $("answer").focus({preventScroll:true});
}

function addCheck(label,ok){
  const row=document.createElement("div"); row.className="check";
  row.innerHTML=`<input type="checkbox" aria-label="Mark complete"><input type="text" value="${esc(label)}" aria-label="Checklist item">${tag(ok?"confirmed":"unclear",ok?"Confirmed":"To be confirmed")}<button class="btn btn-ghost btn-sm" data-remove aria-label="Remove item">${icon("x")}</button>`;
  $("checks").appendChild(row); progressDone();
}
function progressDone(){ const all=document.querySelectorAll(".check input[type=checkbox]"); if($("done")) $("done").textContent=[...all].filter(c=>c.checked).length+" of "+all.length+" complete"; }

const checklistText=()=>[...document.querySelectorAll(".check")].map(r=>`[${r.querySelector("[type=checkbox]").checked?"x":" "}] ${r.querySelector("[type=text]").value} (${r.querySelector(".tag").textContent})`).join("\n");
const fieldText=el=>el.dataset.name+"\n"+el.value;

/* ===== Events ===== */
function refresh(){
  const v=$("input").value;
  $("counter").textContent=v.length+" / 5000";
  const files=window.queued?.length; $("analyse").disabled=!v.trim()&&!files; $("clear").disabled=!v&&!files;
}
function resetResults(){
  run++; setStep(1); $("results").hidden=true; $("results").innerHTML=""; $("progress").hidden=true; $("status").textContent="";
  $("analyse").innerHTML=`Analyse request <svg class="i arrow"><use href="#arrow"/></svg>`;
}
/* editing the request clears old results, so evidence never goes stale */
$("input").addEventListener("input",()=>{ resetResults(); refresh(); });
$("clear").onclick=()=>{ $("input").value=""; resetResults(); refresh(); $("input").focus(); };
$("example").onclick=()=>{ $("input").value="Hi! We need a modern website for our bakery. It should have a home page, a menu page and a contact form. We want to sell cakes to local customers. Maybe online payments if possible. Make it attractive and simple. We will send photos. I need it ASAP."; resetResults(); refresh(); };
$("analyse").onclick=async()=>{
  const text=$("input").value.trim(); if(!text) return;
  resetResults(); const id=run;
  const btn=$("analyse"), bar=$("progress"), fill=bar.firstElementChild;
  setStep(2); btn.disabled=true; btn.innerHTML='<span class="spin"></span>Analysing…'; bar.hidden=false;
  try{
    for(const [pct,msg] of [[30,"Reading the request…"],[65,"Sorting requirements…"],[100,"Drafting the brief…"]]){
      fill.style.transform=`scaleX(${pct/100})`; bar.setAttribute("aria-valuenow",pct); $("status").textContent=msg;
      await new Promise(r=>setTimeout(r,350));
      if(id!==run) return; /* user cleared or changed the text */
    }
    const data=await api("/api/analyse",{text});
    if(id!==run) return;
    render(text,data);
    $("status").textContent="✓ Analysis complete (rule-based)."; toast("✓ Analysis ready");
    $("resTitle").focus({preventScroll:true}); $("resTitle").scrollIntoView();
  }catch(e){ console.error(e); $("status").textContent="Analysis failed. Check your connection and try again."; }
  bar.hidden=true; btn.innerHTML=`Analyse again <svg class="i arrow"><use href="#arrow"/></svg>`; refresh();
};
$("results").addEventListener("click",e=>{
  const b=e.target.closest("button"); if(!b) return;
  if(b.id==="reset"){ resetResults(); refresh(); $("input").focus(); return; }
  const view=all=>{ $("appList").hidden=!all; $("topApps").style.display=all?"none":"grid"; };
  if(b.id==="share"){ view(false); $("shareBox").showModal(); return; }
  if(b.id==="allApps"){ view(true); return; }
  if(b.id==="backApps"){ view(false); return; }
  if(b.id==="closeShare"){ $("shareBox").close(); return; }
  if(b.dataset.share){ $("shareBox").close(); shareTo(b.dataset.share); return; }
  if(b.id==="saveBrief"){ saveBrief(); return; }
  if(b.id==="rebuild"){ writeMail(); return; }
  if(b.id==="save"){ saveGap(); return; }
  if(b.id==="skip"){ gap.at++; showGap(); return; }
  if(b.id==="addItem"){ addCheck("New item",false); $("checks").lastChild.querySelector("[type=text]").select(); return; }
  if(b.hasAttribute("data-remove")){ b.closest(".check").remove(); progressDone(); return; }
  const key=b.dataset.copy; if(!key) return;
  if(key==="brief") copyText("PROJECT BRIEF (draft)\n\n"+[...document.querySelectorAll(".field textarea")].map(fieldText).join("\n\n"));
  else if(key==="q") copyText(b.previousElementSibling.textContent);
  else if(key==="questions") copyText([...document.querySelectorAll(".group")].map(g=>g.querySelector("h3").textContent+"\n"+[...g.querySelectorAll(".q span")].map(s=>"• "+s.textContent).join("\n")).join("\n\n"));
  else if(key==="checks") copyText(checklistText());
  else if(key==="mail") copyText($("mail").value);
  else copyText(fieldText($(key)));
});
$("results").addEventListener("input",e=>{ if(e.target.id==="mail"){ mailEdited=true; return; } if(e.target.closest(".field")) fit(e.target); });
$("results").addEventListener("change",e=>{ if(e.target.type==="checkbox"){ e.target.parentNode.classList.toggle("done",e.target.checked); progressDone(); } });
document.addEventListener("pointerdown",e=>{
  const b=e.target.closest(".btn"); if(!b||b.disabled) return;
  const r=b.getBoundingClientRect(), dot=document.createElement("span");
  dot.className="ripple"; dot.style.left=e.clientX-r.left+"px"; dot.style.top=e.clientY-r.top+"px";
  b.appendChild(dot); setTimeout(()=>dot.remove(),500);
});
window.addEventListener("resize",()=>document.querySelectorAll(".field textarea").forEach(fit));

/* ===== Upload: Python reads the words from PDF / PNG / JPG (reader.py) ===== */
$("uploadBtn").onclick=()=>$("upload").click();
var queued=[];
function addFiles(files,topic){
  const big=files.filter(f=>f.size>10*1024*1024);
  files.filter(f=>!big.includes(f)).forEach(f=>queued.push({f,topic}));
  resetResults(); refresh();
  $("uploadMsg").textContent=big.length?"Too big (max 10 MB): "+big.map(f=>f.name).join(", "):"";
  if(queued.length) $("analyse").click(); /* read and analyse straight away */
}
$("upload").onchange=e=>{ addFiles([...e.target.files],"Uploaded file"); e.target.value=""; };
document.addEventListener("paste",e=>{
  if(!e.target.closest("#analyser")) return;
  const files=[...e.clipboardData.files];
  if(files.length){ e.preventDefault(); addFiles(files,"Pasted file"); }
});
/* Analyse: read waiting files first, then run the normal analysis. */
const analyseText=$("analyse").onclick;
$("analyse").onclick=async()=>{
  const msg=$("uploadMsg"), bad=[]; let cut=false;
  if(queued.length){
    $("analyse").disabled=$("uploadBtn").disabled=true;
    for(const {f,topic} of queued.splice(0)){
      msg.textContent="Reading "+f.name+" ...";
      try{
        const form=new FormData(); form.append("file",f,f.name||"pasted.png");
        const {text}=await api("/api/read",form);
        if(!text) throw new Error("no words found");
        const all=[$("input").value.trim(),topic+":\n"+text].filter(Boolean).join("\n\n");
        cut=cut||all.length>5000;
        $("input").value=all.slice(0,5000);
      }catch(err){ console.error(err); bad.push(f.name+" ("+err.message+")"); }
    }
    $("uploadBtn").disabled=false;
    refresh();
    msg.textContent=(bad.length?"Could not read: "+bad.join(", ")+".":"Files read.")+(cut?" Text was cut at 5000 letters.":"");
  }
  await analyseText();
};
$("clear").addEventListener("click",()=>{ queued=[]; refresh(); $("uploadMsg").textContent="Choose a PDF, picture, Word, PowerPoint, Excel or text file (max 10 MB). It is analysed automatically."; });

/* ===== Saved briefs: optimistic UI (screen changes first, server confirms after) ===== */
let owner="";
try{ owner=localStorage.getItem("owner")||""; }catch(e){}
if(!owner){ owner=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join(""); try{ localStorage.setItem("owner",owner); }catch(e){} }

async function call(method,path,body){
  const res=await fetch(path,{method,headers:{"X-Owner":owner,"Content-Type":"application/json"},body:body&&JSON.stringify(body)});
  if(!res.ok) throw new Error("Server error "+res.status);
  return res.status===204?null:res.json();
}
let rows=[], asked=0, waiting;
function draw(){
  const entries=rows.map((r,n)=>{
    const date=r.created?new Date(r.created.replace(" ","T")+"Z").toLocaleString():"";
    const detail=r.pending?"Saving…":[
      `Topic: ${r.topic||r.title}`,
      date&&`Saved ${date}`,
      r.kind==="project"&&r.total&&`${r.done} of ${r.total} checklist items complete`
    ].filter(Boolean).join(" · ");
    return `<div class="q" data-n="${n}"><span><strong>${esc(r.title)}</strong><br><span class="muted small">${esc(detail)}</span></span>
      <span class="actions">${r.pending?"":`<button class="btn btn-sm" data-act="star" aria-pressed="${!!r.starred}" aria-label="Star">${r.starred?"★":"☆"}</button><button class="btn btn-sm" data-act="open">Open</button><button class="btn btn-ghost btn-sm" data-act="delete">Delete</button>`}</span></div>`;
  });
  const empty=$("search").value.trim()?"No saved briefs match your search.":"No saved briefs yet. Generate and save a brief to see it here.";
  $("history").innerHTML=entries.join("")||`<p class="muted small">${empty}</p>`;
}
async function load(){
  const id=++asked;
  try{
    const data=await call("GET",`/api/briefs?q=${encodeURIComponent($("search").value.trim())}&sort=${$("sort").value}`);
    if(id===asked){ rows=data; draw(); } /* ignore late answers to old searches */
  }catch(e){ console.error(e); toast("Could not load saved briefs"); }
}
async function saveBrief(){
  const saveButton=$("saveBrief");
  if(saveButton.disabled) return;
  saveButton.disabled=true;
  const body={request:$("input").value.trim(),mail:$("mail").value,
    fields:[...document.querySelectorAll(".field textarea")].map(t=>[t.dataset.name,t.value]),
    checks:[...document.querySelectorAll(".check")].map(r=>[r.querySelector("[type=text]").value,r.querySelector("[type=checkbox]").checked,!!r.querySelector(".tag.confirmed")])};
  const temp={title:body.request.replace(/\s+/g," ").slice(0,60),pending:true};
  asked++; rows.unshift(temp); draw();
  try{ await call("POST","/api/briefs",body); }
  catch(e){ console.error(e); rows=rows.filter(r=>r!==temp); draw(); saveButton.disabled=false; toast("Save failed. Please try again."); return; }
  saveButton.textContent="Saved"; toast("✓ Brief saved");
  load();
}
async function saveGeneratedBrief(topic,content,kind,button){
  if(button.disabled) return;
  button.disabled=true;
  try{
    await call("POST","/api/briefs",{topic,content,kind});
    button.textContent="Saved"; button.dataset.saved="true";
    toast("✓ Brief saved"); load();
  }catch(e){
    console.error(e); button.disabled=false;
    toast("Save failed. Please try again.");
  }
}
async function open_(id){
  try{
    const saved=await call("GET","/api/briefs/"+id);
    if(saved.kind==="generated"){
      window.restoreSavedGeneratedBrief(saved.topic,saved.content,true);
      $("rStatus").textContent="Saved brief opened.";
      $("saved-briefs").scrollIntoView();
      return;
    }
    if(saved.kind==="research_report"){
      window.restoreSavedResearchBrief({...JSON.parse(saved.content),topic:saved.topic});
      $("rStatus").textContent="Saved report opened.";
      $("saved-briefs").scrollIntoView();
      return;
    }
    $("input").value=saved.request; resetResults(); refresh();
    const data=await api("/api/analyse",{text:saved.request});
    render(saved.request,data);
    saved.fields.forEach(([name,value])=>{
      let el=document.querySelector(`.field textarea[data-name="${CSS.escape(name)}"]`);
      if(!el){
        const row=document.createElement("div"); row.className="field";
        row.innerHTML=`<label for="fx">${esc(name)}</label><textarea id="fx" rows="1" data-name="${esc(name)}"></textarea>${copyBtn("fx",esc(name))}`;
        document.querySelector('.field textarea[data-name="Unresolved questions"]').parentNode.before(row); el=$("fx");
      }
      el.value=value; fit(el);
    });
    showMail(saved.mail); mailEdited=true;
    $("checks").innerHTML="";
    saved.checks.forEach(([label,done,ok])=>{ addCheck(label,ok); if(done){ const box=$("checks").lastChild.querySelector("[type=checkbox]"); box.checked=true; box.parentNode.classList.add("done"); } });
    progressDone(); $("resTitle").scrollIntoView();
  }catch(e){ console.error(e); toast("Could not open that brief"); }
}
$("history").onclick=async e=>{
  const b=e.target.closest("button"); if(!b) return;
  const n=+b.closest("[data-n]").dataset.n, row=rows[n];
  if(b.dataset.act==="open") return open_(row.id);
  if(b.dataset.act==="delete"&&!confirm(`Delete “${row.title}”? This cannot be undone.`)) return;
  asked++;
  if(b.dataset.act==="star"){
    row.starred=!row.starred; draw();
    try{ await call("PATCH","/api/briefs/"+row.id,{starred:row.starred}); }
    catch(err){ row.starred=!row.starred; draw(); toast("Could not update. Change undone."); }
  }else{
    rows.splice(n,1); draw();
    try{ await call("DELETE","/api/briefs/"+row.id); }
    catch(err){ toast("Delete failed. Brief restored."); load(); }
  }
};
$("search").oninput=()=>{ clearTimeout(waiting); waiting=setTimeout(load,250); };
$("sort").onchange=load;
(async()=>{
  try{ const s=await (await fetch("/api/settings")).json(); $("sort").innerHTML=s.sorts.map(([v,t])=>`<option value="${v}">${t}</option>`).join(""); }catch(e){ console.error(e); }
  load();
})();

/* ===== Easy-to-use extras ===== */
function addText(t){ const box=$("input"); box.value=(box.value.trim()+" "+t).trim().slice(0,5000); box.dispatchEvent(new Event("input")); }
$("helpers").onclick=e=>{ const t=e.target.dataset.add; if(t) addText(t); };

/* keep the draft if the page is refreshed */
try{ const d=localStorage.getItem("draft"); if(d) addText(d); }catch(e){}
addEventListener("pagehide",()=>{ try{ localStorage.setItem("draft",$("input").value); }catch(e){} });

document.addEventListener("keydown",e=>{ if((e.ctrlKey||e.metaKey)&&e.key==="Enter"&&e.target.closest("#analyser")) $("analyse").click(); });

$("results").addEventListener("click",e=>{
  if(!e.target.closest("#speak")) return;
  if(!window.speechSynthesis) return toast("Read aloud is not supported here");
  if(speechSynthesis.speaking) speechSynthesis.cancel();
  else speechSynthesis.speak(new SpeechSynthesisUtterance($("mail").value));
});

const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
if(Speech){
  const mic=$("dictate"), rec=new Speech(); let on=false;
  rec.lang="en-IN"; rec.continuous=true;
  const show=v=>{ on=v; mic.textContent=v?"⏹ Stop dictation":"🎤 Dictate"; mic.setAttribute("aria-pressed",v); };
  rec.onresult=e=>{ for(let i=e.resultIndex;i<e.results.length;i++) if(e.results[i].isFinal) addText(e.results[i][0].transcript); };
  rec.onend=()=>show(false);
  rec.onerror=e=>toast("Microphone problem: "+e.error);
  mic.onclick=()=>{ if(on) rec.stop(); else{ rec.start(); show(true); } };
  mic.hidden=false;
}

"use strict";
(() => {
  const el = id => document.getElementById(id);
  const make = (tag, text, cls) => { const n = document.createElement(tag); if (text) n.textContent = text; if (cls) n.className = cls; return n; };
  let report;

  function show({ report: r, warnings, grounded }, topic, alreadySaved = false) {
    const box = el("rOut"); box.replaceChildren();
    const card = make("div", "", "card"); card.style.marginTop = "16px";
    card.append(make("h2", r.title), make("p", r.summary));
    if (!grounded) warnings = ["No documents given: this comes from AI general knowledge and has no sources.", ...warnings];
    warnings.forEach(w => card.append(make("p", "⚠ " + w, "small unclear")));
    r.sections.forEach(s => {
      card.append(make("h3", s.heading));
      s.points.forEach(p => {
        const item = make("div", "", "item"); item.append(make("p", p.text));
        if (grounded) item.append(make("span", p.verified ? "Quote found" : "Not verified", "tag " + (p.verified ? "confirmed" : "unclear")));
        p.sources.forEach(c => item.append(make("div", `“${c.quote}” (${c.file}, page ${c.page})`, "quote")));
        card.append(item);
      });
    });
    if (r.concepts.length) card.append(make("h3", "Key concepts"), ...r.concepts.map(c => make("p", c.term + ": " + c.meaning)));
    if (r.gaps.length) card.append(make("h3", "Gaps and cautions"), ...r.gaps.map(g => make("p", "• " + g)));
    const dl = make("button", "Download PDF", "btn btn-primary"); dl.type = "button"; dl.onclick = () => download(dl);
    const save = make("button", alreadySaved ? "Saved" : "Save Brief", "btn");
    save.type = "button"; save.disabled = alreadySaved;
    if (!alreadySaved) save.onclick = () => saveGeneratedBrief(topic || r.title,
      { report: r, warnings, grounded }, "research_report", save);
    card.querySelectorAll("h3").forEach(h => h.style.marginTop = "18px"); dl.style.marginTop = "18px";
    save.style.marginTop = "18px";
    card.append(dl, save); box.append(card);
  }

  function showGeneratedContent(topic, content, alreadySaved = false) {
    const card = make("div", "", "card"); card.style.marginTop = "16px";
    card.append(make("h2", "Generated content"), make("p", "Topic: " + topic, "muted small"));
    card.append(make("div", content, "generated-content"));
    const save = make("button", alreadySaved ? "Saved" : "Save Brief", "btn btn-primary");
    save.type = "button"; save.disabled = alreadySaved;
    if (!alreadySaved) save.onclick = () => saveGeneratedBrief(topic, content, "generated", save);
    save.style.marginTop = "18px"; card.append(save);
    el("rOut").append(card);
  }

  window.restoreSavedGeneratedBrief = showGeneratedContent;
  window.restoreSavedResearchBrief = data => {
    report = data.report;
    show(data, data.topic, true);
  };

  async function fail(res) {
    const data = await res.json().catch(() => ({}));
    return new Error(data.error || (res.status === 413 ? "Files are over 10 MB in total." : "Server error " + res.status));
  }

  async function download(btn) {
    btn.disabled = true;
    try {
      const res = await fetch("/api/research/pdf", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ report }) });
      if (!res.ok) throw await fail(res);
      const a = make("a"); a.href = URL.createObjectURL(await res.blob()); a.download = "briefready-report.pdf";
      a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } catch (e) { el("rStatus").textContent = e.message; }
    btn.disabled = false;
  }

})();
