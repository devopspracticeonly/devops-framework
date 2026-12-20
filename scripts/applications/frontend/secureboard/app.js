const $=id=>document.getElementById(id);
let mode="login",tasks=[];
const msg=(id,text,error=false)=>{$(id).textContent=text;$(id).classList.toggle("error",error);};
async function api(path,method="GET",body){
 const headers={"X-Secureboard-Request":"1"};
 if(body!==undefined)headers["Content-Type"]="application/json";
 const r=await fetch("/api"+path,{method,headers,credentials:"same-origin",cache:"no-store",body:body===undefined?undefined:JSON.stringify(body)});
 if(!r.ok){let message="Request failed ("+r.status+")";try{message=(await r.json()).error||message}catch{}const e=new Error(message);e.status=r.status;throw e;}
 return r.status===204?null:r.json();
}
function switchMode(next){
 mode=next;$("loginTab").classList.toggle("active",mode==="login");$("registerTab").classList.toggle("active",mode==="register");
 $("authTitle").textContent=mode==="login"?"Welcome back":"Create your account";
 $("authPrompt").textContent=mode==="login"?"Sign in to access your workspace.":"Choose a user ID and password.";
 $("authSubmit").textContent=mode==="login"?"Sign in":"Create account";
 $("password").autocomplete=mode==="login"?"current-password":"new-password";
 $("password").minLength=mode==="login"?1:12;$("passwordHint").hidden=mode==="login";msg("authMessage","");
}
function showLogin(){tasks=[];$("tasks").replaceChildren();$("displayName").textContent="";$("dashboard").hidden=true;$("auth").hidden=false;$("password").value="";switchMode("login");}
async function showDashboard(user){
 $("auth").hidden=true;$("dashboard").hidden=false;$("displayName").textContent=user.username;$("password").value="";await load();
}
async function load(){
 try{tasks=await api("/tasks");render();}catch(e){if(e.status===401){showLogin();msg("authMessage","Session expired. Please sign in.",true);}else msg("taskMessage",e.message,true);}
}
function render(){
 $("total").textContent=tasks.length;$("done").textContent=tasks.filter(t=>t.done).length;$("open").textContent=tasks.filter(t=>!t.done).length;
 const filter=$("filter").value,shown=tasks.filter(t=>filter==="all"||(filter==="done")===t.done);
 $("tasks").replaceChildren();$("empty").hidden=shown.length>0;
 for(const t of shown){
  const row=document.createElement("li");row.className="task"+(t.done?" done":"");
  const b=document.createElement("button");b.className="toggle";b.textContent=t.done?"✓":"○";b.setAttribute("aria-label",(t.done?"Reopen ":"Complete ")+t.title);b.onclick=()=>mutate(b,()=>api("/tasks/"+t.id,"PATCH",{done:!t.done}));
  const title=document.createElement("span");title.className="task-title";title.textContent=t.title;
  const badge=document.createElement("span");badge.className="badge "+(t.priority==="high"?"high":t.priority==="low"?"low":"");badge.textContent=t.priority;
  const del=document.createElement("button");del.className="delete";del.textContent="Delete";del.onclick=()=>mutate(del,()=>api("/tasks/"+t.id,"DELETE"));
  row.append(b,title,badge,del);$("tasks").append(row);
 }
}
async function mutate(button,action){button.disabled=true;try{await action();msg("taskMessage","Saved.");await load();}catch(e){if(e.status===401){showLogin();msg("authMessage","Please sign in again.",true);}else msg("taskMessage",e.message,true);}finally{button.disabled=false;}}
$("loginTab").onclick=()=>switchMode("login");$("registerTab").onclick=()=>switchMode("register");
$("showPassword").onclick=()=>{const field=$("password");field.type=field.type==="password"?"text":"password";$("showPassword").textContent=field.type==="password"?"Show":"Hide";};
$("authForm").addEventListener("submit",async e=>{e.preventDefault();const b=$("authSubmit");b.disabled=true;const data={username:$("username").value,password:$("password").value};
 try{if(mode==="register"){await api("/register","POST",data);switchMode("login");$("password").value="";msg("authMessage","Account created. Sign in with your new credentials.");}else await showDashboard(await api("/login","POST",data));}catch(e){msg("authMessage",e.message,true);}finally{b.disabled=false;}
});
$("taskForm").addEventListener("submit",e=>{e.preventDefault();mutate(e.currentTarget.querySelector("button"),async()=>{await api("/tasks","POST",{title:$("title").value,priority:$("priority").value});$("title").value="";});});
$("filter").onchange=render;$("refresh").onclick=load;
$("logout").onclick=async()=>{try{await api("/logout","POST");showLogin();msg("authMessage","You have signed out.");}catch(e){if(e.status===401)showLogin();else msg("taskMessage",e.message,true);}};
api("/me").then(showDashboard).catch(e=>{showLogin();if(e.status!==401)msg("authMessage","Could not connect to the application.",true);});
