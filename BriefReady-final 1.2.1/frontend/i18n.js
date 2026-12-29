"use strict";
/* English, Hindi and Hinglish. The page is written in English; this swaps the words on screen,
   including words added later. The client's own text is never translated. Words: i18n.json */
const I18N=(()=>{
  const KEEP="textarea,script,style,svg,.quote,.original,.generated-content,#rOut,#digest li,#history strong,[translate=no]";
  const ATTRS=["placeholder","aria-label","title"];
  let lang="en", strings={}, patterns=[];
  try{ lang=localStorage.getItem("lang")||"en"; }catch(e){}
  if(!["en","hi","hg"].includes(lang)) lang="en";

  function t(text,depth=0){
    if(lang==="en") return text;
    const at=lang==="hi"?0:1, core=text.trim();
    if(!core) return text;
    let out=strings[core]?.[at];
    if(out===undefined&&depth<3){
      for(const [rx,...to] of patterns){
        const m=core.match(rx);
        if(m){ out=to[at].replace(/\$(\d)/g,(_,n)=>t(m[n]||"",depth+1)); break; }
      }
    }
    return out===undefined?text:text.replace(core,()=>out);
  }

  /* remember the English for each node, so switching back and forth is exact */
  const seen=new WeakMap();
  function swap(node,key,value,write){
    const all=seen.get(node)||{}, old=all[key];
    const english=old&&old.shown===value?old.english:value;
    const shown=t(english);
    all[key]={english,shown}; seen.set(node,all);
    if(shown!==value) write(shown);
  }
  function walk(node){
    if(node.nodeType===3){
      if(!node.parentElement?.closest(KEEP)) swap(node,"text",node.nodeValue,v=>node.nodeValue=v);
      return;
    }
    if(node.nodeType!==1||node.closest("script,style,svg,[translate=no]")) return;
    ATTRS.forEach(a=>{ if(node.hasAttribute(a)) swap(node,a,node.getAttribute(a),v=>node.setAttribute(a,v)); });
    if(!node.matches(KEEP)) node.childNodes.forEach(walk);
  }
  function apply(){
    document.documentElement.lang=lang==="hg"?"hi-Latn":lang;
    walk(document.body);
  }

  const ready=fetch("/static/i18n.json").then(r=>r.json()).then(data=>{
    strings=data.strings;
    patterns=data.patterns.map(([rx,hi,hg])=>[new RegExp("^(?:"+rx+")$"),hi,hg]);
    apply();
    new MutationObserver(changes=>changes.forEach(c=>{
      if(c.type==="childList") c.addedNodes.forEach(walk); else walk(c.target);
    })).observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:ATTRS});
  }).catch(e=>console.error(e)); /* if the words cannot load, the page stays in English */

  const select=document.getElementById("lang");
  select.value=lang;
  select.onchange=()=>{
    lang=select.value;
    try{ localStorage.setItem("lang",lang); }catch(e){}
    apply(); document.dispatchEvent(new Event("langchange"));
  };
  return { get lang(){ return lang; }, t, ready };
})();
