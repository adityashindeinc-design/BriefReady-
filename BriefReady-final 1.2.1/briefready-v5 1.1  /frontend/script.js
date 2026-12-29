"use strict";
/* The thinking happens in Python (analyser.py). This page only shows the results. */
/* fetch with a time limit, so a stuck server never leaves a button spinning forever */
async function timed(path,options,seconds=30){
  try{ return await fetch(path,{...options,signal:AbortSignal.timeout?.(seconds*1000)}); }
  catch(e){ if(e.name==="TimeoutError") throw new Error("The server took too long. Try again."); throw e; }
}
async function api(path,body){
  const form=body instanceof FormData;
  if(path==="/api/analyse"||path==="/api/mail") body={...body,lang:I18N.lang};
  const res=await timed(path,{method:"POST",headers:form?{}:{"Content-Type":"application/json"},body:form?body:JSON.stringify(body)},form?200:path==="/api/brief"?120:30);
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

/* Turn sections + checklist into a PDF download. Used by results, custom briefs and saved briefs. */
function responseFilename(res,fallback){
  const value=res.headers.get("Content-Disposition")||"";
  return value.match(/filename="?([^";]+)"?/i)?.[1]||fallback;
}
function saveDownload(blob,filename){
  const a=document.createElement("a"); a.href=URL.createObjectURL(blob); a.download=filename;
  a.click(); setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
async function exportPdf(title,sections,checks,button,topic="",mail=""){
  const before=button.innerHTML; button.disabled=true; button.textContent="Making PDF…";
  try{
    const res=await timed("/api/export/pdf",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title,sections,checks,topic,mail})},60);
    if(!res.ok) throw new Error((await res.json().catch(()=>({}))).error||"Server error "+res.status);
    saveDownload(await res.blob(),responseFilename(res,"briefready-brief.pdf"));
  }catch(e){ console.error(e); toast("Could not make the PDF. "+e.message); }
  button.disabled=false; button.innerHTML=before;
}
const briefFields=()=>[...document.querySelectorAll(".field textarea")].map(t=>[t.dataset.name,t.value]);
const checkRows=()=>[...document.querySelectorAll(".check")].map(r=>[r.querySelector("[type=text]").value,r.querySelector("[type=checkbox]").checked,!!r.querySelector(".tag.confirmed")]);
const projectTitle=()=>"Project brief: "+($("input").value.trim().replace(/\s+/g," ").slice(0,60)||"untitled");

/* ===== Custom brief: choose format, detail and focus ===== */
const pick=(id,label,options,chosen)=>`<label class="small">${label}<select id="${id}" class="btn btn-sm">${options.map(([v,t])=>`<option value="${v}"${v===chosen?" selected":""}>${t}</option>`).join("")}</select></label>`;
const CUSTOM=()=>`<div class="card" id="custom">
  <h2>Your version of the brief</h2>
  <p class="muted small">Uses the brief above, including your edits.</p>
  <div class="actions toolbar">
    ${pick("cFormat","Format",[["bullets","Bullet points"],["paragraphs","Paragraphs"],["slides","Presentation slides"],["report","Report"]])}
    ${pick("cDetail","Detail",[["short","Short"],["standard","Standard"],["detailed","Detailed"]],"standard")}
    ${pick("cFocus","Focus",[["all","Everything"],["scope","Features and scope"],["schedule","Timeline and budget"],["technical","Technical"]])}
    <button class="btn btn-primary btn-sm" type="button" id="cMake">Make my version</button>
  </div>
  <div id="cOut" hidden>
    <p class="muted small" id="cNote" role="status"></p>
    <div class="generated-content" id="cText"></div>
    <div class="actions" style="margin-top:14px"><button class="btn btn-sm" type="button" data-copy="custom">${icon("copy")}Copy</button><button class="btn btn-sm" type="button" id="cSave">Save this version</button><button class="btn btn-sm" type="button" id="cPdf">Download PDF</button></div>
  </div>
</div>`;
let customTitle="";
async function makeCustom(button){
  const id=run; button.disabled=true; button.textContent="Making…";
  const choice=s=>$(s).value; /* English: the title can end up in a PDF */
  try{
    const data=await api("/api/brief",{fields:briefFields(),request:$("input").value.trim(),format:$("cFormat").value,detail:$("cDetail").value,focus:$("cFocus").value});
    if(id!==run) return;
    customTitle=`${choice("cFormat")}, ${choice("cFocus").toLowerCase()}: ${$("input").value.trim().replace(/\s+/g," ").slice(0,60)}`;
    $("cText").textContent=data.content; $("cNote").textContent=data.note||"Made with built-in rules.";
    $("cSave").disabled=false; $("cSave").textContent="Save this version"; $("cOut").hidden=false;
  }catch(e){ console.error(e); toast("Could not make that version. "+e.message); }
  button.disabled=false; button.textContent="Make my version";
}

/* ===== Build results ===== */
function render(text,{items,vague,questions,gaps,checks,marks,fields,mail,score,warning}){
  if(warning){
    $("results").innerHTML=`<div class="card" role="alert" style="border:2px solid var(--warning)"><h3 id="resTitle" tabindex="-1">${icon("alert")} ${esc(warning)}</h3><p class="small">Example: “We need a website for our bakery with a contact form.”</p></div>`;
    $("results").hidden=false; setStep(1); return;
  }
  const by=s=>items.filter(i=>i.status===s);
  const column=s=>`<div class="card">${tag(s,STATUS[s][0]+" ("+by(s).length+")")}${by(s).map(i=>`<div class="item"${i.quote?` data-quote="${esc(i.quote)}" tabindex="0"`:""}><h3>${esc(i.label)}</h3><p class="muted">${esc(i.note)}</p>${i.quote?`<div class="quote">“${esc(i.quote)}”</div>`:""}</div>`).join("")||'<p class="muted small item">Nothing in this group.</p>'}</div>`;

  /* highlight evidence inside the original text */
  let html="", pos=0;
  marks.forEach(([s,cls])=>{
    const at=text.indexOf(s,pos); if(at<0) return;
    html+=esc(text.slice(pos,at))+(cls?`<mark class="${cls}" title="${STATUS[cls][0]} evidence">${esc(s)}</mark>`:esc(s)); pos=at+s.length;
  });
  html+=esc(text.slice(pos));

  $("results").innerHTML=`
  <div class="head"><div><h2 id="resTitle" tabindex="-1">Your results</h2></div><div class="actions"><button class="btn" id="speak">${icon("speaker")}Read message</button><button class="btn" id="exportBrief">Download PDF</button><button class="btn btn-primary" id="saveBrief">Save brief</button><button class="btn" id="reset">Reset analysis</button></div></div>
  <div class="card thanks" id="thanks" role="status" tabindex="-1" hidden><strong>Brief saved.</strong><p class="small">You can reopen, rename or export it under <a href="#saved-briefs">Saved briefs</a>.</p></div>
  <div>
    <div class="grid3" style="margin-top:0">${["confirmed","unclear","missing"].map(s=>`<button type="button" class="card stat" data-filter="${s}" aria-pressed="false">${tag(s)}<b>${by(s).length}</b><span class="muted small">${s==="confirmed"?"stated by the client":s==="unclear"?"need more detail":"not provided"}</span></button>`).join("")}</div>
    <div class="card" style="margin-top:16px">
      <h3>Your message to the client</h3>
      <p class="muted small">Read it, change anything, then send. Add the client’s name and yours.</p>
      <textarea id="mail" aria-label="Message to client"></textarea>
      <div class="actions"><button class="btn btn-primary" data-copy="mail">${icon("copy")}Copy message</button><button class="btn" id="share" aria-haspopup="dialog">Share</button><button class="btn btn-ghost" id="rebuild" hidden>Update with new answers</button></div>
      <dialog id="shareBox" aria-label="Share message">
        <h3>Share with client</h3>
        <div class="share-grid"><button class="btn" type="button" data-share="whatsapp">WhatsApp</button><button class="btn" type="button" data-share="gmail">Gmail</button><button class="btn" type="button" data-share="copy">Copy</button><button class="btn" type="button" data-share="more">More apps</button></div>
        <button class="btn btn-ghost" type="button" id="closeShare">Cancel</button>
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
      <div class="head"><div><h2>Project brief</h2><span class="muted small">This is a draft, so click any text to edit it.</span></div><button class="btn btn-primary btn-sm" data-copy="brief">${icon("copy")}Copy complete brief</button></div>
      <div class="card brief">${fields.map(([name,value],n)=>`<div class="field"><label for="f${n}">${name}</label><textarea id="f${n}" rows="1" data-name="${name}">${esc(value)}</textarea>${copyBtn("f"+n,name)}</div>`).join("")}</div>
    </div>

    ${CUSTOM()}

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
/* Phone/computer share menu. If the browser has none, copy instead. */
async function shareMessage(){
  const text=shareText();
  if(!navigator.share){ await copyText(text); toast("Copied. Paste it in any app."); return; }
  try{ await navigator.share({title:"Project details",text}); }
  catch(e){ if(e.name!=="AbortError") copyText(text); }
}
function shareTo(app){
  const go={whatsapp:openWhatsApp,gmail:openGmail,more:shareMessage,copy:()=>copyText(shareText())}[app];
  return go();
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
  box.innerHTML=`<div><div><h3><label for="answer">${q}</label></h3>
  <textarea id="answer" placeholder="Type the client’s answer"></textarea>
  <div class="actions"><button class="btn btn-primary btn-sm" id="save">Add to brief</button><button class="btn btn-ghost btn-sm" id="skip">Skip</button><span class="muted small">Question ${gap.at+1} of ${gap.total} (${["critical","important","optional"][p-1]})</span></div></div></div>`;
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
  const done=gap.questions.filter(x=>x.q===q || x.k===key).map(x=>"• "+x.q);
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
  $("analyse").innerHTML="Analyse request";
}
/* editing the request clears old results, so evidence never goes stale */
$("input").addEventListener("input",()=>{ exampleLabel("Example request"); resetResults(); refresh(); liveSoon(); });

/* ===== Live count: the real analyser runs shortly after typing stops ===== */
let liveTimer, liveAsk=0;
function liveSoon(){ clearTimeout(liveTimer); liveTimer=setTimeout(liveCount,900); }
async function liveCount(){
  const text=$("input").value.trim(), id=++liveAsk, box=$("live");
  if(text.length<12){ box.replaceChildren(); return; }
  try{
    const {items,warning}=await api("/api/analyse",{text});
    if(id!==liveAsk||text!==$("input").value.trim()) return;
    if(warning){ box.textContent=warning; return; }
    const before=[...box.querySelectorAll("b")].map(b=>b.textContent);
    box.innerHTML=[["c","confirmed","confirmed"],["u","unclear","unclear"],["m","missing","missing"]].map(([cls,s,word],n)=>{
      const count=items.filter(i=>i.status===s).length;
      return `<span class="${cls}"><b class="${String(count)!==before[n]?"bump":""}">${count}</b>${word}</span>`;
    }).join("");
  }catch(e){ box.replaceChildren(); } /* a hint only: the Analyse button still reports errors */
}
$("clear").onclick=()=>{ exampleLabel("Example request"); $("input").value=""; resetResults(); refresh(); liveSoon(); $("input").focus(); };
const EXAMPLES=[
  "Hi! We need a modern website for our bakery. It should have a home page, a menu page and a contact form. We want to sell cakes to local customers. Maybe online payments if possible. Make it attractive and simple. We will send photos. I need it ASAP.",
  "We need a mobile app for our gym. Members should log in and book classes. Our budget is around Rs 60,000. We need it in 6 weeks.",
  "Can you build an online store for our clothing brand? It needs a shopping cart, UPI payments and search. Our budget is Rs 80,000. Launch it by 15 March 2027.",
  "We want a website for our dental clinic with a home page, a services page and appointment booking. Something clean and professional. Maybe a WhatsApp button too.",
  "Need a logo for our new cafe, something simple and modern. Our budget is Rs 5,000. We need it next friday.",
  "Humein apni bakery ke liye website chahiye. Home page aur menu page chahiye. Online payment shayad. Jaldi chahiye.",
  "Mujhe apne gym ke liye mobile app banwana hai. Members login karke class booking kar sake. Budget 60 hazaar rupaye hai.",
  "Hamari kapde ki dukaan ke liye online store bana do. Cart aur UPI payment chahiye. Budget 80 hazaar hai. Do mahine mein chahiye.",
  "Humein school ke liye website chahiye. About page, gallery page aur contact form chahiye. Students ke liye notifications bhi.",
  "Mujhe apne salon ke liye website chahiye jisme booking ho aur WhatsApp button ho. Sasta chahiye. Agle hafte tak.",
  "Restaurant ke liye website banani hai. Menu page aur online order chahiye. Google map bhi. Teen hafte mein.",
  "Mujhe portfolio website chahiye. Simple aur modern design. Photos hum denge. Budget 15 hazaar.",
  "हमें अपने क्लिनिक के लिए वेबसाइट चाहिए। संपर्क फॉर्म और बुकिंग चाहिए। दो हफ्ते में चाहिए।",
  "हमें एक मोबाइल ऐप चाहिए। शायद ऑनलाइन पेमेंट भी। जल्दी चाहिए।",
  "We need a dashboard for our sales team with login and search. It should be ready in 2 months.",
  "Please make a landing page for our coaching class with an enquiry form and a newsletter. Budget Rs 12,000.",
  "We run an NGO and need a website with a home page, an about page and a blog. Hosting and support are needed too.",
  "Our hotel needs a website with room booking, a gallery page and Google Maps. Something premium. Budget Rs 90,000.",
  "I need an app for college students to buy and sell used items, with chat and notifications. Maybe payments later.",
  "Redesign our old company website. It must be mobile-friendly and fast. We will provide content. Deadline 30 June 2027.",
  "Hum NGO chalate hain, website chahiye jisme blog page aur contact form ho. Budget fix nahi hai.",
  "Mujhe apni coaching ke liye app chahiye. Students login kar sake aur notifications mile. Ek mahine mein chahiye.",
  "Hotel ke liye website bana do, room booking aur gallery page ke saath. Budget 90 hazaar rupaye.",
  "A photographer here. I want a portfolio website with a pricing page and a contact form. Dark theme with gold colour.",
  "Kirana dukaan ke liye app chahiye jisme online order aur UPI payment ho. Login nahi chahiye.",
];
let nextExample=0;
function loadExample(n){
  const box=$("input"), now=box.value.trim();
  /* never throw away the person's own words without asking */
  if(now && !EXAMPLES.includes(now) && !confirm(I18N.t("Replace your text with an example?"))) return false;
  box.value=EXAMPLES[n]; resetResults(); refresh(); liveSoon(); exampleLabel("Tap again for new example"); return true;
}
function exampleLabel(text){ $("example").textContent=text; }
$("example").onclick=()=>{ if(loadExample(nextExample)) nextExample=(nextExample+1)%EXAMPLES.length; };
$("analyse").onclick=async()=>{
  const text=$("input").value.trim(); if(!text) return;
  resetResults(); const id=run; $("input").removeAttribute("aria-invalid"); $("status").classList.remove("error");
  const btn=$("analyse"), bar=$("progress"), fill=bar.firstElementChild;
  setStep(2); btn.disabled=true; btn.innerHTML='<span class="spin"></span>Analysing…'; bar.hidden=false;
  try{
    fill.style.transform="scaleX(.7)"; $("status").textContent="Analysing…";
    const data=await api("/api/analyse",{text});
    if(id!==run) return;
    render(text,data);
    $("status").textContent=data.warning?"":"✓ Analysis complete."; if(!data.warning) toast("✓ Analysis ready");
    $("resTitle").focus({preventScroll:true}); $("resTitle").scrollIntoView();
  }catch(e){ console.error(e); $("status").textContent="Analysis failed: "+(e instanceof TypeError?"the server did not answer. Check it is running and try again.":e.message); $("status").classList.add("error"); $("input").setAttribute("aria-invalid","true"); }
  bar.hidden=true; btn.innerHTML="Analyse again"; refresh();
};
$("results").addEventListener("click",e=>{
  const b=e.target.closest("button"); if(!b) return;
  if(b.dataset.filter){
    const on=b.getAttribute("aria-pressed")!=="true", cols=$("results").querySelector(".cols");
    $("results").querySelectorAll("[data-filter]").forEach(x=>x.setAttribute("aria-pressed",on&&x===b));
    [...cols.children].forEach(c=>c.hidden=on&&!c.querySelector(":scope > ."+b.dataset.filter));
    cols.classList.toggle("one",on);
    if(on){ $("more").open=true; cols.scrollIntoView({block:"nearest"}); }
    return;
  }
  if(b.id==="reset"){ resetResults(); refresh(); $("input").focus(); return; }
  if(b.id==="share"){ $("shareBox").showModal(); return; }
  if(b.id==="closeShare"){ $("shareBox").close(); return; }
  if(b.dataset.share){ $("shareBox").close(); shareTo(b.dataset.share); return; }
  if(b.id==="saveBrief"){ saveBrief(); return; }
  if(b.id==="exportBrief"){ exportPdf(projectTitle(),briefFields(),checkRows(),b,$("input").value.trim(),$("mail").value); return; }
  if(b.id==="cMake"){ makeCustom(b); return; }
  if(b.id==="cSave"){ saveGeneratedBrief($("input").value.trim()||customTitle,$("cText").textContent,"generated",b,customTitle); return; }
  if(b.id==="cPdf"){ exportPdf(customTitle,[["",$("cText").textContent]],[],b,$("input").value.trim()); return; }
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
  else if(key==="custom") copyText($("cText").textContent);
  else copyText(fieldText($(key)));
});
function light(e){
  const item=e.target.closest(".item[data-quote]");
  $("results").querySelectorAll(".original mark").forEach(m=>m.classList.toggle("lit",!!item&&m.textContent===item.dataset.quote));
  return item;
}
["pointerover","focusin"].forEach(n=>$("results").addEventListener(n,light));
$("results").addEventListener("click",e=>{ const item=!e.target.closest("button")&&light(e); if(item) $("results").querySelector("mark.lit")?.scrollIntoView({block:"nearest"}); });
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
/* Key points found in an uploaded document. Built with textContent: file content is never HTML. */
function showDigest(name,points,trimmed,pages,read){
  if(!points.length||(pages<2&&!trimmed)) return;
  const box=$("digest"), d=document.createElement("div"); d.className="digest";
  const add=(tag,text,cls,to=d)=>{ const n=document.createElement(tag); n.textContent=text; if(cls) n.className=cls; to.append(n); return n; };
  add("h3","Key points from "+name);
  add("p",`Read ${read} of ${pages} page${pages===1?"":"s"}.${trimmed?" The document was long, so only the most relevant sentences went into the box above.":""}`,"muted small");
  const list=add("ul","");
  points.forEach(p=>add("li",p.text+(pages>1?` (page ${p.page})`:""),"small",list));
  box.append(d); box.hidden=false;
}
const clearDigest=()=>{ $("digest").replaceChildren(); $("digest").hidden=true; };
/* Analyse: read waiting files first, then run the normal analysis. */
const analyseText=$("analyse").onclick;
$("analyse").onclick=async()=>{
  const msg=$("uploadMsg"), bad=[]; let cut=false;
  if(queued.length){
    clearDigest(); $("analyse").disabled=$("uploadBtn").disabled=true;
    for(const {f,topic} of queued.splice(0)){
      msg.textContent="Reading "+f.name+" ...";
      try{
        const form=new FormData(); form.append("file",f,f.name||"pasted.png");
        const {text,highlights,trimmed,pages,pages_read}=await api("/api/read",form);
        if(!text) throw new Error("no words found");
        const typed=$("input").value.trim();
        const all=[EXAMPLES.includes(typed)?"":typed,topic+":\n"+text].filter(Boolean).join("\n\n");
        cut=cut||all.length>5000;
        $("input").value=all.slice(0,5000);
        showDigest(f.name||"Pasted file",highlights||[],trimmed,pages,pages_read);
      }catch(err){ console.error(err); bad.push(f.name+" ("+err.message+")"); }
    }
    $("uploadBtn").disabled=false;
    refresh();
    msg.textContent=(bad.length?"Could not read: "+bad.join(", ")+".":"Files read.")+(cut?" Text was cut at 5000 letters.":"");
  }
  await analyseText();
};
$("clear").addEventListener("click",()=>{ queued=[]; clearDigest(); refresh(); $("uploadMsg").textContent="Choose a PDF, picture, Word, PowerPoint, Excel or text file (max 10 MB). It is analysed automatically."; });

/* ===== Saved briefs: optimistic UI (screen changes first, server confirms after) ===== */
let owner="";
try{ owner=localStorage.getItem("owner")||""; }catch(e){}
if(!owner){ owner=Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join(""); try{ localStorage.setItem("owner",owner); }catch(e){} }

async function call(method,path,body){
  const res=await timed(path,{method,headers:{"X-Owner":owner,"Content-Type":"application/json"},body:body&&JSON.stringify(body)});
  if(!res.ok) throw new Error((await res.json().catch(()=>({}))).error||"Server error "+res.status);
  return res.status===204?null:res.json();
}
let rows=[], asked=0, waiting, more=false;
const PAGE=100; /* matches PAGE_SIZE in backend/db.py */
function draw(){
  const entries=rows.map((r,n)=>{
    if($("kind").value&&r.kind!==$("kind").value) return "";
    const date=r.created?new Date(r.created.replace(" ","T")+"Z").toLocaleString():"";
    const detail=r.pending?"Saving…":[
      `Topic: ${r.topic||r.title}`,
      date&&`Saved ${date}`,
      r.kind==="project"&&r.total&&`${r.done} of ${r.total} checklist items complete`
    ].filter(Boolean).join(", ");
    return `<div class="q" data-n="${n}"><span><strong>${esc(r.title)}</strong><br><span class="muted small">${esc(detail)}</span></span>
      <span class="actions">${r.pending?"":`<button class="btn btn-sm" data-act="star" aria-pressed="${!!r.starred}" aria-label="Star">${icon("star")}</button><button class="btn btn-sm" data-act="open">Open</button><button class="btn btn-sm" data-act="rename">Rename</button><button class="btn btn-sm" data-act="pdf">PDF</button><button class="btn btn-ghost btn-sm" data-act="delete">Delete</button>`}</span></div>`;
  });
  const empty=$("search").value.trim()||$("kind").value?"No saved briefs match your search.":"No saved briefs yet. Analyse a request and press Save brief to see it here.";
  $("history").setAttribute("aria-busy","false"); $("history").innerHTML=(entries.join("")||`<p class="muted small">${empty}</p>`)+(more?'<button class="btn btn-sm" data-act="more">Load more</button>':"");
}
async function load(offset=0){
  const id=++asked;
  try{
    const data=await call("GET",`/api/briefs?q=${encodeURIComponent($("search").value.trim())}&sort=${$("sort").value}&offset=${offset}`);
    if(id===asked){ rows=offset?rows.concat(data):data; more=data.length===PAGE; draw(); } /* ignore late answers to old searches */
  }catch(e){ console.error(e); toast("Could not load saved briefs"); if(id===asked){ $("history").setAttribute("aria-busy","false"); $("history").innerHTML='<p class="small error">Could not load saved briefs. <button class="btn btn-sm" data-act="retry">Try again</button></p>'; } }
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
  catch(e){ console.error(e); rows=rows.filter(r=>r!==temp); draw(); saveButton.disabled=false; toast("Save failed. "+e.message); return; }
  saveButton.textContent="Saved"; toast("✓ Brief saved"); $("thanks").hidden=false;
  load();
}
async function saveGeneratedBrief(topic,content,kind,button,title=topic){
  if(button.disabled) return;
  button.disabled=true;
  try{
    await call("POST","/api/briefs",{topic,title,content,kind});
    button.textContent="Saved"; button.dataset.saved="true";
    toast("✓ Brief saved"); load();
  }catch(e){
    console.error(e); button.disabled=false;
    toast("Save failed. "+e.message);
  }
}
async function restore(saved){
    $("input").value=saved.request; resetResults(); refresh();
    const data=await api("/api/analyse",{text:saved.request});
    render(saved.request,data);
    if(data.warning) return;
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
    progressDone();
}
async function open_(id){
  try{
    const saved=await call("GET","/api/briefs/"+id);
    $("rOut").replaceChildren();
    if(saved.kind==="generated"){
      window.restoreSavedGeneratedBrief(saved.topic,saved.content,true,saved.id,saved.title);
      $("rStatus").textContent="Saved brief opened.";
      $("saved-briefs").scrollIntoView();
      return;
    }
    if(saved.kind==="research_report"){
      window.restoreSavedResearchBrief({...JSON.parse(saved.content),topic:saved.topic,savedId:saved.id,savedTitle:saved.title});
      $("rStatus").textContent="Saved report opened.";
      $("research").scrollIntoView();
      return;
    }
    await restore(saved);
    $("resTitle").scrollIntoView();
  }catch(e){ console.error(e); toast("Could not open that brief"); }
}
$("history").onclick=async e=>{
  const b=e.target.closest("button"); if(!b) return;
  if(b.dataset.act==="retry") return load();
  if(b.dataset.act==="more") return load(rows.length);
  const n=+b.closest("[data-n]").dataset.n, row=rows[n];
  if(b.dataset.act==="open") return open_(row.id);
  if(b.dataset.act==="pdf") return savedPdf(row,b);
  if(b.dataset.act==="rename"){
    const title=(prompt(I18N.t("New name for this brief"),row.title)||"").trim().slice(0,120);
    if(!title||title===row.title) return;
    const old=row.title; asked++; row.title=title; draw();
    try{ await call("PATCH","/api/briefs/"+row.id,{title}); toast("✓ Renamed"); }
    catch(err){ row.title=old; draw(); toast("Rename failed. Change undone."); }
    return;
  }
  if(b.dataset.act==="delete"&&!confirm(I18N.t(`Delete “${row.title}”? This cannot be undone.`))) return;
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
$("search").oninput=()=>{ clearTimeout(waiting); waiting=setTimeout(()=>load(),250); };
$("sort").onchange=()=>load();
$("kind").onchange=draw;
async function savedPdf(row,button){
  if(button.disabled) return;
  const before=button.innerHTML; button.disabled=true; button.textContent="Making PDF…";
  try{
    const res=await timed(`/api/briefs/${row.id}/export`,{
      method:"POST",headers:{"X-Owner":owner,"Content-Type":"application/json"},body:"{}"
    },60);
    if(!res.ok) throw new Error((await res.json().catch(()=>({}))).error||"Server error "+res.status);
    saveDownload(await res.blob(),responseFilename(res,"briefready-brief.pdf"));
  }catch(e){ console.error(e); toast("Could not export that brief. "+e.message); }
  button.disabled=false; button.innerHTML=before;
}
(async()=>{
  try{ const s=await (await fetch("/api/settings")).json(); $("sort").innerHTML=s.sorts.map(([v,t])=>`<option value="${v}">${t}</option>`).join(""); }catch(e){ console.error(e); }
  load();
})();

/* ===== Easy-to-use extras ===== */
function addText(t){ const box=$("input"); box.value=(box.value.trim()+" "+t).trim().slice(0,5000); box.dispatchEvent(new Event("input")); }

/* keep the draft if the page is refreshed */
try{ const d=localStorage.getItem("draft"); if(d) addText(d); }catch(e){}
addEventListener("pagehide",()=>{ try{ localStorage.setItem("draft",$("input").value); }catch(e){} });

document.addEventListener("keydown",e=>{ if((e.ctrlKey||e.metaKey)&&e.key==="Enter"&&e.target.closest("#analyser")) $("analyse").click(); });

$("results").addEventListener("click",e=>{
  if(!e.target.closest("#speak")) return;
  if(!window.speechSynthesis) return toast("Read aloud is not supported here");
  if(speechSynthesis.speaking) speechSynthesis.cancel();
  else { const u=new SpeechSynthesisUtterance($("mail").value); u.lang=I18N.lang==="hi"?"hi-IN":"en-IN"; speechSynthesis.speak(u); }
});

const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
if(Speech){
  const mic=$("dictate"), rec=new Speech(); let on=false;
  rec.lang="en-IN";
  const speak=()=>rec.lang=I18N.lang==="hi"?"hi-IN":"en-IN";
  document.addEventListener("langchange",speak); speak(); rec.continuous=true;
  const show=v=>{ on=v; mic.innerHTML=v?icon("stop")+"Stop dictation":icon("mic")+"Dictate"; mic.setAttribute("aria-pressed",v); };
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

  function show({ report: r, warnings, grounded }, topic, alreadySaved = false, savedId = null, savedTitle = null) {
    report = r;
    const box = el("rOut"); box.replaceChildren();
    const card = make("div", "", "card"); card.style.marginTop = "16px";
    card.append(make("h2", savedTitle || r.title), make("p", r.summary));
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
    const dl = make("button", "Download PDF", "btn btn-primary"); dl.type = "button";
    dl.onclick = () => savedId ? savedPdf({ id: savedId }, dl) : download(dl, topic || r.title, warnings);
    const save = make("button", alreadySaved ? "Saved" : "Save Brief", "btn");
    save.type = "button"; save.disabled = alreadySaved;
    if (!alreadySaved) save.onclick = () => saveGeneratedBrief(topic || r.title,
      { report: r, warnings, grounded }, "research_report", save, r.title);
    card.querySelectorAll("h3").forEach(h => h.style.marginTop = "18px"); dl.style.marginTop = "18px";
    save.style.marginTop = "18px";
    card.append(dl, save); box.append(card);
  }

  function showGeneratedContent(topic, content, alreadySaved = false, savedId = null, savedTitle = null) {
    const card = make("div", "", "card"); card.style.marginTop = "16px";
    card.append(make("h2", savedTitle || "Generated content"), make("p", "Topic: " + topic, "muted small"));
    card.append(make("div", content, "generated-content"));
    const save = make("button", alreadySaved ? "Saved" : "Save Brief", "btn btn-primary");
    save.type = "button"; save.disabled = alreadySaved;
    if (!alreadySaved) save.onclick = () => saveGeneratedBrief(topic, content, "generated", save);
    const dl = make("button", "Download PDF", "btn");
    dl.type = "button";
    dl.onclick = () => savedId ? savedPdf({ id: savedId }, dl) : exportPdf(topic, [["", content]], [], dl, topic);
    save.style.marginTop = "18px"; dl.style.marginTop = "18px"; card.append(save, dl);
    el("rOut").append(card);
  }

  window.restoreSavedGeneratedBrief = showGeneratedContent;
  window.restoreSavedResearchBrief = data => {
    report = data.report;
    show(data, data.topic, true, data.savedId, data.savedTitle);
  };

  el("researchForm").addEventListener("submit", async event => {
    event.preventDefault();
    const button = el("researchGenerate"), status = el("rStatus");
    if (button.disabled) return;
    const topic = el("researchTopic").value.trim();
    const files = [...el("researchFiles").files];
    const focus = [...document.querySelectorAll('input[name="researchFocus"]:checked')].map(input => input.value);
    if (!topic && !files.length) {
      status.textContent = I18N.t("Enter a topic or choose at least one PDF.");
      el("researchTopic").focus();
      return;
    }
    if (!focus.length) {
      status.textContent = I18N.t("Select at least one content focus.");
      return;
    }

    const form = new FormData();
    form.append("topic", topic);
    form.append("format", el("researchFormat").value);
    form.append("detail", el("researchDetail").value);
    focus.forEach(area => form.append("focus", area));
    files.forEach(file => form.append("files", file, file.name));
    const buttonText = button.innerHTML;
    button.disabled = true;
    button.innerHTML = `<span class="spin" aria-hidden="true"></span>${I18N.t("Generating with Gemini…")}`;
    el("researchForm").setAttribute("aria-busy", "true");
    status.textContent = I18N.t("Generating with Gemini…");
    el("rOut").replaceChildren();
    try {
      const data = await api("/api/research", form);
      show(data, topic || data.report.title);
      status.textContent = I18N.t("Research brief generated.");
      el("rOut").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
      button.innerHTML = buttonText;
      el("researchForm").removeAttribute("aria-busy");
    }
  });

  async function fail(res) {
    const data = await res.json().catch(() => ({}));
    return new Error(data.error || (res.status === 413 ? "Files are over 10 MB in total." : "Server error " + res.status));
  }

  async function download(btn, topic, warnings) {
    btn.disabled = true;
    try {
      const res = await fetch("/api/research/pdf", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ report, topic, warnings }) });
      if (!res.ok) throw await fail(res);
      saveDownload(await res.blob(), responseFilename(res, "briefready-report.pdf"));
    } catch (e) { el("rStatus").textContent = e.message; }
    btn.disabled = false;
  }

})();

/* keep the results if the page is refreshed */
addEventListener("pagehide",()=>{ if($("results").hidden||!$("mail")) return;
  try{ localStorage.setItem("last",JSON.stringify({request:$("input").value.trim(),fields:briefFields(),mail:$("mail").value,checks:checkRows(),answers:mailData.answers})); }catch(e){} });
$("results").addEventListener("click",e=>{ if(e.target.closest("#reset")) localStorage.removeItem("last"); });
(async()=>{ try{
  const last=JSON.parse(localStorage.getItem("last"));
  if(!last||last.request!==$("input").value.trim()) return;
  await restore(last);
  if(last.answers.length){
    mailData.answers=last.answers;
    gap.queue=gap.queue.filter(g=>!last.answers.some(a=>a.key===g[0])); gap.total=gap.queue.length; showGap();
    await writeMail(false); $("rebuild").hidden=true;
  }
}catch(e){ console.error(e); } })();

/* a new language rewrites the client message, unless the person has edited it */
document.addEventListener("langchange",()=>{ liveSoon(); if(!$("results").hidden&&$("mail")&&!mailEdited) writeMail(); });
