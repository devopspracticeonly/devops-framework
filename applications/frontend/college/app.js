const $=id=>document.getElementById(id);
let profile=null,records=[];
async function api(path,method="GET",body){
 const headers={"X-College-Request":"1"};
 if(body!==undefined)headers["Content-Type"]="application/json";
 const r=await fetch("/api"+path,{method,headers,credentials:"same-origin",cache:"no-store",body:body===undefined?undefined:JSON.stringify(body)});
 if(!r.ok){let message="Request failed ("+r.status+")";try{message=(await r.json()).error||message}catch{}const e=new Error(message);e.status=r.status;throw e;}
 return r.status===204?null:r.json();
}
function loginPage(message=""){
 profile=null;records=[];$("portal").hidden=true;$("login").hidden=false;$("password").value="";$("loginMsg").textContent=message;
 for(const id of ["marksRows","attendanceRows","profileFields","bars"])$(id).replaceChildren();
}
function tab(name){for(const p of document.querySelectorAll(".tab-panel"))p.hidden=p.id!==name;for(const b of document.querySelectorAll("nav button"))b.classList.toggle("active",b.dataset.tab===name);document.querySelector(".term").hidden=name==="profile";}
const grade=n=>n>=90?"A+":n>=80?"A":n>=70?"B+":n>=60?"B":n>=50?"C":n>=40?"D":"F";
function cell(row,value,cls){const c=document.createElement("td");c.textContent=value;if(cls)c.className=cls;row.append(c);}
function render(){
 const sem=Number($("semester").value);const rows=records.filter(r=>r.semester===sem);
 const total=rows.reduce((a,r)=>a+r.internal+r.external,0),possible=rows.length*100;const attended=rows.reduce((a,r)=>a+r.attended,0),classes=rows.reduce((a,r)=>a+r.classes,0);
 $("marksTotal").textContent=possible?total+" / "+possible:"—";$("percentage").textContent=possible?(total/possible*100).toFixed(1)+"%":"—";$("attendancePct").textContent=classes?(attended/classes*100).toFixed(1)+"%":"—";$("resultStatus").textContent=rows.length?(rows.every(r=>r.internal+r.external>=40)?"Pass":"Needs review"):"—";
 for(const id of ["marksRows","attendanceRows","bars"])$(id).replaceChildren();
 for(const r of rows){
  const sum=r.internal+r.external,pct=r.attended/r.classes*100;
  const mr=document.createElement("tr");for(const v of [r.code+" · "+r.subject,r.internal,r.external,sum])cell(mr,v);cell(mr,grade(sum),sum<40?"low":"");$("marksRows").append(mr);
  const ar=document.createElement("tr");for(const v of [r.subject,r.attended,r.classes])cell(ar,v);cell(ar,pct.toFixed(1)+"%",pct<75?"low":"");$("attendanceRows").append(ar);
  const bar=document.createElement("div");bar.className="bar-row";const name=document.createElement("span");name.textContent=r.subject;const progress=document.createElement("progress");progress.max=100;progress.value=sum;progress.setAttribute("aria-label",r.subject+" mark");const score=document.createElement("strong");score.textContent=sum+"%";bar.append(name,progress,score);$("bars").append(bar);
 }
}
async function showPortal(){
 try{
  [profile,records]=await Promise.all([api("/me"),api("/results")]);
  $("name").textContent=profile.name;$("subtitle").textContent=profile.roll+" · "+profile.program+" · Year "+profile.year;
  $("semester").replaceChildren();for(const n of [...new Set(records.map(r=>r.semester))].sort((a,b)=>b-a)){const o=document.createElement("option");o.value=n;o.textContent="Semester "+n;$("semester").append(o);}
  const fields=[["Roll number",profile.roll],["Student name",profile.name],["Programme",profile.program],["Academic year",profile.year],["Current semester",profile.semester],["Section",profile.section]];
  $("profileFields").replaceChildren();for(const [k,v] of fields){const d=document.createElement("dt"),e=document.createElement("dd");d.textContent=k;e.textContent=v;$("profileFields").append(d,e);}
  $("login").hidden=true;$("portal").hidden=false;$("password").value="";$("portalMsg").textContent="";tab("overview");render();
 }catch(e){loginPage(e.status===401?"Please sign in.":e.message);}
}
$("show").onclick=()=>{const f=$("password");f.type=f.type==="password"?"text":"password";$("show").textContent=f.type==="password"?"Show":"Hide";};
$("loginForm").addEventListener("submit",async e=>{e.preventDefault();$("signin").disabled=true;$("loginMsg").textContent="";try{await api("/login","POST",{roll:$("roll").value,password:$("password").value});await showPortal();}catch(e){$("loginMsg").textContent=e.message;}finally{$("signin").disabled=false;}});
$("logout").onclick=async()=>{try{await api("/logout","POST");loginPage("You are signed out.");}catch(e){if(e.status===401)loginPage();else $("portalMsg").textContent=e.message;}};
for(const b of document.querySelectorAll("nav button"))b.onclick=()=>tab(b.dataset.tab);
$("semester").onchange=render;$("print").onclick=()=>window.print();
api("/me").then(showPortal).catch(e=>loginPage(e.status===401?"":e.message));
