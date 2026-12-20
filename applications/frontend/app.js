const $ = (id) => document.getElementById(id);
let tasks = [];
function note(message){ $("message").textContent=message; }
async function api(path, options={}){
  const response = await fetch("/api"+path, {...options,headers:{"Content-Type":"application/json",...options.headers}});
  if(!response.ok){
    let message="Request failed ("+response.status+")";
    try{message=(await response.json()).error||message;}catch{}
    throw new Error(message);
  }
  return response.status===204?null:response.json();
}
function render(){
  $("total").textContent=tasks.length;
  $("done").textContent=tasks.filter(t=>t.done).length;
  $("open").textContent=tasks.filter(t=>!t.done).length;
  const mode=$("filter").value;
  const shown=tasks.filter(t=>mode==="all"||(mode==="done"&&t.done)||(mode==="open"&&!t.done));
  $("tasks").replaceChildren();
  $("empty").hidden=shown.length>0;
  $("empty").textContent="No tasks here yet. Add a task to get started.";
  for(const task of shown){
    const row=document.createElement("li");row.className="task"+(task.done?" done":"");
    const toggle=document.createElement("button");toggle.className="toggle";toggle.textContent=task.done?"✓":"○";toggle.setAttribute("aria-label",task.done?"Reopen "+task.title:"Complete "+task.title);
    toggle.onclick=()=>mutate(toggle,()=>api("/tasks/"+task.id,{method:"PATCH",body:JSON.stringify({done:!task.done})}));
    const title=document.createElement("span");title.className="task-title";title.textContent=task.title;
    const del=document.createElement("button");del.className="delete";del.textContent="Delete";del.onclick=()=>mutate(del,()=>api("/tasks/"+task.id,{method:"DELETE"}));
    row.append(toggle,title,del);$("tasks").append(row);
  }
}
async function load(){
  try{tasks=await api("/tasks");$("connection").textContent="● API & database connected";$("connection").className="connection online";render();}
  catch(e){$("connection").textContent="● Connection unavailable";$("connection").className="connection offline";note(e.message);$("empty").textContent="Could not load tasks. Try Refresh.";}
}
async function mutate(button, action){
  button.disabled=true;
  try{await action();note("Saved.");await load();}catch(e){note(e.message);}finally{button.disabled=false;}
}
$("newTask").addEventListener("submit",e=>{
  e.preventDefault();const title=$("title").value.trim();if(!title)return;
  mutate(e.currentTarget.querySelector("button"),async()=>{await api("/tasks",{method:"POST",body:JSON.stringify({title})});$("title").value="";});
});
$("filter").addEventListener("change",render);
$("refresh").addEventListener("click",load);
load();
