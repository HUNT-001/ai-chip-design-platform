// Renders every workspace panel from a running workspace without a browser (a minimal DOM stub).
//   AVA_WS_PORT=8765 node scripts/workspace_render_check.js <token> [workflow_id]
// It checks that app.js can build each panel from live API data; it is not a visual test.
// Minimal DOM stub: enough for app.js to build every panel from a real workspace view.
const fs = require("fs");
class Node { constructor(tag){ this.tagName=tag; this.children=[]; this.attrs={}; this.className=""; this._text=null; this.listeners={}; this.dataset={}; this.classList={toggle:(c,on)=>{}} }
  appendChild(c){ this.children.push(c); return c; } replaceChildren(...k){ this.children=k; }
  setAttribute(k,v){ this.attrs[k]=v; if(k.startsWith("data-")) this.dataset[k.slice(5)]=v; } addEventListener(e,f){ this.listeners[e]=f; }
  set textContent(t){ this._text=t; this.children=[]; } get textContent(){ return this._text!==null?this._text:this.children.map(c=>c.textContent).join(""); }
  closest(){ return this; } }
const ids = {}; for (const id of ["token","signin","whoami","projects","health","tabs","banner","panel"]) ids[id]=new Node("div");
global.document = { getElementById:(i)=>ids[i], createElement:(t)=>new Node(t), createTextNode:(t)=>{const n=new Node("#text"); n._text=t; return n;}, querySelectorAll:()=>[] };
const TOKEN = process.argv[2];
global.fetch = async (path, opts) => { const r = await (await import("node:http")).default; return new Promise((res)=>{
  const req = r.request({host:"127.0.0.1",port:Number(process.env.AVA_WS_PORT || 8765),path,method:"POST",headers:{"Content-Type":"application/json","Authorization":"Bearer "+TOKEN}}, (resp)=>{let b="";resp.on("data",d=>b+=d);resp.on("end",()=>res({status:resp.statusCode,json:async()=>JSON.parse(b)}));});
  req.end(opts.body); }); };
eval(fs.readFileSync(require("path").join(__dirname, "..", "ava_graph", "web", "app.js"),"utf8") + `
;(async()=>{ TOKEN=process.argv[2]; await loadProjects(); console.log("projects:", ids.projects.textContent.slice(0,120));
 console.log("health:", ids.health.textContent.slice(0,120));
 for (const [pid, wid] of [["tinysoc-c", process.argv[3]], ["tinysoc-c-faults", null], ["ibex-sample", null]]) {
  await selectProject(pid, wid);
  for (const t of Object.keys(TABS)) { TAB=t; render(); const txt=ids.panel.textContent; console.log(pid, t, txt.length, /could not be drawn/.test(txt)?"DRAW-ERROR "+txt.slice(0,300):txt.slice(0,110).replace(/\\s+/g," ")); }
 }})();`);
